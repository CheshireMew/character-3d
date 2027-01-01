"""Turn projected guides into closed, radially separated, asymmetric sections."""

import igl
import numpy as np
from igl.copyleft import cgal
from scipy.spatial import cKDTree

from .hair_clearance import contacts, solve
from .hair_overlap import exposed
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
from .strand_cards import ease, unit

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
    # Mirror the diagonal on the underside. Both sides must split the
    # same projected quad on the same diagonal, even near a curled tip.
    under = (i % sides) >= sides // 2
    f[: len(i)][under] = np.c_[i, j, j + sides][under]
    f[len(i) : 2 * len(i)][under] = np.c_[i, j + sides, i + sides][under]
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


def guide(a, model):
    if hasattr(a, "plan"):
        return
    p = a.target.copy()
    a.camera = model.projection(a.source[0]).copy()
    if a.mirror:
        a.camera[:, 0] *= -1
    if a.parent:
        par = model.locks[a.parent]
        guide(par, model)
        # Locate the join on the *projected* parent, independent of an
        # arbitrary sample index in the old three-dimensional solution.
        err = np.linalg.norm((par.plan - p[0]) @ a.camera.T, axis=1)
        idx = int(np.argmin(err + 0.15 * np.arange(N)[::-1]))
        a.origin = min(idx, N - 2)
        delta = par.plan[a.origin] - p[0]
        span = np.linalg.norm(np.diff(p, axis=0), axis=1).sum()
        correction = delta * min(1.0, span * 0.19 / max(1.0e-6, np.linalg.norm(delta)))
        p += delta - correction * ease(T[:, None])
    # Keep the observed x/z (or y/z) curve as the actual reference.
    p = smooth(p, 1.12)
    a.plan = p
    a.q, a.rest = chart(p)
    a.rest = smooth(a.rest, 1.6)
    a.q = canonical(smooth(a.q, 1.70))
    a.reference = a.plan.copy()
    # Independent smooth profile, taper to actual points at the two ends.
    width = smooth(a.widths, 2.45)
    w = width.mean(1)
    a.skew = (width[:, 0] - width[:, 1]) / np.maximum(1.0, w * 2)
    k = {
        "outer": 1.1,
        "fan": 1.14,
        "back": 1.13,
        "nape": 0.95,
        "cheek": 1.14,
        "fringe": 1.10,
    }[a.region]
    a.internal = model.overlap == "internal"
    a.width = w * k
    if a.internal:
        a.targets = [(a.camera, model.uv[a.source], 5.0)]
        for obs, score in a.evidence[1:]:
            if not a.mirror:
                a.targets.append((model.projection(obs[0]), model.uv[obs], 1 + 2 * score))
        # Let the drawn taper and asymmetric outline define each loose end.
        # The broad safety allowance for separated sheets is unnecessary here.
        a.width *= 1 + (1 / k - 1) * ease((T - 0.45) / 0.45)
        if a.region == "fringe" and not a.parent and a.source[0] == "F":
            # A straight under-lock behind crossed bangs must span the
            # part as the two side locks diverge. Keep the tip tapered.
            u = model.uv[a.source][:, 0]
            support = ease(1 - np.ptp(u) / max(1., 2 * w.max())) * ease(1 - abs(u.mean()) / 27)
            fill = ease((T - 0.28) / 0.32) * ease((1 - T) / 0.32)
            a.width += support * fill * w.max() * 1.6
        if a.region == "cheek":
            a.width *= 1 - 0.34 * ease((T - 0.59) / 0.34)
    if a.parent:
        a.width *= 0.91


