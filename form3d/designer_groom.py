"""Head-relative charts for continuous side/back sheets and lifted curls."""

from math import lcm
from types import SimpleNamespace

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.spatial import cKDTree

from .designer_axis_flow import FlowPanel, scalar
from .designer_axis_types import vector
from .designer_hair_bends import release_profile, turn_offset
from .designer_hair_cage import faces
from .geometry import basis
from .validation import fields, require
from .hair.forked import ControlNet
from .hair.geometry import length, smoother, unit


class Silhouette:
    """Fit one smooth lateral deformation to the full set of outer guides."""

    def __init__(self, spec, dome):
        fields(spec, "halfWidth widestAt roundness hem flare tolerance inset")
        rx, _, rz = dome.radii
        self.top = dome.equator + rz
        self.width = scalar(spec, "halfWidth", rx, rx * 0.6, rx * 3)
        self.peak = scalar(
            spec, "widestAt", dome.equator, self.top - 1200, self.top - rz * 0.35
        )
        self.power = scalar(spec, "roundness", 2, 1.35, 3.4)
        self.hem = scalar(
            spec, "hem", self.peak - rz * 0.7, self.peak - 1200, self.peak - 5
        )
        self.flare = scalar(spec, "flare", 0, -0.6 * self.width, self.width)
        self.inset = scalar(spec, "inset", 0, 0, self.width * 0.35)
        self.tolerance = (
            scalar(spec, "tolerance", None, 0.1, 200) if "tolerance" in spec else None
        )
        self.scale = None

    def target(self, height):
        # Superellipse above the widest station, tangent to the lower return.
        v = np.clip((height - self.peak) / (self.top - self.peak), 0, 1)
        rim = self.width * (1 - v**self.power) ** (1 / self.power)
        return rim + self.flare * smoother(
            (self.peak - height) / (self.peak - self.hem)
        )

    def bind(self, panels, dome):
        # Slice the unmodified rails, including authored spines. Use one scale
        # per height so crossing a layer boundary cannot create a new lobe.
        z = np.linspace(self.hem, self.top - (self.top - self.peak) * 0.085, 25)
        baseline = dome.radii[0] * np.sqrt(
            1 - np.clip((z - dome.equator) / dome.radii[2], 0, 1) ** 2
        )
        r = baseline.copy() if dome.lining else 0.5 * baseline
        t = np.linspace(0, 1, 81)
        for p in panels:
            a, b, d, _ = p.strip(t, 0, 1)
            for x, y in ((a, 0 * t), ((a + b) / 2, d / 2), (b, 0 * t)):
                rail = p.course.apply(np.c_[x, y, -p.drop * t], t)
                v, w = rail[:-1], rail[1:]
                i, j = np.nonzero((v[:, 2, None] > z) != (w[:, 2, None] > z))
                u = (z[j] - v[i, 2]) / (w[i, 2] - v[i, 2])
                np.maximum.at(r, j, abs(v[i, 0] + u * (w[i, 0] - v[i, 0])))
        # Penalize abrupt changes of slope at switches between guide owners.
        # Limit compression to keep the lateral map strictly increasing.
        curv = np.diff(np.eye(len(z)), n=2, axis=0)
        onset = self.peak + 0.42 * (self.top - self.peak)
        body = self.target(z) - self.inset * smoother((onset - z) / (onset - self.peak))
        values = np.linalg.solve(np.eye(len(z)) + 6 * curv.T @ curv, body / r)
        self.scale = CubicSpline(z, values, bc_type="clamped")
        self.span = dome.radii[0]
        self.equator, self.rise = dome.equator, dome.radii[2]

    def apply(self, points):
        if self.scale is None:
            return points
        v = points.copy()
        z = np.clip(v[:, 2], self.scale.x[0], self.scale.x[-1])
        factor = np.clip(self.scale(z), 0.68, 1.52)
        # Leave the part and face framing tips in place. The same mapping
        # acts on both sides, both skins and the supporting lining.
        elevation = np.clip((z - self.equator) / self.rise, 0, 1)
        radius = self.span * np.sqrt(np.maximum(1 - elevation**2, 0.06))
        side = smoother(abs(v[:, 0]) / (0.92 * radius))
        v[:, 0] *= 1 + side * (factor - 1)
        return v


