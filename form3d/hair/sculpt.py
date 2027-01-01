"""Local edits on an existing solid. No re-lofting, new roots or cuts."""

from dataclasses import replace

import igl
import numpy as np
from scipy.sparse import eye
from scipy.sparse.csgraph import dijkstra
from scipy.sparse.linalg import spsolve
from scipy.spatial import cKDTree

from ..editing import check_update
from ..validation import fields, positive, require
from . import drawing, workbench
from .geometry import length, smoother


def _crease(cam, part, other, spec, radius, weight):
    fields(spec, "kind path_px radius_mm depth_mm")
    depth = positive(spec["depth_mm"], "depth_mm")
    xy = drawing.path(cam, spec["path_px"], 2)
    z, count = drawing.depths(cam, part, xy)
    occluder, names = drawing.nearest(cam, other, xy)
    valid = (count > 0) & (count % 2 == 0) & (z[:, 0] + 1.0e-5 < occluder)
    if not valid.all():
        i = np.flatnonzero(~valid)[0]
        require(
            False,
            "压纹必须画在可见的实面内，不能跨过缺口或遮挡",
            "surface",
            pixel=xy[i].tolist(),
            other=names[i],
        )
    pitch = drawing.pitch(cam)
    axis = cam.axes[2]
    # A nearby hook may project inside the brush on the other side of a
    # slot. Keep the brush local along the mesh as well as in the image.
    stroke = (
        cam.center
        + ((xy - (np.array(cam.size) - 1) / 2) * [1, -1] * pitch) @ cam.axes[:2]
        + (cam.half[2] - z[:, 0])[:, None] * axis
    )
    seeds = np.unique(cKDTree(part.v).query(stroke)[1])
    distance = dijkstra(
        part.graph, directed=False, indices=seeds, min_only=True, limit=radius
    )
    weight = weight * smoother((radius - distance) / (0.35 * radius))
    # Only the outer skin is editable. A silhouette vertex is shared by a
    # front and a back face and must not move, even on a folded lock.
    a, b, c = part.v[part.f].transpose(1, 0, 2)
    toward = np.cross(b - a, c - a) @ axis
    mask = weight > 0
    mask[part.f[toward >= 0]] = False
    opposite = weight > 0
    opposite[part.f[toward <= 0]] = False
    ids = np.flatnonzero(mask | opposite)
    uv = drawing.project(cam, part.v[ids])
    mid = (xy[:-1] + xy[1:]) * 0.5
    segments = cKDTree(mid)
    dist, _ = segments.query(uv)
    local = (dist * pitch < radius + 0.25 * pitch) & np.all(
        (uv >= 0) & (uv < cam.size), axis=1
    )
    uv, ids = uv[local], ids[local]
    require(len(ids), "笔画范围内没有可编辑顶点", "surface")
    # Exact segment distance and arclength prevent a row of dimples when
    # pixels are large compared with the radius.
    steps = np.diff(xy, axis=0)
    s = np.r_[0.0, np.cumsum(length(steps))]
    nearest = segments.query(uv, k=list(range(1, min(6, len(mid)) + 1)))[1]
    d = uv[:, None] - xy[nearest]
    tangent = steps[nearest]
    u = np.clip((d * tangent).sum(2) / (tangent * tangent).sum(2), 0, 1)
    distances = length(d - u[..., None] * tangent)
    pick = (np.arange(len(ids)), distances.argmin(1))
    across = distances[pick] * pitch / radius
    along = s[nearest[pick]] + u[pick] * length(tangent[pick])
    end = np.minimum(along, s[-1] - along) / min(0.45 * s[-1], radius / pitch)
    amount = depth * smoother(end) * (1 - smoother(across)) * weight[ids]
    v = part.v[ids]
    # Cast from just outside the vertex in both directions. This avoids
    # losing a hit where several incident triangles share precisely one ray.
    eps = 1.0e-5

    def first(sign):
        direction = axis * sign
        hits = part.tree.intersect_ray(
            part.v, part.f, v + eps * direction, np.tile(direction, (len(v), 1))
        )
        return np.array(
            [min((h[1] + eps for h in row), default=np.inf) for row in hits]
        )

    inward, outward = first(-1), first(1)
    other_z, _ = drawing.nearest(cam, other, uv)
    exposed = (
        np.isinf(outward)
        & np.isfinite(inward)
        & (cam.half[2] - (v - cam.center) @ axis + eps < other_z)
    )
    # Keep material behind every touched vertex. A subsequent full mesh
    # collision check also covers the triangles between those samples.
    delta = np.where(exposed, np.minimum(amount, 0.75 * inward), 0)
    moved = part.v.copy()
    moved[ids] -= delta[:, None] * axis
    return part.updated(moved), {"limited": int((exposed & (delta < amount)).sum())}