def section(a):
    # A regular transverse frame on the scalp. The inside edge is limited by
    # the local bend radius so it never turns back against the centre curve.
    _, t, across = patch(a.q)
    speed = np.maximum(np.linalg.norm(np.gradient(a.q, axis=0), axis=1), 0.025)
    kappa = np.sum(np.gradient(t, axis=0) * across, axis=1) / speed
    limit = 0.68 / np.maximum(np.column_stack([kappa, -kappa]), 1.0e-4)
    # Enforce a nonlocal radius of reach as well. Adjacent tangents alone
    # miss the second flank of a U-turn. Opposing samples define the
    # bisector beyond which a boundary would fold across another station.
    chord = a.q[None, :, :] - a.q[:, None, :]
    dot = np.sum(chord * across[:, None, :], axis=-1)
    sq = np.sum(chord * chord, axis=-1)
    inv = 2 * dot / np.maximum(sq, 1.0e-7)
    inv[np.abs(np.arange(N)[:, None] - np.arange(N)) < 2] = 0
    reach = np.column_stack([inv.max(1), -inv.min(1)])
    limit = np.minimum(limit, 0.77 / np.maximum(1.0e-5, reach))
    base = a.width * 100 / a.rest
    w = base[:, None] * (1 + np.c_[a.skew, -a.skew] * (0.68 if a.internal else 0.40))
    w = np.minimum(w, limit)
    w = np.minimum(smooth(w, 1.65), limit)
    w *= (ease(T / 0.086) * ease((1 - T) / 0.145))[:, None] ** 0.52
    w[[0, -1]] = 0
    a.extent = w
    dx = X * np.where(X >= 0, w[:, :1], w[:, 1:])
    a.samples = canonical(a.q[:, None, :] + dx[:, :, None] * across[:, None, :])
    wi = w.mean(1)
    tangent = unit(np.gradient(a.plan, axis=0))
    front = np.cross(a.camera[0], a.camera[1])
    exposure = np.abs(np.sum(np.cross(tangent, across * SCALE) * front, axis=1))
    loose = ease((np.abs(a.plan[:, 0]) - 97) / 40) * ease((55 - a.plan[:, 2]) / 88)
    volume = 0.115 + (0.22 + 0.91 * loose) * ease((0.81 - exposure) / 0.74)
    a.depth = (0.15 + np.minimum(8.0, volume * wi)) * ease(wi / 1.2)
    a.depth *= 0.47 + 0.53 * ease(T / 0.30)
    a.depth *= ease((1.0 - T) / 0.19) ** 0.72
    a.depth = np.maximum(a.depth, 0.092 * ease(wi / 0.19))
    a.depth[[0, -1]] = 0.0
    a.bulge = a.depth[:, None] * Y
    a.tilt = dx * (0.033 * smooth(a.skew, 4.0)[:, None])
    a.tilt[[0, -1]] = 0.0


def foundation(center):
    # The opening follows the hairline, leaving the temples and eyes clear.
    na, nh = 192, 62
    angle = np.linspace(-np.pi, np.pi, na, endpoint=False)[None, :]
    hem = (
        39.0 - 105.0 * ease((abs(angle) - 0.56) / 1.04) + 4.0 * np.sin(7.0 * angle) ** 2
    )
    along = np.linspace(0.003, 1, nh)[:, None] * (
        np.pi / 2 * 100.0
        - np.minimum(hem, 0)
        - np.arcsin(np.maximum(hem, 0) / 100) * 100.0
    )
    phi = np.minimum(along / 100.0, np.pi * 0.5)
    vz = 100 * np.cos(phi) - np.maximum(along - np.pi * 50, 0.0)
    axis = np.stack(
        [np.sin(angle) * np.sin(phi) * 100.0, -np.cos(angle) * np.sin(phi) * 100.0, vz],
        axis=2,
    )
    radius = (
        104.35
        - 17 * ease((-vz - 39) / 66)
        + 0.32 * np.sin(angle * 34 + 2 * phi) * np.sin(phi) ** 2
    )
    axis[0, :, 2] = 100
    p = surface(axis, radius)
    v = np.vstack([p.reshape(-1, 3), [0, 0, 104.35 * SCALE[2]]])
    h = np.arange(na)
    a = np.arange((nh - 1) * na)
    b = a + 1 - (a % na == na - 1) * na
    f = np.vstack(
        [
            np.c_[a, a + na, b],
            np.c_[a + na, b + na, b],
            np.c_[h * 0 + len(v) - 1, h, np.roll(h, -1)],
        ]
    )
    color = np.tile([0.265, 0.205, 0.367], (len(v), 1))
    color[:-1] *= (
        1.0
        + 0.046 * np.sin(angle * 67 + 2.0 * phi)
        + 0.026 * np.sin(angle * 153 - 3 * phi)
    ).reshape(-1, 1)
    return Mesh("Scalp", v + center, f, normals(v, f), np.zeros((len(v), 2)), color)


