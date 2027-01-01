"""Measure the final, subdivided geometry, not the requested guide positions."""

from itertools import combinations

import numpy as np

from .designer_axis_flow import scalar
from .designer_axis_types import identifier, number, vector
from .geometry import basis
from .validation import fields, require
from .hair.geometry import length


def limits(spec):
    fields(
        spec,
        "cover maxGap maxDrift maxAngle maxPinch maxReversal rootFloor maxForehead minProfile minTurnIn flankGap combDelta strict visibility joins",
    )
    scalar(spec, "rootFloor", 0, -500, 500)
    scalar(spec, "maxForehead", 30, 0, 200)
    scalar(spec, "minProfile", 0, 0, 1)
    scalar(spec, "minTurnIn", 0, 0, 200)
    scalar(spec, "flankGap", 0, 0, 200)
    joins = spec.get("joins", [])
    require(isinstance(joins, list) and len(joins) <= 64, "joins 最多 64 对相邻发面")
    for rule in joins:
        fields(rule, "panels heights views maxGap")
        ids = rule.get("panels")
        require(
            isinstance(ids, list)
            and len(ids) == 2
            and ids[0] != ids[1]
            and all(
                isinstance(k, str) and identifier(k.removesuffix("~")) for k in ids
            ),
            "joins 需要两个不同的发面编号",
        )
        h = rule.get("heights")
        require(vector(h, 2) and h[0] < h[1], "heights 使用 [下,上] 毫米")
        views = rule.get("views", ["front"])
        require(
            isinstance(views, list)
            and 1 <= len(views) <= 12
            and all(
                v in ("front", "three", "side", "left", "back") or number(v)
                for v in views
            )
            and len(set(views)) == len(views),
            "joins.views 需要水平视角名称或角度，不能重复",
        )
        scalar(rule, "maxGap", 0, 0, 200)
    rules = spec.get("visibility", [])
    require(isinstance(rules, list) and len(rules) <= 64, "visibility 最多 64 个区域")
    for rule in rules:
        fields(rule, "view rect panels min max")
        require(
            rule.get("view") in ("front", "three", "side", "left", "back", "top"),
            "可见区域缺少视角",
        )
        r = rule.get("rect")
        require(
            vector(r, 4) and r[0] < r[2] and r[1] < r[3], "rect 使用 [左,下,右,上] 毫米"
        )
        ids = rule.get("panels")
        require(
            isinstance(ids, list) and ids and all(identifier(k) for k in ids),
            "panels 需要发面编号",
        )
        scalar(rule, "max", 1, scalar(rule, "min", 0, 0, 1), 1)
    require(type(spec.get("strict", False)) is bool, "strict 需要布尔值")
    return {
        "cover": scalar(spec, "cover", 0.5, 0.05, 0.98),
        "maxGap": scalar(spec, "maxGap", 2, 0, 200),
        "maxDrift": scalar(spec, "maxDrift", 3, 0, 200),
        "maxAngle": scalar(spec, "maxAngle", 42, 0, 180),
        "maxPinch": scalar(spec, "maxPinch", 0.32, 0, 1),
        "maxReversal": scalar(spec, "maxReversal", 1, 0, 100),
        "combDelta": scalar(spec, "combDelta", 3, 0, 50),
    }


