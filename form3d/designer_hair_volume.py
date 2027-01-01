"""A scalp partition and swept, solid locks in one head-local polar chart.

A boundary belongs to both of its neighbours. All locks use identical height
stations at the crown; below it they can spread, overlap in projection and
turn independently. No guides or rest meshes are stored in a cut.
"""

import numpy as np

from .designer_hair import _smooth
from .designer_hair_mesh import SIDES, branch as _branch, heights as _heights, piece as _piece, tuft as _tuft
from .designer_hair_frame import iris_contact
from .geometry import loft
from .validation import require
from .hair.geometry import arc, ease, length

TOP = 124.0


def _begin(height):
    # The last fraction of a millimetre at the pole spans several mm of
    # radius. Keep only a narrow socket for the optional rising tuft.
    return height - (0.06 if height >= TOP - 1.0e-5 else 0.23)


def _solid(rings):
    """Close the cross section across its short dimension. A fan across
    a curved hairline can cut through its own concave underside."""
    v, f = loft(rings)
    ends = []
    n = SIDES
    for j, ring in enumerate((rings[0], rings[-1])):
        index = j * (len(rings) - 1) * n
        pole = len(v) - 2 + j
        v[pole] = 0.5 * (ring[n // 4] + ring[3 * n // 4])
        for i in range(n // 2):
            loop = list(dict.fromkeys(index + q % n for q in (i, i + 1, -i - 1, -i)))
            if i in (n // 4 - 1, n // 4):
                for a, b in zip(loop, loop[1:] + loop[:1]):
                    if {a - index, b - index} != {n // 4, 3 * n // 4}:
                        ends.append([a, b, pole] if j else [b, a, pole])
            else:
                if not j:
                    loop.reverse()
                for k in range(1, len(loop) - 1):
                    ends.append([loop[0], loop[k], loop[k + 1]])
    return v, np.vstack((f[: -2 * n], np.asarray(ends)))


class Parting:
    """Edges in order around the cranium, measured from the part to the nape."""

    def __init__(self, cfg, groups, rows):
        self.style = cfg["parametric"]
        start = self.style["start"]
        self.part = np.deg2rad(self.style["part"])
        self.join = max(52.0, start - 32.0)
        self.bounds = {}
        self.knots = [self.join, TOP, start]
        front = sorted(
            (r for r in rows if groups[r["group"]]["region"] == "front"),
            key=lambda a: a["angle"],
        )

        def edge(angle, level, back=0.0):
            self.knots.append(level)
            return (np.deg2rad(angle), level, back)

        side = [r for r in rows if groups[r["group"]]["region"] in ("side", "tail")]
        rear = [r for r in rows if groups[r["group"]]["region"] == "back"]
        for sign in [-1, 1]:

            def members(seq):
                return sorted(
                    (r for r in seq if (r["angle"] < 0) == (sign < 0)),
                    key=lambda a: abs(a["angle"]),
                )

            temples = members(side)
            rear_half = members(rear)
            last = edge(sign * 43 if front else np.copysign(0.0, sign), start)
            for i, r in enumerate(temples):
                u = (i + 1) / len(temples)
                nxt = edge(
                    sign * (43 + 39 * u if front else 82 * u), start + (TOP - start) * u
                )
                self.bounds[r["id"]] = (last, nxt) if sign > 0 else (nxt, last)
                last = nxt
            for i, r in enumerate(rear_half):
                nxt = edge(last[0] * 180 / np.pi, last[1], (i + 1) / len(rear_half))
                self.bounds[r["id"]] = (last, nxt) if sign > 0 else (nxt, last)
                last = nxt
        for i, r in enumerate(front):
            self.bounds[r["id"]] = tuple(
                edge(86 * (j / len(front) - 0.5), start) for j in (i, i + 1)
            )
        # Index shared rows by height, with an extra station immediately under
        # each new seam. This includes the part where a new sector unfolds.
        knots = np.unique(self.knots)
        near = [_begin(h) for h in knots if h > self.join + 0.4]
        pole = TOP - np.array([0.12, 0.24, 0.4, 0.64, 0.96, 1.25])
        self.grid = np.unique(
            np.r_[knots, near, pole, np.linspace(self.join, TOP, 42)]
        )[::-1]

    def bearing(self, z, edge):
        angle, h, rear = edge
        d = np.clip((h - z) / 76.0, 0.0, 1.0)
        f = (1.0 - (1.0 - d) ** 2.6) ** 0.48
        a = angle * f
        # The last rear edge always lands exactly opposite the part.
        return (
            self.part * (1.0 - ease((TOP - z) / 104.0))
            + (1.0 - rear) * a
            + np.copysign(np.pi, angle) * rear
        )


class Lock:
    def __init__(self, row, g, crown, forehead):
        self.row, self.group, self.crown = row, g, crown
        self.region = g["region"]
        self.front = self.region == "front"
        self.back = self.region == "back"
        self.edges = crown.bounds[row["id"]]
        self.top = _begin(TOP if self.back else max(e[1] for e in self.edges))
        # Keep the user's length relative to the same regional baseline
        # even if the neighbours move the root higher along the part.
        standard = crown.style["start"] if self.front else TOP if self.back else 115.0
        self.drop = max(15.0, self.top - standard + row["length"])
        self.sign = -1 if row["angle"] < 0 else 1
        self.angle = np.deg2rad(row["angle"])
        self.forehead = forehead * g["faceFit"] * 0.01
        self.offset = 0.0
        self.separation = None
        self._stations()

    def _stations(self):
        grid = (self.top - self.crown.grid) / self.drop
        base = grid[(grid > 1.0e-5) & (grid < 0.995)]
        join = np.clip((self.top - self.crown.join) / self.drop, 0.0, 0.94)
        body = join + (1.0 - join) * 0.5 * (1 - np.cos(np.linspace(0, np.pi, 47)))
        self.t = np.unique(np.r_[0.0, base, body[1:], 1.0])
        self.t = self.t[np.r_[np.diff(self.t) > 0.00003, True]]
        self.t[0] = 0.0

    def lane(self, t):
        z = self.top - self.drop * t
        r = _heights(z)[..., 0]
        a, b = [self.crown.bearing(z, edge) for edge in self.edges]
        mid = 0.5 * (a + b)
        half = np.maximum(0.0009, 0.5 * (b - a) - 0.075 / np.maximum(r, 12.0))
        free = ease((self.crown.join - z) / max(18.0, min(60.0, 0.43 * self.drop)))
        u = np.clip(
            (t - 0.01 * self.row["taper"]) / (1.0 - 0.01 * self.row["taper"]), 0.0, 1.0
        )
        tip = (1.0 - u**1.85) ** 0.88
        if self.row["split"]:
            tip = 0.37 + 0.63 * tip
        bend = self.row["bend"] * t * t * (2.65 * t - 1.65)
        hook = self.row["curl"] * t**7
        bend -= self.sign * hook * (np.sin(self.angle) ** 4 if self.back else 1.0)
        end = self.angle + bend / np.maximum(r, 74.0)
        mid += free * ((end - mid + np.pi) % (2.0 * np.pi) - np.pi)
        target = 0.5 * self.row["width"] / np.maximum(r, 40.0)
        half = (half * (1.0 - free) + free * target) * (0.012 + 0.988 * tip)
        return z, mid, half

    def relief(self, t, u, d):
        """Inner lip, raised ridge and rolling width axis. Profiles are
        closed and their thickness vanishes smoothly towards both ends."""
        row = self.row
        h = self.top - t * self.drop
        open_root = ease((self.top - h) / min(17.0, 0.25 * self.drop))
        roll = np.deg2rad(row["twist"]) * ease((t - 0.12) / 0.79)
        body = np.sin(np.pi * t) ** 0.76
        shell = (0.06 + 0.94 * open_root) * (0.028 + 0.972 * (1.0 - t**4) ** 0.72)
        thickness = row["thickness"] * shell
        w = np.clip(1.0 - u * u, 0.0, 1.0)
        if row["profile"] == "soft":
            arch = 0.12 * w
            power = 0.98
        elif row["profile"] == "ridge":
            arch = 0.43 * (w**1.6) * (1.0 + 0.6 * u)
            power = 1.75
        else:
            arch = 0.32 * w * (1.0 + 0.27 * u)
            power = 1.37
        depth = np.sign(d) * np.abs(d) ** power * 0.5
        normal = thickness * (arch + depth)
        twist = 0.5 * row["width"] * u * np.sin(roll) * shell
        base = row["puff"] * body**2
        if self.back:
            base -= row["curl"] * t**7
        return base + normal + twist

    def surface(self, t, u, d):
        z, a, half = self.lane(t)
        a = a + half * u
        w, front, back = np.moveaxis(_heights(z), -1, 0)
        style = self.crown.style
        face = ease((np.cos(a) - 0.24) / 0.64)
        # Common scalp at the roots. Loft separates from it continuously,
        # rather than extruding a stack of strips at a fixed distance.
        seat = -6.5 * (1.0 - _smooth(z, 72.0, 124.0))
        away = ease((self.top - z) / min(20.0, self.drop * 0.34))
        lift = seat * (1.0 - away) + style["volume"] * ease((90.0 - z) / 130.0) * (
            1.0 - face
        )
        lift += self.relief(t, u, d)
        if self.separation is not None:
            lift += np.interp(t, *self.separation)
        x = np.sin(a) * (w + lift)
        y = -np.cos(a) * (np.where(np.cos(a) >= 0, front, back) + lift)
        y += (
            face
            * away
            * (
                self.forehead * 1.42 * _smooth(-z, -65.0, 15.0)
                + 6.0 * _smooth(-z, -93.0, -47.0)
            )
        )
        cheek = 26.0 * ease((86.0 - np.abs(x)) / 56.0)
        nape = 20.0 * ease((119.0 - np.hypot(x, y)) / 43.0)
        f = ease((18.0 - y) / 61.0)
        # The surface normal near the pole points up. Roll the hair over
        # the cap vertically as well as radially, leaving its seat fixed.
        crown = 0.82 * ease((TOP - z - 0.06) / 2.65) * ease((z - 107.0) / 12.0)
        z = (
            z
            + crown
            + style["turn"]
            * 0.01
            * (
                f * cheek * ease((-z - 31.0) / 44.0)
                + (1.0 - f) * nape * ease((-z - 57.0) / 40.0)
            )
        )
        return np.stack((x, y, z), axis=-1)

    def rings(self):
        q = np.arange(SIDES) * 2.0 * np.pi / SIDES
        return self.surface(self.t[:, None], np.cos(q)[None], np.sin(q)[None])

    def mesh(self):
        t = self.t
        path = self.surface(t, 0.0, 0.0)
        rings = self.rings()
        if not self.row["split"]:
            v, f = _solid(rings)
            u = 0.5 + 0.5 * np.cos(np.arange(SIDES) * 2 * np.pi / SIDES)
            uv = np.vstack(
                (
                    np.c_[np.tile(u, len(t)), np.repeat(arc(path), SIDES)],
                    [0.5, 0.0],
                    [0.5, 1.0],
                )
            )
        else:
            # Preserve the parent stations in the shared crown chart.
            stop = 0.01 * self.row["split"]
            knots = np.r_[t[t < stop - 0.0001], stop]
            flat, f, uv = _branch(
                *(self.row[k] for k in ("split", "division", "stagger", "splay")),
                stations=len(knots) - 1,
            )

            def stations(q):
                return np.where(
                    q < stop, np.interp(q, np.linspace(0, stop, len(knots)), knots), q
                )

            r = stations(-flat[:, 2] / 10.0)
            v = self.surface(r, flat[:, 0], flat[:, 1] * 2.0)
            f = f[:, ::-1].copy()
            uv = np.c_[uv[:, 0], np.interp(stations(uv[:, 1]), t, arc(path))]
        return v, f, uv, rings, path


def separate(locks):
    """Pack the intervals occupied by each varying cross section, using a
    single smooth lift per lock so separation never introduces a wiggle."""
    placed = []
    for p in sorted(locks, key=lambda k: (k.row["order"], k.angle)):
        t = np.linspace(0.0, 1.0, 163)
        z, a, w = p.lane(t)
        blocked = []
        for q in placed:
            s = (q.top - z) / q.drop
            mask = (s >= 0.0) & (s <= 1.0) & (z < p.crown.join)
            if not np.any(mask):
                continue
            j = np.flatnonzero(mask)
            _, b, h = q.lane(s[j])
            delta = (b - a[j] + np.pi) % (2.0 * np.pi) - np.pi

            # Allow extra space at the lips of a split.
            def extent(lock, u):
                if not lock.row["split"]:
                    return 1.0
                return 1.0 + 0.01 * lock.row["splay"] * ease(
                    (u - lock.row["split"] * 0.01) / 0.15
                )

            pw = w[j] * extent(p, t[j])
            qh = h * extent(q, s[j])
            lo = np.maximum(-pw, delta - qh)
            hi = np.minimum(pw, delta + qh)
            match = hi >= lo - 0.002
            if not np.any(match):
                continue
            k = j[match]
            x = np.linspace(lo[match], hi[match], 9, axis=1)

            def level(lock, u, v, sign):
                y = np.clip(v, -1.0, 1.0)
                d = np.sqrt(np.maximum(0.0, 1.0 - y * y))
                if lock.row["split"]:
                    r = lock.row["split"] * 0.01
                    d = np.maximum(d, 0.97 * ease((u[:, None] - r + 0.08) / 0.11))
                return lock.relief(u[:, None], y, sign * d[:, :])

            def diff(sign):
                return level(
                    q, s[k], (x - delta[match, None]) / h[match, None], sign
                ) - level(p, t[k], x / w[k, None], -sign)

            blocked.append(
                (q.offset + diff(-1).min() - 0.94, q.offset + diff(1).max() + 0.94)
            )
        # Allow an intervening lock to tuck behind a neighbour. Forcing
        # every new neighbour on top accumulates a staircase around the skull.
        height = 0.0
        for lo, hi in sorted(blocked):
            if lo - 1.0e-7 < height < hi:
                height = np.ceil(hi / 1.5) * 1.5
        p.offset = height
        p.separation = (t, height * ease((p.top - z) / (p.top - p.crown.join)))
        placed.append(p)


def build(cfg, groups, active, center, scale, eyes, forehead):
    rows = [r for r in active if groups[r["group"]]["region"] != "crown"]
    crown = Parting(cfg, groups, rows)
    locks = [Lock(r, groups[r["group"]], crown, forehead) for r in rows]
    for _ in range(6):
        separate(locks)
        changed = False
        for p in locks:
            if not eyes or not p.front:
                continue
            at = iris_contact(p.rings(), center, scale, eyes)
            if at is None:
                continue
            require(
                at > 3, "发束遮挡眼睛，请减小弯度或宽度", "surface", lock=p.row["id"]
            )
            p.drop *= p.t[at - 1] * 0.994
            p._stations()
            changed = True
        if not changed:
            break
    else:
        require(False, "眼睛周围没有足够空间，请减小刘海宽度或向外弯曲", "surface")
    for p in locks:
        data = p.mesh()
        if eyes and p.front:
            for xy, radius in eyes:
                d = (data[0][:, [0, 2]] * scale + center[[0, 2]] - xy) / radius
                require(
                    not ((length(d) < 1.0) & (data[0][:, 1] < -45.0)).any(),
                    "发梢挡眼，请调整长度或方向",
                    "surface",
                    lock=p.row["id"],
                )
        yield _piece(dict(p.row, _volume=True), p.group, data, center, scale)
    for r in active:
        group = groups[r["group"]]
        if group["region"] == "crown":
            yield _piece(dict(r, _volume=True), group, _tuft(r, cfg), center, scale)
