"""Nyxie's central part and scalloped cheek locks. One surface for all views."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from form3d.examples.nyxie_cheek import HEAD, ORIGIN, TMP, original
from form3d.examples.nyxie_cheek_fork import (
    CHARCOAL,
    FRAMES,
    PAPER,
    PURPLE,
    WINDOW,
    label,
    reference_views,
)
from form3d.examples.nyxie_cheek_fork import (
    OUT as PRIOR,
)
from form3d.examples.nyxie_cheek_fork import (
    lock as old_lock,
)
from form3d.geometry import basis
from form3d.hair.rebuild import inspect
from form3d.session import Session
from form3d.view import Camera, Renderer

OUT = TMP.parents[1] / "midnight-cat/Form3D-CheekRelief"

# Each point is front x, profile x and vertical position in the front sheet.
# The rearmost line first arches over the crown, then rolls toward the face.
FACE = [
    [
        (273, 664, 92),
        (273, 669, 80),
        (273, 679, 72),
        (273, 699, 61),
        (273, 720, 56),
        (273, 749, 50),
    ],
    [
        (281.5, 670.5, 86.7),
        (282, 680, 73),
        (283.5, 694, 65),
        (286, 718, 53),
        (287, 743, 45),
        (288, 778, 40),
    ],
    [
        (293.6, 675.6, 84.8),
        (295, 686, 71.6),
        (298.5, 702.7, 61.5),
        (304, 729.4, 47.8),
        (307, 758, 41.5),
        (309, 798, 37),
    ],
    [
        (307, 677.2, 90.4),
        (312.7, 689.5, 74.8),
        (320, 706.6, 63),
        (328, 735.3, 50.8),
        (332, 770.2, 46),
        (336, 814, 44),
    ],
    [
        (325, 680.5, 109),
        (333.5, 695.5, 88),
        (344, 706.6, 78.1),
        (356, 733.5, 64.9),
        (361, 771, 60),
        (365, 822, 60),
    ],
    [
        (342.5, 686, 132.6),
        (353.6, 702, 111.2),
        (365.5, 714.3, 97.7),
        (380.5, 734.3, 86),
        (387.6, 769.3, 82),
        (393, 822, 85),
    ],
    [
        (359, 693.5, 157.8),
        (371, 710.8, 135),
        (383.6, 726, 122.6),
        (398, 749, 114.2),
        (405, 769, 114),
        (412, 816, 116),
    ],
    [
        (372, 698.6, 183.1),
        (385.5, 721.5, 164),
        (398.6, 739.3, 151.2),
        (411.8, 758, 145.1),
        (419.7, 772.9, 146.8),
        (427, 805, 151),
    ],
    [
        (383.7, 702.4, 207.4),
        (395, 726, 193.6),
        (409, 747.3, 185),
        (422, 764.5, 184.3),
        (429.4, 775, 186.2),
        (436.2, 794, 188),
    ],
    [
        (389.8, 704.1, 235),
        (402, 730, 225.8),
        (417, 751.5, 223),
        (430, 766.2, 223.1),
        (436.2, 774.4, 224.4),
        (442.5, 784.9, 225),
    ],
    [
        (391, 705, 260),
        (405, 729.3, 260),
        (420, 748, 260),
        (432.5, 762.9, 260),
        (439, 769.4, 260),
        (444.8, 775.9, 260),
    ],
]
# Displacement from the visible face into the head, in drawing units.
BACK = [
    (0, 58, -61),
    (-4, 56, -63),
    (-9, 50, -64),
    (-14, 47, -62),
    (-20, 37, -52),
    (-24, 22, -38),
    (-18, 11, -20),
    (-12, 8, -9),
    (-9, 7, -3),
    (-8, 7, -1),
    (-7.8, 7.8, 0),
]

# One continuous perimeter. The intervening vertices are points ON the
# silhouette. A crease running into one of them does not define a slit.
RIM = [
    [
        (389.5, 704, 277),
        (386.4, 701.7, 296),
        (382.1, 696.5, 312),
        (375.6, 691, 324.6),
        (369, 684, 333),
        (361.3, 675.8, 339.5),
        (354, 667, 342.4),
        (348, 663, 342.6),
        (343, 660, 341.5),
    ],
    [
        (352.1, 668.2, 345.7),
        (362, 679, 346.2),
        (373, 694.5, 343.7),
        (385.6, 709.1, 336.7),
    ],
    [
        (383, 706.2, 347.3),
        (378.6, 701.4, 357.4),
        (372.2, 695, 365.2),
        (364.7, 686, 370.5),
        (356, 675.4, 373.7),
        (345, 663, 373.9),
        (336, 654, 370.7),
    ],
    [(345, 662, 377), (357.7, 673.4, 382.1), (371, 686, 383.4), (386.5, 705.2, 378.6)],
    [
        (382.4, 702, 391),
        (376.4, 695, 402),
        (369, 686.7, 411),
        (361.5, 676, 418.5),
        (353.8, 665, 422.7),
        (347.4, 654.2, 423.7),
        (342, 646.8, 422.3),
    ],
    [
        (349.7, 658, 427.4),
        (357.8, 675.5, 431.3),
        (366.5, 695.7, 430),
        (376.5, 724.4, 419.4),
    ],
    [
        (368.6, 720, 428.4),
        (359, 714, 437.4),
        (349.5, 708.1, 443.4),
        (337, 698.8, 447.2),
    ],
    [
        (352.5, 716, 444.7),
        (374.4, 733, 438.8),
        (397.6, 749, 427.7),
        (416.8, 762.5, 410.7),
        (428.5, 771.1, 392.2),
        (434, 774.8, 371.8),
        (438.4, 775, 351),
        (440.6, 771.8, 328),
        (442.9, 769.9, 304),
        (444.4, 770.8, 281),
        FACE[-1][-1],
    ],
]
# Shallow relief makes the line; the back is independent of the three cheek strokes.
SCORES = [
    (
        32,
        1,
        0.7,
        3.45,
        6.0,
        [
            (419.3, 745.9, 278),
            (416.8, 740.6, 293.4),
            (411.1, 732.5, 309),
            (404, 724.5, 321),
            (395.3, 716, 330.5),
        ],
    ),
    (
        None,
        3,
        0.0,
        3.12,
        5.4,
        [
            (433.9, 755.5, 282),
            (432.4, 750.4, 308),
            (432.5, 743.8, 328),
            (426.6, 736.2, 345),
            (417.1, 727.7, 359.6),
            (403.8, 716, 371.3),
        ],
    ),
    (
        None,
        5,
        0.0,
        2.35,
        4.7,
        [
            (432, 766.5, 339),
            (426.8, 763.1, 361),
            (421.4, 757.8, 380.1),
            (411.7, 747.6, 396.2),
            (395.5, 735.8, 409.3),
        ],
    ),
]


def lock(sign=1):
    def world(p):
        return (
            (np.asarray(p) - [273, 812, 200]) * [0.77 * sign, 0.77, -0.77] + ORIGIN
        ).tolist()

    strokes = [
        {
            "rail": 48,
            "start_mm": 0.3,
            "end_mm": 114.0,
            "width_mm": 5.6,
            "depth_mm": 2.65,
        },
        {
            "rail": 56,
            "start_mm": 0.6,
            "end_mm": 145.0,
            "width_mm": 7.0,
            "depth_mm": 3.0,
        },
    ]
    for rail, stop, start, depth, width, p in SCORES:
        rec = {
            "stop": stop,
            "start_mm": start,
            "depth_mm": depth,
            "width_mm": width,
            "path_mm": world(p),
        }
        if rail is not None:
            rec["rail"] = rail
        strokes.append(rec)
    from scipy.interpolate import CubicSpline

    profile = CubicSpline(
        [0, 0.25, 0.5, 0.75, 0.875, 1], FACE, axis=1, bc_type="natural"
    )(np.linspace(0, 1, 9))
    return {
        "kind": "hair_wall",
        "id": "Cheek." + ("L" if sign == 1 else "R"),
        "color": "#a59fb0",
        "steps": 168,
        "columns": 64,
        "relief": {
            "face_mm": world(profile),
            "back_mm": (np.asarray(BACK) * [0.77 * sign, 0.77, 0.77]).tolist(),
            "rim_mm": [world(segment) for segment in RIM],
            "strokes": strokes,
            "pitch_mm": 0.82,
        },
    }


AQUA = "#a2d7d6"
# Frame rectangles on the two unmodified reference sheets. The old and new
# solids use the same orthographic cameras and the same inspection material.
FOCUS = {"S": (616, 272, 195, 196), "T": (197, 206, 874, 500)}


def crop_camera(k, rect, w):
    x, y, a, b = rect
    angle, cx, cy, pitch = FRAMES[k]
    center = ORIGIN + np.array(
        [x + (a - 1) * 0.5 - cx, cy - y - (b - 1) * 0.5, 0]
    ) * pitch @ basis(angle)
    return {
        "view": angle,
        "center_mm": center.tolist(),
        "width_mm": a * pitch,
        "size": [w, round(w * b / a)],
    }


def reference(k, rect, size):
    x, y, a, b = rect
    with original(k) as ref:
        return ref.crop((x, y, x + a, y + b)).resize(size, Image.Resampling.LANCZOS)


def plate(r, model, k, rect, w, bg="#fafafa", lines=False):
    from dataclasses import replace

    solids = {name: replace(p, color="#aba7b6") for name, p in model.items()}
    cam = Camera(crop_camera(k, rect, w * 2), solids)
    surf = r.surface(solids, cam)
    matte = Image.fromarray((surf.labels != 0).astype("uint8") * 255)
    im = r.image(solids, cam, "studio").convert("RGB")
    page = Image.new("RGB", cam.size, bg)
    page.paste(im, mask=matte)
    h = round(w * rect[3] / rect[2])
    result = page.resize((w, h), Image.Resampling.LANCZOS)
    if not lines:
        return result
    ink = (
        surf.lines()
        .convert("L")
        .filter(ImageFilter.MinFilter(3))
        .resize((w, h), Image.Resampling.LANCZOS)
    )
    return result, ink


def changes(r, old, new, w=488):
    gap, pad, top, left = 12, 21, 93, 102
    rects = list(FOCUS.values())
    heights = [round(w * b / a) for _, _, a, b in rects]
    W = left + w * 3 + 2 * gap + pad
    page = Image.new("RGB", (W, top + sum(heights) + gap + pad), PAPER)
    d = ImageDraw.Draw(page)
    for j, title in enumerate(["原始线稿", "上一版", "本版"]):
        d.text(
            (left + (w + gap) * j + w // 2, top - 31),
            title,
            font=label(26),
            fill=CHARCOAL,
            anchor="mm",
        )
    d.text(
        (left, 20), "夜希    /    脸侧发束", font=label(23), fill=CHARCOAL, anchor="lm"
    )
    d.rounded_rectangle((W - 166, 13, W - 151, 28), 3, fill=AQUA)
    d.text(
        (W - pad, 20), "青绿色为背景", font=label(21, False), anchor="rm", fill=CHARCOAL
    )
    y = top
    for h, (k, rect), title in zip(heights, FOCUS.items(), ["侧面", "俯视"]):
        d.text(
            (left // 2, y + h // 2), title, font=label(25), fill=CHARCOAL, anchor="mm"
        )
        for j, panel in enumerate(
            [
                reference(k, rect, (w, h)),
                plate(r, old, k, rect, w, AQUA),
                plate(r, new, k, rect, w, AQUA),
            ]
        ):
            page.paste(panel, (left + (w + gap) * j, y))
        y += h + gap
    return page


def review(r, model, w=475):
    gap, pad, top, left = 10, 18, 88, 88
    H = top + 4 * w + 3 * gap + pad
    W = left + 4 * w + 3 * gap + pad
    page = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(page)
    d.text(
        (left, 22),
        "夜希    /    中缝与脸侧发束",
        font=label(24),
        fill=CHARCOAL,
        anchor="lm",
    )
    d.text(
        (W - pad, 22), "紫线为模型投影", font=label(21, False), fill=PURPLE, anchor="rm"
    )
    for j, title in enumerate(["原始线稿", "三维发面", "三维轮廓", "叠图"]):
        d.text(
            (left + (w + gap) * j + w // 2, top - 28),
            title,
            font=label(24),
            fill=CHARCOAL,
            anchor="mm",
        )
    for i, (k, title) in enumerate(zip("FSQT", ("正面", "侧面", "斜前", "俯视"))):
        x0, y0, a = WINDOW[k]
        rect = (x0, y0, a, a)
        ref = reference(k, rect, (w, w))
        y = top + i * (w + gap)
        d.text(
            (left // 2, y + w // 2), title, font=label(23), fill=CHARCOAL, anchor="mm"
        )
        shaded, ink = plate(r, model, k, rect, w, lines=True)
        overlap = Image.blend(ref, Image.new("RGB", ref.size, "white"), 0.52)
        overlap.paste(PURPLE, (0, 0, w, w), ink.point(lambda x: 255 - x))
        for j, panel in enumerate([ref, shaded, ink, overlap]):
            page.paste(panel, (left + (w + gap) * j, y))
    return page


def crown(r, hair, scene, w=474):
    """Show what projects below the part from above. Keep the true scalp and
    depth test, with the same split by world height in every view."""
    from dataclasses import replace

    parts = {
        name: replace(scene[name], color="#d5cbbe")
        for name in ("NX_Face", "NX_Eyes", "NX_Lids", "NX_Mouth")
    }
    for name, p in hair.items():
        station = p.origin["recipe"]["relief"]["face_mm"][-1][0][2]
        low = p.v[p.f, 2].mean(1) < station
        for masks, suffix, tint in (
            (~low, "crown", "#729da4"),
            (low, "ends", "#df9869"),
        ):
            key = name + "." + suffix
            parts[key] = replace(
                p, name=key, f=p.f[masks], color=tint, shading=p.normals
            )
    gap, margin, top = 10, 17, 95
    width = w * 3 + 2 * gap + 2 * margin
    sheet = Image.new("RGB", (width, top + w + margin), PAPER)
    pen = ImageDraw.Draw(sheet)
    pen.text(
        (margin, 24),
        "夜希    /    发根与发尾的位置",
        font=label(24),
        fill=CHARCOAL,
        anchor="lm",
    )
    for x, color, name in (
        (width - 414, "#729da4", "上段发面"),
        (width - 248, "#df9869", "发尾"),
        (width - 114, "#d5cbbe", "头模"),
    ):
        pen.rounded_rectangle((x, 15, x + 17, 32), 3, fill=color)
        pen.text((x + 25, 24), name, font=label(20, False), fill=CHARCOAL, anchor="lm")
    for i, (title, angle, center) in enumerate(
        (
            ("正上方 90°", "top", [0, -32, 1540]),
            ("斜上方 55°", {"yaw_deg": 0, "elevation_deg": 55}, [0, -45, 1566]),
            ("侧面", "side", [0, -25, 1554]),
        )
    ):
        x = margin + i * (w + gap)
        pen.text(
            (x + w // 2, top - 28), title, font=label(23), fill=CHARCOAL, anchor="mm"
        )
        cam = Camera(
            {"view": angle, "size": [w, w], "width_mm": 360, "center_mm": center}, parts
        )
        sheet.paste(r.image(parts, cam, "studio"), (x, top))
    return sheet


def previous():
    if (PRIOR / "Nyxie.f3d").is_file():
        with Session(PRIOR / "Nyxie.f3d") as session:
            scene = session.project.scene(0)
            return {k: scene[k] for k in ("Cheek.L", "Cheek.R")}
    from form3d.sources import build

    return build([old_lock(1), old_lock(-1)])


def deliver(out):
    from igl.copyleft.cgal import intersect_other

    from form3d import rig
    from form3d.character import infer
    from form3d.delivery import decode
    from form3d.playcheck import verify

    with Session(out / "Nyxie.f3d") as session:
        scene = session.project.scene(0)
        hair = {k: scene[k] for k in ("Cheek.L", "Cheek.R")}
        head = scene["NX_Face"]
        for p in hair.values():
            info = inspect(p, intersections=True)
            if not info["closed_single"] or info["self_intersections"]:
                raise ValueError(f"{p.name} 需要保持一块闭合发面且无自相交")
            contacts = intersect_other(
                p.v, p.f.astype(np.int64), head.v, head.f.astype(np.int64), True, False
            )[0]
            if not len(contacts):
                raise ValueError("发根尚未落到头皮上")
            pts = p.v[p.f[contacts[:, 0]]]
            print(info, "head contact z", pts[..., 2].min(), pts[..., 2].max())
            if pts[..., 2].min() < ORIGIN[2]:
                raise ValueError("脸侧发生穿插")
        standalone = infer(hair)
        raw = rig.model(hair, standalone, rev=0)
        state = verify(decode(raw), hair, hair, standalone, {}, 0)
        r = Renderer()
        try:
            changes(r, previous(), hair).save(out / "Changes.png")
            review(r, hair).save(out / "Review.png")
            crown(r, hair, scene).save(out / "Crown.png")
        finally:
            r.close()
        rig.output(out / "Nyxie-CheekRelief.glb", raw)
        print({"out": str(out.resolve()), "glb": state["state"]})


def make(out):
    host = dict(HEAD, meshes=["NX_Face", "NX_Eyes", "NX_Lids", "NX_Mouth"])
    locks = [lock(), lock(-1)]
    roles = {"Hair": {"parts": [p["id"] for p in locks], "region": "hair"}}
    out.mkdir(parents=True, exist_ok=False)
    with Session(out / "Nyxie.f3d") as s:
        s.execute(
            {
                "op": "create",
                "sources": [host, *locks],
                "design": {"roles": roles, "references": reference_views()},
            }
        )
    deliver(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="从中缝到回勾，重建夜希左右两侧的连续发面"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    make(parser.parse_args().out)
