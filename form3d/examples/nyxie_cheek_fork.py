"""Nyxie. One connected temple lock on each side, with successive forks.

Station coordinates are (front x, profile x, down) in the drawing frame;
the final number is the depth in mm. Only the common root starts at the part.
"""

from pathlib import Path
import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from form3d.examples.nyxie_cheek import (
    HEAD,
    ORIGIN,
    TMP,
    ink_path,
    original,
    curve,
    DRAWING,
    FAR_Q,
)
from form3d.geometry import basis
from form3d.session import Session
from form3d.view import Camera, Renderer
from form3d.hair.rebuild import inspect

OUT = TMP.parents[1] / "midnight-cat/Form3D-CheekFork"
FRAMES = {
    "F": (0, 273, 200, 0.77),
    "S": (90, 812, 193.5, 0.77),
    "Q": (25, 455, 698, 0.755),
    "T": ("top", 634, 317, 0.379),
}
WINDOW = {
    "F": (37, 1, 472),
    "S": (520, 1, 472),
    "Q": (162, 512, 472),
    "T": (193, 103, 882),
}

# The middle column is a ridge in the same sheet, not a second root.
BODY = [
    (273, 665.5, 89, 273, 674, 73, 273, 683, 65.0, 1.25),
    (282, 669.8, 85, 284, 681, 67.6, 287, 692, 60, 4.5),
    (295, 674.5, 84.5, 301, 689, 65.8, 311, 701, 58.3, 6.8),
    (308, 676.6, 90.7, 321, 694.8, 69.6, 337, 712.1, 63.2, 9),
    (325, 679.4, 109, 343, 702.3, 79.5, 365, 725.1, 77.5, 11.6),
    (343, 686.3, 132.7, 365, 714, 97, 389, 737.2, 102, 13.4),
    (359, 694, 158, 384, 727, 120, 405.2, 750, 133, 14),
    (372, 699.3, 182, 399, 738.5, 148, 416, 761, 165, 14.5),
    (382.7, 703, 205, 409, 746.0, 181, 424, 768, 198, 13),
    (389, 705.5, 233, 416, 750, 220, 431.4, 772, 228, 11.6),
    (390.4, 706.3, 258, 419.5, 749, 258, 436.5, 775, 258, 10.2),
    (388.8, 705.2, 280, 417.8, 745.2, 280, 440.6, 776, 279, 9.6),
    (384.5, 701.3, 302, 413.8, 738.1, 300, 443.6, 776.9, 297, 8.4),
    (380.9, 697, 313, 407.3, 728.5, 315, 443.3, 777.5, 312, 7.0),
]
FIRST = [
    (376.3, 691, 324.5, 401.8, 721.8, 323, 5.8),
    (370.5, 684.7, 333, 393.3, 710.7, 332, 5.0),
    (363, 676, 339.5, 379.6, 695, 341.4, 3.5),
    (355, 667.5, 342.4, 365, 679.5, 346, 2.2),
    (349, 663, 342.6, 353, 667.3, 346, 1.25),
    (343, 660, 341.5, 343, 660, 341.5, 0),
]
REST = [
    (402.8, 724.8, 324, 429, 750.3, 324, 442.8, 778.3, 324, 6.1),
    (391.3, 716.6, 334, 427.1, 744.1, 334, 441.8, 779.2, 334, 6.1),
    (384, 710.4, 345, 424.7, 737, 345, 440.4, 779.5, 345, 6.2),
]
SECOND = [
    (379.4, 704.7, 354, 419.8, 731, 354, 5.7),
    (372.1, 696.8, 364.3, 408, 718, 368, 4.9),
    (364.8, 686, 370.4, 392.3, 703, 378.5, 4.0),
    (356, 675.1, 373.6, 372, 683, 383, 3.0),
    (345, 663, 373.8, 351.5, 665.5, 380.7, 1.9),
    (336, 654, 370.4, 336, 654, 370.4, 0),
]
LOWER = [
    (420.1, 734.6, 356, 434.8, 767, 356, 439.5, 778.8, 356, 6.1),
    (405, 723, 367, 429.6, 763.7, 367, 437.8, 775.5, 367, 6.5),
    (391.1, 712.2, 378, 422.5, 758, 378, 434, 772.3, 378, 6.3),
]
THIRD = [
    (383, 704, 389.5, 415.8, 751.9, 390, 5.65),
    (378.3, 698.1, 400, 407.4, 743.3, 401.5, 5.25),
    (371, 690.2, 409.8, 397, 731.8, 412.8, 4.7),
    (361.8, 680, 418, 383.8, 714, 423.7, 3.7),
    (354.4, 667, 422.9, 369, 692, 430.3, 2.8),
    (347.6, 654.2, 423.9, 354.9, 666, 430.6, 1.7),
    (340.5, 646.8, 422.1, 340.5, 646.8, 422.1, 0),
]
FOURTH = [
    (413.6, 756.4, 389, 429, 767.2, 389, 4.8),
    (401.6, 747.1, 402, 422, 759, 402, 4.0),
    (386.6, 736.4, 415, 410.8, 748.1, 416, 3.4),
    (371.7, 724.5, 428, 395.2, 736, 429, 2.75),
    (356.1, 711.8, 439.1, 375, 720, 440.2, 2.0),
    (346.7, 703.1, 443.6, 356.5, 705.3, 445.8, 1.1),
    (337, 698.9, 445, 337, 698.9, 445, 0),
]


