"""A parametric lock is a strip on the head, never a hidden list of control points."""

import re

import numpy as np

from .designer_hair import _shell, _smooth
from .designer_hair_mesh import SIDES, STEPS, branch as _branch, heights as _heights, piece as _piece, tuft as _tuft
from .designer_strands_presets import CAP, GROUP
from .designer_hair_frame import iris_contact
from .geometry import loft
from .validation import fields, require
from .hair.geometry import arc, ease, length

# All horizontal distances and heights are expressed in the shared neutral
# head frame. Positive angles and positive lateral bends go to screen right.
LIMITS = {
    "length": (18, 480),
    "width": (7, 68),
    "thickness": (0.7, 18),
    "puff": (0, 24),
    "twist": (-55, 55),
    "bend": (-80, 80),
    "curl": (-42, 80),
    "angle": (-180, 180),
    "split": (0, 86),
    "division": (22, 78),
    "stagger": (-55, 55),
    "splay": (0, 85),
    "taper": (20, 95),
    "order": (-32, 32),
}
DEFAULT = {
    "length": 118.0,
    "width": 29.0,
    "thickness": 7.0,
    "profile": "leaf",
    "twist": 0.0,
    "puff": 3.0,
    "bend": 0.0,
    "curl": 0.0,
    "angle": 0.0,
    "split": 0.0,
    "division": 40.0,
    "stagger": 18.0,
    "splay": 29.0,
    "taper": 62.0,
    "order": 0.0,
    "visible": True,
}
PROFILES = {"leaf": "弧形", "ridge": "偏锋", "soft": "柔圆"}
SETTINGS = {"part": (-40, 40), "start": (65, 111), "volume": (0, 36), "turn": (0, 100)}
OPTIONS = dict(
    count=(2, 13),
    layers=(2, 6),
    fringe=(55, 165),
    sides=(100, 340),
    back=(155, 460),
    curl=(-30, 70),
    tuft=(0, 95),
    **SETTINGS,
)


def lock(raw):
    fields(raw, "id group name " + " ".join(DEFAULT))
    s = {**DEFAULT, **raw}
    for k in ["id", "group"]:
        require(
            isinstance(s.get(k), str)
            and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", s[k]),
            "发束与发组需要有效编号",
        )
    require(
        isinstance(s.get("name", ""), str)
        and len(s.get("name", "")) <= 64
        and type(s["visible"]) is bool,
        "发束名称或显示开关无效",
    )
    for k, (lo, hi) in LIMITS.items():
        require(
            type(s[k]) in (int, float) and lo <= s[k] <= hi,
            f"{k} 需要在 {lo} 至 {hi} 之间",
            "range",
            field=k,
        )
    require(
        not s["split"] or s["split"] >= 32, "分叉起点应在 32% 到 86% 之间，设为 0 关闭"
    )
    require(
        isinstance(s["profile"], str) and s["profile"] in PROFILES, "发束截面类型无效"
    )
    return s


