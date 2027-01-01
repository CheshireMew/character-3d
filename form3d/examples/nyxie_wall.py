"""Recover editable flow guides from Nyxie's existing hair charts, in millimetres."""

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from form3d.hair.geometry import ease, length, unit

SOURCE = Path("artifacts/.temp/hair-joined/fitted.npz")
ORIGIN = [0.0, -4.0, 1580.0]
HEAD = {
    "kind": "studio",
    "character": "nyxie",
    "version": "Fusion10-Lite-R1",
    "meshes": ["NX_Face", "NX_Eyes", "NX_Lids", "NX_Ears", "NX_Mouth", "NX_Details", "NX_Body", "NX_Coat"],
}


def smooth(a, sigma=1.9):
    return gaussian_filter1d(a, sigma, axis=0, mode="nearest")


def paint(key):
    seed = sum((i + 1) * ord(c) for i, c in enumerate(key))
    palette = {
        "A": ("#30283f", "#70505b", 1544, 1490),
        "B": ("#2c253c", "#443246", 1525, 1433),
        "C": ("#2e263f", "#374989", 1498, 1398),
        "D": ("#211c34", "#39509d", 1519, 1398),
        "E": ("#211d37", "#364e99", 1525, 1394),
        "F": ("#292135", "#43354c", 1750, 1730),
    }
    base, ends, top, bottom = palette[key[0]]
    return {
        "seed": seed,
        "base": base,
        "ends": ends,
        "fade_mm": [top, bottom],
        "strength": 0.67,
        "shine": "#c199d3",
        "band_mm": [1610 + 4 * np.sin(seed), 9] if key != "F01" else [1733, 16],
    }


def tuft():
    path = [
        [2, -38, 78],
        [-11, -43, 91],
        [-33, -49, 114],
        [-41, -47, 140],
        [-31, -42, 162],
        [-11, -34, 176],
        [14, -23, 179],
        [34, -12, 170],
        [43, -6, 155],
        [41, -4, 145],
    ]
    return {
        "kind": "hair_sweep",
        "id": "F01",
        "path_mm": (np.array(path) + ORIGIN).tolist(),
        "across": [0.9, 0.65, 0.65],
        "width_mm": [4, 14, 24, 28, 23, 16, 9, 5, 2.6, 1.2],
        "depth_mm": [3, 7, 14, 18, 17, 12, 7, 4, 2, 1],
        "tilt_deg": [0, 3, 7, 14, 23, 28, 30, 30, 30, 30],
        "split": 0.83,
        "columns": 18,
        "steps": 96,
        "finish": paint("F01"),
    }


def accents():
    # The broad fringe follows the underside of the bang. The other
    # paths float away from the silhouette and curl back into the bob.
    sketches = [
        (
            "A",
            [
                [4, -77, 56],
                [22, -108, 64],
                [44, -128, 45],
                [61, -130, 14],
                [72, -121, -19],
                [80, -111, -47],
                [91, -95, -78],
            ],
            [4, 19, 27, 31, 26, 15, 6],
            [0.8, -0.6, 0.2],
        ),
        (
            "C",
            [
                [62, -25, 68],
                [87, -29, 53],
                [103, -30, 27],
                [119, -19, 2],
                [126, -4, -29],
                [132, 6, -68],
                [127, 18, -102],
            ],
            [10, 30, 48, 43, 38, 24, 12],
            [0.1, 1, 0.2],
        ),
        (
            "B",
            [
                [88, -72, 39],
                [116, -65, 4],
                [148, -59, -25],
                [180, -39, -49],
                [198, -2, -77],
                [192, 25, -105],
                [169, 42, -121],
                [154, 43, -115],
            ],
            [1.5, 5, 8, 8.4, 7, 4.5, 2, 1],
            [0.8, 0.7, 0.1],
        ),
        (
            "C",
            [
                [98, -49, 34],
                [130, -56, 0],
                [155, -42, -34],
                [171, -12, -62],
                [186, 6, -102],
                [183, 2, -130],
                [168, 13, -146],
                [147, 20, -146],
                [136, 19, -133],
            ],
            [2, 7, 12, 11, 9, 7, 5, 2.7, 1.2],
            [0.3, 0.85, 0.1],
        ),
        (
            "D",
            [
                [125, 13, -57],
                [145, 11, -89],
                [156, 17, -124],
                [154, 26, -152],
                [136, 39, -171],
                [115, 47, -172],
                [98, 49, -158],
            ],
            [2, 6, 8, 7, 5.5, 4, 1.2],
            [0.85, 0.38, 0.23],
        ),
        (
            "E",
            [
                [82, 36, -93],
                [96, 28, -128],
                [100, 24, -156],
                [87, 18, -177],
                [65, 18, -181],
                [48, 22, -168],
            ],
            [4, 7, 8, 6, 3, 1.5],
            [0.89, 0.5, 0.16],
        ),
        (
            "D",
            [
                [79, 112, -81],
                [80, 133, -118],
                [66, 137, -149],
                [45, 127, -171],
                [19, 106, -183],
                [9, 89, -173],
            ],
            [2, 8, 9, 8, 4, 2],
            [0.9, 0.4, 0.2],
        ),
    ]
    for i, (group, path, span, across) in enumerate(sketches):
        for sign in (-1, 1):
            key = group + ".Arc" + str(i) + (".L" if sign == 1 else ".R")
            pts = np.array(path, float) * [sign, 1, 1]
            if i >= 2:
                pts[:, 1] += sign * np.linspace(0.0, 8.0, len(path))
                pts[:, 2] += sign * np.linspace(0.0, 3.0, len(path))
            yield {
                "kind": "hair_sweep",
                "id": key,
                "path_mm": (pts + ORIGIN).round(3).tolist(),
                "across": (np.array(across) * [sign, 1, 1]).tolist(),
                "width_mm": span,
                "depth_mm": (np.array(span) * (0.25 if i < 2 else 0.58)).round(3).tolist(),
                "split": 0.69,
                "columns": 12 if i < 2 else 7,
                "steps": 64,
                "finish": paint(key),
            }


