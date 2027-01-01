"""Split the shoulder of a swept HairLab lock into two independently editable tips."""

from dataclasses import replace

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

from .hair.geometry import Lock, arc, basis, ease, interp, length, unit, smoother

from . import flow_surface as flow
from .validation import fields, positive, require
from .hair.scene import finite
from .hair.geometry import as_lock
from .hair.collections import rebuild
from .hair.recipes import release


def smooth(x, sigma):
    """Smooth in the travelling frame without rounding away the two endpoints."""
    padded = np.vstack((2 * x[0] - x[:0:-1], x, 2 * x[-1] - x[-2::-1]))
    return gaussian_filter1d(padded, sigma, axis=0)[len(x) - 1 : 2 * len(x) - 1]


def carve(part, row):
    """Transfer some of one shoulder to the daughter without moving the parent rod."""
    lock = as_lock(part)
    a = arc(lock.points)
    at = row["at"]
    end = row.get("to", 1.0)
    side = int(row["side"] > 0)
    weight = ease((a - at) / ((end - at) * 0.46))
    if "follow_range" in row:
        start,free = row["follow_range"]
        weight = smoother(((a-at)/(end-at)-start)/(free-start))
    profile = lock.profile.copy()
    scale = 1.0 - row["share"] * weight
    profile[:, side] *= scale
    profile[:, 3] += row.get("parent_twist_deg", 0.0) * ease((a - at) / ((end - at) * 0.87))
    layer = lock.fit_layer
    if layer is not None:
        layer = layer.copy()
        layer[:, side + 2] *= scale
    return rebuild(part, replace(lock, profile=profile, fit_layer=layer))


def route(parent, row):
    """Lay out the fork in arc length, not in a fixed view or fixed world axes."""
    lock = as_lock(parent)
    n = len(lock.points)
    a = arc(lock.points)
    t = np.linspace(0.0, 1.0, n)
    u = row["at"] + t * (row.get("to", 1.0) - row["at"])
    side = row["side"]
    w, normal = lock.frames()
    _, dims = lock.sections(w, normal)
    axis = unit(CubicSpline(a, w)(u))
    lift = unit(CubicSpline(a, normal)(u))
    tangent = unit(np.cross(axis, lift))
    # Start on the outside arc of the original shoulder. The parent retracts after this point.
    surface = lock.strip([side * 0.865])[:, 0]
    spine = CubicSpline(a, surface)(u)
    curve = np.asarray(row["sweep"], float)
    spread, offset, advance, roll = CubicSpline(curve[:, 0], curve[:, 1:], bc_type="natural")(t).T
    p = spine + axis * (side * spread[:, None]) + lift * offset[:, None] + tangent * advance[:, None]
    p = smooth(p, 0.042 * n)
    if "follow_range" in row:
        weight = release(t,row["follow_range"])
        p = spine + (p-spine)*weight[:,None]
        roll = roll*weight
    lift = unit(smooth(lift, 0.04 * n))
    axis = unit(smooth(axis, 0.04 * n))
    source = interp(u, np.c_[a, dims])
    width = source[:, int(side > 0)].max() * row["share"]
    depth = min(0.53 * width, source[:, 2].max() * np.sqrt(row["share"]))
    factor = interp(
        t, [[0.0, 0.012], [0.11, 0.24], [0.34, 0.92], [0.5, 1.0], [0.74, 0.67], [0.92, 0.185], [1.0, 0.0]]
    )[:, 0]
    radius = 0.5 * width * factor
    profile = np.c_[radius, radius, depth * factor**0.8, roll]
    return p, axis, lift, profile


def blade(key, group, points, axis, profile, parent):
    # Transport the parent's width on the new curve, then add the artist's roll.
    w, n = basis(points, axis[0], np.zeros(len(points)))
    angles = np.unwrap(np.arctan2((n * axis).sum(1), (w * axis).sum(1)))
    section = profile.copy()
    section[:, 3] += np.degrees(gaussian_filter1d(angles, 0.033 * len(w), mode="nearest"))
    return Lock(key, group, points, section, axis[0], parent=parent)


def grow(key, parent, row, supports):
    p, axis, lift, profile = route(parent, row)
    sides = parent.origin["sides"]
    d = np.r_[0.0, np.cumsum(length(np.diff(p, axis=0)))]
    gap = 0.060 + (row.get("gap_mm", 0.52) - 0.060) * ease(d / 16.0)
    floor = np.zeros(len(d))
    shift = floor.copy()
    if "follow_range" in row:
        # The smooth ellipse may sit above the actual polygon. Allow a small
        # inward seating movement, gradually returned to zero before release.
        floor = -2.*(1.-smoother(np.linspace(0.,1.,len(d))/row["follow_range"][1]))
    for it in range(7):
        lock = blade(key, parent.origin["group"], p + lift * shift[:, None], axis, profile, row["parent"])
        delta = flow.pressure(lock, lift, supports, 0.0, 24.0, both_faces=True) + gap
        if it and delta.max() < 0.1:
            delta = np.maximum(delta, flow.reverse_load(lock, lift, supports, gap, sides))
            if delta.max() < 0.025:
                break
        floor = np.maximum(floor, shift + delta)
        shift = flow.fitted(d, floor, min(0.095 * d[-1], 14.0), pin_root=True)
    lock = blade(key, parent.origin["group"], p + lift * shift[:, None], axis, profile, row["parent"])
    child = flow.solid(lock, sides, parent.color)
    child.origin.update(parent=row["parent"], at=row["at"])
    return child


