"""Deform a connected ribbon in material coordinates, prior to collision fitting."""

from itertools import pairwise

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

from .designer_axis_types import number, vector
from .validation import require
from .hair.geometry import length, unit


def stations(values, count, name):
    require(
        isinstance(values, list)
        and 2 <= len(values) <= 32
        and all(vector(row, count) for row in values),
        f"{name} 需要 2 到 32 组长度为 {count} 的数值",
    )
    return np.asarray(values, float)


def path_options(spec):
    lift = spec.get("upturn", 0)
    start = spec.get("turnAt", 0.74)
    require(
        number(lift) and -200 <= lift <= 200 and number(start) and 0.1 <= start <= 0.94,
        "upturn 是末端抬升毫米数，turnAt 范围 0.1 到 0.94",
    )
    spline = None
    if "path" in spec:
        v = stations(spec["path"], 3, "path")
        require(abs(v).max() <= 500, "path 偏移过大")
        # Relative handle offsets. The join keeps both position and tangent.
        spline = CubicSpline(
            np.linspace(0, 1, len(v) + 1),
            np.vstack((np.zeros(3), v)),
            bc_type=((1, np.zeros(3)), "natural"),
        )
    if not lift and spline is None:
        return None

    def offset(t):
        d = spline(t) if spline else np.zeros((len(t), 3))
        u = np.maximum(0, (t - start) / (1 - start))
        d[:, 2] += lift * u**2
        return d

    return offset


def rotate(a, b, v):
    # Shortest rotation between tangents keeps the section from corkscrewing.
    k = np.cross(a, b)
    c = (a * b).sum(1)
    require(np.min(c, initial=1) > -0.99999, "中轴反折，请增大转弯半径")
    return v + np.cross(k, v) + np.cross(k, np.cross(k, v)) / (1 + c[:, None])


def along(t, values):
    return CubicSpline(np.linspace(0, 1, len(values)), values, bc_type="natural")(t)