def segments(sign):
    def strip(stations, steps, *children, cut=0.5):
        q = np.asarray(stations)
        p = q[:, :-1].reshape(len(q), -1, 3).transpose(1, 0, 2)
        v = (p - [273, 812, 200]) * [0.77 * sign, 0.77, -0.77] + ORIGIN
        node = dict(guides_mm=v.tolist(), depth_mm=q[:, -1].tolist(), steps=steps)
        if children:
            node.update(forks=list(children), split_u=cut)
        return node

    last = strip(LOWER, 20, strip(THIRD, 42), strip(FOURTH, 36), cut=0.747)
    rest = strip(REST, 26, strip(SECOND, 48), last, cut=0.567)
    return strip(BODY, 96, strip(FIRST, 48), rest, cut=0.638)


# The inside turns behind the front edge and lands on the scalp. The two
# halves meet on the central parting plane, with no free-standing root pieces.
SEAT = [
    [0, 27, -45.0],
    [-2, 24.8, -46.3],
    [-6, 23.1, -45.2],
    [-10, 21, -43.1],
    [-14, 17.4, -38.2],
    [-16, 12, -29.9],
    [-16, 8.7, -20.45],
    [-11, 5, -10],
    [-4, 1, -2],
] + [[0, 0, 0]] * 5


def lock(sign=1):
    return dict(
        kind="hair_wall",
        id="Cheek." + ("L" if sign == 1 else "R"),
        columns=8,
        color="#9b9baa",
        fair_mm=5.0,
        groove=0.41,
        root_fill=dict(
            offset_mm=(np.array(SEAT) * [sign, 1, 1]).tolist(),
            part_normal=[1, 0, 0],
            fold_axis=[0, 1, 0.245],
        ),
        **segments(sign),
    )


def camera(k, dim):
    angle, cx, cy, pitch = FRAMES[k]
    x, y, w = WINDOW[k]
    center = ORIGIN + np.array(
        [x + (w - 1) * 0.5 - cx, cy - y - (w - 1) * 0.5, 0]
    ) * pitch @ basis(angle)
    return dict(
        view=angle, center_mm=center.tolist(), width_mm=w * pitch, size=[dim, dim]
    )


def raw(k, w):
    x, y, a = WINDOW[k]
    with original(k) as im:
        return im.crop((x, y, x + a, y + a)).resize((w, w), Image.Resampling.LANCZOS)


def contour(r, model, k, w):
    cam = Camera(camera(k, w * 2), model)
    surf = r.surface(model, cam)
    width = 7 if w >= 1200 else 3
    return (
        surf.lines()
        .convert("L")
        .filter(ImageFilter.MinFilter(width))
        .resize((w, w), Image.Resampling.LANCZOS)
    )


def overlay(k, ink):
    w = ink.width
    ref = Image.blend(raw(k, w), Image.new("RGB", ink.size, "white"), 0.45)
    ref.paste(PURPLE, (0, 0, w, w), ink.point(lambda a: 255 - a))
    return ref


