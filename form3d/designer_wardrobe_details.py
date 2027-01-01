"""Sleeve and cape patterns, hosiery and fastenings. Dimensions are in millimetres."""

import numpy as np
from scipy.ndimage import gaussian_filter1d

from .designer_wardrobe_geometry import combine, loft, oval, phase, ray_surface, sheet, smooth, tube
from .designer_wardrobe_ornaments import bow as _bow, ornament as _ornament, ring
from .designer_wardrobe_patterns import reshape
from .designer_wardrobe_sewing import border, star, unit


def section(parts, side, axis, a, pivot):
    """Return interpolated, closed cuts through the selected arm or leg."""
    indices = [i for i in range(3) if i != axis]
    lines = []
    for p in parts:
        v, f = p.v, p.f
        f = f[(side * v[f, 0] > 0).all(1)]
        if not len(f):
            continue
        e = np.vstack((f[:, :2], f[:, 1:], f[:, ::2]))
        lines.append((v[e[:, 0]], v[e[:, 1]]))
    first, last = (np.vstack(col) for col in zip(*lines))
    direction = last - first

    def read(at):
        active = (first[:, axis] <= at) != (last[:, axis] <= at)
        p, d = first[active], direction[active]
        if not len(p):
            return np.full(len(a), 21.0)
        t = (at - p[:, axis]) / d[:, axis]
        x, y = (p[:, indices] + t[:, None] * d[:, indices] - pivot).T
        # Multiple layers can intersect the same ray. Take the outer contour.
        radii = np.hypot(x, y)
        bins = np.mod(np.rint(np.arctan2(y, x) * len(a) / (2 * np.pi)).astype(int), len(a))
        envelope = np.zeros(len(a))
        np.maximum.at(envelope, bins, radii)
        idx = np.flatnonzero(envelope)
        r = np.interp(a, a[idx], envelope[idx], period=2 * np.pi)
        return gaussian_filter1d(r, 1.12, mode="wrap")

    return read


def sleeves(w, cfg):
    """Detached sleeves with a fitted wrist, separate gathered cuffs and binding."""
    body = w.source["body"]
    a = phase(72)
    start = w.arm_start - 14.0
    end = w.arm_start + (w.hand - 24.0 - w.arm_start) * cfg["reach"] / 100.0
    arm = [0.0 if w.full else 5.0, w.shoulder]
    meshes, colors, cuffs, bows, highlights = [], [], [], [], []
    panels = []
    previous = [body, *w.support("top")]
    for side in (-1, 1):
        cut = section(previous, side, 0, a, arm)
        rows = []
        for t in np.linspace(0.0, 1.0, 35):
            x = side * (start + (end - start) * t)
            fit = cut(x) + cfg["ease"] + cfg["spacing"]
            phase_shift = 0.4 * np.sin(t * np.pi)
            fold = np.cos(11 * a + phase_shift)
            puff = {"puff": np.sin(t**1.64 * np.pi) ** 0.7, "straight": 0.25, "bell": 1.5 * t * t}[
                cfg["sleeve"]
            ]
            width = cfg["width"] * (0.06 + 0.94 * puff)
            r = fit + width * (1.0 + 0.24 * fold)
            dz = -width * 0.26
            row = np.c_[x + a * 0, arm[0] + r * np.cos(a), arm[1] + r * np.sin(a) + dz]
            row = reshape(row, cfg, t, a, axes=(1, 2), center=arm, limit=np.maximum(0, width - 3.0))
            rows.append(row)
            colors.append(
                0.87 + 0.12 * fold - 0.21 * (1.0 - smooth(t, 0.01, 0.19)) - 0.13 * smooth(t, 0.91, 1.0)
            )
        meshes.append(sheet(rows))
        panels.append((rows, side))
        if cfg["cuff"] == "none":
            continue
        rim = rows[-1]
        center = np.asarray(arm)
        ray = unit(rim[:, 1:] - center)
        wave = np.sin(11 * a)
        height = cfg["cuffHeight"]

        def ring(tx, dr):
            return np.c_[rim[:, 0] + side * tx, rim[:, 1:] + np.broadcast_to(dr, a.shape)[:, None] * ray]

        cuffs.append(sheet([ring(-6.0, 3.0), ring(3.0, 3.0), ring(0.65 * height, 1.0)]))
        if cfg["cuff"] in ("scallop", "lace"):
            for k in range(2 if cfg["cuff"] == "lace" else 1):
                sign = 1 if k == 0 else -1
                flounce = [
                    ring(3.0 + sign * t * (height + 4 * wave), 4.0 + t * (11.0 + 5 * wave))
                    for t in np.linspace(0, 1, 6)
                ]
                cuffs.append(sheet(flounce))
        if cfg["cuff"] == "lace":
            extent = abs(rim[0, 0]) + 4.0
            for k in range(8):
                d = a[9 * k]
                gem = np.array(
                    [side * extent, *(center + ray[9 * k] * np.linalg.norm(rim[9 * k, 1:] - center) * 1.24)]
                )
                bows.append(oval(gem, [8.0, 7.0, 7.0], 12, 6))
                highlights.append(oval(gem + [0.0, np.cos(d) * 5.0, np.sin(d) * 5.0], [3.0, 3.0, 3.0], 10, 5))
    garment = w.add("top", cfg["color"], combine(*meshes), body, tint=colors)
    if cfg["edging"] != "plain" or cfg["trimWidth"] != 4:
        for rows, side in panels:
            radial = np.c_[0.0 * a, np.cos(a), np.sin(a)]
            border(
                w,
                "wear.top.binding." + ("L" if side < 0 else "R"),
                garment,
                cfg,
                rows,
                normal=radial,
                density=7,
            )
    if cuffs:
        w.add("wear.top.cuffs", cfg["trim"], combine(*cuffs), garment, trim=True)
    if bows:
        w.add("wear.top.cuffs.lace", cfg["accent"], combine(*bows), garment, trim=True)
        w.add(
            "wear.top.cuffs.bead", cfg["trim"], combine(*highlights), garment, trim=True, finish=(0.15, 0.33)
        )


