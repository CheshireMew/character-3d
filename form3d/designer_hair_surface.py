"""Head-local cross sections, rail fitting and connected tips for Designer."""
import numpy as np
from scipy.interpolate import PchipInterpolator, BSpline
from scipy.ndimage import gaussian_filter1d, minimum_filter1d

from .validation import Problem, require
from .hair.geometry import arc, basis, ease, length, unit


SECTION_FIELDS = ["at", "left", "right", "depth", "tilt", "arch"]
SECTION_LIMITS = [[0, 100], [2, 260], [2, 260], [2, 260], [-85, 85], [-80, 120]]


def validate(row):
    sections = row["sections"]
    if sections is not None:
        require(isinstance(sections, list) and 2 <= len(sections) <= 32 and
                all(isinstance(s, list) and len(s) == 6 and
                    all(type(v) in (int, float) and a <= v <= b
                        for v, (a, b) in zip(s, SECTION_LIMITS)) for s in sections),
                "截面需要 [进度、左宽、右宽、厚度、倾角、拱高]，其中倾角为度，其余为百分比")
        require(sections[0][0] == 0 and sections[-1][0] == 100 and
                np.all(np.diff(np.array(sections)[:, 0]) >= .1 - 1.e-8), "截面进度必须从 0 递增到 100，间隔至少 0.1%")
    spans = row["spans"]
    if spans is not None:
        require(isinstance(spans, list) and 2 <= len(spans) <= 64 and
                all(isinstance(p, list) and len(p) == 4 and
                    all(type(v) in (int, float) and abs(v) <= 300 for v in p) for p in spans)
                and spans[0][0] == 0 and spans[-1][0] == 100 and np.all(np.diff(np.array(spans)[:, 0]) > 0),
                "拟合边线需要按进度排列的 [进度, dx, dy, dz]")
        require(length(np.array(spans)[:-1, 1:]).min() > .01, "两条边线只能在末端相接")
    require(not row["split"] or row["split"] >= 25, "分叉从全长的 25% 到 88%，设为 0 关闭")


def fit_edges(spec, prior=None):
    """Fit once in local head coordinates. Persist editable rails, never image paths."""
    from .hair.edge_fit import fit, knots
    from .hair.edges import _prior

    before = _prior(dict(edges_mm=prior)) if prior is not None else None
    data, report = fit(spec, before)
    t = np.linspace(0, 1, 21)
    sides = BSpline(knots(data.shape[1]), data.transpose(1, 0, 2), 3)(t)
    p = sides.mean(axis=1)
    axis = sides[:, 1] - sides[:, 0]
    require(length(np.diff(p, axis=0)).min() > .05 and length(axis[:-1]).min() > .01,
            "拟合边线相交或太短，检查两侧标记", "fit")
    width = float(length(axis).max())
    require(.8 <= width <= 68., "拟合宽度超出发束范围，检查相机比例或拆分发面", "fit")
    # Use the same convention as basis(): the positive tangent cross width faces out.
    n = np.cross(p[1] - p[0], axis[0])
    if n @ np.r_[p[0, :2], max(p[0, 2], 0)] < 0:
        axis *= -1
    spans = np.c_[arc(p) * 100, axis]
    return dict(strand=dict(points=p.round(5).tolist(), spans=spans.round(5).tolist(),
                            width=round(width, 5), rootWidth=100, tipWidth=1), report=report)


def enabled(row, group):
    return group["illustrated"] or row["sections"] is not None or row["spans"] is not None or row["split"] > 0


