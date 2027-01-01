"""Procedural single locks. Solve a 3D sweep and its material lanes before meshing.

Lengths are millimetres. t is fractional arc length, u a signed fraction of
the original width. All tips live in the moving frame of the same spine.
"""
from dataclasses import dataclass
import math
import random

import numpy as np

from ..geometry import Part
from ..validation import fields, require
from .surface_constraints import check_faces, closed_lock

STEPS = 112
LIMITS = {
    "length": (60, 500), "width": (4, 125), "thickness": (0.5, 40),
    "lean": (-85, 85), "bend": (-145, 145), "curl": (-130, 130),
    "depth": (-55, 55), "twist": (-65, 65),
    "forks": (0, 2), "split": (.44, .72), "spread": (.055, .35),
}
SEED_MAX = 2**31 - 1
T = np.linspace(0., 1., STEPS + 1)
NODES, WEIGHTS = np.polynomial.legendre.leggauss(5)


@dataclass(frozen=True)
class Fork:
    side: int
    start: int
    end: int
    share: float
    spread: float
    depth: float

    @property
    def cut(self):
        return self.side * (.5 - self.share)


@dataclass(frozen=True)
class Lock:
    part: Part
    axes: tuple
    edges: tuple
    cuts: tuple
    report: dict


def design(seed, overrides):
    fields(overrides, " ".join(LIMITS))
    require(type(seed) is int and 0 <= seed <= SEED_MAX, "种子需要 0 到 2147483647 的整数")
    for key, value in overrides.items():
        lo, hi = LIMITS[key]
        require(type(value) in (float, int) and lo <= value <= hi, f"{key} 需要在 {lo} 到 {hi} 之间")
    rng = random.Random(seed)
    sign = rng.choice([-1, 1])
    length = overrides.get("length", rng.randint(155, 275))
    width = overrides.get("width", round(length * rng.uniform(.102, .185), 2))
    # Three families of heading functions. Even the S has only one inflection.
    lean, bend, curl = rng.choice([
        (rng.randint(52, 82), -rng.randint(58, 94), -rng.randint(23, 54)),
        (rng.randint(16, 44), -rng.randint(55, 92), rng.randint(55, 86)),
        (rng.randint(34, 70), -rng.randint(30, 61), -rng.randint(94, 128)),
    ])
    params = dict(length=length, width=width, thickness=round(width * rng.uniform(.16, .28), 2),
                  lean=sign * lean, bend=sign * bend, curl=sign * curl,
                  depth=rng.choice([-1, 1]) * rng.randint(14, 44), twist=rng.randint(-38, 38),
                  forks=rng.randrange(3), split=round(rng.uniform(.45, .65), 3),
                  spread=round(rng.uniform(.12, .26), 3))
    params.update(overrides)
    require(type(params["forks"]) is int, "分叉数需要整数")
    require(.055 <= width / length <= .30, "宽度需要为长度的 5.5% 至 30%")
    require(.09 <= params["thickness"] / width <= .38, "厚度需要为宽度的 9% 至 38%")
    side = rng.choice([-1, 1])
    branches = []
    for j in range(params["forks"]):
        start = round((params["split"] + j * rng.uniform(.09, .15)) * STEPS)
        reach = rng.uniform(.58, .73) if j == 0 else rng.uniform(.78, .90)
        end = start + round((STEPS - start) * reach)
        # Lateral acceleration of the opening is proportional to offset
        # divided by free length squared. Short offshoots need less spread.
        spread = params["spread"] * (1 - .24 * j)
        share = rng.uniform(.20, .315)
        depth = rng.uniform(-.052, .052)
        budget = 1.24 * (end - start) / STEPS
        factor = min(1., budget / math.hypot(spread, depth))
        branches.append(Fork(side, start, end, share,
                             spread * factor, depth * factor))
        side = -side
    return params, tuple(branches)


def envelope(t):
    # Peak at 40%, then strictly decreasing through every fork.
    q = 3 * t / (2 + t)
    bell = 4 * q * (1 - q)
    return bell * (.35 + .65 * bell)


def opening(x):
    # Inherits both derivatives of the material rail at the split.
    return x**3 * (6 - 8*x + 3*x**2)


