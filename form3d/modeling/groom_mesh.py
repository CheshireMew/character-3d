"""Shape and mesh locks, fine strands and scalp foundations."""

from dataclasses import dataclass, replace

import numpy as np
from scipy.ndimage import gaussian_filter1d, minimum_filter1d

from ..geometry import Part
from ..hair.growth import Fork, envelope, lane_geometry, stitch, transport
from ..hair.surface_constraints import closed_lock
from ..validation import Problem, fields, positive, require, vec
from .deform import unit
from .topology import closest, interp
from .traces import sample


def axes(path, direction, twist, align=False):
    tangent = unit(np.gradient(path, axis=0))
    first = vec(direction)
    if abs(tangent[0] @ unit(first)) > 0.998:
        first = np.eye(3)[np.argmin(abs(tangent[0]))]
    first = unit(first - tangent[0] * (tangent[0] @ first))
    require(np.linalg.norm(first) > 0.99, "发束横轴无效")
    across = transport(path, tangent, first)
    if align:
        # Do not let crown curvature turn a wide panel edge-on at the temples.
        lateral = unit(vec(direction))
        projected = lateral - tangent * (tangent @ lateral)[:, None]
        length = np.linalg.norm(projected, axis=1)
        blend = np.clip((length - 0.25) / 0.45, 0, 1)
        # Crossing a projection pole can flip the preferred axis by 180°.
        # Interpolate roll in the transported frame, never opposite vectors.
        up = unit(np.cross(tangent, across))
        roll = np.unwrap(np.arctan2((projected * up).sum(1), (projected * across).sum(1)))
        valid = np.flatnonzero(blend > 0.2)
        if len(valid):
            roll = np.interp(np.arange(len(path)), valid, roll[valid])
            roll = gaussian_filter1d(roll, max(1.3, len(path) / 22))[:, None]
            across = unit(across * np.cos(roll) + up * np.sin(roll))
    angle = np.linspace(0, np.deg2rad(twist), len(path))[:, None]
    across = unit(across * np.cos(angle) + np.cross(tangent, across) * np.sin(angle))
    return across, unit(np.cross(tangent, across))


def avoid(axis, across, depth, width, thick, others, supports, spacing, gap):
    profile = envelope(np.linspace(0, 1, len(axis)))
    start = axis.copy()
    dependencies = set()
    for step in range(7):
        delta = np.zeros_like(axis)
        for name, (path, w, h, x, z, tree) in others.items():
            dist, i = tree.query(axis)
            if np.all(dist > spacing + width + w + thick + h):
                continue
            dependencies.add(name)
            d = axis - path[i]
            direction = unit(d)
            direction[dist < 1e-6] = depth[dist < 1e-6]

            def extent(w, h, a, b):
                return 0.5 * np.hypot(w * (a * direction).sum(1), h * (b * direction).sum(1))

            reach = profile * extent(width, thick, across, depth) + envelope(i / (len(path) - 1)) * extent(
                w, h, x[i], z[i]
            )
            delta += direction * np.maximum(0, reach + spacing - dist)[:, None]
        for p in supports:
            # Both edges and the centre of each moving section participate.
            shifts = []
            for bias in (-0.44, 0, 0.44):
                point = axis + across * (bias * width * profile)[:, None]
                hit, weights, q, _ = closest(p, point)
                normal = unit(interp(p.geometric_normals, p.f[hit], weights))
                signed = np.einsum("ij,ij->i", point - q, normal)
                shifts.append(normal * np.maximum(0, gap + 0.5 * thick * profile - signed)[:, None])
            shifts = np.stack(shifts)
            delta += shifts[np.linalg.norm(shifts, axis=2).argmax(axis=0), np.arange(len(axis))]
        if np.max(abs(delta)) < 0.01:
            break
        factor = np.clip(np.linspace(0, 12, len(axis)), 0, 1)
        axis = axis + gaussian_filter1d(delta, max(1, len(axis) / 40), axis=0) * factor[:, None] * 0.7
    return axis, sorted(dependencies), float(np.linalg.norm(axis - start, axis=1).max())


