"""Fold a solid inside a fitted envelope and dress each fork with masked strips."""

from dataclasses import replace

import numpy as np

from ..validation import fields, positive, require, vec
from .fiber import bake, colors
from .geometry import ease, length, smoother, unit
from .junction import polygon_part

NAMES = ("under", "flow", "crest", "fine", "wisps")


def _inset(trunk, tails, mm):
    """Use the same transformation on both sides of the fork until they separate."""
    def shrink(grid, pivot):
        extent = length(grid - pivot).max(axis=(1, 2), keepdims=True)
        return pivot + (grid - pivot) * (1 - mm / (4 * mm + extent))[..., None]

    center = trunk.mean(axis=(1, 2), keepdims=True)
    core = shrink(trunk, center)
    # Do not expose a step where the transparent cards start above the root.
    join = smoother(np.linspace(0, 1, len(trunk)) / 0.28)
    core = trunk + join[:, None, None, None] * (core - trunk)
    ends = []
    for lo, hi, tail, pole in tails:
        p = np.concatenate([trunk[-1:, :, lo:hi], tail, np.broadcast_to(pole, tail[:1].shape)])
        spine = p.mean(axis=(1, 2), keepdims=True)
        s = np.linspace(0, 1, len(p))
        # Adjacent lips must have exactly the same transform where they
        # separate. Inset them toward their own axes only after opening.
        common = core[-1, :, lo:hi] - p[0]
        release = smoother((s - 0.14) / 0.50)[:, None, None, None]
        skin = (p + common) * (1 - release) + shrink(p, spine) * release
        # Shorten the spike, keeping its last ring strictly before the pole.
        arc = np.r_[0, np.cumsum(length(np.diff(spine[:, 0, 0], axis=0)))]
        require(np.all(np.diff(arc) > 1e-8), "发尾中心线折返或有重复点", "surface")
        shift = min(1.5 * mm, 0.18 * arc[-1]) * ease((arc / arc[-1] - 0.4) / 0.6)
        move = np.stack([np.interp(arc - shift, arc, axis) for axis in spine[:, 0, 0].T], axis=1)
        skin += (move - spine[:, 0, 0])[:, None, None]
        ends.append((lo, hi, skin[1:-1], move[-1]))
    return core, ends


def _sample(grid, x):
    """Interpolate on a specific skin, with a different lateral station at each row."""
    f = np.clip(x, 0, 1) * (grid.shape[1] - 1)
    j = np.minimum(f.astype(int), grid.shape[1] - 2)
    i = np.arange(len(grid))[:, None]
    return grid[i, j] + (grid[i, j + 1] - grid[i, j]) * (f - j)[..., None]