def _outline(cam, part, other, spec, radius, weight):
    fields(spec, "kind path_px radius_mm outward search_px tolerance_px")
    tol = positive(spec["tolerance_px"], "tolerance_px")
    pitch = drawing.pitch(cam)
    xy = drawing.path(cam, spec["path_px"], 2, step=max(0.5, radius / (5 * pitch)))
    require(len(xy) <= 1024, "请按转向拆分轮廓")

    def trace(p, points):
        valid, error, normal, xyz, blocked = drawing.outline(
            cam, p, other, points, spec
        )
        if not valid.all():
            i = np.flatnonzero(~valid)[0]
            require(
                False,
                "找不到唯一可见的外缘，请检查方向、遮挡和搜索范围",
                "outline",
                pixel=points[i].tolist(),
                other=blocked[i],
            )
        return error, normal, xyz

    def kernel(a, b):
        matrix = a.sparse_distance_matrix(b, radius, output_type="coo_matrix").tocsr()
        d = matrix.data / radius
        matrix.data = (1 - d) ** 4 * (4 * d + 1)
        return matrix

    # Smooth compact displacement in 3D, fitted to the measured silhouette
    # rather than to a control cage. Suppress transfer across nearby folds.
    full = drawing.path(cam, spec["path_px"], 2)
    initial = float(abs(trace(part, full)[0]).max())
    for i in range(4):
        err, normal, points = trace(part, xy)
        if abs(err).max() <= tol * 0.5 and (i or initial <= tol):
            break
        knots = cKDTree(points)
        mesh = cKDTree(part.v)
        seeds = np.unique(mesh.query(points)[1])
        distances = dijkstra(
            part.graph, directed=False, indices=seeds, min_only=True, limit=radius
        )
        strength = weight * smoother((radius - distances) / (0.35 * radius))
        fit = kernel(knots, knots) + 0.002 * eye(len(points), format="csr")
        offset = kernel(mesh, knots) @ spsolve(fit, -err * pitch)
        axis = (normal * [1, -1]) @ cam.axes[:2]
        part = part.updated(part.v + (offset * strength)[:, None] * axis)
    after = abs(trace(part, full)[0])
    worst = int(after.argmax())
    require(
        after[worst] <= tol,
        "实面外缘仍超出指定误差，未保存候选",
        "outline",
        peak_px=float(after[worst]),
        pixel=full[worst].tolist(),
    )
    return part, {
        "before_px": initial,
        "after_px": float(after[worst]),
        "samples": len(full),
    }


def _follow_ribbons(before, scene, original, moved, start, limit):
    """Transfer local deltas to the owning lock's strips, leaving their offsets intact."""
    changes = {}
    for name in original.origin.get("layers", []):
        p = before[name]
        require(
            p.origin.get("owner") == original.name
            and p.origin.get("kind") == "hair_ribbon"
            and not p.locked
            and p.skin is None
            and p.morphs is None,
            "不能单独移动已绑定、锁定或属于其他束的发片",
        )
        flow = workbench.flow(p)
        require(flow is not None, "所属发片没有发流进度")
        free = np.flatnonzero(flow > start + 1.0e-7)
        v = p.v.copy()
        if len(free):
            _, faces, closest = igl.point_mesh_squared_distance(
                v[free], original.v, original.f
            )
            tri = original.f[faces.ravel()]
            bary = igl.barycentric_coordinates(
                closest, *original.v[tri].transpose(1, 0, 2)
            )
            shift = np.einsum("ij,ijk->ik", bary, (moved.v - original.v)[tri])
            v[free] += shift
        candidate = p.updated(v)
        changes[name] = check_update(p, candidate, limit)
        if changes[name]["moved"]:
            scene[name] = candidate
    return changes


