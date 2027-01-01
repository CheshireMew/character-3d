"""Directional illustration layers and continuous lighting for editable hair."""
from dataclasses import replace
from functools import lru_cache

import numpy as np

from .hair.fiber import bake
from .hair.geometry import ease, length, unit


def rgb(value):
    return np.array(list(bytes.fromhex(value[1:])), dtype=np.float32)


def texture_key(row, g, path, rings):
    # Translation along a strand changes where it crosses the common light band.
    # Leave the remaining settings out of the key so a change of relief reuses paint.
    return (row.get("color", g["color"]), row.get("tipColor", g["tipColor"]), g["shadeColor"],
            g["dyeStart"], g["sheenColor"], g["sheen"], g["shineHeight"], g["shineWidth"],
            g["broken"], g["ink"], g["grain"], g["shade"], row["highlightColor"], row["highlight"],
            round(row["width"] * g["width"] / 100., 2), row["split"], row["division"], row["kind"],
            tuple(path.round(2).ravel()), tuple(rings[:, [rings.shape[1] // 2, 0]].round(2).ravel()))


@lru_cache(maxsize=192)
def layers(root, tip, shadow, dye, shine, power, level, spread, broken, ink, grain, shade, streak,
           amount, width, split, division, kind, coords, borders):
    """A root-to-tip UV chart. Fixed strokes follow the flow even after skinning."""
    p = np.reshape(coords, (-1, 3))
    s = np.r_[0., np.cumsum(length(np.diff(p, axis=0)))]
    w = int(np.clip(np.ceil(width * 4.5), 36, 192))
    h = int(np.clip(np.ceil(s[-1] * 1.6), 120, 512))
    x = np.clip((np.arange(w, dtype=np.float32)[None, :] - 1.5) / (w - 4), 0, 1)
    t = np.clip((np.arange(h, dtype=np.float32)[:, None] - 1.5) / (h - 4), 0, 1)
    seed = int(np.abs(np.round(p[-1] * [191., 7., 1109.]).sum()))
    rng = np.random.default_rng(seed)
    phase = rng.uniform(-np.pi, np.pi)
    # Scalar stroke fields. No displacement or oscillation of the guide itself.
    warp = x + (.05 * np.sin(phase + 4 * t) + .04 * (2 * x - 1) * t) * x * (1 - x) * 3.

    def marks(count, coord=warp):
        f = np.clip(coord * count, 0, count - .001)
        i = f.astype(np.int32)
        knots = rng.uniform(-1., 1., count + 1).astype("f")
        return knots[i] + (knots[i + 1] - knots[i]) * (f - i)

    coarse = marks(max(3, int(width * .19)))
    fine = marks(max(12, int(width * 1.34)))
    thread = marks(int(w * .76), warp + .0035 * np.sin(9 * t + phase))
    dye_start = dye * .01 + .039 * coarse + .015 * fine
    mix = ease((t - dye_start) / np.maximum(.05, 1. - dye_start))
    mix = mix * (.95 + .05 * coarse)
    color = rgb(root) + (rgb(tip) - rgb(root)) * mix[..., None]
    # Thin asymmetric, tapered internal ink lines. Use few marks on small wisps.
    grain *= .01
    ink *= .01
    shade *= .01
    broken *= .01
    edge = np.minimum(x, 1 - x)
    shadow_width = .105 + .055 * np.sin(t * 6.2 + phase)
    valley = ease((shadow_width - x) / .026) * ease((t + .04) / .23)
    valley += .6 * ease((x - .86 - shadow_width * .28) / .04)
    groove = np.zeros_like(warp)
    for j in range(min(4, int(width / 7.))):
        u = (j + rng.uniform(.3, .85)) / int(width / 7.)
        begin = rng.uniform(.02, .64)
        fall = np.maximum(0., 1 - ((t - begin) / rng.uniform(.18, .54)) ** 2)
        track = np.abs(warp - u - .058 * (t - begin) * rng.uniform(-1, 1))
        groove += np.exp(-np.square(track / (.009 + .004 * fall))) * fall
    if split:
        # A hairline before the fork and two independent edge accents after the cut.
        groove += np.exp(-((x - division * .01) / .014) ** 2) * ease((t - split * .01 + .19) / .19)
    band = .5 + .5 * np.sin(t * 3.5 + phase)
    value = 1.08 + grain * (.185 * coarse + .13 * fine + .061 * thread)
    value -= (.11 + .26 * shade) * valley
    value -= .41 * ink * groove + .72 * ink * np.exp(-edge * 61.)
    value -= .18 * shade * (1 - ease(t / .29))
    color *= value[..., None]
    # Paint cooler occluded facets, preserving the underlying dyed tips.
    facet_edge = .70 + .15 * np.sin(phase + t * 4.6) + .027 * fine
    side = ease((warp - facet_edge) / .017) * (.4 + .6 * t)
    mask = np.clip(.48 * valley + .28 * groove + .60 * side, 0, 1) * shade
    color += (rgb(shadow) * .59 - color) * mask[..., None]
    if amount:
        ribbon = np.exp(-((warp - .63) / .104) ** 2) * ease(t / .16)
        color += (rgb(streak) - color) * (ribbon * amount * .01)[..., None]

    # Sample a continuous, periodic highlight mask on the actual borders. Adjacent
    # panels see the same broad facets, with only fine marks in their own UVs.
    rails = np.reshape(borders, (-1, 2, 3))
    fields = []
    for a, b in rails.transpose(2, 1, 0):
        left = np.interp(t, s / s[-1], a).astype('f')
        right = np.interp(t, s / s[-1], b).astype('f')
        fields.append(left + (right - left) * x)
    X, Y, Z = fields
    az = np.arctan2(X, -Y) / (2 * np.pi) + .5
    # Fixed brush pattern in head space. The two ends meet at the rear seam.
    def brush(n, seed, offset=0.):
        knots = np.random.default_rng(seed).uniform(-1, 1, n).astype('f')
        v = (az + offset) * n
        i = np.floor(v).astype(np.int32)
        return knots[i % n] + (knots[(i + 1) % n] - knots[i % n]) * (v - i)

    wide = brush(19, 37, .019)
    cuts = brush(55, 19, .003)
    height = brush(79, 83)
    crest = level + 5. * np.cos(.016 * X) + 2.5 * np.sin(.026 * Y)
    q = (Z - crest) / spread - broken * (.45 * wide + .31 * height + .065 * fine + .11 * coarse)
    radius = .49 + broken * (.38 * cuts + .18 * height + .18 * coarse)
    fade = .5 + .5 * ease(edge / .09)
    envelope = np.clip(.83 + broken * (.34 * coarse + .20 * fine + .09 * thread +
                                       .48 * wide + .22 * cuts - .05), .04, 1.45)
    spec = .22 * np.exp(-.77 * q ** 2) + .74 * ease((radius - np.abs(q)) / .098)
    spec += .48 * ease((.145 - np.abs(q - 1.05)) / .08) * np.maximum(fine + .21, 0)
    spec += .28 * np.exp(-((q - 2.62) / .46) ** 2) * np.maximum(.73 * coarse + fine, 0)
    spec += grain * .15 * band * np.maximum(coarse + .55 * fine - .33, 0)
    # Keep glitter a minor accent to the broader, controlled highlight.
    spec += grain * .13 * np.maximum(thread, 0) ** 4 * ease(t / .18)
    light = np.clip(spec * envelope * fade * (power * .0028), 0, .9)
    color += (rgb(shine) - color) * light[..., None]
    # A secondary film of long, tapered marks. Its contrast is independent of the
    # specular band so disabling gloss does not erase the line work.
    mark = np.maximum(.0, fine * .67 + .53 * thread - .41) ** 2
    weight = grain * (.045 + .205 * band) * mark * fade
    color += (rgb(shine) - color) * weight[..., None]
    return np.clip(color + .5, 0, 255).astype("u1")


def chart(uv, pixels):
    h, w = pixels.shape[:2]
    size = np.array([w, h])
    return np.c_[(2 + uv * (size - 4)) / size, np.ones((len(uv), 4))]


def paint(part, uv, row, group, path, rings):
    pixels = layers(*texture_key(row, group, path, rings))
    return bake(replace(part, art=chart(uv, pixels)), pixels)


def foundation(part, rgb_values, shape):
    # Store the underpaint as a proper texture too. Duplicate UVs only at the seam.
    rows, cols = shape
    image = np.clip(255 * np.maximum(rgb_values, 0.) ** (1 / 2.2), 0, 255).astype("u1")
    image = np.concatenate((image, image[:, :1]), axis=1)
    uv = part.art[:, :2].copy()
    uv[:, 1] = uv[:, 1] * (rows - 1.) / rows + .5 / rows
    uv[:, 0] = (uv[:, 0] * cols + .5) / (cols + 1.)
    corners = uv[part.f]
    x = corners[:, :, 0]
    x[(np.ptp(x, axis=1) > .5)[:, None] & (x < .25)] += cols / (cols + 1.)
    pole = (part.f == len(part.v) - 1).any(1)
    x[pole, 2] = x[pole, :2].mean(1)
    return bake(replace(part, art=np.c_[uv, np.ones((len(uv), 4))], corners=corners), image)


def lighting(part, center, scale, group, path, progress):
    """Transfer broad illumination only, retaining an actual silhouette and local creases."""
    p = (part.v - center) / scale
    geo = part.normals
    # Use the same virtual volume for adjacent panels. Continue as a shoulder-length
    # curtain below the cranium. The proxy is never added to the output mesh.
    dome = p - [0., 5., 8.]
    dome[:, 2] = np.maximum(-30., dome[:, 2])
    proxy = unit(dome / np.array([104., 115., 122.]) ** 2)
    if path is not None:
        track = (path - center) / scale
        s = np.linspace(0., 1., len(track))
        sample = np.array([np.interp(progress, s, v) for v in track.T]).T
        tangent = unit(np.gradient(track, axis=0))
        direction = unit(np.array([np.interp(progress, s, v) for v in tangent.T]).T)
        follow = unit(proxy - direction * (proxy * direction).sum(1)[:, None])
        free = ease((progress - .41) / .51)
        proxy = unit(proxy + (follow - proxy) * free[:, None] * .67)
        if group["region"] == "tail":
            radial = unit(p - sample)
            proxy = unit(.43 * proxy + .57 * radial)
        if group["region"] == "crown" or part.origin["strand_kind"] == "ahoge":
            proxy = unit(.18 * proxy + .82 * geo)
    else:
        free = 0.
    dot = (geo * proxy).sum(1)
    sign = np.where(dot < -.28, -1., 1.)
    # Fade to the true normals at grazing angles on the underside.
    blend = (1. - group["relief"] * .01) * (1 - .26 * free) * ease((np.abs(dot) + .26) / .62)
    normals = unit(geo + (sign[:, None] * proxy - geo) * blend[:, None])
    return replace(part, shading=normals, origin=dict(part.origin, _illustrated=True, _rough=.95))
