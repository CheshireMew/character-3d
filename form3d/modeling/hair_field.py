"""Regularized 3-D field fitted jointly to all cameras, with explicit layer offsets."""

from dataclasses import replace

import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates
from scipy.spatial import cKDTree
from scipy.spatial.distance import cdist
from igl.copyleft import cgal

from ..validation import require, positive
from ..hair.rays import first_depth, ray_directions
from .deform import unit
from .hair_intersections import exact
from .fabric_finish import inversions


def constraints(d, lines, mapping, scene, rows, limit, layers):
    points, system = [], []

    def add(line, projector, shift, weight):
        points.append(line)
        system.append(
            np.concatenate(
                (np.broadcast_to(projector, (len(line), 3, 3)), shift[:, :, None]),
                axis=2,
            )
            * np.broadcast_to(weight, (len(line),))[:, None, None]
        )

    for k, name in mapping.items():
        view = d.curves[k]["view"]
        axes = d.axes[view][:2]
        line = lines[name]
        uv = d.project(line, view)
        # Closest points in a sliding arc-length window avoid pulling a
        # foreshortened curl onto a different branch of the drawing.
        dist = cdist(uv, d.obs[k])
        penalty = np.abs(np.subtract.outer(np.arange(len(line)), np.arange(len(line))))
        hit = np.argmin(dist + 0.55 * penalty, axis=1)
        target = 0.8 * d.obs[k][hit] + 0.2 * d.obs[k]
        shift = (target - uv) @ axes
        weight = d.curves[k].get("weight", 1.0) / (
            1.0 + (np.linalg.norm(shift, axis=1) / (limit * 0.75)) ** 2
        )
        add(line, axes.T @ axes, shift, weight)
    for name, lift in layers.items():
        require(
            name in lines and np.isfinite(lift) and abs(lift) <= limit,
            "层间位移超过限制或部件不存在",
        )
        line = lines[name]
        direction = unit(line - d.center)
        profile = np.sin(np.linspace(0, np.pi / 2, len(line)))
        add(
            line,
            direction[:, :, None] * direction[:, None, :],
            direction * (lift * profile[:, None]),
            4.0,
        )
    anchors = []
    for m, r in zip(d.marks, rows):
        if r["at_mark"] == "unresolved":
            continue
        vid = m["view"]
        _, cx, cy, s = d.cams[vid]
        ax = d.axes[vid]
        xy = (np.array(m["at"]) - [cx, cy]) * [1, -1] / s
        # Pin the actual surface hits, including the lower layer. A curve
        # centre is not a valid substitute for a confirmed silhouette.
        if exact(r):
            origin = (d.center + xy @ ax[:2] + ax[2] * d.reach)[None]
            for name in r["mapped"]:
                z = first_depth(scene[name], origin, ray_directions(-ax[2], 1))[0]
                anchors.append(origin[0] - z * ax[2])
            continue
        for name in r.get("missing_at_mark", []):
            line = lines[name]
            uv = d.project(line, vid)
            pos = np.linalg.norm(uv - xy, axis=1).argmin()
            if np.linalg.norm(uv[pos] - xy) < limit * 2:
                add(line[[pos]], ax[:2].T @ ax[:2], ((xy - uv[[pos]]) @ ax[:2]), 5.0)
    require(points, "没有可用的发流对应或分层输入", "mapping")
    return np.vstack(points), np.vstack(system), anchors


def displacement(p, samples, equations, spacing, limit):
    # Normal equations of a moving least-squares vector field. Each orthographic
    # observation supplies two equations. A small prior damps unknown depths.
    h = spacing * 0.5
    lo = samples.min(0) - 3 * spacing
    shape = np.ceil((samples.max(0) - lo + 3 * spacing) / h).astype(int) + 1
    require(np.prod(shape, dtype=float) < 1800000, "控制点间距过密，请增加 spacing_mm")
    index = np.rint((samples - lo) / h).astype(int)
    grid = np.zeros((*shape, 3, 4))
    np.add.at(grid, tuple(index.T), equations)
    grid = gaussian_filter(grid, (1.65, 1.65, 1.65, 0, 0))
    weight = np.trace(grid[:, :, :, :, :3], axis1=-1, axis2=-2)
    matrix = grid[..., :3] + (0.012 + weight[..., None, None] * 0.04) * np.eye(3)
    coeff = np.linalg.solve(matrix, grid[..., 3:])[..., 0]
    amp = np.linalg.norm(coeff, axis=-1, keepdims=True)
    coeff *= np.minimum(1.0, limit / np.maximum(amp, 1.0e-9))
    coords = ((p - lo) / h).T
    return np.column_stack(
        [
            map_coordinates(c, coords, order=2, mode="nearest")
            for c in np.moveaxis(coeff, -1, 0)
        ]
    )


