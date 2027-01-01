"""Legacy Nyxie re-loft experiment. The 14-point bevel and lining are NOT HairDeck.

For unmodified native cards, use the hairdeck source in Form3D instead.
"""

import argparse
import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from threadpoolctl import threadpool_limits

from .deck_mesh import Mesh, deck_model, face_normals, outside
from .glb_accessors import attribute, read_glb
from .glb_space import from_world
from .glb_space import world as xyz
from .hair.geometry import Lock, arc, ease, length, unit
from .hair.preview_page import page as render_page
from .line_fitting import line_check, shape_limits
from .rods import Bundle
from .serialization import b64
from .strand_cards import Scalp, head_geometry, read_plan
from .validation import require


def primitive(g, name):
    return next(m for m in g[0]["meshes"] if m["name"] == name)["primitives"][0]


def positions(g, name):
    return attribute(g, primitive(g, name)["attributes"]["POSITION"]).astype(float)


def sample(p, u):
    return CubicSpline(arc(p), p, bc_type="natural")(u)


def smooth(v, sigma):
    return gaussian_filter1d(v, sigma, axis=0, mode="nearest")


@dataclass
class Card:
    index: int
    shape: str
    group: str
    original: np.ndarray
    uv: np.ndarray
    colors: np.ndarray
    edges: np.ndarray
    path: np.ndarray
    widths: np.ndarray
    radius: np.ndarray
    axis: np.ndarray
    ink: np.ndarray


def deck(args, plan, scalp, u):
    """The two side vertices of each indexed section bracket the JSON centre."""
    cards = read_plan(args.cards)
    require(len(cards) == plan["cards"], "重梳表与发片数量不匹配")
    hair, full = read_glb(args.hair), read_glb(args.proxy)
    proxy = positions(full, "head_proxy")
    v = positions(hair, "hair_cards")
    require(np.allclose(v, positions(full, "hair_cards")), "两个 GLB 的发型不同")
    prim = primitive(hair, "hair_cards")
    faces = attribute(hair, prim["indices"]).reshape(-1, 3).astype(int)
    tex = attribute(hair, prim["attributes"]["TEXCOORD_0"])
    rgb = attribute(hair, prim["attributes"]["COLOR_0"])[:, :3] / 255.0
    center = (proxy.max(0) + proxy.min(0)) * 0.5
    scale = 2 * scalp.radii / np.ptp(proxy, axis=0)[[0, 2, 1]]

    def local(x):
        return from_world(x - center) * scale

    result = []
    start = 0
    for i, card in enumerate(cards):
        a = np.array(card["seq"])
        end = start + len(a) * 4
        raw = v[start:end].reshape(-1, 4, 3)
        require(
            np.max(abs(0.5 * (raw[:, 0] + raw[:, 2]) - a[:, :3])) < 1e-6,
            f"第 {i} 片中心与 GLB 不对应",
        )
        ring = local(raw)
        axis = ring[:, 2] - ring[:, 0]
        wh = np.c_[length(axis), length(ring[:, 1] - ring[:, 3])]
        t = arc(a[:, :3])
        widths, depth = PchipInterpolator(t, wh)(u).T
        ink = PchipInterpolator(np.linspace(0, 1, len(card["colors"])), card["colors"])(
            u
        )
        path = sample(local(a[:, :3]), u)
        direction = unit(axis[np.argmax(wh[:, 0] > 0.1 * max(wh[:, 0]))])
        group = next((k for k in ("fringe", "cheeks", "side") if i in plan[k]), "back")
        indices = faces[(faces[:, 0] >= start) & (faces[:, 0] < end)] - start
        require(indices.min() >= 0 and indices.max() < end - start, "跨发片的三角面")
        result.append(
            Card(
                i,
                card["shape"],
                group,
                ring,
                tex[start:end],
                rgb[start:end],
                indices,
                path,
                widths,
                depth,
                direction,
                ink,
            )
        )
        start = end
    require(start == len(v), "GLB 包含未识别的顶点")
    return result