def cross_sections(row, group, path, axis, sides):
    t = arc(path)
    if row["sections"] is None:
        stations = np.broadcast_to([100., 100., 100., 0., 32.], (len(t), 5))
    else:
        knots = np.asarray(row["sections"])
        stations = PchipInterpolator(knots[:, 0], knots[:, 1:])(100 * t)
    left, right, depth, tilt, arch = stations.T
    twist = np.clip(row["twist"] + group["twist"], -110, 110)
    angle = np.deg2rad(row["roll"] + twist * ease(t) + tilt)
    tangent = unit(np.gradient(path, axis=0))
    tip = row["tipWidth"] * .01
    if row["spans"] is not None:
        value = np.asarray(row["spans"])
        raw = PchipInterpolator(value[:, 0], value[:, 1:])(100 * t)
        envelope = length(raw) / length(value[:, 1:]).max()
        envelope = np.maximum(tip, envelope)
        w, n = basis(path, raw[0], np.zeros_like(t))
        if length(raw[-1]) < .01:
            raw[-1] = raw[-2]
        angle += np.unwrap(np.arctan2((raw * n).sum(1), (raw * w).sum(1)))
        axis = raw[0]
    else:
        rise = min(.48, 86. / length(np.diff(path, axis=0)).sum())
        envelope = 1 - (1 - row["rootWidth"] * .01) * (1 - ease(t / rise))
        start = .01 * row["taper"]
        tail = np.clip((t - start) / (1 - start), 0, 1)
        # A pointed stroke releases curvature early. Do not leave a fat cylinder at the tip.
        envelope *= tip + (1 - tip) * (1 - tail ** 1.42) ** 1.34
    w, n = basis(path, axis, angle)
    half = .5 * row["width"] * group["width"] * .01 * envelope
    a, b = left * half * .01, right * half * .01
    profile = row["profile"]
    thick = row["thickness"] * depth * .01 * envelope ** 1.12
    if profile == "round":
        thick = np.sqrt(thick * (a + b))
    elif profile == "ribbon":
        thick *= .45
    else:
        thick *= .72
    thick = np.minimum(thick, (a + b) * (.93 if profile == "round" else .32))
    # Limit the inside of a turn using the actual asymmetric profile.
    turn = np.gradient(tangent, axis=0) / np.maximum(length(np.gradient(path, axis=0)), .0001)[:, None]
    load = np.abs((turn * w).sum(1)) * np.maximum(a, b) + np.abs((turn * n).sum(1)) * thick
    safe = minimum_filter1d(np.minimum(1., .72 / np.maximum(load, 1.e-6)), 3)
    safe = np.minimum(safe, gaussian_filter1d(safe, 1.25))
    a, b, thick = a * safe, b * safe, thick * safe
    q = np.arange(sides) * (2 * np.pi / sides)
    u = np.cos(q)[None, :]
    dx = np.where(u < 0., a[:, None], b[:, None]) * u
    crest = (1. - u * u) * arch[:, None] * .01
    if profile == "ridge":
        crest += .23 * np.sin(np.pi * u) ** 2
    if profile == "round":
        crest *= .12
    dz = thick[:, None] * (.5 * np.sin(q)[None, :] + crest)
    return path[:, None] + dx[..., None] * w[:, None] + dz[..., None] * n[:, None], t


def fork(row, path, rings, t):
    """Convert the edited section boundaries to connected HairLab fork guides."""
    from .hair.forked import loft

    sides = rings.shape[1]
    left, right = rings[:, sides // 2], rings[:, 0]
    up, down = rings[:, sides // 4], rings[:, sides * 3 // 4]
    mid = (up + down) * .5
    depth = length(up - down)
    start = int(np.clip(np.searchsorted(t, row["split"] * .01), 5, len(t) - 5))
    fraction = row["division"] * .01
    root = np.stack([left, mid, right])[:, :start + 1].copy()
    root[1] += (fraction - .5) * (root[2] - root[0])
    spec = dict(kind="hair_wall", id=row["id"], guides_mm=root, depth_mm=depth[:start + 1],
                columns=5, steps=start, groove=.08, split_u=fraction, forks=[])
    # The split shares an actual edge. The two free ends can have different lengths,
    # lateral offsets and depths without adding a second root or a cap in the cut.
    span = np.arange(start, len(t))
    u = (t[span] - t[start]) / (1. - t[start])
    width = length(right[start] - left[start])
    for sign, lo, hi in ((-1, 0., fraction), (1, fraction, 1.)):
        end = 1. - max(0., -sign * row["stagger"] * .01)
        time = t[start] + u * (1 - t[start]) * end

        def sample(a):
            return PchipInterpolator(t, a)(time)

        rail = sample(right - left)
        normal = unit(sample(up - down))
        side = unit(rail)
        pulse = ease(u)
        # Both children narrow continuously even when only one reaches the parent's tip.
        frame = sample(left) + rail * (.5 * (lo + hi))
        frame += normal * (pulse * sign * row["lift"])[:, None]
        frame += side * (u ** 1.48 * sign * width * row["splay"] * .005)[:, None]
        fade = np.minimum(1., (1. - u) * 2.65)
        off = rail * (.5 * (hi - lo) * fade[:, None])
        guides = np.stack([frame - off, frame + off])
        d = sample(depth) * fade * (1. - .43 * pulse)
        spec["forks"].append(dict(guides_mm=guides[:, 1:], depth_mm=d[1:], steps=max(8, len(span) - 1)))
    try:
        part = loft(spec)
    except Problem as error:
        if row["sections"] is None or "faces" not in error.details:
            raise
        # A strongly asymmetric section can put the artist's crest across a
        # daughter edge. Keep the bow but centre it on the actual division.
        # Run the full closed-surface checks again, never accept crossings.
        rail = root[2] - root[0]
        axis = unit(rail)
        drift = root[1] - root[0] - fraction * rail
        root[1] -= axis * (drift * axis).sum(1)[:, None]
        part = loft(spec)
    return part.v, part.f, (part.art[:, :2] - .006) / .988