class Course:
    """Free centerline, independently curved tips and a varying transverse profile."""

    def __init__(self, panel, spec):
        self.p = panel
        self.hand = np.array([getattr(panel, "hand", 1), 1, 1])
        self.main = path_options(spec)
        self.children = {
            c.key: path_options(s) for c, s in zip(panel.cuts, spec.get("forks", []))
        }
        self.active = any(self.children.values()) or self.main is not None
        self.spine = self.profile = self.adjust = None
        if "profile" in spec:
            a = stations(spec["profile"], 6, "profile")
            require(
                a[0, 0] == 0
                and a[-1, 0] == 1
                and (np.diff(a[:, 0]) > 0.0001).all()
                and np.min(a[:, 1:4]) >= 0.05
                and np.max(a[:, 1:4]) <= 4
                and max(abs(a[:, 4])) <= 85
                and max(abs(a[:, 5])) <= 2,
                "profile 使用 [进度,左宽倍率,右宽倍率,厚度倍率,倾角,拱高倍率]，覆盖 0 到 1",
            )
            self.profile = PchipInterpolator(a[:, 0], a[:, 1:])
        if "adjust" in spec:
            a = stations(spec["adjust"], 4, "adjust")
            require(
                (a[0] == 0).all()
                and abs(a[:, :3]).max() <= 150
                and abs(a[:, 3]).max() <= 0.8,
                "adjust 首行归零，平移不超过 150 毫米，宽度增量不超过 0.8",
            )
            self.adjust = a
        if "spine" in spec:
            a = stations(spec["spine"], 3, "spine") * self.hand
            ds = length(np.diff(a, axis=0))
            require(
                (ds > 0.05).all() and ds.sum() <= 2500, "spine 相邻点重合或总长过大"
            )
            self.spine = CubicSpline(
                np.r_[0, np.cumsum(ds)] / ds.sum(), a, bc_type="natural"
            )
            self.transport()
        self.refine = self.active or self.spine is not None or self.profile is not None
        self.active = self.refine or self.adjust is not None

    def transport(self):
        t = np.linspace(0, 1, 129)
        d = unit(self.spine(t, 1))
        require((length(d) > 0.9).all(), "spine 存在退化切线")
        n = self.p.z
        if hasattr(self.p, "mantle"):
            n = self.p.mantle.radial(self.spine(t[:1]))[0]
        w = np.cross(d[0], n)
        if length(w) < 0.05:
            w = np.cross(d[0], np.eye(3)[np.argmin(abs(d[0]))])
        widths = [unit(w)]
        for a, b in pairwise(d):
            widths.append(rotate(a[None], b[None], widths[-1][None])[0])
        self.frame = CubicSpline(t, widths)

    def section(self, flat, t):
        p = self.p
        c, w = p.envelope(t)
        a, b = flat[:, 0] - c, flat[:, 1]
        if self.profile is not None:
            left, right, deep, roll, bow = self.profile(t).T
            u = np.clip(2 * a / np.maximum(w, 0.01), -1, 1)
            a = a * np.where(a < 0, left, right)
            b = b * deep + bow * (1 - u * u) * np.minimum(p.thick, w * 0.3)
            co, si = np.cos(np.radians(roll)), np.sin(np.radians(roll))
            a, b = co * a - si * b, si * a + co * b
        if self.adjust is not None:
            delta = along(t, self.adjust)
            a = a * (1 + np.clip(delta[:, 3], -0.8, 0.8))
        if self.spine is None:
            v = p.wrap(np.c_[c + a, b, flat[:, 2]])
        else:
            d = unit(self.spine(t, 1))
            r = unit(self.frame(t))
            n = unit(np.cross(r, d))
            v = self.spine(t) + r * a[:, None] * self.hand[0] + n * b[:, None]
        if self.adjust is not None:
            v += delta[:, :3] * self.hand
        return v

    def center(self, t, cut):
        p = self.p
        if cut:
            a, b, _, y = p.strip(
                t,
                cut.lo if cut.side < 0 else cut.cut,
                cut.cut if cut.side < 0 else cut.hi,
                cut,
            )
            x = (a + b) / 2
        else:
            x, _ = p.envelope(t)
            y = np.zeros_like(t)
            if p.lanes is not None:
                x += p.lane_shift(t, p.centers[p.ids.index(p.name)])
        return self.section(np.c_[x, y, p.surface.top - t * p.drop], t)

    def offset(self, t, cut):
        d = self.main(t) if self.main else np.zeros((len(t), 3))
        if cut and self.children[cut.key]:
            d += self.children[cut.key]((t - cut.at) / (cut.end - cut.at))
        return d * self.hand

    def move(self, v, t, cut=None):
        branch = cut and self.children[cut.key]
        if not self.main and not branch:
            return v
        if not branch:
            cut = None
        a = np.maximum(t - 0.001, cut.at if cut else 0)
        b = np.minimum(t + 0.001, cut.end if cut else 1)
        mid = self.center(t, cut)
        old = self.center(b, cut) - self.center(a, cut)
        new = old + self.offset(b, cut) - self.offset(a, cut)
        # At the inlet the child must inherit exactly the parent transform.
        if branch and self.main:
            start = self.move(v, t)
            blend = np.clip((t - cut.at) / ((cut.end - cut.at) * 0.14), 0, 1)[:, None]
            moved = mid + self.offset(t, cut) + rotate(unit(old), unit(new), v - mid)
            return start + blend**2 * (3 - 2 * blend) * (moved - start)
        return mid + self.offset(t, cut) + rotate(unit(old), unit(new), v - mid)

    def apply(self, flat, t, cut=None, *, support=False):
        if cut and cut.key in getattr(self.p, "returns", {}):
            if self.adjust is None:
                return self.p.branch_surface(flat, t, cut, support=support)
            # Apply the same material-space fit on both sides of the fork.
            delta = along(t, self.adjust)
            adjusted = flat.copy()
            adjusted[:, 0] *= 1 + np.clip(delta[:, 3], -0.8, 0.8)
            return self.p.branch_surface(adjusted, t, cut, support=support) + delta[:, :3] * self.hand
        v = (
            self.move(self.section(flat, t), t, cut)
            if self.active
            else self.p.wrap(flat)
        )
        dome = getattr(self.p, "mantle", None)
        return dome.silhouette.apply(v) if dome and dome.silhouette else v

    def mesh(self, net, t):
        flat = net.vertices
        v = self.apply(flat, t)
        for cut in self.p.cuts:
            if not self.children[cut.key] and cut.key not in getattr(
                self.p, "returns", {}
            ):
                continue
            grid, pole = net.tails[self.p.ids.index(cut.key)]
            ids = np.r_[grid[1:].ravel(), pole]
            u = np.clip(t[ids], cut.at, cut.end)
            v[ids] = self.apply(flat[ids], u, cut, support=True)
        return v
