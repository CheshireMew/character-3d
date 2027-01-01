"""Build a layered haircut in the same editable guide format as hand-drawn locks.

Lengths refer to the Designer's normalized 218 mm head. Angles on the dome
increase from the forehead to the nape. A pair shares a single authored guide.
"""

from math import pi, sin

from .designer_axis_flow import scalar
from .validation import fields, require

RANGES = {
    # lower bound, default, upper bound
    "length": (188, 224, 335),
    "width": (218, 264, 330),
    "fall": (104, 127, 150),
    "curl": (0, 0.54, 1),
    "weave": (0, 0.45, 1),
    "feather": (0, 0.5, 1),
    "graduation": (0, 0, 1),
    "tuft": (0, 0, 82),
    "air": (0, 0.5, 1),
    "opening": (112, 132, 152),
    "cheek": (39, 62, 78),
    "wrap": (0, 0, 1),
    "sideCurl": (0, 0, 1),
}
COUNTS = {"layers": (0, 2, 4), "wisps": (0, 1, 3)}
CHOICES = {
    "fringe": ["cross", "curtain", "sweep"],
    "direction": [1, -1],
    "back": ["cascade", "drape"],
    "flyaway": ["local", "trailing"],
    "parting": ["loose", "shared"],
}


def parameters(q):
    fields(q, " ".join((*RANGES, *COUNTS, *CHOICES)))
    parsed = {}
    for key, (lo, default, hi) in RANGES.items():
        parsed[key] = scalar(q, key, default, lo, hi)
    for key, (lo, default, hi) in COUNTS.items():
        n = q.get(key, default)
        require(type(n) is int and lo <= n <= hi, f"{key} 需要 {lo} 到 {hi} 的整数")
        parsed[key] = n
    for key, options in CHOICES.items():
        v = q.get(key, options[0])
        require(type(v) is type(options[0]) and v in options, f"{key} 需要 {options}")
        parsed[key] = v
    return parsed


def line(u, drift, start=0.28, end=0.89, width=0.016):
    return {
        "kind": "line",
        "across": u,
        "drift": drift,
        "start": start,
        "end": end,
        "width": width,
    }


def fork(side, at, share, spread, shorter):
    return {
        "side": side,
        "at": at,
        "share": share,
        "splay": spread,
        "stagger": shorter,
        "bend": 1.75,
    }


