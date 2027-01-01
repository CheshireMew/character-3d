"""Nyxie's sketch-led bob. Coordinates are millimetres, relative to the upper forehead."""

import argparse
from pathlib import Path

import numpy as np

from form3d.examples.nyxie_wall import HEAD, tuft
from form3d.hair.illustrated import Ink, compile_walls

ORIGIN = np.array([0.0, 0.0, 1580.0])
ROOTS = {"fore": [0, -70, 102], "rear": [0, 46, 114]}
FLOW = dict(
    root_weights=dict(
        BFrame=1.12, BCheek=1.24, BSide=1.35, CWing=0.85, CArc=1.07, CWave=1.45, CVeil=1.05, CBack=1.24
    ),
    side_arch=[[0, 10, 0.21], [0.25, 18, 0.27], [0.55, 25, 0.32], [1, 32, 0.38]],
    rear_spread=5.0,
)


def references():
    folder = Path("artifacts/.temp/form3d")
    sheet = str((folder / "nyxie-parting-ref.png").resolve())
    top = str((folder / "nyxie-top-ref.png").resolve())
    out = {}
    for key, angle, x, y, n, cx, cy, mm in [
        ("F", 0, 12, 0, 512, 272, 200, 0.77),
        ("S", 90, 521, 0, 503, 766, 200, 0.77),
        ("B", 180, 1025, 0, 511, 1268, 200, 0.77),
        ("T", "top", 0, 0, 1254, 630, 602, 0.379),
        ("Q", 24, 210, 512, 512, 467, 710, 0.804),
        ("H", 141, 799, 512, 512, 1054, 710, 0.812),
    ]:
        from form3d.geometry import basis

        center = ORIGIN + np.array([x + n / 2 - cx, cy - y - n / 2, 0.0]) * mm @ basis(angle)
        out[key] = dict(
            image=top if key == "T" else sheet,
            crop=[x, y, x + n, y + n],
            role="Hair",
            usage="holdout" if key in "QH" else "fit",
            extract="outline",
            layer="visible" if key in "FQ" else "isolated",
            camera=dict(view=angle, center_mm=center.tolist(), width_mm=n * mm, size=[n, n]),
        )
    return out


def strand(region, yaw, *path, **kw):
    return dict(region=region, yaw=yaw, path=path, **kw)


