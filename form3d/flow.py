"""Lift orthographic HairLab strokes into individually surfaced locks."""

import json
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.linalg import solve
from scipy.ndimage import gaussian_filter, gaussian_filter1d
from scipy.spatial import cKDTree

from scripts.hairlab.geometry import Lock, arc, basis, ease, interp, length, unit

from .geometry import Part, fields, loft, positive, require, vec
from .hair import as_lock, collection, guide_data, styled, verify


def smooth(points, n, sigma):
    """A fair curve through visible intervals, including their occluded continuation."""
    p = np.asarray(points, float)
    require(p.ndim == 2 and len(p) >= 2 and np.isfinite(p).all(), "路径至少需要两个有效控制点")
    require((length(np.diff(p, axis=0)) > 1.0e-7).all(), "相邻路径控制点不能重合")
    u = np.linspace(0.0, 1.0, 3 * n)
    a = CubicSpline(arc(p), p, bc_type="natural")(u)
    extend = np.vstack((2 * a[0] - a[:0:-1], a, 2 * a[-1] - a[-2::-1]))
    a = gaussian_filter1d(extend, sigma * len(u), axis=0)[len(a) - 1 : 2 * len(a) - 1]
    return CubicSpline(arc(a), a, bc_type="natural")(np.linspace(0.0, 1.0, n))


def chart(view, plan, name, row, n):
    """Camera looks along -Y. The drawing pins XZ, the head profile supplies initial depth."""
    if "route_mm" in row:
        p = smooth(row["route_mm"], n, 0.035)
        return p, unit(np.c_[p[:, :2], np.maximum(p[:, 2] - 40.0, 0.0) * 1.42])
    knots = []
    for item in row.get("path", [name]):
        if isinstance(item, list):
            knots.append(item)
        else:
            key, _, interval = item.partition("/")
            stroke = [p for seg in view["locks"][key]["visible"] for p in seg]
            if interval:
                start, end = interval.split(":")
                stroke = stroke[slice(int(start) if start else None, int(end) if end else None)]
            knots.extend(stroke)
    uv = smooth(knots, n, 0.026)
    x, z = ((np.asarray(plan["origin_px"]) - uv) / plan["px_per_mm"]).T
    z += row.get("raise_mm", 0.0)
    u = np.linspace(0.0, 1.0, n)
    if "depth" in row:
        table = row["depth"]
        y = CubicSpline(np.linspace(0.0, 1.0, len(table)), table, bc_type="natural")(u)
    else:
        # Back of the skull continues into the near-vertical bob at the nape.
        r = CubicSpline(*np.asarray(plan["meridian_mm"]).T, bc_type="natural")(z)
        y = np.sqrt(np.maximum(r * r - x * x, 24.0**2))
    p = smooth(np.c_[x, y, z], n, 0.039)
    normal = unit(np.c_[p[:, :2], np.maximum(p[:, 2] - 40.0, 0.0) * 1.42])
    if row.get("facing"):
        normal[:] = [0.0, 1.0, 0.0]
    return p, normal


def shape(p, normal, row, name):
    u = arc(p)
    t = unit(np.gradient(p, axis=0))
    width = unit(np.cross(normal, t))
    require((length(width) > 0.99).all(), f"{name} 路径与截面朝向平行，请调整深度")
    axis = width[0]
    a, b = basis(p, axis, np.zeros(len(p)))
    angles = np.unwrap(np.arctan2((width * b).sum(1), (width * a).sum(1)))
    angles = gaussian_filter1d(angles, 0.042 * len(u), mode="nearest")
    scale = interp(
        u,
        row.get(
            "profile",
            [[0.0, 0.055], [0.13, 0.62], [0.36, 1.0], [0.61, 0.94], [0.79, 0.62], [0.92, 0.23], [1.0, 0.0]],
        ),
    )[:, 0]
    wide = scale * row["width_mm"] * 0.5
    bias = row.get("bias", 0.0) * np.sin(u * np.pi)
    depth = scale**0.74 * row["depth_mm"]
    profile = np.c_[wide * (1.0 + bias), wide * (1.0 - bias), depth, np.degrees(angles)]
    require((profile[:-1, :3] > 0).all() and (profile[-1, :3] == 0).all(), f"{name} 截面无效或发尾没有收尖")
    return Lock(name, row["group"], p, profile, axis)