def create(options, source=()):
    fields(options, "locks " + " ".join(OPTIONS))
    for k, (lo, hi) in OPTIONS.items():
        x = options.get(k, lo)
        require(
            type(x) in (float, int) and lo <= x <= hi, f"{k} 需要在 {lo} 至 {hi} 之间"
        )
    count = options.get("count", 7)
    layers = options.get("layers", 3)
    require(type(count) is int and type(layers) is int, "刘海数量和鬓发层数需要整数")
    fringe, sides, back = (
        options.get(k, d) for k, d in (("fringe", 111), ("sides", 184), ("back", 222))
    )
    curl = options.get("curl", 24)
    groups, rows = [], []
    for key, label, region in (
        ("front", "刘海", "front"),
        ("side", "鬓发", "side"),
        ("back", "后发", "back"),
        ("crown", "头顶", "crown"),
    ):
        # Carry only the existing material, never the previous guide data.
        palette = next((g for g in source if g["region"] == region), GROUP)
        keep = "color tipColor shadeColor sheenColor dyeStart sheen shineHeight shineWidth grain ink relief shade broken"
        g = {k: palette[k] for k in keep.split()}
        groups.append(
            dict(
                g,
                id=key,
                name=label,
                region=region,
                illustrated=True,
                faceFit=100.0,
                dynamic=region == "crown",
                bones=2,
            )
        )

    def add(id, group, name, angle, drop, width, order, **attrs):
        rows.append(
            lock(
                dict(
                    id=id,
                    group=group,
                    name=name,
                    angle=round(angle, 3),
                    length=drop,
                    width=round(width, 3),
                    order=order,
                    **attrs,
                )
            )
        )

    for i in range(count):
        lane = i - 0.5 * (count - 1)
        side = "L" if lane < 0 else "R" if lane > 0 else ""
        key = "F" + side + str(int(np.ceil(abs(lane))))
        pos = 2 * lane / count
        add(
            key,
            "front",
            "刘海 " + key,
            43 * pos,
            fringe,
            min(53, 166 / count),
            16 - abs(lane),
            taper=52,
        )
    for sign, key, lab in ((-1, "L", "左"), (1, "R", "右")):
        for j in range(layers):
            u = j / (layers - 1)
            add(
                "S" + key + str(j + 1),
                "side",
                f"{lab}鬓 {j + 1}",
                sign * (49 + 30 * u),
                sides + 34 * u,
                min(43.0, 100 / layers),
                9 - j,
                curl=curl + 10 * u,
                taper=69,
            )
        for j in range(6):
            add(
                "B" + key + str(j + 1),
                "back",
                f"{lab}后发 {j + 1}",
                sign * (82 + 98 * (j + 0.5) / 6),
                back - (4 if j % 2 else 0),
                37,
                j % 2,
                curl=curl,
                taper=83,
            )
    tuft = options.get("tuft", 0)
    if tuft:
        require(tuft >= 18, "翘发高度至少 18 毫米，设为 0 关闭")
        add("A", "crown", "翘发", 0, tuft, 16, 20, bend=22)
    edits = options.get("locks", {})
    keys = {r["id"] for r in rows}
    pairs = {k[0] + k[2:] for k in keys if k[1:2] == "R"}
    require(
        isinstance(edits, dict) and set(edits) <= keys | pairs,
        "请检查发束编号",
        "mapping",
    )
    for r in rows:
        key = r["id"]
        if key[1:2] in ("L", "R"):
            paired = edits.get(key[0] + key[2:], {})
            fields(paired, " ".join(DEFAULT))
            r.update(paired)
            if key[1] == "L" and paired:
                for k in ("angle", "bend", "stagger", "twist"):
                    if k in paired and type(paired[k]) in (int, float):
                        r[k] = -paired[k]
                if "division" in paired and type(paired["division"]) in (int, float):
                    r["division"] = 100 - paired["division"]
        patch = edits.get(key, {})
        fields(patch, " ".join(DEFAULT))
        r.update(patch)
        fields_in_pair = (
            edits.get(key[0] + key[2:], {}) if key[1:2] in ("L", "R") else {}
        )
        if "thickness" not in patch and "thickness" not in fields_in_pair:
            width = lock(r)["width"]
            r["thickness"] = round(min(16.0, 0.22 * width + 1.2), 2)
        if "twist" not in patch and "twist" not in fields_in_pair:
            r["twist"] = (-1 if key[1:2] == "L" else 1) * {"side": 9, "back": -5}.get(
                r["group"], 0
            )
    return {
        "preset": "original",
        "base": {"front": False, "back": False},
        "protectEyes": True,
        "foundation": True,
        "cap": dict(
            CAP,
            forehead=52.0,
            hem=max(-170.0, min(-32.0, 192.0 - back)),
            temple=0.73,
            side=1.56,
            drop=0.0,
        ),
        "parametric": {
            "version": 2,
            "part": options.get("part", 0.0),
            "start": options.get("start", 97.0),
            "volume": options.get("volume", 9.0),
            "turn": options.get("turn", min(100, max(0, curl * 2))),
        },
        "groups": groups,
        "strands": rows,
    }


def validate(cfg):
    settings = cfg["parametric"]
    fields(settings, "version " + " ".join(SETTINGS))
    require(
        type(settings.get("version", 1)) is int
        and settings.get("version", 1) in (1, 2),
        "不支持的参数发型版本",
    )
    for key, (lo, hi) in SETTINGS.items():
        require(
            type(settings.get(key)) in (float, int) and lo <= settings[key] <= hi,
            f"{key} 需要在 {lo} 至 {hi} 之间",
        )
    require(
        cfg["foundation"] and cfg["base"] == {"front": False, "back": False},
        "参数发束需要独立底发",
    )
    require(not cfg["cap"]["drop"], "参数发束的底发须与根部对齐")


