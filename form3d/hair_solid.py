"""Turn projected guides into closed, radially separated, asymmetric sections."""

import igl
import numpy as np
from igl.copyleft import cgal
from scipy.ndimage import gaussian_filter1d, maximum_filter1d
from scipy.spatial import cKDTree

from .hair_reconstruction import (
    SCALE,
    N,
    T,
    canonical,
    chart,
    frame,
    smooth,
    soften,
    surface,
)
from .reconstruction_view import Mesh
from .strand_cards import arc, ease, resample, unit

SIDES = 16
RING = np.arange(SIDES) * 2 * np.pi / SIDES
X = np.cos(RING)
Y = np.sin(RING)
K = SIDES // 2 + 1


def normals(p, f):
    return igl.per_vertex_normals(
        np.ascontiguousarray(p, dtype=float), np.ascontiguousarray(f, dtype=np.int64)
    )


def topology(n, sides):
    first = np.arange((n - 2) * sides)
    i = first[:-sides]
    j = i + 1 - (i % sides == sides - 1) * sides
    h = np.arange(sides)
    f = np.concatenate(
        [
            np.c_[i, j, i + sides],
            np.c_[i + sides, j, j + sides],
            np.c_[h * 0 + len(first), np.roll(h, -1), h],
            np.c_[h * 0 + len(first) + 1, first[-sides:], np.roll(first[-sides:], -1)],
        ]
    )
    return f.astype(np.int64)


FACES = topology(N, SIDES)


def close(data):
    return np.concatenate([data[1:-1].reshape(-1, data.shape[-1]), data[[0, -1], 0]])


def patch(q):
    q = canonical(q)
    n = frame(q)[0]
    tangent = unit(np.gradient(q, axis=0))
    across = unit(np.cross(n, tangent))
    return n, tangent, across


def guide(a, model, active):
    if hasattr(a, "q"):
        return
    p = a.target.copy()
    if a.parent:
        b = model.locks[a.parent]
        guide(b, model, active)
        parent = surface(b.q, b.rest)
        i = round(a.join * (N - 1))
        if a.key in ("Q28", "Q87", "S61"):
            if a.key == "Q28":
                i = int(0.61 * (N - 1))
            uv = model.uv[a.key]
            axes = model.projection(a.key[0])
            p = parent[i] + (uv - uv[0]) @ axes
            if a.key == "Q28":
                p += np.array([8.0, 0.0, -4.0]) * T[:, None]
        if np.linalg.norm(p[0] - parent[i]) > 16:
            # A fork can have a shorter visible arc in another view.
            cost = np.linalg.norm(parent[:, None] - p[None, :35], axis=2)
            row, j = np.unravel_index(
                (cost + abs(np.arange(N)[:, None] - i) * 1.15 + np.arange(35) * 0.55).argmin(), cost.shape
            )
            i = min(row, N - 3)
            p = resample(p[j:], N)
        a.origin = i
        tangent = unit(np.gradient(parent, axis=0))[i]
        blend = np.exp(-((T / 0.17) ** 2))[:, None]
        p += (parent[i] - p[0]) * blend
        p = (
            parent[i]
            + (p - parent[i]) * ease(T[:, None] * 6)
            + tangent * (T * arc(p)[-1] * np.exp(-((T / 0.14) ** 2)))[:, None]
        )
        if a.region == "nape":
            # On lower forks a guessed root may point back into the fork.
            # Keep the parent tangent only if the tip continues forward.
            v = p[-1] - p[0]
            along = unit(v)
            bend = tangent - along * np.dot(tangent, along)
            p = p[0] + v * T[:, None] + bend * np.linalg.norm(v) * 0.16 * np.sin(np.pi * T[:, None])
    # Reparameterize both space and width monotonically on the scalp chart.
    q, d = chart(p)
    q = canonical(smooth(q, 3.5))
    u = arc(q)
    u = u / u[-1]
    a.plan = np.stack([np.interp(T, u, col) for col in p.T], 1)
    a.q = canonical(smooth(resample(q, N), 1.65))
    a.wing = a.key in ("F40", "F47", "F43", "F50", "F44", "F51", "S42", "S47", "S48", "M42", "M47", "M48")
    a.w = np.stack([np.interp(T, u, col) for col in a.widths.T], 1)
    a.w *= {"nape": 1.11, "cheek": 1.38, "fan": 1.55, "back": 1.23, "outer": 1.12, "fringe": 1.16}[a.region]
    if a.key.startswith(("M", "S")) and a.region == "fan":
        a.w *= 0.91
    if a.key.startswith(("S", "M")) and a.region == "outer":
        a.w *= 1.16
    if a.key in ("S27", "M27", "S28", "M28"):
        a.w *= 0.77
    if a.region == "cheek":
        a.w *= 1.0 - 0.30 * ease(T[:, None] / 0.72)
        a.w = np.minimum(a.w, (0.116 * arc(q)[-1]) * np.sin(np.pi * T)[:, None] ** 0.81)
    if a.parent:
        a.w *= 0.83
    if a.region == "nape":
        a.w *= 0.88
    if a.region == "fringe":
        a.w *= 1.11 - 0.26 * ease(T[:, None] / 0.9)
    if a.wing:
        a.w *= 1.08
    if a.key in ("F39", "F45", "F52", "B35", "B36", "F46", "F53", "F49", "F42"):
        a.w *= 1.31
    a.w = smooth(a.w, 1.25)
    a.w[[0, -1]] = 0
    a.rest = np.interp(T, u, smooth(d, 2.9))
    a.rest = np.maximum(a.rest, 90.0)
    if a.region == "nape":
        a.rest = np.maximum(a.rest - 7, 70.0)
    a.rest -= 4.0
    if a.key in ("B35", "B36", "F45", "F52"):
        a.rest += 11 * ease((T - 0.25) / 0.55)
    if a.wing:
        a.rest -= 6.0 * np.sin(np.pi * T)
    if a.region == "cheek":
        a.rest -= 12 * ease((-a.plan[:, 2] - 30.0) / 58.0)
    if a.region == "nape":
        a.rest = 102.0 - 9.0 * ease((T - 0.70) / 0.30) + 7.0 * np.sin(T * np.pi)
    a.tight = np.ones(N)
    a.extra = np.zeros(N)
    a.location = active.index(a.key)


