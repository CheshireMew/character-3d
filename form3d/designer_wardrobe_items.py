"""Jewellery in surface tangent frames, paired ears and hips-bound tails."""

import numpy as np
from scipy.interpolate import CubicSpline

from .designer_wardrobe_geometry import combine, oval, phase, ray_surface, sheet, smooth, tube
from .designer_wardrobe_ornaments import bow as _bow, _facet as _facet, ornament as _ornament
from .geometry import loft


def _pin_clearance(parts, pieces, margin):
    """Find one rigid offset for the entire pin, including the back of the clasp.

    Short locks can cross a crescent far from its centre. Test the ornament's
    footprint against the triangles of every local lock, using vertex and
    face-centre rays. Work in small batches even with very dense hairstyles.
    """
    samples = np.vstack(
        [sample for vertices, faces in pieces for sample in (vertices, vertices[faces].mean(1))]
    )
    minimum, maximum = samples.min(0), samples.max(0)
    triangles = []
    for part in parts:
        lo, hi = part.bounds
        if (
            lo[0] > maximum[0]
            or hi[0] < minimum[0]
            or lo[2] > maximum[2]
            or hi[2] < minimum[2]
            or lo[1] > maximum[1] + margin
        ):
            continue
        v = part.v[part.f]
        low, high = v.min(1), v.max(1)
        active = (low[:, 0] <= maximum[0]) & (high[:, 0] >= minimum[0]) & (low[:, 2] <= maximum[2])
        active &= (high[:, 2] >= minimum[2]) & (low[:, 1] <= maximum[1] + margin)
        if active.any():
            triangles.append(v[active])
    if not triangles:
        return 0.0
    origin, b, c = np.vstack(triangles).transpose(1, 0, 2)
    u, v = b - origin, c - origin
    det = u[:, 0] * v[:, 2] - u[:, 2] * v[:, 0]
    valid = np.abs(det) > 1.0e-9
    if not valid.any():
        return 0.0
    origin, u, v, det = (a[valid] for a in (origin, u, v, det))
    inv = 1.0 / det
    lift = 0.0
    step = max(1, 150000 // len(det))
    for i in range(0, len(samples), step):
        block = samples[i : i + step]
        x = block[:, 0, None] - origin[:, 0]
        z = block[:, 2, None] - origin[:, 2]
        s = (x * v[:, 2] - z * v[:, 0]) * inv
        t = (z * u[:, 0] - x * u[:, 2]) * inv
        hit = (s >= -1.0e-7) & (t >= -1.0e-7) & (s + t <= 1.0000001)
        if hit.any():
            y = origin[:, 1] + s * u[:, 1] + t * v[:, 1]
            lift = max(lift, np.max((block[:, 1, None] - y)[hit]) + margin)
    return float(lift)


def _attach(w, group, cfg, anchors, x, z, side=1):
    style = cfg["style"]
    is_pin = group == "pin"
    is_bow = group == "bow" or style == "bow"
    main, accent = _bow(style, cfg.get("length")) if is_bow else _ornament(style)
    x += side * cfg["x"]
    z += cfg["z"]
    y = ray_surface(anchors, x, z, w.head.bounds[0, 1] if is_pin else (-97.0 if w.with_body else -51.0))
    # Sample the supporting surface locally. Outliers can be another lock of
    # hair or the opposite sleeve, so limit tilt at a silhouette discontinuity.
    dx = (ray_surface(anchors, x + 3.0, z, y) - ray_surface(anchors, x - 3.0, z, y)) / 6.0
    dz = (ray_surface(anchors, x, z + 3.0, y) - ray_surface(anchors, x, z - 3.0, y)) / 6.0
    dx, dz = np.clip([dx, dz], -0.85, 0.85)
    if group == "bow" or style == "ruby":
        bodice = [p for p in anchors if not p.name.startswith("wear.bow")]
        dx = 0.0
        dz = np.clip(
            (ray_surface(bodice, x, z + 14.0, y) - ray_surface(bodice, x, z - 14.0, y)) / 28.0, -0.7, 0.8
        )
    if style == "pendant":
        dx, dz = 0.0, np.clip(dz, -0.22, 0.22)
    u, v = np.array([1.0, dx, 0.0]), np.array([-dx, 1.0, -dz])
    u /= np.linalg.norm(u)
    v /= np.linalg.norm(v)
    basis = np.array([u, v, np.cross(u, v)])
    a = np.deg2rad(cfg["angle"]) * side
    s, c = np.sin(a), np.cos(a)
    turn = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    scale = cfg["size"] * 0.01 * (0.50 if is_pin and is_bow else 1.0)
    depth = (3.4 if is_bow else 1.2 if style == "ruby" else 2.8) * scale + cfg["depth"]
    if group == "bow":
        # Sample the whole ribbon drop. Rigidly rotating long tails about the
        # clasp would send their tips into a sloped collar or bodice.
        levels = np.linspace(z - cfg["length"] * scale - 12.0, z + 28.0 * scale, 15)
        drape = [
            min(ray_surface(anchors, x + offset * scale, level, y) for offset in (-13.0, 0.0, 13.0))
            for level in levels
        ]
        if style == "ribbon":
            # Sew the knot into the bodice and retain the small space under
            # the two folded tails.
            seam = oval([x, y - depth * 0.35, z], [7.0 * scale, depth * 0.75 + 1.0, 8.0 * scale], 16, 8)
            w.add("wear.bow.mount", cfg["color"], seam, w.parts["top"], bone="Chest")
    if style in ("ruby", "pendant"):
        levels = np.linspace(z - 83.0 * scale, z + 12.0 * scale, 18)
        drape = [ray_surface(anchors, x, level, y) for level in levels]
    suffix = ".L" if side < 0 else ".R" if is_pin else ""
    parent = w.head if is_pin else w.parts["top"]
    pieces = [(main, cfg["color"], ""), (accent, cfg["trim"], ".inlay")]
    if style == "ruby":
        pieces += [
            (oval([0.0, -10.3, 0.0], [1.5, 1.0, 7.8], 14, 6), "#2d1421", ".pupil"),
            (oval([-3.4, -10.0, 3.2], [1.6, 1.1, 2.0], 12, 6), "#fff5e9", ".glint"),
        ]
    mounted = []
    for shape, color, label in pieces:
        points, faces = shape
        points = points * scale @ turn @ basis + [x, y - depth, z]
        if group == "bow" or style in ("ruby", "pendant"):
            # Warp the mounting plane, preserving the relief of the ribbon,
            # chain and jewel even when the neckline is steep.
            support = np.interp(points[:, 2], levels, drape)
            plane = y + dx * (points[:, 0] - x) + dz * (points[:, 2] - z)
            move = support - plane
            if style == "pendant":
                move = np.minimum(move, 0.0) * smooth(z - points[:, 2], 13.0 * scale, 26.0 * scale)
            elif style == "ruby":
                move = np.minimum(move, 1.0) + smooth(
                    z - points[:, 2], 12.0 * scale, 25.0 * scale
                ) * np.maximum(0.0, move - 1.0)
            else:
                move = np.minimum(move, 0.0) + smooth(
                    z - points[:, 2], 10.0 * scale, 28.0 * scale
                ) * np.maximum(0.0, move)
            points[:, 1] += move
        tint = None
        if is_bow and not label:
            lx, ly, lz = shape[0].T
            fold = np.sin(0.22 * lz + 0.12 * np.abs(lx))
            tint = (0.79 + 0.16 * fold - 0.13 * np.cos(0.28 * ly)) * (
                0.83 + 0.17 * smooth(np.abs(lx), 3.0, 22.0)
            )
        mounted.append((points, faces, color, label, tint))
    if is_pin:
        clear = _pin_clearance(anchors, [(v, f) for v, f, *_ in mounted], 0.84 + cfg["depth"])
        for v, *_ in mounted:
            v[:, 1] -= clear
    for points, faces, color, label, tint in mounted:
        w.add(
            "wear." + group + suffix + label,
            color,
            (points, faces),
            parent,
            tint=tint,
            bone="Head" if is_pin else "Chest",
            metal=not is_bow and style != "flower",
        )


def _ears(w, cfg, hair):
    cx, cy, _ = w.head.bounds.mean(0)
    cy += cfg["y"]
    size = cfg["size"] * 0.01
    style = cfg["style"]
    outer, inner, tufts = [], [], []
    for side in (-1.0, 1.0):
        cx1 = cx + side * cfg["spread"] * 0.5
        hits = []
        for part in hair:
            low, high = part.bounds
            if low[0] <= cx1 <= high[0] and low[1] <= cy <= high[1]:
                hits.extend(
                    hit["point_mm"][2]
                    for hit in part.hits(np.array([cx1, cy, high[2] + 1.0]), np.array([0.0, 0.0, -1.0]))
                )
        anchor = max(hits, default=w.head.bounds[1, 2] - 15.0)
        if style == "tuft":
            anchor -= 11.0 * size
        base = np.array([cx1, cy, anchor])
        if style == "bear":
            outer.append(oval(base + [0.0, 0.0, 8 * size], size * np.array([29.0, 16.0, 28.0])))
            inner.append(oval(base + [0.0, -12 * size, 9 * size], size * np.array([19.0, 7.0, 17.0])))
            continue
        height = (69.0 if style == "fox" else 65.0 if style == "tuft" else 53.0) * size
        angle = np.deg2rad(cfg["angle"]) * side

        def surface(t, sx, sy):
            width = size * (0.7 + 28.0 * (1.0 - t) ** 0.72)
            depth = size * (0.6 + 16.0 * (1.0 - t) ** 0.64)
            x = sx * width + height * t * np.sin(angle)
            z = height * t * np.cos(angle) - size * 10.0
            if style == "tuft":
                # Root curves into the hair, while the outside edge rounds
                # upward into a point instead of ending in a flat cut.
                x -= side * size * 13.0 * (1.0 - t) ** 4
                z -= size * 8.0 * (1.0 - t) ** 2 * (1.0 - side * sx)
            return base + np.c_[x, sy * depth + size * 5 * t * t, z + 0 * sx]

        a = phase(36)
        outer.append(loft([surface(t, np.sin(a), -np.cos(a)) for t in np.linspace(0.0, 1.0, 19)]))
        q = np.linspace(-1, 1, 18)
        patch = []
        for t in np.linspace(0.0, 1.0, 16):
            x = q * (0.70 - 0.47 * t**5)
            inner_t = 0.30 + 0.55 * t + 0.082 * (1.0 - t) * q**2
            patch.append(surface(inner_t, x, -np.sqrt(1.0 - x**2)) - [0.0, 0.64 * size, 0.0])
        inner.append(sheet(patch, False))
        if style == "tuft":
            for k in range(8):
                t = k / 7.0
                start = base + size * np.array([side * (19.0 + t * 4), -10.0, 13.0 + 7.0 * t])
                end = base + size * np.array(
                    [side * (-4.0 + t * 20.0 + 5.0 * (k % 2)), -16.0, 8.0 + 22.0 * t]
                )
                tufts.append(
                    tube(
                        [start, (start + end) * 0.5 + [0.0, -2.0, 0.0], end],
                        size * np.array([5.0, 4.2, 0.24]),
                        8,
                    )
                )
    w.add("wear.ears", cfg["color"], combine(*outer), w.head, bone="Head")
    w.add("wear.ears.inner", cfg["inner"], combine(*inner), w.head, bone="Head")
    if tufts:
        w.add("wear.ears.tuft", cfg["fur"], combine(*tufts), w.head, bone="Head")


def _tail(w, cfg):
    z = w.waist - 97.0 + cfg["z"]
    layers = [w.source["body"], *w.support("skirt"), *w.support("top"), *w.support("belt")]
    y = ray_surface(layers, 0.0, z, 74.0, back=True)
    root = np.array([0.0, y, z])
    side = -1.0 if cfg["side"] == "left" else 1.0
    scale = cfg["width"] * 0.01
    if cfg["style"] == "rabbit":
        w.add(
            "wear.tail",
            cfg["color"],
            oval(root + [0.0, 31.0 * scale, 0.0], np.full(3, 40.0 * scale)),
            w.source["body"],
            bone="Hips",
        )
        return
    length = cfg["length"] * 0.01
    curl = np.deg2rad(cfg["curl"])
    back = max(p.bounds[1, 1] for p in layers) - y + 80.0
    guide = [
        [0.0, -5.0, 0.0],
        [6.0, 45.0, 14.0],
        [78.0, back, -62.0 * length],
        [180.0 * length, back + 40.0, -167.0 * length],
        [286.0 * length, back + 54.0, -134.0 * length],
        [(334.0 + 32.0 * np.cos(curl)) * length, back + 38.0, (-76.0 + 95.0 * np.sin(curl)) * length],
    ]
    t = np.linspace(0.0, 1.0, 49)
    path = root + CubicSpline(np.linspace(0.0, 1.0, len(guide)), guide)(t) * [side, 1.0, 1.0]
    if cfg["style"] == "fox":
        r = 16.0 + 35.0 * smooth(t, 0.05, 0.50) - 49.0 * smooth(t, 0.72, 1.0)
    else:
        r = 13.0 - 2.0 * t - 9.0 * smooth(t, 0.96, 1.0)
    r *= scale
    v, f = tube(path, r, 20)
    # Keep the tip connected. Both colours use exactly the same cross section.
    cut = 37 * 20
    is_tip = (f >= cut).all(1)
    for keep, name, color in ((~is_tip, "wear.tail", cfg["color"]), (is_tip, "wear.tail.tip", cfg["tip"])):
        ids, ix = np.unique(f[keep], return_inverse=True)
        w.add(name, color, (v[ids], ix.reshape(-1, 3)), w.source["body"], bone="Hips")


def accessorize(w):
    w.layer = 5
    hair = [
        p
        for name, p in w.parts.items()
        if name == "scalp" or name.startswith("hair.") or (p.origin or {}).get("region") == "hair"
    ]
    hair.append(w.head)
    if "ears" in w.config:
        _ears(w, w.config["ears"], hair)
    if "pin" in w.config:
        item = w.config["pin"]
        center = w.head.bounds.mean(0)
        for side in (-1, 1):
            if item["side"] == "both" or (side == 1) == (item["side"] == "right"):
                _attach(w, "pin", item, hair, center[0] + side * 65.0, center[2] + 35.0, side)
    for name in ("bow", "brooch"):
        if name not in w.config:
            continue
        supports = [
            *w.support("top"),
            *w.support("cape"),
            *w.support("bow"),
            *(p for key, p in w.parts.items() if key.startswith("top.")),
        ]
        _attach(w, name, w.config[name], supports, 0.0, w.shoulder - 35.0 if w.with_body else -178.0)
    if "tail" in w.config:
        _tail(w, w.config["tail"])