def fit(card, head, u):
    # Compress the proxy's extra puff and trim at the jaw before pinning the crown.
    p = card.path.copy()
    p[:, :2] *= [0.88, 0.84]
    p[:, 2] *= 0.88 - (0.26 if card.group == "fringe" else 0.21) * ease(
        (24 - p[:, 2]) / 63.0
    )
    margin = 2.8 + ease(u / 0.21) * np.minimum(card.radius * 0.38 + 1.0, 7.0)
    p = outside(p, head, margin)
    return outside(smooth(p, 1.2), head, margin)


def styling(plan):
    # Paths are middle and tip brush targets in scalp coordinates. Positive X
    # is screen right. A pair maps the same stroke to two distinct source cards.
    result = {}
    for keys, width, *points in plan["paths"]:
        for k, i in enumerate(keys):
            require(i not in result, "发片重复指定")
            result[i] = (width, np.asarray(points, float) * [1 - 2 * k, 1, 1])
    return result


def brush(card, base, shape, head, u, plan):
    p = base.copy()
    if card.index in shape:
        scale, trace = shape[card.index]
        j = np.argmax(p[:, 2] < trace[0, 2])
        # Preserve the imported crown, then pass through the chosen ink landmarks.
        k = max(3, j - 4)
        anchors = (
            np.vstack([p[:k:2], p[k], trace])
            if k % 2 == 0
            else np.vstack([p[:k:2], trace])
        )
        p = sample(anchors, u)
        p = smooth(p, 1.48)
        p[[0, -1]] = anchors[[0, -1]]
    else:
        scale = 1.04
        # Keep the lining made by the source model, tuck the ends towards the nape.
        p[:, 0] *= 1 - 0.20 * ease((u - 0.72) / 0.28)
        p[:, 1] -= 18 * ease((u - 0.77) / 0.23)
    margin = np.minimum(2.2 + 0.35 * card.radius, 7.0)
    # Carry the layer order at the temples up over the dome. A single continuous
    # arc avoids creating a shoulder where a crown stroke meets a lower one.
    p = sample(p, u)
    mid = np.argmin(abs(p[:, 2] - 8))
    layer = np.clip(length(p[mid, :2] / [116.0, 143.0]), 0.89, 1.14)
    radii = np.array([120.0, 144.0, 145.0]) * (
        1.0 + (layer - 1) * np.array([0.85, 0.8, 0.42])
    )
    cap = unit(p / radii) * radii
    f = ease((p[:, 2] + 2) / 73)
    p += f[:, None] * (cap - p)
    p = smooth(p, 1.7)
    p[0] = cap[0]
    p[:4] = CubicSpline([0, 4, 6], p[[0, 4, 6]], bc_type="natural")(np.arange(4))
    inset = plan["root_inset_mm"].get(str(card.index), 0.0)
    p -= (inset * (1 - ease(u / 0.46)))[:, None] * unit(p)
    if card.group == "fringe":
        depth = plan["fringe_inset_mm"].get(str(card.index), 12.0)
        p[:, 1] += depth * ease((60.0 - p[:, 2]) / 94.0)
    p = CubicSpline(arc(p)[::2], p[::2], bc_type="natural")(u)
    p = outside(p, head, margin)
    p = sample(p, u)
    lock = min(18, max(4, int(np.sum(p[:, 2] > 103))))
    return p, lock, scale


def relax(bundle, start, rest, target, head, gap, curled):
    pad, limit = shape_limits(bundle, curled)
    # Account for the underside of a ribbon, in addition to line clearance.
    pad += 1.5 + 1.6 * ease(bundle.s / 0.22)
    crown = ease((rest[:, :, 2] - 30.0) / 70.0)
    k = 1.0 / (12.0 - 5 * ease((bundle.s - 0.4) / 0.51) - 7.5 * crown) ** 4
    return bundle.relax_contacts(
        start, rest, target, k, head, pad, limit, gap,
        stiffnesses=(0.004, 0.015, 0.05, 0.09, 0.12, 0.15), margin=0.18, inclusive=True,
        initial_steps=150, steps=100, polish_passes=7,
        polish_margin=0.15, polish_stiffness=0.10, polish_span=9,
    )