def plan(params, branches):
    # Solve a *single* turn budget for the whole curve. Never narrow a row or
    # move individual points to escape a tight turn. Use interval upper bounds
    # for both |dT/dt| and the swept radius, including all child tips.
    lean, bend, curl, depth = np.radians([params[k] for k in ("lean", "bend", "curl", "depth")])
    length = params["length"]
    lo, hi = T[:-1], T[1:]
    e = envelope(np.clip(.4, lo, hi))
    radius = np.hypot(params["width"], params["thickness"]) * .5 * e
    extra = np.zeros_like(radius)
    for fork in branches:
        span = (fork.end - fork.start) / STEPS
        s = np.clip((hi - T[fork.start]) / span, 0, 1)
        extra = np.maximum(extra, (lo < T[fork.end]) * opening(s) * span * length *
                           math.hypot(fork.spread, fork.depth))
    # Quadratic heading rate. Its absolute maximum on an interval is at
    # either endpoint or the one interior stationary point.
    peak = np.clip(bend / (bend + curl) if bend + curl else 0, lo, hi)
    derivative = np.max([abs(3*bend*(1-t)**2 + 3*curl*t*t)
                         for t in (lo, hi, peak)], axis=0)
    rate = np.hypot(derivative, 2 * depth)
    load = np.max(rate * (radius + extra)) / length
    # Bound total angular travel as well, even when the two controls oppose.
    total = np.sum(rate) / STEPS
    scale = float(min(1., .63 / max(load, 1e-9), np.radians(162) / max(total, 1e-9)))
    bend, curl, depth = bend * scale, curl * scale, depth * scale

    def tangent(t):
        theta = lean + bend*(1-(1-t)**3) + curl*t**3
        phi = depth*(1 - 2*t)
        return np.stack([np.sin(theta)*np.cos(phi), np.sin(phi), -np.cos(theta)*np.cos(phi)], -1)

    mid = (hi + lo) / 2
    velocity = tangent(mid[:, None] + NODES / (2 * STEPS))
    delta = np.einsum('ijk,j->ik', velocity, WEIGHTS) * (length / (2 * STEPS))
    axis = np.vstack([np.zeros(3), delta.cumsum(0)])
    tangents = tangent(T)
    width = transport(axis, tangents, np.array([np.cos(lean), 0., np.sin(lean)]))
    angle = np.radians(params["twist"]) * T[:, None]**2 * (3 - 2*T[:, None])
    width = width*np.cos(angle) + np.cross(tangents, width)*np.sin(angle)
    normal = np.cross(tangents, width)
    return axis, width, normal, dict(turnScale=scale, maxCurvatureLoad=float(load*scale),
                                     maxTurnDegrees=float(np.degrees(total*scale)))


def transport(axis, tangents, first):
    """Rotation-minimising frame by double reflection (Wang et al., 2008)."""
    def reflect(v, n):
        return v - (2 * (v @ n) / (n @ n)) * n

    width = np.empty_like(axis)
    width[0] = first
    for i, chord in enumerate(np.diff(axis, axis=0)):
        half = reflect(width[i], chord)
        diff = tangents[i+1] - reflect(tangents[i], chord)
        width[i+1] = reflect(half, diff)
    return width