class Panel:
    def __init__(self, row, group, cfg, forehead):
        self.row, self.group = row, group
        style = cfg["parametric"]
        self.region = group["region"]
        self.fringe = self.region == "front"
        self.height = (
            style["start"] if self.fringe else 123.3 if self.region == "back" else 115.0
        )
        self.drop = row["length"]
        self.part = style["part"]
        self.angle = row["angle"]
        self.sign = -1 if self.angle < 0 else 1
        self.volume = style["volume"]
        self.turn = style["turn"] * 0.01
        self.forehead = forehead * group["faceFit"] * 0.01
        self.offset = 0.0
        self.cap = cfg["cap"]
        self.root = np.deg2rad(self.part if self.region != "back" else self.angle)
        self.seat = _shell(
            self.root,
            np.array(self.height),
            -6.5 * (1.0 - _smooth(self.height, 72.0, 124.0)),
        )
        self.seat[2] -= self.cap["drop"] * _smooth(self.height, 82.0, 124.0)

    def lane(self, t):
        z = self.seat[2] - t * self.drop
        radii = _heights(z)
        r = radii[..., 0]
        # Fan out once, bend once and reserve the last arc for a hook.
        # A signed bend steers the end. There is no periodic disturbance.
        spread = np.sqrt(np.maximum(0.0, 1.0 - (1.0 - t) ** 4))
        az = self.root + (np.deg2rad(self.angle) - self.root) * spread
        steering = self.row["bend"] * t * t * (2.8 * t - 1.8)
        hook = self.row["curl"] * t**8
        if self.region == "side" or self.fringe:
            steering -= self.sign * hook
        elif self.region == "back":
            # Turn the ends toward the cheek at the sides and toward the
            # nape at the back, with no discontinuity between the two.
            steering -= self.sign * hook * np.sin(az) ** 4
        az = az + steering / np.maximum(70.0, r)
        u = np.clip(
            (t - self.row["taper"] * 0.01) / (1.0 - self.row["taper"] * 0.01), 0.0, 1.0
        )
        tip = (1.0 - u**1.65) ** 0.85
        if self.row["split"]:
            # The two children already taper to poles. Leave a finite space
            # between their centres even with tips of exactly equal length.
            tip = 0.33 + 0.67 * tip
        expansion = np.sqrt(np.clip(1.0 - (1.0 - t) ** 5, 0.0, 1.0))
        half = (
            self.row["width"]
            * 0.5
            * (0.015 + 0.985 * tip * expansion)
            / np.maximum(r, 45.0)
        )
        return z, az, half

    def surface(self, t, u, depth):
        z, az, half = self.lane(t)
        az = az + u * half
        root = 1.0 - np.maximum(0.0, 1.0 - t * self.drop / 16.0) ** 2
        w, front, back = np.moveaxis(_heights(z), -1, 0)
        turn = ease((85.0 - z) / 128.0)
        front_weight = ease((np.cos(az) - 0.24) / 0.64)
        # Use a single polar surface for the entire hairstyle. Two locks in
        # different radial lanes stay ordered around the temples as well.
        lift = self.volume * turn * (1.0 - front_weight)
        lift += self.radial(t)
        lift += self.offset + depth * self.row["thickness"] * 0.5
        seat = -6.5 * (1.0 - _smooth(self.height, 72.0, 124.0))
        compressed = 0.055 * (self.offset + depth * self.row["thickness"] * 0.5)
        lift = root * lift + (1.0 - root) * (seat + compressed)
        x = np.sin(az) * (w + lift)
        y = -np.cos(az) * (np.where(np.cos(az) >= 0, front, back) + lift)
        y += self.forehead * 1.52 * front_weight * _smooth(-z, -65.0, 15.0) * root
        # Bend the full width under as it comes back toward the cheek or
        # neck. A shared vertical warp preserves the ordering of all layers.
        # dZ/dz stays positive even at maximum curl.
        cheek = 26.0 * ease((86.0 - np.abs(x)) / 56.0)
        nape = 20.0 * ease((119.0 - np.hypot(x, y)) / 43.0)
        front = ease((18.0 - y) / 61.0)
        z = z + self.turn * (
            front * cheek * ease((-z - 31.0) / 44.0)
            + (1.0 - front) * nape * ease((-z - 57.0) / 40.0)
        )
        return np.stack((x, y, z), axis=-1)

    def rings(self):
        t = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, STEPS)))
        q = np.arange(SIDES) * 2.0 * np.pi / SIDES
        ring = self.surface(t[:, None], np.cos(q)[None], np.sin(q)[None])
        return ring, self.surface(t, 0.0, 0.0), t

    def radial(self, t):
        # Limit undercuts to the last quarter. The same displacement is used
        # to test clearance before making the geometry.
        return -self.row["curl"] * t**7 if self.region == "back" else t * 0.0

    def cover(self, other):
        lo = max(self.seat[2] - self.drop, other.seat[2] - other.drop)
        hi = min(self.seat[2] - 0.25, other.seat[2] - 0.25)
        if hi <= lo:
            return None
        z = hi - (hi - lo) * np.linspace(0.0, 1.0, 141) ** 1.5
        a, b = [(p.seat[2] - z) / p.drop for p in (self, other)]
        _, u, w = self.lane(a)
        _, v, h = other.lane(b)
        extra = (
            0.4
            * max(
                self.row["splay"] if self.row["split"] else 0.0,
                other.row["splay"] if other.row["split"] else 0.0,
            )
            * 0.01
        )
        hit = (
            np.abs((u - v + np.pi) % (np.pi * 2) - np.pi)
            < (w + h) * (1.0 + extra) + 0.012
        )
        if not hit.any():
            return None
        delta = other.radial(b[hit]) - self.radial(a[hit]) + other.offset
        gap = (self.row["thickness"] + other.row["thickness"]) * 0.5 + 0.72
        return delta.min() - gap, delta.max() + gap

    def mesh(self):
        ring, path, t = self.rings()
        if not self.row["split"]:
            v, f = loft(ring)
            u = 0.5 + 0.5 * np.cos(np.arange(SIDES) * 2.0 * np.pi / SIDES)
            uv = np.vstack(
                (
                    np.c_[np.tile(u, len(t)), np.repeat(arc(path), SIDES)],
                    [0.5, 0.0],
                    [0.5, 1.0],
                )
            )
        else:
            # Build one manifold bifurcation in the flat chart, then map the
            # whole chart (both sides and the common edge) onto this head.
            flat, f, uv = _branch(
                *(self.row[k] for k in ("split", "division", "stagger", "splay"))
            )

            def root_spacing(s):
                # Concentrate samples near the scalp like the uncut rings.
                # Keep the cut itself and every child station fixed.
                u = np.clip(s / (0.01 * self.row["split"]), 0.0, 1.0)
                return s * u * (2.0 - u)

            r = root_spacing(-flat[:, 2] / 10.0)
            v = self.surface(r, flat[:, 0], flat[:, 1] * 2.0)
            f = f[:, ::-1].copy()
            # The two tips have different physical lengths but share the
            # same normalised stations. Keep their progress synchronised.
            uv = np.c_[uv[:, 0], np.interp(root_spacing(uv[:, 1]), t, arc(path))]
        return v, f, uv, ring, path