def solid(lock, sides, color):
    rings = lock.rings(sides)
    v, f = loft(rings[:-1], rings[-1, 0])
    meta = {
        "lock": lock.key,
        "group": lock.group,
        "axis": lock.axis.tolist(),
        "sides": sides,
        "parent": "",
        "at": None,
    }
    return Part("hair." + lock.key, v, f, color, origin=meta, guide=guide_data(lock))


def pressure(lock, normal, surfaces, gap, reach, *, both_faces=False):
    # Sample the support across the *inside* of the entire section, not just the rod.
    n = len(lock.points)
    samples = lock.rings(32)
    if not both_faces:
        samples = samples[:, 16:, :]
    start = np.ascontiguousarray((samples + normal[:, None] * reach).reshape(-1, 3))
    direction = -np.repeat(normal, samples.shape[1], axis=0)
    result = np.full(len(start), -14.0)
    end = start + direction * (reach + gap + 14.0)
    low = np.minimum(start, end).min(0)
    high = np.maximum(start, end).max(0)
    for other in surfaces:
        a, b = other.bounds
        if (a > high).any() or (b < low).any():
            continue
        f, d, _ = other.tree.intersect_ray_first(other.v, other.f, start, direction)
        np.maximum(result, np.where(f >= 0, reach + gap - d, -14.0), out=result)
    return result.reshape(n, -1).max(1)


def fair(u, offsets, span):
    """Smooth upper support in physical millimetres; preserve the clearance bound."""
    sigma = span / max(0.1, u[-1] / len(u))
    base = gaussian_filter1d(offsets, sigma, mode="nearest")
    for r in (1.5, 0.72):
        deficit = np.maximum(offsets - base, 0.0)
        envelope = (deficit * np.exp(-0.5 * ((u[:, None] - u) / (span * r)) ** 2)).max(1)
        base += gaussian_filter1d(envelope, 0.34 * sigma * r, mode="nearest") * 1.06
    return base


def seat(p, normal, row, name, support, gap):
    d = np.r_[0.0, np.cumsum(length(np.diff(p, axis=0)))]
    shift = np.zeros(len(d))
    lift = unit(normal * np.array(row.get("lift_axis", [1.0, 1.0, 1.0])))
    # Fit offset functions along arc length, not independent vertex displacements.
    for i in range(4):
        lock = shape(p + lift * shift[:, None], normal, row, name)
        add = pressure(lock, lift, support, gap, row.get("reach_mm", 70.0))
        if i > 0 and add.max() < 0.06:
            break
        target = np.maximum(add, -row.get("sink_mm", 14.0)) if i == 0 else shift + np.maximum(0.0, add)
        shift = fair(d, target, min(row.get("span", 0.076) * d[-1], 32.0))
    return shape(p + lift * shift[:, None], normal, row, name)


def reverse_load(lock, lift, support, gap, sides=16):
    """Also cast the lower layer against this lock so that narrow tips cannot fall between rays."""
    mesh = solid(lock, sides, "#777777")
    lo, hi = mesh.bounds
    cloud = []
    for ob in support:
        if (ob.bounds[0] > hi + 1.5).any() or (ob.bounds[1] < lo - 1.5).any():
            continue
        vertices = ob.v
        ids = np.flatnonzero((vertices[:, 2] >= lo[2] - 1.5) & (vertices[:, 2] <= hi[2] + 1.5))
        for j in range(2):
            ids = ids[(vertices[ids, j] >= lo[j] - 1.5) & (vertices[ids, j] <= hi[j] + 1.5)]
        if len(ids):
            cloud.append(vertices[ids])
    load = np.zeros(len(lift))
    if not cloud:
        return load
    points = np.vstack(cloud)
    distance, station = cKDTree(lock.points).query(points)
    ids = np.flatnonzero(distance < lock.profile[station, :3].max(axis=1) + 4.0)
    points, station = points[ids], station[ids]
    if not len(points):
        return load
    direction = lift[station]
    f, d, _ = mesh.tree.intersect_ray_first(mesh.v, mesh.f, points - direction * 7.0, direction)
    ids = np.flatnonzero((f >= 0) & (d < 8.6))
    if len(ids):
        tri = mesh.f[f[ids]]
        u = tri // sides
        u[tri == len(mesh.v) - 2] = 0
        u[tri == len(mesh.v) - 1] = len(lift) - 1
        row = u.min(1)
        amount = 7.0 - d[ids] + 0.86 * gap[row]
        np.maximum.at(load, row, amount)
        np.maximum.at(load, u.max(1), amount)
    return load


