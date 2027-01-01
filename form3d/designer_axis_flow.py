"""A shared head-relative surface for axis drafts and their forked control cages."""

from dataclasses import dataclass, replace
from io import BytesIO
from itertools import pairwise

import numpy as np

from .designer_axis_path import Course, stations
from .designer_axis_types import identifier, number, vector
from .geometry import basis
from .validation import fields, require
from .hair.forked import loft
from .hair.geometry import length, smoother


def scalar(record, key, default, lo, hi):
    v = record.get(key, default)
    require(number(v) and lo <= v <= hi, f"{key} 应在 {lo:g} 到 {hi:g} 之间")
    return float(v)


class Surface:
    """All layers sample depth at the same physical height, including short tips."""

    def __init__(self, spec):
        fields(spec, "view root drop reach tuck radius arch puff wrap rootRise")
        self.view = spec.get("view", "front")
        require(self.view in ("front", "back", "side", "left"), "曲面视角无效")
        self.x, self.up, self.normal = basis(self.view)
        root = spec.get("root")
        require(vector(root, 3), "root 需要 [水平,向外,高度]，单位毫米")
        self.origin, self.base, self.top = root
        self.drop = scalar(spec, "drop", None, 10, 1500)
        self.root_rise = scalar(spec, "rootRise", 0, 0, 12)
        self.reach = scalar(spec, "reach", None, 0, 500)
        self.tuck = scalar(spec, "tuck", 0, -100, 300)
        self.radius = scalar(spec, "radius", 120, 20, 5000)
        self.arch = scalar(spec, "arch", 2.6, 1.2, 6)
        self.puff = scalar(spec, "puff", 0, -50, 100)
        self.wrap = scalar(spec, "wrap", 0, 0, 1)

    def setback(self, x, z):
        """Unroll the temple into the same chart as the central forehead.

        The part and the nose bridge stay fixed. Apply the same translation
        to both skins, including any tips that turn back towards the cheeks.
        """
        if not self.wrap:
            return 0.0
        distance = np.abs(x - self.origin)
        side = np.clip((distance - 31) / 59, 0, 1)
        down = np.clip((self.top - z) / 82, 0, 1)
        base = 40 * side**2 * (3 - 2 * side)
        return self.wrap * base * down**2 * (3 - 2 * down)

    def around_ear(self, x, z):
        # The near edge of a cheek lock turns around the orbital rim, while
        # the far edge is already over the ear. Leave room for the lining.
        distance = np.abs(x - self.origin)
        roll = np.exp(-0.5 * ((z + 29) / 20) ** 2)
        return self.setback(x, z) + self.wrap * 11 * roll * np.exp(
            -0.5 * ((distance - 74) / 13) ** 2
        )

    def depth(self, x, z):
        u = np.maximum((self.top - z) / self.drop, 0)
        roll = 1 - np.maximum(1 - u, 0) ** self.arch
        # Continue the terminal tangent for locks longer than the surface.
        inward = np.minimum(u, 1) ** 5 + 5 * np.maximum(u - 1, 0)
        # Bell-shaped volume at 2/3 drop, with zero slope at both ends.
        belly = (6.75 * u * u * np.maximum(1 - u, 0)) ** 2
        return (
            self.base
            + self.reach * roll
            + self.puff * belly
            - self.tuck * inward
            - x * x / (2 * self.radius)
            - 0.42 * self.setback(x, z)
        )


def mark_profile(mark, u, t):
    start, end = mark.get("start", 0.25), mark.get("end", 0.8)
    f = np.clip((t - start) / (end - start), 0, 1)
    center = mark.get("across", 0.5) + mark.get("drift", 0) * smoother(f)
    fade = np.sin(np.pi * f) ** 1.2
    width = mark.get("width", 0.012 if mark["kind"] == "line" else 0.12)
    return fade * np.exp(-(((u - center) / width) ** 2))


