"""Joint placement of overlapping hair cages on a shared radial chart."""

import numpy as np
from scipy.spatial import cKDTree

from .designer_groom import DrapedPanel
from .designer_hair_bends import (
    release_profile as release_profile, tip_roll, turn_offset as turn_offset, turn_sections as turn_sections,
)
from .designer_hair_cage import faces
from .geometry import Part
from .validation import require
from .hair.geometry import length, smoother


def curl_rim(model, cages, nets, support, layout, strength, reference):
    """Roll only the final strip, backing off independently at contacts."""
    from dataclasses import replace
    from . import designer_axis_guard as guard
    from .designer_hair_cage import ContactIndex, subdivide, taper
    from .validation import Problem
    from .hair.surface_constraints import check_faces

    # A broad framing lock needs a longer transition than the outer flyaway.
    neck = {"underturn.0": (26, 1, 20), "underturn.1": (29, 2, 28),
            "collar.L": (22, 1, 13), "collar.R": (22, 1, 13)}
    roles = {**neck, "return": (51, 7, 2), "jaw": (32, 4, 1), "sideroll": (34, 8, 3),
             "sidesweep": (42, 5, 3), "backsweep": (43, 6, 4),
             "side.0": (31, 4, 2), "side.1": (28, 5, 2),
             "hem.0": (31, 4, 2), "hem.1": (34, 6, 2), "rim.2": (28, 4, 1)}
    contacts = ContactIndex()
    limits = guard.limits(layout["guard"])
    limit = limits["maxReversal"]
    results = []
    for name, cage in cages.items():
        role = name.removesuffix(".mirror")
        if role not in roles or name not in nets:
            continue
        key = "hair."+name
        p, net = nets[name]
        for i,(grid,pole) in enumerate(cage.tails):
            if p.ids[i] in getattr(p,"returns",{}):
                continue
            cage, part = cages[name], model[key]
            path = np.vstack((cage.vertices[grid].mean((1,2)), cage.vertices[pole]))
            accepted = 0.
            rise, kind = 0., "unchanged"
            variants = {}
            modes = ("free", "seated", "outer") if role in ("return","sidesweep","backsweep","jaw") else ("free","seated")
            if role in neck:
                modes = ("under",)
            for gain,mode in ((k,m) for k in (1.,.6,.3) for m in modes):
                if mode not in variants:
                    shift = tip_roll(path, strength, *roles[role], mode)
                    if not shift.any():
                        break
                    delta = np.zeros_like(cage.vertices)
                    delta[grid] = shift[:-1,None,None,:]
                    delta[pole] = shift[-1]
                    step = subdivide(replace(cage,vertices=delta)).vertices if layout.get("level",1) else delta
                    variants[mode] = delta, step
                delta, step = variants[mode]
                trial = replace(part, v=part.v+gain*step)
                try:
                    check_faces(trial)
                    stats = taper(replace(net,vertices=trial.v.copy()),layout.get("minimum",1))
                    if stats[i]["maxTurn"] > 63:
                        continue
                except Problem:
                    continue
                if any(len(contacts(trial,b)) for b in (*support,*model.values()) if b is not part):
                    continue
                tracks = guard.tails(p, replace(net, vertices=trial.v))
                if tracks[0][i][2] > limits["maxPinch"]:
                    continue
                if "arc" in getattr(p, "spec", {}) and p.view != "back":
                    # A lifted pole can clear the next lock yet leave a
                    # visible notch in the far-side silhouette.
                    arcs = guard.arc_profiles({key:trial}, [(p,tracks)], reference)
                    if any(d > limit for arc in arcs for k,d in arc.items()
                           if k.endswith("ReversalMm")):
                        continue
                model[key] = trial
                cages[name] = replace(cage, vertices=cage.vertices+gain*delta)
                accepted = gain
                rise, kind = gain*delta[pole,2], mode
                break
            results.append(dict(tip=p.ids[i], fraction=accepted, mode=kind,
                                riseMm=round(float(rise),2)))
    return results


