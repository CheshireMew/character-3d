"""Lay out continuous width rails for a branching tree of 3-D centre lines.

A guide fork is where the axes start to diverge. The cut in the actual skin
usually lies downstream: until the shoulders separate they share one section.
"""

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .validation import require
from .hair.forked import loft
from .hair.geometry import arc, basis, length, smoother, unit


def sample_section(curve, spec, n, direction=None):
    """Transport a common tapered cross section for single and forked axes."""
    width, depth, taper, twist = spec
    if direction is None:
        direction = [0, 1, 0] if curve["group"] in ("temple", "side") else [1, 0, 0]
    t = np.linspace(0, 1, n + 1)
    path = np.asarray(curve["samples"])
    p = CubicSpline(arc(path), path)(t)
    w, h = basis(p, direction, np.radians(twist) * t)
    u = unit(np.gradient(p, axis=0))
    curvature = np.gradient(u, axis=0) / np.maximum(
        1e-6, length(np.gradient(p, axis=0))[:, None]
    )
    load = np.hypot((w * curvature).sum(1) * width, (h * curvature).sum(1) * depth)
    shape = PchipInterpolator(
        [
            0,
            taper * (0.22 if curve["parent"] else 0.36),
            taper,
            taper + 0.57 * (1 - taper),
            1,
        ],
        [0, 0.74 if curve["parent"] else 0.50, 1, 0.60, 0],
    )(t)
    shape = np.minimum(shape, 1.55 / np.maximum(0.01, load))
    return p, w, h, shape


class Track:
    def __init__(self, curve, spec, parent, step):
        width, depth = spec[:2]
        self.id = curve["id"]
        self.root = parent.root if parent else self.id
        self.forks = []
        self.width = width
        self.start = 0
        direction = None
        if parent:
            self.start = parent.start + round((parent.end - parent.start) * curve["at"])
            require(
                parent.start < self.start < parent.end - 2,
                f"{self.id} 分叉距离端点太近",
            )
            direction = parent.w[self.start]
            parent.forks.append(self)

        n = max(8, round(curve["length"] / step))
        self.end = self.start + n
        p, w, _, shape = sample_section(curve, spec, n, direction)
        if parent is None:
            # Seat a narrow but finite closed root.
            shape[0] = min(0.025, 0.5 * shape[1])

        def join(name, values):
            if parent is None:
                return values
            return np.concatenate((getattr(parent, name)[: self.start], values))

        self.p = join("p", p)
        self.w = join("w", w)
        self.half = join("half", shape * width * 0.5)
        self.depth = join("depth", shape * depth)
        if parent:
            stop = min(self.end, parent.end)
            idx = slice(self.start + 1, stop + 1)
            sep = np.sum((self.p[idx] - parent.p[idx]) * parent.w[idx], axis=1)
            self.reach = sep[np.argmax(abs(sep))]
            self.left = self.reach < 0

    def ordered(self):
        # Earlier lateral forks wrap later ones on the same side.
        self.forks.sort(key=lambda c: (c.start, -abs(c.reach)))
        for kid in self.forks:
            if kid.left:
                yield from kid.ordered()
        yield self
        for kid in reversed(self.forks):
            if not kid.left:
                yield from kid.ordered()


def opening(a, b):
    n = min(a.end, b.end)
    direction = unit(a.w[: n + 1] + b.w[: n + 1])
    spread = ((b.p[: n + 1] - a.p[: n + 1]) * direction).sum(1)
    radii = a.half[: n + 1] + b.half[: n + 1]
    # The first real gap releases a branch. A later curl back toward its
    # neighbour must not collapse the first slit into a very short spike.
    gap = spread - radii
    viable = np.flatnonzero(gap > 0.01)
    cut = min(n - 5, viable[0] if len(viable) else spread.argmax())
    require(
        spread[max(0, cut) :].max() > 0.015 and cut >= 3,
        f"{a.id} 与 {b.id} 缺少横向分离，请调整分叉方向",
    )
    return int(cut)


def smooth_rail(raw, sigma):
    # Linear continuation at either end keeps a tip from rounding off.
    if len(raw) < 4:
        return raw
    sigma = min(sigma, len(raw) * 0.17)
    pad = max(1, int(np.ceil(sigma * 4)))
    extended = np.pad(raw, ((pad, pad), (0, 0)), mode="reflect", reflect_type="odd")
    return gaussian_filter1d(extended, sigma, axis=0)[pad:-pad]


def boundary(tracks, cuts, index, sign, step):
    """One outer rail through every shoulder until this particular tip.

    An outside rail can pass multiple axis junctions. Filter over its *entire*
    length, never independently on either side of a fork.
    """
    leaf = tracks[index]
    start = cuts[index if sign < 0 else index + 1]
    s = np.arange(start, leaf.end + 1)
    base = leaf.p[s]
    axis = leaf.w[s] * sign
    out = base + leaf.half[s, None] * axis
    reach = leaf.end
    j = index - sign
    while 0 <= j < len(tracks):
        reach = min(reach, cuts[max(j, j + sign)])
        if reach <= start:
            break
        other = tracks[j]
        span = slice(start, reach + 1)
        pts = other.p[span] + sign * other.w[span] * other.half[span, None]
        local = out[: len(pts)]
        ahead = ((pts - local) * axis[: len(pts)]).sum(1)
        local[ahead > 0] = pts[ahead > 0]
        j -= sign
    return smooth_rail(out, max(0.8, 0.42 * max(t.width for t in tracks) / step))


