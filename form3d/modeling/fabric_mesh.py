"""Simulation-only reduction of imported meshes. Render vertices and UV islands stay intact."""

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree
import igl

from ..geometry import Part
from ..validation import require, positive, fields


def groups(n, pairs):
    graph = coo_matrix((np.ones(len(pairs)), pairs.T), shape=(n, n))
    return connected_components(graph, directed=False)[1]


def unique_faces(v, f):
    ordered = np.sort(f, axis=1)
    _, ids = np.unique(ordered, axis=0, return_index=True)
    f = f[ids]
    return f[igl.doublearea(v, f) > 1.0e-9]


def simulation_mesh(p, panel):
    """Collapse only connected vertices inside each cell, not adjacent cloth layers."""
    eps = panel.get("weld_mm", 1.0e-6)
    require(type(eps) in (int, float) and np.isfinite(eps) and eps >= 0, "焊接间距不能为负")
    v, remap = np.unique(p.v, axis=0, return_inverse=True)
    remap = remap.ravel()
    if eps == 0:
        v, remap = p.v, np.arange(len(p.v))
    elif eps:
        near = cKDTree(v).query_pairs(eps, output_type="ndarray")
        if len(near):
            roots = groups(len(v), near)
            _, keep = np.unique(roots, return_index=True)
            v, remap = v[keep], roots[remap]
    f = unique_faces(v, remap[p.f])
    require(len(f), "模拟网格没有有效三角面", "geometry", part=p.name)
    merged = len(p.v) - len(v)
    target = panel.get("target_faces", len(p.f))
    require(type(target) is int and 1 <= target <= len(p.f), "目标面数超出范围")
    grid = 0.0
    if len(f) > target:
        edges = igl.edges(f)
        area = igl.doublearea(v, f).sum() * 0.5
        origin = v.min(axis=0)
        size = (area / target) ** 0.5
        # Preserve the original orientation and never send a branched edge into QEM.
        best = None
        for _ in range(14):
            cell = np.floor((v - origin) / size).astype(np.int64)
            ids = groups(len(v), edges[(cell[edges[:, 0]] == cell[edges[:, 1]]).all(axis=1)])
            count = np.bincount(ids)
            centroids = np.column_stack([np.bincount(ids, weights=x) / count for x in v.T])
            candidate = unique_faces(centroids, ids[f])
            if len(candidate) and (
                best is None or abs(len(candidate) - target) < abs(len(best[1]) - target)
            ):
                best = (centroids, candidate, ids, size)
            if not len(candidate) or abs(len(candidate) - target) <= 0.04 * target:
                break
            size *= max(1.09, (len(candidate) / target) ** 0.5) if len(candidate) > target else 0.88
        require(best is not None, "无法建立布料控制网格", "geometry", part=p.name)
        v, f, ids, grid = best
        remap = ids[remap]
    kept, tri = np.unique(f, return_inverse=True)
    low = Part(p.name, v[kept], tri.reshape(-1, 3))
    # Every particle follows the centroid of its actual source vertices at each pose.
    means = coo_matrix(
        (np.ones(len(remap)), (remap, np.arange(len(remap)))), shape=(len(v), len(remap))
    ).tocsr()[kept]
    means = means.multiply(1.0 / np.asarray(means.sum(axis=1))).tocsr()
    low = Part(p.name, means @ p.v, low.f)
    tree = cKDTree(low.v)
    dist, nearest = tree.query(p.v)
    compact = np.full(len(v), -1, int)
    compact[kept] = np.arange(len(kept))
    present = compact[remap] >= 0
    nearest[present] = compact[remap[present]]
    if "max_distance_mm" in panel:
        sq = igl.point_mesh_squared_distance(p.v, low.v, low.f)[0]
        require(
            sq.max() <= positive(panel["max_distance_mm"], "max_distance_mm") ** 2,
            "控制网格偏差超限",
            "mapping",
            part=p.name,
            peak_mm=float(np.sqrt(sq.max())),
        )
    info = dict(
        welded=merged,
        source_faces=len(p.f),
        simulation_faces=len(low.f),
        cell_mm=float(grid),
        max_particle_distance_mm=float(dist.max()),
    )
    return low, means, nearest, info


def pin_indices(p, rule):
    fields(rule, "axis min_mm max_mm")
    require(
        rule.get("axis", "z") in ("x", "y", "z") and ("min_mm" in rule or "max_mm" in rule),
        "固定范围需要一个轴及其上下限",
    )
    values = p.v[:, "xyz".index(rule.get("axis", "z"))]
    idx = np.flatnonzero((values >= rule.get("min_mm", -np.inf)) & (values <= rule.get("max_mm", np.inf)))
    require(len(idx) > 0, "固定范围内没有顶点", "mapping", part=p.name)
    return idx


def field(source, delta, query, spacing):
    """Blend displacement, not position. Nearby layers may share a single smooth field."""
    from itertools import product

    origin = source.min(0)

    def stencil(pos):
        xyz = (pos - origin) / spacing
        lower = np.floor(xyz).astype(np.int64)
        t = xyz - lower
        t = t * t * (3 - 2 * t)
        corners = np.asarray(list(product((0, 1), repeat=3)))
        weight = np.prod(np.where(corners[None, :, :], t[:, None, :], 1 - t[:, None, :]), axis=2)
        return lower[:, None, :] + corners[None, :, :], weight

    a, w = stencil(source)
    b, q = stencil(query)
    _, inverse = np.unique(np.vstack([a.reshape(-1, 3), b.reshape(-1, 3)]), axis=0, return_inverse=True)
    ia, ib = np.split(inverse.ravel(), [w.size])
    counts = np.bincount(ia, weights=w.ravel(), minlength=int(inverse.max()) + 1)
    value = np.column_stack(
        [np.bincount(ia, weights=(w * x[:, None]).ravel(), minlength=len(counts)) for x in delta.T]
    )
    cell = ib.reshape(q.shape)
    denom = (q * counts[cell]).sum(axis=1)
    displacement = np.einsum("ij,ijk->ik", q, value[cell]) / np.maximum(denom, 1.0e-12)[:, None]
    miss = denom < 1.0e-10
    if miss.any():
        displacement[miss] = delta[cKDTree(source).query(query[miss])[1]]
    return displacement