class Cut:
    """Construct in occlusion order: lining, perimeter, overlapping tiers, flyaways."""

    def __init__(self, spec):
        self.q = spec
        self.axes = []
        self.top = 127
        self.hem = self.top - spec["length"]
        self.half = spec["width"] / 2
        self.turn = spec["curl"]
        self.detail = spec["feather"]
        self.hand = spec["direction"]
        self.cross = spec["weave"]
        self.cascade = spec.get("back", "drape") == "cascade"
        self.local = spec.get("flyaway", "trailing") == "local"
        self.graduated = (
            self.cascade and spec["layers"] > 0 and spec.get("graduation", 0) > 0
        )
        self.span = self.top - self.hem
        self.wrap = spec.get("wrap", 0)
        self.side_curl = spec.get("sideCurl", 0)
        self.shared = spec.get("parting") == "shared"
        self.packed = self.shared and self.local and spec["wisps"] > 0

    def add(self, key, **kwargs):
        self.axes.append({"id": key, "flow": kwargs})

    def layout(self):
        # Front and side share the same radial shell. Lock the junction on
        # both sides, even where a third lock would hide a projection gap.
        joins = [
            {
                "panels": [f"fringe.{key}", "frame" + suffix],
                "views": [v * h for v in range(0, 91, 15)],
                "heights": [max(-6, 119 - 0.92 * self.q["fall"]), 105],
                "maxGap": 0,
            }
            for h, key, suffix in ((1, "R", ""), (-1, "L", ".mirror"))
        ]
        peak = self.hem + 0.239 * self.span
        hidden = []
        if self.shared and self.cascade and self.cross and self.q["layers"]:
            # Only the crossing pair and its central bed may be visible at
            # the part. A lower tier poking between them leaves a wedge.
            hidden.append(
                {
                    "view": "back",
                    "rect": [-7, self.top - 28, 7, self.top - 15],
                    "panels": ["weave.near", "weave.far", "weave.base"],
                    "min": 1,
                }
            )
        if self.local:
            hidden.append(
                {
                    "view": "front",
                    "rect": [-2, 109, 2, 111],
                    "panels": ["underlayer"],
                    "max": 0,
                }
            )
            edge = self.q["opening"] / 2
            low = max(0, joins[0]["heights"][0] + 5)
            for sign, suffix, key in ((1, "", "R"), (-1, ".mirror", "L")):
                a, b = sorted((sign * (edge - 6), sign * (edge + 1)))
                hidden.append(
                    {
                        "view": "front",
                        "rect": [a, low, b, low + 35],
                        "panels": ["fringe." + key, "frame" + suffix],
                        "min": 1,
                    }
                )
        return {
            "surface": {
                "root": [0, 52, self.top - 18],
                "drop": self.q["fall"],
                "reach": 51 if self.local else 56,
                "tuck": 17 if self.local else 22,
                "radius": 120 if self.local else 300,
                "arch": 2.45,
                "puff": 2.5,
                **({"wrap": self.wrap} if self.wrap else {}),
            },
            "clearance": 0.16,
            "seat": 0.13,
            "cohesion": 0.98,
            "fairDepth": 0.50 if self.cascade else 0,
            "joinRoots": self.local or self.shared,
            "step": 8,
            "columns": 3,
            "maxTriangles": 156000,
            "guard": {
                "strict": True,
                "cover": 0.38,
                "maxGap": 1,
                "maxDrift": 2.7,
                "maxAngle": 28,
                **({"flankGap": 2} if self.packed else {}),
                **({"minProfile": self.wrap * 0.5} if self.wrap else {}),
                **(
                    {"minTurnIn": self.side_curl * self.half * 0.10}
                    if self.local and self.side_curl and self.q["wisps"]
                    else {}
                ),
                **(
                    {"maxReversal": 1, "rootFloor": 102, "maxForehead": 28}
                    if self.local
                    else {}
                ),
                "joins": joins,
                **({"visibility": hidden} if hidden else {}),
            },
            "mantle": {
                "radii": [92, 99, 108],
                "equator": self.top - 108,
                "part": {"crest": 4.5, "gap": 0.25},
                "step": 9,
                "columns": 2,
                "lining": {
                    "front": 41,
                    "temple": 57,
                    "end": self.hem + 0.205 * self.span,
                    "thickness": 4,
                    "tuck": 10,
                },
                "balance": {"maxShift": 27, "spacing": 3.5},
                "silhouette": {
                    "halfWidth": self.half,
                    "widestAt": peak,
                    "roundness": 1.96,
                    "inset": self.half * 0.135 * self.q["air"]
                    if self.q["wisps"] > 1
                    else (self.half * 0.045 if self.cascade and self.q["wisps"] else 0),
                    "hem": self.hem + 0.15 * self.span,
                    "flare": -self.half * (0.016 + 0.024 * self.turn),
                    "tolerance": 7,
                },
            },
        }

    def bangs(self):
        fall = self.q["fall"]
        style = self.q["fringe"]
        if style != "curtain":
            self.add(
                "fringe.base",
                width=61,
                rootWidth=11,
                drop=fall * 0.955,
                thickness=10,
                depth=-8,
                sweep=-self.hand * 5,
                curl=self.hand * 4,
            )
        for h, key in ((-1, "L"), (1, "R")):
            outside = h == self.hand
            sweep = 49 + 0.42 * (self.q["opening"] - 132) + (1 if outside else 0)
            self.add(
                "fringe." + key,
                width=42,
                rootWidth=12,
                offset=h * 3,
                sweep=h * sweep,
                curl=h * (14 if outside else 13),
                thickness=7.5,
                depth=-5.5,
                belly=0.61,
                hook=0.44,
                flare=0.73,
                drop=fall * (0.925 if outside else 0.94),
                forks=[fork(-h, 0.83, 0.32, 4.2, 3.5)] if self.detail > 0.28 else [],
                marks=[line(0.5 - h * 0.18, 0.06 * h, 0.4, 0.84)],
            )
        for h, key in ((-self.hand, "inner"), (self.hand, "over")):
            top = h == self.hand
            arc = 26 if top else 24
            if style == "cross":
                tip = -h * (9 + 8 * self.cross)
            elif style == "curtain":
                tip = h * (34 + 12 * self.turn)
            else:
                tip = -self.hand * (31 if top else 44)
            forks = []
            if top and style == "cross" and self.detail > 0.32:
                forks.append(fork(-h, 0.18, 0.205, 27, fall * 0.26))
                forks[0].update(bend=3.45, lift=0.6)
            if self.detail > 0.1:
                forks.append(fork(h, 0.79, 0.36, 6.7, 3.7 if not top else 1))
            if self.detail > 0.72 and not top:
                forks.append(fork(h, 0.87, 0.34, 5, 2.8))
            self.add(
                "fringe." + key,
                width=28 if top else 23,
                thickness=7.4,
                rootWidth=7,
                offset=1.3 * h,
                flare=0.855,
                sweep=h * arc,
                curl=tip - h * (arc + 1.3),
                hook=0.67,
                belly=0.61,
                depth=1.7 if top else -2,
                drop=fall * (1 if top else 0.987),
                forks=forks,
                marks=[line(0.5 + 0.23 * h, -0.12 * h, 0.38, 0.87)],
            )

    def cheeks(self):
        # The inner rail follows the face. Volume influences the outer jaw
        # more than the eye opening. Deliver the near lock last.
        cheek = self.q["cheek"]
        front = self.q["opening"] / 2 + 12
        curl = 16 + 23 * self.turn
        short = max(self.hem + 15, -cheek)
        point = front - curl - 6 * self.turn
        # An overlapping return covers the cheek opening and a second,
        # longer layer rounds the hem. Both start under the visible locks.
        if self.detail > 0.33 and not self.local:
            self.add(
                "tuck",
                pair=True,
                width=23,
                rootWidth=4,
                belly=0.64,
                thickness=4,
                arc={
                    "root": [front * 0.60, 75],
                    "widest": [front - 1, -0.37 * cheek],
                    "tip": [point + 4, short - 4],
                    "kick": 0.14 * self.turn,
                    "reach": 105,
                    "radius": 125,
                },
            )
        if self.q["layers"] and not self.local:
            side = max(front + 16, 0.77 * self.half)
            end = max(self.hem + 5, short - 0.14 * self.span)
            self.add(
                "return",
                pair=True,
                width=26,
                rootWidth=4,
                belly=0.61,
                thickness=5,
                arc={
                    "root": [front * 0.70, 77],
                    "widest": [side, -0.54 * cheek],
                    "tip": [side - 1.05 * curl, end],
                    "kick": 0.16 * self.turn,
                    "reach": 99,
                    "tuck": 0.07 if self.cascade else 0.31,
                    "radius": 128,
                },
                marks=[line(0.72, -0.28, 0.42, 0.92)],
            )
        for i, key in ((1, "jaw"), (0, "frame")):
            radius = front + (10 + 0.114 * (self.half - 130)) * i
            stop = point + (6 + 0.04 * (self.half - 130)) * i
            self.add(
                key,
                pair=True,
                arc={
                    "root": [0.5, 110 + 5 * i],
                    "widest": [radius, -4 - 0.215 * cheek * i],
                    "tip": [stop, short + 2 - 17 * i],
                    "kick": (0.27 - 0.13 * i) * self.turn,
                    "reach": 111 - 4 * i,
                    "tuck": ((0.185 - 0.04 * i) if self.cascade else 0.31)
                    + self.wrap * (0.065 + 0.05 * i),
                    "radius": 132 - 9 * i,
                },
                width=24 + 5 * i,
                rootWidth=3.8,
                thickness=6.4,
                belly=0.58 + 0.07 * i,
                marks=[line(0.74, -0.20, 0.38, 0.87)],
                forks=[fork(-1, 0.71, 0.33, 8.5 - self.wrap * 4, 14 - 5 * self.wrap)]
                if not i and self.detail > 0.22
                else [],
            )

    def perimeter(self):
        # Spacing around the nape sets the width budget for each parent,
        # not the number of visible tips. Separate only in the last quarter.
        self.add(
            "nape",
            around=180,
            start=37,
            end=self.hem + (10 if self.cascade else 1),
            rootWidth=22,
            width=52,
            thickness=5,
            belly=0.7,
            puff=8,
            tuck=9,
            sweep=-14 * self.hand,
            curl=10 * self.hand,
            roll=0.65,
            forks=[fork(self.hand, 0.8, 0.33, 8, 13)]
            if self.detail > 0.34 and not self.graduated
            else [],
        )
        for i in range(3):
            angle = 162 - 31 * i
            roll = (0.3 + 0.7 * self.turn) * (0.28 + 0.36 * i)
            width = 70 + 6 * sin(i * pi / 2) - 4 * i
            cuts = []
            if self.detail > 0.13 and not i and not self.graduated:
                cuts.append(fork(-1, 0.72, 0.29, 12, 19 if self.cascade else 10))
            if self.detail > 0.46 and not i and not self.graduated:
                cuts.append(fork(1, 0.8, 0.36, 8, 12))
            if self.detail > 0.77 and i == (2 if self.cascade else 0):
                cuts.append(
                    fork(
                        -1,
                        0.80 if self.cascade else 0.853,
                        0.37,
                        6,
                        13 if self.cascade else 11.3,
                    )
                )
            sweep_under = i == 1 and self.detail > 0.6
            end = self.hem - 4 * roll + 3 * (i % 2)
            curl = 20 + 10 * i
            if self.cascade and not i:
                # Beneath a graduated cut, keep this layer long enough to
                # cover the neck and leave the forks to the visible layer.
                end += 3 if self.graduated else 10
                curl = 11 if self.graduated else 28
            if sweep_under:
                end, curl = self.hem + 2, 36
                cuts.append(fork(-1, 0.77, 0.265, 7, 8))
                cuts[-1]["bend"] = 1.85
            # Carry the volume of the inner layer down to the cheek.
            # An early rearward turn leaves a window between the skins.
            shoulder = self.packed and i == 2
            if self.packed and sweep_under:
                curl = 25
            self.add(
                f"rim.{i}",
                pair=True,
                around=angle,
                start=(19, 21, 12)[i] if self.cascade else 32 + 11 * i,
                **({"anchor": 36 - 9 * i} if self.cascade and i else {}),
                end=end,
                rootWidth=12 + 2 * min(i, 1) if self.cascade else width * 0.4,
                width=width,
                thickness=5.6,
                belly=0.65 if sweep_under else 0.73,
                puff=21 if shoulder else 9 + 5 * roll,
                puffAt=0.78 if shoulder else 0.67 + 0.018 * i,
                tuck=9 + 6 * roll,
                sweep=-11 + i,
                curl=curl * self.turn,
                roll=0.83 if sweep_under else 0.69 + 0.20 * roll,
                hook=0.90 if sweep_under else 0.88,
                upturn=13 * roll,
                turnAt=0.78,
                marks=[line(0.25, 0.18, 0.38, 0.94)],
                forks=cuts,
            )

    def layered_hem(self, rise):
        """Fan the lower tips around the neck instead of gathering at one point."""
        for i in range(2):
            peak = self.half * (0.48 + 0.165 * i)
            turn = self.half * (0.257 - 0.049 * i)
            # Shorter locks at the sides turn sooner and curl upwards.
            end = self.hem + self.span * (0.008 + 0.024 * i)
            self.add(
                f"hem.{i}",
                pair=True,
                thickness=4.1,
                belly=0.68,
                width=self.half * (0.21 + 0.045 * rise),
                rootWidth=4,
                arc={
                    "view": "back",
                    "entry": 0.23,
                    "root": [peak * 0.56, 56 - 9 * i],
                    "widest": [peak, end + self.span * (0.177 + 0.03 * i)],
                    "tip": [peak - turn, end],
                    "kick": (0.085 + 0.12 * i) * self.turn,
                    "reach": 103,
                    "radius": 123,
                    "tuck": 0.22,
                },
                forks=[fork(1, 0.76, 0.35, 6, 9 + 3 * i)] if self.detail > 0.55 else [],
                marks=[line(0.69, -0.16, 0.34, 0.9)],
            )

    def cascade_layers(self):
        """Return towards the part in successive overlapping, alternating arcs."""
        count = self.q["layers"]
        if not count:
            return
        z = self.hem + self.span * 0.325
        center = self.half * (0.17 + 0.06 * self.cross)
        rise = self.q.get("graduation", 0)
        if self.cross:
            self.add(
                "weave.base",
                around=180,
                start=36 if self.shared else 17,
                width=center * (2 + 0.4 * rise),
                rootWidth=min(35, center * 1.4) if self.shared else 11,
                end=max(self.hem + 5, z - 3 - 0.38 * self.span * rise),
                thickness=5.2,
                puff=10,
                tuck=8,
                sweep=-4 * self.hand,
                roll=0.76,
                belly=0.57,
                marks=[line(0.27, 0.12, 0.2, 0.75)],
            )
        if rise:
            self.layered_hem(rise)
        if self.detail > 0.3 or rise:
            # A shorter pair between the lining and overhanging tiers.
            # The tails close towards the nape at different heights.
            for h in (-1, 1):
                bias = h * self.hand
                self.add(
                    "collar." + ("L" if h > 0 else "R"),
                    width=(0.29 + rise * 0.036) * self.half,
                    rootWidth=4,
                    belly=0.67,
                    thickness=4.5,
                    arc={
                        "view": "back",
                        "side": h,
                        "root": [self.half * 0.1, 83],
                        "widest": [
                            (0.32 - 0.107 * rise) * self.half,
                            self.hem + 0.265 * self.span,
                        ],
                        "tip": [
                            3 + 3 * bias + rise * self.half * (0.077 - 0.012 * bias),
                            self.hem
                            + (0.066 - 0.054 * rise) * self.span
                            + bias * (3 - 2 * rise),
                        ],
                        "kick": -0.23 - 0.18 * rise,
                        "reach": 102,
                        "radius": 135,
                        "entry": 0.19 + 0.12 * rise,
                    },
                    forks=[
                        fork(1, 0.76 + 0.072 * rise, 0.39, 7 - 3 * rise, 7 + 3 * rise)
                    ]
                    if self.detail > 0.61
                    else [],
                )
        for i in range(count):
            t = (i + 0.5) / count
            radius = self.half * (0.69 - 0.295 * t)
            width = radius * (0.38 + 0.14 * t) * (3 / count) ** 0.3
            end = self.hem + self.span * (0.035 + 0.25 * t + 0.14 * rise * (1 - t))
            for h in (-self.hand, self.hand):
                bias = h * self.hand * self.cross
                at_part = self.shared and i == count - 1
                partner = f"tier.{i}." + ("R" if h > 0 else "L")
                x = radius * (0.54 - 0.29 * t - 0.27 * self.cross) + bias * 4
                x += radius * 0.31 * (1 - t) * rise
                tip = end + bias * (3 + 6 * t)
                self.add(
                    f"tier.{i}." + ("L" if h > 0 else "R"),
                    width=width,
                    rootWidth=3 if at_part else width * (0.35 - 0.2 * t),
                    belly=0.67 - 0.095 * t,
                    thickness=5.4,
                    arc={
                        "view": "back",
                        "side": h,
                        **({"join": partner} if at_part and h == self.hand else {}),
                        "root": [0.4, self.top - 17]
                        if at_part
                        else [
                            0.8 + radius * 0.42 * (1 - t) ** 2,
                            108 - 28 * (1 - t) ** 2,
                        ],
                        "widest": [radius, tip + self.span * (0.23 + 0.061 * t)],
                        "tip": [x, tip],
                        "kick": -0.16 + 0.12 * self.turn,
                        "reach": 108 + 4 * t,
                        "radius": 124,
                    },
                    marks=[line(0.26, 0.19, 0.30, 0.94)],
                    forks=[fork(1, 0.8, 0.34, 6, 9)]
                    if self.detail > 0.46 and i > 0 and i % 2 == 0
                    else [],
                )
        if self.cross == 0:
            return
        # The middle lock is the bed for the two overlapping sides. Its
        # short crossing strand shares its root with the long leading lock.
        for h in (-self.hand, self.hand):
            front = h == self.hand
            end = z + (-0.122 if front else 0.023) * self.span
            forks = []
            if front and self.detail > 0.32:
                forks = [
                    fork(-1, 0.22, 0.235, 22, 0.15 * self.span),
                    fork(1, 0.78, 0.32, 9, 10),
                ]
                forks[0]["bend"] = 3.1
            self.add(
                "weave.near" if front else "weave.far",
                width=center * (0.91 if front else 0.72),
                rootWidth=9 if self.shared else 6,
                thickness=5.4,
                belly=0.575,
                forks=forks,
                arc={
                    "view": "back",
                    "side": h,
                    **({"join": "weave.far"} if self.shared and front else {}),
                    "root": [0.2, self.top - 15] if self.shared else [1, 110],
                    "widest": [center, 26 if front else 33],
                    "tip": [-center * self.cross * (0.66 if front else 0.39), end],
                    "kick": -0.12 if front else 0.13,
                    "reach": 114,
                    "radius": 138,
                },
                marks=[line(0.73, -0.2, 0.3, 0.85)],
            )

    def tiers(self):
        n = self.q["layers"]
        if not n:
            return
        # Each course exposes more hair on the way out from the centre.
        # Phase-shift heights so the two halves never form a repeated V.
        for i in range(n):
            u = (i + 0.5) / n
            spread = 47 - 14 * u
            width = (50 - 12 * u) * (3 / (n + 1)) ** 0.32
            end = self.hem + self.span * (0.047 + 0.245 * u)
            for h in (-1, 1):
                lead = h * self.hand
                inset = 6 + (9 + 8 * self.cross) * (1 - u)
                # h>0 is the wearer's positive x side, seen on the left at the back.
                angle = 180 - h * spread
                finish = spread * (0.56 - 0.33 * self.cross) - 3 * u + 2 * lead
                self.add(
                    f"tier.{i}." + ("R" if h > 0 else "L"),
                    around=angle,
                    start=12 + 35 * (1 - u),
                    end=end + lead * (3 + 5 * u) * self.cross,
                    rootWidth=width * 0.44,
                    width=width,
                    thickness=5.3,
                    sweep=-h * inset,
                    curl=h * ((spread - finish) * pi / 180 * 95 + inset),
                    hook=0.56 + 0.12 * u,
                    roll=0.8 + 0.15 * self.turn,
                    belly=0.62 + 0.065 * (1 - u),
                    puff=10 + 4 * u,
                    puffAt=0.63,
                    tuck=7,
                    depth=0.7 * i,
                    upturn=2 + 3 * self.turn,
                    turnAt=0.79,
                    marks=[line(0.5 - 0.23 * h, 0.18 * h, 0.30, 0.88)],
                    forks=[fork(-h, 0.794, 0.32, 7, 7)]
                    if not i and self.detail > 0.53
                    else [],
                )
        if not self.cross:
            return
        end = self.hem + 0.32 * self.span
        self.add(
            "weave.base",
            around=180,
            start=21,
            width=65,
            thickness=5.8,
            rootWidth=18,
            end=end + 1,
            sweep=-5 * self.hand,
            belly=0.54,
            puff=10,
            tuck=6,
            roll=0.7,
            marks=[line(0.72, -0.12, 0.16, 0.78)],
        )
        for h in (self.hand, -self.hand):
            lead = h == self.hand
            reach = 18 + 7 * self.cross
            self.add(
                "weave." + ("near" if not lead else "far"),
                around=180 - 10 * h,
                start=24,
                width=25 if lead else 33,
                rootWidth=9,
                thickness=5.6,
                end=end + (4 if lead else -0.126 * self.span),
                belly=0.62,
                puff=11,
                sweep=-h * reach,
                curl=h * (reach + 16 + 16 * self.cross),
                roll=0.91,
                hook=0.76,
                tuck=7,
                upturn=4 if lead else 1,
                depth=1,
                marks=[line(0.5 - 0.18 * h, 0.14 * h)],
                forks=[fork(h, 0.805, 0.32, 7, 9)]
                if not lead and self.detail > 0.36
                else [],
            )
        if self.detail > 0.45:
            self.add(
                "weave.edge",
                around=180 + 5 * self.hand,
                start=30,
                width=8,
                thickness=3.3,
                rootWidth=3.5,
                end=end + 8,
                belly=0.57,
                sweep=self.hand * 15,
                curl=-self.hand * (32 + 14 * self.cross),
                hook=0.72,
                roll=0.94,
                puff=12,
                tuck=7,
                depth=0,
            )

    def sides(self):
        for i in range(2):
            cuts = []
            if self.detail > 0.4 and i:
                cuts = (
                    [fork(1, 0.83, 0.31, 6, 7)]
                    if self.cascade
                    else [fork(1, 0.76, 0.29, 6, 11)]
                )
            self.add(
                f"side.{i}",
                pair=True,
                around=62
                + 17 * i
                + self.wrap * ((18 - 4 * i) if self.packed else (25 - i * 9)),
                start=20 - i * 9,
                anchor=-9 + 16 * i,
                width=68 - i * 10 if self.packed else 58 - i * 6,
                rootWidth=20,
                thickness=6,
                belly=0.69 + 0.02 * i,
                end=self.hem + 5 - (12 if self.packed else 6) * i,
                depth=2.8 * i if self.cascade else 0,
                puff=14 + self.turn * 10 + i * 6,
                puffAt=0.75,
                bend=[-18, 38 + 10 * i, 6],
                curl=-(14 + 20 * self.turn),
                tuck=10 + 6 * i if self.packed else 12 - (4 * i if self.cascade else 0),
                roll=0.94,
                hook=0.8,
                upturn=23 * self.turn,
                turnAt=0.8,
                forks=cuts,
                marks=[line(0.69, -0.22, 0.25, 0.95)],
            )

    def side_locks(self):
        """A cheek lock with successively lower, shorter-range returns."""
        count = self.q["wisps"]
        if not count:
            return
        # A deeper return needs a longer descent before it turns. Keep the
        # lateral crest close to the silhouette's widest station, and bring
        # its inlet up along the part so it cannot start halfway down the side.
        roll = self.side_curl
        peak_height = self.hem + self.span * (0.30 - 0.079 * roll)
        cuts = []
        for i in reversed(range(count)):
            tip = self.hem + self.span * (0.095 + 0.125 * i)
            peak = -1 + 31 * i
            branch = fork(
                1,
                0.31 - 0.095 * i,
                (0.33, 0.24, 0.18)[i],
                4,
                self.span * (0.075 + 0.11 * i),
            )
            branch.update(
                id=f"wisp.{i}",
                arc={
                    "widest": [peak, tip + self.span * 0.145],
                    "tip": [peak - 20 - 6 * self.turn, tip],
                    "kick": 0.14 * self.turn,
                },
            )
            cuts.append(branch)
        self.add(
            "return",
            pair=True,
            width=28 + 8 * count,
            rootWidth=9 if self.shared else 2.4,
            belly=0.38 + 0.04 * roll,
            thickness=6.3,
            forks=cuts,
            arc={
                "view": "side",
                **({"part": True} if self.shared else {}),
                "root": [-30, self.top - 4]
                if self.shared
                else [-42 + 9 * roll, self.top - 18 + 9 * roll],
                "widest": [
                    max(-29 + self.wrap * 13, -23 if self.shared else -35 + 9 * roll),
                    peak_height,
                ],
                "tip": [-63 - 7 * self.turn + self.wrap * 24, self.hem + 9],
                "entry": 0.42,
                "kick": 0.16 * self.turn,
                "swing": 0.85,
                "reach": self.half * 0.99,
                "radius": 64,
                "tuck": 0.11 + 0.26 * roll,
                "arch": 0.53 + 0.28 * roll,
            },
        )

    def tendrils(self):
        # Travel from the part down the temple, then away from the cheek.
        # A curved return disappears behind the perimeter. Give each strand
        # a different departure height and depth, rather than concentric rings.
        order = range(self.q["wisps"])
        single = self.cascade and len(order) == 1
        for i in reversed(order) if self.cascade else order:
            low = self.hem + self.span * (0.090 + 0.13 * i)
            radius = (0.198 - 0.016 * i) * self.half
            edge = self.half * (1 - (0.031, -0.008, 0.102)[i])
            width = (11.5, 7, 5.3)[i] if self.cascade else (10.5, 5.8, 4.5)[i]
            self.add(
                f"wisp.{i}",
                pair=True,
                width=width,
                thickness=width * 0.4,
                rootWidth=width * (0.35 if self.cascade else 0.24),
                belly=0.58,
                arc={
                    "root": [0.6, (115 - i * 3.5) if self.cascade else 117 + i * 1.52],
                    "widest": [edge, low + radius],
                    "tip": [edge - radius * (0.91 if self.cascade else 1.18), low],
                    "sweepBack": (47 + 9 * i) if self.cascade else 0,
                    "entry": 0.065 if single else 0.07 * i if self.cascade else 0,
                    "kick": (0.37 if self.cascade else 0.26) * self.turn,
                    "reach": 105 if self.cascade else 107 - i * 4,
                    "radius": 126 if self.cascade else 128 - i * 7,
                    "swing": 0.60
                    if single
                    else (0.615 - 0.054 * i)
                    if self.cascade
                    else 0.62,
                },
            )

    def forelock(self):
        height = self.q["tuft"]
        if height:
            require(height >= 14, "tuft 为 0 或 14 到 82 毫米")
            self.add(
                "tuft",
                loop={
                    "root": [0, -8, self.top],
                    "pitch": (-84 if self.cascade else -77) * self.hand,
                    "turn": (253 if self.cascade else 238) * self.hand,
                    "yaw": (10 if self.cascade else 22) + 23 * self.wrap,
                    "radius": height * 0.51,
                    "rise": -height * 0.12,
                },
                width=height * (0.218 if self.cascade else 0.275),
                rootWidth=height * 0.045,
                belly=0.4 if self.cascade else 0.5,
                thickness=height * 0.10,
            )

    def build(self):
        self.bangs()
        if self.local:
            for row in self.axes:
                row["flow"]["thickness"] *= 0.73
        self.perimeter()
        if not self.cascade:
            self.tiers()
        self.sides()
        if self.cascade:
            self.cascade_layers()
        if self.local:
            self.side_locks()
        self.cheeks()
        if not self.local:
            self.tendrils()
        self.forelock()
        return self.axes, self.layout()