class Mantle:
    """Elliptical dome continuing tangentially down the sides of the head."""

    def __init__(self, spec):
        fields(spec, "radii equator lining step columns part balance silhouette")
        self.density = {k: spec[k] for k in ("step", "columns") if k in spec}
        scalar(spec, "step", 10, 3, 30)
        require(
            type(spec.get("columns", 3)) is int and 2 <= spec.get("columns", 3) <= 10,
            "columns 需要 2 到 10 的整数",
        )
        radii = spec.get("radii")
        require(
            vector(radii, 3) and min(radii) >= 20 and max(radii) <= 500,
            "radii 需要横向、纵深、顶部三个半径，单位毫米",
        )
        self.radii = np.array(radii, float)
        self.radius = float(np.mean(self.radii[:2]))
        self.equator = scalar(spec, "equator", 0, -250, 250)
        self.silhouette = (
            Silhouette(spec["silhouette"], self)
            if spec.get("silhouette") is not None
            else None
        )
        self.part = spec.get("part")
        self.balance = spec.get("balance")
        if self.part is not None:
            fields(self.part, "offset crest gap bias")
            if "bias" in self.part:
                self.bias = scalar(self.part, "bias", 0, -1, 1)
            self.seam = scalar(
                self.part, "offset", 0, -0.4 * self.radius, 0.4 * self.radius
            )
            self.crest = scalar(self.part, "crest", 4, 0, 0.2 * self.radius)
            self.gap = scalar(self.part, "gap", 0.6, 0.05, 8)
            require(spec.get("lining") is not None, "共同分缝需要连续底层 lining")
        if self.balance is not None:
            fields(self.balance, "maxShift spacing")
            scalar(self.balance, "maxShift", 25, 1, 200)
            scalar(self.balance, "spacing", 4, 2, 10)
        self.lining = spec.get("lining")
        if self.lining is not None:
            fields(self.lining, "front temple end thickness tuck")
            scalar(self.lining, "front", 18, 4, 80)
            scalar(self.lining, "temple", 57, 25, 110)
            scalar(
                self.lining, "end", self.equator - 55, self.equator - 1000, self.equator
            )
            scalar(self.lining, "thickness", 4, 0.4, min(radii) * 0.3)
            scalar(self.lining, "tuck", 0, 0, min(radii) * 0.6)

    def xyz(self, angle, meridian, distance):
        a = np.minimum(meridian, np.pi / 2)
        n = np.stack(
            [np.sin(a) * np.sin(angle), -np.sin(a) * np.cos(angle), np.cos(a)], axis=-1
        )
        if self.part is not None:
            # A single parted crown shared by the lining and its guides.
            x = (n[..., 0] * self.radii[0] - self.seam) / self.radius
            ridge = (1 - np.exp(-((x / 0.14) ** 2))) * np.exp(-((x / 0.63) ** 2))
            distance = distance + self.crest * ridge * n[..., 2] ** 2
        v = n * (self.radii + np.asarray(distance)[..., None])
        v[..., 2] += self.equator - np.maximum(meridian - np.pi / 2, 0) * self.radius
        return v

    def meridian(self, end):
        return np.pi / 2 + (self.equator - end) / self.radius

    def local(self, v):
        q = v.copy()
        q[:, 2] = np.maximum(0, q[:, 2] - self.equator)
        return q

    def radial(self, v):
        return unit(self.local(v))

    def distance(self, v):
        q = self.local(v)
        return length(q) - 1 / np.maximum(length(unit(q) / self.radii), 1e-8)

    def foundation(self):
        """Fallback when no scalp surface is supplied."""
        cfg = self.lining
        m, n = 64, 14
        a = np.linspace(-np.pi, np.pi, m, endpoint=False)
        edge = np.deg2rad(cfg.get("front", 18))
        temple = np.deg2rad(cfg.get("temple", 57))
        hem = self.meridian(cfg.get("end", self.equator - 55))
        # Interpolate the rim, not just the tips, so a sloping part does not
        # send a row of spokes across the forehead.
        rim = edge + (hem - edge) * smoother(
            (np.abs(a) - temple * 0.34) / (temple * 1.07)
        )
        t = np.linspace(0, 1, n + 1)[1:, None]
        depth = cfg.get("thickness", 4)
        d = -cfg.get("tuck", 0) * smoother((t - 0.73) / 0.27)
        skins = []
        for shift in (-depth, 0):
            crown = self.xyz(0.0, 0.0, shift)
            body = self.xyz(a, rim * t, d + shift)
            skins.append(np.vstack((crown, body.reshape(-1, 3))))
        vertices = np.vstack(skins)
        if self.silhouette:
            vertices = self.silhouette.apply(vertices)
        return lining_net(vertices, m, n)


def lining_net(vertices, m, n):
    """Bridge the two skins with a closed hem around the hairline."""
    size = n * m + 1
    grid = np.arange(1, size).reshape(n, m)
    nxt = np.roll(grid, -1, axis=1)
    strips = np.stack([grid[:-1], nxt[:-1], nxt[1:], grid[1:]], axis=2).reshape(-1, 4)
    fan = np.c_[np.zeros(m, int), nxt[0], grid[0]]
    edge = np.c_[grid[-1], nxt[-1], nxt[-1] + size, grid[-1] + size]
    quads = np.vstack((strips, strips[:, ::-1] + size, edge))
    tri = np.vstack((fan, fan[:, ::-1] + size))
    return ControlNet(vertices, quads, tri, np.empty(0, int), [], [], [])