def fitted(u, bound, span, *, pin_root=False):
    """Smooth the support offsets with a unilateral bound at every section."""
    # Obstacle problem with a free slope at both ends. The contact set is typically small.
    h = u[-1] / (len(u) - 1)
    slope = np.diff(np.eye(len(u)), axis=0)
    bend = np.diff(slope, axis=0)
    w = 1.0 + 12.0 * np.exp(-0.5 * (u / 6.0) ** 2)
    k = span / h
    cost = np.diag(w) + (0.42 * k) ** 2 * (slope.T @ slope) + k**4 * (bend.T @ bend)
    force = w * bound
    if pin_root:
        # Exact attachment at the first admissible position. Keep its effect on the next two stations.
        force[1:] -= cost[1:, 0] * bound[0]
        cost[0, 1:] = cost[1:, 0] = 0.0
        force[0] = cost[0, 0] * bound[0]
    x = solve(cost, force, assume_a="pos")
    # Solve the dual by adding binding inequalities and dropping negative reactions.
    inv = solve(cost, np.eye(len(cost)), assume_a="pos")
    active = []
    for _ in range(len(u) * 3):
        if active:
            a = np.array(active)
            weights = solve(inv[np.ix_(a, a)], bound[a] - x[a], assume_a="pos")
            if weights.min() < -1e-7:
                active.pop(int(weights.argmin()))
                continue
            trial = x + inv[:, a] @ weights
        else:
            trial = x
        violation = bound - trial
        if violation.max() < 1.0e-7:
            return trial
        active.append(violation.argmax())
    raise ValueError("截面贴合没有收敛，请检查路径和间距")


def settle(p, normal, row, name, support, gap, options, sides):
    d = np.r_[0.0, np.cumsum(length(np.diff(p, axis=0)))]
    lift = unit(normal * np.array(row.get("lift_axis", [1.0, 1.0, 1.0])))
    k = row.get("fair_mm", min(16.0, d[-1] * 0.063))
    gap_profile = gap + (min(gap, options["root_gap_mm"]) - gap) * (1 - ease(d / options["root_span_mm"]))
    shift = np.zeros(len(p))
    old_bound = None
    for i in range(6):
        lock = shape(p + lift * shift[:, None], normal, row, name)
        delta = pressure(lock, lift, support, 0.0, row.get("reach_mm", 70.0)) + gap_profile
        if i and delta.max() < 0.105:
            delta = np.maximum(delta, reverse_load(lock, lift, support, gap_profile, sides))
            if delta.max() < 0.035:
                break
        bottom = np.maximum(shift + delta, -row.get("sink_mm", 14.0))
        if old_bound is not None:
            # Keep the known obstacle when reorienting a swept cross-section.
            bottom = np.maximum(bottom, old_bound)
        old_bound = bottom
        shift = fitted(d, bottom, k)
    return shape(p + lift * shift[:, None], normal, row, name)


def ease_root(part, weight):
    """Retaper the first bend of a shortened inner lock without moving the root or tip."""
    lock = as_lock(part)
    station = arc(lock.points)
    scale = 1.0 - weight * ease((station - 0.03) / 0.06) * (1.0 - ease((station - 0.11) / 0.09))
    profile = lock.profile.copy()
    profile[:, :3] *= scale[:, None]
    corr = lock.fit_layer.copy() if lock.fit_layer is not None else None
    if corr is not None:
        corr[:, 2:] *= scale[:, None]
    ct = None if lock.contour is None else lock.contour * scale[:, None]
    return replace(
        solid(replace(lock, profile=profile, fit_layer=corr, contour=ct), part.origin["sides"], part.color),
        origin=part.origin,
    )