# Control stations give XYZ, full width and thickness; marked pairs are the
# left/right pencil strokes in the original sheet. Mirror only after fitting.
DESIGN = {
    "AFringe": strand(
        "fore",
        8,
        (7, -99, 90, 21, 13),
        (13, -130, 68, 34, 19),
        (15, -152, 30, 40, 20),
        (13, -161, -7, 43, 16),
        (6, -159, -37, 39, 13),
        (-4, -153, -62, 23, 8),
        (-13, -144, -77, 13, 5),
        (-18, -145, -84, 5, 2),
        normal=[0, -1, 0],
        cross=-7,
        split=0.81,
        marks={-1: {"F": [248, 309], "S": [581, 295]}},
    ),
    "ABang": strand(
        "fore",
        25,
        (17, -98, 86, 25, 12),
        (31, -127, 58, 38, 18),
        (39, -145, 20, 39, 19),
        (40, -149, -18, 38, 17),
        (34, -143, -50, 26, 12),
        (28, -134, -68, 13, 7),
        (24, -129, -78, 4, 2),
        normal=[0.26, -1, 0],
        marks={3: {"F": [299, 178, 328, 178]}, -1: {"F": [296, 300], "S": [603, 300]}},
    ),
    "ATemple": strand(
        "fore",
        43,
        (22, -99, 88, 34, 14),
        (43, -121, 57, 48, 18),
        (55, -132, 18, 51, 19),
        (61, -132, -21, 44, 14),
        (69, -127, -49, 27, 11),
        (78, -117, -68, 13, 5),
        (84, -110, -75, 4, 2),
        normal=[0.47, -0.95, 0],
        marks={-1: {"F": [387, 301], "S": [633, 301]}},
    ),
    "ASweep": strand(
        "fore",
        49,
        (22, -87, 89, 31, 13),
        (46, -98, 69, 48, 21),
        (65, -101, 36, 53, 20),
        (79, -98, 0, 48, 3.6),
        (83, -98, -33, 38, 4.2),
        (88, -101, -56, 20, 7),
        (91, -97, -70, 7, 3),
        normal=[0.68, -0.79, 0],
        split=0.79,
    ),
    "BFrame": strand(
        "seam",
        47,
        (24, -59, 101, 34, 14),
        (55, -52, 78, 47, 18),
        (78, -72, 46, 56, 21),
        (93, -85, 5, 48, 14),
        (100, -91, -40, 42, 11),
        (98, -88, -75, 37, 11),
        (88, -100, -98, 23, 8),
        (73, -108, -110, 14, 6),
        (54, -114, -112, 6, 3),
        normal=[0.76, -0.66, 0],
        arch=6,
        split=0.79,
        marks={-1: {"F": [344, 343], "S": [660, 335]}},
    ),
    "BCheek": strand(
        "seam",
        58,
        (27, -41, 109, 26, 15),
        (62, -38, 83, 35, 18),
        (92, -39, 46, 46, 20),
        (110, -58, 0, 59, 24),
        (117, -66, -48, 59, 23),
        (114, -62, -91, 45, 17),
        (101, -75, -118, 34, 14),
        (80, -97, -136, 19, 10),
        (62, -110, -138, 12, 6),
        (52, -117, -131, 5, 3),
        normal=[0.8, -0.63, 0],
        arch=6,
        split=0.76,
        marks={-1: {"F": [336, 371], "S": [654, 366]}},
    ),
    "BSide": strand(
        "seam",
        68,
        (30, -28, 112, 25, 14),
        (64, -16, 95, 40, 17),
        (91, -7, 63, 52, 20),
        (111, -10, 14, 58, 24),
        (122, -21, -43, 57, 23),
        (119, -40, -105, 49, 22),
        (112, -41, -136, 41, 17),
        (101, -58, -157, 32, 14),
        (84, -76, -168, 20, 10),
        (66, -96, -166, 8, 4),
        arch=7,
        normal=[0.83, -0.57, 0],
        marks={-1: {"S": [647, 418]}},
        split=0.77,
    ),
    "CWing": strand(
        "seam",
        77,
        (32, -4, 116, 24, 13),
        (70, -3, 97, 35, 16),
        (102, -17, 61, 35, 15),
        (133, -30, 16, 33, 14),
        (153, -11, -20, 25, 13),
        (166, 32, -47, 20, 11),
        (170, 89, -65, 14, 6),
        (164, 134, -70, 6, 3),
        split=0.77,
        marks={3: {"T": [890, 575, 890, 698]}, -1: {"S": [942, 288]}},
    ),
    "CArc": strand(
        "seam",
        86,
        (34, 16, 119, 26, 14),
        (68, 20, 103, 38, 16),
        (102, 11, 72, 41, 17),
        (121, 22, 21, 51, 19),
        (139, 36, -29, 48, 17),
        (156, 45, -76, 42, 16),
        (158, 34, -121, 36, 14),
        (144, 10, -151, 22, 9),
        (118, -26, -167, 6, 3),
        normal=[1, 0.04, 0],
        split=0.8,
        marks={3: {"T": [890, 480, 890, 575]}},
    ),
    "CWave": strand(
        "seam",
        99,
        (27, 33, 119, 26, 14),
        (62, 47, 106, 42, 17),
        (96, 54, 78, 50, 20),
        (119, 72, 38, 56, 21),
        (132, 91, -13, 62, 20),
        (151, 108, -65, 54, 20),
        (151, 111, -115, 43, 18),
        (139, 87, -152, 27, 12),
        (113, 52, -177, 17, 9),
        (90, 21, -171, 6, 3),
        normal=[0.92, 0.5, 0],
        split=0.77,
        marks={3: {"T": [890, 365, 890, 482]}},
    ),
    "CVeil": strand(
        "seam",
        114,
        (29, 46, 117, 26, 15),
        (59, 72, 100, 38, 18),
        (84, 91, 65, 50, 21),
        (108, 109, 14, 55, 20),
        (120, 131, -40, 51, 20),
        (128, 147, -91, 41, 17),
        (120, 142, -138, 31, 15),
        (98, 149, -161, 24, 10),
        (68, 147, -167, 6, 3),
        split=0.8,
    ),
    "CBack": strand(
        "seam",
        128,
        (22, 53, 111, 21, 12),
        (42, 87, 94, 39, 18),
        (64, 120, 49, 59, 20),
        (83, 139, -5, 63, 21),
        (91, 154, -58, 66, 21),
        (87, 157, -96, 56, 18),
        (71, 154, -128, 36, 14),
        (52, 145, -144, 19, 7),
        (31, 142, -150, 6, 3),
        split=0.78,
        marks={-1: {"B": [1222, 394]}},
    ),
    "CCross": strand(
        "rear",
        141,
        (24, 69, 110, 22, 12),
        (53, 94, 96, 37, 16),
        (70, 122, 60, 45, 19),
        (80, 143, 11, 51, 19),
        (76, 166, -44, 49, 18),
        (56, 178, -83, 44, 17),
        (31, 180, -106, 33, 14),
        (2, 178, -121, 20, 10),
        (-21, 173, -126, 12, 6),
        (-32, 168, -124, 5, 2),
        normal=[0.14, 1, 0],
        cross=4.5,
        split=0.8,
        marks={-1: {"B": [1309, 361]}},
    ),
    "CLoop": strand(
        "rear",
        158,
        (16, 75, 112, 26, 12),
        (33, 109, 92, 45, 16),
        (45, 139, 53, 52, 21),
        (49, 159, 4, 52, 22),
        (39, 171, -49, 40, 18),
        (20, 173, -85, 27, 11),
        (-3, 169, -109, 16, 7),
        (-29, 157, -120, 5, 2),
        cross=-3.8,
        normal=[0, 1, 0],
        marks={-1: {"B": [1308, 356]}},
    ),
    "CCrown": strand(
        "rear",
        175,
        (6, 78, 109, 19, 11),
        (16, 108, 92, 34, 18),
        (21, 139, 58, 45, 22),
        (20, 158, 5, 58, 22),
        (13, 169, -48, 50, 20),
        (0, 170, -80, 34, 14),
        (-21, 152, -100, 18, 9),
        (-41, 143, -106, 6, 3),
        cross=4.5,
        normal=[0, 1, 0],
        marks={-1: {"B": [1321, 336]}},
    ),
}
# The tucked layer grows below the visible crown. Its lower envelope
# turns inward in staggered groups rather than ending on a horizontal cut.
DESIGN.update(
    {
        "DPlume": strand(
            "lining",
            0,
            (86, 23, 37, 18, 11),
            (105, 37, 0, 38, 20),
            (129, 27, -55, 49, 25),
            (147, 6, -96, 43, 21),
            (145, -18, -144, 34, 15),
            (122, -48, -172, 29, 14),
            (100, -59, -178, 15, 7),
            (82, -61, -172, 7, 4),
            normal=[1, -0.15, 0],
            split=0.76,
        ),
        "DTuck": strand(
            "lining",
            0,
            (12, 88, 41, 18, 10),
            (28, 122, -13, 40, 20),
            (48, 145, -68, 42, 15),
            (43, 159, -113, 38, 21),
            (25, 162, -142, 30, 16),
            (0, 155, -162, 24, 14),
            (-23, 133, -173, 16, 8),
            (-40, 113, -168, 7, 4),
            normal=[0, 1, 0],
            cross=8,
            split=0.74,
        ),
        "DNear": strand(
            "lining",
            0,
            (87, -47, 45, 29, 9),
            (100, -41, -1, 50, 16),
            (113, -40, -55, 58, 24),
            (104, -40, -111, 55, 25),
            (88, -40, -152, 43, 21),
            (65, -41, -171, 24, 11),
            (44, -50, -181, 13, 6),
            (34, -57, -186, 6, 3),
            normal=[0.71, -0.72, 0],
            marks={-1: {"F": [317, 441], "S": [690, 446]}},
        ),
        "DSoft": strand(
            "lining",
            0,
            (87, -10, 47, 30, 8),
            (110, -4, -17, 64, 22),
            (115, -5, -80, 68, 37),
            (117, -15, -136, 51, 24),
            (105, -22, -163, 33, 17),
            (86, -34, -178, 20, 10),
            (64, -47, -182, 6, 4),
            normal=[0.94, -0.25, 0],
            split=0.72,
            tips=[dict(share=0.56), dict(share=0.44, length=0.86, offset_mm=[6, -4, 3])],
        ),
        "DRoll": strand(
            "lining",
            0,
            (74, 19, 45, 42, 22),
            (102, 34, -18, 61, 29),
            (122, 38, -79, 72, 38),
            (126, 32, -125, 58, 30),
            (113, 12, -158, 33, 20),
            (98, -14, -175, 19, 11),
            (77, -37, -169, 6, 4),
            normal=[1, 0, 0],
            split=0.72,
        ),
        "DArc": strand(
            "lining",
            0,
            (64, 47, 40, 39, 22),
            (90, 72, -20, 78, 31),
            (111, 82, -83, 70, 36),
            (116, 74, -136, 62, 28),
            (100, 54, -166, 43, 19),
            (77, 25, -182, 25, 13),
            (53, 0, -179, 6, 4),
            normal=[1, 0.4, 0],
            split=0.72,
            tips=[dict(share=0.34, length=0.74), dict(share=0.66)],
        ),
        "DTurn": strand(
            "lining",
            0,
            (52, 61, 44, 42, 24),
            (76, 101, -20, 61, 39),
            (84, 123, -78, 71, 37),
            (90, 118, -128, 59, 26),
            (76, 92, -164, 45, 23),
            (46, 57, -177, 25, 15),
            (22, 24, -172, 8, 5),
            normal=[0.63, 0.78, 0],
        ),
        "DLoop": strand(
            "lining",
            0,
            (26, 63, 53, 51, 26),
            (42, 113, -7, 71, 38),
            (49, 139, -69, 73, 36),
            (53, 142, -128, 56, 22),
            (45, 131, -159, 41, 19),
            (26, 108, -183, 24, 13),
            (4, 72, -190, 7, 4),
            normal=[0.37, 1, 0],
            cross=4,
            split=0.73,
        ),
        "DNape": strand(
            "lining",
            0,
            (10, 84, 28, 33, 25),
            (19, 114, -24, 59, 35),
            (17, 126, -89, 58, 32),
            (16, 121, -141, 48, 26),
            (5, 116, -164, 38, 19),
            (-11, 109, -180, 27, 13),
            (-32, 108, -195, 8, 4),
            normal=[0.07, 1, 0],
            cross=6,
            split=0.72,
        ),
    }
)