def settle_hem(model, cages, support, layout, profile, contacts):
    """Carry a narrow bottom opening below the overlap line as one course."""
    from dataclasses import replace
    from . import designer_axis_guard as guard
    from .validation import Problem
    limit = layout["guard"].get("flankGap")
    if limit is None:
        return None
    missing = []
    gaps = guard.flank_gaps(model, profile, limit, missing)
    if not missing:
        return {"dropMm": 0.}
    edge = profile.hem - .05*(profile.top-profile.hem)
    if any(r["gapMm"] > limit and r["heightMm"] > edge+6 for r in gaps.values()):
        return {"dropMm": 0.}
    # Find the nearest level with sufficient overlap. Fade out the
    # displacement together on both sides of every neighbouring surface.
    def lower(v, distance):
        out = v.copy()
        out[:,2] -= distance * smoother((edge+48-v[:,2])/38) * smoother((abs(v[:,0])-36)/43)
        return out
    for distance in (2., 4., 6.):
        trial = {k: replace(p, v=lower(p.v,distance)) for k,p in model.items()}
        issues = []
        guard.flank_gaps(trial, profile, limit, issues)
        if issues:
            continue
        try:
            contacts(trial, support)
        except Problem:
            continue
        model.update(trial)
        cages.update({k: replace(c, vertices=lower(c.vertices,distance)) for k,c in cages.items()})
        return {"dropMm": distance, "before": gaps}
    return {"dropMm": 0.}


def release_report(model, cages, nets, layout, profile, silhouette):
    """Measure the same branches as the guide plan. Never change a finished mesh."""
    from dataclasses import replace
    from . import designer_axis_guard as guard
    from .designer_hair_cage import subdivide

    body = {k: obj for k, obj in model.items()
            if getattr(nets.get(k.removeprefix("hair."), (None,))[0], "group", None) != "crown"}
    base = dict(body)
    tips = []
    for name, cage in cages.items():
        if name not in nets:
            continue
        panel, net = nets[name]
        if not getattr(panel, "bows", None):
            continue
        mask = np.zeros_like(cage.vertices)
        key = "hair." + name
        part = model[key]
        for branch, (curve, _) in panel.bows.items():
            idx = panel.ids.index(branch)
            grid, _ = cage.tails[idx]
            lift = curve(cage.uv[grid, 1].mean((1, 2)))[:, 3]
            mask[grid[lift > 1e-6]] = 1
            rows, pole = net.tails[idx]
            path = np.vstack((part.v[rows].mean((1, 2)), part.v[pole]))
            turn = max(guard.reversal(path @ panel.z), guard.reversal(panel.reflect * (path @ panel.x)))
            tips.append(dict(id=branch, liftMm=round(float(max(lift)), 3),
                             reversalMm=round(float(turn), 3)))
        skin = subdivide(replace(cage, vertices=mask)).vertices if layout.get("level", 1) else mask
        base[key] = replace(part, f=part.f[~np.any(skin[part.f, 0] > 0, axis=1)])
    return dict(fraction=1., tips=tips, retries=[], silhouette=silhouette,
                support=guard.flank_gaps(base, profile, None, []),
                openings=guard.flank_gaps(body, profile, None, []))