def hits(scene, names, baseline=None):
    # Include nearby obstacles, excluding pairs of unrelated stationary faces.
    objects = [scene[k] for k in names]
    size = sum(len(p.f) for p in objects)
    box = np.stack([p.bounds for p in objects])
    lo, hi = box[:, 0].min(0), box[:, 1].max(0)
    objects.extend(
        p
        for k, p in scene.items()
        if k not in names and (p.bounds[1] >= lo).all() and (p.bounds[0] <= hi).all()
    )
    offsets = np.cumsum([0] + [len(p.v) for p in objects[:-1]])
    xyz = np.vstack([p.v for p in objects])
    faces = np.vstack([p.f + i for i, p in zip(offsets, objects)])
    pairs = cgal.remesh_self_intersections(xyz, faces, True, False)[2]
    if not len(pairs):
        return np.empty((0, 3))
    idx = np.unique(pairs[pairs < size])
    if baseline is not None:
        # Existing clips often intersect a tuft. Retain a contact only when
        # every incident moving triangle has its exact original coordinates.
        before = np.vstack([baseline[k].v for k in names])
        idx = idx[np.any(xyz[faces[idx]] != before[faces[idx]], axis=(1, 2))]
    return xyz[faces[idx]].reshape(-1, 3)


def move(p, v):
    if p.shading is None:
        return replace(p, v=v)
    # Rotate the authored normal by the shortest rotation between geometric normals.
    q = replace(p, v=v)
    a, b = p.geometric_normals, q.geometric_normals
    w = np.cross(a, b)
    cross = np.cross(w, p.shading)
    out = (
        p.shading
        + cross
        + np.cross(w, cross) / np.maximum(1 + (a * b).sum(1, keepdims=True), 1.0e-8)
    )
    return replace(q, shading=unit(out))


def compatible(a, b):
    return not (
        (a["at_mark"] == "visible" and b["at_mark"] != "visible")
        or (a["status"] == "matched" and b["status"] != "matched")
    )


def solve(d, scene, mapping, row, initial, rows):
    rounds = row.get("rounds", 2)
    require(type(rounds) is int and 0 <= rounds <= 8, "rounds 应在 0 到 8 之间")
    if not rounds:
        return scene, rows, []
    spacing = positive(row.get("spacing_mm", 17.0), "spacing_mm")
    limit = positive(row.get("limit_mm", 12.0), "limit_mm")
    stretch = positive(row.get("max_stretch", 0.34), "max_stretch")
    layers = row.get("layers", {})
    names = d.parts
    end = np.cumsum([len(scene[k].v) for k in names])
    xyz = np.vstack([initial[k].v for k in names])
    static = [p.v for k, p in scene.items() if k not in names]
    frozen = []
    if static:
        dist = cKDTree(np.vstack(static)).query(
            xyz, distance_upper_bound=spacing * 0.45
        )[0]
        frozen.extend(xyz[dist < min(spacing * 0.12, 2.0)])
    edges = []
    for k, offset in zip(names, np.r_[0, end[:-1]]):
        i, j = initial[k].graph.nonzero()
        edges.append(np.stack([i[i < j] + offset, j[i < j] + offset]))
    i, j = np.hstack(edges)
    rest = np.linalg.norm(xyz[i] - xyz[j], axis=1)
    history = []
    for iteration in range(rounds):
        v = np.vstack([scene[k].v for k in names])
        points, terms, anchors = constraints(
            d,
            d.lines(scene),
            mapping,
            scene,
            rows,
            limit,
            layers if not iteration else {},
        )
        delta = displacement(v, points, terms, spacing, limit)
        fixed = frozen + anchors
        protected = set()
        scale = 1.0
        ok = False
        for _ in range(12):
            shift = delta
            if fixed:
                dist = cKDTree(np.asarray(fixed)).query(
                    v, distance_upper_bound=spacing
                )[0]
                t = np.clip((dist - spacing * 0.12) / (spacing * 0.88), 0, 1)
                shift = shift * (t * t * (3 - 2 * t))[:, None]
            for _ in range(18):
                test = v + shift * scale
                strain = abs(np.linalg.norm(test[i] - test[j], axis=1) - rest)
                if (strain <= rest * stretch + 1.0e-7).all() and np.linalg.norm(
                    test - xyz, axis=1
                ).max() <= limit + 1.0e-8:
                    break
                scale *= 0.8
            else:
                break
            if scale < 0.012:
                break
            trial = dict(scene)
            for k, x in zip(names, np.split(test, end[:-1])):
                trial[k] = move(scene[k], x)
            check = d.evaluate(trial, mapping)
            lost = [
                m for m, (a, b) in enumerate(zip(rows, check)) if not compatible(a, b)
            ]
            if lost:
                for m in lost:
                    for k in rows[m]["mapped"] + [check[m]["foremost"]]:
                        if k in names and k not in protected:
                            fixed.extend(scene[k].v)
                            protected.add(k)
                scale *= 0.90
                continue
            bad = [
                trial[k].v[trial[k].f[inversions(initial[k], trial[k].v)]].reshape(-1, 3)
                for k in names
            ]
            bad = np.vstack(bad + [hits(trial, names, initial)])
            if len(bad):
                frozen.extend(bad)
                fixed.extend(bad)
                scale *= 0.8
                continue
            scene, rows = trial, check
            layers = {}
            ok = True
            history.append(
                dict(
                    scale=scale,
                    peak_mm=float(np.linalg.norm(test - v, axis=1).max()),
                    contacts=0,
                    inversions=0,
                    held=len(fixed),
                )
            )
            break
        if not ok:
            break
    return scene, rows, history
