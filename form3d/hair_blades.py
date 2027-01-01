"""Fit curved, closed hair blades to exposed panels of a segmented mesh.

The optional settings store a world origin and relative scalp center in mm.
Lock overrides use fractional arc coordinates. 'fork' supplies split, end
and short branch index. 'tail' specifies a start and [x,y,z,width,depth]
samples. All overrides are specific to the indicated region ID and model.
All geometry is in millimetres with Z up. The input of fit() is the *visible*
side of one lock, including disconnected patches left by neighbouring locks.
The occluded side is inferred. No data from the old partition walls is used.

Use Blender in background with form3d/blender_blades.py -- capture DIRECTORY
to extract a HairSplit scene, then python -m form3d.hair_blades DIRECTORY
--settings form3d/examples/nyxie-fusion04-blades.json,
then run the Blender bridge again with -- build DIRECTORY OUTPUT.blend.
"""

import argparse
import json
from pathlib import Path

import igl
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d, median_filter
from .blade_projection import norm, unit, volume, triangles, samples as samples, reproject


def smooth(a, sigma):
    return gaussian_filter1d(a, sigma, axis=0, mode="nearest")


def ease(x):
    q = np.clip(x, 0, 1)
    return q * q * (3 - 2 * q)


def axes(v):
    return np.linalg.eigh(v.T @ v)[1][:, ::-1]


class Fan:
    """Use a fan of planes for curls, parallel sections for straight strokes.

    In fan coordinates the rings cannot fold into a sharp turn of the guide.
    Each section lies in its own half plane at a strictly positive radius.
    """

    def __init__(self, v, options):
        self.origin = v.mean(0)
        local = v - self.origin
        basis = axes(local)
        d = basis[:, 0]
        if d[2] > 0:
            d = -d
        if "axis" in options:
            d = unit(np.asarray(options["axis"], float))
        t = local @ d
        scale = np.ptp(t)
        u = (t - t.min()) / scale
        samples = np.stack(
            [
                np.median(local[mask], 0)
                for j in range(20)
                if np.any(mask := (u >= j / 20) & (u <= (j + 1) / 20))
            ]
        )
        # The quadratic term estimates the outward side of a bend.
        z = samples @ d / scale
        radial = -np.linalg.lstsq(np.stack((z * z, z, z * 0 + 1), 1), samples, rcond=None)[0][0]
        radial = radial - d * (radial @ d)
        r = unit(radial) if norm(radial) > scale * 0.12 else basis[:, 1]
        if "radial" in options:
            r = np.asarray(options["radial"], float)
            r = unit(r - d * (r @ d))
        if options.get("reverse", False):
            d = -d
        self.axes = np.stack([d, np.cross(r, d), r], 1)
        self.circular = False
        x, y = samples @ d, samples @ r
        fit = np.linalg.lstsq(np.stack((2 * x, 2 * y, x * 0 + 1), 1), x * x + y * y, rcond=None)[0]
        center = self.origin + fit[0] * d + fit[1] * r
        if ("pivot" in options or (norm(radial) > 0.18 * scale and fit[1] < 0)) and not options.get(
            "parallel", False
        ):
            center = np.asarray(options.get("pivot", center), float)
            for j in range(6):
                xyz = (v - center) @ self.axes
                s = np.arctan2(xyz[:, 0], xyz[:, 2])
                h = np.hypot(xyz[:, 0], xyz[:, 2])
                if np.ptp(s) < 4.65 and h.min() > max(0.12 * scale, 0.21 * np.median(h)):
                    self.origin = center
                    self.circular = True
                    break
                center = center - r * scale * 0.12
        self.coords = (v - self.origin) @ self.axes
        self.t = np.arctan2(self.coords[:, 0], self.coords[:, 2]) if self.circular else self.coords[:, 0]
        self.lo = self.t.min()
        self.hi = self.t.max()
        self.span = self.hi - self.lo
        self.span_mm = self.span * (
            np.median(np.hypot(self.coords[:, 0], self.coords[:, 2])) if self.circular else 1.0
        )

    def frame(self, u):
        t = self.lo + self.span * u
        x, y, z = self.axes.T
        b = np.broadcast_to(y, (len(t), 3))
        if self.circular:
            r = x * np.sin(t[:, None]) + z * np.cos(t[:, None])
            return np.broadcast_to(self.origin, b.shape), b, r
        return self.origin + x * t[:, None], b, np.broadcast_to(z, b.shape)

    def slices(self, f, u):
        # Exact intersection with each triangle edge, avoiding sampling-density
        # bias from the original generator's varying triangle sizes.
        e = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        e = np.unique(np.sort(e, axis=1), axis=0)
        e = np.where((self.t[e[:, 0]] < self.t[e[:, 1]])[:, None], e, e[:, ::-1])
        t = self.lo + self.span * u
        low = np.searchsorted(t, self.t[e[:, 0]], side="right")
        count = np.searchsorted(t, self.t[e[:, 1]], side="right") - low
        ids = np.repeat(np.arange(len(e)), count)
        which = np.arange(len(ids)) - np.repeat(np.cumsum(count) - count - low, count)
        v = self.coords[e[ids, 0]]
        w = self.coords[e[ids, 1]]
        q = t[which]
        if self.circular:
            c = np.cos(q)
            s = np.sin(q)
            a = v[:, 0] * c - v[:, 2] * s
            b = w[:, 0] * c - w[:, 2] * s
        else:
            a = v[:, 0] - q
            b = w[:, 0] - q
        mix = np.clip(a / np.where(abs(a - b) > 1.0e-12, a - b, 1.0e-12), 0.0, 1.0)
        v = v + (w - v) * mix[:, None]
        if self.circular:
            v[:, 2] = v[:, 0] * s + v[:, 2] * c
        return np.split(v[np.argsort(which), 1:], np.cumsum(np.bincount(which, minlength=len(u)))[:-1])


