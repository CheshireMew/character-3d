"""Surface construction and clearance forces for orthographic hair guides."""

import numpy as np
from scipy.linalg import solve
from scipy.spatial import cKDTree

from .geometry import Part, loft
from .hair.geometry import guide_data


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


def batch(parts):
    offsets = np.cumsum([0] + [len(p.v) for p in parts])
    return Part(
        "support", np.vstack([p.v for p in parts]), np.vstack([p.f + o for p, o in zip(parts, offsets)])
    )