def mantilla(w, cfg):
    """A centre-front opening, cropped back and flared short over-sleeves."""
    body = w.source["body"]
    offset = w.offset
    span = w.arm_start - 42
    front = cfg["front"] * (1.28 if w.full else 1.0)
    back = cfg["length"] * (1.34 if w.full else 1.0)
    width = cfg["width"] * 0.01
    start = np.deg2rad(cfg["opening"] * 0.5)
    a = np.linspace(start, 2 * np.pi - start, 114)
    x, y = np.sin(a), -np.cos(a)
    rows, colors = [], []
    collar = 49.0 if w.full else 33.0
    neck_y = 9.0 if w.full else -3.0
    z0 = w.neck + 8.0
    fits = w.support("top")
    # Frontal cloth follows the actual chest and waist, preserving the opening.
    heights = np.linspace(z0 - max(front, back) - 15.0, z0, 24)
    front_depth = gaussian_filter1d([ray_surface(fits, 0.0, v, -37.0) for v in heights], 1.05)
    for t in np.linspace(0.0, 1.0, 25):
        side = smooth(abs(x), 0.47, 0.99)
        r = 1.0 - (1.0 - t) ** 3
        depth = front + (back - front) * smooth(y, -0.34, 0.34)
        z = z0 + offset - t * (depth * (1.0 - side) + side * (z0 - w.shoulder - 36.0))
        face = np.minimum(np.interp(z, heights, front_depth) - 8.0, -collar - (68.0 - collar) * r)
        rear = neck_y + collar + ((105.0 if w.full else 73.0) - collar) * r
        proxy = side * ((70.0 if w.full else 50.0) * r + collar * (1.0 - r))
        dx = (collar + (span * 1.23 * width - collar) * r + offset) * x
        dy = np.where(y > 0, rear, face) * (1.0 - side) + y * proxy
        dy += np.sign(y) * offset
        dy += np.sign(y) * t * 4.0 * np.cos(18 * a)
        row = np.c_[dx, dy, z]
        rows.append(reshape(row, cfg, t, a, limit=4.0))
        colors.append(0.91 + 0.07 * np.cos(15 * a) - 0.09 * (1.0 - t))
    panel = w.add("wear.cape", cfg["color"], sheet(rows, False), body, tint=colors)
    artwork = cfg["edging"] != "plain"
    if artwork:
        trim = []
        for j in (0, -1):
            line = np.asarray(rows)[:, j].copy()
            line[:, 1] -= 1.5
            trim.append(tube(line, cfg["trimWidth"] * 0.42 + 0.28, 8))
        w.add("wear.cape.opening", cfg["trim"], combine(*trim), panel, trim=True)
        # Separate folded collar leaves. Their piped edges and embroidered
        # crosses are attached to the same fabric as the front panel.
        flaps, edges = [], []
        for side in (-1.0, 1.0):
            q = np.linspace(0.0, 1.0, 16)
            collar_rows = []
            for t in np.linspace(0.0, 1.0, 9):
                dx = side * (4.0 + q * (32.0 + 18.0 * t) + 14.0 * t)
                dz = z0 + 1.0 - t * (28.0 + 7.0 * np.sin(np.pi * q) - 13.0 * q)
                dy = np.minimum(np.interp(dz, heights, front_depth) - 14.0, -collar - 6.0 - 31.0 * t)
                dy -= offset + 3.0 * np.sin(t * np.pi)
                dy += q**3 * 9.0
                collar_rows.append(np.c_[dx, dy, dz])
            flaps.append(sheet(collar_rows, False))
            rim = collar_rows[-1]
            edges.append(tube(rim - [0.0, 1.0, 0.0], 1.65, 8))
            edges.append(
                star(
                    collar_rows[-3][7] + [0.0, -6.0, 0.0],
                    [1.0, 0.0, 0.0],
                    [0.0, -0.63, -0.77],
                    6.0,
                    "cross",
                    0.25 * side,
                )
            )
        w.add("wear.cape.collar", cfg["color"], combine(*flaps), panel)
        w.add("wear.cape.collar.trim", cfg["trim"], combine(*edges), panel, trim=True)
    # The arm seams are under the cap sleeve. Bind only the exposed edges.
    for name, mask, density in (
        ("left", (x < 0) & (y < -0.74), 1),
        ("right", (x > 0) & (y < -0.74), 1),
        ("back", y > 0.74, 2),
    ):
        edge = np.asarray(rows)[:, mask]
        if edge.shape[1] > 2:
            border(w, "wear.cape." + name, panel, {**cfg, "ruffle": 0}, edge, closed=False, density=density)
    a = phase(72)
    arm = [0.0 if w.full else 5.0, w.shoulder]
    for side, suffix in ((-1, "L"), (1, "R")):
        rows, shades = [], []
        radial = np.c_[0 * a, np.cos(a), np.sin(a)]
        for t in np.linspace(0.0, 1.0, 19):
            shoulder = (w.arm_start - 48.0) * (0.55 + 0.45 * np.cos(a) ** 2)
            x = side * (shoulder * (1.0 - t) + (w.arm_start + 49.0 * width) * t)
            wave = np.sin(7 * a + 0.45 * t)
            r = (57.0 if w.full else 46.0) + (29.0 + cfg["scallop"] * 0.35) * t**1.45 + 5 * wave * t + offset
            r *= 0.72 + 0.28 * smooth(t, 0.0, 0.3)
            row = np.c_[x, arm[0] + r * np.cos(a), arm[1] + r * np.sin(a) - 3 * t + 5 * (1.0 - t)]
            rows.append(reshape(row, cfg, t, a, axes=(1, 2), center=arm, limit=7.0))
            shades.append(0.92 + 0.07 * wave * t - 0.12 * (1.0 - t))
        tag = "wear.cape.sleeve." + suffix
        sleeve = w.add(tag, cfg["color"], sheet(rows), body, tint=shades)
        border(w, tag, sleeve, cfg, rows, normal=radial, density=6)
    if cfg["emblem"] != "none":
        designs = []
        z = z0 - back * 0.61
        y = ray_surface([panel], 0.0, z, 90.0, back=True) + 2.0
        if cfg["emblem"] == "grin":
            for side in (-1.0, 1.0):
                rim = np.array(
                    [
                        [side * 6, y, z + 8],
                        [side * 29, y, z + 20],
                        [side * 24, y + 1, z + 5],
                        [side * 13, y + 1, z + 5],
                    ]
                )
                designs.append((rim, np.array([[0, 1, 2], [0, 2, 3]])))
            for a0, a1 in zip(np.linspace(-1.0, 0.8, 10), np.linspace(-0.8, 1.0, 10)):
                xs = np.array([a0 + 0.02, a1 - 0.02]) * 36.0
                lower = -23.0 + 22.0 * (xs / 36.0) ** 2
                thickness = 9.0 - 8 * (xs / 36.0) ** 2
                designs.append(
                    sheet([np.c_[xs, 0 * xs + y, z + lower + t * thickness] for t in (0.0, 1.0)], False)
                )
        else:
            designs.append(star([0.0, y, z], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0], 32.0, "cross"))
        verts, faces = combine(*designs)
        for v in verts:
            v[1] = ray_surface([panel], v[0], v[2], y, back=True) + 1.8
        w.add("wear.cape.badge", cfg["trim"], (verts, faces), panel, trim=True)