class DrapedPanel(FlowPanel):
    def __init__(self, mantle, name, spec, mirror=False):
        self.mantle = mantle
        self.angle = np.deg2rad(scalar(spec, "around", None, -360, 360))
        self.start = np.deg2rad(scalar(spec, "start", 5, 0.5, 135))
        self.end = mantle.meridian(
            scalar(spec, "end", None, mantle.equator - 1200, mantle.equator)
        )
        require(self.end > self.start + 0.12, "发尾要低于起点")
        self.tuck = scalar(spec, "tuck", 0, -90, min(mantle.radii) * 0.7)
        self.puff = scalar(spec, "puff", 0, -40, 100)
        self.puff_at = scalar(spec, "puffAt", 0.61, 0.32, 0.89)
        self.roll = scalar(spec, "roll", 0, 0, 1)
        self.hand = -1 if mirror else 1
        self.anchor = None
        if "anchor" in spec:
            require(mantle.part is not None, "anchor 需要 mantle.part")
            self.anchor = np.deg2rad(scalar(spec, "anchor", 0, -75, 75))
        require(type(spec.get("pair", False)) is bool, "pair 需要布尔值")
        require("drop" not in spec, "绕头发束使用 end 指定末端高度")
        base = {
            k: v
            for k, v in spec.items()
            if k
            not in (
                "around",
                "start",
                "end",
                "pair",
                "tuck",
                "puff",
                "puffAt",
                "roll",
                "anchor",
            )
        }
        if mirror and isinstance(base.get("forks"), list):
            base["forks"] = [
                dict(f, id=f["id"] + ".mirror")
                if isinstance(f, dict) and isinstance(f.get("id"), str)
                else f
                for f in base["forks"]
            ]
        span = float((self.end - self.start) * mantle.radius)
        yaw = (
            self.angle + base.get("sweep", 0) / mantle.radius
            if isinstance(base.get("sweep", 0), (int, float))
            else self.angle
        )
        view = ("front", "side", "back", "left")[
            round(self.hand * yaw / (np.pi / 2)) % 4
        ]
        x, up, z = basis(view)
        ref = SimpleNamespace(
            view=view, x=x, up=up, normal=z, drop=span, origin=0.0, top=0.0
        )
        super().__init__(ref, name, base)
        self.spec = spec
        self.group = (
            "back" if np.cos(yaw) < -0.42 else "temple" if np.cos(yaw) > 0.5 else "side"
        )

    def net(self, layout):
        return super().net({**layout, **self.mantle.density})

    def strip(self, t, lo, hi, branch=None):
        a, b, d, lift = super().strip(t, lo, hi, branch)
        # The same angular span occupies much less space near the part.
        # Let the thickness grow gradually with the fan.
        return a, b, d * (0.22 + 0.78 * smoother(t / 0.71)), lift

    def wrap(self, flat):
        m = self.mantle
        x, y, z = flat.T
        t = np.clip(-z / self.drop, 0, 1)
        arc = self.start + (self.end - self.start) * t
        # Round off the downward velocity as the tip swings inward.
        u = np.clip((t - 0.76) / 0.24, 0, 1)
        arc += (self.end - self.start) * 0.24 * self.roll * u * u * (1 - u)
        depth = (
            self.depth * smoother(t / 0.48)
            + self.puff * np.sin(np.pi * t ** (np.log(0.5) / np.log(self.puff_at))) ** 2
        )
        # Follow height during a rolled finish. Sister tips at the same
        # height should turn in together even when one ends earlier.
        fall = np.clip((arc - self.start) / (self.end - self.start), 0, 1)
        depth -= self.tuck * fall**4
        theta = self.angle + x / m.radius
        if self.anchor is not None:
            # In the azimuthal chart the inlet runs along the parting. The
            # width vector turns with the lock on the way down the temple.
            center, _ = self.envelope(t)
            right = (self.hand * m.seam + m.gap * 0.5) / m.radius + t * (
                self.end - self.start
            ) * 0.85
            along = self.anchor + (x - center) / m.radius
            weight = smoother(t / 0.37)
            rx = (1 - weight) * right + weight * arc * np.sin(theta)
            ry = (1 - weight) * along - weight * arc * np.cos(theta)
            theta = np.arctan2(rx, -ry)
            arc = np.hypot(rx, ry)
        return m.xyz(self.hand * theta, arc, depth + y)

    def ink_uv(self, part):
        m = self.mantle
        q = m.local(part.v) / m.radii
        polar = np.arctan2(length(q[:, :2]), q[:, 2])
        polar += np.maximum(m.equator - part.v[:, 2], 0) / m.radius
        t = np.clip((polar - self.start) / (self.end - self.start), 0, 1)
        c, w = self.envelope(t)
        angle = self.hand * np.arctan2(q[:, 0], -q[:, 1]) - self.angle - c / m.radius
        delta = np.arctan2(np.sin(angle), np.cos(angle)) * m.radius
        return np.clip(delta / np.maximum(w, 0.001) + 0.5, 0, 1), t