@dataclass(frozen=True)
class Fork:
    key: str
    at: float
    lo: float
    cut: float
    hi: float
    side: int
    end: float
    splay: float
    lift: float
    bend: float
    follow: float


class FlowPanel:
    """Partition a single sheet in its unrolled coordinates, then wrap it once."""

    def __init__(self, surface, name, spec):
        fields(
            spec,
            "offset sweep curl flare hook drop width thickness rootWidth belly depth forks marks bend lanes "
            "spine profile adjust path upturn turnAt rails",
        )
        self.name, self.spec, self.surface = name, spec, surface
        self.view, self.x, self.z = surface.view, surface.x, surface.normal
        self.drop = scalar(spec, "drop", surface.drop, 10, surface.drop * 1.3)
        self.offset = scalar(spec, "offset", 0, -300, 300)
        self.sweep = scalar(spec, "sweep", 0, -400, 400)
        self.curl = scalar(spec, "curl", 0, -300, 300)
        self.flare = scalar(spec, "flare", 0.5, 0, 1)
        self.hook = scalar(spec, "hook", 0.5, 0, 1)
        self.width = scalar(spec, "width", 25, 2, 240)
        self.thick = scalar(spec, "thickness", min(5, self.width / 4), 0.2, self.width)
        self.root_width = scalar(spec, "rootWidth", min(3, self.width), 0.3, self.width)
        self.belly = scalar(spec, "belly", 0.5, 0.1, 0.85)
        self.depth = scalar(spec, "depth", 0, -80, 80)
        self.bend = self.handles(spec.get("bend", [0, 0, 0]))
        self.rails = None
        if "rails" in spec:
            from scipy.interpolate import PchipInterpolator

            points = stations(spec["rails"], 5, "rails")
            require(
                points[0, 0] == 0 and points[-1, 0] == 1
                and (np.diff(points[:, 0]) > 1e-4).all()
                and points[:, 1:4].min() >= .1 and points[:, 1:4].max() <= 2
                and points[:, 4].min() >= .18 and points[:, 4].max() <= .82,
                "rails 各行是 [进度,左半宽倍率,右半宽倍率,厚度倍率,厚脊位置]，"
                "进度从 0 递增至 1，倍率 0.1–2，厚脊位置 0.18–0.82",
            )
            self.rails = PchipInterpolator(points[:, 0], points[:, 1:])
        self.marks = spec.get("marks", [])
        require(
            isinstance(self.marks, list) and len(self.marks) <= 16,
            "每个发面最多 16 道纹理",
        )
        for m in self.marks:
            fields(m, "kind start end across drift width depth")
            require(
                m.get("kind") in ("line", "groove"),
                "纹理使用 line 或 groove，真切口用 forks",
            )
            start = scalar(m, "start", 0.25, 0, 0.95)
            scalar(m, "end", 0.8, start + 0.04, 1)
            x = scalar(m, "across", 0.5, 0.02, 0.98)
            scalar(m, "drift", 0, 0.02 - x, 0.98 - x)
            if m["kind"] == "line":
                require("depth" not in m, "表面线没有槽深")
                scalar(m, "width", 0.012, 0.004, 0.08)
            else:
                scalar(m, "width", 0.12, 0.075, 0.4)
                scalar(m, "depth", 0.22, 0.01, 0.45)
        forks = spec.get("forks", [])
        require(isinstance(forks, list) and len(forks) <= 12, "每束最多 12 处分叉")
        self.cuts, self.ids = [], [name]
        lo, hi, last = 0.0, 1.0, 0.0
        for i, fork in enumerate(forks):
            fields(fork, "id at side share splay stagger lift bend path upturn turnAt follow")
            key = fork.get("id", f"{name}.{i + 1}")
            require(identifier(key) and key not in self.ids, "分支编号无效或重复")
            at = scalar(fork, "at", None, max(0.1, last + 0.025), 0.96)
            side = fork.get("side", 1)
            require(number(side) and side in (-1, 1), "side 为 -1 或 1")
            share = scalar(fork, "share", 0.25, 0.05, 0.9)
            remaining = (1 - at) * self.drop
            stagger = scalar(fork, "stagger", remaining * 0.2, 0, remaining * 0.85)
            span = remaining - stagger
            splay = scalar(fork, "splay", min(6, span * 0.25), 0, span * 1.4)
            lift = scalar(fork, "lift", 0, -min(8, span * 0.25), min(8, span * 0.25))
            cut = lo + (hi - lo) * (share if side < 0 else 1 - share)
            bend = scalar(fork, "bend", 2, 1.2, 4)
            self.cuts.append(
                Fork(
                    key,
                    at,
                    lo,
                    cut,
                    hi,
                    side,
                    1 - stagger / self.drop,
                    splay,
                    lift,
                    bend,
                    scalar(fork, "follow", 0, 0, .55),
                )
            )
            j = self.ids.index(name)
            self.ids.insert(j if side < 0 else j + 1, key)
            if side < 0:
                lo = cut
            else:
                hi = cut
            last = at
        self.lanes = None
        if "lanes" in spec:
            rows = spec["lanes"]
            require(
                isinstance(rows, list) and len(rows) == len(self.ids) >= 2,
                "lanes 按横截面顺序为每条末轴提供三个弯曲量",
            )
            self.lanes = np.array([self.handles(v) for v in rows])
            boundaries = np.array(sorted([0.0, 1.0, *(f.cut for f in self.cuts)]))
            self.centers = (boundaries[1:] + boundaries[:-1]) / 2
            self.intervals = dict(zip(self.ids, pairwise(boundaries)))
        self.course = Course(self, spec)

    @staticmethod
    def handles(v):
        from .designer_axis_types import vector

        require(vector(v, 3) and max(map(abs, v)) <= 500, "弯曲量需要三个有限毫米数")
        return np.asarray(v, float)

    @staticmethod
    def bezier(t, v):
        return t * (3 * (1 - t) ** 2 * v[0] + 3 * t * (1 - t) * v[1] + t * t * v[2])

    def lane_shift(self, t, u):
        return self.bezier(t, [np.interp(u, self.centers, col) for col in self.lanes.T])

    def envelope(self, t):
        # Broad arc from the parting. The hook builds over the whole lower arc.
        fan = np.sin(t * np.pi / 2) ** (1.2 - 0.8 * self.flare)
        # Ease into the curl then draw the tip along a progressively flatter arc.
        turn = 1 - (1 - t ** (2.5 + 1.3 * self.hook)) ** (1 - 0.5 * self.hook)
        c = (
            self.surface.origin
            + self.offset
            + self.sweep * fan
            + self.curl * turn
            + self.bezier(t, self.bend)
        )
        grow = np.sin(np.minimum(1, t / self.belly) * np.pi / 2) ** 0.72
        width = self.root_width + (self.width - self.root_width) * grow
        width *= 1 - np.maximum(0, (t - self.belly) / (1 - self.belly)) ** 2
        if self.rails is not None:
            left, right = self.rails(t).T[:2]
            c = c + width * (right - left) / 4
            width = width * (left + right) / 2
        return c, width

    def strip(self, t, lo, hi, branch=None):
        c, w = self.envelope(t)
        a, b = c + (lo - 0.5) * w, c + (hi - 0.5) * w
        d = self.thick * np.minimum(1.0, w / self.width * 1.45) * (hi - lo) ** 0.48
        if self.rails is not None:
            d *= self.rails(t)[..., 2]
        lift = np.zeros_like(t)
        if branch:
            side = branch.side
            f = np.clip((t - branch.at) / (branch.end - branch.at), 0, 1)
            # The inner edge rides the moving seam, including the parent's curl.
            # Take width from the outer edge as the shorter child comes to a point.
            # Follow the parent before fanning out. A small initial separation
            # avoids coincident faces in the two already split rows.
            release = f * (1 - branch.follow * (1-f)**2)
            inner = (b if side < 0 else a) + side * branch.splay * release**branch.bend
            outer = inner + side * (b - a) * (1 - f**2)
            a, b = (outer, inner) if side < 0 else (inner, outer)
            d *= 1 - f**2
            lift = branch.lift * smoother(release)
        if self.lanes is not None:
            # Neighbours share a rail up to the physical split. On either
            # branch both rails converge onto its own authored axis.
            key = branch.key if branch else self.name
            l, r = self.intervals[key]
            if (l, r) == (lo, hi):
                start = branch.at if branch else self.cuts[-1].at
                end = branch.end if branch else 1.0
                mix = smoother((t - start) / (end - start))
            else:
                mix = 0.0
            mid = self.lane_shift(t, (l + r) / 2)
            a += (1 - mix) * self.lane_shift(t, lo) + mix * mid
            b += (1 - mix) * self.lane_shift(t, hi) + mix * mid
        return a, b, d, lift

    def wrap(self, flat):
        x, y, z = flat.T
        t = np.clip((self.surface.top - z) / self.drop, 0, 1)
        d = self.surface.depth(x, z) + self.depth * smoother(t / 0.38) * (1 - t**4) + y
        # Carry the inlet under the parting while preserving the brow,
        # tip positions and the original depth contour below the crown.
        if getattr(self.surface, "root_rise", 0):
            z = z + self.surface.root_rise * (1 - smoother(t / .155))
        return x[:, None] * self.x + z[:, None] * self.surface.up + d[:, None] * self.z

    def guides(self, label):
        surface = self.surface
        group = getattr(
            self, "group", self.view if self.view in ("front", "back") else "side"
        )
        t = np.unique(np.r_[np.linspace(0, 1, 81), [b.at for b in self.cuts]])
        x, _ = self.envelope(t)
        if self.lanes is not None:
            x += self.lane_shift(t, self.centers[self.ids.index(self.name)])
        path = self.course.apply(np.c_[x, t * 0, surface.top - t * self.drop], t)
        arc = np.r_[0, length(np.diff(path, axis=0)).cumsum()]

        def row(key, samples, width, thick, parent=None):
            return {
                "id": key,
                "root": self.name,
                "label": label if not parent else key,
                "group": group,
                "parent": parent,
                "level": int(bool(parent)),
                "section": {"width": width, "thickness": thick},
                "mirror": False,
                "length": round(float(length(np.diff(samples, axis=0)).sum()), 3),
                "showFrom": {},
                "controls": samples[
                    np.r_[np.arange(0, len(samples) - 1, 4), len(samples) - 1]
                ]
                .round(5)
                .tolist(),
                "samples": samples.round(5).tolist(),
            }

        yield dict(row(self.name, path, self.width, self.thick), flow=self.spec)
        for fork in self.cuts:
            f = np.linspace(0, 1, 41)
            v = fork.at + f * (fork.end - fork.at)
            a, b, thick, lift = self.strip(
                v,
                fork.lo if fork.side < 0 else fork.cut,
                fork.cut if fork.side < 0 else fork.hi,
                fork,
            )
            c, _ = self.envelope(v)
            if self.lanes is not None:
                c += self.lane_shift(v, self.centers[self.ids.index(self.name)])
            center = c + ((a + b) * 0.5 - c) * smoother(f / 0.42)
            branch = self.course.apply(
                np.c_[center, lift, surface.top - v * self.drop], v, fork
            )
            branch[0] = path[np.searchsorted(t, fork.at)]
            yield dict(
                row(fork.key, branch, float(b[0] - a[0]), float(thick[0]), self.name),
                at=round(float(np.interp(fork.at, t, arc) / arc[-1]), 7),
            )

    def net(self, layout):
        def segment(i, start, lo, hi, branch=None):
            split = branch is None and i < len(self.cuts)
            end = self.cuts[i].at if split else (branch.end if branch else 1.0)
            t = np.linspace(start, end, 33)[int(start > 0) :]
            a, b, depth, lift = self.strip(t, lo, hi, branch)
            z = self.surface.top - t * self.drop
            if not split:
                a[-1] = b[-1] = (a[-1] + b[-1]) / 2
                depth[-1] = 0
            path = self.course.apply(np.c_[(a + b) / 2, lift, z], t, branch, support=True)
            steps = int(
                np.ceil(length(np.diff(path, axis=0)).sum() / layout.get("step", 10))
            )
            node = {
                "guides_mm": [np.c_[x, lift, z] for x in (a, b)],
                "depth_mm": depth,
                "steps": min(512, max(3 if split else 5, steps)),
            }
            if self.course.refine:
                node["steps"] = max(
                    node["steps"], 9 if branch else 7, int(np.ceil((end - start) * 25))
                )
            if split:
                fork = self.cuts[i]
                cut, side = fork.cut, fork.side
                if self.lanes is not None:
                    c, w = self.envelope(t)
                    middle = c + (cut - 0.5) * w + self.lane_shift(t, cut)
                    node["guides_mm"].insert(1, np.c_[middle, lift, z])
                node.update(
                    split_u=(cut - lo) / (hi - lo),
                    forks=[
                        segment(i + 1, end, lo, cut, fork if side < 0 else None),
                        segment(i + 1, end, cut, hi, fork if side > 0 else None),
                    ],
                )
            return node

        config = segment(0, 0.0, 0.0, 1.0)
        grooves = [m for m in self.marks if m["kind"] == "groove"]
        config.update(
            columns=max(
                getattr(self, "root_columns", layout.get("columns", 3)),
                int(np.ceil(8 / len(self.ids))) if grooves else 2,
            ),
            fair_mm=min(3.0, layout.get("step", 10) * 0.22),
        )
        def ridge(points):
            progress = np.clip((self.surface.top - points[:, 2]) / self.drop, 0, 1)
            return self.rails(progress)[:, 3]

        net = loft(config, match_depth=True, cage=True,
                   ridge=ridge if self.rails is not None else None)
        v = net.vertices
        t = np.clip((self.surface.top - v[:, 2]) / self.drop, 0, 1)
        c, w = self.envelope(t)
        u = (v[:, 0] - c) / np.maximum(w, 0.001) + 0.5
        for m in grooves:
            v[:, 1] -= (
                m.get("depth", 0.22)
                * self.thick
                * mark_profile(m, u, t)
                * np.clip(w / self.width, 0, 1)
            )
        net.uv = np.c_[np.clip(u, 0, 1), t]
        v[:] = self.course.mesh(net, t)
        return net

    def ink_uv(self, part):
        t = np.clip((self.surface.top - part.v[:, 2]) / self.drop, 0, 1)
        c, w = self.envelope(t)
        u = np.clip((part.v @ self.x - c) / np.maximum(w, 0.001) + 0.5, 0, 1)
        return u, t

    def finish(self, part):
        """Ink is a fading UV stroke. It never opens an edge or affects collision."""
        from PIL import Image

        lines = [m for m in self.marks if m["kind"] == "line"]
        if not lines:
            return part
        u, t = (
            self.material_uv.T
            if (self.course.active or getattr(self, "joined", False))
            and hasattr(self, "material_uv")
            else self.ink_uv(part)
        )
        uv = np.c_[u, t, np.ones((len(t), 4))]
        raster = np.linspace(0, 1, 512)
        ink = np.maximum.reduce(
            [mark_profile(m, raster[None, :], raster[:, None]) for m in lines]
        )
        buf = BytesIO()
        Image.fromarray(np.uint8(255 - 180 * ink)).convert("RGB").save(buf, "PNG")
        return replace(
            part,
            art=uv,
            texture=np.frombuffer(buf.getvalue(), np.uint8),
            origin={"kind": "flow_lines"},
        )
