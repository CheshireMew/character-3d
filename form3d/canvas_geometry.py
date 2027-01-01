"""Camera projection, connectivity and mesh cross sections for canvas edits."""

import numpy as np

from .camera import project as project_pixels
from .validation import require, vec


def project(cam, v):
    return project_pixels(cam, v)


def ray(cam, meshes, pixel):
    x, y = vec(pixel, 2)
    w, h = cam.size
    require(0 <= x < w and 0 <= y < h, "点选坐标越界")
    uv = np.array([(2 * x + 1) / w - 1, 1 - (2 * y + 1) / h, 1])
    origin = cam.center + (uv * cam.half) @ cam.axes
    hits = []
    for part in meshes.values():
        rows = list(part.hits(origin, -cam.axes[2]))
        if not rows:
            # A ray on the split plane of an AABB can miss both children.
            # Nudge by a tiny fraction of a pixel, never a neighboring sample.
            shift = (cam.axes[0] + 0.618 * cam.axes[1]) * (2.0e-5 * cam.half[0] / w)
            for sign in (1, -1):
                rows = list(part.hits(origin + sign * shift, -cam.axes[2]))
                if rows:
                    break
        for hit in rows:
            a, b, c = part.v[hit["vertices"]]
            n = np.cross(b - a, c - a)
            normal = n / max(np.linalg.norm(n), 1.0e-15)
            if (part.origin or {}).get("single_sided") and normal @ cam.axes[2] <= 0:
                continue
            hits.append(dict(hit, normal=normal.round(6).tolist()))
    hits.sort(key=lambda h: h["distance_mm"])
    out = []
    for h in hits:
        if not out or h["part"] != out[-1]["part"] or h["distance_mm"] - out[-1]["distance_mm"] > 1.0e-6:
            out.append(h)
    return out


def section(p, axis, at):
    t = p.v[p.f]
    a, b = t, np.roll(t, -1, axis=1)
    m = (a[:, :, axis] > at) != (b[:, :, axis] > at)
    a, b = a[m], b[m]
    v = a + (b - a) * ((at - a[:, axis]) / (b[:, axis] - a[:, axis]))[:, None]
    return v.reshape(-1, 2, 3)


def components(parts, names):
    """Include all panels for a requested host, allowing an individual suffix too."""
    for key in names:
        require(key in parts, "未找到网格 " + key)
    return {
        k: p
        for k, p in parts.items()
        if any(
            k == name or (k.startswith(name + ".panel") and k[len(name) + 6 :].isdigit()) for name in names
        )
    }