def walls(refs):
    # A recessed central backing under the parting. Its inner face follows
    # the skull, bridging the small openings where several closed roots meet.
    yield dict(
        kind="hair_sweep",
        id="CBase",
        across=[1, 0, 0],
        path_mm=(
            ORIGIN
            + [
                [0, -112, 45],
                [0, -89, 67],
                [0, -59, 78],
                [0, -24, 82],
                [0, 12, 82],
                [0, 44, 71],
                [0, 69, 55],
                [0, 86, 26],
            ]
        ).tolist(),
        width_mm=[25, 65, 86, 94, 97, 87, 72, 37],
        depth_mm=[8, 16, 22, 27, 26, 23, 19, 8],
        support=dict(part="NX_Face", direction=[0, 0, 1], gap_mm=0.35, limit_mm=15),
        steps=64,
        columns=20,
        split=0.86,
    )
    for row in compile_walls(DESIGN, ROOTS, FLOW, ORIGIN, Ink(refs, ORIGIN)):
        name, side = row["id"].split(".")
        sign = 1 if side == "L" else -1
        if name in ("ATemple", "ASweep", "BFrame", "BCheek"):
            row["support"] = dict(
                part="NX_Face",
                direction=[sign * (0.35 if name == "ATemple" else 0.86), -1, 0],
                gap_mm=0.55 if name == "ASweep" else 1.1,
                limit_mm=35,
                blend_mm=22,
            )
        yield row