def blend_trace(data, valid, sigma):
    samples = np.arange(len(data))
    arr = np.asarray(data)
    if not np.any(valid):
        raise ValueError("找不到有效发片截面")
    z = np.stack([np.interp(samples, samples[valid], q[valid]) for q in arr.T], 1)
    return smooth(0.3 * z + 0.7 * median_filter(z, size=(5, 1), mode="nearest"), sigma)


def relax_curve(values, radius, weights=None):
    # Minimise deviations and second differences. Free end tangents continue
    # the curve through noisy root fragments and near-vertical pointed tips.
    from scipy.linalg import solveh_banded

    n = len(values)
    lam = radius**4
    d = np.ones(n) if weights is None else weights
    mat = np.zeros((3, n))
    mat[0] = d + lam * np.r_[1.0, 5.0, np.full(n - 4, 6.0), 5.0, 1.0]
    mat[1, :-1] = lam * np.r_[-2.0, np.full(n - 3, -4.0), -2.0]
    mat[2, :-2] = lam
    return solveh_banded(mat, d[:, None] * values, lower=True)


def stabilise(curve, scale=4.4):
    estimate = relax_curve(curve, scale)
    diff = norm(estimate - curve)
    weight = np.clip((np.median(diff) * 3 + 0.35) / np.maximum(diff, 1.0e-5), 0.075, 1)
    return relax_curve(curve, scale, weight)


def orientation(sections, direction):
    obs = np.zeros((len(sections), 2))
    for j, p in enumerate(sections):
        if len(p) < 3:
            continue
        y, z = (p - p.mean(0)).T
        a = y @ y
        b = y @ z
        c = z @ z
        obs[j] = np.array((a - c, 2 * b)) / max(a + c, 1.0e-8)
    # Fit angles modulo pi. A short weakly observed patch must not flip the
    # whole oval, or swap the two rails through a narrow contact.
    obs = smooth(obs, 5.0)
    root = np.mean(obs, 0)
    obs += unit(root) * 0.12
    angle = 0.5 * np.unwrap(np.arctan2(obs[:, 1], obs[:, 0]))
    angle = stabilise(angle[:, None], 7.6)[:, 0]
    w = np.c_[np.cos(angle), np.sin(angle)]
    if np.sum(w[:, 0] * direction[:, 1] - w[:, 1] * direction[:, 0]) < 0:
        w = -w
    return w, np.c_[-w[:, 1], w[:, 0]]


def measurements(sections, width, depth):
    raw = np.zeros((len(sections), 6))
    valid = np.zeros(len(sections), bool)
    for i, p in enumerate(sections):
        if len(p) < 3:
            continue
        x = p @ width[i]
        y = p @ depth[i]
        xl, xr = np.quantile(x, [0.008, 0.992])
        low, high = np.quantile(y, [0.012, 0.988])
        mid = 0.5 * (xl + xr)
        if xr - xl < 1.0e-3:
            continue
        q = (x - mid) / (0.5 * (xr - xl))
        edge = abs(q) > 0.74
        # A thin open strip needs a new back. A complete oval can use its
        # measured depth. Never follow a hidden wall deeper than the width.
        left = y[q < -0.74]
        right = y[q > 0.74]
        tilt = 0.5 * (np.median(right) - np.median(left))
        bend = high - np.median(y[edge])
        raw[i] = [mid, xr - xl, low, high, bend, tilt]
        valid[i] = True
    return raw, valid