def edit(db, q, baseline):
    base, key = q["base"], q["part"]
    before = db.scene(base)
    original = part = before[key]
    meta = part.origin or {}
    require(
        meta.get("kind") in ("hair_wall", "hair_sweep", "hair_web")
        and not part.locked
        and part.skin is None
        and part.morphs is None
        and part.shading is None,
        "请选择未锁定、未绑定且使用几何法线的实体发束",
    )
    start = q["from_flow"]
    require(
        type(start) in (int, float) and 0 <= start < 1,
        "from_flow 需在 0 到 1 之间，不含 1",
    )
    limit = positive(q["limit_mm"], "limit_mm")
    other = drawing.others(before, part, q)
    cam = drawing.camera(q["camera"], {p.name: p for p in [part, *other]})
    t = workbench.flow(part)
    require(t is not None, "发束缺少根到梢的进度")
    weight = smoother((t - start - 1.0e-7) / min(0.05, (1 - start) * 0.5))
    strokes = q["strokes"]
    require(
        isinstance(strokes, list) and 1 <= len(strokes) <= 32, "需要 1 至 32 条局部线"
    )
    changes = []
    for spec in strokes:
        kind = spec["kind"]
        require(kind in ("crease", "outline"), "请区分表面压纹 crease 和外轮廓 outline")
        radius = positive(spec["radius_mm"], "radius_mm")
        fn = _crease if kind == "crease" else _outline
        new, report = fn(cam, part, other, spec, radius, weight)
        change = check_update(part, new, limit)
        require(
            change["moved"], "没有发生位移，请检查选区、网格密度和目标误差", "unchanged"
        )
        changes.append(dict(kind=kind, **change, **report))
        part = new
    total = check_update(original, part, limit)
    # A later stroke can perturb an earlier one. Report the saved surface,
    # not an intermediate success, and reject incompatible silhouettes.
    for i, spec in enumerate(strokes[:-1]):
        if spec["kind"] == "outline" and any(
            s["kind"] == "outline" for s in strokes[i + 1 :]
        ):
            check = {k: v for k, v in spec.items() if k != "radius_mm"}
            result = drawing.measure(
                {**before, key: part},
                dict(check, part=key, camera=q["camera"], against=q.get("against", [])),
            )
            require(
                result["passed"],
                "后续笔画破坏了先前的外缘",
                "outline",
                stroke=i,
                check=result,
            )
            changes[i]["after_px"] = result["peak_px"]
    moved = (part.v != original.v).any(1)
    require(
        moved.any() and not moved[t <= start + 1.0e-7].any(),
        "未能在指定范围完成修改",
        "surface",
    )
    log = {
        "kinds": [r["kind"] for r in changes],
        "flow": [float(t[moved].min()), float(t[moved].max())],
    }
    part = replace(part, origin=dict(meta, sculpts=[*meta.get("sculpts", []), log]))
    scene = {**before, key: part}
    layers = _follow_ribbons(before, scene, original, part, start, limit)
    checks = drawing.review(scene, q["checks"], before, True) if "checks" in q else {}
    info = {
        "op": "hair_sculpt",
        "request": q,
        "label": q.get("label", ""),
        "rebuild_from": baseline,
        "reads": sorted(
            set(layers)
            | {p.name for p in other}
            | (drawing.reads(q.get("checks", []), scene) - {key})
        ),
    }
    return dict(
        db.save(base, scene, info),
        baseline=baseline,
        strokes=changes,
        checks=checks,
        change=total,
        flow=log["flow"],
        layers=layers,
    )