# Thin flyaways have their own tangents, avoiding repeated offsets of the bob.
def detail():
    paths = [
        (
            "ALace",
            [1, 0, 0],
            0.39,
            [
                (7, -100, 84, 2),
                (17, -143, 48, 4),
                (22, -164, 14, 5),
                (22, -171, -13, 7),
                (17, -170, -39, 7),
                (8, -162, -64, 7),
                (-6, -156, -81, 4),
                (-21, -150, -85, 1.4),
            ],
        ),
        (
            "CWind",
            [0, 1, 0.45],
            0.53,
            [
                (35, -39, 93, 4),
                (72, -45, 76, 7),
                (102, -54, 40, 10),
                (120, -60, 6, 13),
                (143, -65, -29, 13),
                (168, -56, -59, 11),
                (184, -42, -86, 8),
                (188, -23, -112, 6),
                (176, 4, -141, 4),
                (151, 16, -152, 1),
            ],
        ),
        (
            "CSilk",
            [0, 1, -0.17],
            0.57,
            [
                (53, 56, 87, 1),
                (91, 69, 57, 3),
                (121, 100, 1, 4),
                (147, 107, -42, 4),
                (169, 78, -86, 6),
                (179, 49, -121, 5),
                (166, 16, -145, 4),
                (140, 7, -150, 1),
            ],
        ),
        (
            "DBreeze",
            [0, 1, 0.4],
            0.55,
            [
                (94, 23, 21, 8),
                (119, 17, -34, 13),
                (142, 1, -67, 16),
                (163, -22, -100, 17),
                (171, -43, -129, 13),
                (163, -65, -157, 10),
                (138, -69, -174, 6),
                (112, -56, -172, 2),
            ],
        ),
        (
            "DLow",
            [0.7, 1, 0],
            0.5,
            [
                (98, 8, -61, 9),
                (124, -19, -99, 15),
                (139, -35, -139, 13),
                (125, -45, -174, 10),
                (100, -48, -193, 8),
                (74, -43, -197, 6),
                (53, -38, -186, 1),
            ],
        ),
        (
            "DTwine",
            [0.4, 1, 0.1],
            0.51,
            [
                (96, -17, -54, 5),
                (113, -31, -86, 10),
                (115, -46, -131, 11),
                (103, -53, -171, 9),
                (83, -52, -188, 6),
                (63, -44, -191, 4),
                (41, -42, -176, 1),
            ],
        ),
        (
            "DLooplet",
            [1, 0, 0],
            0.61,
            [
                (87, 57, -43, 8),
                (124, 76, -85, 11),
                (146, 77, -124, 12),
                (143, 69, -150, 9),
                (123, 50, -173, 7),
                (94, 24, -184, 5),
                (71, 1, -181, 1.5),
            ],
        ),
        (
            "DSway",
            [1, 0, 0],
            0.57,
            [
                (71, 94, 14, 15),
                (99, 134, -37, 20),
                (107, 147, -86, 19),
                (103, 145, -124, 15),
                (88, 121, -157, 12),
                (65, 91, -180, 8),
                (44, 66, -190, 4),
                (22, 46, -185, 2),
            ],
        ),
        (
            "DFeather",
            [1, 0, 0],
            0.56,
            [
                (18, 122, -43, 7),
                (34, 151, -90, 17),
                (46, 165, -126, 19),
                (44, 162, -154, 15),
                (29, 151, -177, 12),
                (7, 131, -188, 7),
                (-14, 109, -191, 1.7),
            ],
        ),
        (
            "DFeint",
            [1, -0.4, 0],
            0.53,
            [
                (57, 119, -45, 5),
                (79, 150, -89, 13),
                (85, 153, -128, 17),
                (76, 140, -160, 13),
                (59, 114, -183, 9),
                (37, 79, -198, 5),
                (12, 53, -197, 1),
            ],
        ),
        (
            "CTrace",
            [1, 0, 0],
            0.4,
            [
                (46, 85, 67, 3),
                (72, 133, 22, 9),
                (93, 159, -26, 5),
                (95, 169, -70, 8),
                (76, 175, -104, 7),
                (43, 171, -125, 5),
                (14, 169, -128, 1.3),
            ],
        ),
        (
            "BFillet",
            [1, 0, 0],
            0.43,
            [
                (96, -71, -45, 3),
                (100, -89, -81, 6),
                (92, -102, -110, 7),
                (78, -108, -123, 6),
                (66, -112, -126, 4),
                (56, -116, -122, 1.1),
            ],
        ),
        (
            "CSlip",
            [0.9, -0.4, 0],
            0.43,
            [
                (6, 65, 100, 2),
                (22, 105, 96, 4),
                (31, 147, 56, 6),
                (29, 168, 17, 7),
                (18, 183, -23, 7),
                (-2, 188, -59, 6),
                (-23, 187, -82, 4),
                (-43, 182, -92, 1),
            ],
        ),
    ]
    for name, axis, thickness, path in paths:
        for side, tag in [(1, "L"), (-1, "R")]:
            a = np.array(path, float)
            if name == "ALace":
                # The two fringe leaves exchange depth at the crossing. Follow
                # each exposed face until release instead of mirroring depth.
                a[:, 1] = (
                    [-100, -148, -167, -173, -172, -161, -153, -145]
                    if side > 0
                    else [-100, -148, -164, -166, -163, -164, -158, -148]
                )
            if name == "CSlip":
                a[:, 1] = (
                    [65, 105, 149, 168, 180, 186, 186, 185]
                    if side > 0
                    else [65, 105, 149, 167, 176, 188, 190, 193]
                )
            yield dict(
                kind="hair_sweep",
                id=name + "." + tag,
                path_mm=(ORIGIN + a[:, :3] * [side, 1, 1]).tolist(),
                width_mm=a[:, 3].tolist(),
                depth_mm=(thickness * a[:, 3]).tolist(),
                across=(np.array(axis) * [side, 1, 1]).tolist(),
                steps=72,
                columns=10,
                split=0.8,
            )