def lane_geometry(params, branches, axis, width, normal, *, profile=None, columns=19, section=None):
    """Resolve every material rail before stitching. Shared columns stay identical."""
    steps = len(axis) - 1
    t = np.linspace(0., 1., steps + 1)
    bounds = sorted([-.5, .5] + [b.cut for b in branches])
    chunks = []
    for a, b in zip(bounds, bounds[1:]):
        # Cluster samples near the banks of each lenticular cross section.
        n = max(min(6, columns//3), round(columns * (b - a)))
        chunks.append(a + (b-a)*.5*(1 - np.cos(np.pi*np.arange(n)/n)))
    u = np.r_[np.concatenate(chunks), .5]
    shape = (envelope(t) if profile is None else profile)[:, None]
    x = shape * params["width"] * u
    half = .5 * shape * params["thickness"] * np.sqrt(1 - .997*(2*u)**2)
    if section:
        fields(section,"asymmetry edge_power ridges")
        power=section.get("edge_power",1)
        bias=section.get("asymmetry",0)
        require(.25<=power<=4 and abs(bias)<.95,"截面扁平程度或偏心量无效")
        half=.5*shape*params["thickness"]*(1-.997*(2*u)**2)**(.5*power)*(1+2*bias*u)
        for ridge in section.get("ridges",[]):
            fields(ridge,"u width gain span")
            a,b=ridge.get("span",[0,1])
            require(0<=a<b<=1 and abs(ridge["u"])<=.5 and ridge["width"]>0 and
                    -.95<=ridge["gain"]<=3,"脊线位置或幅度无效")
            fade=np.sin(np.pi*np.clip((t-a)/(b-a),0,1))**2
            half*=1+ridge["gain"]*fade[:,None]*np.exp(-((u-ridge["u"])/ridge["width"])**2)
    spans, cuts, axes = [], [], [axis]
    for b in branches:
        k = int(np.argmin(abs(u - b.cut)))
        bank = np.arange(k+1) if b.side < 0 else np.arange(k, len(u))
        a, e = b.start, b.end
        # The two skins converge gently at the future cleft. It is a groove
        # in the parent surface until the exact station where the banks part.
        r = np.clip((t - t[a] + .14) / .14, 0, 1)
        relief = r**3 * (10 + r*(-15 + 6*r))
        half *= 1 - .88 * relief[:, None] * np.exp(-((u-b.cut)/(.42*b.share))**2)
        s = np.arange(e - a + 1)[:, None] / (e - a)
        gain = opening(s) * params["length"] * (e-a) / steps
        center = (b.cut + b.side * .5) / 2
        # Each child uses a fixed portion of the existing section. Both
        # extra angle and relative taper have a zero second-order jet at s=0.
        fade = 1 - s**3
        fx = shape[a:e+1] * params["width"]
        cx = fx * center + b.side * gain * b.spread
        cz = gain * b.depth
        axes.append(axis[a:e+1] + cx*width[a:e+1] + cz*normal[a:e+1])
        bx = cx + fx * (u[bank] - center) * fade
        bz = np.broadcast_to(cz, bx.shape)
        spans.append((a, e, k, bank, bx, bz, fade))
        cuts.append(axis[a] + x[a, k]*width[a])
    # Every travelling surface has its own grid of midpoints and half-depths.
    # No child is capped or intersected with its parent.
    sections = [(axis[:, None] + x[..., None]*width[:, None], half, normal)]
    for a, e, k, bank, bx, bz, fade in spans:
        p = (axis[a:e+1, None] + bx[..., None]*width[a:e+1, None]
             + bz[..., None]*normal[a:e+1, None])
        sections.append((p, half[a:e+1, bank]*fade, normal[a:e+1]))
    return sections, spans, axes, cuts


def skin_offset(half, normal):
    # In a scalp chart each column has its own radial direction.
    return half[..., None] * (normal[:, None] if normal.ndim == 2 else normal)


def rail_limits(sections, spans, axes):
    """Hard angular limits on the proposed 3D rails, before triangulation.

    Include the parent segment immediately upstream of each child's first
    segment. Neither the renderer nor the mesh builder may fair the result.
    """
    def max_turn(p):
        delta = np.diff(p, axis=0)
        ds = np.linalg.norm(delta, axis=-1, keepdims=True)
        require(ds.min() > 1e-8, "发束导线折叠", "surface")
        turn = np.linalg.norm(np.diff(delta / ds, axis=0), axis=-1).max()
        return float(np.degrees(2 * np.arcsin(min(1., .5 * turn))))

    spine = max(max_turn(line) for line in axes)
    outer = 0.
    for sign in (-1, 1):
        for j, (p, h, normal) in enumerate(sections):
            skin = p + sign * skin_offset(h, normal)
            if not j:
                parent = skin
            else:
                a, _, _, bank, *_ = spans[j-1]
                skin = np.concatenate([parent[a-1:a, bank], skin])
            outer = max(outer, max_turn(skin))
    require(spine <= 6 and outer <= 8,
            "分叉或边线转弯过急，请减小卷曲、分叉张幅或厚度", "surface",
            axisTurn=spine, railTurn=outer)
    return dict(maxAxisStepDegrees=spine, maxRailStepDegrees=outer)


def stitch(sections, spans, *, uv=None):
    """Make one closed surface, reusing the two cut vertices at every fork."""
    vertices, faces, edges, junctions = [], [], [], []
    count = 0

    def add(points,station=0,bank=None):
        nonlocal count
        block = points.reshape(-1, 3)
        vertices.append(block)
        if uv is not None:
            if bank is None:
                uv.append([[.5,station/steps]])
            else:
                u=.02+.46*bank/(mid.shape[1]-1)
                uv.append(np.c_[np.r_[u,1-u],np.full(2*len(u),station/steps)])
        count += len(block)
        return np.arange(count-len(block), count).reshape(points.shape[:-1])

    def ring(ids):
        return np.r_[ids[0], ids[1, ::-1]]

    def bridge(before, after):
        i, j = ring(before), ring(after)
        quads = np.stack([i, np.roll(i, -1), np.roll(j, -1), j], -1)
        # On opposite walls of a slit use the same physical diagonal.
        quads[-1] = np.roll(quads[-1], 1)
        faces.append(quads[:, [0, 1, 2]])
        faces.append(quads[:, [0, 2, 3]])

    def cap(row, pole, start=False):
        ids = ring(row)
        if start:
            ids = ids[::-1]
        faces.append(np.column_stack((ids, np.roll(ids, -1), np.full(len(ids), pole))))

    def section(j, i, cols):
        mid, half, normal = sections[j]
        h = half[i, cols, None]*(normal[i] if normal.ndim == 2 else normal[i, cols])
        station=i if not j else spans[j-1][0]+i
        bank=cols if not j else spans[j-1][3][cols]
        return add(np.stack([mid[i, cols] + h, mid[i, cols] - h]),station,bank)

    def rails(j, a, e, cols):
        mid = sections[j][0]
        edges.extend([mid[a:e+1, k] for k in (cols[0], cols[-1])])

    mid = sections[0][0]
    steps = len(mid)-1
    cols = np.arange(mid.shape[1])
    pole = add(mid[0, 0])
    old = None
    first = 0
    for i in range(1, steps):
        row = section(0, i, cols)
        if old is None:
            cap(row, pole, True)
        else:
            bridge(old, row)
        for j, (a, e, k, bank, *_) in enumerate(spans, 1):
            if a != i:
                continue
            rails(0, first, i, cols)
            first = i
            junctions.append(row[:, cols == k].ravel().tolist())
            child = row[:, np.isin(cols, bank)]
            keep = cols >= k if bank[0] == 0 else cols <= k
            row, cols = row[:, keep], cols[keep]
            child_cols = np.arange(len(bank))
            for step in range(1, e-a):
                nxt = section(j, step, child_cols)
                bridge(child, nxt)
                child = nxt
            cap(child, add(sections[j][0][-1, 0],e))
            rails(j, 0, e-a, child_cols)
        old = row
    cap(old, add(mid[-1, 0],steps))
    rails(0, first, steps, cols)
    return np.vstack(vertices), np.vstack(faces), edges, junctions


def grow(seed, **overrides):
    params, branches = design(seed, overrides)
    axis, width, normal, limits = plan(params, branches)
    sections, spans, axes, cuts = lane_geometry(params, branches, axis, width, normal)
    limits.update(rail_limits(sections, spans, axes))
    limits["effectiveAngles"] = {k: params[k] * limits["turnScale"]
                                 for k in ("bend", "curl", "depth")}
    v, f, edges, junctions = stitch(sections, spans)

    part = closed_lock(v, f, dict(kind="grown_lock", seed=seed, fork_vertices=junctions))
    for a in (part.v, part.f, *axes, *edges, *cuts):
        a.setflags(write=False)
    check_faces(part)
    report = dict(seed=seed, parameters=params, **limits,
                  branches=[dict(side=b.side, at=b.start/STEPS, end=b.end/STEPS, share=b.share,
                                 spread=b.spread, depth=b.depth) for b in branches],
                  triangles=len(f), sharedForks=len(junctions), connected=True, closed=True,
                  selfIntersections=0)
    return Lock(part, tuple(axes), tuple(edges), tuple(cuts), report)