class ArcPanel(FlowPanel):
    """A face framing lock whose front rails survive collision projection.

    Two cubic spans meet at a shared vertical tangent. Arc-length sampling
    keeps a change in the return length from bunching up the lower sections.
    """

    group = "temple"

    def __init__(self, name, spec, mirror=False, surface=None):
        fields(
            spec,
            "arc pair width rootWidth thickness belly depth marks forks profile adjust rails",
        )
        data = spec["arc"]
        fields(
            data,
            "root widest tip kick reach radius swing view side sweepBack entry tuck arch part join",
        )
        require(
            all(vector(data.get(k), 2) for k in ("root", "widest", "tip")),
            "arc 需要 root、widest、tip 三组 [水平,高度] 毫米坐标",
        )
        require(type(spec.get("pair", False)) is bool, "pair 需要布尔值")
        view = data.get("view", "front")
        require(view in ("front", "back", "side"), "arc.view 需要 front、back 或 side")
        self.group = "temple" if view == "front" else view
        lateral = view == "side"
        self.parted = data.get("part", False)
        require(
            type(self.parted) is bool
            and (not self.parted or (lateral and spec.get("pair"))),
            "arc.part 需要成对的侧视发束",
        )
        if lateral and mirror:
            view = "left"
        side = scalar(data, "side", 1, -1, 1)
        require(side in (-1, 1), "arc.side 取 1 或 -1")
        self.hand = -1 if mirror else 1
        self.reflect = self.hand * side
        start, peak, tip = (
            np.asarray(data[k], float) for k in ("root", "widest", "tip")
        )
        a, b = peak[0] - start[0], peak[0] - tip[0]
        h, g = start[1] - peak[1], peak[1] - tip[1]
        require(
            min(a, b, h, g) >= 5 and max(a, b, h, g) <= 600,
            "arc 最宽处应高于发尾并在两端右侧",
        )
        kick = scalar(data, "kick", 0, -0.7, 0.7)
        # Match curvature on both sides of the vertical tangent. A longer
        # bottom handle produces a fuller turn without a shoulder at eye level.
        lower = min(0.68 * g, 0.60 * h * (b / a) ** 0.5)
        upper = lower * (a / b) ** 0.5
        swing = scalar(data, "swing", 0, 0, 1)
        self.sweep_back = scalar(data, "sweepBack", 0, -180, 180)
        u = np.linspace(0, 1, 65)[:, None]

        def cubic(p, q, r, s):
            return (
                (1 - u) ** 3 * p
                + 3 * (1 - u) ** 2 * u * q
                + 3 * (1 - u) * u * u * r
                + u**3 * s
            )

        entry = scalar(data, "entry", 0, 0, 0.42)
        first = cubic(start, start + [0.55 * a, -h * entry], peak + [0, upper], peak)
        if lateral and swing:
            # Enter along the temple, then sweep towards the ear in one span.
            outward = cubic(
                start, start + [0.055 * a, -0.40 * h], peak + [0, upper], peak
            )
            first += swing * (outward - first)
        elif swing:
            # Move the shoulder inward. Start and end with a horizontal
            # and a vertical tangent respectively. The release has no hinge.
            shoulder = start + [a * 0.65, -h * 0.52]
            through = np.array([0.085 * a, -0.27 * h])
            outward = np.vstack(
                (
                    cubic(
                        start,
                        start + [0.40 * a, -h * entry * 0.5],
                        shoulder - through,
                        shoulder,
                    )[::2],
                    cubic(
                        shoulder,
                        shoulder + through,
                        peak + [0, min(g * 0.76, h * 0.22)],
                        peak,
                    )[2::2],
                )
            )
            first += swing * (outward - first)
        last = cubic(peak, peak - [0, lower], tip + [0.55 * b, -kick * g], tip)
        points = np.vstack((first, last[1:]))
        distance = np.r_[0, length(np.diff(points, axis=0)).cumsum()]
        self.axis = CubicSpline(distance / distance[-1], points)
        ref = SimpleNamespace(view=view, drop=float(distance[-1]), origin=0.0, top=0.0)
        ref.x, ref.up, ref.normal = basis(view)
        reach = scalar(data, "reach", 109, 20, 400)
        radius = scalar(data, "radius", 116, 30, 500)
        arch = scalar(data, "arch", 0.22 if lateral else 0.58, 0, 1)
        turn_in = scalar(data, "tuck", 0.31 - 0.2 * swing, 0, 0.7)
        self.temple = (
            surface if surface and surface.wrap and surface.view == view else None
        )

        def depth(x, z):
            # Use the actual projected height and lateral position for
            # both skins of both tips, including the part that curls up.
            y = np.maximum((z - peak[1]) / h, 0)
            tuck = np.clip((peak[1] - z) / g, 0, 1.35)
            cap = reach * arch * y**2 + 1.7 * np.maximum(z - 110, 0)
            retreat = self.temple.around_ear(x, z) if self.temple else 0
            return (
                reach - cap - turn_in * reach * tuck**2 - x * x / (2 * radius) - retreat
            )

        ref.depth = depth
        base = {k: v for k, v in spec.items() if k not in ("arc", "pair")}
        children = base.get("forks", [])
        if isinstance(children, list) and all(isinstance(f, dict) for f in children):
            base["forks"] = [
                {k: v for k, v in f.items() if k != "arc"} for f in children
            ]
        if mirror and isinstance(base.get("forks"), list):
            base["forks"] = [
                dict(f, id=f["id"] + ".mirror")
                if isinstance(f, dict) and isinstance(f.get("id"), str)
                else f
                for f in base["forks"]
            ]
        super().__init__(ref, name, base)
        self.spec = spec
        self.returns = {}
        self.bows = {}
        for cut, params in zip(self.cuts, children):
            if "arc" not in params:
                continue
            require(
                not self.course.refine and not self.sweep_back,
                "独立弧形分叉不能叠加 path、profile 或 sweepBack",
            )
            spec2 = params["arc"]
            fields(spec2, "widest tip kick swing entry")
            require(cut.side > 0, "弧形分叉沿展开侧分出，请使用 side=1")
            t = np.array([cut.at])
            l, r, *_ = self.strip(t, cut.cut, cut.hi, cut)
            d = unit(self.axis(t, 1))[0]
            origin = self.axis(t)[0] + 0.5 * (l[0] + r[0]) * np.array([-d[1], d[0]])
            child = ArcPanel(
                cut.key,
                {
                    "arc": {
                        "view": data.get("view", "front"),
                        "root": origin.tolist(),
                        "entry": 0.42,
                        "swing": 0.86,
                        **spec2,
                    }
                },
            )
            self.returns[cut.key] = child.axis

    def plan_release(self, shape, layout):
        """Lay out the whole free arc before sampling guides or lofting the cage."""
        if not shape.air or self.view not in ("side", "left"):
            return
        # Plan inside the available clearance rather than adding an extra
        # silhouette after the depth and opening limits have been solved.
        limits = layout.get("guard", {})
        room = min(layout.get("clearance", .65), limits.get("maxDrift", np.inf) / 3,
                   limits.get("flankGap", np.inf) / 2)
        for cut in self.cuts:
            if cut.key not in self.returns:
                continue
            rank = list(self.returns).index(cut.key)
            t = np.linspace(cut.at, cut.end, 81)
            a, b, _, lift = self.strip(t, cut.cut, cut.hi, cut)
            path = self.branch_surface(np.c_[(a + b) / 2, lift, -t * self.drop], t, cut)
            depth = release_profile(path, shape.release(shape.air, self.hand, rank), rank,
                                    clearance=room)
            # A single field transports every point of a section, including
            # both edges and the axis. Neither rail is fitted independently.
            self.bows[cut.key] = (CubicSpline(t, np.c_[path, depth]), rank)

    def bow_offsets(self, net):
        """Restore the planned roll to the seated collision cage before loft refinement."""
        delta = np.zeros_like(net.vertices)
        for key, (curve, rank) in self.bows.items():
            grid, pole = net.tails[self.ids.index(key)]
            rings = net.vertices[grid]
            t = net.uv[grid, 1].mean((1, 2)).clip(curve.x[0], curve.x[-1])
            lift = np.maximum(0, curve(t)[:, 3])
            lift[0] = 0
            mid = rings.mean((1, 2))
            path = np.vstack((mid, net.vertices[pole]))
            tangent = unit(np.gradient(path, axis=0))[:-1]
            delta[grid] = turn_offset(rings - mid[:, None, None, :],
                                      tangent[:, None, None, :],
                                      lift[:, None, None], self.hand, rank)
        return delta

    def branch_surface(self, flat, t, cut, *, support=False):
        """Sweep a daughter strip on the very same surface as its parent.

        The existing loft owns the fork ring. Reuse its width and thickness,
        then transport the section normal along the child's own return.
        """
        axis = self.returns[cut.key]
        u = np.clip((t - cut.at) / (cut.end - cut.at), 0, 1)
        a, b, *_ = self.strip(t, cut.cut, cut.hi, cut)
        w = flat[:, 0] - (a + b) * 0.5
        tangent = unit(axis(u, 1))
        xy = axis(u) + w[:, None] * np.c_[-tangent[:, 1], tangent[:, 0]]
        # Depart tangentially. The shared first row cannot open a crack.
        parent = unit(self.axis(t, 1))
        start = self.axis(t) + flat[:, 0, None] * np.c_[-parent[:, 1], parent[:, 0]]
        span = .18 + cut.follow * .44
        x, h = (start + smoother(u[:, None] / span) * (xy - start)).T
        d = self.surface.depth(x, h) + self.depth * smoother(t / 0.3) + flat[:, 1]
        points = (
            self.reflect * x[:, None] * self.x
            + d[:, None] * self.z
            + h[:, None] * self.surface.up
        )
        if not support and cut.key in self.bows:
            curve, rank = self.bows[cut.key]
            at = np.clip(t, cut.at, cut.end)
            frame = curve(at)
            axis = unit(curve(at, 1)[:, :3])
            points += turn_offset(points - frame[:, :3], axis,
                                  np.maximum(0, frame[:, 3]), self.hand, rank)
        return points

    def wrap(self, flat):
        w, y, z = flat.T
        t = np.clip(-z / self.drop, 0, 1)
        tangent = unit(self.axis(t, 1))
        x, h = (self.axis(t) + w[:, None] * np.c_[-tangent[:, 1], tangent[:, 0]]).T
        d = self.surface.depth(x, h) + self.depth * smoother(t / 0.3) + y
        d -= self.sweep_back * smoother((t - 0.44) / 0.44)
        if self.parted:
            # Rotate the root plane into the sagittal part. Both halves
            # keep the same ordering around this ring, including the skins.
            stop = min(0.19, self.cuts[0].at if self.cuts else 1)
            u = np.minimum(t / stop, 1)
            turn = (1 - u) ** 2
            theta = turn * (np.pi / 2)
            base = self.axis(0)
            d = (d - y) * (1 - turn) + 0.25 * turn + y * np.cos(theta)
            x += (base[0] + w - x) * turn
            h += (base[1] - h) * turn + y * np.sin(theta)
        points = (self.reflect * x[:, None] * self.x
                  + d[:, None] * self.z + h[:, None] * self.surface.up)
        if hasattr(self, "part_bias"):
            # Depart from the same part with different outgoing tangents.
            # Fit the raised shoulder before seating against adjacent locks.
            across, depth, high = points.T
            a = np.abs(across)
            lead = self.part_bias * np.sign(across) * np.tanh((12-depth)/42)
            radius = 14 if self.parted else 13
            lift = (1 - np.exp(-.5*(a / radius)**2)) * (5.4 + 3.7 * lead)
            if self.view == "front":
                # Roll the visible lip up. Preserve the underside, which
                # covers the next lock when the hair is seen obliquely.
                open_lip = np.clip(w / 4, 0, 1)
                lift += open_lip * (3 + lead) * smoother(a / 19) * np.exp(-.5*(a/22)**2)
            high += lift * np.exp(-.5*(a / 38)**2) * smoother((high - 68)/36)
            if self.bank:
                # The covering pair departs slightly across the underlying
                # one. The two members of a pair still meet at one origin.
                near = np.exp(-.5*(a/18)**2) * smoother((high-84)/20)
                across += self.part_bias * self.bank * 3 * near
        return points

    def ink_uv(self, part):
        return self.material_uv.T