def palette(name):
    # Coordinates are shared by the two sides so paired locks cross the
    # highlight band together. Independent seeds break up the reflected light.
    seed = sum((i + 1) * ord(c) for i, c in enumerate(name))
    base, ends, fade = {
        "A": ("#30263f", "#513444", [1546, 1490]),
        "B": ("#302238", "#493247", [1507, 1442]),
        "C": ("#2b223f", "#252248", [1540, 1430]),
        "D": ("#1d182f", "#384b9d", [1512, 1373]),
        "F": ("#322840", "#28203b", [1756, 1670]),
    }[name[0]]
    if name.startswith(("CLoop", "CCross", "CSlip", "CBack", "CCrown")):
        ends = "#25234f"
    if name.startswith(("BSide", "CArc", "CWave", "CVeil", "CSilk", "CWind")):
        ends = "#2d397b"
    if name.startswith(("ALace", "CSlip", "CWind", "CSilk")):
        base = "#443351"
    if name.startswith(("DLow", "DTwine", "DLooplet", "DSway", "DBreeze", "DFeather")):
        ends = "#5364a1"
        fade = [1540, 1380]
    band = 1604 + 4 * np.sin(seed)
    if name.startswith(("ABang", "AFringe", "ALace")):
        band -= 12
    finish = dict(
        base=base,
        ends=ends,
        fade_mm=fade,
        seed=seed,
        shine="#c79adb",
        strength=0.74,
        band_mm=[band, 8] if name != "F01" else [1732, 12],
    )
    if name != "F01":
        finish["crown_band_mm"] = [1661 + 6 * np.sin(seed * 0.34), 10]
    return finish


