"""Grow forked panels from ordered groups of spatial guides, in head-local mm.

A row is shared by all the guides in that group. Only at a cut do the
successors receive disjoint banks of the same row. No surface fitting after
lofting: an invalid plan is rejected, never pushed apart in mesh space.
"""

from dataclasses import dataclass, replace
from itertools import pairwise
from random import Random

import numpy as np
from scipy.interpolate import BSpline

from ..designer_hair_cage import part_of, subdivide
from ..validation import fields, require, vec
from .forked import ControlNet
from .geometry import length, unit


@dataclass(frozen=True)
class Guide:
    # Cubic Bezier handles for the portion downstream of the shared cross-section.
    controls: np.ndarray
    steps: int
    kept: float = 1.0


@dataclass(frozen=True)
class End:
    point: np.ndarray
    direction: np.ndarray
    steps: int = 5


def radial(a):
    return np.stack((np.sin(a), -np.cos(a), np.zeros_like(a)), axis=-1)


def unit_rows(t):
    return np.column_stack(
        ((1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * t * t * (1 - t), t**3)
    )


def rail_spline(controls):
    """Clamped cubic control polygon. All columns share one parameter."""
    n = len(controls)
    knots = np.r_[np.zeros(3), np.linspace(0, 1, n - 2), np.ones(3)]
    return BSpline(knots, controls, 3)


def smooth_rails(controls):
    return rail_spline(controls)(np.linspace(0, 1, (len(controls) - 1) * 12 + 1))


def control_rows(sections):
    # Knot insertion preserves the designed 3D spline exactly, including
    # endpoints and tangents, while reducing coarse facets around the crown.
    spline = rail_spline(sections)
    breaks = spline.t[3:-3]
    for t in (breaks[1:] + breaks[:-1]) * 0.5:
        spline = spline.insert_knot(t)
    return spline.c


def turn_per_mm(path, spacing=2.0):
    """Compare turns at fixed physical spacing, independent of cage resolution."""
    distance = np.r_[0, np.cumsum(length(np.diff(path, axis=0)))]
    require(np.all(np.diff(distance) > 1e-7), "相邻截面重合", "surface")
    stations = np.linspace(
        0, distance[-1], max(3, int(np.ceil(distance[-1] / spacing)) + 1)
    )
    samples = np.stack([np.interp(stations, distance, v) for v in path.T], axis=1)
    directions = unit(np.diff(samples, axis=0))
    cosine = (directions[1:] * directions[:-1]).sum(1).min()
    return float(np.degrees(np.arccos(np.clip(cosine, -1, 1))))


class Panel:
    """Plan sections and branches only. cage() is the first operation to emit faces."""

    def __init__(self, name, level):
        self.name, self.level = name, level
        self.edit = {}
        self.points = []
        self.tails, self.forks, self.paths, self.skins = [], [], [], []
        self.root = np.empty(0, int)
        self.stems = {}
        self.closed = False
        self.turns = []

    def add(self, xyz):
        start = len(self.points)
        self.points.extend(xyz.reshape(-1, 3))
        return np.arange(start, len(self.points)).reshape(xyz.shape[:-1])

    @staticmethod
    def ring(row):
        return np.r_[row[0], row[1, ::-1]]

    def trunk(self, sections, closed=False):
        self.closed = closed
        ids = self.add(sections)
        if closed:
            # The crown is a real part of the inner hair, without an extra lining.
            ids = np.concatenate([ids, ids[:, :, :1]], axis=2)
            self.poles = self.add(sections[0].mean(1) + [0, 0, 5.7])
        else:
            self.root = self.ring(ids[0])
        self.skins.append(ids)
        return ids

    def stems_at(self, ids, paths):
        # Guides run down the middle of each prospective lock even where
        # several of them are still on one sheet. Never draw a fake Y.
        smooth = smooth_rails(paths)
        for j in range(1, ids.shape[-1], 2):
            self.stems[int(ids[-1, 0, j])] = smooth[:, j - 1 : j + 2]

    @staticmethod
    def bridge(quads, ids, closed=False):
        for prev, nxt in pairwise(ids):
            for side in (0, 1):
                a, b = prev[side], nxt[side]
                if side:
                    a, b = a[::-1], b[::-1]
                row = np.c_[a[:-1], a[1:], b[1:], b[:-1]]
                # Both skins of a thin non-planar quad must use the same diagonal.
                quads.extend(np.roll(row, 1, axis=1) if side else row)
            if not closed:
                a, b = prev, nxt
                quads.append([a[1, 0], a[0, 0], b[0, 0], b[1, 0]])
                quads.append([a[0, -1], a[1, -1], b[1, -1], b[0, -1]])

    def split(self, parent, children):
        # Adjacent children literally share both IDs on the cut edge.
        require(parent.shape[-1] == len(children) * 2 + 1, "分叉没有覆盖整个截面")
        offsets = self.edit.get("tips", {})
        require(
            set(offsets) <= {str(j) for j in range(len(children))},
            "发梢编号不存在",
            panel=self.name,
        )
        for i, child in enumerate(children):
            if i:
                self.forks.append(parent[-1, :, 2 * i])
            inlet = parent[-1, :, 2 * i : 2 * i + 3]
            key = int(inlet[0, 1])
            start, prev = self.stems[key][-1, 1], self.stems[key][-2, 1]
            shift = vec(offsets.get(str(i), [0, 0, 0]))
            require(length(shift) <= 25, "发梢位移最多 25 mm")
            self.tail(
                inlet,
                side_curve(
                    start,
                    start - prev,
                    child.point + shift,
                    child.direction,
                    child.steps,
                ),
            )

    def tail(self, inlet, guide):
        # Choose the first admissible set of handles. Preserve root, cut,
        # inherited tangent and tip. Never re-fit emitted vertices.
        a, b, c, d = guide.controls
        for keep in (1.0, 0.8, 0.55, 0.3, 0.0):
            handle = d - length(d - c) * unit(
                keep * unit(d - c) + (1 - keep) * unit(d - a)
            )
            ctrl = np.stack((a, b, handle, d))
            rows, thick, rails, turns = self.trajectory(inlet, Guide(ctrl, guide.steps))
            if turns[1] <= 10 and max(turns) <= 16:
                break
        else:
            require(
                False,
                "发束转弯太急，请减小末端偏移或提前分叉",
                "surface",
                panel=self.name,
                tip=len(self.paths),
                turns=turns,
            )
        self.turns.append((turns[1], max(turns[0], turns[2]), keep * guide.kept))
        self.paths.append(rails[:, 1])
        sampled = np.stack((rows + thick, rows - thick), axis=1)[9::10]
        ids = self.add(sampled)
        net = np.concatenate([inlet[None], ids])
        self.skins.append(net)
        pole = int(self.add(d))
        self.tails.append((net, pole))

    def trajectory(self, inlet, guide):
        p = np.asarray(self.points)[inlet]
        mid = p.mean(0)
        a, b, _, d = guide.controls
        require(length(a - mid[1]) < 1e-6, "分支没有接到上游中轴")
        # An analytic 3D guide owns the direction and bend. The taper owns
        # width. Neither is derived by offsetting or smoothing the final mesh.
        # Solve the continuous section trajectory, then take only the cage stations.
        t = np.arange(1, guide.steps * 10) / (guide.steps * 10)
        path = unit_rows(t) @ guide.controls
        derivative = (
            3
            * np.column_stack(((1 - t) ** 2, 2 * t * (1 - t), t * t))
            @ np.diff(guide.controls, axis=0)
        )
        forward = unit(derivative)
        width = length(mid[2] - mid[0])
        across = unit(mid[2] - mid[0])
        normal = unit(p[0, 1] - p[1, 1])
        # Transport changes in direction relative to the fork tangent.
        # An absolute projection would rotate the first row through its neighbour.
        base_tangent = unit(b - a)
        spin = np.cross(base_tangent, forward)
        u = np.cross(spin, across)
        denom = 1.0 + forward @ base_tangent
        require(denom.min() > 1.0e-5, "分支沿原路折返", "surface", panel=self.name)
        across = unit(across + u + np.cross(spin, u) / denom[:, None])
        # Ease the rotation out of the fork to keep the two skin edges
        # advancing together. Transport the entire section, not single points.
        blend = (t * t * (3 - 2 * t))[:, None]
        # Match the two incoming bank tangents, not only their average.
        # The parallel component is taper and the transverse component is twist.
        stem = self.stems[int(inlet[0, 1])]
        speeds = unit(stem[-1] - stem[-2])
        rate = (speeds[2] - speeds[0]) * 3 * length(b - a) / width
        basis = unit(mid[2] - mid[0])
        twist = rate - (basis @ rate) * basis
        across = unit(
            (1.0 - blend) * basis
            + blend * across
            + (t * (1.0 - t) ** 2)[:, None] * twist
        )
        outward = unit(np.cross(across, forward))
        if outward[0] @ normal < 0:
            outward *= -1
        require(np.all(np.sum(outward[:-1] * outward[1:], axis=1) > 0), "发梢截面翻转")
        # Strictly decreasing width. A finite slope near the tip avoids a blunt cap.
        fall = (1 - t**1.8) * (1 - np.clip(-basis @ rate, 0.03, 0.6) * t)
        W = width * fall
        offset = across[:, None] * W[:, None, None] * np.array([-0.5, 0, 0.5])[:, None]
        h = 0.5 * length(p[0, 1] - p[1, 1])
        thick = (
            outward[:, None]
            * (h * fall**0.82)[:, None, None]
            * np.array([0.125, 1.0, 0.125])[:, None]
        )
        start = 0.5 * (mid[2] + mid[0]) - mid[1]
        # Carry the bank tangent through the opening, fading it only after
        # the split. Both banks inherit the same offset, preserving taper.
        change = (0.5 * (speeds[0] + speeds[2]) - speeds[1]) * 3 * length(b - a)
        bend = start * (1.0 - blend) + change * (t * (1.0 - t) ** 2)[:, None]
        rows = path[:, None] + offset + bend[:, None] * np.array([1.0, 0, 1.0])[:, None]
        rails = np.concatenate((stem, rows, np.tile(d, (1, 3, 1))))
        turns = [turn_per_mm(r) for r in rails.transpose(1, 0, 2)]
        return rows, thick, rails, turns

    def cage(self):
        quads, tris = [], []
        first = self.skins[0][0]
        if self.closed:
            for side, (ring, pole) in enumerate(zip(first, self.poles)):
                for a, b in pairwise(ring):
                    tris.append([a, pole, b] if side == 0 else [b, pole, a])
        else:
            a, b = first
            quads.extend(np.c_[a[1:], a[:-1], b[:-1], b[1:]])
        for i, grid in enumerate(self.skins):
            self.bridge(quads, grid, self.closed and i == 0)
        for net, pole in self.tails:
            ring = self.ring(net[-1])
            tris.extend(np.c_[ring, np.roll(ring, -1), np.full(len(ring), pole)])
        return ControlNet(
            np.asarray(self.points),
            np.asarray(quads),
            np.asarray(tris),
            self.root,
            self.forks,
            self.tails,
            [],
            skins=self.skins,
        )


def section(points, normals, thickness):
    # One center and two banks per guide. Soften an interior crease until
    # the actual split. The controls on either side stay on the same skin.
    offset = normals * (0.5 * thickness)[..., None]
    return np.stack([points + offset, points - offset], axis=1)


def side_curve(start, tangent, destination, end_tangent, steps):
    chord = destination - start
    d = length(chord)
    require(d > 1, "发梢与分叉点过近")
    # Resolve end direction before emitting the first section. Keep the
    # inherited tangent and destination fixed throughout the search.
    t = np.linspace(0.0, 1.0, 41)
    for weight in (1.0, 0.85, 0.67, 0.5, 0.3, 0.0):
        exit = unit(weight * unit(end_tangent) + (1 - weight) * unit(chord))
        controls = np.array(
            [
                start,
                start + unit(tangent) * d * 0.36,
                destination - exit * d * 0.35,
                destination,
            ]
        )
        tangents = unit(np.diff(unit_rows(t) @ controls, axis=0))
        if (tangents[1:] * tangents[:-1]).sum(1).min() >= np.cos(np.radians(6.0)):
            return Guide(controls, steps, weight)
    require(False, "发梢偏离原发流太远")


class LayeredCut:
    """One guide family. Endpoints, elevations and exit tangents live in 3D."""

    def __init__(
        self,
        seed=7,
        *,
        length=1.0,
        curl=0.72,
        part=-0.14,
        volume=0.5,
        edits=None,
        sheets=None,
    ):
        require(type(seed) is int and 0 <= seed < 2**31, "发型种子无效")
        require(
            0.88 <= length <= 1.12
            and 0 <= curl <= 1
            and -0.25 <= part <= 0.25
            and 0 <= volume <= 1,
            "发型控制超出范围",
        )
        self.length = length
        self.curl = curl
        self.part = part * 70
        self.volume = volume
        self.seed = seed
        self.edits = {} if edits is None else edits
        self.sheets = sheets
        require(isinstance(self.edits, dict), "edits 需要按发面名指定")
        for name, edit in self.edits.items():
            fields(edit, "splitMm thickness tips")
            require(name != "inner", "内层承托面由整头参数控制")
            require(
                type(edit.get("splitMm", 0)) in (float, int)
                and abs(edit.get("splitMm", 0)) <= 12,
                "切口移动范围为正负 12 mm",
            )
            require(
                type(edit.get("thickness", 1)) in (float, int)
                and 0.55 <= edit.get("thickness", 1) <= 1.5,
                "厚度倍数应在 0.55 到 1.5 之间",
            )
            require(isinstance(edit.get("tips", {}), dict), "tips 需要按发梢编号指定")

    def shape(self, p):
        # Apply common proportions to guide coordinates before sections are built.
        # The crown and all layers shift together along the same parting.
        f = np.clip(p[..., 2] / 132.0, 0.0, 1.0)
        scale = 1.0 + 0.054 * (self.volume - 0.5)
        return p * [scale, scale, 1.0] + np.stack(
            ((self.part + 9.8) * 0.45 * f**2, 0 * f, 0 * f), axis=-1
        )

    def fan(self, panel, bounds, knots, *, closed=False, support=None):
        # The guide positions are sampled across the comb in order at each
        # knot. Each row may move, change depth and sweep independently.
        angles = np.r_[
            np.array([[a, (a + b) / 2] for a, b in pairwise(bounds)]).ravel(),
            bounds[-1],
        ]
        r, z, shift, depth = np.array([row[:4] for row in knots], float).T
        spans = []
        for row in knots:
            if np.isscalar(row[4]):
                spans.append(angles + row[4])
            else:
                spans.append(
                    np.interp(
                        np.arange(len(angles)), np.arange(len(bounds)) * 2, row[4]
                    )
                )
        f = np.linspace(0, 1, len(r))[:, None]
        a = np.radians(spans)
        p = radial(a) * r[:, None, None]
        p[:, :, 0] += shift[:, None]
        p[:, :, 1] -= np.cos(a) * depth[:, None]
        p[:, :, 2] = z[:, None]
        if support is not None:
            # Under the fringe the inner sheet follows the brow arc. Fade
            # that profile circumferentially rather than adding a patch.
            forward, rise = np.asarray(support).T
            weight = np.maximum(np.cos(a), 0) ** 6
            p[:, :, 1] -= weight * forward[:, None]
            p[:, :, 2] += weight * rise[:, None]
        p = self.shape(p)
        # Surface normals are evaluated at the guide controls before meshing.
        along = np.gradient(p, axis=0)
        across = np.stack(
            [
                r[:, None] * np.cos(a),
                (r + depth)[:, None] * np.sin(a),
                np.zeros_like(a),
            ],
            axis=2,
        )
        n = unit(np.cross(along, across))
        h = np.full(a.shape, 4.8 if closed else 4.4)
        h[:, ::2] *= 0.75 - 0.57 * f**2
        if not closed:
            h[:, [0, -1]] *= 0.22
            h[:2] *= np.array([0.17, 0.52])[:, None]
        if closed:
            n[0] = [0, 0, 1]
        if not closed:
            p[:, 1::2] += (
                n[:, 1::2]
                * ((3.7 if panel.level == 1 else 2.2) * np.sin(np.pi * f * 0.83) ** 2)[
                    :, :, None
                ]
            )
        if not closed:
            # An extra inlet station keeps smoothing from dragging the roots outward.
            cross = p[0].copy()
            cross[:, 1] *= 0.84
            cross[:, 2] = 133 + (cross[:, 2] - 133) * 0.88
            lead = 0.24
            seam = self.shape(np.array([-4.3, 0.0, 133.0]))[0]
            cross[:, 0] = seam + 0.32 * (cross[:, 0] - seam)
            p = np.concatenate(
                [cross[None], ((1 - lead) * p[0] + lead * p[1])[None], p[1:]]
            )
            n = np.concatenate(
                [n[:1], unit((1 - lead) * n[0] + lead * n[1])[None], n[1:]]
            )
            h = np.vstack((h[0] * 0.40, (1.0 - lead) * h[0] + lead * h[1], h[1:]))
            # All outer groups approach one continuous crown profile. Retain
            # their depth order and individual vertices at the part. The same
            # scale tapers the section so stacked roots have room to separate.
            radius_sq = (p[:, :, :2] ** 2).sum(2)
            follow = 0.62 * np.exp(-radius_sq / 58**2)
            dome = 139.0 - 0.0028 * radius_sq
            p[:, :, 2] += follow * (dome - p[:, :, 2])
            h *= 1.0 - 0.84 * follow
        return self.inlet(panel, p, n, h, closed)

    def inlet(self, panel, p, n, h, closed=False):
        panel.edit = self.edits.get(panel.name, {})
        travel = panel.edit.get("splitMm", 0)
        if travel:
            require(p.shape[1] > 3, "单尖没有分叉可移动", panel=panel.name)
            tangent = p[-1] - p[-2]
            require(
                length(tangent).min() + travel > 2,
                "分叉不能越过上一排",
                panel=panel.name,
            )
            p[-1] += travel * unit(tangent)
        rows = control_rows(section(p, n, h * panel.edit.get("thickness", 1)))
        ids = panel.trunk(rows[:, :, :-1] if closed else rows, closed)
        panel.stems_at(ids, p)
        return p, ids

    def from_sheets(self):
        # XYZ banks and centerlines from paired front/side references. No
        # inference from the built-in preset or a previously generated mesh.
        import re

        require(
            isinstance(self.sheets, list) and 1 <= len(self.sheets) <= 64,
            "需要 1 到 64 组自定义发面",
        )
        panels = []
        for sheet in self.sheets:
            fields(sheet, "id level rows tips thicknessMm")
            key = sheet.get("id")
            require(
                isinstance(key, str)
                and re.fullmatch(r"[\w.-]{1,60}", key)
                and key != "inner"
                and all(k.name != key for k in panels),
                "发面编号无效或重名",
            )
            level = sheet.get("level", 1)
            require(type(level) is int and 0 <= level <= 3, "level 应为 0 到 3")
            tips = sheet.get("tips")
            require(
                isinstance(tips, list) and 1 <= len(tips) <= 16,
                "每组需要 1 到 16 个发尖",
            )
            p = np.array(sheet.get("rows"), float)
            require(
                p.ndim == 3
                and p.shape[1:] == (2 * len(tips) + 1, 3)
                and 4 <= len(p) <= 32
                and np.isfinite(p).all(),
                "每排按边、中轴、边交替排列，列数为发尖数的两倍加一，需要 4 到 32 排",
            )
            across = np.gradient(p, axis=1)
            n = unit(np.cross(np.gradient(p, axis=0), across))
            require(
                length(n).min() > 0.99
                and np.all((n[1:] * n[:-1]).sum(2) > 0)
                and np.all((n[:, 1:] * n[:, :-1]).sum(2) > 0),
                "截面翻转或退化",
                panel=key,
            )
            depth = sheet.get("thicknessMm", 4.0)
            require(
                type(depth) in (float, int) and 0.2 <= depth <= 20,
                "厚度范围为 0.2 到 20 mm",
            )
            h = np.full(p.shape[:2], float(depth))
            h[:, ::2] *= np.linspace(0.65, 0.16, len(p))[:, None]
            h[:, [0, -1]] *= 0.25
            h[:2] *= np.array([0.18, 0.68])[:, None]
            panel = Panel(key, level)
            _, ids = self.inlet(panel, p, n, h)
            children = []
            for j, t in enumerate(tips):
                fields(t, "end direction")
                end = vec(t.get("end"))
                direction = vec(t.get("direction", end - p[-1, 2 * j + 1]))
                require(length(direction) > 1e-6, "发梢需要有效出射方向")
                children.append(End(end, direction, 6))
            panel.split(ids, children)
            panels.append(panel)
        return panels

    def plan(self):
        panels = self.preset() if self.sheets is None else self.from_sheets()
        unknown = set(self.edits) - {p.name for p in panels}
        require(not unknown, f"不存在的发面 {sorted(unknown)}")
        return panels

    def preset(self):
        rng = Random(self.seed)
        s, L, C = -9.8, self.length, 0.22 + 0.7 * self.curl
        panels = []

        # Radii are measured from the standard head's vertical axis. Knots
        # give the front and profile stations of each continuous guide group.
        def tip(angle, radius, z, slope, turn, steps=5):
            a = np.radians(angle)
            end = self.shape(radius * radial(a) + [0, 0, z])
            direction = radial(a) * slope + radial(a + np.pi / 2) * turn + [0, 0, -1]
            return End(end, direction, steps)

        base = Panel("inner", 0)
        bounds = [
            -180,
            -158,
            -136,
            -112,
            -90,
            -67,
            -41,
            -20,
            0,
            20,
            41,
            67,
            90,
            112,
            136,
            158,
            180,
        ]
        p, ids = self.fan(
            base,
            bounds,
            [
                (8, 125, s * 0.46, 0, 0),
                (15, 125, s * 0.46, 2, 0),
                (49, 111, s * 0.29, 1, 0),
                (72, 92, s * 0.14, 1, 0),
                (88, 68, 0, 0, 0),
                (94, 39, 0, 0, 0),
            ],
            closed=True,
            support=[(0, 0), (36, 6), (32, 7), (18, 6), (8, 0), (0, 0)],
        )
        base.split(
            ids[:, :, 12:21],
            [
                tip(*v, steps=3)
                for v in (
                    [
                        (-36, 95, 9, -0.12, -0.45),
                        (-12, 96, 11, -0.05, -0.3),
                        (14, 96, 8, -0.2, 0.4),
                        (33, 94, 11, -0.1, 0.56),
                    ]
                )
            ],
        )
        # The two ends of the nape strip are the sideburns. Join the
        # wraparound column once, avoiding a vertical join at the rear.
        cols = np.r_[np.arange(20, 32), np.arange(0, 13)]
        prev = ids[:, :, cols]
        angles = np.r_[bounds[10:-1], np.array(bounds[:7]) + 360]
        a = np.interp(np.arange(25), np.arange(13) * 2, angles)
        knots = np.array(
            [[95, 20, 7], [93, -10, 14], [91, -55, 20], [88, -98, 24], [83, -126, 10]],
            float,
        )
        d, z, twist = knots.T
        b = np.radians(a[None] + twist[:, None] * ((180 - a) / 139))
        v = radial(b) * (d[:, None, None])
        v[:, :, 2] = z[:, None] * L
        v = self.shape(v)
        n = radial(b)
        h = np.full(b.shape, 5.0)
        h[:, ::2] *= np.linspace(0.78, 0.15, len(v))[:, None]
        h[:, [0, -1]] *= 0.20
        lower = base.add(section(v, n, h))
        base.skins.append(np.concatenate([prev[-1:], lower]))
        base.stems_at(lower, np.concatenate((p[:, cols], v)))
        base.forks.extend([ids[-1, :, 12], ids[-1, :, 20]])
        children = []
        for j in range(12):
            k = min(j, 11 - j)
            sign = 1 if j < 6 else -1
            angle = (
                np.degrees(b[-1, 2 * j + 1])
                + sign * [-10, -8, -4, 4, 6, 9][k]
                + rng.uniform(-1.8, 1.8)
            )
            radius = [47, 75, 99, 85, 82, 76][k] + rng.uniform(-2, 2)
            z = ([-164, -162, -171, -157, -161, -158][k] + rng.uniform(-4, 4)) * L
            children.append(
                tip(
                    angle,
                    radius,
                    z,
                    [-2.8, -1, 3.0, 1.0, -0.6, -0.5][k] * C,
                    sign * [-1.4, -0.68, 0.8, 1.4, 1.0, 1.6][k],
                    4,
                )
            )
        base.split(lower, children)
        panels.append(base)

        for side in (-1, 1):
            label = "left" if side < 0 else "right"
            outer = Panel("cascade." + label, 1)

            def band(*args, sign=side):
                return np.array(args) * sign

            knots = [
                (5, 133, s * 0.45, 7, 0),
                (41, 125, s * 0.32, 14, 0),
                (72, 107, s * 0.21, 7, -side * 2),
                (94, 82, 0, 2, -side * 4),
                (103, 53, 0, 0, band(44, 66, 94, 121, 150, 179) + [0, 0, 1, 3, 6, 8]),
                (106, 19, 0, 0, band(51, 73, 99, 123, 152, 179) + [0, 0, 1, 4, 8, 10]),
                (109, -14, 0, 0, band(53, 78, 103, 129, 153, 179) + [0, 0, 1, 4, 6, 7]),
                (
                    113,
                    -50 * L,
                    0,
                    0,
                    band(59, 85, 110, 136, 157, 179) + [0, 0, 0, 0, 1, 2],
                ),
                (
                    111,
                    -84 * L,
                    0,
                    0,
                    band(59, 84, 109, 137, 158, 179) + [0, 0, -1, -3, -6, -9],
                ),
                (
                    106,
                    -111 * L,
                    0,
                    0,
                    band(54, 80, 108, 135, 157, 179) + [0, 0, -1, -5, -11, -14],
                ),
            ]
            p, ids = self.fan(outer, band(48, 73, 99, 125, 154, 179), knots)
            children = []
            for j in range(5):
                angle = side * ([40, 87, 121, 141, 165][j] + rng.uniform(-2, 2))
                radius = [67, 126, 105, 108, 109][j] + rng.uniform(-1, 1)
                end = ([-173, -154, -156, -175, -179][j] + rng.uniform(-4, 4)) * L
                children.append(
                    tip(
                        angle,
                        radius,
                        end,
                        [-3.1, 5.0, 1.0, -2.2, -1.5][j] * C,
                        side * [-1.9, 0.4, 1.7, 2.0, 1.5][j],
                        5,
                    )
                )
            outer.split(ids, children)
            panels.append(outer)

            cheek = Panel("temple." + label, 2)
            knots = [
                (5, 135, s * 0.42, 9, 0),
                (39, 131, s * 0.42, 11, -side * 1),
                (74, 117, s * 0.18, 14, -side * 3),
                (99, 89, 0, 5, -side * 5),
                (113, 51, 0, 0, band(35, 47, 61, 78)),
                (118, 15, 0, 0, band(34, 46, 62, 82)),
                (121, -36, 0, 0, band(33, 44, 63, 88)),
            ]
            p, ids = self.fan(cheek, band(35, 51, 68, 89), knots)
            cheek.split(
                ids,
                [
                    tip(
                        side * angle,
                        rad,
                        z * L + rng.uniform(-2, 2),
                        slope * C,
                        side * turn,
                        7,
                    )
                    for angle, rad, z, slope, turn in [
                        (29, 102, -73, -0.5, -1.5),
                        (28, 101, -115, -1.0, -3.1),
                        (109, 121, -149, -1.5, -0.3),
                    ]
                ],
            )
            panels.append(cheek)

            fringe = Panel("fringe." + label, 3)
            start = [(3, 136, s * 0.43, 7, 0), (38, 135, s * 0.38, 12, 0)]
            if side < 0:
                arc = [-2, -17, -33]
                knots = start + [
                    (72, 120, s * 0.35, 23, [-9, -21, -32]),
                    (92, 96, 0, 19, [-12, -23, -35]),
                    (105, 64, 0, 12, [-15, -26, -35]),
                    (107, 25, 0, 7, [-18, -28, -34]),
                ]
                ends = [(-25, 103, -13, -0.45, 0.35), (-37, 108, -13, -0.4, -0.92)]
            else:
                arc = [2, 12, 24, 38]
                knots = start + [
                    (73, 121, s * 0.35, 23, [-7, 3, 17, 29]),
                    (92, 96, 0, 15, [-13, -1, 16, 29]),
                    (103, 63, 0, 7, [-16, -3, 13, 34]),
                    (108, 25, 0, 2, [-15, -2, 15, 36]),
                ]
                ends = [
                    (2, 105, -13, -0.25, 1.9),
                    (19, 106, -19, -0.3, 2.25),
                    (38, 108, -10, -0.4, 2.6),
                ]
            p, ids = self.fan(fringe, arc, knots)
            fringe.split(ids, [tip(*v) for v in ends])
            panels.append(fringe)

            veil = Panel("wisp." + label, 3)
            p, ids = self.fan(
                veil,
                band(39, 57),
                [
                    (7, 137, s * 0.37, 11, 0),
                    (43, 136, s * 0.34, 13, side * 1),
                    (78, 121, 0, 14, side * 2),
                    (105, 96, 0, 9, side * 3),
                    (121, 52, 0, 4, band(48, 59)),
                    (128, 8, 0, 3, band(52, 61)),
                    (134, -29, 0, 0, band(61, 68)),
                ],
            )
            veil.split(ids, [tip(side * 84, 132, -96 * L, -2.4, side * 0.85, 7)])
            panels.append(veil)
        # One unbroken sweep passes over the centre line and parts at the nape.
        fall = Panel("sweep", 2)
        p, ids = self.fan(
            fall,
            [135, 162, 186, 211],
            [
                (5, 135, s * 0.45, 3, 0),
                (43, 129, 0, 13, 0),
                (80, 109, 0, 8, [140, 165, 190, 212]),
                (105, 81, 0, 5, [141, 166, 189, 212]),
                (114, 41, 0, 5, [142, 166, 188, 213]),
                (118, 3, 0, 3, [146, 169, 192, 216]),
                (122, -37, 0, 0, [154, 176, 198, 222]),
                (121, -74 * L, 0, 0, [163, 184, 207, 226]),
                (119, -94 * L, 0, 0, [170, 192, 209, 227]),
            ],
        )
        fall.split(
            ids,
            [
                tip(193, 121, -154 * L, -0.55, 1.83, 5),
                tip(218, 119, -164 * L, -0.73, 1.6, 6),
                tip(224, 118, -139 * L, -0.43, -0.67, 5),
            ],
        )
        panels.append(fall)

        # An opposite sweep travels over the first one at the back.
        lock = Panel("overlap", 3)
        p, ids = self.fan(
            lock,
            [184, 205, 228],
            [
                (8, 138, s * 0.41, 6, 0),
                (44, 132, s * 0.3, 14, 3),
                (83, 115, 0, 11, [190, 211, 234]),
                (110, 84, 0, 8, [192, 212, 236]),
                (122, 44, 0, 6, [194, 214, 235]),
                (129, 0, 0, 4, [193, 211, 232]),
                (132, -38 * L, 0, 3, [189, 208, 227]),
                (132, -70 * L, 0, 1, [179, 196, 213]),
            ],
        )
        lock.split(
            ids,
            [
                tip(166, 127, -127 * L, -0.3, -0.48, 5),
                tip(184, 128, -157 * L, -0.7, 0.7, 6),
            ],
        )
        panels.append(lock)
        return panels

    def build(self, plan=None):
        nets, parts, guides = {}, {}, {}
        for panel in self.plan() if plan is None else plan:
            cage = panel.cage()
            net = subdivide(cage)
            for surface in (cage, net):
                for ids, _ in surface.tails:
                    row = surface.vertices[ids].mean(axis=1)
                    widths = length(row[:, 0] - row[:, -1])
                    require(
                        np.all(np.diff(widths) < 0), "分叉后宽度出现反弹", "surface"
                    )
            part = part_of(net, panel.name)
            part = replace(part, origin={"level": panel.level, "kind": "guide_panel"})
            nets[part.name] = cage
            parts[part.name] = part
            guides[part.name] = panel.paths
        return nets, parts, guides