def check_row(key, row, parts):
    fields(row, "parent at to side share sweep parent_twist_deg gap_mm follow_range")
    require(isinstance(key, str) and key and "hair." + key not in parts, f"分支名称无效或已存在 {key}")
    parent = row["parent"]
    require(isinstance(parent, str) and "hair." + parent in parts, f"{key} 找不到母束 {parent}")
    part = parts["hair." + parent]
    require(not part.locked, f"{parent} 已锁定", "locked")
    if "follow_range" in row:
        release(np.linspace(0.,1.,len(part.guide)),row["follow_range"])
    at = finite(row["at"], "at")
    end = finite(row.get("to", 1.0), "to")
    require(0.0 <= at < end <= 1.0, f"{key} 需要 0 ≤ at < to ≤ 1")
    require(finite(row["side"], "side") in (-1.0, 1.0), f"{key} 分叉侧为 -1 或 1")
    require(0.0 < positive(row["share"], "share") < 1.0, f"{key} 分出的宽度比例须小于 1")
    positive(row.get("gap_mm", 0.52), "gap_mm")
    finite(row.get("parent_twist_deg", 0.0), "parent_twist_deg")
    curve = np.asarray(row["sweep"], float)
    require(
        curve.ndim == 2 and len(curve) >= 2 and curve.shape[1] == 5 and np.isfinite(curve).all(),
        f"{key} sweep 每行需要进度、横向距离、抬高距离、沿束距离和扭转角度",
    )
    require(
        (curve[0] == 0.0).all() and curve[-1, 0] == 1.0 and (np.diff(curve[:, 0]) > 0.0).all(),
        f"{key} sweep 要从全零起步，进度严格递增至 1",
    )


def check_self(part):
    """Check distant sections as well as the local fold check on neighbouring rings."""
    from .contacts import EPS, cells, edges

    lo, hi = cells(part)
    boxes = (lo[:, None] <= hi[None, :]).all(-1)
    i, j = np.nonzero(np.triu(boxes & boxes.T, k=2))
    if not len(i):
        return
    a, b = edges(part, np.unique(np.r_[i, j]), True)
    hits = part.tree.intersect_ray(part.v, part.f, part.v[a], part.v[b] - part.v[a])
    for edge, samples in enumerate(hits):
        for face, d, _, _ in samples:
            if EPS < d < 1.0 - EPS and a[edge] not in part.f[face] and b[edge] not in part.f[face]:
                require(
                    False, f"{part.name} 的不同截面互相穿过", "self_contact", part=part.name, face=int(face)
                )


def junction(parent, child):
    """Measure the actual cap and free endpoint against the full parent, not its centre line."""
    sides = child.origin["sides"]
    xyz = np.vstack([child.v[:sides], child.v[-2:]])
    distance = np.sqrt(parent.tree.squared_distance(parent.v, parent.f, xyz)[0])
    root, tip = float(distance[:-1].min()), float(distance[-1])
    require(
        0.0 < root <= 0.2,
        f"{child.name} 起点未贴合母束，请调整分叉位置或方向",
        "attachment",
        lock=child.name,
        root_gap_mm=root,
    )
    require(tip > root, f"{child.name} 尖端没有与母束分开", "separation", lock=child.name, tip_gap_mm=tip)
    return {
        "parent": parent.origin["lock"],
        "at": child.origin["at"],
        "root_gap_mm": round(root, 4),
        "tip_gap_mm": round(tip, 4),
    }


def split(parts, rows):
    """Cut the input once, then seat each new lock against the full evolving head."""
    require(isinstance(rows, dict) and rows, "forks 需要至少一条发束分叉设计")
    taken = set()
    for key, row in rows.items():
        check_row(key, row, parts)
        pair = (row["parent"], row["side"])
        require(pair not in taken, f"{row['parent']} 同一侧只能分出一次，请在后续版本继续分叉")
        taken.add(pair)
    result = dict(parts)
    for row in rows.values():
        name = "hair." + row["parent"]
        result[name] = carve(result[name], row)
    for name in {r["parent"] for r in rows.values()}:
        check_self(result["hair." + name])
    supports = [flow.batch(list(result.values()))]
    checks = {}
    for key, row in rows.items():
        name = "hair." + row["parent"]
        child = grow(key, parts[name], row, supports)
        check_self(child)
        checks[key] = junction(result[name], child)
        result[child.name] = child
        supports.append(child)
    return result, checks