def solve(cards, plan, cfg, head, u):
    shapes = styling(plan)
    base = np.stack([fit(c, head, u) for c in cards])
    targets, counts, factors = zip(
        *(brush(c, p, shapes, head, u, plan) for c, p in zip(cards, base))
    )
    targets = np.stack(targets)
    locks = [
        Lock(f"deck.{c.index:02d}", c.group, p, np.zeros((len(u), 4)), c.axis)
        for c, p in zip(cards, targets)
    ]
    bundle = Bundle(locks, cfg["material"], cfg["gravity"])
    # The cut is now fixed. First comb the imported curves at those lengths,
    # then keep the crown of this solution as a hard boundary during styling.
    influence = (
        0.43 * ease((bundle.s - 0.34) / 0.41) * ease((72.0 - targets[:, :, 2]) / 78.0)
    )
    comb, info = relax(
        bundle,
        targets,
        targets,
        targets + (base - targets) * influence[..., None],
        head,
        cfg["spacing_mm"],
        False,
    )
    bundle.hold_crown(comb, counts)
    q, final = relax(bundle, comb, targets, targets, head, cfg["spacing_mm"], True)
    check = line_check(head, np.stack([comb, q])[:, :, None])
    mask = np.arange(len(u))[None, :] < np.array(counts)[:, None]
    check["crown_drift_mm"] = float(length(q - comb)[mask].max())
    check["contacts"] = final
    check["comb_contacts"] = info
    print(json.dumps(check), flush=True)
    return bundle, comb, q, factors, mask


def orient(bundle, q, cards, head):
    """Parallel transport the width axes. Bias broad faces towards their design view."""
    frames = np.array(
        [replace(lock, points=p).frames() for lock, p in zip(bundle.locks, q)]
    )
    w, n = frames.transpose(1, 0, 2, 3)
    t = np.cross(w, n)
    radial = q / head["radii"] ** 2
    radial[:, :, 2] = np.maximum(radial[:, :, 2], 0)
    radial = unit(radial)
    view = np.array(
        [[0, -1, 0] if c.group in ("fringe", "cheeks") else [0, 1, 0] for c in cards]
    )
    bias = np.array(
        [
            {"fringe": 0.88, "cheeks": 0.56, "side": 0.0, "back": 0.63}[c.group]
            for c in cards
        ]
    )[:, None]
    mix = (bias * ease((bundle.s - 0.11) / 0.45))[..., None]
    ref = unit(np.cross(radial * (1 - mix) + view[:, None] * mix, t))
    angle = np.unwrap(np.arctan2((ref * n).sum(-1), (ref * w).sum(-1)), axis=1)
    angle -= np.round(angle[:, :1] / np.pi) * np.pi
    roll = bundle.twist(np.degrees(angle), 12.0)
    a = np.radians(roll)[..., None]
    wide = np.cos(a) * w + np.sin(a) * n
    return wide, np.cross(t, wide), roll


def lining(head):
    """An inset scalp patch behind the part and temples, trimmed away from the face."""
    a = np.linspace(-np.pi, np.pi, 97)[None, :]
    s = np.linspace(0.0001, 1.0, 29)[:, None]
    limit = np.radians(
        62 + 48 * ease((abs(a) - 0.47) / 0.95) + 41 * ease((abs(a) - 1.42) / 0.97)
    )
    phi = s * limit
    normal = np.stack(
        [np.sin(a) * np.sin(phi), -np.cos(a) * np.sin(phi), np.cos(phi)], -1
    )
    shape = head["radii"] + [1.0, 1.0, 4.0]
    points = normal * shape
    points[:, :, 2] -= 5 * ease((phi - 1.6) / 0.9)
    points[:, :, 2] += 16 * ease((normal[:, :, 2] - 0.67) / 0.33)
    t = np.arange(phi.size).reshape(phi.shape)[:-1, :-1]
    k = phi.shape[1]
    f = np.stack([t, t + k, t + 1, t + 1, t + k, t + k + 1], -1).reshape(-1, 3)
    uv = np.stack(np.broadcast_arrays(a / (2 * np.pi) + 0.5, s), -1).reshape(-1, 2)
    rgb = np.array([0.128, 0.098, 0.184]) + np.array([0.012, 0.043, 0.125]) * ease(
        (uv[:, 1:] - 0.6) / 0.4
    )
    return Mesh(
        "RootLining",
        points.reshape(-1, 3),
        f,
        uv,
        rgb**2.2,
        normal.reshape(-1, 3),
        "lining",
    )