def topology(count, sides):
    ring = np.arange((count - 2) * sides).reshape(count - 2, sides) + 1
    i = ring[:-1].ravel()
    j = np.roll(ring[:-1], -1, axis=1).ravel()
    quad = np.c_[i, j, j + sides, i + sides]
    h = ring[0]
    end = ring[-1]
    tri = np.r_[np.c_[h * 0, np.roll(h, -1), h], np.c_[end * 0 + 1 + end[-1], end, np.roll(end, -1)]]
    return quad.astype("i"), tri.astype("i")


def find_fork(series, ws):
    """Require a persistent gap and two substantial banks, not a UV seam."""
    gap = np.zeros((len(series), 3))
    for j, p in enumerate(series):
        if len(p) < 16:
            continue
        x = np.sort(p[:, 0])
        dif = np.diff(x)
        side = np.minimum(x[1:] - x[0], x[-1] - x[:-1])
        i = np.argmax(
            np.where(
                (side > max(0.24, 0.012 * ws))
                & (np.arange(len(dif)) >= 3)
                & (np.arange(len(dif)) <= len(dif) - 4),
                dif,
                -1,
            )
        )
        if side[i] < 0.012 * ws:
            continue
        gap[j] = [x[i] - x[0], dif[i], x[-1] - x[i + 1]]
    split = np.flatnonzero(gap[:, 1] > np.maximum(1.5, 0.134 * gap.sum(1)))
    if not len(split):
        return None
    best = (0, None)
    for run in np.split(split, np.flatnonzero(np.diff(split) > 3) + 1):
        if len(run) < 10:
            continue
        i, j = run[0], run[-1]
        score = len(run) * np.median(gap[run, 1]) / max(1.0, ws)
        if score < 5.0 or j < 0.51 * len(series) or i < 0.08 * len(series):
            continue
        side = int(np.argmin(gap[run[-4:]][:, [0, 2]].mean(0)))
        if score > best[0]:
            best = score, [max(0.065, (i - 2) / len(series)), min(0.987, (j + 2) / len(series)), side]
    return best[1]


def lobe_profile(points):
    # The same local coordinates for both sides keep their separating gap open.
    x, y = points.T
    w = max(0.16, x.max() - x.min())
    h = np.clip(y.max() - y.min(), 0.34 * w, 0.94 * w)
    return [(x.max() + x.min()) * 0.5, y.max() - 0.47 * h, w, h]