def section(a):
    q = a.q
    _, t, across = patch(q)
    # The envelope cannot turn more tightly than the guide's inner bend.
    speed = np.linalg.norm(np.gradient(q, axis=0), axis=1)
    turn = np.sum(np.gradient(t, axis=0) * across, axis=1) / np.maximum(speed, 0.02)
    limit = 0.72 / np.maximum(np.column_stack([turn, -turn]), 1e-5)
    maxwidth = np.minimum(limit, a.w * 100.0 / a.rest[:, None])
    w = np.minimum(smooth(maxwidth, 2.15), limit) * a.tight[:, None]
    w[[0, -1]] = 0.0
    # Asymmetry includes both lateral offsets and a slowly changing roll.
    wi = w.mean(1)
    a.depth = (np.minimum(2.52, 0.10 * wi + 0.45) + 0.035 * wi) * ease(wi / 1.7)
    a.depth *= 0.36 + 0.64 * ease(T / 0.24)
    a.depth *= 0.65
    if a.wing:
        a.depth = (0.92 * np.minimum(a.w.mean(1), 11.0) + 0.17 * wi) * ease(T / 0.39)
    if a.key in ("F46", "F53", "B35", "B36"):
        a.depth += 0.23 * wi + 0.38 * ease((1 - T) / 0.21)
    if a.region == "nape":
        a.depth *= 0.8
    if a.region == "fan":
        a.depth *= 0.76
    if a.parent:
        a.depth *= 0.86
    a.depth *= 0.62
    a.depth[[0, -1]] = 0.0
    bias = (w[:, 1] - w[:, 0]) / np.maximum(0.8, wi)
    tilt = 0.038 * np.sin(T * 4 + a.location * 2.4) + 0.04 * bias
    dx = X[None, :] * np.where(X[None, :] >= 0, w[:, 0:1], w[:, 1:])
    a.samples = canonical(q[:, None, :] + across[:, None, :] * dx[:, :, None])
    a.thickness = a.depth[:, None] * Y[None, :] + dx * tilt[:, None] * (0.4 + 0.6 * T[:, None])
    a.thickness[[0, -1]] = 0.0


