"""Transfer simulated displacement without shearing split seams or folding slivers."""

from dataclasses import replace
import numpy as np
from scipy.sparse import coo_matrix, eye
from scipy.sparse.linalg import spsolve
from igl.copyleft.cgal import intersect_other
from ..validation import positive, require


def intersections(a, b):
    hits = intersect_other(a.v, a.f, b.v, b.f, detect_only=True)[0]
    return set(map(tuple, hits))


def areas(part, points):
    a, b, c = points[part.f].transpose(1, 0, 2)
    return np.cross(b - a, c - a)


def inversions(part, points):
    a, b = areas(part, part.v), areas(part, points)
    return np.flatnonzero(((a * b).sum(axis=1) <= 0) & (np.linalg.norm(a, axis=1) > 1.0e-10))


def regularizer(v, f):
    # Unit face weights give the very thin triangles of imported cloth enough
    # influence. Penalize gradients of displacement, never absolute positions.
    a, b, c = v[f].transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    denom = (normal**2).sum(1)
    ok = denom > 1.0e-18
    G = np.cross(normal[:, None, :], np.stack([c - b, a - c, b - a], axis=1))[ok] / denom[ok, None, None]
    ff = f[ok]
    M = coo_matrix(
        (
            np.einsum("ijk,ilk->ijl", G, G).ravel(),
            (np.repeat(ff, 3, axis=1).ravel(), np.tile(ff, 3).ravel()),
        ),
        shape=(len(v), len(v)),
    )
    return M.tocsr()


def stiffen(v, clusters, weight):
    # A single local affine transform preserves separation. Penalize only
    # deviations from it, with a small ridge term for nearly coincident faces.
    ids = np.asarray(clusters, int)
    xyz = v[ids]
    u, s, _ = np.linalg.svd(xyz - xyz.mean(axis=1, keepdims=True), full_matrices=False)
    size = ids.shape[1]
    W = np.eye(size) - 1.0 / size - (u * (s**2 / (s**2 + 0.7**2))[:, None, :]) @ u.transpose(0, 2, 1)
    return coo_matrix(
        ((W * weight).ravel(), (np.repeat(ids, size, axis=1).ravel(), np.tile(ids, (1, size)).ravel())),
        shape=(len(v), len(v)),
    ).tocsr()