def support(parts, center):
    # Actual face vertices, including its ink hull and ears under the hair.
    v = np.vstack(
        [
            m.v - center
            for m in parts
            if m.key in ("NX_Face", "NX_Lids", "NX_Eyes", "NX_Mouth", "NX_Body")
        ]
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
        distance[idx]
        + np.minimum(6.0, dist * 0.40)
        - np.maximum(0.0, dist - 7.0) * 0.83,
        axis=1,
    )
    cap = 105.45 - 16.5 * ease((-query[:, 2] - 41.0) / 66)
    angle = np.abs(np.arctan2(query[:, 0], -query[:, 1]))
    cap -= 20 * ease((-query[:, 2] - 30) / 40) * (1 - ease((angle - 0.67) / 0.4))
    return np.maximum(cap, np.maximum(low, value + 0.83))


def vertical_support(points, locks):
    """Return the upper surface under an accent, in the same frame."""
    v = np.ascontiguousarray(np.vstack([close(b.points) for b in locks]))
    f = np.vstack([FACES + i * (SIDES * (N - 2) + 2) for i in range(len(locks))])
    tree = igl.AABB()
    tree.init(v, f)
    p = points.reshape(-1, 3).copy()
    p[:, 2] = 320.0
    hit, d, _ = tree.intersect_ray_first(
        v, f, p, np.tile([0.0, 0.0, -1.0], (len(p), 1))
    )
    return np.where(hit >= 0, 320.0 - d, -500.0).reshape(points.shape[:-1])


def curl(a, locks):
    # Fit the distinct crown curl to a tilted elliptical arc. Its visible
    # curvature is more reliable than the guessed segment inside the part.
    seed = a.target
    start = 0.22
    ang = np.linspace(start, 1.525 * np.pi, N)
    radius = np.ptp(seed[:, 0]) * 0.533
    x = seed[:, 0].max() - radius - radius * np.sin(ang)
    y = (
        seed[0, 1]
        - 15.0
        - np.ptp(seed[:, 1]) * 0.34 * np.sin(ang)
        + 16 * (1 - np.cos(ang))
    )
    z0 = vertical_support(np.array([[x[0], y[0], 0]]), locks)[0]
    z = (
        z0
        + 0.5
        + (seed[:, 2].max() - z0) * (np.cos(start) - np.cos(ang)) / (1 + np.cos(start))
    )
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
    dist, idx = field.query(q, k=68)
    lower = np.max(r[idx] - np.maximum(0.0, dist - 4.0) * 0.6, axis=1)
    raised = np.maximum(lower + 3.5, soften(d, 124.0, 5.7))
    ear.v = surface(q, raised) + center


def solids(a, center):
    v = close(a.points) + center
    f = FACES
    if (
        np.sum(
            np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
            * (v[f[:, 0]] - center)
        )
        < 0
    ):
        f = f[:, ::-1].copy()
    normal = normals(v, f)
    uv = close(np.stack(np.meshgrid(X, T), -1))
    light = np.array([0.328, 0.244, 0.437])
    if a.region == "nape":
        light = np.array([0.253, 0.24, 0.414])
    if a.region == "cheek":
        light = np.array([0.33, 0.242, 0.438])
    # A stable phase for fine streaks, with no influence on the mesh.
    phase = float(sum(map(ord, a.key)) * 0.6 + int(a.key[1:]) * 0.53)
    light *= 1.0 + 0.10 * np.sin(phase * 2.36)
    if a.region == "curl":
        light *= 1.12
    color = light[None, :] * (0.82 + 0.18 * ease(uv[:, 1:] / 0.21))
    return Mesh(a.key, v, f, normal, uv, color, 1, phase=phase)