def curl(rings, anchors, params):
    """Follow an overhanging curl beyond the monotone part of a fan chart.
    Each optional control supplies XYZ and both diameters in millimetres."""
    start, controls = anchors
    points = np.asarray(controls, float)
    j = int(np.clip(np.searchsorted(params, start), 3, len(rings) - 6))
    c = rings.mean(1)
    strand = np.vstack((c[j - 3 : j + 1], points[:, :3]))
    d = np.r_[0, np.cumsum(norm(np.diff(strand, axis=0)))]
    after = np.linspace(d[3], d[-1], len(c) - j)
    path = CubicSpline(d, strand, bc_type="natural")
    tangent = unit(path(after, 1))
    ax = rings[j, 0] - rings[j, len(rings[j]) // 2]
    ay = rings[j, len(rings[j]) // 4] - rings[j, len(rings[j]) * 3 // 4]
    hand = np.sign(np.cross(ax, ay) @ tangent[0])
    radius = CubicSpline(d[3:], np.vstack(([norm(ax), norm(ay)], points[:, 3:])), bc_type="natural")(after)
    first = unit(ax)
    phi = np.linspace(0.0, np.pi * 2, len(rings[j]), endpoint=False)
    for i, z in enumerate(after):
        first = unit(first - tangent[i] * (first @ tangent[i]))
        up = hand * np.cross(tangent[i], first)
        w, h = np.maximum(radius[i], 0.18) * 0.5
        p = path(z) + np.outer(w * np.cos(phi), first) + np.outer(h * np.sin(phi), up)
        if i == len(after) - 1:
            p[:] = path(z)
        w = ease(i / min(5, len(after) - 1))
        rings[i + j] += w * (p - rings[i + j])
    return rings


def fork_mesh(fan, u, obs, base, angles, order, sides, cfg, base_curve):
    """Loft a Y-shaped blade. The two outgoing loops share exactly one vertex
    at the saddle, making the result a single closed, connected surface.
    """
    split, finish, short = order
    if split <= 0 or finish > 1 or finish - split < 0.045:
        raise ValueError("无效的发叉区间")
    cut = np.empty((len(obs), 2, 4))
    good = np.zeros(len(obs), bool)
    for j in np.flatnonzero((u >= split) & (u <= finish)):
        p = obs[j]
        n = len(p)
        if n < 4:
            continue
        seq = np.argsort(p[:, 0])
        x = p[seq, 0]
        gaps = np.diff(x)
        if n > 6:
            gaps[[0, -1]] = 0
        i = int(np.argmax(gaps))
        if gaps[i] < max(0.45, 0.063 * np.ptp(x)):
            continue
        good[j] = True
        cut[j] = [lobe_profile(p[seq[: i + 1]]), lobe_profile(p[seq[i + 1 :]])]
    if good.sum() < 3:
        raise ValueError("分叉支持截面不足")
    jj = np.flatnonzero(good)
    # After the short side disappears, use only the surviving side as a guide.
    valid = np.repeat(good[:, None], 2, axis=1)
    for j in np.flatnonzero(u > finish + 0.008):
        if len(obs[j]) > 2:
            p = obs[j]
            if len(p) > 6:
                seq = np.argsort(p[:, 0])
                x = p[seq, 0]
                gap = np.diff(x)
                h = np.argmax(gap)
                if gap[h] > 0.19 * np.ptp(x):
                    p = p[seq[h + 1 :]] if h < len(seq) * 0.5 else p[seq[: h + 1]]
            cut[j, 1 - short] = lobe_profile(p)
            valid[j, 1 - short] = True
    banks = np.stack([blend_trace(cut[:, i], valid[:, i], 1.9) for i in range(2)], 1)
    for i in range(2):
        rows = np.flatnonzero(valid[:, i])
        block = banks[rows[0] : rows[-1] + 1, i]
        if len(block) > 4:
            block[:] = stabilise(block, min(4.5, 0.125 * len(block)))
            block[:, 2:] = np.maximum(block[:, 2:], 0.35)
        banks[: rows[0], i] = block[0]
        banks[rows[-1] + 1 :, i] = block[-1]
    gaps = banks[:, 1, 0] - banks[:, 0, 0] - 0.5 * banks[:, :, 2].sum(1)
    for j in range(2):
        banks[:, j, 2] *= 1.018
        banks[:, j, 3] *= 0.93
        banks[:, j, 0] += (
            (2 * j - 1) * np.maximum(0.45 - gaps + 0.02 * banks[:, :, 2].sum(1), 0) * 0.5 * (u <= finish)
        )
    share = np.clip(np.mean(banks[jj[:5], 0, 2] / banks[jj[:5], :, 2].sum(1)), 0.17, 0.83)
    c, d, width, thick = base(split)
    split_ratio = np.arccos(share * 2 - 1)
    # Lateral lobes share the same plane; the size and depth of the old
    # partition are never projected onto the split itself.
    counts = [max(12, int(round(sides * s / 2) * 2)) for s in (share, 1 - share)]
    spans = [np.arange(m) * 2 * np.pi / m for m in counts]
    phases = [spans[0], spans[1] + np.pi]
    main = np.r_[
        np.linspace(split_ratio, 2 * np.pi - split_ratio, counts[0], endpoint=False),
        np.linspace(-split_ratio, split_ratio, counts[1], endpoint=False),
    ]

    def ring(q, phase):
        cx, cy, w, h = q
        a = np.cos(phase)
        b = np.sin(phase)
        return np.stack([cx + 0.5 * w * a, cy + 0.5 * h * b * np.sqrt(1 + 0.49 * a * a)], axis=1)

    def space(xy, s):
        angle = angles(np.clip(s, u[0], u[-1]))
        orig, ex, ey = fan.frame(np.array([s]))
        X = ex * np.cos(angle) + ey * np.sin(angle)
        Y = ey * np.cos(angle) - ex * np.sin(angle)
        cx, cy = base_curve(s)
        return orig + cx * ex + cy * ey + xy[:, :1] * X + xy[:, 1:] * Y

    nodes = []
    quads = []
    tris = []

    def attach(loc):
        seq = np.arange(len(loc)) + len(nodes)
        nodes.extend(loc)
        return seq

    def bridge(lo, hi):
        if len(lo) == 1:
            tris.extend((lo[0], k, j) for j, k in zip(hi, np.roll(hi, -1)))
        elif len(hi) == 1:
            tris.extend((j, k, hi[0]) for j, k in zip(lo, np.roll(lo, -1)))
        else:
            quads.extend(zip(lo, np.roll(lo, -1), np.roll(hi, -1), hi))

    def divide(q):
        x, y, w, h = q
        return [
            [x - 0.5 * w * (1 - share), y, w * share, h * min(0.98, 0.58 + 0.56 * share)],
            [x + 0.5 * w * share, y, w * (1 - share), h * min(0.98, 0.58 + 0.56 * (1 - share))],
        ]

    join = divide([c, d, width, thick])
    count = np.clip(int(np.ceil(fan.span_mm / 3.4)), 46, 105)
    n = max(8, round(count * split))
    root = cfg.get("extend_root", 0.012)
    start = -root
    prev = attach(space(base(u[0])[None, :2], start))
    for s in np.linspace(start, split, n + 1)[1:-1]:
        q = base(np.clip(s, u[0], u[-1]))
        q[2:] *= np.sqrt(1.0 - (1 - min(1.0, (s - start) / min(0.071, split * 0.65))) ** 2)
        wide = ring(q, main)
        bulge = np.vstack([ring(row, phase) for row, phase in zip(divide(q), phases)])
        mix = ease(1.0 - (split - s) / min(0.083, split * 0.51))
        cur = attach(space(wide + mix * (bulge - wide), s))
        bridge(prev, cur)
        prev = cur
    first = attach(space(ring(join[0], phases[0]), split))
    second = np.r_[first[0], attach(space(ring(join[1], phases[1])[1:], split))]
    bridge(prev, np.r_[first, second])
    for branch, prev in enumerate([first, second]):
        end = finish if branch == short else 1.005
        n = max(9, round(count * (end - split)))
        path = CubicSpline(u, banks[:, branch], bc_type="natural")
        times = np.linspace(split, end, n + 1)
        rows = [np.array(nodes)[prev]]
        for s in times[1:]:
            mix = ease((s - split) / min(0.165, (end - split) * 0.58))
            q = (1 - mix) * np.array(join[branch]) + mix * path(np.clip(s, u[0], u[-1]))
            q[2:] = np.maximum(q[2:], 0.25)
            q[2:] *= np.sin(0.5 * np.pi * min(1.0, (end - s) / min((end - split) * 0.54, 0.187)))
            pts = ring(q, phases[branch])
            # Shallow concave strokes in the broadest locks.
            z = np.cos(phases[branch])
            g = np.sin(phases[branch])
            pts[:, 1] += (
                np.clip((q[2] - 17) * 0.045, 0, 2)
                * np.maximum(0, g) ** 2
                * np.sin(10 * z + 0.8 * np.sin(s * 6))
            )
            rows.append(space(pts, s))
        rows = np.asarray(rows)
        if branch != short and "tail" in cfg:
            rows = curl(rows, cfg["tail"], times)
        for index, row in enumerate(rows[1:]):
            cur = attach(row[:1] if index == n - 1 else row)
            bridge(prev, cur)
            prev = cur
    return np.array(nodes), np.asarray(quads, dtype="i"), np.asarray(tris, dtype="i")


def fair_lines(pos, quad, amount):
    """Fair each longitudinal strip, preserving the shared saddle of a fork.

    The penalty acts on changes in tangent along the length, never on the
    circumference. A uniform Laplacian would collapse slender tips.
    """
    from scipy.sparse import coo_matrix, eye
    from scipy.sparse.linalg import spsolve

    n = len(pos)
    links = np.unique(np.vstack((quad[:, [0, 3]], quad[:, [1, 2]])), axis=0)
    out = np.bincount(links[:, 0], minlength=n)
    inc = np.bincount(links[:, 1], minlength=n)
    prev = np.zeros(n, dtype=int)
    nxt = prev.copy()
    prev[links[:, 1]] = links[:, 0]
    nxt[links[:, 0]] = links[:, 1]
    middle = np.where((out == 1) & (inc == 1))[0]
    stencil = np.c_[prev[middle], middle, nxt[middle]]
    length = norm(pos[stencil[:, 2]] - pos[stencil[:, 0]]) * 0.5
    # Reduce the penalty across the change in sampling rate at a junction.
    weight = np.clip(np.median(length) / np.maximum(0.01, length), 0.25, 1.25)
    L = coo_matrix(
        (
            (weight[:, None] * [1.0, -2.0, 1.0]).ravel(),
            (np.repeat(np.arange(len(stencil)), 3), stencil.ravel()),
        ),
        shape=(len(stencil), n),
    ).tocsr()
    return spsolve(eye(n, format="csc") + amount * L.T @ L, pos)


def support_caps(pos, quad, tri):
    """Hold the tangent at narrow tips during Catmull-Clark subdivision.

    The cap pole has high valence. Adjacent subdivision stencils must see a
    cone, not a thin triangle across a bend to the previous ring.
    """
    count = np.bincount(tri.ravel(), minlength=len(pos))
    xyz = [pos]
    rails = [quad]
    caps = []
    n = len(pos)
    for pole in np.flatnonzero(count > 2):
        faces = tri[(tri == pole).any(1)]
        i, j = np.where(faces == pole)
        a = faces[i, (j + 1) % 3]
        b = faces[i, (j + 2) % 3]
        start = pos[a]
        c = start.mean(0)
        offset = start - c
        # Equalise the plane and minimum width of the narrowest rings.
        x = np.arange(len(a)) * 2 * np.pi / len(a)
        basis = np.stack((np.cos(x), np.sin(x)), axis=1)
        axes = (2.0 / len(a)) * (basis.T @ offset)
        U, S, V = np.linalg.svd(axes, full_matrices=False)
        minimum = min(0.135, 0.048 * norm(c - pos[pole]))
        ellipse = basis @ ((U * np.maximum(S, minimum)) @ V)
        if norm(offset).max() < minimum * 1.5:
            pos[a] = c + ellipse
        for t, scale in ((0.48, 0.59), (0.81, 0.26)):
            xyz.append(c + t * (pos[pole] - c) + scale * ellipse)
            ring = np.arange(len(a)) + n
            lookup = dict(zip(a, ring))
            other = np.array([lookup[key] for key in b])
            rails.append(np.column_stack((a, b, other, ring)))
            a, b = ring, other
            n += len(a)
        caps.append(np.column_stack((a, b, np.full_like(a, pole))))
    return np.vstack(xyz), np.vstack(rails).astype("i"), np.vstack(caps).astype("i")


def fit(v, f, center=(0, -12, -22), options=None):
    """Reconstruct a smooth solid panel from one or more visible patches."""
    cfg = options or {}
    fan = Fan(v, cfg)
    u = np.linspace(0.003, 0.997, 85)
    origin, ex, ey = fan.frame(u)
    radial = unit(v.mean(0) - center)
    direction = np.stack([ex @ radial, ey @ radial], 1)
    sections = fan.slices(f, u)
    w, n = orientation(sections, direction)
    measure, valid = measurements(sections, w, n)
    raw = blend_trace(measure, valid, cfg.get("smooth", 3.95))
    mid, width, low, high, bend, tilt = raw.T
    ws = np.quantile(width, 0.66)
    width = np.clip(width, max(0.28, 0.075 * ws), np.inf)
    # Round out missing portions in the shadow of another lock.
    depth = np.clip(high - low, np.maximum(0.33 * width, np.minimum(1.5, 0.19 * ws)), 0.75 * width)
    depth *= cfg.get("thickness", 0.92)
    upper = high + 0.012 * depth
    bend = np.clip((bend - 0.31 * depth) * 0.5, 0.036 * width, 0.138 * width)
    tilt = np.clip(tilt * 0.68, -0.11 * width, 0.11 * width)
    width *= cfg.get("width", 1.021)
    # All measurements are in the local section frame.
    trace = w * mid[:, None] + n * (upper - 0.5 * depth)[:, None]
    spread = cfg.get("curve", 5.1 if ws < 0.34 * fan.span_mm else 8.0)
    trace = stabilise(trace, spread)
    width = np.clip(stabilise(width[:, None], spread * 0.87)[:, 0], 0.065 * ws, None)
    depth = np.clip(stabilise(depth[:, None], spread * 0.93)[:, 0], 0.1 * width, 0.82 * width)
    tilt = stabilise(tilt[:, None], spread * 1.15)[:, 0]
    bend = stabilise(bend[:, None], spread)[:, 0]
    base_curve = CubicSpline(u, trace, bc_type="natural")
    local = [p - trace[j] for j, p in enumerate(sections)]
    obs = [np.stack([p @ w[j], p @ n[j]], axis=1) for j, p in enumerate(local)]
    fork = cfg.get("fork", find_fork(obs, ws) if len(f) > 4500 and ws > 6 else None)
    cross = CubicSpline(u, np.stack((mid * 0, mid * 0, width, depth), 1), bc_type="natural")
    angle_curve = CubicSpline(u, np.unwrap(np.arctan2(w[:, 1], w[:, 0])), bc_type="natural")
    phi = np.unwrap(np.arctan2(w[:, 1], w[:, 0]))
    arc = np.sum(norm(np.diff(origin + ex * trace[:, 0:1] + ey * trace[:, 1:2], axis=0)))
    lng = max(arc, 0.55 * fan.span_mm)
    ns = int(np.clip(np.ceil(lng / 4.2) + 1, 21, 84))
    sides = int(np.clip(np.round(ws / 10) * 4 + 12, 16, 36))
    param = np.linspace(0.0, 1.0, ns)
    param = param - 0.23 * np.sin(2 * np.pi * param) / (2 * np.pi)
    blend = CubicSpline(u, np.column_stack([trace, width, depth, bend, tilt, phi]), bc_type="natural")
    pad0 = cfg.get("extend_root", min(0.052, 0.28 * width[2] / lng))
    pad1 = cfg.get("extend_tip", min(0.025, 0.13 * width[-3] / lng))
    t = param * (1 + pad0 + pad1) - pad0
    vals = blend(np.clip(t, u[0], u[-1]))
    # Continue the end tangent instead of flattening onto the last observed ring.
    for use, z in [(t < u[0], u[0]), (t > u[-1], u[-1])]:
        slope = (blend(min(0.997, z + 0.048)) - blend(max(0.003, z - 0.048))) / 0.048
        vals[use, :2] += (t[use, None] - z) * slope[:2]
    cx, cy, width, depth, bend, tilt, phi = vals.T
    crown = np.clip(param / cfg.get("root", 0.087), 0.0, 1.0)
    point = np.clip((1 - param) / cfg.get("tip", 0.24), 0.0, 1.0)
    fade = np.sqrt(1 - (1 - crown) ** 2) * (point * (1.6 - 0.60 * point))
    # A measured pointed tip only needs light assistance over its last few rings.
    fade = fade ** np.clip(0.48 + width[-1] / ws, 0.64, 1.17)
    width = width * fade
    depth = depth * fade
    bend = bend * fade
    tilt = tilt * fade
    angle = np.arange(sides) * 2 * np.pi / sides
    a, b = np.cos(angle), np.sin(angle)
    yy = b * np.sqrt(1 + 0.75 * a * a + 0.30 * a**4)
    x = 0.5 * width[:, None] * a
    y = 0.5 * depth[:, None] * yy - bend[:, None] * a * a + tilt[:, None] * a
    groove = np.clip((width - 12.0) / 27.0, 0, 1) * np.minimum(1.6, width * 0.027)
    rails = np.sin(t * 4.8 + 1.8)[:, None] * 0.07
    flute = (
        0.64 * np.exp(-(((a + 0.21 + rails) / 0.32) ** 2))
        - 0.94 * np.exp(-(((a + 0.42 + rails) / 0.100) ** 2))
        + 0.50 * np.exp(-(((a - 0.29 - rails) / 0.24) ** 2))
        - 0.82 * np.exp(-(((a - 0.46 - rails) / 0.104) ** 2))
    )
    y += cfg.get("flutes", 1.0) * groove[:, None] * flute * np.maximum(0, b)[None, :] ** 2
    origin, ex, ey = fan.frame(t)
    trace = origin + ex * cx[:, None] + ey * cy[:, None]
    lateral = ex * np.cos(phi[:, None]) + ey * np.sin(phi[:, None])
    normal = ey * np.cos(phi[:, None]) - ex * np.sin(phi[:, None])
    rings = trace[:, None, :] + lateral[:, None, :] * x[:, :, None] + normal[:, None, :] * y[:, :, None]
    if "tail" in cfg and not fork:
        rings = curl(rings, cfg["tail"], t)
        trace = rings.mean(1)
    pos = np.vstack((trace[0], rings[1:-1].reshape(-1, 3), trace[-1]))
    quad, tri = topology(ns, sides)
    if fork:
        pos, quad, tri = fork_mesh(fan, u, obs, cross, angle_curve, fork, sides, cfg, base_curve)
    amount = cfg.get("fair", max(1.6, (ns / 32) ** 4) * (1.3 if fork else 0.64))
    if amount:
        refined = fair_lines(pos, quad, amount)
        from igl.copyleft.cgal import remesh_self_intersections

        faces = triangles(quad, tri)
        for k in range(7):
            if not len(remesh_self_intersections(refined, faces, True, True)[2]):
                pos = refined
                break
            refined = (pos + refined) * 0.5
    if "offset" in cfg:
        pos += np.asarray(cfg["offset"])
    if "adjust" in cfg:
        local = (pos - fan.origin) @ fan.axes
        s = np.arctan2(local[:, 0], local[:, 2]) if fan.circular else local[:, 0]
        adjust = np.asarray(cfg["adjust"], float)
        pos += CubicSpline(adjust[:, 0], adjust[:, 1:], bc_type="natural")(
            np.clip((s - fan.lo) / fan.span, 0, 1)
        )
    pos, quad, tri = support_caps(pos, quad, tri)
    if volume(pos, triangles(quad, tri)) < 0:
        quad = quad[:, ::-1].copy()
        tri = tri[:, ::-1].copy()
    return {
        "v": pos,
        "quad": quad,
        "tri": tri,
        "guide": trace,
        "normal": normal,
        "width": width,
        "depth": depth,
        "sides": sides,
        "circular": fan.circular,
        "fork": bool(fork),
    }


def spread_delta(v, center, options):
    # Scale only part of the displacement locally. The rest moves the lock as a unit,
    # leaving its two edges free to separate from those of its neighbours.
    lift = options.get("rise", 1.0)
    d = v - center
    mean = d.mean(0)
    # Let the roots sit closer together than the ends.
    weight = ease((v[:, 2] - center[2] - 50.0) / 88.0)[:, None]
    return (0.34 * d + 0.66 * mean) * [0.099, 0.108, 0.081] * (1.0 - weight * 0.15) + unit(mean) * lift * (
        1.0 - weight
    )


def solve(folder, settings):
    src = np.load(folder / "exterior.npz")
    uvs = np.load(folder / "source_uv.npz")
    numbers = sorted(int(k[1:]) for k in src.files if k.startswith("v"))
    if not numbers:
        raise ValueError("No untreated exterior regions found")
    origin = np.asarray(settings.get("origin_mm", [0, 0, 0]), float)
    center = np.asarray(settings.get("center_mm", [0, -12, -22]), float)
    images = {}
    for name, file in settings.get("textures", {}).items():
        import cv2

        path = (Path(str(src["source"])).parent / file).resolve()
        image = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if image is None:
            raise FileNotFoundError(path)
        images[name] = image
    output = {
        "origin": origin,
        "numbers": np.array(numbers, "i"),
        "source": src["source"],
        "keep": src["keep"],
    }
    forks = []
    for k in numbers:
        v = src[f"v{k}"].astype("d") - origin
        f = src[f"f{k}"].astype(np.int64)
        options = settings.get("locks", {}).get(str(k), {})
        try:
            blade = fit(v, f, center, options)
            data = reproject(v, f, blade, uvs[f"u{k}"], images, center)
        except Exception as e:
            raise RuntimeError(f"Failed to reconstruct lock {k:03d}") from e
        pos, q, t = blade["v"], blade["quad"], blade["tri"]
        faces = triangles(q, t)
        if (
            not np.isfinite(pos).all()
            or volume(pos, faces) <= 0
            or not igl.is_edge_manifold(faces)
            or igl.boundary_loop(faces).size
        ):
            raise ValueError(f"Invalid closed volume for {k:03d}")
        if blade["fork"]:
            forks.append(k)
        data.update(
            v=pos.astype("f"),
            quad=q.astype("i"),
            tri=t.astype("i"),
            volume=volume(pos, faces),
            change=spread_delta(pos, center, options).astype("f"),
            fork=blade["fork"],
        )
        output.update({f"b{k}_{name}": value for name, value in data.items()})
    if "underlay" in settings:
        output["underlay"] = np.asarray(settings["underlay"], dtype="d")
    np.savez(folder / "curves.npz", **output)
    print(json.dumps({"rebuilt": len(numbers), "retained": src["keep"].tolist(), "branched": forks}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--settings",
        type=Path,
        help="Optional JSON with head-space origin, textures and individual lock settings",
    )
    parser.add_argument("--output", type=Path, help="Study output directory for surface repairs")
    args = parser.parse_args()
    config = json.loads(args.settings.read_text("utf-8")) if args.settings else {}
    if config.get("method") == "surface":
        from .hair_skin import solve as repair_surfaces

        repair_surfaces(args.directory, args.output or args.directory, config)
    else:
        if args.output:
            parser.error("--output is specific to the surface method")
        solve(args.directory, config)