def paired(points, chart, count):
    # Extract flow lines on the mid-surface only. The meshes, their topology
    # and the original two skins do not enter the resulting Form3D recipe.
    u = np.linspace(0, 1, 16)
    lines, depth = [], []
    for j in range(1, count + 1):
        sides = []
        for sign in [1, -1]:
            ix = np.where((chart[:, 8] == j) & (chart[:, 4] == sign))[0]
            x, ids = np.unique(chart[ix, 2], return_index=True)
            sides.append(PchipInterpolator(x, points[ix[ids]])(u))
        lines.append(np.mean(sides, axis=0))
        depth.append(np.percentile(length(sides[0] - sides[1]), 92))
    return smooth(np.array(lines)), smooth(np.array(depth))


def free_tips(points, chart, cut, count):
    result = []
    for j in range(count):
        mask = chart[:, 6] == j
        ticks = chart[mask, 8].astype(int)
        width = np.ptp(chart[mask, 2])
        values = points[mask]
        path = np.array([values[ticks == i].mean(0) for i in range(cut, ticks.max() + 1)])
        tail = CubicSpline(np.linspace(0, 1, len(path)), smooth(path, 1.2))(np.linspace(0, 1, 10)[1:])
        tail[-1] = path[-1]
        result.append({"share": float(width), "path_mm": (tail + ORIGIN).round(4).tolist()})
    return result


def sculpt(key, grid, tips):
    """Shape the crown, ear pockets and nape on the entire guide net before lofting."""
    x, y, z = grid.transpose(2, 0, 1)
    # Ease into the central part at the crown instead of carving a deep V.
    z += 9 * np.exp(-((x / 18) ** 2)) * ease((z - 53) / 43)
    if key in ("C04", "C02", "B06"):
        space = np.exp(-(((z - 48) / 42) ** 2)) * ease((x - 64) / 45)
        x -= (10 if key == "B06" else 16) * space
        if key == "C04":
            y += 8 * space
    if key in ("B01", "B09"):
        # Hold the broad side lock closer to the temple and clear the eye.
        x += np.sign(x) * 3 * ease((-z - 5) / 52)
        if key == "B09":
            y += 2.8 * np.exp(-(((z + 9) / 32) ** 2))
        for i, tip in enumerate(tips):
            path = np.array(tip["path_mm"])
            weight = ease(np.linspace(0.1, 1.0, len(path)))
            path[:, 0] += np.sign(path[-1, 0]) * weight * [6, 8, 5, 6, 2][i]
            path[:, 2] += weight * [2, 0, 0, 6, 1][i]
            tip["path_mm"] = path.round(3).tolist()
    if key.startswith(("D", "E")):
        # Roll the last section inward and stagger the upward turns.
        side = np.sign(x[22].mean())
        turn = ease((-z - 114) / 61)
        x -= side * turn * 3
        y -= turn * 5
        z += turn * 3
        for j, tip in enumerate(tips):
            amp = 6.5 + 3.5 * np.sin(2.8 * j + int(key[1:3]))
            tip.update(
                offset_mm=[float(-side * amp * 0.6), -3.0, float(amp)],
                bend_mm=[float(side * amp * 0.58), 1.0, -5.0],
            )
    if key.startswith("A"):
        lift = ease((-z - 34) / 41)
        z += (5 if key[1:3] in ("01", "02") else 2) * lift
        y += 4 * ease((-z + 37) / 86)
    return grid