def slices(model, heights):
    # Slice every intersected triangle. Taking only min/max per object would
    # overlook internal slits and taking whole-object bounds would hide holes.
    tri = np.vstack([p.v[p.f] for p in model.values()])
    owners = np.repeat(list(model), [len(p.f) for p in model.values()])
    z = tri[..., 2]
    low, high = z.min(1), z.max(1)
    for h in heights:
        mask = (low <= h) & (high > h)
        cut = tri[mask]
        if not len(cut):
            continue
        nxt = np.roll(cut, -1, axis=1)
        cross = (cut[:, :, 2] > h) != (nxt[:, :, 2] > h)
        a, b = cut[cross], nxt[cross]
        points = a + ((h - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None] * (b - a)
        yield h, points, owners[mask]


def gaps(model, cover, reference=None):
    low = min(p.v[:, 2].min() for p in model.values())
    high = max(p.v[:, 2].max() for p in model.values())
    # The crown ends at the same anatomical height when only the ends grow.
    # Carry the original sample planes with the groom, including the low ones.
    if reference:
        low, high = np.interp([low, high], reference.mapped, reference.levels)
    heights = high - np.linspace(0.02, cover, 32) * (high - low)
    if reference:
        heights = reference.height(heights)
    views = ("front", "three", "side")
    project = np.stack([basis(v)[0] for v in views], axis=1)
    worst = np.zeros(len(views))
    where = [None] * len(views)
    edges = [None] * len(views)
    for h, points, owners in slices(model, heights):
        lines = (points @ project).reshape(-1, 2, len(views))
        for i in range(len(views)):
            start, end = lines[:, :, i].min(1), lines[:, :, i].max(1)
            order = np.argsort(start)
            delta = start[order][1:] - np.maximum.accumulate(end[order])[:-1]
            width = float(delta.max(initial=0))
            if width > worst[i]:
                worst[i], where[i] = width, round(float(h), 2)
                j = int(delta.argmax()) + 1
                left = order[np.argmax(end[order[:j]])]
                right = order[j]
                edges[i] = [
                    {"panel": str(owners[index]), "xMm": round(float(x), 3)}
                    for index, x in ((left, end[left]), (right, start[right]))
                ]
    return {
        v: {
            "gapMm": round(float(worst[i]), 3),
            "heightMm": where[i] if worst[i] > 0.001 else None,
            "edges": edges[i] if worst[i] > 0.001 else None,
        }
        for i, v in enumerate(views)
    }


def flank_gaps(model, profile, maximum, issues):
    """Missing coverage between the outer silhouette and the side mass.

    Exclude the face opening, the free tips and the separate crown curl.
    Do not let the head itself fill a missing piece of the hair.
    """
    if profile is None:
        require(maximum is None, "flankGap 需要 mantle.silhouette")
        return None
    upper = 0.5 * (profile.top + profile.peak)
    lower = profile.hem - 0.05 * (profile.top - profile.hem)
    result = {side: {"gapMm": 0.0} for side in ("left", "right")}
    for z, points, owners in slices(model, np.linspace(lower, upper, 96)):
        for side, sign in (("left", -1), ("right", 1)):
            lines = (points[:, 0] * sign).reshape(-1, 2)
            lo, hi = lines.min(1), lines.max(1)
            order = lo.argsort()
            end = np.maximum.accumulate(hi[order])[:-1]
            widths = np.where(end > profile.width * 0.50, lo[order[1:]] - end, 0)
            if widths.max(initial=0) <= result[side]["gapMm"]:
                continue
            i = widths.argmax()
            start = order[np.argmax(hi[order[: i + 1]])]
            result[side] = {
                "gapMm": round(float(widths[i]), 3),
                "heightMm": round(float(z), 2),
                "panels": [
                    str(owners[j]).removeprefix("hair.") for j in (start, order[i + 1])
                ],
            }
    for side, row in result.items():
        if maximum is not None and row["gapMm"] > maximum:
            issues.append(
                f"{side} 侧发 {'/'.join(row['panels'])} 在 {row['heightMm']} mm 漏缝 {row['gapMm']} mm"
            )
    return result


def angle(a, b):
    return float(
        np.degrees(
            np.arccos(
                np.clip(a @ b / max(1e-9, np.linalg.norm(a) * np.linalg.norm(b)), -1, 1)
            )
        )
    )


def tails(panel, net):
    """Track both skins of each terminal strip through the actual tip."""
    result = []
    for name, (grid, pole) in zip(panel.ids, net.tails):
        section = net.vertices[grid].mean(1)
        path = np.vstack((section[:, [0, -1]].mean(1), net.vertices[pole]))
        w = np.r_[length(section[:, 0] - section[:, -1]), 0.0]
        step = length(np.diff(path, axis=0))
        expected = (w[:-2] * step[1:] + w[2:] * step[:-1]) / np.maximum(
            step[1:] + step[:-1], 1e-8
        )
        pinch = np.max((expected - w[1:-1]) / np.maximum(expected, 0.5), initial=0)
        result.append((name, path, float(pinch)))

    def centerline(ids):
        rails = net.vertices[ids]
        center = rails.mean(1)
        if hasattr(panel, "mantle"):
            # A chord midpoint is inside the dome. Compare mean depth of
            # the four physical edges instead, independent of strip width.
            m = panel.mantle
            depth = m.distance(rails.reshape(-1, 3)).reshape(rails.shape[:2]).mean(1)
            center += (depth - m.distance(center))[:, None] * m.radial(center)
        return center

    splits = []
    for i, (left, right) in enumerate(net.splits):
        if hasattr(panel, "surface"):
            cut = panel.cuts[i]
            a, b = (cut.key, panel.name) if cut.side < 0 else (panel.name, cut.key)
        else:
            a, b = f"{panel.name}.{i + 1}L", f"{panel.name}.{i + 1}R"
        splits.append((a, centerline(left), b, centerline(right)))
    return result, splits


def sample(path, heights):
    order = np.argsort(path[:, 2])
    return np.stack(
        [np.interp(heights, path[order, 2], v[order]) for v in path.T], axis=1
    )


def offset(panel, path):
    if hasattr(panel, "mantle"):
        return panel.mantle.distance(path)
    result = path @ panel.z
    if hasattr(panel, "surface"):
        result -= panel.surface.depth(path @ panel.x, path[:, 2])
    return result


def first_hits(model, view, a, b, *, depth=False):
    """Index of the foremost surface at each camera-plane coordinate, -1 on a miss."""
    x, y, n = basis(view)
    starts = a.reshape(-1, 1) * x + b.reshape(-1, 1) * y
    origin = 1 + max((p.v @ n).max() for p in model.values())
    starts += n * origin
    rays = np.tile(-n, (len(starts), 1))
    nearest = np.full(len(starts), np.inf)
    first = np.full(len(starts), -1)
    for i, p in enumerate(model.values()):
        face, d, _ = p.tree.intersect_ray_first(p.v, p.f, starts, rays)
        mask = (face >= 0) & (d < nearest)
        first[mask] = i
        nearest[mask] = d[mask]
    return (first, origin - nearest) if depth else first


def visibility(model, rules, issues):
    """Measure the foremost surface, even where the lining hides a hole."""
    names = [key.removeprefix("hair.") for key in model]
    result = []
    for rule in rules:
        require(set(rule["panels"]) <= set(names), "可见性检查引用了未知发面")
        view = rule["view"]
        left, bottom, right, top = rule["rect"]
        u = (np.arange(48) + 0.5) / 48
        a, b = np.meshgrid(left + (right - left) * u, bottom + (top - bottom) * u)
        first = first_hits(model, view, a, b)
        # Sum hits as integers. A fully covered region split among three
        # panels otherwise sometimes evaluates to 0.9999999999999999.
        counts = np.bincount(first + 1, minlength=len(names) + 1)
        totals = {k: int(f) for k, f in zip(["background", *names], counts) if f}
        share = {k: count / len(first) for k, count in totals.items()}
        fraction = sum(totals.get(k, 0) for k in set(rule["panels"])) / len(first)
        passed = rule.get("min", 0) <= fraction <= rule.get("max", 1)
        if not passed:
            issues.append(
                f"{view} 区域 {'/'.join(rule['panels'])} 可见比例 {fraction:.1%} 超出范围"
            )
        result.append(
            {
                **rule,
                "fraction": round(fraction, 5),
                "visible": {k: round(v, 5) for k, v in share.items()},
                "passed": passed,
            }
        )
    return result


def spans(lines):
    """Merge only connected projected intervals. A split can leave several per lock."""
    lo, hi = lines.min(1), lines.max(1)
    order = lo.argsort()
    lo, hi = lo[order], hi[order]
    start = np.r_[0, np.flatnonzero(lo[1:] > np.maximum.accumulate(hi)[:-1] + 1e-8) + 1]
    return lo[start], np.maximum.reduceat(hi, start)


def joins(model, head, rules, issues):
    """Only the two requested panels can close their seam, even over a solid lining."""
    result = []
    for rule in rules:
        ids = rule["panels"]
        keys = ["hair." + k for k in ids]
        require(all(k in model for k in keys), f"joins 找不到发面 {'/'.join(ids)}")
        pair = {k: model[k] for k in keys}
        views = rule.get("views", ["front"])
        limit = rule.get("maxGap", 0)
        low, high = rule["heights"]
        count = min(1025, max(33, int(np.ceil((high - low) * 2)) + 1))
        heights = np.linspace(low, high, count)
        axes = np.stack([basis(v)[0] for v in views], axis=1)
        samples = []
        for h, points, owners in slices(pair, heights):
            left = owners == keys[0]
            if left.all() or not left.any():
                continue
            lines = (points @ axes).reshape(-1, 2, len(views))
            row = []
            for i in range(len(views)):
                a, b = spans(lines[left, :, i])
                c, d = spans(lines[~left, :, i])
                start = np.minimum(b[:, None], d)
                end = np.maximum(a[:, None], c)
                gap = end - start
                idx = gap.argmin()
                row.append((gap.flat[idx], (start.flat[idx] + end.flat[idx]) / 2, h))
            samples.append(row)
        missing = len(heights) - len(samples)
        if missing:
            issues.append(f"{'/'.join(ids)} 有 {missing} 个高度缺少发面")
        by_view = np.asarray(samples).reshape(-1, len(views), 3)
        for i, view in enumerate(views):
            rows = by_view[:, i]
            worst = rows[rows[:, 0].argmax()] if len(rows) else None
            holes = rows[rows[:, 0] > 1e-8]
            exposed = {}
            if len(holes):
                scene = {**model, **(head or {})}
                hits = first_hits(scene, view, holes[:, 1], holes[:, 2])
                counts = np.bincount(hits + 1, minlength=len(scene) + 1)
                exposed = {
                    k: int(n) for k, n in zip(["background", *scene], counts) if n
                }
            width = max(0.0, float(worst[0])) if worst is not None else None
            if width is not None and width > limit + 1e-8:
                issues.append(
                    f"{view} {'/'.join(ids)} 在高度 {worst[2]:g} mm 漏缝 {width:.3f} mm"
                )
            result.append(
                {
                    "panels": ids,
                    "view": view,
                    "heights": rule["heights"],
                    "maxGap": limit,
                    "samples": len(rows),
                    "missing": missing,
                    "exposed": exposed,
                    "gapMm": round(width, 4) if width is not None else None,
                    "heightMm": round(float(worst[2]), 3) if len(holes) else None,
                    "xMm": round(float(worst[1]), 3) if len(holes) else None,
                    "passed": not missing
                    and width is not None
                    and width <= limit + 1e-8,
                }
            )
    return result


def reversal(x):
    """Depth of a valley between two humps. A single return costs zero."""
    left = np.maximum.accumulate(x, axis=0)
    right = np.maximum.accumulate(x[::-1], axis=0)[::-1]
    return (np.minimum(left, right) - x).max(axis=0)


def arc_profiles(model, panels, reference=None):
    """Measure the two actual rails between crown and fork, including mirrors.

    A single bow can grow then shrink, but cannot dip and widen again.
    The S of a released lock changes curvature, but still travels in the
    same direction up to the return. Check its other projection as well.
    """
    result = []
    for p, (tracks, _) in panels:
        data = getattr(p, "spec", {}).get("arc")
        if not data:
            continue
        for key, path, _ in tracks:
            if key not in getattr(p, "returns", {}):
                continue
            depth = path @ p.z
            x = p.reflect * (path @ p.x)
            result.append(
                {
                    "panel": key,
                    "parent": p.name,
                    "view": p.view,
                    "samples": len(path),
                    "heights": [
                        round(float(path[:, 2].min()), 2),
                        round(float(path[:, 2].max()), 2),
                    ],
                    "axisReversalMm": round(float(reversal(x)), 3),
                    "depthReversalMm": round(float(reversal(depth)), 3),
                }
            )
        name = "hair." + p.name
        cut = p.cuts[0].at if p.cuts else 0.94
        top = float(p.axis(0.075)[1])
        low = float(p.axis(cut)[1])
        if reference:
            top, low = reference.height(np.array([top, low]))
        if low >= top:
            continue
        levels = np.linspace(top, low, 91)
        spans = []
        rows = list(slices({name: model[name]}, levels))
        if not rows:
            continue
        unwrap = getattr(p, "temple", None) and reference
        if unwrap:
            xyz = reference.original(np.vstack([row[1] for row in rows]))
            native = iter(np.split(xyz, np.cumsum([len(row[1]) for row in rows])[:-1]))
        for z, points, _ in rows:
            x = p.reflect * (points @ p.x)
            depth = points @ p.z
            raw = (depth.min() + depth.max()) * 0.5
            if unwrap:
                local = next(native)
                depth += p.temple.around_ear(p.reflect * (local @ p.x), local[:, 2])
            elif getattr(p, "temple", None):
                depth += p.temple.around_ear(x, z)
            spans.append([x.min(), x.max(), (depth.min() + depth.max()) * 0.5, raw])
        if not spans:
            continue
        dips = reversal(np.asarray(spans))
        result.append(
            {
                "panel": p.name,
                "view": p.view,
                "depthReversalMm": round(float(dips[2]), 3),
                "cameraValleyMm": round(float(dips[3]), 3),
                "heights": [round(low, 2), round(top, 2)],
                "samples": len(spans),
                "innerReversalMm": round(float(dips[0]), 3),
                "outerReversalMm": round(float(dips[1]), 3),
            }
        )
    return result


def outline(model, profile, issues, extension=None):
    # Measure the final surface after seating, layer separation and smoothing.
    heights = np.r_[
        np.linspace(profile.top, profile.peak, 11)[1:],
        np.linspace(profile.peak, profile.hem, 6)[1:],
    ]
    samples = []
    for h, points, owners in slices(model, heights):
        x = points[:, 0]
        left, right = int(np.argmin(x)), int(np.argmax(x))
        goal = profile.target(h)
        # The seated mass is checked against goal independently. A free
        # tip may only extend it inside the planned bow at this height.
        outer = goal + (extension(h) if extension else 0)
        error = max(goal + x[left], -x[left] - outer, goal - x[right], x[right] - outer, 0)
        # Record which surfaces actually define the silhouette at each
        # depth. A single overall width can hide a missing middle layer.
        by_depth = {}
        for key, subset in (
            ("temple", points[:, 1] < -15),
            ("ear", abs(points[:, 1]) <= 15),
            ("rear", points[:, 1] > 15),
        ):
            if subset.any():
                i = int(np.argmax(np.where(subset, abs(x), -1)))
                by_depth[key] = {
                    "panel": str(owners[i // 2]),
                    "halfMm": round(abs(float(x[i])), 2),
                    "depthMm": round(float(points[i, 1]), 2),
                }
        samples.append(
            {
                "zMm": round(float(h), 3),
                "targetHalfMm": round(float(goal), 3),
                **({"outerHalfMm": round(float(outer), 3)} if extension else {}),
                "leftMm": round(float(x[left]), 3),
                "rightMm": round(float(x[right]), 3),
                "panels": [str(owners[i // 2]) for i in (left, right)],
                "byDepth": by_depth,
                "errorMm": round(float(error), 3),
            }
        )
    tolerance = profile.tolerance
    maximum = max((s["errorMm"] for s in samples), default=None)
    missing = len(heights) - len(samples)
    if tolerance is not None:
        if missing:
            issues.append(f"轮廓有 {missing} 个目标高度未覆盖")
        if maximum is not None and maximum > tolerance:
            issues.append(f"外轮廓偏差 {maximum} mm 超过 {tolerance} mm")
    return {
        "samples": samples,
        "missing": missing,
        "maxErrorMm": maximum,
        "toleranceMm": tolerance,
    }


def exposed_roots(model, roots, floor, issues, head):
    """A low inlet must remain hidden after layering, including oblique views."""
    if floor is None:
        return []
    result = []
    samples = []
    owners = []
    for name, points in roots.items():
        z = float(points[:, 2].mean())
        if z < floor:
            samples.append(0.95 * points + 0.05 * points.mean(0))
            owners.extend([len(result)] * len(points))
        result.append(
            {
                "panel": name,
                "heightMm": round(z, 2),
                "belowCrown": z < floor,
                "exposedViews": [],
            }
        )
    if samples:
        scene = {**model, **(head or {})}
        index = {k: i for i, k in enumerate(scene)}
        pts = np.vstack(samples)
        owners = np.asarray(owners)
        expected = np.array([index["hair." + r["panel"]] for r in result])[owners]
        for yaw in (-90, -60, -45, -30, 0, 30, 45, 60, 90):
            x, y, n = basis(yaw)
            hits, depth = first_hits(scene, yaw, pts @ x, pts @ y, depth=True)
            seen = (hits == expected) & (np.abs(depth - pts @ n) < 0.35)
            for i in np.unique(owners[seen]):
                result[i]["exposedViews"].append(yaw)
        for row in result:
            if row["exposedViews"]:
                issues.append(
                    f"{row['panel']} 在 {row['heightMm']} mm 处露出独立发根，视角 {row['exposedViews']}"
                )
    return result


def forehead(model, panels, head, limit, maximum, issues):
    """Use the final plain frontal sheets, independent of hairstyle or name."""
    front = [
        p
        for p, _ in panels
        if getattr(p, "view", None) == "front"
        and not hasattr(p, "mantle")
        and not hasattr(p, "axis")
        and getattr(p, "group", None) != "crown"
        and hasattr(p, "surface")
    ]
    if not front or limit is None:
        return None
    locks = {"hair." + p.name: model["hair." + p.name] for p in front}
    face = {k: p for k, p in (head or {}).items() if k in ("head", "face", "scalp")}
    surface = front[0].surface
    heights = surface.top - surface.drop * np.linspace(0.12, 0.73, 49)
    views = [-90, -60, -45, 45, 60, 90]
    directions = np.stack([basis(yaw)[0] * np.sign(yaw) for yaw in views], axis=1)
    profiles = np.array(
        [(points @ directions).max(0) for _, points, _ in slices(locks, heights)]
    )
    require(len(profiles) > 1, "刘海缺少可测量的侧面截面")
    dips = reversal(profiles)
    for yaw, d in zip(views, dips):
        if d > maximum:
            issues.append(f"刘海在 {yaw}° 轮廓出现额外回折 {d:.2f} mm")
    result = {
        "views": dict(zip(map(str, views), dips.round(3).tolist())),
        "maxDistanceMm": None,
        "headChecked": bool(face),
    }
    if face:
        # At several forehead columns cast the same camera ray against the
        # head and the fringe. Ignore openings and rays missing the forehead.
        x, h = np.meshgrid(np.linspace(-60, 60, 31), heights)
        start = np.c_[x.ravel(), np.full(x.size, -500.0), h.ravel()]
        rays = np.tile([0.0, 1.0, 0.0], (len(start), 1))

        def front_depth(parts):
            distance = np.full(len(start), np.inf)
            for p in parts.values():
                hit, d, _ = p.tree.intersect_ray_first(p.v, p.f, start, rays)
                distance = np.minimum(distance, np.where(hit >= 0, d, np.inf))
            return distance

        a, b = front_depth(locks), front_depth(face)
        valid = (b < 500) & np.isfinite(a)
        require(valid.any(), "刘海未覆盖额头采样区域")
        gap = np.full(len(start), -np.inf)
        gap[valid] = b[valid] - a[valid]
        idx = int(gap.argmax())
        result.update(
            maxDistanceMm=round(float(gap[idx]), 3),
            atMm=start[idx, [0, 2]].round(2).tolist(),
            samples=int(valid.sum()),
            limitMm=limit,
        )
        if gap[idx] > limit:
            issues.append(f"刘海外表面距离额头 {gap[idx]:.2f} mm 超过 {limit:g} mm")
    return result


def face_profile(model, head, minimum, issues):
    """Visibility of two strips just inside the bare face silhouette.

    Sample the actual surface on each head, not a bounding rectangle with
    empty pixels in front of the nose. Both views must clear both strips.
    """
    face = {k: p for k, p in (head or {}).items() if k in ("face", "head")}
    if minimum is None or not face:
        return None
    scene = {**face, **model}
    names = list(scene)
    result = {}
    for band, bottom, top in (("eye", -39, -20), ("cheek", -70, -44)):
        contours = [
            (p[:, 1].min(), z) for z, p, _ in slices(face, np.linspace(bottom, top, 19))
        ]
        require(len(contours) >= 10, "侧脸采样范围不足，请检查头部归一化")
        front, h = np.asarray(contours).T
        y = front[:, None] + np.arange(0.5, 24, 1)
        z = np.broadcast_to(h[:, None], y.shape)
        for view, sign in (("side", 1), ("left", -1)):
            a = sign * y
            valid = first_hits(face, view, a, z) >= 0
            require(valid.any(), "侧脸采样未触及头部")
            hits = first_hits(scene, view, a, z)[valid]
            visible = np.mean((hits >= 0) & (hits < len(face)))
            blocked, counts = np.unique(hits[hits >= len(face)], return_counts=True)
            cover = {
                names[i].removeprefix("hair."): int(n) for i, n in zip(blocked, counts)
            }
            result.setdefault(view, {})[band] = {
                "fraction": round(float(visible), 4),
                "samples": len(hits),
                "occluders": cover,
            }
            if visible < minimum:
                lock = max(cover, key=cover.get, default="未知")
                issues.append(
                    f"{view} {band} 侧脸可见比例 {visible:.1%} 低于 {minimum:.1%}，主要遮挡来自 {lock}"
                )
    return result


def turn_in(panels, minimum, issues):
    """A lateral lock can turn in front view yet hang straight in a three-quarter view."""
    result = []
    for p, (tracks, _) in panels:
        if not getattr(p, "returns", None) or p.view not in ("side", "left"):
            continue
        hand = 1 if p.view == "side" else -1
        path = next(path for key, path, _ in tracks if key == p.name)
        for yaw in (0, -30 * hand, -45 * hand):
            # Measure the outer silhouette on the far side, where the tip
            # moves forward in depth and can cancel the apparent curl.
            x = hand * (path @ basis(yaw)[0])
            shift = float(x.max() - x[-1])
            result.append({"panel": p.name, "yaw": yaw, "insetMm": round(shift, 3)})
            if minimum is not None and shift < minimum:
                issues.append(
                    f"{p.name} 在 {yaw}° 只内收 {shift:.2f} mm，低于 {minimum:g} mm"
                )
    if minimum is not None and not result:
        issues.append("minTurnIn 需要带独立弧形分叉的侧发")
    return result


def inspect(
    panels, model, spec, head=None, roots=None, *, silhouette=None, reference=None
):
    cfg = limits(spec)
    curls = {
        "hair." + p.name for p, _ in panels if getattr(p, "group", None) == "crown"
    }
    body = {k: v for k, v in model.items() if k not in curls} or model
    views = gaps(body, cfg["cover"], reference)
    issues = []
    pairs, combs, pinches = [], [], {}
    for view, m in views.items():
        if m["gapMm"] > cfg["maxGap"]:
            issues.append(f"{view} 覆盖区有 {m['gapMm']} mm 空隙")
    for panel, (tracks, splits) in panels:
        for name, _, pinch in tracks:
            pinches[name] = round(pinch, 3)
            if pinch > cfg["maxPinch"]:
                issues.append(f"{name} 局部突然变窄")
        for a, p, b, q in splits:
            # A rolled end passes through the same height twice. Measure
            # separation on the common descent, never across the return.
            p = p[: np.argmin(p[:, 2]) + 1]
            q = q[: np.argmin(q[:, 2]) + 1]
            top = min(p[0, 2], q[0, 2])
            bottom = max(p[-1, 2], q[-1, 2])
            if top - bottom < 0.01:
                issues.append(f"{a}/{b} 缺少共同下落区间")
                continue
            h = np.linspace(top, bottom, 16)

            left, right = sample(p, h), sample(q, h)
            u, v = (
                (reference.original(left), reference.original(right))
                if reference
                else (left, right)
            )
            drift = float(np.max(abs(offset(panel, u) - offset(panel, v))))
            opening = angle(left[-1] - left[0], right[-1] - right[0])
            pairs.append(
                {
                    "tips": [a, b],
                    "depthDriftMm": round(drift, 3),
                    "angleDeg": round(opening, 2),
                }
            )
            if drift > cfg["maxDrift"]:
                issues.append(f"{a}/{b} 前后脱离 {drift:.2f} mm")
            if opening > cfg["maxAngle"]:
                issues.append(f"{a}/{b} 张角过大 {opening:.1f}°")
    # Neighbours in the side silhouette can come from separate panels.
    # Include siblings as well as the visible order of the whole assembly.
    all_tips = [track for _, (tracks, _) in panels for track in tracks]
    for view in views:
        plane = basis(view)[:2].T
        seen = set()
        groups = [tracks for _, (tracks, _) in panels] + [all_tips]
        for tracks in groups:
            ordered = sorted(tracks, key=lambda row: row[1][-1] @ plane[:, 0])
            for i in range(len(ordered) - 2):
                triple = ordered[i : i + 3]
                ids = tuple(name for name, _, _ in triple)
                if ids in seen:
                    continue
                seen.add(ids)
                tips = np.stack([t[-1] for _, t, _ in triple]) @ plane
                spacing = np.diff(tips[:, 0])
                if (
                    np.ptp(tips[:, 1]) > cfg["combDelta"]
                    or min(spacing) <= 1
                    or max(spacing) > 18
                    or min(spacing) < 0.52 * max(spacing)
                ):
                    continue
                directions = [
                    (t[-1] - t[-min(6, len(t))]) @ plane for _, t, _ in triple
                ]
                if max(angle(a, b) for a, b in combinations(directions, 2)) <= 20:
                    combs.append({"tips": list(ids), "view": view})
                    issues.append(f"{view} {'/'.join(ids)} 可能呈等长梳齿")
    regions = visibility(model, spec.get("visibility", []), issues)
    adjacent = joins(model, head, spec.get("joins", []), issues)
    profile = silhouette or next(
        (p.mantle.silhouette for p, _ in panels if hasattr(p, "mantle")), None
    )
    shape = outline(body, profile, issues) if profile else None
    flank = flank_gaps(body, profile, spec.get("flankGap"), issues)
    arcs = arc_profiles(model, panels, reference)
    anchors = exposed_roots(model, roots or {}, spec.get("rootFloor"), issues, head)
    brow = forehead(
        model, panels, head, spec.get("maxForehead"), cfg["maxReversal"], issues
    )
    reveal = face_profile(model, head, spec.get("minProfile"), issues)
    returns = turn_in(panels, spec.get("minTurnIn"), issues)
    for arc in arcs:
        if arc["view"] in ("side", "left") or (
            arc["view"] == "front" and "maxReversal" in spec
        ):
            worst = max(v for k, v in arc.items() if k.endswith("ReversalMm"))
            if worst > cfg["maxReversal"]:
                issues.append(f"{arc['panel']} 侧弧出现额外回折 {worst:g} mm")
    report = {
        "arcs": arcs,
        "roots": anchors,
        "forehead": brow,
        "faceProfile": reveal,
        "turnIn": returns,
        "flanks": flank,
        **({"silhouette": shape} if shape else {}),
        "visibility": regions,
        "joins": adjacent,
        "views": views,
        "cover": cfg["cover"],
        "pairs": pairs,
        "pinch": pinches,
        "combs": combs,
        "issues": issues,
        "passed": not issues,
    }
    require(
        not issues or not spec.get("strict"), "；".join(issues), "shape", guard=report
    )
    return report