def recipes(refs):
    for source in [*walls(refs), *detail(), tuft()]:
        source["finish"] = palette(source["id"])
        yield source


def review(scene, refs, out, previous=None, titles=("上一版  /  Wall", "本次  /  线稿重建"), *, focus=False):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    from form3d.view import Camera, Renderer
    from form3d.fitting.reference import load
    from form3d.geometry import basis

    r = Renderer()
    font = ImageFont.truetype("msyhbd.ttc", 32)
    small = ImageFont.truetype("msyh.ttc", 25)
    navy = "#272339"
    violet = "#554388"
    models = [(titles[0], previous)] if previous else []
    models.append((titles[1], scene))
    try:
        w, margin, gap = 540, 110, 8
        count = len(models) + 1
        paper = Image.new("RGB", (margin + count * (w + gap), 6 * (w + gap) + 142), "#f0eff5")
        d = ImageDraw.Draw(paper)
        for j, txt in enumerate(["参考线稿"] + [title for title, _ in models]):
            d.text(
                (margin + j * (w + gap) + w / 2, 43),
                txt,
                font=font,
                anchor="mm",
                fill=violet if j == count - 1 else navy,
            )
        for i, (key, label) in enumerate(zip("FQSHBT", ("正面", "前侧", "侧面", "后侧", "背面", "俯视"))):
            y = 85 + i * (w + gap)
            d.text((margin / 2, y + w / 2), label, font=font, anchor="mm", fill=navy)
            ref = refs[key]
            # Preserve registration. When a curl leaves the drawing frame, give
            # the reference and both models the same extra room on all sides.
            camera = ref["camera"]
            axes = basis(camera["view"])[:2]
            radius = max(
                np.abs((p.v - camera["center_mm"]) @ axes.T).max()
                for _, model in models for k, p in model.items()
                if k not in HEAD["meshes"] and k != "F01"
            )
            pad = max(22, int(np.ceil(w * .5 * (1 - camera["width_mm"] / (2.08 * radius)))))
            size = w - 2 * pad
            image = load(ref, (size, size))
            d.rectangle((margin, y, margin + w - 1, y + w - 1), fill="white")
            paper.paste(image, (margin + pad, y + pad))
            for j, (_, model) in enumerate(models, 1):
                hair = {k: p for k, p in model.items() if k not in HEAD["meshes"] and k != "F01"}
                if key in "FQ":
                    hair["NX_Face"] = model["NX_Face"]
                cam = Camera(
                    dict(ref["camera"], size=[w * 2, w * 2], width_mm=ref["camera"]["width_mm"] * w / size),
                    hair,
                )
                surf = r.surface(hair, cam)
                surf.labels[surf.mask(["NX_Face"])] = 0
                lines = surf.lines().convert("L").filter(ImageFilter.MinFilter(3))
                paper.paste(lines.resize((w, w), Image.Resampling.LANCZOS), (margin + j * (w + gap), y))
        d.text(
            (margin, paper.height - 33),
            "两版模型使用相同机位。正面和前侧保留脸部遮挡，隐藏发饰、猫耳与呆毛。",
            font=small,
            anchor="lm",
            fill=navy,
        )
        paper.save(out / "Lines.png")
        if focus:
            step = w + gap
            summary = Image.new("RGB", (paper.width, 85 + 2 * step), "#f0eff5")
            summary.paste(paper.crop((0, 0, paper.width, 85 + step)))
            summary.paste(paper.crop((0, 85 + 2 * step, paper.width, 85 + 3 * step)), (0, 85 + step))
            summary.save(out / "Front-Side.png")
        views = [(0, 0, 455), (3, -36, 490), (1, 90, 455), (4, 141, 490), (2, 180, 455)]
        w = 768
        gallery = Image.new("RGB", (5 * (w + gap) - gap, count * (w + 72)), "white")
        d = ImageDraw.Draw(gallery)
        for j, title in enumerate(["夜希  /  原画"] + [title for title, _ in models]):
            d.text(
                (20, j * (w + 72) + 36), title, font=font, anchor="lm", fill=navy if j < count - 1 else violet
            )
        strip = Image.new("RGB", (3 * w + gap * 2, w), "white")
        folder = Path("artifacts/midnight-cat/Nyxie-V178-高清参考")
        for i, (index, yaw, width) in enumerate(views):
            x = i * (w + gap)
            with Image.open(next(folder.glob(f"0{index}-*.png"))) as art:
                gallery.paste(art.convert("RGB").resize((w, w), Image.Resampling.LANCZOS), (x, 72))
            for j, (_, model) in enumerate(models, 1):
                cam = Camera(dict(size=[w, w], width_mm=width, view=yaw, center_mm=[0, 0, 1562]), model)
                frame = r.image(model, cam, "anime")
                gallery.paste(frame, (x, 72 + j * (w + 72)))
            if i in (0, 1, 4):
                strip.paste(frame, ((0, 1, 4).index(i) * (w + gap), 0))
        gallery.save(out / "Compare.jpg", quality=96, subsampling=0)
        strip.save(out / "Nyxie.png")
    finally:
        r.close()