# The first hook has a long line travelling up the face. It is a ridge inside
# one silhouette. Subsequent lips stop at the notch that actually reveals them.
# Do not extrapolate any of the latter to the crown.
TRACES = {
    "S": [
        DRAWING["S"][0],
        [
            (677, 60),
            (688, 60),
            (701, 63),
            (715.5, 74),
            (730, 92),
            (744, 116),
            (753, 138),
            (761, 159),
            (766, 186),
            (771, 215),
            (774, 247),
            (776, 275),
            (777, 302),
            (778, 325),
            (777.5, 341),
            (774, 360),
            (766.5, 378),
            (755, 398),
            (742, 414),
            (728, 427),
            (713.5, 436),
            (701, 441),
        ],
        DRAWING["S"][1],
        [
            (712, 325),
            (708.3, 335),
            (703, 347),
            (696, 357.5),
            (686, 365),
            (674, 369),
            (665, 369.5),
            (659, 368),
            (654, 364.5),
        ],
        [
            (654, 364.5),
            (662, 372),
            (675, 376.8),
            (686, 377.5),
            (704, 372),
            (714, 365.5),
            (726, 353.5),
            (735, 340.5),
            (743, 326),
            (749, 306),
        ],
        [
            (705.3, 371.3),
            (702, 385),
            (695.5, 397),
            (686, 408.5),
            (676, 415.5),
            (664, 419.2),
            (654, 419.4),
            (646.5, 416),
        ],
        [
            (646.5, 416),
            (655, 422),
            (667, 425.5),
            (680, 426),
            (696.5, 423.5),
            (715, 416.5),
            (733, 403),
            (746, 389),
            (757, 375),
            (767, 354),
            (772, 335),
        ],
        [(724.5, 410), (720, 422), (714, 432), (707.5, 438), (701, 441)],
    ],
    "F": [
        DRAWING["F"][0],
        [
            (273, 61),
            (281, 54),
            (295, 48),
            (310, 47),
            (330, 50),
            (348, 56),
            (368, 71),
            (383, 94),
            (402, 126),
            (416, 162),
            (425.2, 192),
            (432, 231),
            (438.6, 262),
            (443, 290),
            (443.5, 310),
            (440, 337),
            (436, 356),
            (434, 380),
            (429, 397),
            (418, 416),
            (403, 430),
            (385, 439),
            (364, 444.5),
            (349, 447),
            (336, 446),
        ],
        DRAWING["F"][1],
        DRAWING["F"][2],
        [
            (336, 370),
            (347, 378.8),
            (360, 382),
            (375, 382.3),
            (393, 378),
            (409, 369.5),
            (423.5, 355),
            (431, 340),
            (435.5, 324),
            (435, 303),
            (433, 284),
        ],
        [
            (386.7, 380.1),
            (383, 394),
            (377, 403),
            (369.5, 411),
            (361.5, 418),
            (351.5, 423),
        ],
        [
            (351.5, 423),
            (362, 426.5),
            (375.5, 424),
            (392, 412),
            (404.8, 397),
            (413.5, 379),
            (416, 362),
        ],
        [(371, 426), (361.5, 436), (350, 442.5), (342, 445), (336, 446)],
    ],
    "Q": [
        DRAWING["Q"][0],
        [
            (397, 566),
            (411, 558),
            (429, 556.5),
            (445, 559),
            (460, 565),
            (475, 573.5),
            (490, 586),
            (505, 602),
            (521, 624),
            (534, 647),
            (542, 682),
            (549.6, 721),
            (555.7, 749),
            (561.5, 785),
            (564, 811),
            (562, 831),
            (557, 854),
            (550.9, 876),
            (541, 895),
            (530.4, 916),
            (515.5, 935),
            (499, 948),
            (481, 955.5),
            (468, 955),
        ],
        DRAWING["Q"][1],
        DRAWING["Q"][2],
        [
            (448, 872.5),
            (454, 878),
            (463, 882),
            (477, 884),
            (494.5, 880),
            (510, 870),
            (520.5, 860),
            (530, 845),
            (538, 825),
            (542, 804),
        ],
        [
            (499.7, 877.3),
            (495, 892),
            (487.5, 906),
            (477, 916.5),
            (465, 922.7),
            (454, 923.4),
            (447, 922),
            (443, 919),
        ],
        [
            (443, 919),
            (451, 925.3),
            (463, 929),
            (476, 930),
            (495, 925),
            (509.5, 919),
            (526, 905),
            (539, 889),
            (550, 869),
            (557, 852),
        ],
        [
            (510.1, 919),
            (504.4, 931),
            (496, 942),
            (485.4, 950.3),
            (476, 954),
            (468, 955),
        ],
    ],
    # The top ink only fixes how the common root opens away from the part.
    "T": [DRAWING["T"][0], DRAWING["T"][3], DRAWING["T"][1]],
}
OBLIQUE = [
    FAR_Q[0],
    [
        (396, 567),
        (376, 557),
        (349, 567),
        (320, 598),
        (301, 631),
        (282, 660),
        (268.9, 706),
        (264.4, 741),
        (262, 790),
        (266, 820),
        (275, 853),
        (287.7, 891),
        (304, 918),
        (322, 938),
        (342, 953),
        (365, 960),
    ],
    FAR_Q[1],
    [
        (317.4, 840.3),
        (320, 852.6),
        (324.5, 865),
        (330.1, 870.9),
        (336, 872.1),
        (340, 869),
    ],
    [
        (340, 869),
        (330, 878),
        (317, 881),
        (299, 877),
        (283, 865),
        (272, 843),
        (267, 819),
    ],
    [(315, 881), (321, 897), (330, 911), (340, 922), (351, 928)],
    [
        (351, 928),
        (335, 930),
        (316, 924),
        (301, 914),
        (290, 902),
        (284, 890),
        (281, 873.1),
    ],
    [(326, 929), (339, 946), (353, 956), (365, 960)],
]
TEAL = (0, 107, 109)
PALE = (55, 135, 143)
PURPLE = (119, 44, 152)
CHARCOAL = (39, 41, 53)
PAPER = (241, 244, 246)