def forks(spec, n):
    out = []
    require(len(spec) <= 2, "单束最多左右各一处分叉，多束请分组")
    for i, row in enumerate(spec):
        fields(row, "side at end share spread depth")
        start, end = round(row["at"] * (n - 1)), round(row.get("end", 1) * (n - 1))
        side = row.get("side", 1 if i == 0 else -1)
        share = row.get("share", 0.24)
        require(
            2 <= start < end - 2
            and end < n
            and 0.06 < share < 0.48
            and side in (-1, 1)
            and all(b.side != side for b in out),
            "分叉的侧别、区间或宽度无效",
        )
        out.append(Fork(side, start, end, share, row.get("spread", 0.14), row.get("depth", 0.02)))
    return sorted(out, key=lambda row: row.start)


def solid(
    name,
    axis,
    across,
    normal,
    width,
    thick,
    branches,
    section,
    cols,
    color,
    profile=None,
):
    length = float(np.linalg.norm(np.diff(axis, axis=0), axis=1).sum())
    params = dict(length=length, width=width, thickness=thick)
    details = dict(section)
    curvature = details.pop("curvature_mm", None)
    sections, spans, _, _ = lane_geometry(
        params,
        branches,
        axis,
        across,
        normal,
        columns=cols,
        section=details,
        profile=profile,
    )
    if curvature is not None:
        radius = positive(curvature, "curvature_mm")
        for j, (points, half, direction) in enumerate(sections):
            start = spans[j - 1][0] if j else 0
            region = slice(start, start + len(points))
            x = np.einsum("ijk,ik->ij", points - axis[region, None], across[region])
            sag = np.sqrt(radius * radius + x * x) - radius
            sections[j] = (
                points - sag[:, :, None] * direction[:, None],
                half,
                direction,
            )
    charts = []
    v, f, _, junctions = stitch(sections, spans, uv=charts)
    p = closed_lock(v, f, dict(kind="mesh", fork_vertices=junctions))
    uv = np.vstack(charts)
    corners = uv[p.f]
    bank = corners[:, :, 0]
    bank[(np.ptp(bank, axis=1) > 0.5)[:, None] & (bank < 0.5)] += 1
    p = replace(p, name=name, color=color, art=np.c_[uv, np.ones((len(v), 4))], corners=corners)
    from ..hair.surface_constraints import check_faces

    try:
        check_faces(p)
    except Problem as exc:
        if "faces" in exc.details:
            exc.details["arc"] = uv[p.f[np.asarray(exc.details["faces"]).ravel()], 1].mean(axis=1).tolist()
        raise
    return p


def bend_scale(line, w, h, width, thick, profile):
    """Limit the inside bank below the bend radius of an automatic guide."""
    segment = np.diff(line, axis=0)
    length = np.linalg.norm(segment, axis=1)
    turn = np.diff(unit(segment), axis=0)
    span = np.hypot(width * (w[1:-1] * turn).sum(1), thick * (h[1:-1] * turn).sum(1))
    scale = np.ones(len(line))
    scale[1:-1] = np.clip(
        0.78 * (length[1:] + length[:-1]) / np.maximum(profile[1:-1] * span, 1e-9),
        0.04,
        1.0,
    )
    low = minimum_filter1d(scale, 3)
    return np.minimum(scale, gaussian_filter1d(low, max(1.0, len(line) / 32)))


def fine(name, path, w, h, width, thick, rng, count, color, scale=1.0):
    elements = []
    for offset in np.linspace(-0.48, 0.48, count + 2)[1:-1]:
        t = np.linspace(0, 1, len(path))
        gain = envelope(t) * scale
        curve = (
            path
            + w * (gain * width * offset)[:, None]
            + h * ((0.55 + offset * 0.16) * thick * gain + np.sin(t * np.pi) * rng.uniform(0.2, 1.2))[:, None]
        )
        curve += w * (t**3 * rng.uniform(-1, 1) * width * 0.25)[:, None]
        elements.append(
            solid(
                name,
                curve,
                w,
                h,
                min(0.35, width * 0.04),
                min(0.22, thick * 0.06),
                [],
                {},
                4,
                color,
            )
        )
    offsets = np.cumsum([0] + [len(p.v) for p in elements])
    return Part(
        name,
        np.vstack([p.v for p in elements]),
        np.vstack([p.f + k for p, k in zip(elements, offsets)]),
        color,
        origin=dict(kind="mesh"),
        art=np.vstack([p.art for p in elements]),
        corners=np.vstack([p.corners for p in elements]),
    )