def _pack(panels):
    """Greedy interval colouring of the curved bands. One offset per lock
    prevents solving a collision by adding a wiggle to the middle of a strand."""
    for region in ("front", "side"):
        fan = sorted((p for p in panels if p.region == region), key=lambda a: a.angle)
        for index, p in enumerate(fan):
            radius = max(28.0, np.linalg.norm(p.seat[:2]))
            p.root += (index - 0.5 * (len(fan) - 1)) * 1.15 / radius
    placed = []
    for p in sorted(panels, key=lambda a: (a.row["order"], a.angle)):
        height = 0.0
        blocked = []
        for q in placed:
            interval = p.cover(q)
            if interval is None:
                continue
            blocked.append(interval)
            if p.fringe and q.fringe and p.row["order"] > q.row["order"]:
                height = max(height, interval[1])
        for lo, hi in sorted(blocked):
            if lo + 1.0e-7 < height < hi:
                height = hi
        p.offset = height
        placed.append(p)


def build(cfg, groups, rows, center, scale, eyes, forehead):
    active = [r for r in rows if r["visible"] and groups[r["group"]]["visible"]]
    if cfg["parametric"].get("version") == 2:
        from .designer_hair_volume import build as volume

        yield from volume(cfg, groups, active, center, scale, eyes, forehead)
        return
    panels = [
        Panel(r, groups[r["group"]], cfg, forehead)
        for r in active
        if groups[r["group"]]["region"] != "crown"
    ]
    _pack(panels)
    for p in panels:
        data = p.mesh()
        if eyes and p.fringe:
            for _ in range(6):
                rings = data[3]
                at = iris_contact(rings, center, scale, eyes)
                if at is None:
                    break
                require(
                    at > 5,
                    "发束遮挡眼睛，请减小弯度或宽度",
                    "surface",
                    lock=p.row["id"],
                )
                p.drop *= 0.5 * (1.0 - np.cos(np.pi * (at - 0.5) / (STEPS - 1)))
                data = p.mesh()
            for xy, radius in eyes:
                delta = (data[0][:, [0, 2]] * scale + center[[0, 2]] - xy) / radius
                require(
                    not ((length(delta) < 1.0) & (data[0][:, 1] < -45.0)).any(),
                    "发梢挡眼，请调整长度或方向",
                    "surface",
                    lock=p.row["id"],
                )
        yield _piece(p.row, p.group, data, center, scale)
    for r in active:
        group = groups[r["group"]]
        if group["region"] == "crown":
            yield _piece(r, group, _tuft(r, cfg), center, scale)
