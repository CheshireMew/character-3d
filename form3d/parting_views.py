"""Render the same hairstyle from five directions and plot actual crown guides."""

from dataclasses import replace
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .geometry import basis
from .validation import require
from .hair_solid import solids, foundation
from .reconstruction_check import previous_rings, recover
from .reconstruction_view import Painter

CAMERAS = {
    "F": [0, 627, 595, 3.64],
    "Q": [24, 572, 571, 3.79],
    "S": [90, 606, 598, 3.69],
    "H": [141, 615, 580, 3.74],
    "B": [180, 627, 598, 3.64],
}
CHEEK = [-41, 627, 623, 3.54]
CROWN = [24, 1055, 2045, 13.0]
TOP = ["top", 627, 644, 3.47]
SIZE = 720
CELLS = {"F": (0, 0), "S": (1, 0), "B": (2, 0), "Q": (0.411, 1), "H": (1.56, 1)}
COLORS = {"fore": "#bd456a", "seam": "#00857b", "rear": "#564dc7"}


def draw_frames(parts, tex, center, cameras, size, *, ink=False):
    renderer = Painter(parts, tex, center, 2 * size)
    try:
        return {
            key: renderer.draw(camera, ink=ink).resize(
                (size, size), Image.Resampling.LANCZOS
            )
            for key, camera in cameras.items()
        }
    finally:
        renderer.close()


def sheet(hair, parts, c, *, ink=False):
    # White fitting geometry writes depth, so back hair stays behind the head.
    blank = [replace(m, kind=7, texture=-1, key="Fitting") for m in parts]
    frames = draw_frames(blank + hair, {}, c, CAMERAS, SIZE, ink=ink)
    plate = Image.new("RGB", (SIZE * 3, SIZE * 2), "white")
    for k, (x, y) in CELLS.items():
        plate.paste(frames[k], (round(x * SIZE), y * SIZE))
    return plate


def old_style(path, c):
    from .parting_surface import cap, tint, style_lock

    info = json.loads((Path(path) / "Nyxie-3D.json").read_text(encoding="utf8"))
    data = info["locks"]
    rings = previous_rings(path, data.keys())
    if info["format"].startswith("form3d.parted-hair."):
        # Recover the previous geometry directly from its GLB. The order of
        # the stored locks also determines the highlight phase of each mesh.
        levels = {row[0]: row[3] for row in info["layout"]["sections"]}
        flow = info["layout"].get("flow", {})
        meshes = [cap(c, flow.get("crown_sweep"))]
        for i, (key, record) in enumerate(data.items(), 1):
            old = SimpleNamespace(
                key=f"G{i:02d}", region=record["zone"], points=rings[key] - c
            )
            mesh = solids(old, c)
            mesh.key = key
            old.level = levels[key.rsplit(".", 1)[0]]
            old.relief = flow.get("relief", 0)
            tint(mesh, c, old.level)
            if old.relief:
                style_lock(mesh, c, old)
            meshes.append(mesh)
        return meshes
    meshes = [foundation(c)]
    for key, points in rings.items():
        region = data[key]["zone"]
        if region != "curl":
            meshes.append(
                solids(SimpleNamespace(key=key, region=region, points=points - c), c)
            )
    return meshes


def font(size):
    return ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", size)


