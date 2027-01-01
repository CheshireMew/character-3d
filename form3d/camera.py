"""Camera transforms shared by rendering and view measurements."""

import numpy as np

from .geometry import basis
from .validation import fields, positive, require, vec


def shared_cameras(frames, spec, views):
    """Frame once, including every revision, before removing any occluder."""
    fields(spec, "size center_mm width_mm")
    require(isinstance(views, list) and 1 <= len(views) <= 36, "需要 1 至 36 个机位")
    bounds = {(i, n): p for i, parts in enumerate(frames) for n, p in parts.items()}
    cams = [Camera(dict(spec, view=v), bounds) for v in views]
    width = float(max(c.half[0] * 2 for c in cams))
    return [Camera(dict(c.as_dict(), width_mm=width), bounds) for c in cams]


class Camera:
    def __init__(self, spec, parts):
        fields(spec, "size view center_mm width_mm")
        w, h = spec.get("size", [960, 720])
        require(all(type(k) is int and 16 <= k <= 8192 for k in (w, h)), "图片边长需在 16 至 8192 之间")
        self.size = (w, h)
        self.view = spec.get("view", "front")
        self.axes = basis(self.view)
        bounds = np.vstack([p.bounds for p in parts.values()])
        low, high = bounds.min(0), bounds.max(0)
        self.center = vec(spec.get("center_mm", (low + high) / 2))
        offset = np.maximum(abs(high - self.center), abs(low - self.center))
        x, y, z = abs(self.axes) @ offset
        width = positive(spec.get("width_mm", float(max(x, y * w / h) * 2.14)), "width_mm")
        self.half = np.array([width / 2, width * h / (2 * w), z + 1.0])

    def as_dict(self):
        return dict(
            size=list(self.size),
            view=self.view,
            center_mm=self.center.tolist(),
            width_mm=float(self.half[0] * 2),
        )

    def probe(self, parts, pixel):
        x, y = pixel
        w, h = self.size
        require(type(x) is int and type(y) is int and 0 <= x < w and 0 <= y < h, "像素越界")
        ndc = np.array([(2 * x + 1) / w - 1, 1 - (2 * y + 1) / h, 1])
        origin = self.center + (ndc * self.half) @ self.axes
        hits = []
        for p in parts.values():
            for hit in p.hits(origin, -self.axes[2]):
                if (p.origin or {}).get("single_sided"):
                    a, b, c = p.v[hit["vertices"]]
                    if np.cross(b - a, c - a) @ self.axes[2] <= 0:
                        continue
                hits.append(hit)
        hits.sort(key=lambda h: h["distance_mm"])
        return dict(camera=self.as_dict(), pixel=pixel, first=hits[0] if hits else None, layers=hits)


def project(cam, xyz):
    return (
        (xyz - cam.center) @ cam.axes[:2].T * [1, -1] * (cam.size[0] / (cam.half[0] * 2))
        + np.array(cam.size) / 2
        - 0.5
    )
