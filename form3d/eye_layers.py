"""Construct the layered geometry and color of an eye."""

from dataclasses import replace

import numpy as np
from scipy.interpolate import PchipInterpolator

from .validation import positive, require, vec


def recipes(scene, owner):
    return {
        k: p.origin["_eye_detail"]
        for k, p in scene.items()
        if (p.origin or {}).get("parent") == owner and "_eye_detail" in p.origin
    }


def profile(spec, u):
    values = spec.get("profile")
    if values is None:
        return np.ones_like(u)
    require(isinstance(values, list) and 2 <= len(values) <= 33, "profile 需要 2 到 33 档厚度倍率")
    weights = vec(values, len(values))
    require(np.all(weights > 0), "厚度必须大于零")
    return PchipInterpolator(np.linspace(-1, 1, len(values)), weights)(u)


def disc(kind, spec, side, u, arch, radius, base, gaze):
    """Return the horizontal coordinates, centre line and vertical radii."""
    rx = positive(spec.get("width_mm", 2 * base), "width_mm") / 2
    ry = positive(spec.get("height_mm", 2 * base), "height_mm") / 2
    x, z = gaze
    if kind == "pupil":
        x -= side * 2 * radius * vec([spec.get("inward_pct", 0)], 1)[0] / 100
        z -= vec([spec.get("drop_mm", 0)], 1)[0]
        # Check the complete ellipse, not just the four axial extremes.
        a = np.linspace(0, 2 * np.pi, 257)
        distance = np.hypot(x - gaze[0] + rx * np.cos(a), z - gaze[1] + ry * np.sin(a))
        require(distance.max() <= radius, "黑瞳超出虹膜，请缩小或减少偏移")
    elif kind == "glint":
        dx, dz = vec(spec.get("offset_mm", [-0.31 * radius, 0.43 * radius]), 2)
        x += dx
        z += dz
        z = z + vec([spec.get("lean_mm", 0)], 1)[0] * u
        ry = ry * profile(spec, u)
    return x + rx * u, z, ry * arch


def iris_color(now, tones):
    """Use native linear vertex colors. Do not overwrite an existing paint layer."""
    require(isinstance(tones, list) and len(tones) >= 2, "tones 从上到下给出至少两档 #RRGGBB")
    require(
        all(isinstance(t, str) and t.startswith("#") and len(t) == 7 for t in tones), "请使用 #RRGGBB 颜色"
    )
    colors = np.asarray([list(bytes.fromhex(t[1:])) for t in tones], float)
    require(colors.shape == (len(tones), 3), "无效的虹膜颜色")
    require(
        now.texture is None and (now.art is None or "_eye_detail" in now.origin),
        "虹膜已有贴图或顶点绘制，不覆盖原有通道",
    )
    rows, cols = now.origin["rows"], now.origin["columns"]
    # Rows run from the bottom rim to the top rim. Follow the rim, not the screen.
    curve = PchipInterpolator(np.linspace(0, 1, len(colors)), (colors / 255) ** 2.2, axis=0)
    y, x = np.mgrid[0:rows, 0:cols]
    t = 1 - y / (rows - 1)
    arc = (0.5 - x / (cols - 1)) ** 2
    rgb = curve(np.clip(t + 0.42 * arc * np.sin(np.pi * t), 0, 1))
    art = np.ones((rows * cols, 6), np.float32)
    art[:, :2] = 0 if now.art is None else now.art[:, :2]
    art[:, 2:5] = rgb.reshape(-1, 3)
    return replace(now, art=art, color="#ffffff", origin=dict(now.origin, _color_only=not now.has_uv))