def evidence_offsets(locks, model):
    """Associate each crossing with the nearest station in each view.
    The right hand side is an image-plane target for a spline fit. It is
    never applied as an individual point displacement.
    """
    directions = {a.key: np.zeros((N, 3)) for a in locks}
    weights = {a.key: np.zeros(N) for a in locks}
    for c in model.honored:
        view = c["over"][0]
        _, x, y, s = model.cameras[view]
        uv = (np.array(c["at"]) - [x, y]) * [1 / s, -1 / s]
        basis = model.projection(view)
        for role in ("over", "under"):
            a = model.locks[model.owner[c[role]]]
            if a.key not in directions:
                continue
            uvw = a.points @ basis.T
            d2 = np.sum((uvw - uv) ** 2, axis=2)
            i, j = np.unravel_index(d2.argmin(), d2.shape)
            dist = d2[i, j] ** 0.5
            if dist > 48:
                continue
            delta = uv - uvw[i, j]
            mid = uv - uvw[i].mean(0)
            if delta @ mid < 0:
                continue
            # Wish for a small overlap, not coincident centre lines.
            delta += mid * min(1.0, 1.35 / max(np.linalg.norm(mid), 0.01))
            vote = delta @ basis
            normal = vote - (vote @ a.camera.T) @ a.camera
            main = vote - normal
            w = np.exp(-(((np.arange(N) - i) / 8.8) ** 2)) / (1 + (dist / 28) ** 2)
            directions[a.key] += w[:, None] * (normal * 1.35 + main * 0.59)
            weights[a.key] += w
    return {k: v / (weights[k][:, None] + 0.4) for k, v in directions.items()}


def affine_depth(vote, den):
    # Two modes of motion shared by every station. A uniform change of
    # depth translates a lock. A linear change tilts it along its length.
    C = np.stack([np.ones(N), 2 * T - 1], axis=1)
    return C @ np.linalg.solve((C.T * den) @ C, C.T @ vote)


def view_depth(a, points):
    """Fit depth along the primary rays, including partial secondary curves.

    Fit the visible drawing to the strand. Two oblique drawings need not
    start at the same point, so matching equal indices introduces drift.
    """
    from .hair_clearance import B, D1, D2

    normal = np.cross(*a.camera)
    M = (B.T @ B) * 0.18 + 0.012 * D1.T @ D1 + 0.0009 * D2.T @ D2
    rhs = np.zeros(B.shape[1])
    for camera, curve, confidence in a.targets[1:]:
        axis = camera @ normal
        if axis @ axis < 0.05:
            continue
        projected = points @ camera.T
        dist, j = cKDTree(projected).query(curve)
        w = (confidence / 3) / (1 + (dist / 25)**2)
        M += (axis @ axis) * (B[j].T * w) @ B[j]
        rhs += B[j].T @ (w * ((curve - projected[j]) @ axis))
    return B @ np.linalg.solve(M, rhs)