def cushion(lock, support, sides, limit, gap):
    """Thicken only the underside, respecting the nearby mesh and the original silhouette."""
    rings = lock.rings(sides)
    angles = 2 * np.pi * np.arange(sides) / sides
    # Only move points facing inward. Leave both visible ridges and the tangent edges intact.
    ids = np.flatnonzero(np.sin(angles) < -1.0e-6)
    samples = np.ascontiguousarray(rings[:, ids, :].reshape(-1, 3))
    low = samples.min(0) - limit - 2.0
    high = samples.max(0) + limit + 2.0
    dist = np.full(len(samples), (limit * 2.0 + gap) ** 2)
    for other in support:
        a, b = other.bounds
        if (a > high).any() or (b < low).any():
            continue
        ds, _, _ = other.tree.squared_distance(other.v, other.f, samples)
        np.minimum(dist, ds, out=dist)
    dist = np.sqrt(dist).reshape(len(lock.points), -1)
    clearance = np.maximum(0.0, dist - gap)
    # Conservative bound per vertex. Taper with the section towards both ends.
    max_depth = np.minimum(limit, 0.85 * lock.profile[:, 2, None]) * (-np.sin(angles[ids]))[None, :]
    ds = length(np.diff(lock.points, axis=0)).mean()
    target = np.minimum(0.78 * clearance, max_depth)
    smoothed = gaussian_filter(target, (10.0 / ds, 0.74), mode="nearest")
    offset = np.minimum(np.minimum(0.70 * clearance, max_depth), smoothed)
    shape = np.zeros((len(lock.points), sides))
    shape[:, ids] = -offset
    return replace(lock, contour=shape)


def batch(parts):
    offsets = np.cumsum([0] + [len(p.v) for p in parts])
    return Part(
        "support", np.vstack([p.v for p in parts]), np.vstack([p.f + o for p, o in zip(parts, offsets)])
    )


def trim(part, start, end):
    lock = as_lock(part)
    n = round(end * len(lock.points))
    require(0 <= start < end <= 1 and n >= 8, f"{lock.key} 裁切区间无效")
    u = arc(lock.points[:n])
    taper = 1.0 - ease((u - start / end) / (1.0 - start / end))
    profile = lock.profile[:n].copy()
    profile[:, :3] *= taper[:, None]
    correction = lock.fit_layer[:n].copy() if lock.fit_layer is not None else None
    if correction is not None:
        correction[:, 2:] *= taper[:, None]
    contour = None if lock.contour is None else lock.contour[:n] * taper[:, None]
    short = replace(lock, points=lock.points[:n], profile=profile, fit_layer=correction, contour=contour)
    return replace(solid(short, part.origin["sides"], part.color), origin=part.origin)


def landmarks(view, plan):
    """Resolve strokes which continue into another lock, without inventing uncertain orders."""
    mapping = plan.get("map", {})
    marks = []
    for row in view["contacts"]:
        if row.get("over") is None or row.get("under") is None:
            continue
        a, b = (mapping.get(row[name], row[name]) for name in ("over", "under"))
        require(a != b, f"同一发束无法前后遮挡自身 {a}")
        marks.append((a, b, row["at"]))
    return marks


def layer_order(plan, fixed, marks):
    # Stable topological order. The author breaks ties only where the drawing is silent.
    needs = {k: set() for k in plan["locks"]}
    require(not fixed.intersection(needs), "新增发束与保留的 ID 重名")
    for a, b, _ in marks:
        require(
            (a in needs or a in fixed) and (b in needs or b in fixed),
            f"线稿遮挡关系缺少发束 {a} / {b}，请补全 map 或 locks",
        )
        if b in needs:
            require(a in needs, f"已保留的 {a} 不能移动到新发束 {b} 上面")
            needs[a].add(b)
    order = []
    while needs:
        ready = next((key for key, deps in needs.items() if not deps), None)
        require(ready is not None, "线稿遮挡顺序有循环，需要分段建模", cycle=list(needs))
        order.append(ready)
        needs.pop(ready)
        for deps in needs.values():
            deps.discard(ready)
    return order