def foundation(name, scalp, config, finish):
    """A continuous two-sided underlayer behind the separated surface locks."""
    from ..hair.rays import first_depth
    from ..hair_flow import volume

    center = scalp.bounds.mean(0)
    r = np.ptp(scalp.v, axis=0) * 0.5
    lift = config.get("lift_mm", r[0] * 0.09)
    length = config.get("length_mm", r[2] * 1.17)
    count = config.get("count", 18)
    m = max(96, count * 8)
    a = np.arange(m) * 2 * np.pi / m
    t = np.linspace(0.012, 1, 36)[:, None]
    fan = np.clip((1 - np.cos(a) - 0.175) / 0.24, 0, 1)
    fan = fan**2 * (3 - 2 * fan)
    bottom = fan * length * (0.675 - 0.2 * np.cos(a)) - (1 - fan) * r[2] * (0.20 + 0.04 * np.cos(4 * a))
    bottom += np.sin(a * count + 0.4) * r[2] * 0.025
    if config.get("layers", 1) > 1:
        bottom -= fan * length * (0.19 + 0.07 * np.sin(3 * a + 0.4))
    polar = np.minimum(t * (np.pi / 2 + bottom / r[2]), np.pi / 2)
    direction = np.stack([np.sin(a) * np.sin(polar), -np.cos(a) * np.sin(polar), np.cos(polar)], axis=2)
    shape = direction * r
    rad = unit(shape.reshape(-1, 3))
    maxdist = float(r.max() * 1.6)
    depth = first_depth(scalp, center + maxdist * rad, -rad)
    dist = np.maximum(maxdist - depth, np.linalg.norm(shape.reshape(-1, 3), axis=1) * 0.96)
    relief = lift * (0.53 + 0.045 * np.sin(count * a + t * 1.7) + 0.03 * np.sin(a * count * 3 - t * 2))
    shell = center + (rad * (dist + relief.ravel())[:, None]).reshape(shape.shape)
    below = np.maximum(0, t * (np.pi / 2 + bottom / r[2]) - np.pi / 2)
    shell[:, :, 2] -= r[2] * below
    shell[:, :, :2] += direction[:, :, :2] * below[:, :, None] * r[0] * 0.035
    vertices = shell.reshape(-1, 3)
    inner = vertices - rad * min(1.0, 0.2 * lift)
    outer_top = center + [0, 0, r[2] + lift * 0.53]
    middle = np.vstack((outer_top, vertices))
    points = np.vstack((middle, outer_top - [0, 0, min(1.0, 0.2 * lift)], inner))
    grid = np.arange(len(vertices)).reshape(-1, m) + 1
    i = grid[:-1].ravel()
    j = np.roll(grid[:-1], -1, axis=1).ravel()
    f = np.vstack(
        [
            np.c_[np.zeros(m, int), grid[0], np.roll(grid[0], -1)],
            np.c_[i, i + m, j],
            np.c_[j, i + m, j + m],
        ]
    )
    e = grid[-1]
    b = np.roll(e, -1)
    n = len(middle)
    f = np.vstack((f, f[:, ::-1] + n, np.c_[b, e, e + n], np.c_[b, e + n, b + n]))
    if volume(points, f) < 0:
        f = f[:, ::-1]
    uv = np.vstack(([0.5, 0], np.c_[np.tile(a / (2 * np.pi), len(t)), np.repeat(t, m)]))
    uv = np.vstack((uv, uv))
    corners = uv[f]
    u = corners[:, :, 0]
    u[(np.ptp(u, axis=1) > 0.5)[:, None] & (u < 0.5)] += 1
    p = Part(
        name,
        points,
        f,
        config.get("color", "#786960"),
        origin=dict(kind="mesh", region="hair"),
        art=np.c_[uv, np.ones((len(uv), 4))],
        corners=corners,
    )
    if finish:
        from .surface import strands

        p = strands(p, config)
        art = p.art.copy()
        art[:, 2:5] *= 0.72
        p = replace(p, art=art)
    return p