def original(card):
    v = card.original.reshape(-1, 3)
    return Mesh(
        f"source.{card.index:02d}",
        v,
        card.edges,
        card.uv,
        card.colors,
        face_normals(v, card.edges),
        card.group,
    )


def colorize(card, v, lateral, facing):
    # The colour ramp travels on the material. Keep the highlights fixed on the
    # clump, including when seen from the back in a plain glTF viewer.
    x = lateral[None, :]
    a = abs(x)
    z = v[..., 2]
    tone = card.ink[:, None, :]
    tip = ease((-z - 23) / 105)
    if card.group == "cheeks":
        tip *= 0.42
    if card.group == "fringe":
        tip *= 0.0
    body = np.array([0.177, 0.149, 0.242]) + 0.15 * (tone - [0.19, 0.15, 0.26])
    body = (
        body * (1.0 - tip[..., None]) + np.array([0.253, 0.344, 0.688]) * tip[..., None]
    )
    h = z - (62.0 + 12.0 * np.sin(0.026 * v[..., 0]) ** 2 + 3.0 * np.sin(card.index))
    glint = np.exp(-(((h - 11 * x * x) / 9.0) ** 2)) + 0.21 * np.exp(
        -(((h - 20) / 12.0) ** 2)
    )
    lit = 0.94 + 0.08 * (1.0 - x**2) + 0.078 * np.sin(card.index * 5.2) + 0.05 * x
    lit += 0.056 * np.cos(12.0 * x + card.index * 1.3)
    lit = (
        lit
        * (0.88 + 0.12 * ease((z + 85) / 145))
        * (1 - 0.09 * ease((a - 0.70) / 0.30))
    )
    lit *= 0.93 + 0.07 * facing
    shine = glint * (1.0 - 0.77 * a**2) * (0.4 + 0.6 * ease((z + 10) / 80))
    shine += (0.5 + 0.14 * np.sin(13 * x + card.index)) * ease((glint - 0.64) / 0.3)
    color = body * lit[..., None] + np.array([0.234, 0.182, 0.255]) * shine[:, :, None]
    edge = (0.21 + 0.31 * ease((100 - z) / 62)) * ease((a - 0.93) / 0.07)
    color *= 1.0 - edge[..., None]
    return np.clip(color, 0.012, 0.98) ** 2.2


def make_cards(bundle, cards, comb, curves, factors, mask, head, plan):
    w0, n0, r0 = orient(bundle, comb, cards, head)
    w, n, roll = orient(bundle, curves, cards, head)
    # Preserve section rotation as well as positions above the part.
    first = mask.sum(1) - 1
    rel = np.arange(mask.shape[1])[None, :] - first[:, None]
    da = np.radians(r0 - roll) * (1 - ease(rel / 8.0))
    cc, ss = np.cos(da[..., None]), np.sin(da[..., None])
    w, n = w * cc + n * ss, n * cc - w * ss
    w[mask], n[mask] = w0[mask], n0[mask]
    s = bundle.s
    result = []
    # A shallow folded ribbon with a narrow bevel. The two lips share each edge.
    x = np.array(
        [-1, -0.945, -0.77, -0.43, 0, 0.43, 0.77, 0.945, 1, 0.89, 0.50, 0, -0.50, -0.89]
    )
    outer = np.arange(len(x)) <= 8
    side = np.where(outer, 1.0, -1.0)
    indices = np.arange((s.shape[1] - 1) * len(x)).reshape(-1, len(x))
    adj = np.roll(indices, -1, axis=1)
    faces = np.stack(
        [indices, adj, indices + len(x), adj, adj + len(x), indices + len(x)], -1
    ).reshape(-1, 3)
    for i, (p, c) in enumerate(zip(curves, cards)):
        u = s[i]
        depth = c.radius
        radius = c.widths * 0.5 * factors[i]
        # Prevent the inner edge of a turning ribbon from folding over itself.
        tangent = unit(np.gradient(p, axis=0))
        bend = abs((np.gradient(tangent, axis=0) * w[i]).sum(-1)) / length(
            np.gradient(p, axis=0)
        )
        radius = np.minimum(radius, 0.78 / np.maximum(0.0001, bend))
        radius *= (0.23 + 0.77 * ease(u / 0.135)) * (
            1.0 - 0.25 * ease((u - 0.85) / 0.15)
        )
        if c.group == "fringe":
            radius *= 1.0 - 0.27 * ease((u - 0.70) / 0.27)
        radius = np.maximum(0.024, smooth(radius, 0.9))
        radius[-1] = 0.025
        if c.group == "back":
            radius *= 1.0 - 0.29 * ease((u - 0.66) / 0.29)
        nape = plan["nape_half_width_mm"].get(str(c.index))
        if nape:
            radius = np.maximum(
                radius, nape * ease(u / 0.62) * (1 - ease((u - 0.85) / 0.15))
            )
        height = np.minimum(depth * 0.29, radius * 0.35)
        radial = unit(p / head["radii"] ** 2)
        flip = 1 if np.median((radial * n[i]).sum(-1)) > 0 else -1
        z = np.maximum(0, 1 - x**2) ** 0.72 * side
        if c.shape == "triangle":
            z *= np.where(outer, 0.80, 0.50)
        rings = (
            p[:, None]
            + (radius[:, None] * x)[..., None] * w[i, :, None]
            + (height[:, None] * z)[..., None] * n[i, :, None] * flip
        )
        rings = outside(rings, head, 0.85)
        face = faces if flip < 0 else faces[:, ::-1]
        tex = np.stack(np.broadcast_arrays((x + 1) * 0.5, 1 - u[:, None]), -1)
        color = colorize(c, rings, x, outer[None, :])
        vertices = rings.reshape(-1, 3)
        result.append(
            Mesh(
                f"{c.group}.{i:02d}",
                vertices,
                face,
                tex.reshape(-1, 2),
                color.reshape(-1, 3),
                face_normals(vertices, face),
                c.group,
            )
        )
    return result