def _ribbon(branch, level, band, count, lift, rng, side):
    net, t, lo, hi = branch
    skin, other = net[:, side], net[:, 1 - side]
    width = length(skin[:, -1] - skin[:, 0])
    across = unit(skin[:, -1] - skin[:, 0])
    normal = unit((skin - other).mean(axis=1))
    fine = level >= 3
    if fine:
        begin = rng.uniform(0.04, 0.48)
        end = rng.uniform(0.87, 1) if level == 3 else 1.
    else:
        begin = rng.uniform(0, (0, 0.13, 0.32)[level])
        end = 1. if level == 0 else rng.uniform((1, 0.94, 0.86)[level], 1.)
    # Include the last nonzero ring for long strips. Fine ribbons are
    # physically narrow, and can peel away along a single long arc.
    sl = slice(min(np.searchsorted(t, begin), len(t) - 4),
               min(len(t), max(4, np.searchsorted(t, end, side="right"))))
    v = t[sl]
    s = (v - v[0]) / (v[-1] - v[0])
    wave = np.sin(np.pi * s)
    if fine:
        x = rng.uniform(0.06, 0.94)
        if level == 4:
            x = 0.08 if band % 2 == 0 else 0.92
        pos = x + rng.uniform(-0.06, 0.06) * wave
        p = _sample(skin[sl], pos[:, None])
        strand = rng.uniform(0.24, 0.46) if level == 3 else rng.uniform(0.22, 0.34)
        half = strand * 0.5 * (1 - 0.54 * ease((s - 0.60) / 0.36) - 0.41 * s**25)
        if level == 4:
            drift = np.sign(x - 0.5) * lift * (0.94 * wave + 0.35 * s**2)
        else:
            drift = rng.choice([-1, 1]) * lift * rng.uniform(0.35, 0.8) * s**2
        away = lift * (0.76 * wave + 0.28 * s ** 2) - 0.42 * (1 - ease(s / 0.22))
        p = p + normal[sl, None] * away[:, None, None]
        p = p + across[sl, None] * (drift[:, None] + half[:, None] * [-1, 1])[..., None]
        tex_x = np.repeat(pos[:, None], 2, axis=1)
    else:
        x = (band + 0.5) / count
        pos = x + rng.uniform(-0.15, 0.15) * wave / count
        radius = (0.5, 0.45, 0.32)[level] / count
        taper = (1 - (0., 0.52, 0.76)[level] * ease((s - 0.60) / 0.40))
        cols = max(3, min(skin.shape[1], 13 if level == 0 else 6))
        tex_x = pos[:, None] + radius * taper[:, None] * np.linspace(-1, 1, cols)
        if level == 0:
            tex_x = np.broadcast_to(np.linspace(0, 1, cols), tex_x.shape)
        tex_x = np.clip(tex_x, 0, 1)
        p = _sample(skin[sl], tex_x)
        relief = np.minimum(lift, width[sl] * 0.18) * ease(s / 0.22) * (1 - ease((s - 0.75) / 0.25))
        relief -= np.minimum(0.35, width[sl] * 0.025) * (1 - smoother(s / 0.23))
        p += (normal[sl] * relief[:, None])[:, None]
    return p, lo + (hi - lo) * tex_x, v, side


def _mask(level, x, t, rng):
    """Local opacity, including irregular gaps between fibres and unequal distal ends."""
    if level >= 3:
        return (abs(x - 0.5) < 0.45) * ease(t / 0.08) * ease((1 - t) / 0.025)
    f = (26, 13, 7)[level]
    phase = rng.uniform(0, np.pi * 2)
    drift = 0.017 * np.sin(5 * x + phase + t * 3.1)
    coord = (x + drift) * f
    i = np.floor(coord).astype(int).clip(0, f - 1)
    ends = rng.uniform((0.92, 0.82, 0.75)[level], 1.07, f)[i]
    width = (0.55, 0.43, 0.33)[level] * (1 - 0.76 * ease((t - 0.64) / 0.36))
    fibres = np.clip((width - abs(coord % 1 - 0.5)) * 5 + 0.5, 0, 1)
    rim = np.minimum(x, 1 - x)
    alpha = ease((rim - 0.005) / (0.03 + 0.06 * (1 + np.sin(t * 4 + phase))))
    if level == 0:
        # Keep a contiguous centre in the lower sheet, feather its edges.
        fibres = np.maximum(fibres, ease(rim / 0.22) * (1 - ease((t - 0.8) / 0.2)))
    return fibres * alpha * ease((ends - t) / 0.075) * ease(t / 0.06)