def foundation(center):
    # The opening follows the hairline, leaving the temples and eyes clear.
    na, nh = 192, 62
    angle = np.linspace(-np.pi, np.pi, na, endpoint=False)[None, :]
    hem = 39.0 - 105.0 * ease((abs(angle) - 0.56) / 1.04) + 4.0 * np.sin(7.0 * angle) ** 2
    along = np.linspace(0.003, 1, nh)[:, None] * (
        np.pi / 2 * 100.0 - np.minimum(hem, 0) - np.arcsin(np.maximum(hem, 0) / 100) * 100.0
    )
    phi = np.minimum(along / 100.0, np.pi * 0.5)
    vz = 100 * np.cos(phi) - np.maximum(along - np.pi * 50, 0.0)
    axis = np.stack([np.sin(angle) * np.sin(phi) * 100.0, -np.cos(angle) * np.sin(phi) * 100.0, vz], axis=2)
    radius = 104.35 - 17 * ease((-vz - 39) / 66) + 0.32 * np.sin(angle * 34 + 2 * phi) * np.sin(phi) ** 2
    axis[0, :, 2] = 100
    p = surface(axis, radius)
    v = np.vstack([p.reshape(-1, 3), [0, 0, 104.35 * SCALE[2]]])
    h = np.arange(na)
    a = np.arange((nh - 1) * na)
    b = a + 1 - (a % na == na - 1) * na
    f = np.vstack(
        [np.c_[a, a + na, b], np.c_[a + na, b + na, b], np.c_[h * 0 + len(v) - 1, h, np.roll(h, -1)]]
    )
    color = np.tile([0.265, 0.205, 0.367], (len(v), 1))
    color[:-1] *= (
        1.0 + 0.046 * np.sin(angle * 67 + 2.0 * phi) + 0.026 * np.sin(angle * 153 - 3 * phi)
    ).reshape(-1, 1)
    return Mesh("Scalp", v + center, f, normals(v, f), np.zeros((len(v), 2)), color)


def support(parts, center):
    # Actual face vertices, including its ink hull and ears under the hair.
    v = np.vstack(
        [m.v - center for m in parts if m.key in ("NX_Face", "NX_Lids", "NX_Eyes", "NX_Mouth", "NX_Body")]
    )
    q, d = chart(v)
    select = (d > 45) & (q[:, 2] > -131)
    return q[select], d[select]


def max_radial(uv, distance, query):
    # Floor in a common surface chart. The lower back can tuck inward
    # below the occiput, independently of the forehead.
    low = 93.0 - 46 * ease((-query[:, 2] - 31) / 75)
    tree = cKDTree(uv)
    dist, idx = tree.query(query, k=6)
    value = np.max(
        distance[idx] + np.minimum(6.0, dist * 0.40) - np.maximum(0.0, dist - 7.0) * 0.83, axis=1
    )
    cap = 105.45 - 16.5 * ease((-query[:, 2] - 41.0) / 66)
    angle = np.abs(np.arctan2(query[:, 0], -query[:, 1]))
    cap -= 20 * ease((-query[:, 2] - 30) / 40) * (1 - ease((angle - 0.67) / 0.4))
    return np.maximum(cap, np.maximum(low, value + 0.83))