def lock(bank, key):
    p, a, line = [bank[key + s].astype(float) for s in ("P", "a", "d")]
    num, split = bank[key + "c"]
    num = int(num)
    last = int(a[:, 8].max())
    major = key in ("B01", "B09", "C04")
    cut = int((split - 0.055 if num > 1 else 0.82) * last)
    grid, depth = paired(p, a, cut)
    # Keep the sweeping motion, remove small dents from previous fitting.
    station = np.linspace(0.0, 1.0, 27)
    grid = CubicSpline(np.linspace(0.0, 1.0, cut), grid)(station)
    depth = PchipInterpolator(np.linspace(0.0, 1.0, cut), depth)(station)
    chord = grid[:, -1] - grid[:, 0]
    axis = unit(chord)
    center = grid.mean(1)
    lateral = np.linspace(-0.5, 0.5, 16)[None, :, None]
    ruling = center[:, None] + chord[:, None] * lateral
    grid = ruling + (grid - ruling) * (0.75 if major else 0.55)
    # End each guide in a fan. Each blade then contracts independently.
    tail_t = np.linspace(0, 1, 14)[1:]
    if major:
        extent = np.mean(np.linalg.norm(np.diff(center, axis=0), axis=1)[-5:]) * 26
        distance = extent * (last - cut) / cut
        forward = unit(center[-1] - center[-3])
        continuation = grid[-1] + distance * tail_t[:, None, None] * forward
        tips = free_tips(p, a, cut, num)
    else:
        s = cut / last
        path = CubicSpline(np.linspace(0.0, 1.0, len(line)), smooth(line, 1.3))
        mid = path(s + tail_t * (1 - s)) + (center[-1] - path(s)) * (1 - ease(tail_t / 0.6))[:, None]
        tangent = unit(np.gradient(np.vstack([center[-1], mid]), axis=0))[1:]
        side = np.empty_like(tangent)
        old = axis[-1]
        for i, direction in enumerate(tangent):
            old = side[i] = unit(old - (old @ direction) * direction)
        width = length(chord[-1]) * (1 - (0.68 if num > 1 else 0.55) * ease(tail_t))
        continuation = mid[:, None] + (side * width[:, None])[:, None] * lateral
        tips = []
        for j in range(num):
            mask = a[:, 6] == j
            frac = (a[mask, 8].max() - cut) / (last - cut)
            tips.append(
                {"share": float(np.ptp(a[mask, 2])), "length": round(float(np.clip(frac, 0.62, 1)), 4)}
            )
    grid = sculpt(key, np.vstack([grid, continuation]), tips)
    depth = np.r_[depth, depth[-1] * (1 - 0.65 * ease(tail_t))]
    # Keep the authored fork station while fitting the flow lines around
    # the lash line and the clasp. The clasp compresses the upper section.
    arc = length(np.diff(grid.mean(1), axis=0))
    start = arc[:26].sum() / arc.sum()
    z = grid[:, :, 2]
    if key == "B09":
        inner = np.linspace(1, 0, grid.shape[1])
        lash = np.exp(-(((z + 80) / 21) ** 2)) * inner
        clasp = np.exp(-(((z + 25) / 36) ** 2))
        grid[:, :, 0] += 3 * lash
        grid[:, :, 1] -= 5 * lash + 1.6 * clasp
        depth *= 1 - 0.56 * clasp[:, 3]
    if key == "E12":
        grid[:, :, 0] -= 9 * np.exp(-(((z + 134) / 26) ** 2))
    profiles = [
        [0.12, 0.63, 0.86, 0.98, 1, 0.93, 0.84, 0.61, 0.11],
        [0.08, 0.64, 0.95, 1, 0.91, 0.99, 0.89, 0.64, 0.08],
        [0.08, 0.51, 0.75, 0.89, 0.98, 1, 0.91, 0.65, 0.09],
    ]
    return {
        "kind": "hair_wall",
        "id": key,
        "guides_mm": (grid.transpose(1, 0, 2) + ORIGIN).round(4).tolist(),
        "depth_mm": np.maximum(0.3, depth * 0.91).round(4).tolist(),
        "tips": tips,
        "split": round(float(start), 6),
        "columns": 32 if major else 18 if num > 1 else 10,
        "steps": 96 if major else 72,
        "groove": 0.18,
        "profiles": profiles,
        "finish": paint(key),
    }


