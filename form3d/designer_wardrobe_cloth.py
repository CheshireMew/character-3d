"""Patterns sized on the current rest geometry. World dimensions are millimetres."""

import igl
import numpy as np
from scipy.ndimage import maximum_filter1d, gaussian_filter1d
from scipy.spatial import ConvexHull, cKDTree

from .designer_wardrobe_geometry import (
    combine,
    cut,
    oval,
    phase,
    ray_surface,
    sheet,
    skirt_weights,
    smooth,
    transfer,
    tube,
)
from .geometry import loft
from .designer_wardrobe_patterns import reshape
from .designer_wardrobe_sewing import border, outer_radius, hem_handles, train


def _profile(parts, low, high, margin):
    """Sample padded cross sections of all underlying layers, including the hips."""
    layers = []
    for p in parts:
        # Sleeves are not waist measurements, even if a flared cuff hangs low.
        support = p.v
        if p.name == "top":
            support = support[np.abs(support[:, 0]) < 147.0]
        layers.append(support)
        if p.name == "body" and len(p.v) < 6000:
            # The native torso has deliberately sparse rings. Sample between
            # them so the belt and skirt do not step from one ring to the next.
            a, b = p.v[p.f[:, 0]], p.v[p.f[:, 2]]
            for t in (0.2, 0.4, 0.6, 0.8):
                layers.append((1.0 - t) * a + t * b)
    v = np.vstack(layers)
    levels = np.arange(low, high + 11.0, 10.0)
    profile = []
    for z in levels:
        pts = v[np.abs(v[:, 2] - z) <= 16.0, :2]
        if len(pts) < 3:
            pts = v[np.argsort(abs(v[:, 2] - z))[:20], :2]
        cy = 0.5 * (pts[:, 1].min() + pts[:, 1].max())
        x, y = np.abs(pts - [0.0, cy]).T
        rx, ry = max(x.max(), 1.0), max(y.max(), 1.0)
        scale = np.linalg.norm(np.c_[x / rx, y / ry], ord=2.5, axis=1).max()
        profile.append((rx * scale + margin, ry * scale + margin, cy))
    values = np.asarray(profile)
    values[:, :2] = maximum_filter1d(values[:, :2], size=3, axis=0)
    values = gaussian_filter1d(values, 0.85, axis=0)
    return lambda z: [np.interp(z, levels, column) for column in values.T]


def _ring(a, z, x, y, cy, offset=0):
    # A superellipse leaves more room over the outer thighs than a circular cut.
    s, c = np.sin(a), np.cos(a)
    scale = (np.abs(s) ** 2.5 + np.abs(c) ** 2.5) ** (-0.4)
    return np.stack(np.broadcast_arrays((x * scale + offset) * s, cy - (y * scale + offset) * c, z), axis=-1)


def _wrap(parts, a, low, high, limit=150.0):
    """Fit a belt, facing or collar to actual horizontal cuts through worn layers."""
    spans = []
    for part in parts:
        if part.bounds[0, 2] > high or part.bounds[1, 2] < low:
            continue
        f, v = part.f, part.v
        z = v[f, 2]
        f = f[(z.max(1) >= low) & (z.min(1) <= high)]
        e = np.vstack((f[:, :2], f[:, 1:], f[:, ::2]))
        x = np.abs(v[e, 0])
        if part.name in ("top", "body"):
            e = e[x.max(1) < limit]
        p, q = v[e[:, 0]], v[e[:, 1]]
        spans.append((p, q))
    p, q = (np.vstack(column) for column in zip(*spans))
    levels = np.linspace(low, high, max(4, int((high - low) / 4.0) + 1))
    envelope = []
    for level in levels:
        cross = (p[:, 2] < level) != (q[:, 2] < level)
        base = p[cross]
        delta = q[cross] - base
        section = base[:, :2] + (level - base[:, 2:]) * delta[:, :2] / delta[:, 2:]
        if len(section) < 3:
            continue
        hull = section[ConvexHull(section).vertices]
        angle = np.arctan2(hull[:, 0], -hull[:, 1])
        radius = np.interp(a, angle, np.linalg.norm(hull, axis=1), period=2 * np.pi)
        envelope.append((level, radius))
    # Bridge a step at an underlying waistband without flaring the entire garment.
    levels, radii = map(np.asarray, zip(*envelope))
    radii = np.maximum(radii, gaussian_filter1d(radii, 1.25, axis=0))

    def ring(z, ease):
        z = np.broadcast_to(z, a.shape)
        position = np.interp(z, levels, np.arange(len(levels)))
        lower = np.floor(position).astype(int)
        i = np.arange(len(a))
        r = radii[lower, i]
        r = r + (radii[np.ceil(position).astype(int), i] - r) * (position - lower) + ease
        return np.c_[r * np.sin(a), -r * np.cos(a), z]

    return ring


