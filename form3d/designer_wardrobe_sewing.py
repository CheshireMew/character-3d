"""Fitted hems, embroidered motifs, and supporting contours for stacked garments."""

import numpy as np
from scipy.ndimage import gaussian_filter, maximum_filter

from .designer_wardrobe_geometry import combine, phase, sheet, smooth


def unit(v):
    return v / np.maximum(1.0e-8, np.linalg.norm(v, axis=-1, keepdims=True))


def outer_radius(parts, waist, *, local=False):
    """Polar support table. Trains follow local cuts, closed skirts fall from the widest cut."""
    support = np.zeros((132, 120))
    for p in parts:
        if p.name.endswith((".trim", ".motif")):
            continue
        x, y, z = p.v.T
        u = np.rint(np.arctan2(x, -y) * 120 / (2 * np.pi)).astype(int) % 120
        v = np.clip(np.rint((waist - z) / 10).astype(int), 0, 131)
        np.maximum.at(support, (v, u), np.hypot(x, y))
    support = maximum_filter(support, (2, 3), mode=("nearest", "wrap"))
    if not local:
        support = np.maximum.accumulate(support, axis=0)
    support = gaussian_filter(support, (0.92, 0.86), mode=("nearest", "wrap"))

    def read(z, a):
        from scipy.ndimage import map_coordinates

        u = np.mod(a * 120 / (2 * np.pi), 120)
        v = np.clip((waist - z) / 10, 0, 131)
        return map_coordinates(support, (np.broadcast_to(v, u.shape), u), order=1, mode="grid-wrap")

    return read


def star(center, horizontal, down, radius, kind, tilt=0.0):
    """Small raised four-point embroidery, centred in a local cloth frame."""
    if kind == "cross":
        outline = np.array(
            [
                [-0.105, -1],
                [0.105, -1],
                [0.105, -0.13],
                [0.82, -0.13],
                [0.82, 0.11],
                [0.105, 0.11],
                [0.105, 1],
                [-0.105, 1],
                [-0.105, 0.11],
                [-0.82, 0.11],
                [-0.82, -0.13],
                [-0.105, -0.13],
            ]
        )
    else:
        outline = np.array(
            [
                [0, -1],
                [0.15, -0.16],
                [0.68, 0],
                [0.15, 0.16],
                [0, 1],
                [-0.15, 0.16],
                [-0.68, 0],
                [-0.15, -0.16],
            ]
        )
    s, c = np.sin(tilt), np.cos(tilt)
    axes = np.array([horizontal, down])
    rim = center + radius * outline @ np.array([[c, s], [-s, c]]) @ axes
    n = len(rim)
    return np.vstack((center, rim)), np.c_[
        np.zeros(n, int), np.arange(1, n + 1), np.roll(np.arange(1, n + 1), -1)
    ]


