"""Shared sampling, contact fitting and output for line, ink and rear hair."""

from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from . import rods
from .contacts import line_contacts
from .hair.geometry import Lock, ease, length, scalp, unit
from .strand_cards import Scalp, constrain, head_geometry, read_plan
from .validation import require


@dataclass
class Cut:
    name: str
    group: str
    az: float
    polar: float
    mm: float
    spread: float
    mirror: int = 1


def haircut(cfg, pattern):
    """Cut lengths and root positions are inputs, independent of the final pose."""
    cuts = []
    for row in pattern["locks"]:
        group, name = row["region"], row["name"]
        az, polar, mm = cfg["cut"][group][name]
        width = 4.5 if row.get("lines", 17) < 14 else 9.0
        cuts.append(Cut(name, group, az, polar, mm, width))
        if row.get("mirror", pattern["regions"][group].get("mirror", False)):
            cuts.append(Cut(name, group, -az, polar + 0.65, mm + 1.3, width, -1))
    # Short layers grow below the crown. Vary the cut with the latitude
    # of the follicle so the nape ends sit close to the jaw.
    for i in range(36):
        az = 72 + 216 * (i + 0.5) / 36
        polar = 38 + 13 * (i % 3) + 6 * np.sin(2.40 * i)
        mm = 360 - 2.0 * polar + 5 * np.sin(i * 1.57)
        cuts.append(Cut("lining%02d" % i, "nape", az, polar, mm, 9))
    for i in range(9):
        az = (i - 4) * 10.2
        polar = 41 + 4 * np.cos(2.4 * i)
        cuts.append(Cut("base%d" % i, "fringe", az, polar, 220 - 2 * polar + 3 * np.cos(i), 7.5))
    # At the whorl, roots sit close to the part, fanning into separate
    # long upper layers. They share brush cues with their lower layers.
    for i, (group, name, az, mm) in enumerate(cfg["crown"]):
        side = -1 if group == "front" else 1
        polar = 2.4 + 1.5 * (i % 2)
        cuts.append(Cut(name, group, az, polar, mm, 10, side))
        if group != "fringe":
            cuts.append(Cut(name, group, -az, polar + 0.34, mm + 1.0, 10, -side))
    return cuts


def follicle(head, cuts, steps):
    theta = np.radians([c.az for c in cuts])
    polar = np.radians([c.polar for c in cuts])
    r = head["radii"]
    a = np.stack([np.sin(theta), -np.cos(theta), np.zeros_like(theta)], 1)
    up = np.array([0.0, 0.0, 1.0])
    root = scalp(head, np.degrees(theta), np.degrees(polar), lift=0.55)
    normal = unit(root / (r * r))
    tangent = unit(r * (a * np.cos(polar[:, None]) - up * np.sin(polar[:, None])))
    axis = unit(np.cross(up, a))
    # Only the root and launch direction are fixed. Gravity is applied to
    # the rest of the chain in rods.Bundle; this sweep is its feasible seed.
    launch = unit(tangent + (0.23 + 0.04 * np.cos(theta * 5))[:, None] * normal)
    ds = np.array([c.mm for c in cuts])[:, None] / (steps - 1)
    p = np.empty((len(cuts), steps, 3))
    p[:, 0], p[:, 1] = root, root + launch * ds
    for j in range(2, steps):
        p[:, j] = constrain(p[:, j - 1], -up, ds, r)
    straight = root[:, None] + launch[:, None] * ds[:, None] * np.arange(steps)[None, :, None]
    locks = [
        Lock(f"{c.group}.{c.name}.{i}", c.group, x, np.zeros((steps, 4)), w)
        for i, (c, x, w) in enumerate(zip(cuts, straight, axis))
    ]
    return locks, p


def shape_limits(bundle, curled):
    # No abrupt corners in the long part of a hair. Only the distal region
    # has a deliberately tighter turning radius in the last pass.
    s = bundle.s
    pad = 0.37 + ease(s / 0.21) * 0.82
    radius = 0.022 + 0.012 * (1.0 - ease(s / 0.15))
    if curled:
        radius += 0.042 * ease((s - 0.59) / 0.25)
    return pad, radius


