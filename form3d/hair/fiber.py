"""Procedural root-to-tip colour maps shared by the viewport and glTF."""

from dataclasses import replace
from io import BytesIO

import numpy as np
from PIL import Image
from scipy.interpolate import CubicSpline

from ..eye import rgb
from ..validation import fields, require, vec
from .geometry import ease, length


def colors(color, spec, t, u, center, borders):
    fields(spec, "base ends shine band_mm crown_band_mm fade_mm strength seed")
    base = np.array(rgb(spec.get("base", color)))
    ends = np.array(rgb(spec.get("ends", spec.get("base", color))))
    shine = np.array(rgb(spec.get("shine", "#c3accf")))
    strength = spec.get("strength", 0.42)
    seed = spec.get("seed", 0)
    require(
        0 <= strength <= 1 and type(seed) is int and seed >= 0, "高光强度应在 0 至 1 之间，种子为非负整数"
    )
    rng = np.random.default_rng(seed)
    width = np.max(length(np.diff(center, axis=1)).sum(1))
    w = int(np.clip(width * 5, 48, 384))
    h = int(np.clip(length(np.diff(center.mean(1), axis=0)).sum() * 2, 128, 768))

    # Extend edge texels beyond the UV inset, including at the single-vertex tips.
    def samples(size):
        return np.clip(((np.arange(size) + 0.5) / size - 0.006) / 0.988, 0.0, 1.0)

    x, y = samples(w)[None, :], samples(h)[:, None]
    z = CubicSpline(t, CubicSpline(u, center[:, :, 2], axis=1)(x[0]))(y[:, 0])
    phase = rng.uniform(0.0, 6.28)
    warp = x + 0.012 * np.sin(9 * x + 3 * y + phase) + 0.009 * np.sin(14 * x - 5 * y + phase)

    def noise(freq, coord):
        knots = np.linspace(-0.1, 1.1, max(int(freq * 1.2), 5))
        return np.interp(coord, knots, rng.uniform(-1.0, 1.0, len(knots)))

    coarse = noise(w / 13, warp)
    fine = noise(w * 0.65, warp + 0.002 * np.sin(43 * x - 9 * y))
    grain = 0.105 * coarse + 0.078 * fine + 0.042 * np.sin(31 * warp + phase)
    uv = np.interp(x, borders, np.arange(len(borders))) % 1.0
    arc = (2 * x - 1) ** 2
    lobes = (2 * uv - 1) ** 2
    valley = np.exp(-11 * (1 - lobes))
    shade = (1.075 - 0.21 * arc + grain) * (1 - ease(y / 0.67) * (0.18 * valley + 0.09 * lobes))
    shade *= 0.81 + 0.19 * ease(y / 0.21)
    if "fade_mm" in spec:
        top, bottom = vec(spec["fade_mm"], 2)
        require(top != bottom, "渐变高度不能重合")
        mix = ease((z - top) / (bottom - top))
    else:
        mix = ease((y - 0.45) / 0.55)
    c = (base + (ends - base) * mix[..., None]) * shade[..., None]
    # A wide broken highlight follows the whole head. Smaller glints and
    # the light/dark striations stay attached to each rail through a twist.
    if "band_mm" in spec:
        at, size = vec(spec["band_mm"], 2)
        require(size > 0, "高光半宽必须为正")
        distance = (z - at) / size
    else:
        distance = (0.39 - y) / 0.065
    d = distance - 1.32 * arc - 0.36 * coarse - 0.18 * fine - 0.12 * np.sin(33 * warp + phase)
    light = (0.61 + 0.34 * coarse + 0.18 * fine + 0.16 * np.sin(27 * warp + phase)) * (1 - 0.78 * arc)
    gleam = 0.14 * np.exp(-0.22 * d * d) + 0.86 * np.exp(-(abs(d * 1.14) ** 5))
    amount = strength * (gleam * np.clip(light, 0, 1) + 0.05 * np.exp(-(((d - 4) / 0.95) ** 2)))
    if "crown_band_mm" in spec:
        # A much softer highlight rolls over the roots. Keep its streaks
        # continuous with the main band instead of painting a second stripe.
        crest, spread = vec(spec["crown_band_mm"], 2)
        require(spread > 0, "发根反光半宽必须为正")
        roll = (z - crest) / spread + 1.5 * arc - 0.45 * coarse
        fibers = noise(w * 0.32, warp + 0.001 * np.sin(29 * y))
        hairline = np.maximum(fibers, 0) ** 5
        c *= (1 + 0.11 * fibers - 0.07 * arc)[..., None]
        amount *= 0.87 + 0.19 * coarse + 0.32 * hairline
        amount += strength * (
            0.29 * np.exp(-(roll**2)) * np.maximum(light, 0) * ease(y / 0.18)
            + 0.095 * hairline * (0.35 + 0.65 * np.sin(np.pi * y))
        )
        amount = np.clip(amount, 0, 1)
    c += (shine - c) * amount[..., None]
    return np.clip(c * 255 + 0.5, 0, 255).astype("u1")


def bake(part, pixels):
    data = BytesIO()
    Image.fromarray(pixels).save(data, "PNG", compress_level=2)
    return replace(
        part,
        color="#ffffff",
        texture=np.frombuffer(data.getvalue(), "u1"),
        origin=dict(part.origin, _baked=True, _rough=0.86, _color=[1.0, 1.0, 1.0, 1.0]),
    )


def finish(part, spec, t, u, center, borders):
    return bake(part, colors(part.color, spec, t, u, center, borders))