@dataclass(frozen=True)
class Guide:
    """The cross section and frame used for fitting and building a single lock."""

    source: dict
    spec: dict
    width: float
    thick: float

    @property
    def align(self):
        return any(self.source.get("layout", {}).get(k) for k in ("sweep_deg", "curl_mm", "split_rate"))

    def frame(self, line):
        return axes(line, self.spec.get("across", [1, 0, 0]), self.spec.get("twist_deg", 0), self.align)

    def fit(self, line, previous, supports):
        source, spec = self.source, self.spec
        width, thick = self.width, self.thick
        n = source["samples"]
        spacing, gap = source["spacing_mm"], source["clearance_mm"]
        w, h = self.frame(line)
        planned = line
        line, neighbors, moved = avoid(line, w, h, width, thick, previous, supports, spacing, gap)
        if "fit_band_mm" in spec:
            delta = line - planned
            reach = positive(spec["fit_band_mm"], "fit_band_mm")
            line = planned + delta * np.minimum(
                1.0,
                reach / np.maximum(np.linalg.norm(delta, axis=1, keepdims=True), 1.0e-9),
            )
            moved = float(np.linalg.norm(line - planned, axis=1).max())
        if source.get("layout", {}).get("layers", 1) > 1:
            # Sparse contacts can reverse successive stations on a narrow lock.
            # Retain the root and tip while redistributing the intervening stations.
            smooth = gaussian_filter1d(line, max(1.1, n / 32), axis=0, mode="nearest")
            along = np.linspace(0.0, 1.0, n)
            smooth += (line[0] - smooth[0]) * (1 - along[:, None]) ** 4 + (line[-1] - smooth[-1]) * along[
                :, None
            ] ** 4
            line = sample(smooth, along)
            moved = float(np.linalg.norm(line - planned, axis=1).max())
        return line, neighbors, moved

    def mesh(self, name, line, w, h, level, rng, reconstruction, data):
        source, spec = self.source, self.spec
        width, thick = self.width, self.thick
        n, cols = source["samples"], source["columns"]
        align = self.align
        color = spec.get("color", "#786960")
        branches = forks(spec.get("forks", []), n) if level >= 2 else []
        profile = None
        if reconstruction is not None:
            t = np.linspace(0, 1, len(line))
            profile = envelope(t)
            data["projected_px"] = reconstruction.measure(line)
        if level and "layout" in source:
            t = np.linspace(0, 1, len(line))
            if align:
                profile = (1 - (1 - t) ** 5) * (1 - t ** (3.3 + 1.7 * rng.random()))
                # Keep the crown broad and break the uniform ring of tips.
                profile *= 1 + 0.13 * np.sin(np.pi * t)
                if source.get("layout", {}).get("layers", 1) > 1:
                    peak = 1.1 if spec.get("layer", 0) == 0 else 0.95
                    profile *= peak * (1 - 0.4 * t ** (2.1 + 1.25 * rng.random()))
            else:
                profile = (1 - (1 - t) ** 6) * (1 - t ** (4 + 2 * rng.random()))
        args = (
            name,
            line,
            w,
            h,
            width if level else 0.75,
            thick if level else 0.5,
            branches,
            spec.get("section", {}) if level >= 2 else {},
            cols if level else 4,
            color,
        )
        scale = np.ones(len(line))
        for retry in range(12):
            try:
                p = solid(*args, None if profile is None else profile * scale)
                break
            except Problem as exc:
                if profile is None or retry == 11 or "arc" not in exc.details:
                    raise
                if not retry:
                    scale = bend_scale(line, w, h, width, thick, profile)
                # The two faces may be far apart along a hooked tip.
                # Taper only their stations, without touching other tips.
                s = np.asarray(exc.details["arc"])
                distance = np.min(abs(t[:, None] - s), axis=1)
                scale *= 1 - 0.27 * np.exp(-((distance / max(0.055, 2 / len(t))) ** 2))
                data["section_scale"] = scale.tolist()
        fines = spec.get("fines", 2)
        require(type(fines) is int and fines >= 0, "细发数量无效")
        meshes = [p]
        if level >= 3 and fines:
            meshes.append(
                fine(
                    name + ".fine",
                    line,
                    w,
                    h,
                    width,
                    thick,
                    rng,
                    fines,
                    color,
                    scale,
                )
            )
        return meshes