def register_curves(locks, model):
    from .hair_clearance import D1, D2, B

    # Reproject using the primary and the reliable secondary rays.
    # Fit the correction on the same 7 controls, not at individual stations.
    filt = B @ np.linalg.solve(B.T @ B + 0.0018 * D1.T @ D1 + 0.00010 * D2.T @ D2, B.T)
    crossings = evidence_offsets(locks, model)
    bank = {a.key: a for a in locks}
    for a in locks:
        p = surface(a.q, a.r)
        R = a.camera
        aim = a.reference
        move = ((aim - p) @ R.T) @ R
        away = np.cross(R[0], R[1])
        # Re-estimate depth from secondary views without changing primary uv.
        vote, den = np.zeros(N), np.full(N, 0.22)
        for k, score in a.evidence[1:]:
            if a.mirror and k[0] == "S":
                continue
            proj = model.projection(k[0])
            delta = model.uv[k] - p @ proj.T
            ray = proj @ away
            w = (0.15 + 0.85 * score) / (1 + np.sum(delta**2, axis=1) / 46**2)
            vote += w * (delta @ ray)
            den += w * (ray @ ray)
        mode = 0.6 * vote / den + 0.4 * affine_depth(vote, den)
        if a.internal and len(a.targets) > 1:
            mode = 0.22 * mode + 0.78 * view_depth(a, p + move)
        tangent = frame(a.q)[0] / SCALE
        # Compensate lateral movement with depth near the silhouette.
        dr = tangent @ away
        mode -= np.sum(move * tangent, axis=1) * dr / (0.29 + dr**2)
        shift = filt @ (move + crossings[a.key] + 0.93 * mode[:, None] * away)
        shift *= 0.85 / np.maximum(
            1.0, np.linalg.norm(shift, axis=1, keepdims=True) / 21
        )
        shift += (move - filt @ move) * (0.8 if a.internal else 0.48)
        a.plan = p + shift
        hidden = a.plan @ away
        a.plan += (smooth(hidden, 2.1) - hidden)[:, None] * away
    for a in sorted(locks, key=lambda a: -a.location):
        if a.parent:
            b = bank[a.parent]
            delta = b.plan[a.origin] - a.plan[0]
            a.plan += delta * (1 - ease(T[:, None]))
        a.q, r = chart(a.plan)
        a.q = canonical(smooth(a.q, 0.78))
        a.rest = smooth(r, 1.25)


def fit(model, locks, obs):
    for a in locks:
        section(a)
    query = np.stack([a.samples[:, :K] for a in locks])
    low = max_radial(*obs, query.reshape(-1, 3)).reshape(len(locks), N, K)
    for a, floor in zip(locks, low):
        a.floor = (floor - a.tilt[:, :K]).max(1)
    pairs = contacts(locks, model)
    model.clearance = solve(locks, pairs)
    return pairs


def settle(locks):
    # A common monotone mapping of upper layers. The same surface
    # coordinate uses the same map for both strands, preserving their
    # order and leaving free ends and the lower silhouette unchanged.
    for a in locks:
        high = ease((a.samples[:, :, 2] - 40.0) / 47)
        d = a.r[:, None] + a.bulge * a.scale + a.tilt
        d -= 0.49 * high * np.maximum(0, d - 105.0)
        a.points = surface(a.samples, d)