def plan(locks, top):
    # Draw the upper paths in the same orthographic view as the render.
    n = top.width
    img = Image.new("RGB", (2 * n, n + 86), "white")
    img.paste(top, (0, 0))
    canvas = Image.new("RGB", (2 * n, 2 * n), "white")
    pen = ImageDraw.Draw(canvas)

    def xy(p):
        return ((p[..., :2] * [1, -1]) * TOP[3] + TOP[1:3]) * (2 * n / 1254)

    def dot(pos, r, fill):
        x, y = pos
        pen.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    markers = {k: [] for k in COLORS}
    # End the lines where hair starts to fall vertically. Otherwise a top
    # projection would put curled ends back on top of the root diagram.
    for a in locks:
        pts = xy(a.guide[a.guide[:, 2] > 5])
        points = list(map(tuple, pts))
        k = a.region
        markers[k].append(points[0])
        pen.line(points, fill=COLORS[k], width=4, joint="curve")
        if a.name in (
            "frame",
            "bang",
            "side",
            "wave",
            "ribbon",
            "crest",
            "cape",
            "spine",
        ):
            i = int(len(pts) * 0.69)
            d = pts[i + 1] - pts[i - 1]
            d /= max(1.0e-6, np.linalg.norm(d))
            perp = np.array([-d[1], d[0]])
            pen.polygon(
                [
                    tuple(pts[i] + d * 16),
                    tuple(pts[i] - d * 13 + perp * 10),
                    tuple(pts[i] - d * 13 - perp * 10),
                ],
                fill=COLORS[k],
            )
    ends = {k: tuple(np.mean(markers[k], axis=0)) for k in ("fore", "rear")}
    seam = [ends["rear"], *sorted(markers["seam"], key=lambda p: p[1]), ends["fore"]]
    pen.line(seam, fill=COLORS["seam"], width=9)
    for p in markers["seam"]:
        dot(p, 8, COLORS["seam"])
    for k, p in ends.items():
        dot(p, 18, COLORS[k])
    pen.text((n, 84), "后", fill="#757283", font=font(42), anchor="mm")
    pen.text((n, n * 2 - 79), "前", fill="#757283", font=font(42), anchor="mm")
    img.paste(canvas.resize((n, n), Image.Resampling.LANCZOS), (n, 0))
    legend = ImageDraw.Draw(img)
    legend.text(
        (n // 2, n + 30), "头顶俯视", anchor="mm", font=font(27), fill="#312b46"
    )
    for i, (key, label) in enumerate(
        [("fore", "刘海 · 前端"), ("seam", "侧发 · 分缝"), ("rear", "后发 · 后端")]
    ):
        legend.text(
            (int(n * (1 + (i + 0.5) / 3)), n + 30),
            label,
            anchor="mm",
            font=font(26),
            fill=COLORS[key],
        )
    return img


def middle_path(meshes, center):
    """Project the same actual mid-side lock for the two inspection views."""
    strand = next((m for m in meshes if m.key == "wave.R"), None)
    if strand is None:
        return None
    rings = recover(strand.v - center)
    points = (rings[:, 4] + rings[:, 12]) * 0.5
    turn = int(np.argmax(points[:, 1]))
    path = {"turn": turn}
    for key, (yaw, x, y, scale) in [("T", TOP), ("S", CAMERAS["S"])]:
        projected = (points @ basis(yaw).T)[:, :2] * [scale, -scale] + [x, y]
        path[key] = projected.round(2).tolist()
    return path


def study(q, parts, tex, c, base, hair, locks):
    style = [base] + hair
    previews = {}
    versions = [style]
    if q.get("previous"):
        prior = old_style(q["previous"], c)
        versions.insert(0, prior)
    for model in versions:
        views, top = ("Five", "Top") if model is style else ("Previous", "PreviousTop")
        for suffix in ("", "Ink"):
            previews[views + suffix] = sheet(model, parts, c, ink=bool(suffix))
            previews[top + suffix] = draw_frames(
                model, {}, c, {"T": TOP}, 840, ink=bool(suffix)
            )["T"]
    previews["Roots"] = plan(locks, previews["Top"])
    n = 800
    for key in ("Cheek", "Crown"):
        previews[key] = Image.new("RGB", (len(versions) * n, n + 68), "white")
    for i, model in enumerate(versions):
        frames = draw_frames(parts + model, tex, c, {"Cheek": CHEEK, "Crown": CROWN}, n)
        for key, frame in frames.items():
            label = "本版" if i == len(versions) - 1 else "上一版"
            ImageDraw.Draw(previews[key]).text(
                ((i + 0.5) * n, 34), label, anchor="mm", font=font(26), fill="#312b46"
            )
            previews[key].paste(frame, (i * n, 68))
    sources = []
    if q.get("reference_sheet"):
        ref = Path(q["reference_sheet"])
        with Image.open(ref) as source:
            require(source.size == (1536, 1024), "请使用 1536 × 1024 的夜希五视图")
        top_ref = q.get("reference_top")
        if top_ref:
            require(Path(top_ref).is_file(), "缺少顶部线稿")
            top_ref = Path(os.path.relpath(top_ref, q["out"])).as_posix()
        sources.append(
            ["线稿", Path(os.path.relpath(ref, q["out"])).as_posix(), top_ref, None]
        )
    if len(versions) > 1:
        sources.append(
            ["上一版", "Previous.png", "PreviousTop.png", middle_path(prior, c)]
        )
    sources.append(["本版", "Five.png", "Top.png", middle_path(style, c)])
    gallery = Path(__file__).with_name("parting.html").read_text(encoding="utf8")
    return previews, gallery.replace(
        "@@SOURCES@@", json.dumps(sources, ensure_ascii=False).replace("<", "\\u003c")
    ).replace("@@CELLS@@", json.dumps(CELLS))
