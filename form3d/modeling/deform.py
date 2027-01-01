"""Rotation-aware differential editing on a local submesh. All solves use millimetres."""

from dataclasses import replace
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import splu
from scipy.sparse.csgraph import dijkstra

from ..validation import require, fields, vec, positive
from ..geometry import basis
from .selectors import ids, turn

OPTIONS = (
    "part vertices pins pins_mm radius_mm handles features preserve_view "
    "iterations rigidity detail smooth fidelity fairing limit_mm scales transfer_expressions"
)


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-14)


def polar(a):
    u, _, vt = np.linalg.svd(a)
    u[:, :, 2] *= np.where(np.linalg.det(u @ vt) < 0, -1.0, 1.0)[:, None]
    return u @ vt


def incidence(i, j, n):
    rows = np.arange(len(i))
    return sparse.csr_matrix(
        (np.tile([1.0, -1.0], len(i)), (np.repeat(rows, 2), np.column_stack([i, j]).ravel())),
        shape=(len(i), n),
    )


def targets(p, r):
    controls = {}
    for h in r.get("handles", []):
        fields(h, "vertex vertices at_mm delta_mm to_mm")
        require(
            sum(k in h for k in ("vertex", "vertices", "at_mm")) == 1, "控制柄需要顶点、顶点组或空间位置"
        )
        if "at_mm" in h:
            vs = [int(np.argmin(np.linalg.norm(p.v - vec(h["at_mm"]), axis=1)))]
        else:
            vs = ids(h if "vertices" in h else {"vertices": [h["vertex"]]}, len(p.v))
        require(("delta_mm" in h) != ("to_mm" in h), "请指定相对位移或目标坐标")
        delta = vec(h["delta_mm"]) if "delta_mm" in h else vec(h["to_mm"]) - p.v[vs].mean(axis=0)
        for index in vs:
            new = p.v[index] + delta
            require(
                index not in controls or np.allclose(controls[index], new, rtol=0, atol=1.0e-7),
                "同一顶点收到互斥目标",
                "conflict",
                vertex=int(index),
            )
            controls[int(index)] = new
    return controls


def pinned(p, r, state):
    fixed = set(ids(r, len(p.v), "pins").tolist()) if r.get("pins") else set()
    for point in r.get("pins_mm", []):
        fixed.add(int(np.argmin(np.linalg.norm(p.v - vec(point), axis=1))))
    for g in state.get("guards", {}).values():
        if g["part"] != p.name or "view" in g or g.get("max_mm", 0) or "vertices" not in g:
            continue
        if "max_mm" in g or not {"max_stretch", "max_turn_deg", "against"} & g.keys():
            fixed.update(g["vertices"])
    return fixed