def build(out, baseline):
    refs = references()
    export(out, baseline, refs, list(recipes(refs)))


def export(out, baseline, refs, rows, reviewer=review):
    from form3d import rig
    from form3d.character import infer
    from form3d.delivery import decode
    from form3d.hair.rebuild import inspect
    from form3d.playcheck import verify
    from form3d.session import Session

    names = [r["id"] for r in rows]
    design = dict(
        roles=dict(Hair=dict(parts=[n for n in names if n != "F01"], region="hair")), references=refs
    )
    out.mkdir(parents=True, exist_ok=False)
    with Session(out / "Nyxie.f3d") as s:
        s.execute(dict(op="create", sources=[HEAD, *rows], design=design))
        s.project.cache.clear()
        scene = s.project.scene(0)
        hair = {k: scene[k] for k in names}
        for p in hair.values():
            report = inspect(p)
            if not report["closed_single"] or report["tip_islands"] != p.origin["tips"]:
                raise ValueError(f"{p.name} 发束或分叉不完整")
        standalone = infer(hair)
        raw = rig.model(hair, standalone, rev=0)
        state = verify(decode(raw), hair, hair, standalone, {}, 0)
        rig.output(out / "Nyxie-Hair.glb", raw)
        prior = None
        if baseline:
            with Session(baseline) as other:
                prior = other.project.scene(other.project.head)
        reviewer(scene, s.project.design(0)["references"], out, prior)
        print(
            dict(
                out=str(out),
                parts=len(hair),
                tips=sum(p.origin["tips"] for p in hair.values()),
                triangles=sum(len(p.f) for p in hair.values()),
                glb=state["state"],
            )
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从多视角线稿重建夜希的短发")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, help="用于同机位比较的旧版 Wall 工程")
    args = parser.parse_args()
    build(args.out, args.baseline)