def design(parts, spec, view, plan):
    from scripts.hairlab.recipes import recipe

    cfg = recipe(spec)
    center = np.asarray(spec["head"]["center"])
    kept = {
        k: replace(p, shading=None)
        for k, p in parts.items()
        if p.origin["group"] not in plan["replace"] or p.origin["lock"] in plan["keep"]
    }
    fit = plan.get("fit")
    for k, p in parts.items():
        if p.origin["lock"] in plan["crop"]:
            kept[k] = trim(p, *plan["crop"][p.origin["lock"]])
            weight = fit.get("taper_roots", {}).get(p.origin["group"]) if fit else None
            if weight:
                kept[k] = ease_root(kept[k], weight)
    fixed = {p.origin["lock"] for p in kept.values()}
    require(
        kept and all(not p.origin["parent"] or p.origin["parent"] in fixed for p in kept.values()),
        "需要保留支撑发束和它们的父束",
    )
    require(set(plan["keep"]) | set(plan["crop"]) <= fixed, "保留或裁切的发束不在输入发型内")
    supports = [batch(list(kept.values()))]
    result = dict(kept)
    for name in layer_order(plan, fixed, landmarks(view, plan)):
        row = plan["locks"][name]
        p, normal = chart(view, plan, name, row, cfg["stations"])
        gap = row.get("gap_mm", plan["gap_mm"])
        if fit:
            lock = settle(p + center, normal, row, name, supports, gap, fit, cfg["sides"])
        else:
            lock = seat(p + center, normal, row, name, supports, gap)
        if "fill_mm" in row:
            clearance = fit.get("fill_clearance_mm", gap) if fit else gap
            lock = cushion(lock, supports, cfg["sides"], row["fill_mm"], clearance)
        part = solid(lock, cfg["sides"], next(iter(parts.values())).color)
        result[part.name] = part
        supports.append(part)
    return result


def hair_document(parts, source):
    cfg = {
        k: v
        for k, v in source["recipe"].items()
        if k in {"color", "highlight", "finish", "strands", "strokes", "stations", "sides", "mounts"}
    }
    locks = {}
    for part in parts.values():
        meta = part.origin
        row = {"sampled": part.guide[:, :7].tolist(), "group": meta["group"], "axis": meta["axis"]}
        if meta["parent"]:
            row.update(parent=meta["parent"], at=meta["at"])
        locks[meta["lock"]] = row
    doc = {
        "format": 1,
        "head": source["head"],
        "recipe": dict(style="custom", **cfg),
        "locks": locks,
        "rules": [dict(r, adjust=False) for r in source["rules"]],
        "solves": [],
        "limits": source.get("limits", {}),
    }
    if "context" in source:
        doc["context"] = source["context"]
    return styled(parts, parts, doc)


def depthmap(part, xz, sign=1):
    start = (sign * part.bounds[:, 1]).max() + 1.0
    src = np.ascontiguousarray(np.c_[xz[:, 0], np.full(len(xz), sign * start), xz[:, 1]])
    di = np.tile([0.0, -sign, 0.0], (len(src), 1))
    f, t, _ = part.tree.intersect_ray_first(part.v, part.f, src, di)
    return np.where(f >= 0, start - t, np.nan)


def crossing_checks(parts, spec, marks, plan):
    center = np.asarray(spec["head"]["center"])[::2]
    all_parts = batch(list(parts.values()))
    radius = plan.get("search_mm", 10.0)
    x = np.linspace(-radius, radius, 41)
    offsets = np.stack(np.meshgrid(x, x), axis=-1).reshape(-1, 2)
    offsets = offsets[length(offsets) <= radius]
    dist = length(offsets)
    checks = []
    for a, b, at in marks:
        origin = center + (np.asarray(plan["origin_px"]) - at) / plan["px_per_mm"]
        xz = origin + offsets
        over = parts["hair." + a]
        back = depthmap(parts["hair." + b], xz)
        near = depthmap(over, xz)
        far = -depthmap(over, xz, -1.0)
        mask = np.flatnonzero(np.isfinite(far + back + near))
        check = {"over": a, "under": b, "at": at, "satisfied": False, "visible": False}
        if len(mask):
            gap = far[mask] - back[mask]
            front = depthmap(all_parts, xz[mask])
            check.update(
                distance_mm=round(float(dist[mask].min()), 3),
                min_gap_mm=round(float(gap.min()), 4),
                satisfied=bool(gap.min() > 0.0),
                visible=bool(np.any(near[mask] >= front - 1.0e-5)),
            )
        checks.append(check)
    return checks