def prepare(rows, specs):
    require(len(rows) <= 32, "一束最多 32 个发尖")
    # Keep a common distance step and fit the loft's 512-row input limit.
    step = max(
        0.1, min(0.58, rows[0]["length"] / 300), max(r["length"] for r in rows) / 500
    )
    guides = {}
    for row in rows:
        guides[row["id"]] = Track(
            row, specs[row["id"]], guides.get(row["parent"]), step
        )
    tracks = [t for r in rows if not r["parent"] for t in guides[r["id"]].ordered()]
    return tracks, step


def split_stations(tracks, overrides):
    # A narrow branch may still be inside a wider sibling's envelope.
    # Wait for every pair spanning the cut, including non-neighbours.
    cuts = [0] * (len(tracks) + 1)
    for i, a in enumerate(tracks):
        for j in range(i + 1, len(tracks)):
            b = tracks[j]
            if all(k in overrides for k in range(i + 1, j + 1)):
                continue
            if a.root != b.root:
                # Distinct guides can start apart along a wide, common part.
                cut = round(0.64 * min(a.end, b.end))
            else:
                cut = opening(a, b)
            for k in range(i + 1, j + 1):
                cuts[k] = max(
                    cuts[k], min(cut, tracks[k - 1].end - 5, tracks[k].end - 5)
                )
    for k, station in overrides.items():
        cuts[k] = station
    # Equal or very close cuts become ordered shared rows, with no zero-length strips.
    for i in sorted(range(1, len(tracks)), key=cuts.__getitem__, reverse=True):
        while any(abs(cuts[i] - cuts[j]) < 4 for j in range(1, len(tracks)) if j != i):
            cuts[i] -= 1
            require(cuts[i] > 3, "分叉间距不足")
    return cuts


def layout_rails(tracks, cuts, step):
    rails = {}
    for i in range(len(tracks)):
        rails[i, -1] = boundary(tracks, cuts, i, -1, step)
        rails[i, 1] = boundary(tracks, cuts, i, 1, step)
    return rails


def branch_layout(rows, specs):
    tracks, step = prepare(rows, specs)
    cuts = split_stations(tracks, {})
    return assemble(tracks, cuts, layout_rails(tracks, cuts, step), step)


def assemble(tracks, cuts, rails, step, *, gaps=None):

    def build(i, j, start):
        fork = i != j
        if fork:
            m = min(range(i + 1, j + 1), key=cuts.__getitem__)
            end = cuts[m]
        else:
            end = tracks[i].end
        a = rails[i, -1][start - cuts[i] : end - cuts[i] + 1].copy()
        b = rails[j, 1][start - cuts[j + 1] : end - cuts[j + 1] + 1].copy()
        ids = np.arange(start, end + 1)
        depth = np.maximum.reduce([r.depth[ids] for r in tracks[i : j + 1]])
        depth = np.minimum(depth, 0.80 * length(b - a))
        # The previous row is supplied by the parent in hair.forked.loft.
        take = slice(1 if start else 0, None)
        if not fork:
            a[-1] = b[-1] = tracks[i].p[-1] if gaps is None else (a[-1] + b[-1]) * 0.5
            depth[-1] = 0
        node = {
            "guides_mm": [a[take], b[take]],
            "depth_mm": depth[take],
            "steps": max(6, end - start),
        }
        if fork:
            l, r = rails[m - 1, 1], rails[m, -1]
            span = b[-1] - a[-1]
            w = length(span)
            require(w > 0.02, "分叉截面过窄")
            f = np.clip(((l[0] + r[0]) * 0.5 - a[-1]) @ span / (w * w), 0.095, 0.905)
            split = a[-1] + f * span
            # Open both inner edges from the very same vertex pair. Blend
            # into their target rails only after the lips have rounded over.
            size = min(f, 1 - f) * w
            for edge, sign in ((l, -1), (r, 1)):
                n = min(len(edge) - 1, max(3, round(1.5 * size / step)))
                t = np.arange(n) / n
                drift = (edge[n] - edge[0]) / n
                lateral = span / w
                drift -= lateral * (drift @ lateral)
                spread = np.sqrt(t) * min(0.20 * size, 0.92)
                early = (
                    split
                    + np.arange(n)[:, None] * drift
                    + sign * spread[:, None] * lateral
                )
                edge[:n] = early + (edge[:n] - early) * smoother(t)[:, None]
            if gaps is not None:
                open_slit(l, r, span / w, size, gaps.get(m))
            node.update(
                split_u=float(f), forks=[build(i, m - 1, end), build(m, j, end)]
            )
        return node

    root = build(0, len(tracks) - 1, 0)
    root.update(
        id="hair.axis",
        kind="hair_wall",
        columns=max(5, min(12, 60 // len(tracks))),
        fair_mm=min(1.7, 2.75 * step),
    )
    return root


def open_slit(left, right, lateral, size, gap):
    """Keep a positive slit even when releasing the shared skin early."""
    n = min(len(left), len(right)) - 1
    t = np.arange(n) / n
    delta = (right[:n] - left[:n]) @ lateral
    # A gentle return to the two independently controlled poles.
    width = min(0.22 * size, 1.2) if gap is None else gap
    floor = width * np.sin(np.pi * t)
    if gap is None:
        target = np.maximum(delta, floor)
    else:
        target = floor + np.maximum(0, delta) * smoother((t - 0.50) / 0.50)
    change = 0.5 * (target - delta)[:, None] * lateral
    left[:n] -= change
    right[:n] += change


def skin(rows, specs):
    return loft(branch_layout(rows, specs), match_depth=True)
