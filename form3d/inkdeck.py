"""Historical Nyxie annotation adapter. For new characters use sources[kind=hairdeck]."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d
from threadpoolctl import threadpool_limits

from .deck_mesh import Mesh, deck_model, face_normals, outside
from .glb_space import world as xyz
from .hair.geometry import Lock, arc, clearance, ease, length, unit
from .hair.native import RELEASE, backend
from .hair.preview_page import page as render_page
from .line_fitting import line_check, shape_limits
from .rods import Bundle
from .serialization import b64 as data64
from .strand_cards import Scalp, head_geometry, read_plan
from .validation import require


@dataclass
class Stroke:
    name: str
    group: str
    path: np.ndarray
    width: np.ndarray
    layer: str
    view: str
    pin: int


def to_stroke(name, group, p, w, layer, view, u, head):
    t = arc(p)
    curve = CubicSpline(t, p, bc_type="natural")
    q = curve(u)
    key = name.split(".")[0]
    if view == "B":
        # Keep the back's wide crossing locks in front of their underlayer
        # all the way through the arc, as indicated by the T-junctions in B.
        height = {
            "heart": 143,
            "across": 150,
            "drop": 158,
            "over": 161,
            "veil": 146,
            "low": 144,
            "edge": 144,
            "wave": 142,
            "nape": 134,
            "hook": 141,
        }.get(key)
        if height:
            cap = height * np.sqrt(
                np.maximum(
                    0.18,
                    1.0 - (q[:, 0] / 143.0) ** 2 - (np.maximum(q[:, 2], 0) / 155) ** 2,
                )
            )
            cap -= (10.0 if key in ("wave", "hook") else 18.0) * ease(
                (-q[:, 2] - 27) / 68.0
            )
            fade = {"wave": 0.66, "hook": 0.78, "nape": 0.89, "edge": 0.8}.get(key, 0.0)
            q[:, 1] += (
                (cap - q[:, 1])
                * ease((120 - q[:, 2]) / 86.0)
                * (1.0 - fade * ease((u - 0.73) / 0.27))
            )
    if view == "F" and group == "fringe":
        reach = {
            "core": 132,
            "sweep": 139,
            "cross": 145,
            "thread": 149,
            "split": 135,
            "temple": 135,
            "foillock": 140,
        }[key]
        brow = -reach * np.sqrt(
            np.maximum(
                0.22, 1 - (q[:, 0] / 132) ** 2 - (np.maximum(q[:, 2], 0) / 152) ** 2
            )
        )
        brow += 9 * ease((3.0 - q[:, 2]) / 43.0)
        q[:, 1] += (brow - q[:, 1]) * ease((108.0 - q[:, 2]) / 55.0)
    if key in ("wing", "breeze", "loop", "curl", "slash"):
        # A side projection combines the two sides of the head. Keep the
        # overhanging arcs inside the oblique silhouette of the nearer side.
        profile = {
            "wing": 54.0,
            "breeze": 61.0,
            "loop": 64.0,
            "curl": 68.0,
            "slash": 99.0,
        }
        y = q[:, 1]
        q[:, 1] = y - np.maximum(0.0, y - profile[key]) * 0.83 * ease(
            (abs(q[:, 0]) - 62) / 68
        )
        if key in ("wing", "breeze", "loop"):
            q[:, 1] -= 29 * ease((u - 0.79) / 0.21)
    if key in ("cheek", "lower", "lip", "jaw", "cut"):
        q[:, 1] += ease((26 - q[:, 2]) / 82.0) * np.array(
            11.0 if key in ("cheek", "lip") else 7.0
        )
    if layer != "inner":
        q = outside(q, head, 7.0 + 4.5 * ease(u / 0.33))
    else:
        q = outside(q, head, 3.3 + 1.0 * ease(u / 0.28))
    q = gaussian_filter1d(
        np.pad(q, ((5, 5), (0, 0)), mode="reflect", reflect_type="odd"),
        1.29,
        axis=0,
        mode="nearest",
    )[5:-5]
    q = outside(q, head, 3.35 + ease(u / 0.24))
    q = CubicSpline(arc(q), q, bc_type="natural")(u)
    widths = PchipInterpolator(t, w)(u)
    widths = np.maximum(widths, 0.03)
    widths[-1] = 0.012
    pin = int(np.clip((q[:, 2] > 102).sum(), 3, 17))
    return Stroke(name, group, q, widths, layer, view, pin)


def extract(plan, head, u):
    # Artist annotations, in the original pixel coordinates of Nyxie-Ink-5.
    # A row is [front/back x, vertical pixel, side x, full width in pixels].
    cams = plan["cameras"]
    _, side, _, side_ppm = cams["S"]
    strokes = []
    for group, rows in plan["groups"].items():
        for key, paired, view, points in rows:
            _, cx, cy, ppm = cams[view]
            a, b, s, w = np.array(points, float).T
            v = np.c_[
                (a - cx) / ppm * (1 if view == "F" else -1),
                (s - side) / side_ppm,
                (cy - b) / ppm,
            ]
            if key in plan["oblique"]:
                view2, x, y = plan["oblique"][key]
                angle, ox, oy, scale = cams[view2]
                co, si = np.cos(np.radians(angle)), np.sin(np.radians(angle))
                delta = (x - ox) / scale - (v[-1, 0] * co - v[-1, 1] * si)
                dz = (oy - y) / scale - v[-1, 2]
                v += (
                    ease((arc(v) - 0.58) / 0.42)[:, None]
                    * np.clip([co * delta, -si * delta, dz], -7, 7)
                    * 0.55
                )
            for sign in [1, -1] if paired else [1]:
                ident = key + (".R" if sign == 1 else ".L") if paired else key
                p = v * [sign, 1, 1]
                # Keep the part wide enough to cover the two facing roots.
                width = w / ppm
                if key == "crown":
                    p[:, 0] -= np.sign(p[0, 0]) * 3.8 * (1 - ease(arc(p) / 0.17))
                if key in ("flick", "breeze", "slash"):
                    p[0, 0] = {"flick": 4.7, "breeze": 3.9, "slash": 4.4}[key] * sign
                if key == "fine":
                    p[:, 2] -= 4.8 * (1.0 - ease(arc(p) / 0.41))
                    p[:, 1] -= (
                        13.0 * ease(arc(p) / 0.48) * (1.0 - ease((arc(p) - 0.51) / 0.4))
                    )
                if paired:
                    width[0] = (
                        max(width[0], 2.25 * abs(p[0, 0]))
                        if width.max() > 17
                        else width[0]
                    )
                layer = "accent" if w.max() < 16 else "outer"
                strokes.append(to_stroke(ident, group, p, width, layer, view, u, head))
    return strokes


def inner(strokes, head, u):
    # The part is underlaid by two short native cards growing in opposite
    # directions along the sagittal seam. Both roots sit below the outer locks.
    part = np.array(
        [
            [0, -91, 97],
            [0, -78, 106],
            [0, -54, 120],
            [0, -28, 128],
            [0, 0, 143],
            [0, 24, 132],
            [0, 55, 121],
            [0, 79, 104],
            [0, 98, 89],
        ],
        float,
    )
    strokes.append(
        to_stroke(
            "part.crown",
            "back",
            part,
            [1, 10, 11, 10, 9, 11, 14, 10, 0],
            "inner",
            "",
            u,
            head,
        )
    )
    for sign in (-1, 1):
        t = np.linspace(-0.16, 1.04, 8)
        p = np.stack(
            [
                16.0 * sign * np.cos(t),
                128 * np.sin(t) * sign,
                130 * np.cos(t) + 4 * np.exp(-(((t - 0.04) / 0.26) ** 2)),
            ],
            1,
        )
        strokes.append(
            to_stroke(
                "part." + ("B" if sign > 0 else "F"),
                "back" if sign > 0 else "fringe",
                p,
                [26, 37, 44, 45, 43, 39, 29, 0],
                "inner",
                "",
                u,
                head,
            )
        )
        for i, az in enumerate([17, 40, 56, 72, 89, 105, 120, 134, 148, 162, 176]):
            a = np.radians(az)
            t = np.linspace(0, np.pi / 2, 8)
            p = np.stack(
                [
                    110 * np.sin(t) * np.sin(a),
                    -131 * np.sin(t) * np.cos(a),
                    134 * np.cos(t),
                ],
                1,
            )
            p[:, 1] -= (43 - 4 * i) * np.cos(t) ** 2
            p[0, 0] = 3.1 + 0.32 * i
            p = unit(p / head["radii"]) * (head["radii"] + 3.9)
            if i < 2:
                p = p[:-1]
                p = np.vstack([p, [p[-1, 0], p[-1, 1] - 2, 9]])
            elif i == 2:
                p = np.vstack(
                    [
                        p,
                        [
                            [88, -71, -35],
                            [89, -66, -62],
                            [81, -70, -84],
                            [65, -79, -94],
                        ],
                    ]
                )
            else:
                t0 = np.array([a, a + 0.015, a - 0.004, a - 0.054, a - 0.16, a - 0.31])
                z = np.array([-34, -72, -103, -122, -132, -128]) + 3 * np.cos(
                    i * 2.1
                ) * np.array([0.0, 0.4, 0.8, 1, 1.0, 1])
                r = np.array([0.966, 0.86, 0.78, 0.69, 0.59, 0.46])
                q = np.stack([np.sin(t0) * 110 * r, -np.cos(t0) * 131 * r, z], 1)
                q[-2:, 1] -= [5, 18]
                q[:, 0] += np.array([0, 2, 5, 2, -4, -16]) * np.cos(a - np.pi / 2)
                if i >= 8:
                    q[3:, 0] -= np.array([1, 11, 24])
                p = np.vstack([p, q])
            p *= np.array([sign, 1, 1])
            w = np.interp(
                arc(p),
                [0, 0.18, 0.38, 0.64, 0.79, 0.9, 0.956, 1],
                [10, 23, 35, 36, 30, 14, 6, 0],
            )
            g = (
                "back"
                if i >= 5
                else "side"
                if i >= 3
                else "cheeks"
                if i == 2
                else "fringe"
            )
            strokes.append(
                to_stroke(
                    f"inner.{i:02d}.{'R' if sign > 0 else 'L'}",
                    g,
                    p,
                    w,
                    "inner",
                    "",
                    u,
                    head,
                )
            )


def relax(bundle, start, goal, target, head, gap, curled):
    pad, turn = shape_limits(bundle, curled)
    pad += 1.45
    # A short parting lock can still be over the crown at its very tip.
    span = np.minimum(
        11.0 - 4.0 * ease((bundle.s - 0.42) / 0.46),
        12.0 - 7.0 * ease((goal[:, :, 2] - 27.0) / 72.0),
    )
    k = 1.0 / span**4
    return bundle.relax_contacts(
        start, goal, target, k, head, pad, turn, gap,
        stiffnesses=(0.004, 0.015, 0.04, 0.08, 0.14), margin=0.2, inclusive=False,
        initial_steps=170, steps=85, polish_passes=10,
        polish_margin=0.16, polish_stiffness=0.12, polish_span=8,
    )


def solve(strokes, cfg, head):
    goal = np.stack([x.path for x in strokes])
    locks = [
        Lock(
            x.name,
            x.group,
            x.path,
            np.zeros((len(x.path), 4)),
            np.array([1.0, 0.0, 0.0]),
        )
        for x in strokes
    ]
    bun = Bundle(locks, cfg["material"], cfg["gravity"])
    # Comb first with a looser tip, then fix the crown while tightening the ends.
    loose = goal.copy()
    end = ease((bun.s - 0.67) / 0.33)
    pivot = round((goal.shape[1]-1) * 33 / 48)
    loose[:, :, :2] += end[..., None] * (goal[:, pivot:pivot+1, :2] - goal[:, :, :2]) * 0.38
    gap = cfg["spacing_mm"]
    comb, stats = relax(bun, goal, goal, loose, head, gap, False)
    # Protect the width-rail tangent stencil as well as the annotated roots.
    bun.hold_crown(comb, [min(len(x.path), max(5, x.pin+2)) for x in strokes])
    final, contacts = relax(bun, comb, goal, goal, head, gap, True)
    checks = line_check(head, np.stack([comb, final])[:, :, None])
    checks["crown_mm"] = float(
        max(
            length(a[: x.pin] - b[: x.pin]).max()
            for x, a, b in zip(strokes, comb, final)
        )
    )
    require(not stats["active"] and not contacts["active"], "发线间距未满足，检查保护段和所属分区",
            "constraint", combed=stats, curled=contacts)
    require(checks["crown_mm"] < 1e-5, "卷曲时头顶发生漂移", "constraint")
    return comb, final, checks, [stats, contacts]


def normal_field(stroke, p, hd, head):
    # Choose only the root direction. All orientations along the card are
    # subsequently determined by the upstream rotation-minimising frame.
    tang = hd.tangents(p)
    radial = p / head["radii"] ** 2
    radial[:, 2] = np.maximum(radial[:, 2], 0.0)
    radial = unit(radial)
    a = hd.bishop(np.eye(3)[np.argmin(abs(tang[0]))], tang)
    b = np.cross(tang, a)
    w = stroke.width
    ref = radial.copy()
    if stroke.view:
        f = {"fringe": 0.61, "cheeks": 0.36, "side": 0.12, "back": 0.41}[stroke.group]
        ref = unit(
            ref
            + np.array([0.0, -1.0 if stroke.view == "F" else 1.0, 0.0])
            * f
            * ease(arc(p) / 0.47)[:, None]
        )
    ideal = unit(np.cross(ref, tang))
    d = np.stack([(a * ideal).sum(1), (b * ideal).sum(1)], 1)
    m = (d.T * (w**2)) @ d
    _, vec = np.linalg.eigh(m)
    v = vec[:, -1]
    axis = unit(v[0] * a[0] + v[1] * b[0])
    return axis


def build(strokes, curves, head, hd):
    items = []
    for stroke, p in zip(strokes, curves):
        axis = normal_field(stroke, p, hd, head)
        direction = hd.bishop(axis, hd.tangents(p))
        widths = stroke.width.copy()
        # Limit projected width at tight turns, before building the mesh.
        curvature = abs(
            (np.gradient(unit(np.gradient(p, axis=0)), axis=0) * direction).sum(1)
        ) / length(np.gradient(p, axis=0))
        widths = np.minimum(widths, 1.52 / np.maximum(curvature, 0.0001))
        tri = stroke.layer != "inner"
        thickness = np.minimum(widths * 0.088, 1.45 if tri else 0.62)
        seq = np.c_[
            p * 0.001, widths * 0.001, thickness * 0.001, np.broadcast_to(axis, p.shape)
        ]
        kind = "triangle" if tri else "square"
        v, faces = hd.card_mesh_vf(seq, int(tri))
        require(len(v) == 4 * len(p), "HairDeck 原生截面数量不符")
        uv = hd.card_uv(seq)
        items.append(
            (stroke.name, stroke.group, stroke.layer, seq, kind, v * 1000, faces, uv)
        )
    return items


def saved_rails(strokes, cards, comb, hd):
    rails, drift = [], 0.
    for stroke, row, p in zip(strokes, cards, comb):
        seq = row[3].copy()
        seq[:, :3] = p * .001
        before = hd.card_mesh_vf(seq, hd.SHAPE_NAMES.index(row[4]))[0] * 1000
        both = np.stack([before, row[5]]).reshape(2, -1, 4, 3)
        drift = max(drift, float(length((both[1]-both[0])[:stroke.pin]).max()))
        rails.append(both[:, :, [0, 2]])
    require(drift < 1e-5, "卷曲使受保护的原生发片扭动", "constraint", drift_mm=drift)
    return np.stack(rails, axis=1), drift


def generate(args, hd):
    plan = read_plan(args.plan)
    cfg = read_plan(plan["base"])
    out = Path(args.out)
    require(plan["release"] == RELEASE, "标记方案与本地 HairDeck 快照版本不符")
    targets = ["Nyxie-native-cards.json", "Nyxie-InkDeck.npz", "Nyxie-InkDeck.glb",
               "Nyxie-InkDeck-Hair.glb", "Nyxie-InkDeck.html"]
    require(not any((out / name).exists() for name in targets), "请为新候选指定未使用的输出名或目录")
    args.sheet = Path(args.sheet) if getattr(args, "sheet", None) else out / plan["sheet"]
    require(args.sheet.is_file(), "请用 --sheet 提供已配准的五视图线稿")
    asset = head_geometry(cfg["head"], texture=True)
    shape = Scalp.fit(asset[0][0])
    head = {"center": np.zeros(3), "radii": shape.radii}
    u = np.linspace(0, 1, cfg["samples"])
    strokes = extract(plan, head, u)
    inner(strokes, head, u)
    with threadpool_limits(limits=1):
        comb, curves, checks, contacts = solve(strokes, cfg, head)
        cards = build(strokes, curves, head, hd)
        edges, checks["crown_surface_shift_mm"] = saved_rails(strokes, cards, comb, hd)
    checks["min_vertex_gap_mm"] = float(min(clearance(head, row[5])[0].min() for row in cards))
    out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out / "Nyxie-InkDeck.npz", head=cfg["head"], stages=["combed", "curled"],
                        xyz_mm=np.stack([comb, curves]), rails_mm=edges,
                        guides=[x.name for x in strokes], groups=[x.group for x in strokes],
                        crown_count=[x.pin for x in strokes], origin_mm=shape.center, radii_mm=shape.radii,
                        checks=json.dumps(checks), contacts=json.dumps(contacts))
    print(json.dumps({"count": len(cards), "checks": checks, "contacts": contacts,
                          "space": "z-up-m", "center_mm": shape.center.tolist()}, allow_nan=False))
    spec = [{"shape": row[4], "seq": row[3].tolist()} for row in cards]
    (out / "Nyxie-native-cards.json").write_text(
        json.dumps(spec, separators=(",", ":")), encoding="utf8"
    )
    return cards, asset, shape.center


def paint(cards):
    # A shared UV atlas of strokes and cel colour. Geometry stays native.
    nx = 10
    ny = (len(cards) + nx - 1) // nx
    w, h = 160, 448
    pad = 4
    bitmap = np.empty((ny * h, nx * w, 3), np.uint8)
    bitmap[:] = [36, 29, 49]
    xx = np.clip((np.arange(w)[None, :] - pad) / (w - 2 * pad - 1), 0, 1)
    v = np.clip((np.arange(h)[:, None] - pad) / (h - 2 * pad - 1), 0, 1)
    u = 2 * xx - 1
    meshes = []
    for k, (key, group, layer, seq, kind, verts, faces, uv) in enumerate(cards):
        p = seq[:, :3] * 1000
        s = arc(p)
        x, z = [np.interp(v, s, d) for d in p[:, [0, 2]].T]
        widths = 1000 * np.interp(v, s, seq[:, 3])
        shade = layer == "inner"
        phase = k * 2.399963
        tip = ease((-z - 32) / 99)
        if group == "cheeks":
            tip *= 0.6
        if group == "fringe":
            tip *= 0.0
        tint = np.array([43, 36, 59]) * (1.0 + 0.11 * np.sin(phase))
        blue = np.array([55, 76, 158]) * (1.0 + 0.12 * np.cos(phase))
        base = tint * (1.0 - tip[..., None]) + blue * tip[..., None]
        # Narrow brush striations and a broken, curved highlight, on the card's UVs.
        stripe = u + 0.018 * np.sin(v * 7 + phase)
        flow = (
            0.027 * np.sin(17 * stripe + phase)
            + 0.038 * np.sin(34 * stripe + phase * 3)
            + 0.018 * np.cos(77 * stripe - phase)
        )
        edge = np.abs(u)
        lit = 0.93 + 0.085 * u * np.cos(phase * 4) + 0.11 * (1 - edge**3) + flow
        lit *= 0.91 + 0.09 * ease((z + 80) / 133)
        ink = 1 - ease((1 - edge) * widths / 1.6)
        lit *= 1 - 0.46 * ink
        a = z - (60 + 11 * np.sin(x / 58) ** 2 + 6 * np.cos(phase))
        h1 = a - 9 * u * u - 3 * np.sin(phase + 17 * u) - 1.6 * np.cos(42 * u)
        glint = np.exp(-((h1 / 12) ** 2)) * 0.54 + 0.42 * ease((11 - abs(h1)) / 6)
        glint += 0.19 * np.exp(-(((a - 29 - 14 * u) / 13) ** 2))
        glint += 0.32 * np.exp(-(((a - 58 + 13 * u) / 12) ** 2))
        impact = glint * (1 - edge**3) * (0.77 + 0.13 * np.cos(phase) + flow * 3.0)
        color = base * lit[..., None] + impact[..., None] * [74, 57, 83]
        if shade:
            color *= 0.84
        if group in ("cheeks", "fringe"):
            color += ease((-z + 5) / 55)[..., None] * [15, 6, 8]
        i, j = k % nx, k // nx
        bitmap[j * h : j * h + h, i * w : i * w + w] = np.clip(color, 0, 255).astype(
            "u1"
        )
        tex = (
            uv * [w - 2 * pad - 1, h - 2 * pad - 1]
            + [i * w + pad + 0.5, j * h + pad + 0.5]
        ) / [nx * w, ny * h]
        meshes.append(
            Mesh(
                key,
                verts,
                faces,
                tex,
                np.ones_like(verts),
                face_normals(verts, faces),
                group,
            )
        )
    encoded = cv2.imencode(".png", bitmap[:, :, ::-1])[1].tobytes()
    return meshes, encoded


def textured(meshes, center, texture, head=None):
    # Append just the colour atlas to Form3D's GLB. No post-processing of positions.
    builder = deck_model(meshes, center, head)
    doc = builder.d
    doc["asset"]["generator"] = "Form3D / native HairDeck"
    attrs = doc["materials"][0]["pbrMetallicRoughness"]
    image = builder.add("images", {"mimeType": "image/png", "bufferView": builder.view(texture)})
    attrs["baseColorTexture"] = {"index": builder.add("textures", {"source": image})}
    return builder.build()


def export(args, cards, asset, center):
    meshes, texture = paint(cards)
    full = textured(meshes, center, texture, asset)
    out = Path(args.out)
    (out / "Nyxie-InkDeck.glb").write_bytes(full)
    (out / "Nyxie-InkDeck-Hair.glb").write_bytes(textured(meshes, center, texture))
    page(args, full, center, cards)


def page(args, full, center, cards):
    out = Path(args.out)
    ink = args.sheet.read_bytes()
    guides = xyz(np.vstack([a[3][:, :3] for a in cards])) * 1000
    data = {
        "full": data64(full),
        "sheet": data64(ink),
        "center": xyz(center[None])[0].tolist(),
        "guides": data64(guides.astype("<f4").tobytes()),
        "samples": len(cards[0][3]),
        "outer": sum(c[2] != "inner" for c in cards),
    }
    (out / "Nyxie-InkDeck.html").write_bytes(
        render_page("inkdeck.html", data)
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", default="form3d/examples/nyxie-inkdeck.json")
    parser.add_argument("--out", required=True)
    parser.add_argument("--sheet", help="已配准的五视图 PNG，可与输出目录分开")
    args = parser.parse_args()
    export(args, *generate(args, backend()))