def chain(w, cfg, belt, z, h):
    gold, black, ruby = [], [], []
    surface = [belt, *w.support("skirt"), *w.support("top")]

    def anchor(x, height):
        return [x, ray_surface(surface, x, height, -92.0) - 3.5, height]

    for side in (-1.0, 1.0):
        for level in (-0.58, 0.58):
            gold.append(oval(anchor(side * 32, z + level * h), [5.0, 3.0, 5.0], 16, 7))
    p = np.linspace(-1.0, 1.0, 29)
    chain = [anchor(32 * t, z - h * 0.58 - 38.0 * (1.0 - t * t)) for t in p]
    gold.append(tube(chain, 1.2, 7))
    center = np.array(chain[len(p) // 2])
    gold.append(ring(center - [0.0, 0.0, 6.0], 5.0))
    gold.append(tube([anchor(0.0, center[2] - d) for d in (10.0, 18.0, 24.0, 31.0, 37.0)], 1.65, 7))
    gold.append(tube([anchor(x, center[2] - 24.0) for x in (-7.0, 0.0, 7.0)], 1.45, 7))
    heights = np.linspace(z - 137.0, z + h * 1.8, 21)
    rear = np.array([ray_surface(surface, 0.0, i, 51.0, back=True) for i in heights])
    back = ray_surface(surface, 0.0, z, 70.0, back=True) + 6.0

    def supported(d):
        return np.interp(d, heights, rear) + 8.0

    for mesh in _bow("ribbon", 75.0):
        v, f = mesh
        v = v * [2.15, -1.5, 1.65] + [0.0, 0.0, z]
        v[:, 1] += supported(v[:, 2]) + 5.0
        black.append((v, f))
    center = np.array([0.0, back + 30.0, z])
    v, f = _ornament("moon")[0]
    moon = v * 1.19 + center
    moon[:, 1] += supported(moon[:, 2]) - supported(z)
    gold.append((moon, f))

    def pendant(t):
        return np.array([0.0, supported(z - t) + 26.0 - 19.0 * smooth(t, 8.0, 45.0), z - t])

    gold.append(tube([pendant(t) for t in np.linspace(0.0, 87.0, 24)], 1.4, 8))
    for t in (23.0, 45.0, 66.0, 87.0):
        gold.append(star(pendant(t), [1.0, 0.0, 0.0], [0.0, 0.0, -1.0], 10.0, "star"))
    ruby.append(oval(pendant(87.0) + [0.0, 1.0, 0.0], [4.0, 3.0, 7.0], 12, 6))
    w.add("wear.belt.chain", cfg["trim"], combine(*gold), belt, metal=True)
    w.add("wear.belt.bow", cfg["ribbon"], combine(*black), belt)
    w.add("wear.belt.gem", cfg["gem"], combine(*ruby), belt, finish=(0.23, 0.15))


def hosiery(w, cfg, socks, height):
    stripes, buckles, ties = [], [], []
    a = phase(48)
    for side, label in ((-1, "left"), (1, "right")):
        support = socks.v[(socks.v[:, 0] * side > 0) & (socks.v[:, 2] > 115.0)]
        center = 0.5 * (support[:, :2].min(0) + support[:, :2].max(0))
        sample = section([socks], side, 2, a, center)
        if cfg["bands"] in ("both", label):
            top = height - cfg["stripe"] - 1.0
            count = cfg["bandCount"]
            pitch = (top - 96.0) / count
            for i in range(count):
                rows = []
                for z in np.linspace(top - i * pitch, top - (i + 0.01 * cfg["bandWidth"]) * pitch, 5):
                    r = sample(z) + 1.65
                    rows.append(np.c_[center[0] + r * np.cos(a), center[1] + r * np.sin(a), 0 * a + z])
                stripes.append(sheet(rows))
        if cfg["fastener"] != "none":
            x = center[0]
            z = height - 0.55 * cfg["stripe"]
            y = ray_surface([socks], x, z, -73.0) - 4.0
            buckles.append(ring(np.array([x, y, z]), 10.0, 1.9))
            path = []
            for t in np.linspace(0, 1, 12):
                point = z + 4.0 + t * min(124.0, w.hip - z)
                depth = ray_surface([w.source["body"]], x, point, y) - 4.0
                path.append(np.c_[[x - 4.0, x + 4.0], [depth, depth], [point, point]])
            ties.append(sheet(path, False))
            if cfg["fastener"] == "ribbon":
                for vertices, triangles in _bow("knot", 33.0):
                    ties.append((vertices * 0.54 + [x, y - 2.0, z - 12.0], triangles))
    if stripes:
        w.add("wear.socks.bands", cfg["contrast"], combine(*stripes), socks)
    if ties:
        w.add("wear.socks.ribbon", cfg["trim"], combine(*ties), w.source["body"])
        w.add("wear.socks.rings", cfg["metal"], combine(*buckles), socks, metal=True)


def footwear(w, cfg, shoes):
    stones, links, shine = [], [], []
    for side in (-1, 1):
        foot = shoes.v[shoes.v[:, 0] * side > 0]
        x = 0.5 * (foot[:, 0].max() + foot[:, 0].min())
        z = 67.0
        y = ray_surface([shoes], x, z, -102.0) - 6.0
        center = np.array([x, y, z])
        links.append(ring(center, 12.0, 2.6))
        stones.append(oval(center, [10.0, 7.0, 11.0]))
        shine.append(oval(center + [-3.0, -6.0, 4.0], [2.8, 1.2, 3.0]))
        for k in (-1, 1):
            path = [center + [k * 12.0, 0.0, 0.0]]
            for i in range(1, 5):
                dx = k * (12.0 + 5.8 * i)
                target = z - 1.8 * i
                p = np.array([x + dx, ray_surface([shoes], x + dx, target, y) - 3.0, target])
                links.append(oval(p, [3.4, 2.8, 3.4], 10, 6))
                path.append(p)
            links.append(tube(path, 1.4, 7))
    w.add("wear.shoes.clasp", cfg["trim"], combine(*links), shoes, metal=True)
    w.add("wear.shoes.gem", cfg["gem"], combine(*stones), shoes, finish=(0.18, 0.13))
    w.add("wear.shoes.glint", "#fff7d8", combine(*shine), shoes)


def platform(rim, thickness):
    """A raised instep between the front platform and the separate heel block."""
    center = (rim.min(0) + rim.max(0)) * 0.5
    # Interpolate the hull so the arch still has support points on a low-poly foot.
    v = np.vstack(
        [
            p + t * (q - p)
            for p, q in zip(rim, np.roll(rim, -1, axis=0))
            for t in np.linspace(0.0, 1.0, max(1, int(np.ceil(np.linalg.norm(q - p) / 7.0))), endpoint=False)
        ]
    )
    along = (v[:, 1] - v[:, 1].min()) / max(1.0, np.ptp(v[:, 1]))
    arch = smooth(along, 0.47, 0.61) * (1.0 - smooth(along, 0.69, 0.75))
    rise = thickness * (arch * 0.62 + 0.05 * (1.0 - smooth(along, 0.0, 0.14)))
    radial = unit(v - center)
    rows = []
    for depth, bevel in (
        (1.0, 0.3),
        (0.94, 2.4),
        (0.34, 2.5),
        (0.27, 1.7),
        (0.25, 3.2),
        (0.10, 3.2),
        (0.0, 1.8),
    ):
        row = v + bevel * radial
        row[:, 0] = center[0] + (row[:, 0] - center[0]) * (1.0 - 0.07 * depth * smooth(along, 0.54, 0.78))
        row[:, 2] += 6.0 - depth * (thickness + 6.0 - rise)
        rows.append(row)
    return loft(rows)