def fair_root(net, direction, *, clearance_only=False):
    """Fit the first arc to the clearance samples before subdivision.

    Each measured height is a lower bound. Minimise curvature changes while
    enforcing a monotone tangent on the way off the part. Move both skins
    together, preserving their separation, inlet and shared fork row.
    """
    from scipy.optimize import minimize, LinearConstraint

    if not net.skins or not net.forks:
        return 0.
    grid = net.skins[0]
    n = len(grid)
    if n < 3:
        return 0.
    rings = net.vertices[grid]
    # Parameterise each bank by its outward run, not by row index. The
    # inlet has much closer spacing than the first full-width rows.
    lifts = []
    for bank in (0, -1):
        rail = rings[:, :, bank].mean(axis=1)
        x = rail @ direction
        h = rail[:, 2]
        dx = np.diff(x)
        if dx.min() <= 1e-4 or h[-1] >= h[0]:
            return 0.
        # The difference of successive secants may only turn downwards.
        slope = np.diff(np.eye(n), axis=0) / dx[:, None]
        turn = -np.diff(slope, axis=0)
        if clearance_only:
            # One-sided contact retries must not continually round an
            # already solved arc. Lift only rows below its concave envelope.
            hull = []
            for j in range(n):
                while len(hull) >= 2:
                    a, b = hull[-2:]
                    if (h[b]-h[a])*(x[j]-x[b]) >= (h[j]-h[b])*(x[b]-x[a]):
                        break
                    hull.pop()
                hull.append(j)
            lifts.append(np.maximum(0., np.interp(x, x[hull], h[hull]) - h))
            continue
        bend = turn / ((dx[1:] + dx[:-1]) * .5)[:, None]
        smooth = np.diff(bend, axis=0)
        scale = np.median(dx)
        D = np.vstack((scale**2 * bend, 3 * scale**2 * smooth))
        base = D @ h
        A = D[:, 1:-1]
        # A tangent can remain constant if constrained by the clearance
        # envelope, but it cannot change the direction of the bend.
        lower = -turn @ h

        def energy(d):
            e = base + A @ d
            return (.5*(e @ e + d @ d), A.T @ e + d)
        opt = minimize(energy, np.zeros(n - 2), jac=True, method="SLSQP",
                       bounds=[(0., None)] * (n - 2),
                       constraints=LinearConstraint(turn[:, 1:-1], lower, np.inf))
        require(opt.success or np.min(turn[:, 1:-1] @ opt.x - lower) >= -1e-6,
                "无法在避让高度下生成连续发根弧线", "shape")
        lifts.append(np.r_[0., opt.x, 0.])
    lift = np.linspace(*lifts, grid.shape[-1]).T
    net.vertices[grid, 2] += lift[:, None, :]
    return float(lift.max())


def fair_depth(panel, net, strength):
    """Fair an arc's depth against its collision envelope.

    Fit the common displacement of the cross-sections, not the two skins
    separately. The root is fixed, the tip is free and corrections can only
    move outwards. This preserves the drawn projection and local thickness.
    """
    from scipy.optimize import lsq_linear

    t = net.uv[:, 1]
    depth = net.vertices @ panel.z
    if getattr(panel, "temple", None):
        # Fair contact displacements in the unwrapped chart. In camera
        # space a valid hook around the cheek would be filled in as a dent.
        depth += panel.temple.around_ear(net.vertices @ panel.x, net.vertices[:, 2])
    if (
        panel.view in ("side", "left", "front")
        and not net.forks
        and not panel.sweep_back
    ):
        # Use the actual section centres. An obstacle can lift a single row
        # of the cage into a second hump, even on an exact profile spline.
        grid, pole = net.tails[0]
        center = np.r_[depth[grid].mean((1, 2)), depth[pole]]
        n = len(center)
        envelope = np.minimum(
            np.maximum.accumulate(center), np.maximum.accumulate(center[::-1])[::-1]
        )
        d2 = np.diff(np.eye(n), n=2, axis=0)
        weight = (strength * 32 * (n - 1) / panel.drop) ** 2
        a = np.vstack((np.eye(n - 1), weight * d2[:, 1:]))
        b = np.r_[center[1:] - envelope[1:], -weight * (d2 @ envelope)]
        change = lsq_linear(a, b, bounds=(0, np.inf), method="bvls").x
        y = envelope + np.r_[0, change]
        # A unilateral correction cannot pull a skin back through its support.
        shift = (
            np.minimum(np.maximum.accumulate(y), np.maximum.accumulate(y[::-1])[::-1])
            - center
        )
        net.vertices[grid] += shift[:-1, None, None, None] * panel.z
        net.vertices[pole] += shift[-1] * panel.z
        return float(shift.max())
    n = min(61, max(12, round(panel.drop / 6)))
    # Uniform guide stations avoid kinks when the control cage changes
    # resolution at a split. Blend branches by their actual material width.
    u = np.linspace(0, 1, n)
    weight = np.exp(-0.5 * ((u[:, None] - t) * (n - 1) / 0.7) ** 2)
    y = (weight @ depth) / np.maximum(weight.sum(1), 1e-9)
    y[0] = depth[net.root].mean()
    d2 = np.diff(np.eye(n), n=2, axis=0)
    penalty = (strength * 20 * (n - 1) / panel.drop) ** 2
    A = np.vstack((np.eye(n - 1), penalty * d2[:, 1:]))
    b = np.r_[np.zeros(n - 1), -penalty * (d2 @ y)]
    shift = lsq_linear(A, b, bounds=(0, 12), method="bvls").x
    amount = np.interp(t, u, np.r_[0, shift]) * smoother(t / 0.27)
    net.vertices += amount[:, None] * panel.z
    return float(amount.max())