def tracing(k, w, over=False):
    x, y, a = WINDOW[k]
    s = w * 3
    pic = Image.new("RGB", (s, s), "white")
    if over:
        pic = Image.blend(raw(k, s), pic, 0.62)
    pen = ImageDraw.Draw(pic)
    for group in [TRACES[k], OBLIQUE] if k == "Q" else [TRACES[k]]:
        for n, points in enumerate(group):
            line = curve(points, 401)
            halves = [line]
            if k in "FT":
                halves.append(line * [-1, 1] + [FRAMES[k][1] * 2, 0])
            for segment in halves:
                xy = (segment - [x - 0.5, y - 0.5]) * s / a
                pen.line(
                    [tuple(pt) for pt in xy],
                    fill=PALE if n == 2 else TEAL,
                    width=round(s / (372 if n == 2 else 253)),
                    joint="curve",
                )
    return pic.resize((w, w), Image.Resampling.LANCZOS)


def topology_view(r, model, k, ink):
    """Tint the terminal faces in the actual mesh. No separating geometry."""
    from dataclasses import replace
    from form3d.hair.workbench import unpack
    from form3d.registration import project

    w = ink.width
    cam = Camera(camera(k, w), model)
    groups = {}
    for name, p in model.items():
        flags = unpack(p, "terminal", "u1")
        ends = (flags[p.f] == 2).any(axis=1)
        groups[name + ".shaft"] = replace(p, f=p.f[~ends])
        groups[name + ".tips"] = replace(p, f=p.f[ends])
    layer = r.surface(groups, cam)
    frame = Image.new("RGB", (w, w), "white")
    for key, color in [(".shaft", "#abcdca"), (".tips", "#fac59b")]:
        mask = Image.fromarray(
            layer.mask([key0 for key0 in groups if key0.endswith(key)])
        )
        frame.paste(color, (0, 0, w, w), mask)
    frame.paste(CHARCOAL, (0, 0, w, w), ink.point(lambda a: 255 - a))
    p = model["Cheek.L"]
    d = ImageDraw.Draw(frame)
    for x, y in project(cam, p.v[p.origin["fork_vertices"]]):
        for radius, col in ((w * 0.0085, "white"), (w * 0.0059, "#ba422e")):
            d.ellipse((x - radius, y - radius, x + radius, y + radius), fill=col)
    return frame


def label(size=25, bold=True):
    return ImageFont.truetype("msyhbd.ttc" if bold else "msyh.ttc", size)