def _edge(row, lift, drop):
    v = row.copy()
    ray = v[:, :2] - v[:, :2].mean(0)
    v[:, :2] += (
        ray / np.maximum(1.0, np.linalg.norm(ray, axis=1, keepdims=True)) * np.asarray(lift).reshape(-1, 1)
    )
    v[:, 2] -= drop
    return v


def _hem(w, key, row, parent, color, width=5, ruffle=0, waves=36):
    a = phase(len(row))
    rim = [_edge(row, 1.8, -width), _edge(row, 2.3, -width * 0.45), _edge(row, 2.0, 0.9), row]
    w.add(key + ".trim", color, sheet(rim), parent)
    if ruffle:
        rows = []
        tone = []
        for t in np.linspace(0.0, 1.0, 6):
            wave = np.sin(a * waves)
            rows.append(_edge(row, 1.2 + t * (7 + 5 * wave), -2 + t * (ruffle + 2 + 2 * wave)))
            tone.append(0.88 + 0.11 * wave * t)
        w.add(key + ".ruffle", color, sheet(rows), parent, tint=tone)


def _skirt(w, cfg):
    body = w.source["body"]
    source = w.source.get("skirt", body)
    style = cfg["style"]
    n = max(cfg["pleats"] * 8, 144)
    a = phase(n)
    z0 = w.waist + 6
    depth = w.skirt_scale * (
        cfg["length"]
        + cfg["front"] * np.clip(np.cos(a), 0, 1) ** 2
        + cfg["back"] * np.clip(-np.cos(a), 0, 1) ** 2
        + cfg["right"] * np.clip(np.sin(a), 0, 1) ** 2
        + cfg["left"] * np.clip(-np.sin(a), 0, 1) ** 2
    )
    floor = body.bounds[0, 2]
    minimum = 55 if w.offset else max(w.waist - w.hip + 43.0, 235 * w.skirt_scale)
    depth = np.clip(depth, minimum, z0 - floor - cfg["ruffle"] - 5.0)
    hip = w.hip
    fit = _profile([body], hip - 80, z0, 5.0)
    if style == "train":
        train(w, cfg, body, source, fit)
        return
    support = outer_radius(w.support("skirt"), z0) if w.offset else None
    count = cfg["pleats"]
    if style == "pleats":
        fold = (a * count / (2 * np.pi)) % 1.0
        wave = np.minimum(fold / 0.72, (1.0 - fold) / 0.28)
    else:
        wave = 0.5 + 0.5 * np.cos(a * count)
    depth = np.clip(depth + cfg["scallop"] * (wave - 0.5), minimum, z0 - floor - 3.0)
    tension = cfg["fold"] * (1.0 if style == "pleats" else 0.65)

    def pattern(z, layer=0.0):
        rx, ry, cy = fit(np.maximum(hip, z))
        # Do not shrink the skirt back to the knee radius below the widest hip.
        hip_x, hip_y, hip_c = fit(hip)
        waist_x, waist_y, _ = fit(z0)
        drape = smooth(z0 - z, 0.0, z0 - hip)
        progress = np.clip((z0 - z) / (z0 - hip), 0.0, 1.0) ** 0.72
        rx = np.maximum(rx, waist_x + (hip_x - waist_x) * progress)
        ry = np.maximum(ry, waist_y + (hip_y - waist_y) * progress)
        cy += (hip_c - cy) * drape
        t = (z0 - z) / depth
        volume = cfg["flare"] * np.power(np.maximum(t, 0.0), 0.93 if style == "bell" else 1.2)
        pleat = tension * wave * smooth(t, 0.055, 0.44)
        ring = _ring(a, z, rx, ry, cy, volume + pleat + layer + w.offset)
        result = reshape(ring, cfg, t, a, limit=volume)
        if support:
            r = np.linalg.norm(result[:, :2], axis=1)
            outer = support(z, a) + cfg["spacing"] + pleat + layer
            result[:, :2] *= np.maximum(1.0, outer / r)[:, None]
        return result

    rows = [pattern(z0 - t * depth) for t in np.linspace(0, 1, 35)]
    shade = [
        1.0 - 0.16 * smooth(t, 0.1, 0.48) * (1.0 - wave) * min(1.0, tension / 8)
        for t in np.linspace(0, 1, len(rows))
    ]
    mesh = sheet(rows)
    skirt = w.add(
        "skirt",
        cfg["color"],
        mesh,
        source,
        skin=skirt_weights(source, mesh[0], n),
        tint=shade,
        anchors=hem_handles(mesh, n, w.skirt_scale),
    )
    if cfg["edging"] != "plain" or cfg["ruffleCount"] > 1 or cfg["trimWidth"] != 4:
        border(w, "wear.skirt", skirt, cfg, rows, density=cfg["pleats"] * 4)
    else:
        _hem(w, "wear.skirt", rows[-1], skirt, cfg["trim"], 5, cfg["ruffle"], n // 5)
    if style == "tiered":
        overskirt = [pattern(z0 - t * depth, 2.5 + t * 7.0) for t in np.linspace(0.018, 0.63, 21)]
        edge = overskirt[-1]
        overskirt.extend([pattern(z0 - 0.63 * depth - 1.5, 3.0), pattern(z0 - 0.63 * depth - 2.0, -0.8)])
        outer = w.add(
            "wear.skirt.tier",
            cfg["color"],
            sheet(overskirt),
            skirt,
            tint=[0.85 + 0.14 * wave for row in overskirt],
        )
        _hem(w, "wear.skirt.tier", edge, outer, cfg["trim"], 6, cfg["ruffle"], n // 5)
    band = [pattern(z0 - t, 4.0) for t in (0.0, 7.0, 14.0)]
    w.add("wear.skirt.waist", cfg["color"] if style == "bell" else cfg["trim"], sheet(band), skirt)
    if not w.offset and depth.min() < 285 * w.skirt_scale:
        v, f, skin, normals = cut(body, np.minimum(w.waist - body.v[:, 2], body.v[:, 2] - w.hip + 75.0))
        w.add("wear.skirt.lining", cfg["color"], (v + normals * 1.6, f), skin=skin)


def _cuffs(w, cfg, top, edge, span):
    if cfg["cuff"] == "none":
        return
    cuffs, rims, flounces = [], [], []
    for side in (-1, 1):
        outline = edge[edge[:, 0] * side > 0]
        center = (outline[:, 1:].min(0) + outline[:, 1:].max(0)) / 2
        dy, dz = (outline[:, 1:] - center).T
        rad = np.hypot(dy, dz)
        a = phase(64)
        r = np.interp(a, np.arctan2(dz, dy), rad, period=2 * np.pi)

        def band(t, extra=0.0):
            wave = 0.5 + 0.5 * np.cos(14 * a)
            ease = 5.0 * wave * t if cfg["cuff"] in ("scallop", "lace") else -min(6.0, cfg["width"] * 0.4) * t
            size = r + 2.5 + ease + extra
            return np.c_[
                side * (span - 3 + t * cfg["cuffHeight"] + 0 * a),
                center[0] + size * np.cos(a),
                center[1] + size * np.sin(a),
            ]

        cuffs.append(sheet([band(t) for t in np.linspace(0.0, 1.0, 6)]))
        rims.append(sheet([band(0.72, 0.9), band(0.89, 0.9)]))
        if cfg["cuff"] == "lace":
            wave = 0.5 + 0.5 * np.cos(12 * a)
            for layer in (0.0, 1.0):
                frill = []
                for t in np.linspace(0.0, 1.0, 7):
                    row = band(0.18 + t * (1.0 - 0.27 * layer), 1.2 + t * (6.0 + 4.0 * layer + 4.0 * wave))
                    row[:, 0] += side * t * (2.0 + 5.0 * wave)
                    frill.append(row)
                flounces.append(sheet(frill))
    w.add("wear.top.cuffs", cfg["trim"], combine(*cuffs), top)
    w.add("wear.top.cuffs.edge", cfg["color"], combine(*rims), top)
    if flounces:
        w.add("wear.top.cuffs.lace", cfg["accent"], combine(*flounces), top, trim=True)


def _over_shirt(w, points, arm, spacing):
    """Measure the inner cut around the trunk and each extended arm separately."""
    sewn = [p.v for p in w.support("top") if p.name == "top" or p.name.count(".") == 2 or ".cuffs" in p.name]
    if not sewn:
        return points
    inner = np.vstack(sewn)
    result = points.copy()
    for side in (-1, 0, 1):
        if side:
            visible = (side * points[:, 0] > w.arm_start - 24.0) & (arm > 0.0)
            match = side * inner[:, 0] > w.arm_start - 28.0
            axes, center, axis = (1, 2), (0.0 if w.full else 4.0, w.shoulder), 0
            mix = arm[visible]
        else:
            visible = arm < 1.0
            match = (np.abs(inner[:, 0]) < w.arm_start - 4.0) & (inner[:, 2] > w.waist - 22.0)
            axes, center, axis = (0, 1), (0.0, 0.0 if w.full else -26.0), 2
            mix = 1.0 - arm[visible]
        if not np.any(visible) or not np.any(match):
            continue

        def polar(v):
            cross = v[:, axes] - center
            radius = np.linalg.norm(cross, axis=1)
            direction = cross / np.maximum(radius[:, None], 1.0)
            return np.c_[v[:, axis], direction * 65.0], radius, direction

        fi, ri, _ = polar(inner[match])
        fo, ro, ray = polar(points[visible])
        distance, index = cKDTree(fi).query(fo, k=[1, 2, 3, 4])
        candidates = np.where(distance < 28.0, ri[np.minimum(index, len(ri) - 1)] - 0.1 * distance, 0.0)
        support = candidates.max(1)
        lift = np.maximum(0.0, support + spacing - ro) * mix
        lift *= 1.0 - smooth(distance[:, 0], 14.0, 28.0)
        result[np.ix_(visible, axes)] += ray * lift[:, None]
    return result


def _top(w, cfg):
    if cfg["style"] == "sleeves":
        from .designer_wardrobe_details import sleeves

        sleeves(w, cfg)
        return
    body = w.source["body"]
    x, _, z = body.v.T
    span = w.arm_start + (w.hand - 24.0 - w.arm_start) * cfg["reach"] / 100.0
    field = np.minimum.reduce([z - (w.waist - 4.0), w.neck - z, span - np.abs(x)])
    v, f, skin, normals = cut(body, field)
    if cfg["sleeve"] != "straight":
        smooth_mesh, f = igl.upsample(np.c_[v, normals], f)
        v, normals = smooth_mesh[:, :3], smooth_mesh[:, 3:]
        skin = transfer(body, v)
    side = np.abs(v[:, 0])
    arm = smooth(side, w.arm_start - 24.0, min(w.arm_start + 59.0, span - 7.0))
    cuff = np.abs(side - span) < 1.0e-5
    r = np.clip((side - w.arm_start + 20.0) / (span - w.arm_start + 20.0), 0.0, 1.0)
    width = cfg["width"] * (
        1.0 + {"straight": 0.0, "puff": 1.25 * np.sin(r * np.pi) ** 2, "bell": 1.7 * r**2}[cfg["sleeve"]]
    )
    style = cfg["style"]
    ease = 2.0 + cfg["ease"] + {"blouse": 0.0, "knit": 2.0, "coat": 5.0, "corset": 0.0}[style] + w.offset
    v = v.copy()
    v += normals * ease
    v[:, 0] -= normals[:, 0] * arm * ease
    # Sleeves widen about the arm, not about the character centre.
    radial = v[:, 1:] - [0.0 if w.full else 4.0, w.shoulder]
    radial /= np.maximum(1.0, np.linalg.norm(radial, axis=1, keepdims=True))
    v[:, 1:] += radial * (arm * width)[:, None]
    v[:, 2] -= arm * width * 0.46 * r**1.5
    v[:, 2] = np.minimum(v[:, 2], w.neck + arm * width * 2.0)
    # Fabric bridges small body contours instead of vacuum-fitting each one.
    if not w.full:
        levels = np.linspace(w.waist - 6.0, w.shoulder + 29.0, 23)
        front = []
        for level in levels:
            row = v[(np.abs(v[:, 2] - level) < 12) & (np.abs(v[:, 0]) < 80.0)]
            if not len(row):
                row = v[np.abs(v[:, 0]) < 80.0]
                row = row[np.argsort(abs(row[:, 2] - level))[:28]]
            front.append(np.min(row[:, 1] - 0.00185 * row[:, 0] ** 2))
        envelope = np.interp(v[:, 2], levels, gaussian_filter1d(front, 1.1)) + 0.00185 * v[:, 0] ** 2
        strength = (1.0 - smooth(side, 53.0, 96.0)) * smooth(-v[:, 1], 33.0, 66.0)
        v[:, 1] = v[:, 1] + strength * np.minimum(0.0, envelope - v[:, 1] - 0.75)
    if cfg["sections"]:
        angle = np.mod(np.arctan2(v[:, 0], -v[:, 1]), 2 * np.pi)
        t = (w.neck - v[:, 2]) / (w.neck - w.waist)
        body_cut = reshape(v, cfg, t, angle, limit=max(0.0, cfg["ease"] - 1.0))
        v += (body_cut - v) * (1.0 - smooth(side, w.arm_start - 42.0, w.arm_start - 5.0))[:, None]
    if w.offset:
        v = _over_shirt(w, v, arm, cfg["spacing"])
    top = w.add("top", cfg["color"], (v, f), skin=skin)
    _cuffs(w, cfg, top, v[cuff], span)
    if (
        style != "corset"
        or any(cfg[k] for k in ("length", "front", "back", "scallop", "ruffle"))
        or cfg["edging"] != "plain"
    ):
        _lower(w, cfg, top)
    collar = {"coat": 11.0, "knit": 14.0, "blouse": 6.0, "corset": 11.0}[style]
    if w.full:
        fit = _wrap([body, top], phase(64), w.neck - 8.0, w.neck - 0.1, limit=94.0)
        rings = [fit(w.neck + z, pad) for z, pad in ((-8.0, 1.5), (-4.0, 1.8), (0.0, 2.5), (collar, 1.0))]
    else:
        # A shallow imported neck shares its lower ring with both shoulders.
        # Start from the higher neck radius so the collar stays narrow.
        fit = _wrap([body], phase(64), w.neck + 7.0, w.neck + 15.0, limit=45.0)
        rings = [
            fit(w.neck + 12.0, ease + pad) + [0.0, 0.0, z - 12.0]
            for z, pad in ((-8.0, 15.0), (-3.0, 9.0), (0.0, 4.0), (collar, 2.0))
        ]
    w.add("wear.top.collar", cfg["trim"], sheet(rings), top)
    if style in ("coat", "blouse"):
        buttons = []
        for x in (-18.0, 18.0) if style == "coat" else (0.0,):
            for z in np.linspace(w.waist + 37.0, w.shoulder - 53.0, 4):
                y = ray_surface([top], x, z, -95.0)
                buttons.append(oval([x, y - 1.0, z], [4.0, 2.6, 4.0], 12, 6))
        w.add("wear.top.buttons", cfg["trim"], combine(*buttons), top, metal=True)


def _lower(w, cfg, top):
    style = cfg["style"]
    # The lower flap passes over, rather than inside, the chosen skirt and waistband.
    layers = [w.source["body"], top] + [p for p in w.support("skirt") if not p.name.endswith(".lining")]
    if w.offset:
        layers += [p for p in w.support("top") if p.name.endswith(".hem")]
    a = phase(112)
    drop = (
        24.0
        + cfg["length"]
        + cfg["front"] * np.maximum(np.cos(a), 0) ** 2
        + cfg["back"] * np.maximum(-np.cos(a), 0) ** 2
    )
    drop += cfg["scallop"] * (0.5 + 0.5 * np.sin(16 * a))
    fit = _wrap(layers, a, w.waist + 18.0 - drop.max(), w.waist + 19.0)
    rows = []
    for t in np.linspace(0, 1, 19):
        z = w.waist + 18.0 - t * drop
        rows.append(reshape(fit(z, 1.7 + t * (3.0 + 2 * np.cos(12 * a))), cfg, t, a))
    lower = w.add("wear.top.hem", cfg["color"], sheet(rows), top)
    if cfg["ruffle"] or cfg["edging"] != "plain" or cfg["trimWidth"] != 4:
        border(w, "wear.top.hem", lower, cfg, rows)
    else:
        _hem(w, "wear.top.hem", rows[-1], lower, cfg["trim"], 4 if style != "knit" else 11)


def _portrait(w, cfg):
    for key in ("top", "top.collar", "top.piping"):
        if key not in w.parts:
            continue
        p = w.parts[key]
        v = p.v.copy()
        style = cfg["style"]
        y = v[:, 1] - 12
        extra = cfg["ease"] + {"coat": 4.0, "blouse": 0.0, "knit": 2.0}[style]
        radius = np.maximum(1.0, np.hypot(v[:, 0], y))
        v[:, :2] += (extra / radius)[:, None] * np.c_[v[:, 0], y]
        if key == "top.collar":
            if style == "knit":
                v[:, 2] += 8.0 * smooth(v[:, 2], -164.0, -137.0)
            if style == "blouse":
                v[:, 2] -= 10.0 * smooth(v[:, 2], -164.0, -137.0)
            if style == "coat":
                v[:, 2] += 6.0 * np.clip(np.abs(v[:, 0]) / 39, 0, 1) * smooth(v[:, 2], -159.0, -138.0)
        color = (
            cfg["trim"]
            if key == "top.piping" or (key == "top.collar" and style == "blouse")
            else cfg["color"]
        )
        w.add(key, color, (v, p.f), skin=p.skin)
    if cfg["style"] == "coat":
        buttons = [
            oval([x, y, z], [4.0, 3.0, 4.0], 12, 6)
            for x in (-16, 16)
            for y, z in ((-59.0, -188.0), (-76.0, -209.0))
        ]
        w.add("wear.top.buttons", cfg["trim"], combine(*buttons), w.parts["top"], metal=True)


def _legwear(w, cfg, shoe):
    body = w.source["body"]
    # The Sick feet have separate toes and nails. Its fitted stocking already
    # bridges the toes, so use that continuous last for both shoe and hosiery.
    last = body if w.full else w.source["socks"]
    style = cfg["style"]
    if shoe:
        height = {"mary": 94.0, "boot": 189.0, "riding": 355.0, "platform": 91.0}[style]
        if style not in ("mary", "platform"):
            height += cfg["height"]
        lift = (7.5 if style != "riding" else 9.0) - (0.0 if w.full else 1.5)
    else:
        # The original stockings can end at different heights on the two legs.
        high = min(w.knee + 163.0, *(last.v[side * last.v[:, 0] > 0, 2].max() - 48.0 for side in (-1.0, 1.0)))
        height = {"short": 167.0, "knee": w.knee - 11.0, "high": high}[style] + cfg["length"]
        lift = 2.0
    v, f, skin, normals = cut(last, height - last.v[:, 2])
    edge = np.abs(v[:, 2] - height) < 1.0e-5
    v = v + normals * lift
    bottom = last.bounds[0, 2] - 5.0
    if shoe:
        v[:, 2] = np.maximum(bottom, v[:, 2])
    name = "wear.shoes" if shoe else "socks"
    outer = w.add(name, cfg["color"], (v, f), skin=skin, finish=(0.29, 0.19) if style == "platform" else None)
    if not shoe and (cfg["bands"] != "none" or cfg["fastener"] != "none"):
        from .designer_wardrobe_details import hosiery

        hosiery(w, cfg, outer, height)
    stripes, soles, ties = [], [], []
    for side in (-1.0, 1.0):
        foot = v[(v[:, 0] * side > 0) & (v[:, 2] < 84)]
        outline = v[(v[:, 0] * side > 0) & edge]
        hull = outline[ConvexHull(outline[:, :2]).vertices]
        margin = 3.0 if shoe else 1.5
        width = 10.0 if shoe else cfg["stripe"]
        if width:
            stripes.append(sheet([_edge(hull, margin, -1.0), _edge(hull, margin + 1.0, width)]))
        if not shoe:
            continue
        rim = foot[ConvexHull(foot[:, :2]).vertices].copy()
        rim[:, 2] = bottom + 4.0
        # Bevel the sole edge and keep its bottom planar across the rounded toe.
        if style == "platform":
            from .designer_wardrobe_details import platform

            soles.append(platform(rim, cfg["thickness"]))
        else:
            soles.append(
                loft(
                    [
                        _edge(rim, pad, h)
                        for pad, h in (
                            (0.4, cfg["thickness"]),
                            (2.6, cfg["thickness"] - 2.5),
                            (2.6, -4.0),
                            (1.4, -7.0),
                        )
                    ]
                )
            )
        x = 0.5 * (foot[:, 0].min() + foot[:, 0].max())
        if style == "platform":
            continue
        if style == "mary":
            y = ray_surface([outer], x, 85.0, -46.0)
            ties.append(oval([x, y - 1.0, 85.0], [21.0, 6.0, 6.0], 20, 8))
        else:
            ties.append(oval([x + side * 26, 12.0, 111.0], [4.0, 10.0, 11.0], 16, 8))
    if stripes:
        w.add(name + ".trim" if shoe else "wear.socks.trim", cfg["trim"], combine(*stripes), outer)
    if shoe:
        w.add(
            "wear.shoes.sole",
            cfg["sole"],
            combine(*soles),
            outer,
            finish=(0.12, 0.34) if style == "platform" else None,
        )
        if style == "platform":
            from .designer_wardrobe_details import footwear

            footwear(w, cfg, outer)
        else:
            w.add("wear.shoes.clasp", cfg["trim"], combine(*ties), outer, metal=True)


def _belt(w, cfg):
    center = w.waist - 8.0 + cfg["z"]
    half = cfg["height"] / 2
    a = phase(112)
    layers = (
        w.support("skirt")
        + [w.parts["body"]]
        + [
            p
            for p in w.support("top")
            if p.name == "top" or p.name.endswith((".hem", ".hem.trim")) or p.name.count(".") == 2
        ]
    )
    fit = _wrap(layers, a, center - half, center + half)
    rows = [fit(z, 2.1) for z in np.linspace(center - half, center + half, 11)]
    rows = [_edge(rows[0], -2.0, -0.4), *rows, _edge(rows[-1], -2.0, 0.4)]
    belt = w.add("wear.belt", cfg["color"], sheet(rows), w.source["body"])
    if cfg["style"] == "buckle":
        y = rows[6][0, 1] - 2.0
        path = np.c_[18 * np.sin(a), 0 * a + y, center + half * 0.76 * np.cos(a)]
        w.add("wear.belt.buckle", cfg["trim"], tube(np.vstack((path, path[:1])), 2.8, 8), belt, metal=True)
    elif cfg["style"] == "chain":
        from .designer_wardrobe_details import chain

        chain(w, cfg, belt, center, half)
    else:
        _hem(w, "wear.belt", rows[0], belt, cfg["trim"], 3.0)


def _cape(w, cfg):
    if cfg["style"] == "mantilla":
        from .designer_wardrobe_details import mantilla

        mantilla(w, cfg)
        return
    sick = w.with_body
    start = np.deg2rad(cfg["opening"] * 0.5)
    a = np.linspace(start, 2 * np.pi - start, 112)
    x, y = np.sin(a), -np.cos(a)
    width = (173 if sick else 155) * cfg["width"] / 100
    z0, cy, collar = (w.neck + 9.0, -3.0, 36.0) if sick else (-131.0, 11.0, 45.0)
    if w.full:
        z0, cy, collar = w.neck + 9.0, 9.0, 49.0
        width *= 1.26
    long = cfg["front"] + (cfg["length"] - cfg["front"]) * (0.5 + 0.5 * y)
    wave = 0.5 + 0.5 * np.sin(24 * a)
    rows = []
    for t in np.linspace(0.0, 1.0, 23):
        r = t**0.78
        rx, ry = collar + (width - collar) * r, collar + ((123.0 if sick else 98.0) - collar) * r
        hem = t**3 * ((9 + cfg.get("scallop", 0)) * wave if cfg["style"] == "lace" else 0.0)
        if sick:
            # Lift both side panels over the outstretched arms. Only the front
            # and back panels drop below shoulder height.
            lower = smooth(np.abs(y), 0.37, 0.88)
            drop = 18 * t + lower * (long - 18.0) * t**2.75
            if cfg["style"] == "sailor":
                drop += 22 * t**2 * lower * np.maximum(-y, 0.0)
        else:
            drop = (long * (1 - 0.29 * np.abs(x))) * t**1.9
        row = np.c_[
            x * (rx + hem + w.offset),
            cy + y * (ry + hem + w.offset) - 12 * t * int(sick and not w.full),
            z0 - drop - hem * 0.4 + w.offset,
        ]
        rows.append(reshape(row, cfg, t, a, center=(0, cy)))
    rows = np.asarray(rows)
    if sick:
        # The shoulders of a puff sleeve can sit above the neckline. Drape the
        # cape over this local crest without raising the front under the chin.
        shirt = w.parts["top"].v
        _, near = cKDTree(shirt[:, :2]).query(rows[:, :, :2], k=9)
        clearance = shirt[near, 2].max(-1) + 3.0 - rows[:, :, 2]
        crest = smooth(np.abs(rows[:, :, 0]), collar, collar + 37.0) * smooth(np.abs(x), 0.54, 0.84)
        lift = gaussian_filter1d(np.maximum(clearance, 0.0) * crest, 1.6, axis=1)
        rows[:, :, 2] += gaussian_filter1d(lift, 0.9, axis=0)
    surface = w.add(
        "wear.cape",
        cfg["color"],
        sheet(rows, False),
        w.parts["top"],
        tint=[0.97 + 0.03 * np.cos(18 * a) * t for t in np.linspace(0.0, 1.0, len(rows))],
    )
    if cfg.get("ruffle") or cfg.get("edging", "plain") != "plain" or cfg.get("trimWidth", 4) != 4:
        border(w, "wear.cape", surface, cfg, rows, closed=False)
        return
    trim = [tube(rows[-1], 2.5), tube(rows[:, 0], 2.0), tube(rows[:, -1], 2.0)]
    if cfg["style"] == "sailor":
        trim.extend([tube(rows[-3], 1.6), tube(rows[-4], 0.95)])
    w.add("wear.cape.edge", cfg["trim"], combine(*trim), surface)


def dress(w, refit=None):
    cfg = w.config
    if not w.with_body and ("brooch" in cfg or "bow" in cfg or "top" in cfg):
        for n in ("top.gem", "top.clasp"):
            w.parts.pop(n, None)

    def layered(slot, build):
        offset = 0.0
        if slot in cfg:
            w.select(slot, cfg[slot])
            build(w, cfg[slot])
        if slot == "top" and refit:
            w.select(slot, refit)
            _lower(w, refit, w.parts["top"])
        for item in cfg.get("layers", []):
            if item["slot"] != slot:
                continue
            offset += item["spacing"]
            w.select(slot, item, offset)
            build(w, item)
        w.select()

    w.layer = 1
    if "socks" in cfg:
        _legwear(w, cfg["socks"], False)
    layered("skirt", _skirt)
    w.layer = 2
    layered("top", _top if w.with_body else _portrait)
    if "shoes" in cfg:
        _legwear(w, cfg["shoes"], True)
    w.layer = 3
    if "belt" in cfg:
        _belt(w, cfg["belt"])
    w.layer = 4
    layered("cape", _cape)