def neighbors(locks, obstacles):
    uv = np.stack([a.samples[:, :K] for a in locks])
    flat = uv.reshape(-1, 3)
    low = max_radial(*obstacles, flat).reshape(len(locks), N, K)
    ij = cKDTree(flat).query_pairs(2.55, output_type="ndarray")
    ij = ij[ij[:, 0] // (N * K) != ij[:, 1] // (N * K)]
    bucket = ij[:, 1] // (N * K)
    reorder = np.argsort(bucket, kind="stable")
    starts = np.searchsorted(bucket, np.arange(len(locks) + 1), sorter=reorder)
    for idx, a in enumerate(locks):
        r = ij[reorder[starts[idx] : starts[idx + 1]]]
        prev, here = r.T
        tilt = a.thickness[:, :K]
        a.floor = np.max(low[idx] + a.depth[:, None] * 2 * Y[None, :K] - tilt, axis=1)
        a.near = (prev, here % (N * K))
    return np.empty((len(locks), N, K), float)


def envelope(preferred, bound, sigma=3.0):
    # Smooth upper majorant. The centre cannot dip below a measured support.
    d = np.maximum(preferred, bound)
    j = np.arange(N) * 2.35
    bound = np.maximum(
        np.maximum.accumulate(bound + j) - j, np.maximum.accumulate((bound - j)[::-1])[::-1] + j
    )
    d = np.maximum(d, bound)
    for _ in range(4):
        d = np.maximum(bound, gaussian_filter1d(d, sigma, mode="nearest"))
    width = gaussian_filter1d(maximum_filter1d(d, 3), 1.3)
    return np.maximum(bound, np.maximum(width - 0.25, d))


def pack(locks, obstacles):
    roof = neighbors(locks, obstacles)
    for i, a in enumerate(locks):
        prev, here = a.near
        upper = roof.ravel()[prev]
        hit = np.full(N * K, -1e4)
        np.maximum.at(hit, here, upper)
        underside = a.thickness[:, :K] - 2 * a.depth[:, None] * Y[None, :K]
        bound = np.max(hit.reshape(N, K) - underside, axis=1) + 0.35
        a.r = envelope(a.rest, np.maximum(bound, a.floor) + a.extra, 3.1)
        if a.wing:
            # Preserve hooked ends even where the projected width is almost
            # parallel to the viewing ray.
            profile = np.maximum(a.rest - 1, a.floor)
            end = ease((T - 0.6) / 0.4)
            aim = profile + (a.r - profile) * (1 - 0.72 * end)
            a.r = np.maximum(aim, np.maximum(bound, a.floor) + a.extra)
        if not a.parent:
            # Let a root tuck under the following arch before adding it
            # to the height map, so it cannot lift every subsequent lock.
            stop = np.maximum(bound, a.floor)
            t = 1 - ease(T / 0.24)
            a.r -= t * np.maximum(0.0, a.r - np.maximum(stop, smooth(stop, 1.6)))
        roof[i] = a.r[:, None] + a.thickness[:, :K]
        a.points = surface(a.samples, a.r[:, None] + a.thickness)


def align(locks):
    # Reproject after packing. Only the observable components drive the
    # correction. Preserve a smooth depth field across each entire guide.
    for a in locks:
        axis = 1 if a.key[0] in "SM" else 0
        if a.key.startswith("H") or a.region == "nape":
            continue
        new = surface(a.q, a.r)
        correction = a.plan - new
        correction[:, 1 - axis] = 0.0
        correction = smooth(correction, 4.3)
        norm = np.maximum(1.0, np.linalg.norm(correction, axis=1, keepdims=True) / 21)
        power = 0.84 if a.region in ("cheek", "back", "fringe") else 0.51
        if a.parent:
            power = power * ease(T[:, None] / 0.24)
        a.q = canonical(smooth(chart(new + power * correction / norm)[0], 1.3))
        section(a)


def vertical_support(points, locks):
    """Return the upper surface under an accent, in the same frame."""
    v = np.ascontiguousarray(np.vstack([close(b.points) for b in locks]))
    f = np.vstack([FACES + i * (SIDES * (N - 2) + 2) for i in range(len(locks))])
    tree = igl.AABB()
    tree.init(v, f)
    p = points.reshape(-1, 3).copy()
    p[:, 2] = 320.0
    hit, d, _ = tree.intersect_ray_first(v, f, p, np.tile([0.0, 0.0, -1.0], (len(p), 1)))
    return np.where(hit >= 0, 320.0 - d, -500.0).reshape(points.shape[:-1])


def reconcile(model, locks):
    """A single shared update from the actual five projected footprints.

    Match nearby points on the *two facing edges* at annotated contacts.
    A far-away label or one in conflict with its parent can't drag the
    entire hairstyle into the image plane. Each station has a trust radius.
    """
    bank = {a.key: a for a in locks}
    goal = {k: np.zeros((N, 3)) for k in bank}
    vote = {k: np.zeros(N) for k in bank}
    for mark in model.honored:
        u, v = mark["over"], mark["under"]
        i, j = model.owner[u], model.owner[v]
        if i not in bank or j not in bank:
            continue
        _, cx, cy, ppm = model.cameras[u[0]]
        at = (np.array(mark["at"]) - [cx, cy]) * [1, -1] / ppm
        axis = model.projection(u[0])
        # Choose facing points, allowing the feature to shift a little
        # along each curve instead of equating normalized arc parameters.
        sites = []
        for k in (i, j):
            p = bank[k].points @ axis.T
            d = np.linalg.norm(p - at, axis=2)
            t = np.argmin(d.min(1))
            sites.append((t, p[t, d[t].argmin()], d[t].min(), p[t].mean(0)))
        if max(m[2] for m in sites) > 39:
            continue
        if max(m[2] for m in sites) < 1.6:
            continue
        mid = 0.38 * at + 0.31 * (sites[0][1] + sites[1][1])
        for key, (idx, near, dist, midpoint), other in zip((i, j), sites, sites[::-1]):
            a = bank[key]
            weight = 1.0 / (1 + (dist / 21.0) ** 2)
            if key[0] == u[0]:
                weight *= 2.0
            if idx < 6 and a.parent:
                continue
            join = unit(other[3] - midpoint)
            step = mid - near + join * min(2.5, 0.28 * dist)
            step = step / max(1.0, np.linalg.norm(step) / 11.0)
            impulse = weight * np.exp(-(((np.arange(N) - idx) / 7.8) ** 2))
            goal[key] += impulse[:, None] * (step @ axis)
            vote[key] += impulse
    for a in locks:
        w = vote[a.key]
        if not w.any() or a.region == "cheek" or a.key in ("F51", "F52", "F44", "F45", "H10", "H11"):
            continue
        base = a.points.mean(1)
        move = goal[a.key] / (w[:, None] + 0.66)
        move *= ease(T[:, None] / 0.18)
        if a.region in ("fringe", "outer"):
            move *= 0.74
        new, r = chart(base + move)
        delta = new - chart(base)[0]
        a.q = canonical(a.q + smooth(delta, 2.4))
        a.rest += smooth(r - chart(base)[1], 2.4)
        # Locks need enough width near a crossing to expose the overlap.
        a.w *= 1 + 0.14 * w[:, None] / (0.75 + w[:, None])
        section(a)


def curl(a, locks):
    # Fit the distinct crown curl to a tilted elliptical arc. Its visible
    # curvature is more reliable than the guessed segment inside the part.
    seed = a.target
    start = 0.22
    ang = np.linspace(start, 1.525 * np.pi, N)
    radius = np.ptp(seed[:, 0]) * 0.533
    x = seed[:, 0].max() - radius - radius * np.sin(ang)
    y = seed[0, 1] - 15.0 - np.ptp(seed[:, 1]) * 0.34 * np.sin(ang) + 16 * (1 - np.cos(ang))
    z0 = vertical_support(np.array([[x[0], y[0], 0]]), locks)[0]
    z = z0 + 0.5 + (seed[:, 2].max() - z0) * (np.cos(start) - np.cos(ang)) / (1 + np.cos(start))
    p = np.c_[x, y, z]
    tang = unit(np.gradient(p, axis=0))
    side = unit(np.cross([0.0, -1.0, 0.0], tang))
    out = unit(np.cross(tang, side))
    w = a.widths.mean(1) * 0.95 * ease(T / 0.12)
    w[[0, -1]] = 0.0
    a.points = p[:, None, :] + w[:, None, None] * (
        X[None, :, None] * side[:, None, :] + 0.71 * Y[None, :, None] * out[:, None, :]
    )
    diff = vertical_support(a.points, locks) - a.points[:, :, 2]
    a.points[:, :, 2] += diff.max() + 0.22


def mount_ears(parts, hair, center):
    """Reseat ear bases on the finished hairstyle, not the old hairstyle."""
    ear = next(m for m in parts if m.key == "NX_Ears")
    q, d = chart(ear.v - center)
    uv, r = chart(np.vstack([m.v - center for m in hair]))
    field = cKDTree(uv)
    dist, idx = field.query(q, k=44)
    lower = np.max(r[idx] - np.maximum(0.0, dist - 3.0) * 0.6, axis=1)
    raised = np.maximum(lower + 1.8, soften(d, 124.0, 5.7))
    ear.v = surface(q, raised) + center


def solids(a, center):
    v = close(a.points) + center
    f = FACES
    if np.sum(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]) * (v[f[:, 0]] - center)) < 0:
        f = f[:, ::-1].copy()
    normal = normals(v, f)
    uv = close(np.stack(np.meshgrid(X, T), -1))
    light = np.array([0.328, 0.244, 0.437])
    if a.region == "nape":
        light = np.array([0.253, 0.24, 0.414])
    if a.region == "cheek":
        light = np.array([0.33, 0.242, 0.438])
    phase = float(sum(map(ord, a.key)) * 0.6 + int(a.key[1:]) * 0.53)
    light *= 1.0 + 0.10 * np.sin(phase * 2.36)
    if a.region == "curl":
        light *= 1.12
    color = light[None, :] * (0.82 + 0.18 * ease(uv[:, 1:] / 0.21))
    return Mesh(a.key, v, f, normal, uv, color, 1, phase=phase)


