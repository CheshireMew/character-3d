"""Visibility measurements on the final hair in head-local millimetres."""

import numpy as np

from .geometry import Part
from .hair.geometry import length


def scene(parts):
    """A single BVH, with the source part recoverable from each hit."""
    vertices, faces, ends = [], [], []
    count = offset = 0
    for part in parts.values():
        vertices.append(part.v)
        faces.append(part.f + offset)
        offset += len(part.v)
        count += len(part.f)
        ends.append(count)
    return Part("review", np.vstack(vertices), np.vstack(faces)), np.asarray(ends)


def coverage(hair, head, samples=3200, directions=32, *, views=()):
    """Stratify by area and trace an outward hemisphere at each sample.

    Ignore back-facing rays and record anatomical occlusion separately.
    No assumption that every head has a scalp or that it is spherical.
    """
    if not head or "scalp" not in head:
        return {"status": "unavailable", "reason": "noScalp"}
    scalp = head["scalp"]
    tri = scalp.v[scalp.f]
    cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    area = length(cross)
    acc = np.cumsum(area)
    if not len(acc) or acc[-1] < 1e-8:
        return {"status": "unavailable", "reason": "emptyScalp"}
    ids = acc.searchsorted((np.arange(samples) + .5) * (acc[-1] / samples))
    # Reproducible points so a second preview compares the same scalp sites.
    a, b = np.random.default_rng(0).random((2, samples))
    a = np.sqrt(a)
    points = np.einsum("ni,nij->nj", np.c_[1-a, a*(1-b), a*b], tri[ids])
    normals = cross[ids] / area[ids, None]
    inward = np.sum(normals * (points - scalp.bounds.mean(0)), axis=1) < 0
    normals[inward] *= -1
    k = np.arange(directions)
    # Equal solid angles in the local hemisphere, including the normal.
    z = 1 - k / directions
    az = k * (np.pi * (3 - np.sqrt(5)))
    r = np.sqrt(1 - z*z)
    ref = np.eye(3)[np.abs(normals).argmin(1)]
    u = np.cross(normals, ref)
    u /= length(u)[:, None]
    v = np.cross(normals, u)
    rays = (u[:, None] * (r*np.cos(az))[:, None]
            + v[:, None] * (r*np.sin(az))[:, None]
            + normals[:, None] * z[:, None]).reshape(-1, 3)
    starts = points.repeat(directions, axis=0) + .015 * rays
    hits, _, _ = hair.tree.intersect_ray_first(hair.v, hair.f, starts, rays)
    misses = np.flatnonzero(hits < 0)
    outside = misses
    for name, part in head.items():
        if not len(outside):
            break
        if name in ("head", "face", "scalp"):
            blocked, _, _ = part.tree.intersect_ray_first(
                part.v, part.f, starts[outside], rays[outside]
            )
            outside = outside[blocked < 0]
    counts = np.bincount(outside // directions, minlength=samples)
    worst = []
    for i in np.argsort(-counts)[:5]:
        if not counts[i]:
            break
        index = outside[outside // directions == i][0]
        worst.append(dict(pointMm=points[i].round(2).tolist(),
                          direction=rays[index].round(3).tolist(), escapes=int(counts[i])))
    result = dict(status="leaks" if len(outside) else "covered", sites=samples,
                directions=directions, rays=len(rays), blockedByHead=len(misses)-len(outside),
                escaped=len(outside), exposedSites=int(np.count_nonzero(counts)), worst=worst)
    if views:
        from .geometry import basis
        # Use the same scalp sites for every camera. Exclude the back side
        # and head occlusion, but count a hole no matter which panel caused it.
        blockers=scene({k:v for k,v in head.items() if k in ("head","face","scalp")})[0]
        result["byView"]={}
        for view in views:
            n=basis(view)[2]
            pts=points[normals@n>0]
            for obj in (blockers,hair):
                if not len(pts):
                    break
                hit,_,_=obj.tree.intersect_ray_first(obj.v,obj.f,pts+.015*n,np.tile(n,(len(pts),1)))
                pts=pts[hit<0]
            result["byView"][view]=dict(visibleSites=len(pts),examplesMm=pts[:3].round(2).tolist())
    return result


def upper_openings(model, head, views=("front", "three", "side", "left", "back")):
    """Measure actual background between silhouettes, separate from exposed scalp.

    Shoot parallel rays through the upper half of the head and parting.
    A through-gap has a hit on both sides, but none through hair OR head.
    Keep intentional negative space in the report. Do not modify geometry.
    """
    from scipy.ndimage import binary_fill_holes, find_objects, label
    from .geometry import basis

    parts = {**head, **model}
    shape, ends = scene(parts)
    names = tuple(parts)
    scalp = head.get("scalp")
    if scalp is None:
        return {}
    bottom = float(scalp.bounds[:, 2].mean())
    top = float(shape.bounds[1, 2])
    result = {}
    # Bound the cost for arbitrary user-defined panels far away from the head.
    step = max(1.0, float(np.linalg.norm(np.ptp(shape.bounds, axis=0))) / 640)
    for view in views:
        right, up, normal = basis(view)
        x, _, depth = np.stack((right, up, normal)) @ shape.v.T
        xx, zz = np.meshgrid(
            np.arange(x.min(), x.max() + step, step), np.arange(bottom, top, step)
        )
        starts = (
            xx.ravel()[:, None] * right
            + zz.ravel()[:, None] * up
            + (depth.max() + step) * normal
        )
        first, _, _ = shape.tree.intersect_ray_first(
            shape.v, shape.f, starts, np.tile(-normal, (len(starts), 1))
        )
        face = first.reshape(xx.shape)
        hit = face >= 0
        filled = np.logical_or.accumulate(hit, axis=1)
        filled &= np.logical_or.accumulate(hit[:, ::-1], axis=1)[:, ::-1]
        enclosed = binary_fill_holes(hit)
        ids, _ = label(filled & ~hit)
        gaps = []
        for k, (rows, cols) in enumerate(find_objects(ids), 1):
            mask = ids[rows, cols] == k
            if mask.sum() < 4:
                continue
            # Distinguish the width across the gap from a long oblique slit.
            r, start, end = max(
                (
                    (r, a, b)
                    for r, line in enumerate(mask)
                    for a, b in np.flatnonzero(
                        np.diff(np.r_[False, line, False])
                    ).reshape(-1, 2)
                ),
                key=lambda run: run[2] - run[1],
            )
            y, left, right_edge = rows.start + r, cols.start + start, cols.start + end
            owners = ends.searchsorted(face[y, [left - 1, right_edge]], side="right")
            gaps.append(
                {
                    "kind": "enclosed" if enclosed[y, left] else "open",
                    "between": [names[i] for i in owners],
                    "widthMm": round(float((end - start) * step), 2),
                    "atZmm": round(float(zz[y, 0]), 2),
                    "heightMm": round(float(mask.shape[0] * step), 2),
                    "areaMm2": round(float(mask.sum() * step**2), 2),
                }
            )
        result[view] = sorted(
            gaps, key=lambda g: (g["kind"] != "enclosed", -g["areaMm2"])
        )[:5]
    return {"stepMm": step, "fromZmm": bottom, "byView": result}


def emergence(model, cages, head):
    """Find the first *visible* section, not just the position of the root.

    Subdivision keeps the original vertex indices. Probe both skins at those
    indices, but use their final positions including seating and tip release.
    """
    parts = {**model, **(head or {})}
    combined, ends = scene(parts)
    order = {name: i for i, name in enumerate(parts)}
    probes, rows = [], []
    start = 0
    for name, cage in cages.items():
        key = "hair." + name
        if key not in model or not cage.skins:
            continue
        grid = cage.skins[0]
        points = model[key].v[grid]
        # Measure actual breadth across the two skins. A fork introduces
        # tightly spaced columns, so a fraction of vertex count is biased.
        columns = points.mean(1)
        section = np.cumsum(length(np.diff(columns, axis=1)), axis=1)
        section = np.pad(section, ((0, 0), (1, 0)))
        stop = start + grid.size
        rows.append((name, order[key], start, stop, grid, section,
                     cage.uv[grid, 1].mean((1, 2))))
        probes.append(points.reshape(-1, 3))
        start = stop
    if not rows:
        return []
    pts = np.vstack(probes)
    # Sample at eye level, above the part, and directly overhead.
    views = [(yaw, pitch) for pitch in (0, 45) for yaw in range(0, 360, 45)] + [(0, 90)]
    first = {}
    for yaw, pitch in views:
        a, b = np.radians([yaw, pitch])
        n = np.array([np.sin(a)*np.cos(b), -np.cos(a)*np.cos(b), np.sin(b)])
        distance = (combined.v @ n).max() + 1 - pts @ n
        hit, depth, _ = combined.tree.intersect_ray_first(
            combined.v, combined.f, pts + n * distance[:, None], np.tile(-n, (len(pts), 1))
        )
        owner = np.searchsorted(ends, hit, side="right")
        seen = (hit >= 0) & (abs(depth - distance) < .08)
        for name, idx, lo, hi, grid, section, t in rows:
            visible = (seen[lo:hi] & (owner[lo:hi] == idx)).reshape(grid.shape).any(1)
            stations = np.flatnonzero(visible.sum(1) >= 2)
            if not len(stations):
                continue
            i = stations[0]
            width = section[i, -1]
            span = np.ptp(section[i, visible[i]]) / max(width, 1e-8)
            score = (-i, span)
            if name not in first or score > first[name][0]:
                first[name] = (score, dict(panel=name, view=[yaw, pitch],
                                   firstAt=round(float(t[i]), 3),
                                   sectionMm=round(float(width), 2),
                                   visibleFraction=round(float(span), 3)))
    return [value for _, value in first.values()]
