"""Fit the two borders of a lock in all registered orthographic drawings at once."""

import numpy as np
from scipy.interpolate import BSpline
from scipy.sparse import csr_matrix, vstack
from scipy.sparse.linalg import spsolve

from ..geometry import basis
from ..validation import fields, positive, require, vec
from .geometry import length


def knots(n):
    return np.r_[np.zeros(3), np.linspace(0, 1, n - 2), np.ones(3)]


def _view(name, ref):
    fields(ref, "camera image crop usage extract role layer a_px b_px tip_px a_span b_span snap_px weight")
    cam = ref["camera"]
    fields(cam, "size view width_mm center_mm")
    w, h = cam["size"]
    require(all(type(x) is int and 16 <= x <= 8192 for x in (w, h)), "相机需要有效的像素尺寸")
    pitch = positive(cam["width_mm"], "width_mm") / w
    axes = basis(cam["view"])[:2] * [[1], [-1]]
    offset = (np.array([w, h]) - 1) * 0.5 - axes @ vec(cam["center_mm"]) / pitch
    usage = ref.get("usage", "fit")
    require(usage in ("fit", "holdout"), "usage 需要 fit 或 holdout")
    marks, spans = [], []
    for i, key in enumerate(("a", "b")):
        if key + "_px" in ref:
            p = np.asarray(ref[key + "_px"], float)
            require(p.ndim == 2 and p.shape[1] == 3 and 1 <= len(p) <= 512
                    and np.isfinite(p).all() and 0 <= p[0, 0] <= p[-1, 0] <= 1
                    and np.all(np.diff(p[:, 0]) > 0), f"{name} 每条边按进度递增填写 [t,x,y]")
            marks.append((i, p[:, 0], p[:, 1:]))
        if key + "_span" in ref:
            a, b = vec(ref[key + "_span"], 2)
            require(0 <= a < b <= 1, f"{name} 只指定这条边可见的进度区间")
            spans.append((i, np.linspace(a, b, max(6, round(65 * (b - a))))))
    if "tip_px" in ref:
        marks.append((0, np.ones(1), vec(ref["tip_px"], 2)[None]))
    require(marks or spans, f"{name} 缺少边缘标记或可见范围")
    for _, _, xy in marks:
        require(np.all((xy >= 0) & (xy < [w, h])), f"{name} 标记超出相机画幅")
    radius = positive(ref.get("snap_px", 5), "snap_px")
    require(radius <= 32, "线稿搜索半径不能超过 32 px")
    mask = None
    if spans:
        from ..fitting.reference import load, extract

        mode = ref.get("extract", "ink")
        require(mode in ("ink", "outline", "edges"), "请用 ink、outline 或 edges")
        mask = extract(load(ref, (w, h)), mode)
    else:
        require(not {"image", "crop", "snap_px"} & ref.keys(), "图像校正需要明确 a_span 或 b_span")
    return dict(name=name, axes=axes, pitch=pitch, offset=offset, marks=marks,
                spans=spans, mask=mask, radius=radius, usage=usage,
                weight=positive(ref.get("weight", 1), "weight"))


def _ink(view, xy):
    """Search along the projected normal. Pick the centre of one stroke, never average crossings."""
    mask = view["mask"]
    h, w = mask.shape
    d = np.gradient(xy, axis=0)
    mag = length(d)
    normal = np.c_[-d[:, 1], d[:, 0]] / np.maximum(mag[:, None], 1e-9)
    radius = view["radius"]
    offsets = np.linspace(-radius, radius, 2 * int(np.ceil(2 * radius)) + 1)
    x, y = np.rint(xy[:, None] + offsets[None, :, None] * normal[:, None]).astype(int).transpose(2, 0, 1)
    on = (x >= 0) & (x < w) & (y >= 0) & (y < h) & (mag[:, None] > 1e-6)
    on[on] = mask[y[on], x[on]]
    # Follow contiguous ink runs, rejecting broad solid fills and ambiguous parallel lines.
    ids, dist = [], []
    for j in np.flatnonzero(on.any(axis=1)):
        ends = np.flatnonzero(np.diff(np.r_[False, on[j], False])).reshape(-1, 2)
        narrow = ends[(ends[:, 1] - ends[:, 0]) <= 0.75 * len(offsets)]
        if not len(narrow):
            continue
        delta = (offsets[narrow[:, 0]] + offsets[narrow[:, 1] - 1]) * 0.5
        order = np.argsort(abs(delta))
        if len(order) > 1 and abs(delta[order[1]]) - abs(delta[order[0]]) < 0.75:
            continue
        ids.append(j)
        dist.append(delta[order[0]])
    return np.asarray(ids, int), normal[ids], np.asarray(dist)