def finish(sim, scene, points):
    checks = sim.rule.get("prevent_new", [])
    explicit = sim.rule.get("relax_mm")
    threshold = sim.rule.get("max_surface_strain")
    if not (checks or sim.couple or sim.proxies or explicit is not None or threshold is not None):
        return points, []
    length = positive(explicit if explicit is not None else (sim.couple or 8) / 8, "relax_mm")
    names = list(points)
    for pair in checks:
        require(
            isinstance(pair, list)
            and len(pair) == 2
            and pair[0] != pair[1]
            and set(pair) <= scene.keys()
            and set(pair) & points.keys(),
            "相交检查需要一对部件，至少一件是裁片",
        )
        names.extend(k for k in pair if k not in names)
    keep = {k: mask.copy() for k, mask in sim.fixed.items()}
    for row in sim.rule.get("seams", []):
        for k, edge in (row["a"], row["b"]):
            keep[k][sim.edge(k, edge)] = True
    # Use the same degree of freedom at coincident points only for coupled
    # layers. Static supports and independent panels get separate domains.
    coords = []
    domains = []
    fixed = []
    delta = []
    for i, k in enumerate(names):
        p = scene[k]
        coords.append(p.v)
        domains.append(np.full(len(p.v), -1 if sim.couple and k in points else i))
        fixed.append(keep[k] if k in points else np.ones(len(p.v), bool))
        delta.append(points.get(k, p.v) - p.v)
    source = np.vstack(coords)
    _, first, index = np.unique(
        np.c_[source, np.concatenate(domains)], axis=0, return_index=True, return_inverse=True
    )
    v = source[first]
    index = index.ravel()
    indices = dict(zip(names, np.split(index, np.cumsum([len(a) for a in coords])[:-1])))
    faces = {k: indices[k][scene[k].f] for k in names}
    count = np.bincount(index)
    dx = np.column_stack([np.bincount(index, weights=x) / count for x in np.vstack(delta).T])
    locked = np.bincount(index, weights=np.concatenate(fixed)) > 0
    free = ~locked
    matrix = eye(len(v), format="csr") + length**2 * regularizer(v, np.vstack([faces[k] for k in points]))
    if threshold is not None:
        from igl import edges

        positive(threshold, "max_surface_strain")
        i, j = edges(np.vstack([faces[k] for k in points])).T
        lengths = np.linalg.norm(v[i] - v[j], axis=1)
        valid = lengths > 1.0e-8
        i, j, lengths = i[valid], j[valid], lengths[valid]
    out = np.zeros_like(v)
    for k in points:
        ids = indices[k][keep[k]]
        out[ids] = delta[names.index(k)][keep[k]]
    base = {(a, b): intersections(scene[a], scene[b]) for a, b in checks}
    accepted_scale = 1.0
    for step in range(12):
        if free.any():
            rhs = dx[free] - matrix[free][:, locked] @ out[locked]
            out[free] = spsolve(matrix[free][:, free], rhs)
        require(np.isfinite(out).all(), "布料细节校正没有收敛", "geometry")
        overstretched = 0
        if threshold is not None:

            def strain(scale):
                return np.abs(
                    np.linalg.norm((v[i] - v[j]) + scale * (out[i] - out[j]), axis=1) / lengths - 1
                )

            change = strain(1.0)
            accepted_scale = 1.0
            # When a hard anchor prevents further diffusion, backtrack along
            # the feasible displacement. Never relax an explicit seam target.
            if (
                step >= 7
                and np.any(change > threshold)
                and not np.any(out[locked])
                and not sim.rule.get("seams")
            ):
                low, high = 0.0, 1.0
                for _ in range(16):
                    mid = 0.5 * (low + high)
                    if strain(mid).max() <= threshold:
                        low = mid
                    else:
                        high = mid
                require(low > 0, "布面边长约束没有可用解", "geometry")
                accepted_scale = low
                out *= low
                change = strain(1.0)
            mask = change > threshold + 1.0e-8
            overstretched = int(mask.sum())
            if overstretched:
                a, b = i[mask], j[mask]
                weight = (
                    np.maximum(1.0, (length / lengths[mask]) ** 2)
                    * np.maximum(1.0, change[mask] / threshold - 1)
                    * 2 ** min(step, 6)
                )
                matrix += coo_matrix(
                    (np.r_[weight, weight, -weight, -weight], (np.r_[a, b, a, b], np.r_[a, b, b, a])),
                    shape=matrix.shape,
                ).tocsr()
        updated = {k: replace(scene[k], v=scene[k].v + out[indices[k]]) for k in points}
        folds = np.vstack([faces[k][inversions(scene[k], p.v)] for k, p in updated.items()])
        contacts = []
        report = []
        for (a, b), original in base.items():
            hits = intersections(updated.get(a, scene[a]), updated.get(b, scene[b]))
            added = hits - original
            report.append(
                dict(
                    parts=[a, b],
                    before=len(original),
                    after=len(hits),
                    added=len(added),
                    removed=len(original - hits),
                    iterations=step,
                )
            )
            contacts.extend(np.r_[faces[a][x], faces[b][y]] for x, y in sorted(added))
        if not len(folds) and not contacts and not overstretched:
            if threshold is not None:
                for k in points:
                    sim.info.setdefault(k, {})["displacement_scale"] = accepted_scale
            return {k: p.v for k, p in updated.items()}, report
        if len(folds):
            matrix += stiffen(v, folds, 1.0e5 * length**2)
        if contacts:
            matrix += stiffen(v, contacts, 1.0e5 * length**2)
    require(
        False,
        "最终布面仍有翻转、边长变化超限或新增相交，请调整位移、固定范围或层间距",
        "geometry",
        folds=len(folds),
        contacts=report,
        overstretched=overstretched,
    )