def settle(bundle, seed, rest, goal, spring, head, gap, curled=False, steps=140, contacts=line_contacts):
    pad, radius = shape_limits(bundle, curled)
    q = bundle.solve(seed, rest, goal, spring, head, pad, radius, iterations=steps)
    applied = 0
    # Leave a small working margin for the changing closest locations
    # on two rods, then re-evaluate against the actual spacing policy.
    for stiffness in (0.0015, 0.003, 0.007, 0.015, 0.03, 0.03, 0.03, 0.03):
        contact, info = contacts(bundle.locks, q, gap + 0.14, stiffness)
        if info["shortfall_mm"] < 0.065:
            break
        applied += info["active"]
        q = bundle.solve(q, rest, goal, spring, head, pad, radius, contact, iterations=70)
    # Finish like a local rod edit. Refresh both witnesses after each
    # correction, preventing distant ends from sweeping into other locks.
    final = contacts(bundle.locks, q, gap)[1]
    for _ in range(8):
        if not final["active"]:
            break
        applied += final["active"]
        contact, _ = contacts(bundle.locks, q, gap + 0.15, 0.09)
        q = bundle.solve(
            q, q, q, np.full_like(bundle.s, 1.0 / 9**4), head, pad, radius, contact, iterations=100
        )
        final = contacts(bundle.locks, q, gap)[1]
    require(not final["active"], "发束间距尚未满足分区约束", "constraint", **final)
    return q, dict(final, corrections=applied)


def comb_neighbors(locks, natural, comb, material):
    """Transfer a fraction of the brush stroke across adjacent locks.
    Form3D follow uses the local material frame and the fixed-length
    rod equilibrium. Only the target load is changed, never the root.
    """
    result = comb.copy()
    old = [replace(lock, points=p) for lock, p in zip(locks, natural)]
    n = len(old)
    dist = length(natural[:, None, 15:31] - natural[None, :, 15:31]).mean(2)
    groups = np.array([l.group for l in old])
    dist[groups[:, None] != groups[None, :]] = np.inf
    dist[np.arange(n), np.arange(n)] = np.inf
    used = 0
    for j, i in enumerate(np.argmin(dist, axis=1)):
        weight = 0.31 * np.exp(-0.5 * (dist[j, i] / 24.0) ** 2)
        if weight < 0.06:
            continue
        driver = replace(old[i], points=comb[i])
        follower = rods.follow(old[j], old[i], driver, weight, None, material)
        result[j] += follower.points - natural[j] - weight * (comb[j] - natural[j])
        used += 1
    return result, used


def prepare(plan):
    cfg = read_plan(plan)
    pattern = read_plan(cfg["pattern"])
    pattern["head"] = cfg.get("head", pattern["head"])
    face = head_geometry(pattern["head"])[0]
    shape = Scalp.fit(face)
    head = dict(center=np.zeros(3), radii=shape.radii)
    return cfg, pattern, face, shape, head, haircut(cfg, pattern)


def line_check(head, xyz):
    """Closest point over the full length of every span, including between knots."""
    p = (xyz - head["center"]) / head["radii"]
    a = p[..., :-1, :]
    d = np.diff(p, axis=-2)
    u = np.clip(-np.sum(a * d, axis=-1) / np.sum(d * d, axis=-1), 0.0, 1.0)
    nearest = length(a + u[..., None] * d)
    gap = float((nearest.min() - 1.0) * min(head["radii"]))
    links = np.diff(xyz, axis=-2)
    ds = length(links)
    drift = length(xyz[..., 0, :] - xyz[:1, ..., 0, :]).max()
    stretch = np.max(np.abs(ds.sum(-1) - ds[:1].sum(-1)))
    angle = np.degrees(2.0 * np.arcsin(np.clip(0.5 * length(np.diff(unit(links), axis=-2)), 0.0, 1.0)))
    require(gap >= 0 and np.isfinite(xyz).all(), "发线穿入头皮或含有无效坐标")
    require(drift < 1e-5 and stretch < 1e-4, "发根或发长在阶段之间发生了漂移")
    return dict(
        min_scalp_gap_mm=gap,
        root_shift_mm=float(drift),
        length_change_mm=float(stretch),
        max_turn_deg=angle.max(axis=(1, 2, 3)).tolist(),
    )