def refine_contacts(locks, pairs, model):
    """Return exact face conflicts to the joint solve as extra inequalities.

    Two wide ribbons can cross between the original chart samples. No point
    is displaced by the intersection test. Instead, all free curves are
    re-solved, using the colliding stations' actual transverse extents.
    """
    length = (N - 2) * SIDES + 2
    count = len(FACES)
    f = np.concatenate([FACES + i * length for i in range(len(locks))])
    cuts = {}
    for trial in range(12 if model.overlap == "internal" else 6):
        settle(locks)
        v = np.concatenate([close(a.points) for a in locks])
        hits = cgal.remesh_self_intersections(v, f, detect_only=True)[2]
        hits = hits[exposed(v, f, hits, count, model)]
        if not len(hits):
            model.clearance["exact_passes"] = trial + 1
            model.clearance["extra_constraints"] = len(cuts)
            return
        previous_cuts = cuts.copy()
        for u, w in hits:
            u, w = sorted((u, w))
            i, j = u // count, w // count
            if i == j:
                raise ValueError(f"截面回折，未发布 {locks[i].key}")

            # Include both adjacent stations defining each colliding face.
            def stations(face):
                vertices = FACES[face % count]
                return {
                    int(v // SIDES + 1)
                    if v < length - 2
                    else (0 if v == length - 2 else N - 1)
                    for v in vertices
                }

            for a in stations(u):
                for b in stations(w):
                    key = (i * N + a, j * N + b)
                    # A newly exposed section needs only a local separation.
                    # Increase the margin for repeat offenders, not unrelated locks.
                    old = previous_cuts.get(key)
                    gap = 0.42 + 0.27 * trial
                    if model.overlap == "internal":
                        gap = 0.21 if old is None else min(1.2, old + 0.18)
                    cuts[key] = gap
        extra = [
            (i, j, locks[i // N].depth[i % N], locks[j // N].depth[j % N], gap)
            for (i, j), gap in cuts.items()
        ]
        model.clearance = solve(locks, pairs, extra)
    raise ValueError("所需间距与造型冲突，未发布")


def shape_projection(model, locks, parts, center, *, stage="shape_projection"):
    """Fit a similarity copy of each reference curve between its actual
    endpoints. Restore the shape as far as all physical contacts allow.

    In internal mode, align positions before fitting the remaining bend.
    Reduce the step on a smooth interval around a contact. Always translate
    a whole section, preserving its cross-section and roll.
    """
    from .strand_cards import arc

    ids = {a.key: i for i, a in enumerate(locks)}
    align = stage == "alignment"
    n = len(locks)
    start = np.stack([a.points for a in locks])
    displacement = np.zeros((n, N, 3))
    for i, a in enumerate(locks):
        p = (a.points[:, 0] + a.points[:, SIDES // 2]) * 0.5
        if stage == "depth":
            # Depth can change without moving the primary drawing at all.
            # Keep forks on their parent and avoid transferring a depth
            # adjustment to a daughter that was drawn in a different view.
            if len(a.targets) > 1:
                delta = view_depth(a, p)
                weight = ease(T / 0.5) if a.parent else 1.
                ray = np.cross(*a.camera)
                displacement[i] = (weight * 8 * np.tanh(delta / 8))[:, None] * ray
            continue
        flat = p @ a.camera.T
        u = model.uv[a.source]
        # Match both endpoints by a single similarity, including rotation.
        z = u[:, 0] + 1j * u[:, 1]
        goal = flat[:, 0] + 1j * flat[:, 1]
        if abs(z[-1] - z[0]) < 0.05:
            continue
        ratio = (goal[-1] - goal[0]) / (z[-1] - z[0])
        if abs(ratio) < 0.35 or abs(ratio) > 2.4:
            continue
        path = (z - z[0]) * ratio + goal[0]
        length = arc(u)
        h = arc(flat)
        desired = np.interp(h / h[-1], length / length[-1], path)
        if align:
            # The old endpoint fit also locked in any displaced tips. Restore
            # their drawn positions, with a smooth transition from the root.
            absolute = np.interp(h / h[-1], length / length[-1], z)
            influence = ease(T / 0.52) if a.parent else 0.72 + 0.28 * ease(T / 0.5)
            desired = goal + influence * (absolute - goal)
        diff = desired - goal
        shift = np.c_[diff.real, diff.imag] @ a.camera
        normal = frame(a.q)[0] / SCALE
        ray = np.cross(*a.camera)
        c = normal @ ray
        # Transport along the scalp when the primary view allows it.
        shift -= ray * (np.sum(shift * normal, axis=1) * c / (0.11 + c * c))[:, None]
        if align and len(a.targets) > 1:
            depth = view_depth(a, p + shift)
            if a.parent:
                depth *= ease(T / 0.54)
            shift += 0.4 * depth[:, None] * ray
        budget = 18 if align else 12
        displacement[i] = shift / max(1.0, np.linalg.norm(shift, axis=1).max() / budget)
    if stage == "depth":
        for a in locks:
            if a.parent and a.source[0] != model.locks[a.parent].source[0]:
                displacement[ids[a.parent]] *= ease(abs(T - T[a.origin]) / 0.36)[:, None]
    # Carry the root of each daughter together with its parent.
    step = np.ones((n, N))
    # Ears and pendant are mounted after solving. The publish check
    # includes those parts and uses the actual exported precision.
    body = [p for p in parts if p.key != "NX_Ears"]
    V = np.concatenate([p.v for p in body]) - center
    F = np.concatenate(
        [p.f + i for p, i in zip(body, np.cumsum([0] + [len(m.v) for m in body[:-1]]))]
    )
    count = len(FACES)
    faces = np.vstack([FACES + j * ((N - 2) * SIDES + 2) for j in range(n)])
    baseline = None
    # Preserve signed changes of direction even at a constrained section.
    # Solve for the smoothest correction *to* the desired motion so the new
    # point of contact need not flatten the curl on either side.
    bend = np.diff(np.eye(N), n=2, axis=0)
    energy = np.eye(N) + 0.00055 * (N - 1)**4 * (bend.T @ bend)
    for iteration in range(11 if model.overlap == "internal" else 9):
        move = step[:, :, None] * displacement
        if model.overlap == "internal" and stage == "shape_projection" and iteration:
            for j in np.flatnonzero((step.min(1) < 1) & (step.max(1) > 0)):
                penalty = 1 / np.maximum(1e-9, step[j]) - 1
                if locks[j].parent:
                    penalty[0] = 1e12
                move[j] = np.linalg.solve(energy + np.diag(penalty), energy @ displacement[j])
                move[j, step[j] == 0] = 0
                if locks[j].parent:
                    move[j, 0] = 0
        for i in reversed(range(n)):
            a = locks[i]
            if a.parent:
                move[i] += (1 - ease(T[:, None])) * move[ids[a.parent], a.origin]
        attempt = start + move[:, :, None, :]
        v = np.vstack([close(p) for p in attempt])
        if iteration >= 5 and model.overlap == "internal":
            if baseline is None:
                base_v = np.vstack([close(p) for p in start])
                tree = igl.AABB()
                tree.init(base_v, faces)
                baseline = tree, base_v, set()
            baseline[2].clear()
        contact = cgal.remesh_self_intersections(v, faces, detect_only=True)[2]
        contact = contact[exposed(v, faces, contact, count, model, baseline=baseline)]
        head = cgal.intersect_other(v, faces, V, F, detect_only=True)[0]
        bad = np.unique(np.r_[contact.ravel(), head[:, 0]])
        if not len(bad):
            for a, p in zip(locks, attempt):
                a.points = p
            model.clearance[stage] = {
                "iterations": iteration + 1,
                "full_steps": int((step == 1).all(axis=1).sum()),
                "mean_fraction": round(float(step.mean()), 3),
            }
            return
        if model.overlap == "internal":
            damp = np.ones_like(step)
            for j in np.unique(bad // count):
                vertices = FACES[bad[bad // count == j] % count].ravel()
                station = np.minimum(vertices // SIDES + 1, N - 1)
                station[vertices == (N - 2) * SIDES] = 0
                distance = np.min(abs(T[None, :] - T[np.unique(station), None]), axis=0)
                damp[j] = 0.30 + 0.70 * ease(distance / 0.56)
                if iteration >= 4:
                    damp[j] = 0
            if baseline is not None:
                for j in baseline[2]:
                    damp[j] = 0
            # Daughters inherit movement of the attachment point, so share
            # the local reduction there, not along the entire parent curve.
            for j, a in enumerate(locks):
                if a.parent and damp[j].min() < 1:
                    p = ids[a.parent]
                    falloff = ease(abs(T - T[a.origin]) / 0.55)
                    damp[p] = np.minimum(damp[p], damp[j].min() + (1 - damp[j].min()) * falloff)
                    if iteration >= 6:
                        damp[p] = 0
            step *= damp
        else:
            coupled = set(bad // count)
            for i, a in enumerate(locks):
                if i in coupled and a.parent:
                    coupled.add(ids[a.parent])
            step[list(coupled)] *= 0.39
        step[step < 0.045] = 0.0
    # Unresolved contacts leave the entire feasible QP result unchanged.
    model.clearance[stage] = {"reverted": True}


def root_contact(model, locks):
    """Seat forks by smooth, bounded motions of the root end of the spline.

    Select the longest collision-free transition first. All sections
    translate rigidly and the tip and its tangent remain fixed.
    """
    solids = [close(a.points) for a in locks]
    for a in reversed(locks):
        if not a.parent:
            continue
        parent = model.locks[a.parent]
        p = a.points[0, 0]
        d, _, contact = igl.point_mesh_squared_distance(
            p[None, :], solids[parent.location], FACES
        )
        gap = float(np.sqrt(d[0]))
        if gap < 0.17:
            continue
        length = np.linalg.norm(np.diff(a.points.mean(1), axis=0), axis=1).sum()
        shift = (contact[0] - p) * min(1 - 0.15 / gap, 0.045 * length / gap)
        # Cull by triangle boxes, including faces with no contained vertex.
        reach = np.linalg.norm(shift) + 0.1
        region = a.points[:32].reshape(-1, 3)
        low = region.min(0) - reach
        high = region.max(0) + reach
        near = []
        for n, v in enumerate(solids):
            if n == a.location or np.any(v.max(0) < low) or np.any(v.min(0) > high):
                continue
            tri = v[FACES]
            ok = np.all((tri.max(1) >= low) & (tri.min(1) <= high), axis=1)
            if ok.any():
                near.append(tri[ok])
        if not near:
            continue
        other = np.vstack(near).reshape(-1, 3)
        idx = np.arange(len(other), dtype=np.int64).reshape(-1, 3)
        for fraction in (1.0, 0.7, 0.4):
            ranges = (0.5, 0.33, 0.23, 0.17)
            if model.overlap == "internal":
                ranges += (0.115, 0.08)
            for span in ranges:
                motion = (1 - ease(T / span))[:, None, None] * shift * fraction
                candidate = close(a.points + motion)
                changed = FACES
                if model.overlap == "internal":
                    # A buried intersection at the tip should not prevent
                    # seating an entirely separate fork at the root.
                    moved = np.any(candidate != solids[a.location], axis=1)
                    changed = FACES[moved[FACES].any(1)]
                if cgal.intersect_other(
                    candidate, changed, other, idx, detect_only=True, first_only=True
                )[0].size:
                    continue
                if cgal.remesh_self_intersections(
                    candidate, FACES, detect_only=True, first_only=True
                )[2].size:
                    continue
                a.points += motion
                solids[a.location] = candidate
                break
            else:
                continue
            break
    for a in locks:
        if a.parent:
            b = model.locks[a.parent]
            d = igl.point_mesh_squared_distance(
                a.points[0, :1], solids[b.location], FACES
            )[0]
            a.gap = float(np.sqrt(d[0]))


def build(model, parts, center):
    locks = [model.locks[k] for k in model.order if model.locks[k].region != "curl"]
    for idx, a in enumerate(locks):
        a.location = idx
        guide(a, model)
    obs = support(parts, center)
    fit(model, locks, obs)
    register_curves(locks, model)
    pairs = fit(model, locks, obs)
    refine_contacts(locks, pairs, model)
    if model.overlap == "internal":
        shape_projection(model, locks, parts, center, stage="alignment")
    shape_projection(model, locks, parts, center)
    if model.overlap == "internal":
        root_contact(model, locks)
        shape_projection(model, locks, parts, center, stage="depth")
    root_contact(model, locks)
    accents = [model.locks[k] for k in model.solid_keys[len(locks):]]
    for a in accents:
        curl(a, locks)
    hair = [solids(a, center) for a in locks + accents]
    mount_ears(parts, hair, center)
    return hair


def collision(ms):
    v = np.concatenate([m.v for m in ms])
    f = np.concatenate(
        [m.f + i for m, i in zip(ms, np.cumsum([0] + [len(m.v) for m in ms[:-1]]))]
    )
    hits = cgal.remesh_self_intersections(v, f, detect_only=True)[2]
    return hits