class CurlPanel(FlowPanel):
    """A swept arc in a rotated vertical plane, with a tapered root and tip."""

    group = "crown"

    def __init__(self, name, spec):
        fields(spec, "loop width thickness rootWidth belly")
        cfg = spec["loop"]
        fields(cfg, "root radius yaw turn pitch rise aspect")
        require(vector(cfg.get("root"), 3), "loop.root 需要头部坐标 [右,后,上]")
        self.root = np.asarray(cfg["root"], float)
        self.r = scalar(cfg, "radius", 24, 3, 200)
        self.aspect = scalar(cfg, "aspect", 1, .55, 1.8)
        self.turn = np.deg2rad(scalar(cfg, "turn", 220, -340, 340))
        self.pitch = np.deg2rad(scalar(cfg, "pitch", 0, -85, 85))
        self.rise = scalar(cfg, "rise", 0, -200, 200)
        require(
            abs(self.turn) * self.r >= 10
            and scalar(spec, "width", 12, 2, 240) < 1.7 * self.r,
            "卷曲弧长过短或束宽超过直径",
        )
        x, up, z = basis(scalar(cfg, "yaw", 0, -360, 360))
        ref = SimpleNamespace(
            view="front",
            x=x,
            up=up,
            normal=z,
            drop=float(abs(self.turn) * self.r),
            origin=0.0,
            top=0.0,
        )
        super().__init__(
            ref, name, {"width": 12, **{k: v for k, v in spec.items() if k != "loop"}}
        )
        self.spec = spec

    def wrap(self, flat):
        x, y, z = flat.T
        t = -z / self.drop
        a = self.pitch + t * self.turn
        signed = np.sign(self.turn) * self.r
        horizontal = signed * np.cos(self.pitch) - (signed - x) * np.cos(a)
        vertical = (
            (signed - x) * np.sin(a) - signed * np.sin(self.pitch) + self.rise * t
        )
        return (
            self.root
            + self.aspect * horizontal[:, None] * self.x
            + vertical[:, None] * self.surface.up
            + y[:, None] * self.z
        )

    def net(self, layout):
        return super().net(
            dict(layout, step=min(layout.get("step", 10), max(1.0, self.r * 0.15)))
        )