def side_sheet(r, model):
    factor = 3
    w = WINDOW["S"][2] * factor
    # Coordinates refer to the uncut side drawing. Show all four points,
    # including the two that fell under the lower edge of the old crop.
    box = tuple(factor * i for i in [76, 26, 316, 462])
    pw, ph = 420, 763
    pad, gap = 24, 10
    head = 132
    width = pw * 4 + gap * 3 + pad * 2
    sheet = Image.new("RGB", (width, head + ph + pad), PAPER)
    d = ImageDraw.Draw(sheet)
    d.text(
        (pad, 43), "夜希    /    侧面发束", font=label(36), fill=CHARCOAL, anchor="lm"
    )
    for x, c, title in [
        (990, "#81b9b6", "共用发面"),
        (1208, "#efaf81", "分开的发尾"),
        (1465, "#ba422e", "分叉位置"),
    ]:
        d.ellipse((x, 35, x + 18, 53), fill=c)
        d.text((x + 33, 43), title, font=label(22, False), fill=CHARCOAL, anchor="lm")
    line = contour(r, model, "S", w)
    panels = [
        raw("S", w),
        tracing("S", w, True),
        topology_view(r, model, "S", line),
        overlay("S", line),
    ]
    for i, (title, panel) in enumerate(
        zip(["原始线稿", "重新描线", "三维网格分叉", "三维轮廓叠原稿"], panels)
    ):
        x = pad + i * (pw + gap)
        d.text(
            (x + pw // 2, head - 33), title, font=label(25), fill=CHARCOAL, anchor="mm"
        )
        sheet.paste(
            panel.crop(box).resize((pw, ph), Image.Resampling.LANCZOS), (x, head)
        )
    return sheet


def review_sheet(r, model, w=518):
    pad, gap, left, top = 20, 10, 93, 120
    cut = (round(0.275 * w), round(0.728 * w))
    height = top + 3 * (w + gap) + cut[1] - cut[0] + pad
    width = left + 4 * w + 3 * gap + pad
    sheet = Image.new("RGB", (width, height), PAPER)
    d = ImageDraw.Draw(sheet)
    d.text(
        (left, 38),
        "夜希    /    中缝与脸侧发束",
        font=label(34),
        anchor="lm",
        fill=CHARCOAL,
    )
    d.text(
        (width - pad, 38),
        "左右各一束，每束四个发尖。俯视图只描了发根。",
        font=label(23, False),
        anchor="rm",
        fill=CHARCOAL,
    )
    for i, title in enumerate(
        ["原始线稿", "二维描线", "三维黑白轮廓", "三维轮廓叠原稿"]
    ):
        d.text(
            (left + i * (w + gap) + w // 2, top - 31),
            title,
            font=label(26),
            anchor="mm",
            fill=CHARCOAL,
        )
    for i, (k, name) in enumerate(zip("FSQT", ("正面", "侧面", "斜前", "俯视"))):
        y = top + i * (w + gap)
        h = cut[1] - cut[0] if k == "T" else w
        d.text(
            (left // 2, y + h // 2), name, font=label(26), anchor="mm", fill=CHARCOAL
        )
        ink = contour(r, model, k, w)
        panels = [raw(k, w), tracing(k, w), ink, overlay(k, ink)]
        for j, im in enumerate(panels):
            if k == "T":
                im = im.crop((0, cut[0], w, cut[1]))
            sheet.paste(im, (left + j * (w + gap), y))
    return sheet


def reference_views():
    return {
        k: dict(
            image=str(ink_path(k)),
            crop=[x, y, x + a, y + a],
            role="Hair",
            layer="isolated",
            extract="ink",
            usage="holdout" if k == "Q" else "fit",
            camera=camera(k, a),
        )
        for k, (x, y, a) in WINDOW.items()
    }


def deliver(out):
    from form3d import rig
    from form3d.character import infer
    from form3d.delivery import decode
    from form3d.playcheck import verify

    with Session(out / "Nyxie.f3d") as session:
        scene = session.project.scene(0)
        hair = {k: scene[k] for k in ("Cheek.L", "Cheek.R")}
        for p in hair.values():
            info = inspect(p, intersections=True)
            print(info)
            if not info["closed_single"] or (
                info["shaft_islands"],
                info["tip_islands"],
                info["self_intersections"],
            ) != (1, 4, 0):
                raise ValueError(f"{p.name} 应为一个连续发根和四个发尖，且无自相交。")
        standalone = infer(hair)
        raw = rig.model(hair, standalone, rev=0)
        state = verify(decode(raw), hair, hair, standalone, {}, 0)
        r = Renderer()
        try:
            side_sheet(r, hair).save(out / "Side.png")
            review_sheet(r, hair).save(out / "Review.png")
        finally:
            r.close()
        rig.output(out / "Nyxie-CheekFork.glb", raw)
        print(dict(out=str(out.resolve()), glb=state["state"]))


def make(out):
    host = dict(HEAD, meshes=["NX_Face", "NX_Eyes", "NX_Lids", "NX_Mouth"])
    locks = [lock(1), lock(-1)]
    design = dict(
        roles=dict(Hair=dict(parts=[row["id"] for row in locks], region="hair")),
        references=reference_views(),
    )
    out.mkdir(parents=True, exist_ok=False)
    with Session(out / "Nyxie.f3d") as s:
        s.execute(dict(op="create", sources=[host, *locks], design=design))
    deliver(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="夜希中缝与脸侧发束，每侧一束逐次分叉")
    parser.add_argument("--out", type=Path, default=OUT)
    make(parser.parse_args().out)