def deform(p, r, controls, state=None):
    require(not p.locked, "部件已锁定", "locked", part=p.name)
    require(p.guide is None, "带参数引导的发束请先使用发束编辑或转换为静态网格", "mapping", part=p.name)
    fixed = pinned(p, r, state or {})
    n = len(p.v)
    active = np.ones(n, bool)
    if "vertices" in r:
        active[:] = False
        active[ids(r, n)] = True
    handle = np.asarray(list(controls), dtype=int)
    if "radius_mm" in r:
        require(len(handle), "局部半径需要控制点")
        radius = positive(r["radius_mm"], "radius_mm")
        distance = dijkstra(p.graph, directed=False, indices=handle, min_only=True, limit=radius)
        active &= distance < radius
    if fixed:
        active[list(fixed)] = False
    moving = [
        int(k) for k, v in controls.items() if not active[k] and np.linalg.norm(p.v[k] - v) > 1.0e-7
    ]
    require(not moving, "移动目标落在固定区域", "conflict", vertices=moving)
    require(active.any(), "没有可编辑顶点")
    smooth, detail, rigidity, fairing, fidelity = [
        float(r.get(k, v))
        for k, v in (
            ("smooth", 0.0),
            ("detail", 1.0),
            ("rigidity", 1.0),
            ("fairing", 0.15),
            ("fidelity", 0.005),
        )
    ]
    require(
        all(0 <= a <= 1.0e6 for a in (smooth, detail, rigidity, fairing, fidelity))
        and detail <= 1
        and (smooth + rigidity + fairing) > 0,
        "无效的保形或光顺强度",
    )
    steps = r.get("iterations", 5)
    require(type(steps) is int and 1 <= steps <= 80, "迭代次数需为 1–80")
    # Keep a full one-ring of fixed vertices to transmit boundary rotations.
    i, j = p.graph.nonzero()
    mask = active[i] | active[j]
    i, j = i[mask], j[mask]
    vertices = np.unique(np.r_[i, j])
    require(len(i) and np.isin(handle, vertices).all(), "孤立控制点没有相邻网格边")
    local = np.full(n, -1, int)
    local[vertices] = np.arange(len(vertices))
    a, b = local[i], local[j]
    v = p.v[vertices]
    m = len(v)
    edge = incidence(a, b, m)
    original = edge @ v
    lengths = np.linalg.norm(original, axis=1)
    require(np.all(lengths > 1.0e-10), "选区存在零长度边")
    weights = np.clip(np.median(lengths) / lengths, 0.1, 10.0)
    adj = abs(edge)
    lap = edge.T @ sparse.diags(weights) @ edge
    avg = sparse.diags(1.0 / lap.diagonal()) @ lap
    # Endpoint curvature and differential details are separately controllable.
    curve = []
    features = []
    for spec in r.get("features", []):
        fields(spec, "vertices weight smooth max_turn_deg")
        path = ids(spec, n, minimum=3)
        features.append((spec, path))
        for triple in np.lib.stride_tricks.sliding_window_view(path, 3):
            if np.any(local[triple] < 0):
                continue
            x, y, z = local[triple]
            u, w = np.linalg.norm(v[x] - v[y]), np.linalg.norm(v[z] - v[y])
            require(u + w > 1.0e-10, "无效特征线")
            curve.append(
                (
                    [x, y, z],
                    [w / (u + w), -1, u / (u + w)],
                    positive(spec.get("weight", 10.0), "weight"),
                    0.0 if spec.get("smooth") else 1.0,
                )
            )
    if curve:
        C = sparse.csr_matrix(
            (
                np.asarray([e[1] for e in curve]).ravel(),
                (np.repeat(np.arange(len(curve)), 3), np.asarray([e[0] for e in curve]).ravel()),
            ),
            shape=(len(curve), m),
        )
        Ct = C.T @ sparse.diags([e[2] for e in curve])
        cd = (C @ v) * np.array([e[3] for e in curve])[:, None]
    rest = avg @ v
    # Split the rest surface into successively coarser Laplacian bands.
    # Dirichlet controls and rotations are applied to the recomposed detail field.
    if "scales" in r:
        low = v.copy()
        bands = np.zeros_like(low)
        for spec in r["scales"]:
            fields(spec, "passes gain")
            passes = spec["passes"]
            gain = spec["gain"]
            require(type(passes) is int and 1 <= passes <= 100 and 0 <= gain <= 3, "细节尺度范围无效")
            hi = low
            for _ in range(passes):
                low = low - 0.4 * (avg @ low)
            bands += gain * (hi - low)
        rest = avg @ (bands + low)
    # Laplacian fairing on the displacement retains small, authored folds.
    matrix = rigidity * lap + (smooth + fairing) * (avg.T @ avg) + sparse.eye(m) * max(fidelity, 1.0e-9)
    if curve:
        matrix += Ct @ C
    free = active[vertices].copy()
    free[local[handle]] = False
    x = v.copy()
    axis = None
    if "preserve_view" in r:
        axis = basis(r["preserve_view"])[2]
    for k, target in controls.items():
        d = target - p.v[k]
        if axis is not None:
            require(
                np.linalg.norm(d - axis * (d @ axis)) < 1.0e-6,
                "目标违反视图保护",
                "conflict",
                vertex=int(k),
            )
        x[local[k]] = target
    if free.any():
        solve = splu(matrix.tocsr()[free][:, free].tocsc())
        constant = matrix.tocsr()[free][:, ~free] @ x[~free]
    weighted = edge.T @ sparse.diags(weights)

    def rotations():
        cov = (edge @ x)[:, :, None] * original[:, None, :] * weights[:, None, None]
        return polar((adj.T @ cov.reshape(-1, 9)).reshape(-1, 3, 3))

    for _ in range(steps if free.any() else 0):
        rot = rotations()
        local_edges = np.einsum("ijk,ik->ij", 0.5 * (rot[a] + rot[b]), original)
        rhs = rigidity * (weighted @ local_edges) + max(fidelity, 1.0e-9) * v
        rhs += fairing * detail * (avg.T @ np.einsum("ijk,ik->ij", rot, rest))
        if curve:
            rhs += Ct @ np.einsum("ijk,ik->ij", rot[[e[0][1] for e in curve]], cd)
        next_x = solve.solve(rhs[free] - constant)
        if axis is not None:
            next_x = v[free] + ((next_x - v[free]) @ axis)[:, None] * axis
        diff = float(np.max(np.linalg.norm(next_x - x[free], axis=1)))
        x[free] = next_x
        if diff < 1.0e-7:
            break
    out = p.v.copy()
    out[vertices] = x
    dv = np.linalg.norm(out - p.v, axis=1)
    require(np.isfinite(dv).all(), "求解未收敛", "geometry")
    if "limit_mm" in r:
        require(
            dv.max() <= positive(r["limit_mm"], "limit_mm") + 1.0e-7,
            "位移超过上限",
            "constraint",
            peak_mm=float(dv.max()),
            vertex=int(dv.argmax()),
        )
    faces = p.f[active[p.f].any(axis=1)]

    def normals(pos):
        x, y, z = pos[faces].transpose(1, 0, 2)
        return np.cross(y - x, z - x)

    before, after = normals(p.v), normals(out)
    rotation = rotations()
    expected = before.copy()
    if np.any((before * after).sum(1) <= 0):
        rot = np.tile(np.eye(3), (n, 1, 1))
        rot[vertices] = rotation
        expected = np.einsum("ijk,ik->ij", rot[faces].mean(axis=1), before)
    bad = np.where(
        (np.linalg.norm(before, axis=1) > 1e-10)
        & (((expected * after).sum(1) <= 0) | (np.linalg.norm(after, axis=1) < 1e-10))
    )[0]
    require(
        not len(bad),
        "局部变形导致翻面或坍缩",
        "geometry",
        count=len(bad),
        triangles=faces[bad[:8]].tolist(),
    )
    feature_metrics = []
    for spec, path in features:
        peak = float(turn(out[path]).max())
        require(
            peak <= spec.get("max_turn_deg", 180) + 1.0e-6, "特征线转折过大", "constraint", turn_deg=peak
        )
        feature_metrics.append(dict(before_deg=float(turn(p.v[path]).max()), after_deg=peak))
    attrs = {}
    if p.shading is not None:
        shade = p.shading.copy()
        shade[vertices] = np.einsum("ijk,ik->ij", rotation, p.shading[vertices])
        attrs["shading"] = shade
    if p.morphs is not None and r.get("transfer_expressions", True):
        morphs = p.morphs.copy()
        morphs[:, vertices] = np.einsum("ijk,mik->mij", rotation, morphs[:, vertices])
        attrs["morphs"] = morphs
    result = replace(p, v=out, **attrs)
    metrics = dict(
        moved=int(np.count_nonzero(dv > 1.0e-7)),
        peak_mm=float(dv.max()),
        edge_strain=float(np.max(abs(np.linalg.norm(edge @ x, axis=1) / lengths - 1))),
        features=feature_metrics,
    )
    if axis is not None:
        metrics["protected_mm"] = float(
            np.linalg.norm((out - p.v) @ basis(r["preserve_view"])[:2].T, axis=1).max()
        )
    return result, metrics, (vertices, rotation)


def edit(ctx, r, controls=None):
    p = ctx.part(r["part"])
    if controls is None:
        fields(r, "kind " + OPTIONS)
        controls = targets(p, r)
    new, report, (vertices, rot) = deform(p, r, controls, ctx.state)
    if r.get("transfer_expressions", True):
        local = dict(zip(vertices, rot))
        for spec in ctx.design.get("targets", {}).values():
            if spec["part"] == p.name:
                if spec.get("shape"):
                    from ..performance import shape_values

                    delta = np.array(shape_values(p, spec), float)
                    active = np.flatnonzero(np.any(delta != 0, axis=1))
                    spec.pop("shape")
                    spec["deltas"] = {str(k): delta[k].tolist() for k in active} or {"0": [0, 0, 0]}
                for k, v in spec.get("deltas", {}).items():
                    if int(k) in local:
                        spec["deltas"][k] = (local[int(k)] @ vec(v)).tolist()
    ctx.scene[p.name] = new
    return dict(part=p.name, **report)