def carry_sections(net, rest, normal):
    """Retry a folded contact using one displacement per complete section.

    A depth discontinuity near an underlying tip can force one edge of
    a thin strip through the other. Reuse the uncompressed section, and
    take enough travel to clear even the most displaced contact in it.
    Equal stations at a fork share a value. The projected rails stay fixed.
    """
    t, group = np.unique(net.uv[:, 1], return_inverse=True)
    group = group.ravel()
    pressure = (net.vertices - rest) @ normal
    lift = np.full(len(t), -np.inf)
    np.maximum.at(lift, group, pressure)
    # Spread narrow peaks across adjacent rings without losing clearance.
    if len(t) > 2:
        blend = np.exp(-.5 * ((t[:, None] - t) / .042)**2)
        smooth = (blend @ lift) / blend.sum(axis=1)
        lift[1:-1] = np.maximum(lift[1:-1], smooth[1:-1])
    net.vertices[:] = rest + lift[group, None] * normal
    return float(np.max(lift[group] - pressure))


def seat_shoulder(net, others, normal, clearance, strength):
    """Seat each full cross-section until a flyaway leaves its support."""
    if not others:
        return 0.0
    t = net.uv[:, 1]
    active = t < 0.52
    p = net.vertices[active]
    travel = max((o.v @ normal).max() for o in others) + 1 - p @ normal
    origins = p + travel[:, None] * normal
    rays = np.tile(-normal, (len(p), 1))
    space = np.full(len(p), np.inf)
    for o in others:
        hit, dist, _ = o.tree.intersect_ray_first(o.v, o.f, origins, rays)
        space = np.minimum(space, np.where(hit >= 0, dist - travel - clearance, np.inf))
    stations, ids = np.unique(t[active], return_inverse=True)
    room = np.full(len(stations), np.inf)
    np.minimum.at(room, ids, space)
    # Ignore misses and holes that see through to the opposite side.
    room = np.where(room < 18, np.clip(room, 0, 7), 0)
    delta = stations[:, None] - stations
    weights = np.exp(-0.5 * (delta / 0.034) ** 2)
    pull = np.minimum(room, (weights @ room) / weights.sum(1))
    pull *= strength * smoother(stations / 0.06) * smoother((0.52 - stations) / 0.18)
    net.vertices[active] -= pull[ids, None] * normal
    return float(pull.max(initial=0))


def settle(net, others, dome, clearance, strength):
    """Seat the upper lock as a strip. Avoid copying ridges from every layer below."""
    v = net.vertices
    active = net.uv[:, 1] < 0.67
    pos = v[active]
    rays = dome.radial(pos)
    far = 3 * max(dome.radii)
    room = np.full(len(pos), np.inf)
    for part in others:
        hit, d, _ = part.tree.intersect_ray_first(
            part.v, part.f, pos + far * rays, -rays
        )
        room = np.minimum(room, np.where(hit >= 0, d - far - clearance, np.inf))
    # Only the near surface can support a lock. If the ray misses, do not
    # pull the hair through a hole towards the other side of the head.
    ok = room < dome.radius * 0.4
    if not ok.any():
        return
    t = net.uv[active, 1]
    # Fixed material stations avoid a dense vertex-by-vertex matrix for
    # wide panels with many tips.
    stations = np.linspace(0, 0.67, 81)
    w = np.exp(-0.5 * ((stations[:, None] - t[ok]) / 0.045) ** 2)
    mean = (w @ np.clip(room[ok], 0, 12)) / np.maximum(w.sum(1), 0.01)
    shift = np.interp(t, stations, mean)
    shift *= strength * smoother((0.67 - t) / 0.19)
    v[active] -= rays * shift[:, None]