def keep_edits(current, previous, new):
    """Three-way update. A local scalar or array edit takes priority."""
    if current == previous:
        return new
    if all(isinstance(v, list) for v in (current, previous, new)) and all(
        isinstance(f, dict) and "id" in f
        for arr in (current, previous, new)
        for f in arr
    ):
        before = {f["id"]: f for f in previous}
        edited = {f["id"]: f for f in current}
        result = [
            keep_edits(edited[k], before[k], f) if k in before else f
            for f in new
            if (k := f["id"]) not in before or k in edited
        ]
        return result + [f for k, f in edited.items() if k not in before]
    if not all(isinstance(v, dict) for v in (current, previous, new)):
        return current
    if "arc" in previous and "around" in new or "around" in previous and "arc" in new:
        # A hand-drawn path is specific to one chart. Retain that lock if
        # its path was edited, but transfer common section edits normally.
        shared = {"width", "rootWidth", "thickness", "belly", "marks", "forks", "depth"}
        if any(k not in shared and v != previous.get(k) for k, v in current.items()):
            return current
    for key, value in current.items():
        if key not in previous or value != previous[key]:
            new[key] = keep_edits(value, previous.get(key), new.get(key))
    return new


def recut(doc, delta):
    require(isinstance(delta, dict), "cut 需要发型参数对象")
    old = doc.get("cut")
    require(
        old or not doc["axes"], "手绘草稿请用 replace=true 从空白发型生成，旧版本保留"
    )
    spec = parameters(
        {
            **({"back": "drape", "flyaway": "trailing"} if old else {}),
            **(old or {}),
            **delta,
        }
    )
    rows, layout = Cut(spec).build()
    if old:
        prior, base = Cut(old).build()
        was = {r["id"]: r for r in prior}
        now = {r["id"]: r for r in doc["axes"]}
        rows = [
            keep_edits(now[k], was[k], r) if k in was else r
            for r in rows
            if (k := r["id"]) not in was or k in now
        ]
        rows.extend(r for k, r in now.items() if k not in was)
        layout = keep_edits(doc["layout"], base, layout)
    doc.update(axes=rows, layout=layout, cut=spec)