def branch_fit(model, locks, center, parts):
    """Dock each fork on the closest free part of its parent surface.

    A displacement is accepted only if the resulting tapered section is
    regular and all the changed triangles clear the surrounding geometry.
    """
    by_key = {a.key: a for a in locks}
    family = [a for a in locks if a.parent]
    available = []
    for a in locks:
        v = close(a.points)
        available.append([a.key, v, FACES])
    for m in parts:
        available.append([m.key, m.v - center, m.f])
    for a in reversed(family):
        parent = by_key[a.parent]
        p = a.points[0, 0]
        lead = unit(a.points[5].mean(0) - p)
        shape = close(parent.points)
        gap, _, hit = igl.point_mesh_squared_distance(p[None, :], shape, FACES)
        a.before = float(np.sqrt(gap[0]))
        if a.before < 0.25:
            continue
        # Probe a few upstream or lateral attachment points as alternatives
        # if a measured layer lies on the direct line to the nearest point.
        delta = shape - p
        pref = np.linalg.norm(delta, axis=1) + np.maximum(delta @ lead, 0.0) * 1.35
        sites = [hit[0]]
        for j in pref.argsort():
            if all(np.linalg.norm(shape[j] - u) > 2.3 for u in sites):
                sites.append(shape[j])
            if len(sites) >= 10 or pref[j] > a.before + 9:
                break
        fraction = np.minimum(
            0.38, np.maximum(0.14, (a.before + 6) * 1.6 / max(1, arc(a.points.mean(1))[-1]))
        )
        n = int(np.ceil(fraction * (N - 1))) + 1
        region = np.vstack([a.points[:n].reshape(-1, 3), sites])
        low = region.min(0) - 4
        high = region.max(0) + 4
        nearby = []
        for name, v, f in available:
            if name == a.key:
                continue
            use = np.all((v >= low) & (v <= high), 1)
            if use.any():
                selected = f[use[f].any(1)]
                if len(selected):
                    nearby.append((v, selected))
        if not nearby:
            continue
        other = np.vstack([v for v, _ in nearby])
        triangles = np.vstack(
            [
                f + offset
                for (_, f), offset in zip(nearby, np.cumsum([0] + [len(v) for v, _ in nearby[:-1]]))
            ]
        )
        active = FACES[(FACES < (n - 1) * SIDES).any(1)]
        for dest in sites:
            shift = dest - p
            if np.dot(shift, lead) > 0.63 * max(0.001, np.linalg.norm(shift)):
                continue
            attempt = (
                a.points
                + shift
                * (1.0 - 0.15 / max(0.16, np.linalg.norm(shift)))
                * (1 - ease(T / fraction))[:, None, None]
            )
            v = close(attempt)
            if cgal.intersect_other(v, active, other, triangles, detect_only=True, first_only=True)[0].size:
                continue
            if cgal.remesh_self_intersections(v, FACES, detect_only=True, first_only=True)[2].size:
                continue
            a.points = attempt
            available[a.location][1] = v
            break
        else:
            # A layer between the two roots can block a translation of the
            # whole first section. Re-loft only the hidden prefix, looking
            # for an exposed point on the same parent further downstream.
            done = False
            for j in [3, 6, 10, 15, 19]:
                if j >= n + 5:
                    break
                ring = a.points[j]
                tip = ring.mean(0)
                _, _, closest = igl.point_mesh_squared_distance(tip[None, :], shape, FACES)
                trial_sites = [closest[0], *sites[:5]]
                for end in trial_sites:
                    dist = np.linalg.norm(tip - end)
                    if dist < 0.27 or dist > max(22, a.before + 6):
                        continue
                    end = end + unit(tip - end) * 0.13
                    if np.dot(tip - end, lead) < -0.45 * dist:
                        continue
                    trial = a.points.copy()
                    curve = np.linspace(0.0, 1.0, j + 1)[:, None, None]
                    trial[: j + 1] = end + (ring - end) * curve
                    v = close(trial)
                    check = FACES[(FACES < j * SIDES).any(1)]
                    if cgal.intersect_other(v, check, other, triangles, detect_only=True, first_only=True)[
                        0
                    ].size:
                        continue
                    if cgal.remesh_self_intersections(v, FACES, detect_only=True, first_only=True)[2].size:
                        continue
                    a.points = trial
                    available[a.location][1] = v
                    done = True
                    break
                if done:
                    break
    for a in family:
        v = close(by_key[a.parent].points)
        a.gap = float(np.sqrt(igl.point_mesh_squared_distance(a.points[0, :1], v, FACES)[0][0]))


