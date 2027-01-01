"""Author hair with shared parting roots, measured contours and explicit 3D turns."""

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter1d

from ..parting import read, arch_depth
from ..geometry import basis
from ..validation import require
from ..fitting.reference import load, extract
from .geometry import arc, length, unit, ease
from .wall import transport


class Ink:
    """Match only specifically identified border pairs and tips, never arbitrary hidden pixels."""

    def __init__(self, references, origin):
        self.views = {}
        for key, ref in references.items():
            if ref.get("usage", "fit") != "fit":
                continue
            cam = ref["camera"]
            pitch = cam["width_mm"] / cam["size"][0]
            points = np.argwhere(extract(load(ref, cam["size"]), "ink"))[:, ::-1]
            axes = basis(cam["view"])[:2] * [[1], [-1]]
            offset = np.array(cam["size"]) / 2 - 0.5 + (origin - np.array(cam["center_mm"])) @ axes.T / pitch
            self.views[key] = (cKDTree(points), axes, pitch, offset, np.array(ref.get("crop", [0, 0])[:2]))

    def adjust(self, stations, marks):
        # Each mark in the original drawing is one tip or an ordered pair of
        # edges. Orthographic observations share Z; depth stays free in one view.
        for i, views in marks.items():
            axes, targets = [], []
            for key, pixels in views.items():
                tree, view, pitch, offset, crop = self.views[key]
                xy = np.reshape(pixels, (-1, 2)) - crop
                distance, ids = tree.query(xy)
                require(len(ids) in (1, 2) and max(distance) <= 13, f"{key} 标记偏离线稿，请核对 {pixels}")
                target = (tree.data[ids] - offset) * pitch
                if len(ids) == 2:
                    # The distance between the visible borders bounds the
                    # physical width from below, even for a foreshortened lock.
                    span = length(target[1] - target[0])
                    stations[i, 3] = np.clip(span, stations[i, 3] * 0.84, stations[i, 3] * 1.21)
                axes.extend(view)
                targets.extend(target.mean(0))
            a = np.array(axes)
            delta = np.linalg.lstsq(a, targets - a @ stations[i, :3], rcond=None)[0]
            stations[i, :3] += delta * min(1, 12 / max(length(delta), 1e-6))


def meridian(roots, flow, designs):
    """Use the same fore/rear fans, root shares and arch controls as parted."""
    rows = []
    for key, d in designs.items():
        if d["region"] == "lining":
            continue
        shape = np.array(d["path"], float)
        widths = np.interp([0.3, 0.55, 0.74], arc(shape[:, :3]), shape[:, 3]) * 0.5
        tail = shape[-3:, :4].copy()
        tail[:-1, 3] *= 0.5
        tail[-1, 3] = 0.0
        rows.append([key, d["region"], d["yaw"], d.get("layer", 0), widths, tail])
    locks, _ = read(dict(roots=roots, flow=flow, sections=rows))
    return {a.name: a for a in locks if a.side == 1}


def rails(stations, normal, count=16):
    # A rotation-minimizing frame follows the hook, with a gradual roll toward
    # the scalp normal on the main body. No forced roll around an upturned tip.
    s = arc(stations[:, :3])
    curve = CubicSpline(s, stations[:, :3], bc_type="natural")
    t = np.linspace(0, 1, 65)
    c, tangent = curve(t), unit(curve(t, 1))
    w, d = PchipInterpolator(s, stations[:, 3:5])(t).T
    radial = (c - [0, -12, 0]) * [1.2, 0.95, 1.35]
    radial[:, 2] = np.maximum(0, radial[:, 2])
    radial = unit(gaussian_filter1d(radial, 2.4, axis=0))
    if normal is not None:
        radial = unit(
            radial * (1 - ease((t - 0.31) / 0.43))[:, None]
            + np.asarray(normal) * ease((t - 0.31) / 0.43)[:, None]
        )
    target = unit(np.cross(radial, tangent))
    base = transport(tangent, target[0])
    up = np.cross(tangent, base)
    angles = np.unwrap(np.arctan2((up * target).sum(1), (base * target).sum(1)))
    angles = gaussian_filter1d(angles, 2.4)
    angles[53:] = angles[52]
    angles = gaussian_filter1d(angles, 1.6)
    across = base * np.cos(angles[:, None]) + up * np.sin(angles[:, None])
    n = np.cross(tangent, across)
    # Bound the inward edge in a tight turn. The outer arc stays full.
    k = np.gradient(tangent, axis=0) / length(np.gradient(c, axis=0))[:, None]
    kw, kd = (across * k).sum(1), (n * k).sum(1)
    d = np.minimum(d, 0.94 / np.maximum(abs(kd), 1e-5))
    u = np.linspace(-1, 1, count)[None, :]
    scale = np.minimum(w[:, None] * 0.5, 0.65 / np.maximum(kw[:, None] * u, 1e-6))
    scale = gaussian_filter1d(scale, 0.85, axis=0)
    # Bow the width slightly around the skull, leaving a smooth central ridge.
    x = u * scale
    points = c[:, None] + across[:, None] * x[..., None] - n[:, None] * (x**2 / 305)[..., None]
    return points.transpose(1, 0, 2), d


def compile_walls(designs, roots, flow, origin, ink):
    locks = meridian(roots, flow, designs)
    for key, d in designs.items():
        stations = np.array(d["path"], float)
        require(stations.shape[1] == 5 and np.all(stations[:, 3:] > 0), f"{key} 需要 XYZ、宽度和厚度")
        if key in locks:
            a = locks[key]
            start = a.root * [1.0, 1.18, 1.02] + [0, -8, 0]
            stations = np.vstack([np.r_[start, max(2, 2.1 * a.half), 2.6], stations])
            if d.get("arch"):
                m = d["arch"]
                p = arc(stations[: m + 1, :3])
                stations[: m + 1, 1] = arch_depth(start[1], stations[m, 1], *a.arch, p)
        ink.adjust(stations, d.get("marks", {}))
        grid, depth = rails(stations, d.get("normal"))
        for sign, label in ((1, "L"), (-1, "R")):
            mirror = np.array([sign, 1, 1])
            controls = grid.copy()
            # A depth offset orders crossing locks, vanishing at their shared root.
            if "cross" in d:
                controls[:, :, 1] += sign * d["cross"] * ease(np.linspace(-0.7, 1.2, grid.shape[1]))
            row = dict(
                kind="hair_wall",
                id=key + "." + label,
                guides_mm=(controls * mirror + origin).round(4).tolist(),
                depth_mm=depth.round(4).tolist(),
                columns=16,
                steps=88,
                split=d.get("split", 0.83),
                groove=0.1,
            )
            if "tips" in d:
                row["tips"] = [
                    {
                        k: (np.array(v) * mirror).tolist() if k in ("offset_mm", "bend_mm") else v
                        for k, v in tip.items()
                    }
                    for tip in d["tips"]
                ]
            yield row
