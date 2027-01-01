"""Continuous scalp and layered locks. Forks inherit their parent's last mesh row."""

import itertools

import numpy as np
from igl.copyleft.cgal import intersect_other

from .designer_hair import _PROFILE, _smooth
from .designer_hair_rails import measure, refine
from .designer_hair_mesh import piece as _piece, tuft as _tuft
from .validation import require
from .hair.geometry import length


def _sections(tips, cols):
    weights = np.array([e["share"] for e in tips])
    edges = np.r_[0, weights.cumsum()] / weights.sum()
    return np.r_[
        np.concatenate(
            [
                np.linspace(a, b, cols, endpoint=False)
                for a, b in itertools.pairwise(edges)
            ]
        ),
        1.0,
    ]


class Web:
    def __init__(self):
        self.vertices = []
        self.faces = []
        self.uv = []
        self.count = 0
        self.tracks = []
        self.sections = []

    def points(self, xyz, u, t):
        ids = np.arange(self.count, self.count + xyz.size // 3).reshape(xyz.shape[:-1])
        self.count += ids.size
        self.vertices.append(xyz.reshape(-1, 3))
        self.uv.append(
            np.stack(np.broadcast_arrays(u, t, np.zeros(ids.shape))[:2], -1).reshape(
                -1, 2
            )
        )
        return ids

    def quads(self, a, b, c, d):
        for tri in ((a, b, c), (a, c, d)):
            f = np.stack(tri, -1).reshape(-1, 3)
            self.faces.append(
                f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
            )

    def strip(self, ids, closed=False):
        front, inside = ids
        for m in (front, inside[:, ::-1]):
            self.quads(m[:-1, :-1], m[1:, :-1], m[1:, 1:], m[:-1, 1:])
        if not closed:
            for a, b in ((inside[:, 0], front[:, 0]), (front[:, -1], inside[:, -1])):
                self.quads(a[:-1], a[1:], b[1:], b[:-1])

    def finish(self, row, group, center, scale):
        v = np.vstack(self.vertices)
        ids = np.array(max(self.tracks, key=len))
        path = v[ids].mean(1)
        data = v, np.vstack(self.faces), np.vstack(self.uv), v[ids], path
        part, path, g = _piece(
            dict(row, split=0, division=50, _volume=True), group, data, center, scale
        )
        part.origin.update(
            connected=True, sheetTracks=self.tracks, sheetSections=self.sections
        )
        return part, path, g


class Shape:
    def __init__(self, settings, forehead, hem):
        self.cfg = settings
        self.start = settings["start"]
        self.part = np.deg2rad(settings["part"])
        self.opening = np.deg2rad(settings["opening"])
        self.forehead = forehead
        self.hem = hem
        self.offset = 0.0

    def map(self, a, z, d):
        # All layers use the same family of head sections. At the pole radial
        # thickness turns into vertical thickness instead of opening a hole.
        p = self.cfg
        w, f, b = np.moveaxis(_PROFILE(np.clip(z, -72, 124)), -1, 0)
        high = _smooth(z, 76, 124)
        taper = 1 - _smooth(z, 105, 124)
        wide = 0.25 + 0.75 * _smooth(-z, -100, p["widest"])
        under = _smooth(-z, p["widest"], p["widest"] + 97)
        rear = _smooth(-z, 72, 210)
        part = self.part * _smooth(z, -3, self.start)
        a = a + part
        s, c = np.sin(a), np.cos(a)
        width = w + taper * (p["volume"] * wide - p["tuck"] * under + d)
        front = (
            f
            + taper * (4.5 + 0.18 * p["depth"] + d)
            - 1.34 * self.forehead * _smooth(-z, -62, 16)
        )
        back = b + taper * (p["depth"] * wide - 0.53 * p["tuck"] * under + d)
        x = width * s
        # Round the lower edge towards the neck. The cheek layers retain
        # their full span and turn only where their own tips direct them.
        nape = _smooth(-c, -0.1, 0.9) * _smooth(-z, 24, 126)
        x = x * (1 - 0.43 * nape)
        y = -c * np.where(c > 0, front, back) + rear * 12
        z = z + high * (p["height"] + d)
        ridge = 1 - np.exp(-(((a - part + np.pi) % (2 * np.pi) - np.pi) ** 2) / 0.036)
        z = z + 5 * ridge * _smooth(z, 42, 96) * (1 - _smooth(z, 94, 124))
        z = z + 16 * _smooth(c, 0.24, 0.8) * _smooth(-z, 25, 83) * _smooth(
            88 - abs(x), 0, 53
        )
        return np.stack(np.broadcast_arrays(x, y, z), -1)

    def area(self, row, t, x, tip, shrink):
        # x is the lateral fraction in the unsplit parent. Each child can
        # redirect only its own slice below its fork.
        depth = row["thickness"]
        z = self.start - t * row["length"]
        if row["id"] in ("back", "fringe"):
            rear = row["id"] == "back"
            a = (
                self.opening + x * (2 * np.pi - 2 * self.opening)
                if rear
                else (2 * x - 1) * self.opening
            )
            a = a + tip / 100
            r = shrink**0.62
            d = np.stack(
                np.broadcast_arrays(-0.32 * depth * (1 - r), -depth * (0.32 + 0.68 * r))
            )
            if rear:
                d = d - self.hem * 0.19 * (1 - shrink) ** 1.8
        else:
            turn = np.minimum(t, 1)
            z = z + row["root"]
            root = (1 - (1 - turn) ** 2.35) ** 0.70
            hook = turn**6
            a = (
                np.deg2rad(row["angle"] + row["bend"] * root)
                + (row["curl"] * hook + tip) / 100
            )
            size = (0.028 + 0.972 * root**0.78) * (
                1
                - 0.68
                * np.clip((turn - row["taper"] / 100) / (1 - row["taper"] / 100), 0, 1)
                ** 2
            )
            transverse = (x - 0.5) * size * row["width"]
            density = 0.035 + 0.965 * _smooth(t * row["length"], 0, 31)
            puff = row["puff"] * np.sin(np.pi * turn * 0.9) ** 1.5
            if row["group"] == "tail":
                puff = (
                    row["puff"] * (1 - (1 - turn) ** 6) ** 0.65 * (1 - 0.32 * turn**3)
                )
            base = 0.67 + density * (self.offset + row["order"] * 5.3) + puff
            lean = np.sin(np.deg2rad(row["twist"])) * transverse
            base = (
                base
                + lean
                + density * abs(np.sin(np.deg2rad(row["twist"]))) * row["width"] * 0.5
            )
            a = a + transverse / (98 + base)
            peak = np.sqrt(np.maximum(0.038, 1 - (2 * x - 1) ** 2))
            thick = depth * density * shrink**0.58 * (0.54 + 0.46 * size)
            d = np.stack(
                (
                    base + thick * (0.46 + 0.54 * peak),
                    base + thick * (0.46 - 0.46 * peak),
                )
            )
        return self.map(a, z, d)

    def branches(self, web, row, grid, x, cols):
        split = row["split"] * 0.01
        for i, end in enumerate(row["tips"]):
            idx = slice(i * cols, (i + 1) * cols + 1)
            shaft = grid[:, :, idx]
            u = x[idx]
            mid = cols // 2
            if row["id"] in ("back", "fringe"):
                web.sections.extend(
                    np.stack(
                        (
                            shaft[0, :, 0],
                            shaft[0, :, -1],
                            shaft[0, :, mid],
                            shaft[1, :, mid],
                        ),
                        -1,
                    ).tolist()
                )

            # One branch may fork a second time. The shared fork edge belongs
            # to both child sections, down to the sidewall and inner surface.
            def grow(parent, coords, start, stop, sign, end=end, u=u):
                final = stop == 1.0
                q = np.linspace(start, stop, 15)[1:, None]
                if final:
                    q = q[:-1]
                forward = q + row["turn"] * 0.01 * q**3 * (1 - q)
                t = split + (1 - split) * forward * end["length"] * 0.01
                k = (1 - q**1.55) ** 0.91
                tip = end["curl"] * q**2
                if row["id"] not in ("back", "fringe"):
                    # Continue the transverse movement while vertical travel
                    # slows near a turned end. The two coordinates share a tangent.
                    raw = split + (1 - split) * q * end["length"] * 0.01
                    tip += row["curl"] * (
                        np.minimum(raw, 1) ** 6 - np.minimum(t, 1) ** 6
                    )
                x0 = 0.5 * (u[0] + u[-1])
                lateral = coords + np.zeros_like(q)
                if sign:
                    v = (q - start) / (1 - start)
                    local = 0.5 * (coords[0] + coords[-1])
                    lateral = local + (coords - local) * (1 - v**1.65)
                    tip = tip + sign * 3.1 * v**2
                    k2 = (1 - v**2) ** 0.5
                else:
                    k2 = 1
                across = x0 + (lateral - x0) * k
                xyz = self.area(row, t, across, tip, k * k2)
                ids = web.points(xyz, coords, split + (1 - split) * q)
                last = parent[:, -1:, :]
                if final:
                    tt = split + (1 - split) * end["length"] * 0.01
                    pole = self.area(
                        row,
                        np.array([[tt]]),
                        np.array([[x0]]),
                        end["curl"] + sign * 3.1,
                        np.zeros((1, 1)),
                    ).mean((0, 1, 2))
                    key = web.points(pole, x0, 1.0)
                    ids = np.concatenate((ids, np.full_like(last, key)), 1)
                web.strip(np.concatenate((last, ids), 1))
                return ids

            fork = end["fork"] * 0.01
            ids = grow(shaft, u, 0.0, fork or 1.0, 0)
            line = np.hstack((shaft[:, :, mid], ids[:, :, mid])).T.tolist()
            if fork:
                for side, sl in ((-1, slice(0, mid + 1)), (1, slice(mid, None))):
                    child = grow(ids[:, :, sl], u[sl], fork, 1.0, side)
                    web.tracks.append(line + child[:, :, mid // 2].T.tolist())
            else:
                web.tracks.append(line)

    def scalp(self, back, front):
        web = Web()
        nf = 6 if len(front["tips"]) >= 4 else 12
        nb = 6 if len(back["tips"]) >= 10 else 14
        x = _sections(front["tips"], nf)
        y = _sections(back["tips"], nb)
        a = np.r_[
            (2 * x[:-1] - 1) * self.opening,
            self.opening + y[:-1] * (2 * np.pi - 2 * self.opening),
        ]
        # A single ring encircles the whole scalp until the fringe separates.
        first = front["split"] * 0.01
        last = back["split"] * 0.01
        drop = first * front["length"]
        require(drop < last * back["length"] - 4, "后发分叉点须低于前额分叉点")
        z = np.r_[
            124 - (124 - self.start) * np.linspace(0, 1, 17)[1:] ** 2,
            np.linspace(self.start, self.start - drop, 21)[1:],
        ][:, None]
        inner = np.r_[
            np.full(len(x) - 1, front["thickness"]),
            np.full(len(y) - 1, back["thickness"]),
        ]
        high = _smooth(z, self.start, 124)
        d = -(inner * (1 - high) + self.cfg["height"] * high)
        xyz = self.map(a, z, np.stack((np.zeros_like(d), d)))
        rings = web.points(
            xyz,
            np.linspace(0, 1, len(a), endpoint=False),
            0.5 * (124 - z) / (124 - z.min()),
        )
        poles = web.points(
            np.array([[0, 0, 124 + self.cfg["height"]], [0, 0, 124]]), 0.5, 0.0
        )
        rings = np.concatenate(
            (np.broadcast_to(poles[:, None, None], rings[:, :1].shape), rings), 1
        )
        rings = np.concatenate((rings, rings[:, :, :1]), 2)
        web.strip(rings, closed=True)
        self.branches(web, front, rings[:, :, : len(x)], x, nf)
        prev = rings[:, :, len(x) - 1 :]
        t = np.linspace(drop / back["length"], last, 24)[1:, None]
        xyz = self.area(back, t, y, np.zeros_like(t), np.ones_like(t))
        lower = web.points(xyz, y, 0.5 + 0.5 * (t - t.min()) / (1 - t.min()))
        web.strip(np.concatenate((prev[:, -1:], lower), 1))
        self.branches(web, back, np.concatenate((prev, lower), 1), y, nb)
        return web

    def lock(self, row, offset):
        self.offset = 0.0 if row["frontLock"] else offset
        web = Web()
        cols = 12 if len(row["tips"]) <= 2 else 8
        x = _sections(row["tips"], cols)
        t = row["split"] * 0.01 * np.linspace(0, 1, 30)[:, None] ** 1.45
        xyz = self.area(row, t, x, np.zeros_like(t), np.ones_like(t))
        grid = web.points(xyz, x, t)
        web.strip(grid)
        mid = np.argmin(abs(x - 0.5))
        web.sections = np.stack(
            (grid[0, :, 0], grid[0, :, -1], grid[0, :, mid], grid[1, :, mid]), -1
        ).tolist()
        a, b = grid[:, 0]
        web.quads(a[:-1], a[1:], b[1:], b[:-1])
        self.branches(web, row, grid, x, cols)
        refine(web, row, offset)
        return web

    def place(self, row, placed):
        # Rebuild an entire overlapping lock at greater depth. Moving
        # individual vertices around contacts would kink the centre line.
        for lift in (0, 1.6, 3.3, 5.3, 7.5, 10, 13, 16, 20):
            web = self.lock(row, lift)
            v, f = np.vstack(web.vertices), np.vstack(web.faces)
            lo, hi = v.min(0), v.max(0)
            conflict = False
            for a, b, verts, faces in placed:
                if (a > hi).any() or (b < lo).any():
                    continue
                if len(intersect_other(v, f, verts, faces, True, True)[0]):
                    conflict = True
                    break
            if not conflict:
                break
        placed.append((lo, hi, v, f))
        return web, lift


def build(cfg, groups, rows, center, scale, eyes, forehead):
    p = cfg["parametric"]
    active = {
        r["id"]: r for r in rows if r["visible"] and groups[r["group"]]["visible"]
    }
    shape = Shape(p, forehead, active["back"]["turn"])
    placed = []
    for row in sorted(active.values(), key=lambda r: (r["id"] != "back", r["order"])):
        key = row["id"]
        g = groups[row["group"]]
        if key == "fringe":
            continue
        if g["region"] == "crown":
            data = _tuft(dict(row, split=0), dict(cfg, parametric=dict(p, version=2)))
            data[0][:, 2] += p["height"] + 0.5
            data[3][:, :, 2] += p["height"] + 0.5
            data[4][:, 2] += p["height"] + 0.5
            yield _piece(
                dict(row, split=0, division=50, _volume=True), g, data, center, scale
            )
            continue
        if key == "back":
            web, lift = shape.scalp(row, active["fringe"]), 0.0
            v, f = np.vstack(web.vertices), np.vstack(web.faces)
            placed.append((v.min(0), v.max(0), v, f))
        else:
            web, lift = shape.place(row, placed)
        part, path, g = web.finish(row, g, center, scale)
        part.origin["clearanceLift"] = lift
        if row["rails"]:
            part.origin["edgeFit"] = measure(
                (part.v - center) / scale, part.f, row["rails"]
            )
        for xy, radius in eyes:
            delta = (part.v[:, [0, 2]] - xy) / radius
            require(
                not (
                    (length(delta) < 1) & (part.v[:, 1] < center[1] - 45 * scale)
                ).any(),
                f"{key} 挡眼，请缩短发梢或调整弯曲",
                "surface",
                lock=key,
            )
        yield part, path, g
