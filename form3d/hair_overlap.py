"""Visibility of strand intersections, in the same millimetre space as the GLB."""

import igl
import numpy as np

from .geometry import basis


def _cut(tri, plane, normal, direction):
    """Range along the common line where a triangle straddles the other plane."""
    distance = ((tri - plane[:, :1]) * normal[:, None]).sum(2)
    along = (tri * direction[:, None]).sum(2)
    end = np.roll(distance, -1, axis=1)
    denom = distance - end
    t = np.divide(distance, denom, out=np.zeros_like(distance), where=denom != 0)
    valid = (denom != 0) & (t >= -1e-6) & (t <= 1 + 1e-6)
    value = along + t * (np.roll(along, -1, axis=1) - along)
    return np.where(valid, value, np.inf).min(1), np.where(valid, value, -np.inf).max(1)


def _segments(triangles):
    # Use both endpoints of the actual intersection, not the centres of the
    # two faces. Near-coplanar or ambiguous cases are never assumed buried.
    a, b = triangles[:, 0], triangles[:, 1]
    origin = a[:, :1]
    a, b = a - origin, b - origin
    n = np.cross(a[:, 1], a[:, 2])
    m = np.cross(b[:, 1] - b[:, 0], b[:, 2] - b[:, 0])
    axis = np.cross(n, m)
    size = np.linalg.norm(axis, axis=1)
    good = size > 1e-9
    divisor = np.where(good, size, 1.)[:, None]
    axis /= divisor
    base = origin[:, 0] + np.cross(axis, n) * (m * b[:, 0]).sum(1)[:, None] / divisor
    la, ha = _cut(a, b, m, axis)
    lb, hb = _cut(b, a, n, axis)
    lo, hi = np.maximum(la, lb), np.minimum(ha, hb)
    good &= lo <= hi + 1e-6
    lo[~good] = hi[~good] = 0
    return good, base + lo[:, None] * axis, base + hi[:, None] * axis


def exposed(v, f, pairs, per_lock, model, *, baseline=None, owners=None):
    """Which triangle contacts require separation? Self folds always do."""
    if not len(pairs) or model.overlap == "strict":
        return np.ones(len(pairs), dtype=bool)
    # Designer can mix forks and regular lofts with unequal face counts.
    first, second = (pairs // per_lock if owners is None else owners[pairs]).T
    blocked = (first == second) | model.ordered[first, second]
    candidates = np.flatnonzero(~blocked)
    if not len(candidates):
        return blocked
    valid, a, b = _segments(v[f[pairs[candidates]]])
    blocked[candidates[~valid]] = True
    # Sample both ends and the interior at most 0.75 mm apart.
    count = np.maximum(2, np.ceil(np.linalg.norm(b - a, axis=1) / 0.75).astype(int))
    idx = np.repeat(np.arange(len(a)), count + 1)
    t = (np.arange(len(idx)) - (np.cumsum(count + 1) - count - 1)[idx]) / count[idx]
    p = a[idx] + (b - a)[idx] * t[:, None]
    tree = igl.AABB()
    tree.init(v, f)
    # Require hair in front, even without the ears, head or ornament hiding
    # a possible seam. Include the reverse three-quarter views and the crown.
    angles = {s * camera[0] for camera in model.cameras.values() for s in (1, -1)}
    for angle in [*sorted(angles), "top"]:
        take = np.flatnonzero(~blocked[candidates[idx]])
        if not len(take):
            break
        ray = basis(angle)[2]
        orig = p[take] + 500 * ray
        hit, depth, _ = tree.intersect_ray_first(v, f, orig, np.tile(-ray, (len(take), 1)))
        open_ray = (hit < 0) | (depth > 500 - 0.25)
        blocked[candidates[idx[take[open_ray]]]] = True
        if baseline is not None and open_ray.any():
            # The contact itself may be stationary. Locate the exact strand
            # that moved away from the viewing ray and uncovered the seam.
            previous, vertices, covers = baseline
            old_hit, old_depth, _ = previous.intersect_ray_first(
                vertices, f, orig[open_ray], np.tile(-ray, (open_ray.sum(), 1))
            )
            cover = old_hit[(old_hit >= 0) & (old_depth <= 500 - 0.25)]
            covers.update(cover // per_lock if owners is None else owners[cover])
    return blocked
