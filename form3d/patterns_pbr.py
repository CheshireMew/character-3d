"""Seamless, UV-aligned detail maps. Artistic base images stay separate."""

from functools import lru_cache
from io import BytesIO

import numpy as np
from PIL import Image

from .validation import fields, require

FIELDS = "kind size repeats relief variation"


def recipe(rule):
    fields(rule, FIELDS)
    kind = rule["kind"]
    size = rule.get("size", 512)
    count = rule.get("repeats", [min(32, size // 4)] * 2)
    relief = rule.get("relief", 0.32)
    variation = rule.get("variation", 0.25)
    require(kind in ("weave", "fibers", "brushed"), "纹理需要 weave、fibers 或 brushed")
    require(
        type(size) is int and size in (64, 128, 256, 512, 1024, 2048),
        "纹理尺寸需要 64 到 2048 的二次幂",
    )
    require(
        isinstance(count, list)
        and len(count) == 2
        and all(type(n) is int and 1 <= n <= size // 4 for n in count),
        "纹理每个周期至少需要四个采样点",
    )
    require(0 <= relief <= 2 and 0 <= variation <= 1, "凹凸和明暗变化越界")
    return kind, size, *count, relief, variation


def png(x):
    buf = BytesIO()
    Image.fromarray(np.rint(255 * np.clip(x, 0.0, 1.0)).astype("uint8")).save(
        buf, format="PNG"
    )
    return buf.getvalue()


@lru_cache(maxsize=8)
def generate(kind, size, u, v, relief, variation):
    # Integer frequencies and wrapped central differences preserve both seams.
    axis = (np.arange(size, dtype="f4") + 0.5) * (2 * np.pi / size)
    x = axis[None, :] * u
    y = axis[:, None] * v
    if kind == "weave":
        warp = np.cos(x)
        weft = np.cos(y)
        h = 0.5 + 0.25 * (warp + weft) + 0.12 * warp * weft
    elif kind == "fibers":
        phase = x + 0.4 * np.sin(y) + 0.28 * np.cos(axis[None, :] * 3 + axis[:, None])
        h = 0.5 + 0.35 * np.cos(phase) + 0.15 * np.cos(2 * phase - axis[:, None])
    else:
        # A lengthwise brushed finish with a slower variation along the grain.
        h = (
            0.5
            + 0.32 * np.cos(y + 0.17 * np.sin(x))
            + 0.18 * np.sin(y - axis[:, None] * 3)
        )
    h = np.clip(h, 0.0, 1.0)

    def slope(dim, cycles):
        return (np.roll(h, 1, axis=dim) - np.roll(h, -1, axis=dim)) * (
            relief * size / (2 * np.pi * cycles)
        )

    tangent = np.stack([slope(1, u), slope(0, v), np.ones_like(h)], axis=-1)
    tangent /= np.linalg.norm(tangent, axis=-1, keepdims=True)
    orm = np.stack(
        [1.0 - variation * (1.0 - h) ** 2, 1.0 - variation * h, np.ones_like(h)],
        axis=-1,
    )
    return png(tangent * 0.5 + 0.5), png(orm)


def maps(rule):
    normal, orm = generate(*recipe(rule))
    return {"_normal": normal, "_mr": orm, "_occlusion": orm}