def inputs(q):
    def read(key):
        return json.loads(Path(q[key]).read_text(encoding="utf-8-sig"))

    atlas, plan = read("atlas"), read("plan")
    require(
        atlas["format"] == "hairlab.atlas.1" and atlas["coordinates"] == "image_px", "需要 HairLab 发束线稿"
    )
    fields(plan, "view origin_px px_per_mm meridian_mm replace keep crop gap_mm search_mm locks map fit")
    if "fit" in plan:
        fit = plan["fit"]
        fields(fit, "root_gap_mm root_span_mm taper_roots fill_clearance_mm")
        if "fill_clearance_mm" in fit:
            positive(fit["fill_clearance_mm"], "fill_clearance_mm")
        for tag in ("root_gap_mm", "root_span_mm"):
            positive(fit[tag], tag)
        for group, value in fit.get("taper_roots", {}).items():
            require(0 <= value < 1, f"{group} 的发根收窄比例应在 0 到 1 之间")
    require(plan["view"] == "B", "当前按正背面线稿建模，需提供 B 视图")
    view = next((v for v in atlas["views"] if v["id"] == plan["view"]), None)
    require(view is not None, "线稿缺少背面")
    vec(plan["origin_px"], 2)
    require((vec(plan["px_per_mm"], 2) > 0.0).all(), "像素比例必须为正")
    positive(plan["gap_mm"], "gap_mm")
    positive(plan.get("search_mm", 10.0), "search_mm")
    require(isinstance(plan["locks"], dict) and plan["locks"], "请指定要生成的发束")
    for key, row in plan["locks"].items():
        fields(
            row,
            "group width_mm depth_mm path depth bias profile lift_axis span gap_mm reach_mm sink_mm raise_mm facing route_mm fair_mm fill_mm",
        )
        positive(row["width_mm"], key + " width_mm")
        positive(row["depth_mm"], key + " depth_mm")
        require("fair_mm" not in row or "fit" in plan, "fair_mm 用于启用 fit 的发束")
        require("span" not in row or "fit" not in plan, "启用 fit 后请用 fair_mm 指定平滑长度")
        for tag in ("span", "gap_mm", "reach_mm", "fair_mm", "fill_mm"):
            if tag in row:
                positive(row[tag], key + " " + tag)
        if "lift_axis" in row:
            require((vec(row["lift_axis"]) > 0.0).all(), "避让方向的各轴权重需要正值")
        require(0 <= row.get("sink_mm", 14) <= 14, "回贴距离需在 0 到 14 毫米内")
        require(abs(row.get("bias", 0.0)) < 1, "截面不对称系数应在 -1 与 1 之间")
        if "route_mm" in row:
            require(not ({"path", "depth", "raise_mm", "facing"} & row.keys()), "三维导向不能混用投影参数")
    return view, plan


def inspect(parts, spec, view, plan):
    """Use the generated mesh, with thickness and *all* occluders, to check landmark order."""
    marks = landmarks(view, plan)
    checks = crossing_checks(parts, spec, marks, plan)
    measured = [(r["distance_mm"], r["min_gap_mm"]) for r in checks if "distance_mm" in r]
    return {
        "ordered": sum(r["satisfied"] for r in checks),
        "visible": sum(r["visible"] for r in checks),
        "specified": len(marks),
        "undirected": len(view["contacts"]) - len(marks),
        "farthest_mm": max((d for d, _ in measured), default=None),
        "min_gap_mm": min((g for _, g in measured), default=None),
        "checks": checks,
    }