def preview_points(points):
    """Compact display copy only. The .npz retains every solver sample."""
    n = points.shape[-2]
    p = points.reshape(-1, n, 3)
    # Only drop knots if the whole span stays within 0.12 mm of the chord.
    keep = np.ones(p.shape[:2], bool)
    for step in (2, 4, 8, 16):
        start = np.arange(0, n - step, step)
        if not len(start):
            break
        a = p[:, start]
        delta = (p[:, start + step] - a) / step
        straight = np.ones(a.shape[:2], bool)
        for j in range(1, step):
            diff = p[:, start + j] - a - delta * j
            straight &= np.einsum("ijk,ijk->ij", diff, diff) < 0.12**2
        for j in range(1, step):
            keep[:, start + j] &= ~straight
    line, knot = np.nonzero(keep)
    scale = min(128.0, 32760.0 / max(1.0, float(np.abs(p).max())))
    packed = np.empty((len(line), 4), dtype="<i2")
    packed[:, :3] = np.rint(p[line, knot] * scale)
    packed[:, 3] = knot
    return packed, scale


def viewer(data, html, reference=None):
    """Embed the three independent line states and the current head, offline."""
    import json

    from .serialization import b64

    with np.load(data) as saved:
        path = str(saved["head"])
        parts, mime, bitmap = head_geometry(path, texture=True)
        center = saved["origin_mm"]
        curves = saved["xyz_mm"]
        lanes = curves.shape[2]
        extra = saved["extra_owners"] if "extra_owners" in saved else np.empty(0, int)
        if len(extra):
            curves = np.concatenate(
                [curves.reshape(3, -1, curves.shape[3], 3), saved["extra_xyz_mm"]], axis=1
            )
        model = dict(
            head=[],
            texture="data:" + mime + ";base64," + b64(bitmap),
            version=Path(path).stem,
            radii=saved["radii_mm"].tolist(),
            samples=curves.shape[-2],
            lanes=lanes,
            extra=extra.tolist(),
            rear=saved["back_ids"].tolist() if "back_ids" in saved else [],
            palette=saved["back_palette"].tolist() if "back_palette" in saved else [],
            yaw=int(saved["view_deg"]) if "view_deg" in saved else 0,
            groups=saved["groups"].tolist(),
        )
        if "sections" in saved:
            model["stages"] = [b64(p.astype("<f4")) for p in curves]
            model["sections"] = [b64(p.astype("<f4")) for p in saved["sections"]]
            model["drawLocks"] = saved["draw_locks"].tolist()
            model["front"] = saved["front_ids"].tolist()
            if reference:
                model["sheets"] = [
                    "data:image/png;base64," + b64((Path(reference) / name).read_bytes())
                    for name in ("F.png", "B.png")
                ]
        else:
            model["stages"], model["curveScale"] = [], []
            for p in curves:
                packed, scale = preview_points(p)
                model["stages"].append(b64(packed))
                model["curveScale"].append(scale)
        for p in parts:
            data = np.c_[p.v - center, p.shading, p.art[:, :2]]
            model["head"].append(dict(data=b64(data.astype("<f4")), faces=b64(p.f.astype("<u4"))))
    template = Path(__file__).with_name("line_view.html").read_text(encoding="utf-8")
    if "sections" in model:
        js = Path(__file__).with_name("ink_view.js").read_text(encoding="utf-8")
        template = template.replace("/*LOCK_SHADER*/", js)
    content = json.dumps(model, separators=(",", ":")).replace("</", "<\\/")
    html.write_text(template.replace("/*MODEL*/", content), encoding="utf-8")
