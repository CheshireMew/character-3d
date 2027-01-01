"""Refit editable material-space controls against visible, final mesh silhouettes."""

from copy import deepcopy

import numpy as np
from scipy.spatial import cKDTree

from .designer_axis_flow import scalar
from .designer_axis_path import along
from .designer_axis_types import identifier, vector
from .designer_axis_document import resolve
from .geometry import Part, basis
from .validation import Problem, fields, require
from .hair.geometry import length


def references(doc, spec):
    from PIL import Image

    fields(spec, "targets images snapPx limitMm iterations")
    targets = spec.get("targets")
    require(
        isinstance(targets, list) and 1 <= len(targets) <= 128,
        "拟合需要 1 到 128 组目标",
    )
    images = spec.get("images", {})
    fields(images, "front back side")
    frames = {"front": "frame", "back": "backFrame", "side": "sideFrame"}
    snap = scalar(spec, "snapPx", 5, 0, 30)
    ink = {}
    for view, file in images.items():
        require(isinstance(file, str), "参考图需要文件路径")
        with Image.open(file) as image:
            require(max(image.size) <= 8192, "参考图长边不能超过 8192 像素")
            rgb = np.asarray(image.convert("RGBA"))
            # Black ink only. Colored annotations must never become guides.
            ink[view] = (
                (rgb[:, :, :3].max(2) < 160)
                & (np.ptp(rgb[:, :, :3], axis=2) < 30)
                & (rgb[:, :, 3] > 150)
            )
    rows = []
    for target in targets:
        fields(target, "id view points span weight tip fork holdout")
        view = target.get("view")
        require(view in frames and frames[view] in doc, "每个目标视图都需要相机标定")
        camera = doc[frames[view]]
        points = target.get("points")
        require(
            isinstance(points, list)
            and 1 <= len(points) <= 256
            and all(vector(p, 2) for p in points),
            "points 需要参考图上的 [x,y] 数组",
        )
        require(identifier(target.get("id")), "目标缺少发面编号")
        if "tip" in target or "fork" in target:
            require(
                len(points) == 1 and ("fork" in target) != ("tip" in target),
                "发尖或切口需要单个标记",
            )
        require(type(target.get("holdout", False)) is bool, "holdout 需要布尔值")
        span = target.get("span", [0, 1])
        require(
            vector(span, 2) and 0 <= span[0] < span[1] <= 1,
            "span 是 0 到 1 内的可见区段",
        )
        points = np.asarray(points, float)
        snapped = 0
        if view in ink and snap:
            mask = ink[view]
            for point in points:
                x, y = point
                require(
                    0 <= x < mask.shape[1] and 0 <= y < mask.shape[0], "标记超出参考图"
                )
                i, j = max(0, int(x - snap)), max(0, int(y - snap))
                yy, xx = np.where(mask[j : int(y + snap) + 1, i : int(x + snap) + 1])
                dist = np.hypot(xx + i - x, yy + j - y)
                if len(dist) and dist.min() <= snap:
                    ix = dist.argmin()
                    point[:] = [xx[ix] + i, yy[ix] + j]
                    snapped += 1
        matrix = basis(view)
        pixels = camera["pixelsPerMm"]
        xy = (points - camera["origin"]) * [1, -1] / pixels
        rows.append(
            dict(
                target,
                xy=xy,
                plane=matrix[:2],
                origin=camera["origin"],
                scale=np.array([pixels, -pixels]),
                normal=matrix[2],
                span=span,
                weight=scalar(target, "weight", 1, 0.001, 100),
                snapped=snapped,
            )
        )
    return rows