def glb(meshes, center, head=None):
    return deck_model(meshes, center, head).build()


def run(args):
    print("旧版夜希重扫实验使用自定义截面。原生发片请用 Form3D 的 hairdeck 来源。")
    require(not any((Path(args.out) / ("Nyxie-HairDeck" + end)).exists()
                    for end in (".glb", "-Hair.glb", ".npz", ".html")), "请指定新的输出目录")
    plan = read_plan(args.plan)
    cfg = read_plan(plan["base"])
    head_asset = head_geometry(cfg["head"], texture=True)
    scalp = Scalp.fit(head_asset[0][0])
    head = {"center": np.zeros(3), "radii": scalp.radii}
    u = np.linspace(0, 1, cfg["samples"])
    cards = deck(args, plan, scalp, u)
    with threadpool_limits(limits=1):
        b, comb, q, factors, mask = solve(cards, plan, cfg, head, u)
        meshes = make_cards(b, cards, comb, q, factors, mask, head, plan)
    out = Path(args.out)
    out.mkdir(exist_ok=True, parents=True)
    center = scalp.center
    pieces = meshes + [lining(head)]
    full = glb(pieces, center, head_asset)
    raw = glb([original(c) for c in cards], center)
    (out / "Nyxie-HairDeck.glb").write_bytes(full)
    (out / "Nyxie-HairDeck-Hair.glb").write_bytes(glb(pieces, center))
    guides = np.stack([np.stack([c.path for c in cards]), comb, q])
    np.savez_compressed(
        out / "Nyxie-HairDeck.npz",
        head=cfg["head"],
        xyz_mm=guides,
        origin_mm=center,
        radii_mm=scalp.radii,
        crown_count=mask.sum(1),
        ids=[m.name for m in meshes],
        stages=["source", "comb", "curl"],
    )

    data = {
        "raw": b64(raw),
        "styled": b64(full),
        "center": xyz(center[None])[0].tolist(),
        "guides": b64(xyz(guides.reshape(-1, 3)).astype("<f4").tobytes()),
        "samples": len(u),
    }
    (out / "Nyxie-HairDeck.html").write_bytes(
        render_page("hairdeck.html", data)
    )
    print(len(cards), "cards", sum(len(x.f) for x in meshes), "triangles")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for key in ("proxy", "hair", "cards", "plan", "out"):
        cli.add_argument("--" + key, required=True)
    run(cli.parse_args())