class Lining:
    name = "underlayer"
    ids = ()

    def __init__(self, mantle):
        self.mantle = mantle

    def net(self, layout):
        return self.mantle.foundation()


def tuck_nape(net, mantle, head, reach=1.0):
    """Continue both skins of the bed under the occiput to the measured rim.

    The original front hairline, part and temple remain fixed. Keeping a
    shared row avoids a second floating cap or any open ends at the join.
    """
    from scipy.ndimage import gaussian_filter1d
    from dataclasses import replace

    center = np.array([0., 0., mantle.equator])
    delta = head["scalp"].v - center
    az = np.arctan2(delta[:, 0], delta[:, 1])
    polar = np.arctan2(length(delta[:, :2]), delta[:, 2])
    # The last quads bridge the two skins. Continue only the arc behind
    # the temples, ending just below each ear.
    m = len(net.triangles) // 2
    margin = round(m * .344)
    cols = np.arange(-margin, margin+1) % m
    root = net.quads[-m:][cols][:, [0, 3]].T
    anchors = net.vertices[root] - center
    mid = anchors.mean(axis=0)
    a = np.arctan2(mid[:, 0], mid[:, 1])
    start = np.arctan2(length(mid[:, :2]), mid[:, 2])
    # The target is determined by the local hairline, even if the mesh
    # density at the nape and at the ears differs.
    end = np.array([np.max(polar - 1.6*np.maximum(0, abs(az-x)-.06)) for x in a])
    if np.max(end - start) <= .02:
        return net
    crest = (.5 + .5*np.cos(18*a + .6*np.sin(4*a)))**1.6
    end = gaussian_filter1d(end, .9, mode="nearest") + .23 + .065 * crest
    stop = smoother((abs(a) - 1.95) / .22)
    end = start + reach * (.04 + .96*(1 - stop)) * (np.maximum(start+.17, np.minimum(3.09, end))-start)
    t = np.arange(1, 9)[:, None] / 8
    angle = start + (end - start) * t
    # Keep the rays in their meridian planes all the way to the lip.
    # Twisting a short segment near the ear can invert its last quad.
    theta = a
    dirs = np.stack((np.sin(angle)*np.sin(theta), np.sin(angle)*np.cos(theta),
                     np.cos(angle)), axis=-1)
    # Support the tucked ends on the visible side of the scalp. The neck
    # opening must not attract them to the back of the face.
    distance, ix = cKDTree(unit(delta)).query(dirs, k=min(24, len(delta)))
    target = (length(delta)[ix] - 52*distance**2).max(axis=-1) + 3.6
    for key in ("face", "head"):
        if key in head:
            points = head[key].v - center
            d, ids = cKDTree(unit(points)).query(dirs, k=min(24, len(points)))
            ease = 2.8 + 8.4*smoother((abs(a)-1.14)/.56)*(1-stop)
            target = np.maximum(target, (length(points)[ids]-60*d**2).max(axis=-1)+ease)
    radius = length(mid)
    r = radius + (target - radius) * smoother(t)
    r = np.maximum(r, target)
    width = mantle.lining.get("thickness", 4) * (1 - .75*smoother((t-.65)/.35))
    inside = center + dirs * r[..., None]
    outside = inside + dirs * (width + crest * np.sin(t*np.pi))[:, :, None]
    extra = np.stack((inside, outside))
    grid = np.arange(extra.size//3).reshape(extra.shape[:-1]) + len(net.vertices)
    grid = np.concatenate((root[:, None], grid), axis=1)
    # Replace the selected end walls with two strips, two sides and a lip.
    keep = np.ones(len(net.quads), bool)
    keep[cols[:-1]-m] = False
    inner, outer = grid
    def bridge(lo, hi):
        return np.stack([lo[..., :-1], lo[..., 1:], hi[..., 1:], hi[..., :-1]], -1).reshape(-1, 4)
    # The inside runs in the original angular order. Reverse the outside
    # about the same diagonal when a quad is highly sheared.
    quads = np.vstack((net.quads[keep], bridge(inner[:-1], inner[1:]),
                       bridge(outer[:-1], outer[1:])[:, [0,3,2,1]],
                       bridge(inner[-1], outer[-1]),
                       bridge(inner[:, 0], outer[:, 0]),
                       bridge(outer[:, -1], inner[:, -1])))
    return replace(net, vertices=np.vstack((net.vertices, extra.reshape(-1, 3))), quads=quads)


def flow_panels(layout, rows, surface, *, bob=None):
    """Draft and solid use the same undeformed reference, independent of order."""
    dome = Mantle(layout["mantle"]) if "mantle" in layout else None
    if bob:
        from .designer_bob_shape import Shape
        shape = Shape(bob)
    panels = []
    for row in rows:
        name, spec = row["id"], row["flow"]
        require(isinstance(spec, dict), "flow 需要参数对象")
        if "around" in spec:
            require(dome is not None, "绕头发束需要 layout.mantle")
            panels.append(DrapedPanel(dome, name, spec))
            if spec.get("pair"):
                panels.append(DrapedPanel(dome, name + ".mirror", spec, True))
                panels[-1].source = name
        elif "arc" in spec:
            panels.append(ArcPanel(name, spec, surface=surface))
            if spec.get("pair"):
                panels.append(ArcPanel(name + ".mirror", spec, True, surface=surface))
                panels[-1].source = name
        elif "loop" in spec:
            panels.append(CurlPanel(name, spec))
        else:
            panels.append(FlowPanel(surface, name, spec))
    # Opposed sweeps may have different numbers of tips. Match the ring
    # density before lofting, without duplicating a fork on the other side.
    index = {}
    paired = set()
    banks = {}
    for p in panels:
        if bob and isinstance(p, ArcPanel):
            p.plan_release(shape, layout)
        data = p.spec.get("arc", {})
        if data and hasattr(dome, "bias") and (p.parted or abs(data["root"][0]) <= 1):
            p.part_bias = .67 * dome.bias
            levels = banks.setdefault(p.view, {})
            p.bank = levels.setdefault(data["root"][1], -(len(levels) % 2)) if p.view == "front" else 0
        if "join" in data:
            key = data["join"]
            other = index.get(key) if isinstance(key, str) else None
            require(
                layout.get("joinRoots")
                and isinstance(other, ArcPanel)
                and p.view in ("front", "back")
                and other.view == p.view
                and other.reflect == -p.reflect
                and not p.spec.get("pair")
                and not other.spec.get("pair")
                and key not in paired,
                "arc.join 需要前面同视角、向另一侧展开的单束弧形发面和 joinRoots",
            )
            start = other.spec["arc"]["root"]
            require(
                max(abs(start[0]), abs(data["root"][0])) <= 1
                and abs(start[1] - data["root"][1]) < 0.01,
                "arc.join 两束必须在中线同一高度起笔",
            )
            p.mate = key
            paired.update((key, p.name))
            count = lcm(len(p.ids), len(other.ids))
            cols = max(layout.get("columns", 3), 2)
            for member in (other, p):
                member.root_columns = cols * count // len(member.ids)
        index[p.name] = p
    if dome and dome.silhouette:
        draped = [p for p in panels if isinstance(p, DrapedPanel)]
        require(draped, "silhouette 需要至少一组绕头发束")
        dome.silhouette.bind(draped, dome)
    return panels, dome


def fit(net, prior, mantle, clearance):
    """Project toward the local exterior, never through the far side of the head."""
    if not prior:
        return 0.0
    v = net.vertices
    points = np.vstack((v, v[faces(net)].mean(1)))
    rays = mantle.radial(points)
    start = max(mantle.radii) * 3
    origins = points + start * rays
    lift = np.zeros(len(points))
    for part in prior:
        hit, d, _ = part.tree.intersect_ray_first(part.v, part.f, origins, -rays)
        lift = np.maximum(lift, np.where(hit >= 0, start - d + clearance, 0))
    mask = lift > 1e-6
    if not mask.any():
        return 0.0
    samples, delta = points[mask], lift[mask]
    correction = np.zeros(len(v))

    # Distribute contact pressure along a cross section. A pointwise offset
    # would torque the branches as they pass over the edge of another panel.
    def pressure_key(pts):
        if not net.tails:
            return pts
        along = np.maximum(0, mantle.equator - pts[:, 2])
        across = mantle.radial(pts)
        return np.c_[
            across[:, :2] * mantle.radius * 0.16,
            pts[:, :2] * 0.11,
            np.arcsin(np.clip(across[:, 2], 0, 1)) * mantle.radius - along,
        ]

    s = pressure_key(samples)
    target = pressure_key(v)
    spread = 340 if net.tails else 180
    for k, near in enumerate(
        cKDTree(s).query_ball_point(target, 42 if net.tails else 31)
    ):
        if near:
            correction[k] = np.max(
                delta[near]
                * np.exp(-np.sum((s[near] - target[k]) ** 2, axis=1) / spread)
            )
    if net.tails:
        # Keep the seat local. The opposite temple and the rear of the
        # crown must not inherit clearance from a much fuller forelock.
        high = smoother((v[:, 2] - mantle.equator) / 48)
        local = np.zeros(len(v))
        for k, near in enumerate(cKDTree(samples).query_ball_point(v, 26)):
            if near and high[k]:
                local[k] = np.max(
                    delta[near]
                    * np.exp(-np.sum((samples[near] - v[k]) ** 2, axis=1) / 136)
                )
        correction += high * (local - correction)
    v += correction[:, None] * rays[: len(v)]
    return float(correction.max())


def clear_radial(net, contacts, mantle):
    v = net.vertices
    dist = cKDTree(contacts).query(v)[0]
    lift = (1.0 if not net.tails else 0.65) * np.exp(-0.5 * (dist / 16) ** 2)
    if mantle.part is not None and len(net.root):
        # Localise an inlet correction to the contacted side, and avoid
        # lifting an already seated root when only its shoulder touches.
        root_dist = cKDTree(v[net.root]).query(v)[0]
        lock = 1 - smoother(root_dist / 18)
        lift *= 1 - lock * (1 - 0.38 * np.exp(-0.5 * (dist / 5) ** 2))
    v += lift[:, None] * mantle.radial(v)
    return float(lift.max())