def flare(locks):
    # Spread the lower mass towards the atlas hem. Apply a common monotone
    # warp so nearby locks, including the inner row, continue to fit.
    for a in locks:
        q, r = chart(a.points)
        weight = 1.0 - 0.52 * ease((q[:, :, 2] - 8) / 79.0)
        a.points = surface(q, 105.0 + (r - 105.0) * weight)
        x, y, z = np.moveaxis(a.points, -1, 0)
        under = ease((46 - z) / 128)
        x += 20 * np.sign(x) * under * ease((abs(x) - 74) / 35) * ease((179 - abs(x)) / 70)
        y += 5 * under * ease((y - 40) / 67)


def build(model, parts, center):
    order = [k for k in model.order if model.locks[k].region != "curl"]
    locks = [model.locks[k] for k in order]
    for a in locks:
        guide(a, model, order)
        section(a)
    obs = support(parts, center)
    pack(locks, obs)
    align(locks)
    pack(locks, obs)
    reconcile(model, locks)
    for a in sorted(locks, key=lambda a: a.location, reverse=True):
        if not a.parent:
            continue
        par = model.locks[a.parent]
        base = par.q[a.origin]
        t = ease(T[:, None] / 0.24)
        a.q = canonical(a.q + (base - a.q[0]) * (1 - t))
        a.q = canonical(smooth(a.q, 1.1))
        section(a)
    pack(locks, obs)
    a = model.locks["F01"]
    flare(locks)
    branch_fit(model, locks, center, parts)
    curl(a, locks)
    hair = [solids(b, center) for b in locks + [a]]
    mount_ears(parts, hair, center)
    return hair


def collision(ms):
    v = np.concatenate([m.v for m in ms])
    f = np.concatenate([m.f + i for m, i in zip(ms, np.cumsum([0] + [len(m.v) for m in ms[:-1]]))])
    hits = cgal.remesh_self_intersections(v, f, detect_only=True)[2]
    return hits
