"""Local-space meshes for jewellery and bows, before garment or body attachment."""

import numpy as np

from .designer_wardrobe_geometry import combine, oval, phase, sheet, smooth, tube
from .geometry import loft


def ring(center, r, t=1.5):
    a = np.linspace(0, 2 * np.pi, 29)
    return tube(center + np.c_[r * np.sin(a), a * 0, r * np.cos(a)], t, 8)


def ornament(style):
    if style == "pendant":
        moon = ornament("moon")[0]
        trim = [tube([[3.0, 0.0, -8.0], [3.0, -2.0, -29.0], [3.0, -1.0, -69.0]], 0.85, 7)]
        for k in range(3):
            z = -22.0 - k * 19.0
            trim.append(_facet(5 if k < 2 else 4, 5.0, 6.8, 0.43, [3.0, -2.0, z]))
            trim.append(oval([3.0, -2.0, z + 7.0], [1.7] * 3, 10, 5))
        return moon, combine(*trim)
    if style == "ruby":
        frame = [
            _facet(12, 16.0, 17.0, 0.63),
            ring(np.array([0.0, -5.0, 0.0]), 10.1, 1.85),
            tube([[0.0, 0.0, -13.0], [0.0, -4.0, -45.0]], 0.9, 7),
        ]
        for z in (-24.0, -37.0):
            frame.append(tube([[-4.0, -3.0, z], [4.0, -3.0, z]], 1.1, 7))
        return oval([0.0, -5.0, 0.0], [8.8, 5.4, 10.2]), combine(*frame)
    if style == "moon":
        t = np.linspace(0.0, 1.0, 38)
        a = np.pi * (0.305 + 1.43 * t)
        path = np.c_[12 * np.cos(a) + 3.0, -t * 0.0, 12 * np.sin(a)]
        return tube(path, 0.22 + 4.2 * np.sin(np.pi * t), 14), _facet(5, 5.0, 5.0, 0.45, [7.0, -2.0, 1.0])
    if style == "flower":
        petals = []
        for a in phase(7):
            points, f = oval([0.0, 0.0, 7.5], [4.3, 2.8, 7.6], 14, 8)
            s, c = np.sin(a), np.cos(a)
            petals.append((points @ np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]]), f))
        return combine(*petals), oval([0.0, -3.0, 0.0], [5.4, 3.1, 5.4], 16, 8)
    if style == "gem":
        return _facet(4, 8.0, 11.0, 1.0, [0.0, -2.4, 0.0]), _facet(4, 11.0, 15.0, 1.0)
    return _facet(5, 14.0, 14.0, 0.48), _facet(5, 7.0, 7.0, 0.55, [0.0, -3.5, 0.0])


def _facet(sides, width, height, inset, offset=(0.0, 0.0, 0.0)):
    a = phase(sides if inset == 1 else sides * 2)
    r = np.where(np.arange(len(a)) % 2, inset, 1.0)
    rows = [
        np.c_[r * np.sin(a) * width * k, a * 0 + y, r * np.cos(a) * height * k]
        for k, y in ((0.76, -3.0), (1.0, -1.0), (1.0, 1.0), (0.79, 2.6))
    ]
    v, f = loft(rows)
    return v + offset, f


def bow(style, length):
    wings = []
    for side in (-1.0, 1.0):
        a = phase(28)
        for layer in range(2 if style == "folded" else 1):
            rows = []
            for t in np.linspace(0.0, 1.0, 11):
                width = (6.0 + 13.0 * t) * (1.0 - 0.2 * smooth(t, 0.78, 1.0))
                puff = 3.2 + 3.2 * np.sin(t * np.pi) + 1.4 * np.cos(4 * a)
                rows.append(
                    np.c_[
                        side * (4.0 + 35.0 * t + 2.0 * np.cos(2 * a) * t),
                        puff * np.cos(a) + layer * 7.0,
                        5.0 * t + width * np.sin(a) - layer * 11.0 * t,
                    ]
                )
            wings.append(loft(rows))
        if style == "ribbon":
            rows = []
            across = np.linspace(-1.0, 1.0, 10)
            for t in np.linspace(0.0, 1.0, 16):
                x = side * (3.0 + 17 * t + 5 * np.sin(t * 4.0) + across * (6.0 + 4.0 * t))
                y = 3.0 - 8.0 * np.sin(t * np.pi * 0.86) + 2.0 * np.cos(across * np.pi)
                z = -length * t + 7.0 * t**8 * (1.0 - np.abs(across))
                rows.append(np.c_[x, y, z])
            wings.append(sheet(rows, False))
    return combine(*wings), oval([0.0, -3.0, 0.0], [9.0, 7.0, 9.0], 18, 10)