def fit(spec, prior):
    fields(spec, "views controls smooth limit_mm preserve_view")
    refs = spec["views"]
    require(isinstance(refs, dict) and refs, "edge_fit 需要命名视图")
    views = [_view(k, r) for k, r in refs.items()]
    fit_views = [v for v in views if v["usage"] == "fit"]
    require(fit_views, "不能只给留出视角")
    smooth = positive(spec.get("smooth", 0.035), "smooth")
    limit = positive(spec.get("limit_mm", 12), "limit_mm")
    require(prior is None or "controls" not in spec, "已有双边控制点时不能更改控制点数量")
    m = spec.get("controls", 4) if prior is None else prior.shape[1]
    require(prior is not None or type(m) is int and 4 <= m <= 6, "从线稿起稿时每边使用 4 至 6 个控制点")
    # Both borders address precisely the same unknown at the pole.
    count = 2 * m - 1
    ids = np.r_[np.arange(m), np.arange(m, count), m - 1].reshape(2, m)
    spline = BSpline(knots(m), np.eye(m), 3)

    def weights(side, t):
        mat = np.zeros((len(t), count))
        mat[:, ids[side]] = spline(t)
        return mat

    marks, strokes = [], []
    for v in views:
        for side, t, xy in v["marks"]:
            marks.append((v, weights(side, t), xy))
        for side, t in v["spans"]:
            strokes.append((v, weights(side, t)))

    def project(v, b, control):
        return (b @ control) @ v["axes"].T / v["pitch"] + v["offset"]

    def measure(control):
        result = {}
        for v in views:
            report = dict(usage=v["usage"])
            errors = [length(project(v, b, control) - xy) for k, b, xy in marks if k is v]
            if errors:
                e = np.concatenate(errors)
                report.update(marks=len(e), rms_px=float(np.mean(e ** 2) ** 0.5))
            if v["spans"]:
                steps = [b for k, b in strokes if k is v]
                d = np.concatenate([_ink(v, project(v, b, control))[2] for b in steps])
                report.update(samples=sum(map(len, steps)), matches=len(d),
                              ink_mae_px=float(abs(d).mean()) if len(d) else None)
            result[v["name"]] = report
        return result

    # Fit displacements in the observed subspace. A single view cannot flatten
    # the original depth. Two registered views may also triangulate a new pair.
    initial = prior is None
    protected = "preserve_view" in spec
    require(not (initial and protected), "保护投影需要已认可的双边 edges_mm，不能从空白起稿")
    if initial:
        rows = [(np.kron(b, v["axes"]), ((xy - v["offset"]) * v["pitch"]).ravel())
                for v, b, xy in marks if v["usage"] == "fit"]
        require(rows, "没有三维初稿时需要两视角的对应坐标")
        a, y = zip(*rows)
        ctrl, _, rank, _ = np.linalg.lstsq(np.vstack(a), np.concatenate(y), rcond=1e-6)
        require(rank == 3 * count, "线稿无法确定深度，请补充不平行的视角与每条边的对应点", "fit")
        base = ctrl.reshape(count, 3)
        visible = np.eye(3)
    else:
        base = np.vstack([prior[0], prior[1, :-1]])
        axes = np.vstack([v["axes"] for v in fit_views])
        if protected:
            # Restrict the solve itself. Projecting a free solution afterwards
            # would discard part of the correction requested by an oblique view.
            frame = basis(spec["preserve_view"])
            visible = frame[2:, :].T
            require(np.linalg.norm(axes @ visible) > 1e-6,
                    "拟合机位看不到保护方向的深度变化，请使用不同方向的机位", "fit")
        else:
            _, s, vh = np.linalg.svd(axes, full_matrices=False)
            visible = vh[s > 1e-6 * s.max()].T
    free = np.arange(count) if initial else np.setdiff1d(np.arange(count), ids[:, 0])
    dim = visible.shape[1]
    control = base.copy()
    before = measure(base)
    # Fair the displacement of authored curves, not their original curvature.
    # A matching drawing must leave both existing borders unchanged.
    grid = np.linspace(0, 1, max(33, 2 * m + 1))
    mats = np.vstack([weights(k, grid) for k in range(2)])
    dd = np.diff(mats.reshape(2, len(grid), count), n=2, axis=1).reshape(-1, count)
    dd *= ((len(grid) - 1) / 4) ** 2 * np.sqrt(smooth * 32 / len(grid))
    penalty = csr_matrix(np.kron(dd[:, free], np.eye(dim)))
    bend = np.zeros(penalty.shape[0])
    if initial:
        from scipy.ndimage import gaussian_filter1d

        curvature = (dd @ base @ visible).reshape(2, -1, dim)
        fair = gaussian_filter1d(curvature, len(grid) / 15, axis=1, mode="nearest")
        bend = (0.975 * fair - curvature).ravel()
    reg = 0.00001 if initial else 0.05
    for _ in range(9):
        blocks, rhs = [penalty], [bend]
        active = 0

        def add(b, axes, target, scale):
            nonlocal active
            direction = axes @ visible
            matrix = (b[:, :, None] * direction[:, None, :]).reshape(len(b), -1)
            blocks.append(csr_matrix(matrix * scale[:, None]))
            rhs.append(target * scale)
            active += len(target)

        for v, b, xy in marks:
            if v["usage"] != "fit":
                continue
            ax = v["axes"]
            target = (xy - v["offset"]) * v["pitch"] - (b @ base) @ ax.T
            err = length(project(v, b, control) - xy)
            w = np.sqrt(4 * v["weight"] / np.maximum(1, err / 5))
            add(np.repeat(b[:, free], 2, axis=0), np.tile(ax, (len(b), 1)),
                target.ravel(), np.repeat(w, 2))
        for v, b in strokes:
            if v["usage"] != "fit":
                continue
            j, n, d = _ink(v, project(v, b, control))
            if not len(j):
                continue
            ax = n @ v["axes"]
            target = d * v["pitch"] + (ax * (b[j] @ (control - base))).sum(1)
            w = np.sqrt(v["weight"] * 0.38 / (1 + (d / v["radius"]) ** 2))
            add(b[j][:, free], ax, target, w)
        require(active, "指定范围内没有匹配到线稿，检查相机和可见段", "fit")
        mat = vstack(blocks, format="csr")
        lhs = (mat.T @ mat).tocsc()
        lhs.setdiag(lhs.diagonal() + reg)
        delta = spsolve(lhs, mat.T @ np.concatenate(rhs)).reshape(len(free), dim) @ visible.T
        candidate = base.copy()
        # A common scale preserves relative directions. The convex hull
        # property then bounds the displacement everywhere along both curves.
        candidate[free] += delta * min(1, limit / max(1e-9, length(delta).max()))
        change = length(candidate - control).max()
        control = candidate
        if change < 1e-4:
            break
    after = measure(control)
    review = {}
    for name, result in after.items():
        problems = []
        if result.get("matches") == 0:
            problems.append("no_ink")
        elif result.get("matches", 0) < before[name].get("matches", 0):
            problems.append("lost_matches")
        for metric in ("rms_px", "ink_mae_px"):
            if (result.get(metric) is not None and before[name].get(metric) is not None
                    and result[metric] > before[name][metric] + 1e-6):
                problems.append(metric)
        if problems:
            review[name] = problems
    report = {"before": before, "after": after, "edges_mm": control[ids].tolist(), "review": review,
              "from_drawings": initial, "peak_mm": float(length(control - base).max())}
    if protected:
        drift = length((control - base) @ frame[:2].T)
        report["protected_projection"] = {"view": spec["preserve_view"], "peak_mm": float(drift.max())}
    return control[ids], report