def bundle(panel, net, strength):
    """Bias both skins toward a single supporting surface, preserving thickness.

    At the first junction a lock can already be canted across its width.
    Include that parent row and ease in before the split. Compare at common
    heights instead of at common percentages of two unequal tip lengths.
    """
    from scipy.ndimage import gaussian_filter1d

    from .designer_axis_guard import offset

    if not net.skins:
        return 0.0
    v = net.vertices
    m = getattr(panel, "mantle", None)
    ends = {grid[-1, 0, 0]: pole for grid, pole in net.tails}
    strips = []
    for rows in net.skins:
        ids = rows
        if rows[-1, 0, 0] in ends:
            ids = np.concatenate([rows, np.full_like(rows[:1], ends[rows[-1, 0, 0]])])
        strips.append(ids.transpose(0, 2, 1))
    pairs = np.unique(np.vstack([r.reshape(-1, 2) for r in strips]), axis=0)
    p = v[pairs].mean(1)
    height = p[:, 2]
    surface = offset(panel, p)
    # Interpolate the depth of each material rail separately. Use a smooth
    # upper envelope, without pulling a strand back through its neighbour.
    z = np.linspace(height.min(), height.max(), max(12, int(np.ptp(height)) + 1))
    outer = np.full(len(z), -np.inf)
    for strip in strips:
        points = v[strip].mean(2)
        depths = offset(panel, points.reshape(-1, 3)).reshape(points.shape[:2])
        for y, d in zip(points[:, :, 2].T, depths.T):
            last = np.argmin(y) + 1
            if last < 2:
                continue
            ids = np.argsort(y[:last])
            outer = np.maximum(
                outer, np.interp(z, y[ids], d[ids], left=-np.inf, right=-np.inf)
            )
    valid = np.isfinite(outer)
    if not valid.any():
        return 0.0
    outer = np.interp(z, z[valid], outer[valid])
    smooth = gaussian_filter1d(outer, 3, mode="nearest")
    target = np.interp(height, z, smooth)
    t = net.uv[pairs, 1].mean(1)
    start = panel.cuts[0].at
    weight = smoother((t - start + 0.135) / 0.135)
    shift = strength * weight * np.clip(target - surface, 0, 22)
    normal = m.radial(p) if m else panel.z
    delta = shift[:, None] * normal
    v[pairs] = v[pairs] + delta[:, None, :]
    return float(shift.max())


def stack(panels, rules):
    """Stable ordering, with explicit [outer, inner] constraints."""
    by_name = {p.name: p for p in panels}
    require(isinstance(rules, list) and len(rules) <= 256, "over 需要 [外层,内层] 数组")
    dependencies = {name: [] for name in by_name}
    for pair in rules:
        require(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(k, str) and k in by_name for k in pair),
            "over 发面不存在",
        )
        dependencies[pair[0]].append(pair[1])
    ordered = {}

    def visit(k, path):
        if k in ordered:
            return
        require(k not in path, "发面覆盖顺序有循环")
        for other in dependencies[k]:
            visit(other, path | {k})
        ordered[k] = by_name[k]

    for name in by_name:
        visit(name, set())
    return list(ordered.values())


def distribute(lo, hi, floor, clearance):
    """Least squares displacement per ray, subject to layer order and scalp.

    Subtract the accumulated widths and clearance. The remaining coordinates
    have to be nondecreasing. Pool adjacent inverted blocks, so either layer
    can move and the common centre stays fixed where there is room.
    """
    offset = np.r_[0.0, np.cumsum(hi[:-1] - lo[:-1] + clearance)]
    work = lo - offset
    blocks = []
    for i, value in enumerate(work):
        blocks.append((i, i + 1, value))
        while len(blocks) > 1 and blocks[-2][2] > blocks[-1][2]:
            j, b, right = blocks.pop()
            a, _, left = blocks.pop()
            blocks.append((a, b, ((j - a) * left + (b - j) * right) / (b - a)))
    for a, b, m in blocks:
        work[a:b] = max(floor + clearance, m)
    return work + offset - lo