def _part(row, level, strips, rgb, rng):
    # Pad every strip inside its own UV tile to prevent neighbouring colours
    # and alpha from bleeding through the mip levels.
    tw = (128, 64, 48, 12, 12)[level]
    th = min(512, max(128, rgb.shape[0]))
    cols = min(len(strips), 2048 // tw)
    rows = (len(strips) + cols - 1) // cols
    require(th * rows <= 4096, "发片图集过大，请减少发尾或细发数量")
    pixels = np.empty((th * rows, tw * cols, 4), dtype="u1")
    pixels[:] = 0
    x = np.clip((np.arange(tw)[None, :] - 1) / (tw - 3), 0, 1)
    y = np.clip((np.arange(th)[:, None] - 1) / (th - 3), 0, 1)
    verts, quads, atlas, flow = [], [], [], []
    start = 0
    for j, (points, ux, t, reverse) in enumerate(strips):
        n, m = points.shape[:2]
        ix, iy = j % cols * tw, j // cols * th
        vals = np.interp(y, np.linspace(0, 1, n), t)
        left, right = [np.interp(y, np.linspace(0, 1, n), a) for a in (ux[:, 0], ux[:, -1])]
        samples = (left * (1 - x) + right * x).clip(0, 1)
        color = rgb[np.rint(vals * (rgb.shape[0] - 1)).astype(int),
                    np.rint(samples * (rgb.shape[1] - 1)).astype(int)]
        tile = pixels[iy:iy+th, ix:ix+tw]
        grain = 1 + 0.06 * np.cos(37 * x + rng.uniform(0, 6.28) + 4 * y)
        tile[..., :3] = np.clip(color * (grain * (0.94, 1., 1.08, 1.12, 1.14)[level])[..., None], 0, 255)
        tile[..., 3] = np.rint(255 * _mask(level, x, y, rng))
        u, v = np.meshgrid(np.linspace(1.5, tw - 1.5, m), np.linspace(1.5, th - 1.5, n))
        atlas.append(np.c_[(ix + u.ravel()) / pixels.shape[1], (iy + v.ravel()) / pixels.shape[0]])
        flow.append(np.repeat(t, m))
        verts.append(points.reshape(-1, 3))
        a = start + np.arange(n * m).reshape(n, m)[:-1, :-1].ravel()
        q = np.stack([a, a + 1, a + m + 1, a + m], axis=1)
        quads.append(q[:, ::-1] if reverse else q)
        start += n * m
    name = NAMES[level]
    meta = dict(kind="hair_ribbon", region="hair", owner=row["id"], layer=name,
                strips=len(strips), alpha="MASK")
    faces = np.vstack(quads)
    p = polygon_part(row["id"] + "." + name, np.vstack(verts), faces.ravel(),
                     np.full(len(faces), 4), meta, "#ffffff", row.get("locked", False), np.concatenate(flow))
    return bake(replace(p, art=np.c_[np.vstack(atlas), np.ones((start, 4))]), pixels)


def dress(row, trunk, tails, t, u, center, borders):
    cfg = row["layers"]
    fields(cfg, "inset_mm heights_mm fine wisps seed")
    inset = positive(cfg.get("inset_mm", 1.2), "inset_mm")
    heights = vec(cfg.get("heights_mm", [0, 0.6, 1.35]))
    require(0 <= heights[0] < heights[1] < heights[2], "三层发片高度应非负且依次递增")
    seed = cfg.get("seed", 0)
    counts = [cfg.get("fine", 9), cfg.get("wisps", 2)]
    require(type(seed) is int and seed >= 0 and all(type(c) is int and 0 <= c <= 192 for c in counts),
            "种子应为非负整数，细发和飘发各可生成 0 至 192 条")
    branches = [(np.concatenate([trunk[:, :, lo:hi], tail]), t[:-1], u[lo], u[hi - 1])
                for lo, hi, tail, _ in tails]
    rgb = colors(row.get("color", "#bac5df"), row.get("finish", dict(strength=0., seed=seed)),
                 t, u, center, borders)
    ribbons = []
    for level in range(5):
        rng = np.random.default_rng([seed, level])
        strips = []
        if level < 3:
            for branch in branches:
                count = 1 if level == 0 else max(1, round((branch[3] - branch[2]) * (6 if level == 1 else 4)))
                for side in (0, 1):
                    for band in range(count):
                        strips.append(_ribbon(branch, level, band, count, heights[level], rng, side))
        else:
            for i in range(counts[level - 3]):
                branch = branches[rng.choice(len(branches), p=np.diff(borders))]
                lift = heights[-1] + rng.uniform(*((0.3, 1.1) if level == 3 else (1.5, 3.5)))
                strips.append(_ribbon(branch, level, i, 1, lift, rng, rng.integers(2)))
        if strips:
            ribbons.append(_part(row, level, strips, rgb, rng))
    return *_inset(trunk, tails, inset), ribbons