def validate(before, parts, source, generated, doc, *, reshaped=()):
    from scripts.hairlab.dressing import supports
    from scripts.hairlab.dressing import verify as check_order

    from .canopy import Canopy
    from .contacts import scan
    from .relations import Relations

    hairlab = verify(doc)
    # Front constraints stay in effect even though the old rear weave no longer exists.
    front = []
    for row in source["recipe"].get("dress", {}).get("crossings", []):
        if row["view"] == "front":
            targets = supports(row, doc["locks"])
            require(targets and row["over"] in doc["locks"], "正面交叠引用的发束必须保留", rule=row)
            front.append(dict(row, _supports=targets))
    locks = {p.origin["lock"]: as_lock(p) for p in parts.values()}
    sides = next(iter(parts.values())).origin["sides"]
    front_checks = check_order(locks, front, sides)
    require(all(r["satisfied"] for r in front_checks), "正面原有交叠间距未保留", checks=front_checks)
    for key in (*generated, *reshaped):
        lock = locks[key]
        rings = lock.rings(sides)
        t = unit(np.diff(lock.points, axis=0))
        advance = (np.diff(rings, axis=0) * t[:, None]).sum(-1)
        require(advance.min() > 0.0, f"{key} 内弯处发生截面折返", "fold", lock=key)
    data = scan(parts, doc["head"])
    stats, _ = Relations(parts, doc).stats(data, parts, True)
    created = {"hair." + k for k in generated}
    hits = [
        r
        for group in stats["groups"].values()
        for r in group["locations"]
        if {r["part"], r["against"]} & created
    ]
    require(
        not hits and not data.scalp and not stats["conflicts"],
        "发束或头皮穿插",
        "contact",
        conflicts=stats["conflicts"],
        generated=hits[:8],
        scalp=list(data.scalp),
        fit=stats["groups"]["fit"]["locations"][:3],
        separate=stats["groups"]["separate"]["locations"][:3],
    )
    canopy = Canopy(doc["head"], 288)
    canopy.protect(canopy.sample(before), 0.0)
    coverage = canopy.report(canopy.sample(parts))
    require(
        not coverage["newly_bare_rays"] and not coverage["new_crown_gap_mm2"],
        "原先覆盖的头皮出现新空隙",
        "coverage",
        coverage=coverage,
    )
    return {
        "hairlab": hairlab,
        "front": front_checks,
        "coverage": coverage,
        "generated_intersections": len(hits),
        "conflicts": stats["conflicts"],
        "permitted_joins": stats["merge_only"],
        "scalp_intersections": len(data.scalp),
    }


def run(db, q):
    splitting = q["op"] == "hair_fork"
    if splitting:
        require(("atlas" in q) == ("plan" in q), "若要复查遮挡，请同时提供 atlas 和 plan")
    view, plan = inputs(q) if not splitting or "atlas" in q else (None, None)
    base = q.get("base", db.head)
    before, source = collection(db.scene(base), q.get("collection"))
    if q["op"] == "hair_flow_check":
        return dict(rev=base, **inspect(before, source, view, plan))
    output = Path(q["out"])
    require(output.suffix.lower() == ".json", "请提供新 HairLab 文档的 .json 路径")
    require(not output.exists(), "输出文件已存在，请另选文件名", "exists")
    extra = {}
    reshaped = set()
    if splitting:
        from .fork import split

        parts, extra["branches"] = split(before, q["forks"])
        reshaped = {row["parent"] for row in q["forks"].values()}
        generated = q["forks"]
    else:
        parts = design(before, source, view, plan)
        generated = plan["locks"]
    if view is not None:
        order = inspect(parts, source, view, plan)
        failed = [r for r in order["checks"] if not r["satisfied"] or not r["visible"]]
        require(not failed, "线稿遮挡顺序或可见性未通过", "order", failed=failed)
        extra["order"] = {k: v for k, v in order.items() if k != "checks"}
    doc = hair_document(parts, source)
    checks = validate(before, parts, source, generated, doc, reshaped=reshaped)
    raw = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with output.open("x", encoding="utf-8") as stream:
        stream.write(raw)
    return dict(
        base=base,
        path=str(output.resolve()),
        generated=len(generated),
        **extra,
        **checks,
    )