def sources():
    with np.load(SOURCE, allow_pickle=False) as bank:
        for key in sorted(k[:-1] for k in bank.files if k.endswith("P") and k != "F01P"):
            q = lock(bank, key)
            if key == "B09":
                q["support"] = {
                    "part": "NX_Details",
                    "direction": [-0.68, 0.73, 0],
                    "gap_mm": 0.8,
                    "blend_mm": 23,
                }
            if key.startswith("A"):
                q["support"] = {"part": "NX_Face", "direction": [0, -1, 0], "gap_mm": 1.4, "blend_mm": 28}
            yield q
    yield tuft()
    yield from accents()


def review(scene, out):
    from PIL import Image, ImageDraw, ImageFont

    from form3d.sources import build
    from form3d.view import Camera, Renderer

    reference = Path("artifacts/midnight-cat/Nyxie-V178-高清参考")
    current = build([dict(HEAD, meshes=["NX_Hair"])])
    baseline = {**{k: scene[k] for k in HEAD["meshes"]}, **current}
    views = [(0, 0, 458), (3, -36, 494), (1, 90, 456), (4, 137, 490), (2, 180, 458)]
    res, gap = 768, 10
    canvas = Image.new("RGB", (5 * res + 4 * gap, 3 * (res + 72) + 2 * gap), "white")
    label = ImageDraw.Draw(canvas)
    font = ImageFont.truetype("msyhbd.ttc", 34)
    strip = Image.new("RGB", (res * 3 + 2 * gap, res), "white")
    for i, name in enumerate(("夜希  /  设计参考", "Fusion10 Lite  /  原发型", "Form3D  /  多引导线发束")):
        label.text((20, i * (res + 72 + gap) + 11), name, fill="#332b46", font=font)
    renderer = Renderer()
    try:
        for col, (index, angle, width) in enumerate(views):
            x = col * (res + gap)
            with Image.open(next(reference.glob(f"0{index}-*.png"))) as image:
                canvas.paste(image.convert("RGB").resize((res, res), Image.Resampling.LANCZOS), (x, 72))
            cam = Camera(
                {"width_mm": width, "center_mm": [0, 16, 1562], "size": [res, res], "view": angle}, scene
            )
            for i, parts in enumerate((baseline, scene), 1):
                frame = renderer.image(parts, cam, "anime")
                canvas.paste(frame, (x, 72 + i * (res + 72 + gap)))
            if col in (0, 1, 4):
                strip.paste(frame, ((0, 1, 4).index(col) * (res + gap), 0))
    finally:
        renderer.close()
    canvas.save(out / "Compare.jpg", quality=95, subsampling=0)
    strip.save(out / "Nyxie.png")


def main():
    from form3d import rig
    from form3d.character import infer
    from form3d.delivery import decode
    from form3d.hair.rebuild import inspect
    from form3d.playcheck import verify
    from form3d.session import Session

    parser = argparse.ArgumentParser(description="夜希多引导线发型样件，输出到新目录")
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out
    out.mkdir(parents=True, exist_ok=False)
    with Session(out / "Nyxie.f3d") as session:
        session.execute({"op": "create", "sources": [HEAD, *sources()]})
        scene = session.project.scene(0)
        hair = {k: p for k, p in scene.items() if k not in HEAD["meshes"]}
        for p in hair.values():
            topology = inspect(p)
            if not topology["closed_single"] or topology["tip_islands"] != p.origin["tips"]:
                raise ValueError(f"{p.name} 的发束连通性或发尾数量不符")
        design = infer(hair)
        raw = rig.model(hair, design, rev=0)
        result = verify(decode(raw), hair, hair, design, {}, 0)
        rig.output(out / "Nyxie-Hair.glb", raw)
        review(scene, out)
        print(
            json.dumps(
                {
                    "out": str(out.resolve()),
                    "locks": len(hair),
                    "walls": sum(p.origin["kind"] == "hair_wall" for p in hair.values()),
                    "tips": sum(p.origin["tips"] for p in hair.values()),
                    "triangles": sum(len(p.f) for p in hair.values()),
                    "glb": result["state"],
                },
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    main()