def border(w, name, parent, cfg, rows, *, closed=True, normal=None, density=18, sew_trim=True):
    """Use the final cloth tangents so a border follows even an asymmetric, scalloped hem."""
    rows = np.asarray(rows)
    rim = rows[-1]
    down = unit(rim - rows[-min(len(rows), 4)])
    cross = (
        unit(np.roll(rim, -1, axis=0) - np.roll(rim, 1, axis=0)) if closed else unit(np.gradient(rim, axis=0))
    )
    if normal is None:
        normal = unit(np.cross(down, cross))
        radial = np.c_[rim[:, :2], np.zeros(len(rim))]
        normal *= np.where(np.sum(normal * radial, axis=1) < 0, -1.0, 1.0)[:, None]
    width = cfg["trimWidth"]
    style = cfg["edging"]
    lift = 1.6
    if width and sew_trim:
        inset = 5 if style != "plain" else 0.2
        bands = [rim - down * d + normal * (lift + 0.04 * d) for d in (inset + width, inset)]
        w.add(name + ".trim", cfg["trim"], sheet(bands, closed), parent, trim=True)
    if style in ("stars", "night", "cross"):
        patches = []
        for k in range(density):
            j = int((k + 0.5) * len(rim) / density)
            kind = "cross" if style == "cross" or (style == "night" and k % 3 == 0) else "star"
            size = 11.5 if style == "cross" else 8.0 if k % 3 == 0 else 4.5
            center = rim[j] - down[j] * (width + size + 10.0) + normal[j] * 3.0
            patches.append(star(center, cross[j], down[j], size, kind, 0.24 * np.cos(k * 4.0)))
        w.add(name + ".motif", cfg["trim"], combine(*patches), parent, trim=True)
    if not cfg.get("ruffle"):
        return
    fabrics, shades = [], []
    for layer in range(cfg["ruffleCount"]):
        depth = cfg["ruffle"] * (1.0 - 0.32 * layer)
        u = phase(len(rim))
        wave = np.cos(u * (len(rim) // 5) + layer * 2.0)
        frill = []
        for t in np.linspace(0, 1, 7):
            outward = -4.0 + t * (2.0 + 7 * layer + depth * (0.16 + 0.48 * wave))
            drop = -4.0 + t * depth * (1.0 + 0.22 * wave)
            frill.append(rim + normal * outward[:, None] + down * drop[:, None])
            shades.append(0.73 + 0.27 * wave * t - 0.27 * (1 - t) + 0.05 * layer)
        fabrics.append(sheet(frill, closed))
    w.add(name + ".ruffle", cfg["accent"], combine(*fabrics), parent, tint=shades, trim=True)


def hem_handles(mesh, cols, scale, *, train=False):
    """Indices in the pre-UV-split mesh for dragging the actual hem in the viewport."""
    n = len(mesh[0])
    if train:
        idx = dict(left=n - 1, right=n - cols, back=n - cols // 2, front=n - cols // 2 + cols // 4)
    else:
        idx = dict(front=n - cols, right=n - cols * 3 // 4, back=n - cols // 2, left=n - cols // 4)
    return {k: [int(i), float(scale)] for k, i in idx.items()}


def _bound_train(w, garment, rows, cfg, starts):
    """Wrap the open edges and the hem with one continuous round binding."""
    from .designer_wardrobe_geometry import tube

    # Insetting along a changing tangent sends the braid through a sharp
    # cascade. Instead centre each ring on the actual cloth edge, using that
    # edge's exact joint weights. Protect the two corner rings from cracks by
    # building the whole path before splitting the existing material slots.
    grid = np.arange(len(garment.v)).reshape(rows.shape[:2])
    first = grid[starts[1] : -1, 0]
    last = grid[starts[-1] : -1, -1][::-1]
    indices = np.concatenate((first, grid[-1], last))
    sides = 10
    points, faces = tube(garment.v[indices], cfg["trimWidth"] * 0.5, sides)
    source = np.r_[np.repeat(indices, sides), indices[0], indices[-1]]
    rings = faces // sides
    hem = ((rings >= len(first)) & (rings < len(first) + len(grid[-1]))).all(axis=1)
    for key, selected in (("trim", hem), ("edges", ~hem)):
        ids, local = np.unique(faces[selected], return_inverse=True)
        skin = garment.skin[source[ids]] if garment.skin is not None else None
        w.add(
            "wear.skirt." + key,
            cfg["trim"],
            (points[ids], local.reshape(-1, 3)),
            garment,
            skin=skin,
            trim=True,
        )


def train(w, cfg, body, source, fit):
    """Front-opening over-skirt with a cascading edge and contrasting lining."""
    from .designer_wardrobe_patterns import reshape
    from .designer_wardrobe_geometry import skirt_weights, tube

    z0 = w.waist + 3.0
    n = max(164, 8 * cfg["pleats"])
    a = np.linspace(0.0, 1.0, n + 1)
    depth = cfg["length"] + cfg["back"] * np.sin(a * np.pi) ** 2
    depth += cfg["right"] * (1.0 - a) ** 3 + cfg["left"] * a**3
    depth += cfg["front"] * np.sin(2 * np.pi * a) ** 2
    depth = np.clip(depth * w.skirt_scale, 69.0, z0 - body.bounds[0, 2] - 6.0)
    support = outer_radius(w.support("skirt"), z0, local=True)
    sweep = cfg["opening"] * np.pi / 360
    fade = np.abs(2 * a - 1.0) ** 2.5
    rows, shade = [], []
    for t in np.linspace(0, 1, 75):
        z = z0 - t * depth
        # Match ripples across two fabrics at the same height, even if the
        # lining has a longer hem. Keep the cross-section monotone at the slit.
        fall = t * cfg["length"]
        fold_phase = fall * 0.0315 + 1.0
        cascade = cfg["cascade"] * smooth(fall, 83.0, 250.0)
        opening = sweep + 0.61 * t + np.cos(fold_phase) * cascade * 0.0086 + 0.24 * smooth(t, 0.08, 0.29)
        ang = opening + a * (2 * np.pi - 2 * opening)
        wave = np.cos(ang * cfg["pleats"] + 1.5 * t + np.sin(ang) * 0.4)
        rx, ry, cy = fit(np.maximum(z, w.hip))
        volume = cfg["flare"] * t**0.8
        fullness = fade * cascade * (0.36 + 0.52 * np.sin(fold_phase))
        fullness += 0.5 * cfg["fold"] * (1.0 + wave) * smooth(t, 0.02, 0.38)
        fullness += (w.offset + 2.0) * (0.58 + 0.42 * smooth(t, 0.03, 0.22))
        rx += volume + fullness
        ry += volume * 1.01 + fullness
        z += smooth(t, 0.8, 1.0) * cfg["scallop"] * 0.5 * wave
        ring = np.c_[np.sin(ang) * rx, -np.cos(ang) * ry + cy, z]
        ring = reshape(ring, cfg, t, ang, limit=volume, center=np.c_[0.0 * cy, cy])
        minimum = support(z, np.arctan2(ring[:, 0], -ring[:, 1])) + cfg["spacing"]
        # Add pleat depth only once, avoiding compounding flare through a stack.
        ring[:, :2] *= np.maximum(1.0, minimum / np.maximum(1.0, np.linalg.norm(ring[:, :2], axis=1)))[
            :, None
        ]
        rows.append(ring)
        shade.append(0.83 + 0.17 * wave - 0.19 * smooth(1.0 - t, 0.68, 1.0))
    # Ease the fold where an underskirt ends. A supported panel can move
    # outward to bridge a ledge, but never inward through its lining.
    rows = np.asarray(rows)
    radius = np.linalg.norm(rows[:, :, :2], axis=2)
    radial = rows[:, :, :2] / np.maximum(1.0, radius[:, :, None])
    release = smooth(np.linspace(0.0, 1.0, len(rows)), 0.09, 0.27)[:, None]
    for _ in range(3):
        eased = gaussian_filter(radius, (4.0, 1.2), mode="nearest")
        radius += release * np.maximum(0.0, eased - radius)
    rows[:, :, :2] = radial * radius[:, :, None]
    mesh = sheet(rows, False)
    skin = skirt_weights(source, mesh[0], n + 1, open_seam=True)
    garment = w.add(
        "skirt",
        cfg["color"],
        mesh,
        source,
        skin=skin,
        tint=shade,
        anchors=hem_handles(mesh, n + 1, w.skirt_scale, train=True),
    )
    # End the braid just under the belt so its caps do not show at the waist.
    starts = {-1: 0, 1: 0}
    belt = w.config.get("belt")
    if belt:
        low = w.waist - 8.0 + belt["z"] - 0.5 * belt["height"]
        if low < z0 < low + belt["height"]:
            for side, column in ((1, 0), (-1, -1)):
                starts[side] = max(0, int(np.argmax(rows[:, column, 2] <= low)) - 1)
    bound = cfg["edging"] == "cross" and cfg["trimWidth"] > 0
    if bound:
        _bound_train(w, garment, rows, cfg, starts)
    border(w, "wear.skirt", garment, cfg, rows, closed=False, density=11, sew_trim=not bound)
    edges, patches = [], []
    rows = np.asarray(rows)
    for side in (-1, 1):
        rim = rows[:, 0] if side == 1 else rows[:, -1]
        inner = rows[:, 1] if side == 1 else rows[:, -2]
        along = unit(np.gradient(rim, axis=0))
        toward = unit(inner - rim)
        normal = unit(np.cross(along, toward)) * side
        if cfg["trimWidth"] and not bound:
            line = rim + normal * 1.5 + toward * 7.0
            edges.append(tube(line[starts[side] :], 0.5 * cfg["trimWidth"], 8))
        if cfg["edging"] not in ("plain", "inset"):
            for i in range(11, len(rim) - 3, 10):
                near = rows[i] if side == 1 else rows[i, ::-1]
                j = max(1, int(np.argmin(abs(np.linalg.norm(near - rim[i], axis=1) - 25.0))))
                direction = unit(near[j + 1] - near[j - 1]) if j < len(near) - 1 else toward[i]
                drop = unit(rows[i + 1, j if side == 1 else -1 - j] - rows[i - 1, j if side == 1 else -1 - j])
                up = unit(np.cross(drop, direction)) * side
                patches.append(
                    star(
                        near[j] + up * 3.0,
                        direction,
                        unit(np.cross(direction, up)) * side,
                        10.5,
                        "cross" if cfg["edging"] == "cross" else "star",
                        0.30 * side,
                    )
                )
    if edges:
        w.add("wear.skirt.edges", cfg["trim"], combine(*edges), garment, trim=True)
    if patches:
        w.add("wear.skirt.stars", cfg["trim"], combine(*patches), garment, trim=True)