def surface_samples(part, uv, n, scene):
    # A face edge is a candidate if its incident normals disagree in sign.
    front = part.f[
        (
            np.cross(
                part.v[part.f[:, 1]] - part.v[part.f[:, 0]],
                part.v[part.f[:, 2]] - part.v[part.f[:, 0]],
            )
            @ n
        )
        > 0
    ]
    links, count = np.unique(
        np.sort(front[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1),
        axis=0,
        return_counts=True,
    )
    i, j = links[count == 1].T
    steps = np.maximum(1, np.ceil(length(part.v[i] - part.v[j]) / 0.4).astype(int))
    ix = np.repeat(np.arange(len(i)), steps)
    a, b = i[ix], j[ix]
    t = (
        (np.arange(len(ix)) - np.repeat(np.cumsum(steps) - steps, steps) + 0.5)
        / steps[ix]
    )[:, None]
    xyz = part.v[a] * (1 - t) + part.v[b] * t
    coord = uv[a] * (1 - t) + uv[b] * t
    visible = exposed(scene, xyz, n)
    return xyz[visible], coord[visible]


def exposed(scene, xyz, n):
    if not len(xyz):
        return np.zeros(0, bool)
    hit, _, _ = scene.tree.intersect_ray_first(
        scene.v, scene.f, xyz + 0.025 * n, np.tile(n, (len(xyz), 1))
    )
    return hit < 0


def measure(rows, geometry, model, head):
    vertices, triangles = [], []
    offset = 0
    for part in [*model.values(), *head.values()]:
        vertices.append(part.v)
        triangles.append(part.f + offset)
        offset += len(part.v)
    scene = Part("scene", np.vstack(vertices), np.vstack(triangles))
    observations, cache, reports = {}, {}, []
    costs = []
    for item in rows:
        name = item["id"]
        require(name in geometry, f"找不到可拟合发面 {name}")
        panel, net = geometry[name]
        part = model["hair." + name]
        view = item["view"]
        matrix = item["plane"]
        n = item["normal"]
        xy = item["xy"]
        key = (name, view)
        if "tip" in item or "fork" in item:
            if "tip" in item:
                require(item["tip"] in panel.ids, "未知发尖")
                indices = [net.tails[panel.ids.index(item["tip"])][1]]
            else:
                k = item["fork"]
                require(type(k) is int and 0 <= k < len(net.forks), "切口索引超出范围")
                indices = net.forks[k]
            xyz = part.v[indices]
            coords = net.uv[indices]
            mask = exposed(scene, xyz, n)
        else:
            if key not in cache:
                cache[key] = surface_samples(part, net.uv, n, scene)
            xyz, coords = cache[key]
            lo, hi = item["span"]
            mask = (coords[:, 1] >= lo) & (coords[:, 1] <= hi)
        require(
            mask.any(),
            f"{view} 中 {name} 指定区段被遮挡或没有轮廓，无法拟合",
            "occluded",
        )
        pos = xyz[mask] @ matrix.T
        dist, idx = cKDTree(pos).query(xy)
        diff = xy - pos[idx]
        u, t = coords[mask][idx].T
        hold = item.get("holdout", False)
        reports.append(
            {
                "id": name,
                "view": view,
                "points": len(xy),
                "snapped": item["snapped"],
                "holdout": hold,
                "nearestPx": (pos[idx] * item["scale"] + item["origin"])
                .round(1)
                .tolist(),
                "boundsPx": np.sort(
                    np.array([pos.min(0), pos.max(0)]) * item["scale"] + item["origin"],
                    axis=0,
                )
                .round(1)
                .tolist(),
                "rmsMm": round(float(np.mean(dist**2) ** 0.5), 3),
                "worstMm": round(float(dist.max()), 3),
            }
        )
        if hold:
            continue
        costs.extend(zip(dist**2, np.full(len(dist), item["weight"])))
        hand = panel.course.hand
        src = name.removesuffix(".mirror") if getattr(panel, "hand", 1) < 0 else name
        c, w = panel.envelope(t)
        z = panel.surface.top - t * panel.drop

        # Linearize the width of the real cross section in its local frame.
        right = panel.course.apply(np.c_[c + 0.5, np.zeros_like(c), z], t)
        left = panel.course.apply(np.c_[c - 0.5, np.zeros_like(c), z], t)
        width = (right - left) * ((u - 0.5) * w)[:, None]
        jac = np.zeros((len(t), 2, 4))
        jac[:, :, :3] = matrix * hand
        jac[:, :, 3] = width @ matrix.T
        observations.setdefault(src, []).append((t, jac, diff, item["weight"]))
    require(costs, "至少一个目标需参与拟合")
    loss, weight = np.asarray(costs).T
    return float(np.average(loss, weights=weight) ** 0.5), observations, reports


def proposal(doc, obs, strength, limit, originals):
    result = deepcopy(doc)
    for row in result["axes"]:
        if row["id"] not in obs:
            continue
        flow = row["flow"]
        prev = np.asarray(flow.get("adjust", np.zeros((7, 4))), float)
        base = originals.setdefault(row["id"], prev.copy())
        count = len(prev)
        # Fixed inlet, smooth distributed corrections, bounded tip and width.
        scale = np.array([1, 1, 1, 0.035])
        mat, rhs = [], []
        for t, jac, diff, w in obs[row["id"]]:
            basis = along(t, np.eye(count))[:, 1:]
            reg = np.sqrt(w / np.maximum(1.0, length(diff) / 6))
            mat.append(
                (
                    basis[:, None, :, None]
                    * jac[:, :, None, :]
                    * scale
                    * reg[:, None, None, None]
                ).reshape(2 * len(t), -1)
            )
            rhs.append((reg[:, None] * diff).ravel())
        A = np.vstack(mat)
        y = np.hstack(rhs)
        D = np.kron(np.diff(np.eye(count), n=2, axis=0)[:, 1:], np.eye(4))
        x = np.linalg.solve(
            A.T @ A + 0.36 * D.T @ D + 0.055 * np.eye(A.shape[1]), A.T @ y
        )
        change = prev - base
        change[1:] += strength * x.reshape(count - 1, 4) * scale
        change[:, :3] *= np.minimum(
            1.0, limit / np.maximum(length(change[:, :3]), 1e-8)
        )[:, None]
        change[:, 3] = np.clip(change[:, 3], -0.32, 0.32)
        out = base + change
        out[:, 3] = np.clip(out[:, 3], -0.79, 0.79)
        flow["adjust"] = out.round(5).tolist()
    return result


def refine(doc, spec, head, sections):
    from .designer_panel_build import make

    rows = references(doc, spec)
    limit = scalar(spec, "limitMm", 8, 0.01, 50)
    iterations = spec.get("iterations", 2)
    require(
        type(iterations) is int and 0 <= iterations <= 8, "iterations 范围是 0 到 8"
    )
    strict = doc["layout"].get("guard", {}).get("strict", False)

    def build(source):
        state = {}
        layout = deepcopy(source["layout"])
        layout.setdefault("guard", {})["strict"] = False
        logical={}
        result = make(resolve(source), layout, sections, head, tracking=state, measurement=logical)
        return result, measure(rows, state, logical, head)

    result, (err, obs, before) = build(doc)
    report = {"beforeMm": round(err, 3), "before": before, "attempts": []}
    best, after, originals = doc, before, {}
    gain = 0.86
    for _ in range(iterations):
        if err < 0.05:
            break
        step = proposal(best, obs, gain, limit, originals)
        try:
            nxt, (value, controls, measurements) = build(step)
        except Problem as exc:
            report["attempts"].append({"accepted": False, "reason": str(exc)})
            gain *= 0.45
            continue
        issues = nxt[2]["guard"]["issues"]
        ok = value + 0.0001 < err and (
            not strict or not issues or len(issues) < len(result[2]["guard"]["issues"])
        )
        report["attempts"].append(
            {"accepted": ok, "rmsMm": round(value, 3), "issues": issues}
        )
        if ok:
            result, best, err, obs, after = nxt, step, value, controls, measurements
        else:
            gain *= 0.45
    require(
        not strict or result[2]["guard"]["passed"],
        "；".join(result[2]["guard"]["issues"]),
        "shape",
        guard=result[2]["guard"],
    )
    patch = [
        {"id": b["id"], "flow": {"adjust": b["flow"]["adjust"]}}
        for a, b in zip(doc["axes"], best["axes"])
        if a != b
    ]
    result[2]["fit"] = dict(report, afterMm=round(err, 3), after=after, patch=patch)
    return result