def balance(panels, layout, fixed, clearance):
    rows = [p for p in panels if isinstance(p, DrapedPanel)]
    if not rows or rows[0].mantle.balance is None:
        return {}
    m = rows[0].mantle
    spacing = m.balance.get("spacing", 4)
    limit = m.balance.get("maxShift", 25)
    nets = [p.net(layout) for p in rows]
    lower = min(n.vertices[:, 2].min() for n in nets)
    meridians = (
        np.arange(
            0.5 * spacing, np.pi * m.radius / 2 + max(0, m.equator - lower), spacing
        )
        / m.radius
    )
    angles = np.arange(-np.pi, np.pi, spacing / m.radius)
    require(
        len(meridians) * len(angles) * len(rows) <= 4500000,
        "分层采样过密，请增大 spacing",
    )
    theta, phi = (x.ravel() for x in np.meshgrid(angles, meridians))
    chart = m.xyz(theta, phi, 0)
    rays = m.radial(chart)
    far = 3 * max(m.radii)
    centers = chart - m.local(chart)
    origins = centers + far * rays
    floor = np.zeros(len(chart))

    def outer(part):
        hit, d, _ = part.tree.intersect_ray_first(part.v, part.f, origins, -rays)
        return np.where(hit >= 0, far - d, 0.0)

    for part in fixed:
        np.maximum(floor, outer(part), out=floor)
    lo, hi = [], []
    for p, net in zip(rows, nets):
        part = Part(p.name, net.vertices.copy(), faces(net))
        hit, d, _ = part.tree.intersect_ray_first(part.v, part.f, centers, rays)
        high = outer(part)
        lo.append(np.where((hit >= 0) & (d <= high + 1e-6), d, 0.0))
        hi.append(high)
    lo, hi = np.asarray(lo), np.asarray(hi)
    shifts = np.zeros_like(lo)
    for i in np.flatnonzero((lo > 0).any(axis=0)):
        selected = lo[:, i] > 0
        shifts[selected, i] = distribute(
            lo[selected, i], hi[selected, i], floor[i], clearance
        )
    results = {}
    for p, net, depth, shift in zip(rows, nets, lo, shifts):
        v = net.vertices
        original = v.copy()
        ok = depth > 0
        if ok.any():
            xyz = centers[ok] + rays[ok] * depth[ok, None]
            ds, ix = cKDTree(xyz).query(v, k=list(range(1, min(24, len(xyz)) + 1)))
            w = np.exp(-0.5 * (ds / (2 * spacing)) ** 2)
            move = np.sum(w * shift[ok][ix], axis=1) / np.maximum(w.sum(1), 1e-6)
            v += np.clip(move, -limit, limit)[:, None] * m.radial(v)
        results[p.name] = (net, original)
    return results


def root_distance(net, others, m):
    pos = net.vertices[net.root]
    rays = m.radial(pos)
    start = 3 * max(m.radii)
    best = np.full(len(pos), np.inf)
    for part in others:
        hit, d, _ = part.tree.intersect_ray_first(
            part.v, part.f, pos + start * rays, -rays
        )
        np.minimum(best, np.where(hit >= 0, d - start, np.inf), out=best)
    return float(best.min()) if np.isfinite(best.min()) else None


def attach(net, others, m, clearance):
    gap = root_distance(net, others, m)
    if gap is None:
        return
    v = net.vertices
    # Only translate the inlet and short transition. Changing the terminal
    # rays here would change the previously balanced crossings.
    radius = length(v - v[net.root].mean(0))
    w = np.exp(-0.5 * (radius / max(9.0, abs(gap) * 1.4)) ** 2)
    w[net.root] = 1
    v += (clearance - gap) * w[:, None] * m.radial(v)
