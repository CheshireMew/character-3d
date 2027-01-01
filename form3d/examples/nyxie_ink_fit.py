"""Nyxie bob. Paired borders in head coordinates, with a shared part and turned tips."""

from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

from form3d.examples.nyxie_contours import (
    LOCKS,
    BASE,
    SETBACK,
    strokes,
    tone,
    tuft,
    references,
    loose,
)
from form3d.examples.nyxie_wall import HEAD
from form3d.hair.edge_fit import fit
from form3d.session import Session
from form3d.sources import build
from form3d.view import Camera, Renderer
from form3d.fitting.reference import load

ROOT = Path(__file__).resolve().parents[2] / "artifacts"
OLD = ROOT / "midnight-cat/Form3D-ContourStudy/Nyxie.f3d"
OUT = OLD.parent.parent / "Form3D-InkLayers"
TEMP = ROOT / ".temp/form3d"

# Each row controls both borders. Describing the final two tangents independently
# keeps the crescent thin in profile as well as in the front drawing.
CHANGES = {
    "BFrame": [
        [0, -80, 85, 0, -68, 92, 2],
        [22, -90, 99, 41, -54, 116, 11],
        [65, -104, 66, 82, -31, 74, 15],
        [91, -116, 9, 113, -24, 14, 19],
        [98, -102, -30, 122, -23, -33, 19],
        [93, -85, -81, 116, -45, -85, 12],
        [76, -94, -116, 87, -80, -126, 5],
        [55, -117, -110, 55, -117, -110, 0],
    ],
    "BCheek": [
        [0, -67, 90, 0, -54, 99, 2],
        [29, -68, 111, 43, -33, 121, 11],
        [70, -57, 69, 90, -7, 71, 12],
        [94, -41, 8, 120, 7, 12, 15],
        [99, -44, -46, 127, 12, -55, 13],
        [87, -70, -102, 125, -2, -115, 9],
        [64, -95, -144, 86, -61, -159, 4],
        [49, -108, -131, 49, -108, -131, 0],
    ],
    "BSide": [
        [0, -53, 100, 0, -40, 106, 3],
        [41, -41, 123, 47, -9, 125, 12],
        [82, -35, 68, 96, 14, 71, 16],
        [106, -27, 13, 118, 23, 10, 16],
        [116, -23, -54, 129, 35, -57, 14],
        [111, -33, -113, 133, 21, -126, 10],
        [93, -64, -177, 111, -27, -196, 6],
        [60, -92, -166, 60, -92, -166, 0],
    ],
    "CWing": [
        [0, -29, 109, 0, -14, 114, 2],
        [34, -26, 129, 39, 5, 136, 12],
        [84, -32, 90, 91, 9, 88, 16],
        [118, -9, 44, 128, 33, 55, 13],
        [143, 14, 1, 154, 53, 8, 11],
        [163, 39, -32, 173, 78, -36, 7],
        [170, 83, -63, 176, 103, -64, 4],
        [169, 132, -69, 169, 132, -69, 0],
    ],
    "CDrift": [
        [35, -11, 99, 38, -7, 99, 2],
        [70, -14, 83, 76, -1, 77, 4],
        [100, -5, 39, 112, 13, 42, 5],
        [120, -3, -4, 131, 18, 3, 6],
        [139, 14, -48, 145, 28, -38, 5],
        [169, 40, -79, 176, 52, -72, 5],
        [190, 55, -112, 195, 70, -108, 4],
        [177, 44, -157, 191, 63, -164, 3],
        [150, 11, -157, 150, 11, -157, 0],
    ],
    "CHigh": [
        [81, 3, 62, 85, 9, 64, 2],
        [102, 23, 37, 109, 28, 33, 3],
        [121, 49, 4, 127, 60, 1, 4],
        [143, 71, -28, 151, 92, -24, 5],
        [161, 84, -53, 170, 103, -48, 5],
        [186, 112, -87, 194, 131, -80, 4],
        [184, 99, -128, 192, 114, -131, 3],
        [163, 57, -130, 163, 57, -130, 0],
    ],
}
# Turn the bottom of the skirt in successive arcs; the outer outline is
# described separately from the blue lining. Avoid coincident turns.
LOWER = {
    "CPlume": [
        [111, -17, -50, 126, 31, -47, 14],
        [114, -18, -108, 132, 36, -111, 12],
        [110, -18, -181, 126, 8, -204, 6],
        [69, -58, -182, 69, -58, -182, 0],
    ],
    "CArc": [
        [119, 26, -27, 126, 66, -25, 11],
        [133, 63, -84, 144, 101, -88, 10],
        [144, 49, -157, 163, 84, -185, 5],
        [128, 5, -160, 128, 5, -160, 0],
    ],
    "CWave": [
        [116, 70, -28, 123, 122, -22, 14],
        [136, 112, -91, 143, 151, -84, 11],
        [140, 100, -170, 158, 141, -200, 6],
        [95, 76, -165, 95, 76, -165, 0],
    ],
    "CBand": [
        [130, 64, -62, 138, 91, -56, 9],
        [150, 85, -108, 166, 112, -101, 9],
        [151, 75, -174, 168, 102, -200, 5],
        [107, 51, -170, 107, 51, -170, 0],
    ],
    "CFlare": [
        [121, 1, -65, 132, 38, -62, 8],
        [132, 18, -118, 150, 48, -125, 8],
        [122, 2, -183, 144, 28, -208, 5],
        [91, -40, -177, 91, -40, -177, 0],
    ],
    "CCurl": [
        [118, 112, -46, 131, 143, -47, 9],
        [141, 136, -92, 156, 169, -89, 9],
        [149, 146, -154, 162, 179, -181, 5],
        [119, 96, -148, 119, 96, -148, 0],
    ],
    "CVeil": [
        [108, 119, -22, 91, 152, -24, 16],
        [116, 126, -86, 119, 170, -82, 12],
        [111, 130, -165, 129, 162, -193, 7],
        [62, 123, -159, 62, 123, -159, 0],
    ],
    "CBack": [
        [92, 121, -33, 52, 150, -34, 18],
        [101, 133, -85, 65, 154, -89, 14],
        [92, 158, -163, 67, 166, -139, 7],
        [32, 153, -146, 32, 153, -146, 0],
    ],
}
# crown sector, low point, exposed end, middle width
HEM = [
    (-13, (64, -25, -176), (30, -40, -186), 37),
    (-3, (85, -8, -184), (48, -38, -184), 38),
    (9, (103, 19, -185), (70, -20, -188), 40),
    (23, (115, 49, -190), (86, 2, -183), 43),
    (37, (113, 86, -182), (68, 34, -191), 43),
    (51, (89, 117, -181), (44, 61, -184), 44),
    (66, (62, 132, -179), (21, 76, -193), 45),
    (80, (35, 135, -176), (-18, 110, -187), 42),
    (90, (11, 116, -177), (-18, 66, -184), 35),
]


def lining(angle, low, tip, width):
    a = np.radians(angle)
    radial = np.array([np.cos(a), np.sin(a), 0])
    along = np.array([-np.sin(a), np.cos(a), 0])
    end = np.array(tip)
    lo = np.array(low)
    rows = []
    for p, span, d in [
        (radial * 75 + [0, 0, 52], 0.52, 8),
        (radial * 88 + [0, 0, 16], 0.84, 12),
        (radial * 96 + [0, 0, -45], 0.94, 14),
        (radial * 98 + [0, 0, -96], 0.95, 12),
        (lo * 0.62 + radial * 31 + [0, 0, -14], 0.88, 11),
        (lo + [4, 3, 23], 0.78, 10),
        (lo * 0.69 + end * 0.31 + [0, 0, -12], 0.43, 6),
        (end, 0, 0),
    ]:
        v = span * width * 0.5 * along
        rows.append([*(p - v), *(p + v), d])
    return rows


def design():
    locks = {k: v for k, v in LOCKS.items() if k[0] != "D" and k != "CIn"}
    locks.update(CHANGES)
    for k, tail in LOWER.items():
        locks[k] = locks[k][: -len(tail)] + tail
    for i, params in enumerate(HEM):
        locks[f"DPetal{i}"] = lining(*params)
    locks["CCrown"] = [
        [1, 44, 101, -1, 46, 101, 2],
        [24, 86, 122, 0, 96, 119, 10],
        [35, 127, 76, 7, 141, 72, 13],
        [36, 157, 37, 12, 162, 32, 15],
        [32, 176, -9, 10, 185, -13, 14],
        [21, 182, -61, -2, 192, -55, 10],
        [-7, 189, -92, -19, 188, -83, 6],
        [-39, 189, -97, -39, 189, -97, 0],
    ]
    locks["AHeart"] = [
        [-1, -79, 83, 1, -79, 83, 2],
        [-15, -104, 78, 15, -104, 78, 10],
        [-25, -138, 43, 25, -138, 43, 12],
        [-26, -156, -6, 26, -156, -6, 13],
        [-19, -155, -48, 19, -155, -48, 10],
        [-6, -143, -68, 6, -143, -68, 5],
        [0, -131, -75, 0, -131, -75, 0],
    ]
    locks["ATemple"] = [
        [2, -77, 82, 3, -74, 82, 2],
        [20, -103, 82, 43, -74, 86, 11],
        [40, -133, 57, 64, -97, 53, 15],
        [42, -142, 10, 76, -116, 16, 17],
        [49, -143, -30, 80, -121, -19, 12],
        [63, -130, -66, 77, -115, -62, 8],
        [87, -102, -78, 87, -102, -78, 0],
    ]
    locks["CHeart"] = [
        [-1, 46, 101, 1, 46, 101, 2],
        [-14, 100, 120, 14, 100, 120, 10],
        [-21, 141, 72, 21, 141, 72, 14],
        [-21, 163, 32, 21, 163, 32, 15],
        [-18, 181, -13, 18, 181, -13, 13],
        [-10, 183, -51, 10, 183, -51, 8],
        [0, 179, -70, 0, 179, -70, 0],
    ]
    locks["DBack"] = [
        [16, 76, 50, -3, 79, 50, 8],
        [30, 113, 24, -9, 115, 23, 15],
        [45, 133, -35, -8, 140, -39, 18],
        [48, 139, -95, -5, 145, -78, 16],
        [43, 133, -143, 3, 138, -111, 14],
        [26, 151, -181, -2, 151, -151, 8],
        [-19, 148, -163, -19, 148, -163, 0],
    ]
    locks["ASweep"] = [
        [1, -75, 82, 1, -72, 82, 2],
        [32, -103, 82, 46, -63, 94, 9],
        [57, -122, 42, 80, -77, 56, 10],
        [69, -114, 6, 93, -74, 12, 10],
        [79, -107, -36, 95, -76, -24, 8],
        [89, -104, -57, 94, -83, -51, 4],
        [88, -100, -73, 88, -100, -73, 0],
    ]
    locks["BInner"] = [
        [3, -64, 85, 3, -55, 90, 3],
        [32, -61, 100, 41, -37, 109, 8],
        [70, -65, 62, 80, -9, 59, 13],
        [84, -68, 7, 100, 2, 12, 14],
        [89, -51, -42, 106, -5, -40, 12],
        [84, -39, -96, 104, -6, -104, 10],
        [67, -35, -159, 101, -10, -172, 5],
        [49, -37, -171, 49, -37, -171, 0],
    ]

    # The outer sweep passes behind the ear before the tips curl forward.
    for name, amounts in {
        "CCurl": [0, 0, 0, 0, -6, -19, -23, -28],
        "CWave": [0, 0, 0, 0, -3, -9, -16, -15],
        "CVeil": [0, 0, 0, 0, -3, -9, -17, -20],
        "CBack": [0, 0, 0, 0, 0, -4, -10, -11],
        "CArc": [0, 0, 0, 0, 2, 4, 0, -12],
        "CBand": [0, 0, 0, 0, 0, -2, -5, -10],
        "CWing": [0, 0, 0, 0, 0, 0, -2, -4],
        "CHigh": [0, 0, 0, 0, -1, -5, -10, -20],
        "CDrift": [0, 0, 0, 0, 0, 0, -2, -3, -7],
    }.items():
        curve = np.array(locks[name], float)
        curve[:, [0, 3]] += np.array(amounts)[:, None]
        locks[name] = curve.tolist()
    for name in ("CPlume", "BSide"):
        curve = np.array(locks[name], float)
        curve[:, [1, 4]] += np.array([0, 0, 0, 4, 11, 19, 8, 0])[:, None]
        locks[name] = curve.tolist()
    # One continuous underlayer bridges the front roots and side dome.
    locks["AUnder"] = [
        [4, -89, 75, 5, -46, 79, 5],
        [27, -99, 82, 28, -32, 91, 12],
        [53, -102, 59, 58, -19, 71, 13],
        [73, -93, 37, 80, -11, 53, 14],
        [82, -80, 5, 98, -9, 27, 13],
        [86, -69, -42, 101, -7, -22, 12],
        [88, -57, -89, 100, -23, -101, 8],
        [82, -54, -116, 82, -54, -116, 0],
    ]
    locks["CUnder"] = [
        [8, -52, 80, 8, -6, 86, 4],
        [41, -53, 86, 45, 14, 95, 10],
        [64, -50, 64, 69, 27, 78, 9],
        [82, -40, 43, 88, 34, 50, 10],
        [99, -31, 13, 102, 44, 21, 12],
        [104, -24, -35, 111, 37, -30, 13],
        [112, -15, -83, 107, 29, -100, 8],
        [94, -18, -138, 94, -18, -138, 0],
    ]
    # Bend the whole transverse section together. This keeps the two rails
    # synchronized as locks turn from the temple around the ear.
    flow = {
        "CPlume": 0.48,
        "CArc": 0.93,
        "CWave": 0.75,
        "CDrift": 0.55,
        "CWing": 0.32,
        "CHigh": 0.56,
        "CBand": 0.85,
        "CFlare": 0.36,
        "CCurl": 0.24,
        "CVeil": 0.32,
        "CBack": 0.2,
        "BSide": 0.15,
    }
    for name, factor in flow.items():
        pts = np.array(locks[name], float)
        t = np.clip((32 - (pts[:, 2] + pts[:, 5]) * 0.5) / 185, 0, 1)
        pts[:, [0, 3]] -= (15 * factor * t * t)[:, None]
        pts[:, [1, 4]] += (factor * (-20 * np.sin(np.pi * t) + 44 * t * t))[:, None]
        locks[name] = pts.tolist()
    return locks


# Sheet pixel coordinates. Avoid fitting occluded areas, especially below the jaw.
TARGETS = {
    "AFringe": dict(F=(0.07, 0.91, 0.11, 0.79, 248, 309), S=(0.17, 0.80, 0.17, 0.76)),
    "ABang": dict(F=(None, None, 0.26, 0.9, 296, 300), S=(0.3, 0.81, None, None)),
    "ATemple": dict(F=(0.14, 0.9, 0.26, 0.74, 383, 300), S=(0.3, 0.86, None, None)),
    "BFrame": dict(F=(0.07, 0.97, 0.15, 0.89, 343, 342), S=(0.06, 0.65, 0.18, 0.85)),
    "BCheek": dict(F=(0.08, 0.36, 0.32, 0.89, 336, 370), S=(0.11, 0.36, 0.16, 0.83)),
    "BSide": dict(
        F=(None, None, 0.16, 0.83, 350, 425), S=(None, None, 0.23, 0.89, 648, 416)
    ),
    "CPlume": dict(F=(None, None, 0.56, 0.87), S=(0.41, 0.9, 0.3, 0.69, 691, 446)),
    "CWing": dict(F=(0.12, 0.75, 0.15, 0.79), S=(0.16, 0.92, 0.16, 0.88, 940, 289)),
    "CArc": dict(S=(0.6, 0.89, 0.25, 0.83, 764, 416), F=(0.1, 0.35, 0.44, 0.78)),
    "CWave": dict(S=(0.53, 0.90, 0.16, 0.81), B=(0.15, 0.53, 0.16, 0.42)),
    "CHigh": dict(F=(0.32, 0.76, 0.3, 0.8), B=(0.28, 0.78, 0.45, 0.89)),
    "CDrift": dict(F=(0.38, 0.83, 0.19, 0.87, 466, 404), B=(0.25, 0.63, 0.3, 0.81)),
    "CBand": dict(F=(0.58, 0.91, 0.5, 0.93), S=(0.45, 0.7, 0.43, 0.8)),
    "CFlare": dict(F=(0.52, 0.88, 0.48, 0.9), S=(0.48, 0.81, 0.44, 0.79)),
    "CVeil": dict(B=(0.21, 0.89, 0.15, 0.71), S=(None, None, 0.1, 0.91)),
    "CCross": dict(B=(0.11, 0.95, 0.09, 0.8), S=(None, None, 0.1, 0.62)),
    "CCrown": dict(B=(0.1, 0.93, None, None), S=(None, None, 0.12, 0.5)),
    "CLoop": dict(B=(0.12, 0.93, None, None)),
}
LAYERED = (
    "AFringe",
    "ATemple",
    "BFrame",
    "BCheek",
    "BSide",
    "CPlume",
    "CWing",
    "CArc",
    "CWave",
    "CFlare",
    "CCrown",
    "CCross",
    "CVeil",
    "DPetal0",
    "DPetal3",
    "DPetal6",
)


def fitting(name, refs):
    views = {}
    for key, (a, b, c, d, *tip) in TARGETS[name].items():
        view = dict(refs[key], extract="ink", snap_px=6)
        if a is not None:
            view["a_span"] = [a, b]
        if c is not None:
            view["b_span"] = [c, d]
        if tip:
            view["tip_px"] = (np.array(tip) - view["crop"][:2]).tolist()
        views[key] = view
    if name in ("CWave", "CArc", "CWing", "BCheek", "BSide", "CVeil"):
        views["T"] = dict(
            refs["T"],
            extract="ink",
            a_span=[0.06, 0.37],
            b_span=[0.09, 0.42],
            weight=0.32,
            snap_px=12,
        )
    return dict(views=views, smooth=0.055, limit_mm=3.5)


# Thin elements change tangent independently of the large locks. They start
# inside an existing lock, never on the surface of the face.
THREADS = {
    "DLoop": (
        [0, 1, 0],
        [
            [96, 16, -56, 2],
            [105, 27, -94, 5],
            [110, 25, -127, 6],
            [117, 18, -161, 6],
            [112, 2, -184, 4],
            [99, -15, -191, 2],
            [85, -21, -181, 0.35],
        ],
    ),
    "DBow": (
        [0.7, 1, 0],
        [
            [94, 70, -76, 2],
            [107, 81, -112, 5],
            [113, 79, -150, 8],
            [109, 70, -180, 7],
            [94, 54, -192, 5],
            [74, 32, -184, 3],
            [63, 20, -169, 0.35],
        ],
    ),
    "DSpiral": (
        [1, 0.3, 0],
        [
            [83, 122, -79, 3],
            [88, 142, -114, 6],
            [81, 146, -148, 7],
            [60, 137, -179, 7],
            [38, 116, -193, 5],
            [19, 91, -192, 3],
            [10, 81, -180, 0.35],
        ],
    ),
}


def recipes(refs, draft=False):
    yield dict(BASE, finish=tone("CBase"))
    delta = {}
    for row in strokes(design()):
        tag = row["id"]
        name, side = tag.split(".")
        edges = np.array(row["edges_mm"])
        if name == "CHeart" and side == "R":
            continue
        if tag in SETBACK:
            edges[:, :, 1] -= SETBACK[tag]
        if name == "DBack" and side == "R":
            edges[:, :, 1] -= [0, 0, 0, 3, 8, 16, 23]
        if name in ("CCrown", "CHeart", "CLoop", "CCross"):
            edges[:, :, 1] -= (
                [0, 0, 0, 0, 0, 0, 0, 1] if name != "CHeart" else [0, 0, 0, 0, 0, 1, 2]
            )
        if name == "CCrown" and side == "R":
            edges[:, :, 1] += [0, 0, 0, 0, 0, 0, 3, 5]
        if name == "CLoop":
            edges[:, :, 1] -= [0, 0, 0, 1, 3, 6, 10, 8]
        if name in TARGETS:
            if side == "L":
                spec = fitting(name, refs)
                fitted, _ = fit(spec, edges)
                delta[name] = (fitted - edges) * [-1, 1, 1]
                if draft:
                    edges = fitted
                else:
                    row["edge_fit"] = spec
            else:
                edges += delta[name]
        row.update(
            edges_mm=edges.tolist(),
            steps=50 if draft else 84,
            columns=12 if draft else 16,
        )
        if name in ("CWave", "DPetal1", "DPetal4", "DPetal6"):
            row.update(
                split=0.815, tips=[dict(share=0.74), dict(share=0.26, length=0.63)]
            )
        if not draft:
            f = tone(tag)
            f.update(
                base="#2c2339" if name[0] != "D" else "#211c37",
                shine="#c3a4de",
                strength=0.56,
            )
            if name.startswith("D") or name in (
                "CPlume",
                "CWave",
                "CFlare",
                "CCurl",
                "CArc",
                "CBand",
            ):
                f.update(ends="#34498b", fade_mm=[1496, 1398])
            if name.startswith("A") or name in ("BFrame", "BCheek"):
                f.update(ends="#674451", fade_mm=[1521, 1432])
            if name in ("BInner", "BSide"):
                f.update(ends="#293365", fade_mm=[1493, 1397])
            if name.startswith("A"):
                f.update(band_mm=[f["band_mm"][0] + 9, 12])
            row["finish"] = f
            if name in LAYERED:
                row.update(
                    steps=64,
                    columns=12,
                    tips=row.get("tips", [{}]),
                    layers=dict(
                        inset_mm=0.62,
                        heights_mm=[0, 0.26, 0.62],
                        fine=3,
                        wisps=int(name in ("CPlume", "CFlare", "CCross")),
                        seed=f["seed"],
                    ),
                )
        yield row
    for row in loose(THREADS):
        f = tone(row["id"])
        if row["id"].startswith("D"):
            f.update(base="#211d37", ends="#384f97", fade_mm=[1522, 1386])
        f.update(strength=0.38)
        yield dict(row, finish=f)
    yield tuft()


def structure(r, model, key, ref, w, pad):
    hair = {
        k: p
        for k, p in model.items()
        if k not in HEAD["meshes"]
        and k != "F01"
        and p.origin.get("kind") != "hair_ribbon"
    }
    if key in "FQ":
        hair["NX_Face"] = model["NX_Face"]
    cam = Camera(
        dict(
            ref["camera"],
            size=[w * 2, w * 2],
            width_mm=ref["camera"]["width_mm"] * w / (w - 2 * pad),
        ),
        hair,
    )
    surf = r.surface(hair, cam)
    surf.labels[surf.mask(["NX_Face"])] = 0
    lines = surf.lines().convert("L").filter(ImageFilter.MinFilter(3))
    return lines.resize((w, w), Image.Resampling.LANCZOS)


def draft():
    refs = references()
    with Session(OLD) as s:
        old = s.project.scene(0)
        model = {k: p for k, p in old.items() if k in HEAD["meshes"]}
        for row in recipes(refs, True):
            try:
                model.update(build([row], supports=model))
            except Exception as error:
                raise ValueError(row["id"]) from error
        r = Renderer()
        try:
            w = 476
            sheet = Image.new("RGB", (3 * w, 2 * w), "white")
            for i, key in enumerate("FSBQHT"):
                sheet.paste(
                    structure(r, model, key, refs[key], w, 48 if key in "QH" else 16),
                    (w * (i % 3), w * (i // 3)),
                )
            sheet.save(TEMP / "bob-structure.png")
        finally:
            r.close()


def save_project(out):
    from form3d.hair.ribbons import NAMES

    refs = references()
    rows = list(recipes(refs))
    parts = []
    for row in rows:
        if row["id"] == "F01":
            continue
        parts.append(row["id"])
        if "layers" in row:
            for layer in NAMES:
                if row["layers"].get(layer, 1):
                    parts.append(row["id"] + "." + layer)
    meta = dict(roles=dict(Hair=dict(parts=parts, region="hair")), references=refs)
    out.mkdir(parents=True, exist_ok=False)
    with Session(out / "Nyxie.f3d") as session:
        session.execute(dict(op="create", sources=[HEAD, *rows], design=meta))
    print("工程已保存", flush=True)


def deliver(out):
    from form3d import rig
    from form3d.character import infer
    from form3d.delivery import decode
    from form3d.hair.rebuild import inspect
    from form3d.playcheck import verify

    with Session(out / "Nyxie.f3d") as session:
        rev = session.project.head
        scene = session.project.scene(rev)
        refs = session.project.design(rev)["references"]
        hair = {k: p for k, p in scene.items() if k not in HEAD["meshes"]}
        cores = [p for p in hair.values() if p.origin["kind"] != "hair_ribbon"]
        for part in cores:
            report = inspect(part)
            if (
                not report["closed_single"]
                or report["tip_islands"] != part.origin["tips"]
            ):
                raise ValueError(f"{part.name} 发束或分叉不完整")
        print(
            dict(
                locks=len(cores),
                layers=len(hair) - len(cores),
                tips=sum(p.origin["tips"] for p in cores),
                fitted_pairs=sum("edge_fit" in p.origin for p in cores),
                triangles=sum(len(p.f) for p in hair.values()),
            ),
            flush=True,
        )
        with Session(OLD) as prior:
            compare(out, refs, prior.project.scene(0), scene)
        standalone = infer(hair)
        raw = rig.model(hair, standalone, rev=rev)
        state = verify(decode(raw), hair, hair, standalone, {}, rev)
        rig.output(out / "Nyxie-Hair.glb", raw)
        print("GLB", state["state"], flush=True)


def compare(out, refs, old, scene):
    from form3d.geometry import basis

    r = Renderer()
    try:
        font = ImageFont.truetype("msyhbd.ttc", 28)
        smaller = ImageFont.truetype("msyh.ttc", 22)
        ink, accent, paper = "#282439", "#694f98", "#f2f1f6"
        w, left, top, gap = 530, 94, 74, 7
        step = w + gap
        grid = Image.new("RGB", (left + step * 3, top + step * 6 + 55), paper)
        draw = ImageDraw.Draw(grid)
        for j, name in enumerate(("原始线稿", "上一版", "新版")):
            draw.text(
                (left + step * j + w // 2, top // 2),
                name,
                anchor="mm",
                font=font,
                fill=ink if j != 2 else accent,
            )
        for i, (key, title) in enumerate(
            zip("FSBQHT", ("正面", "侧面", "背面", "斜前", "斜后", "俯视"))
        ):
            ref = refs[key]
            y = top + i * step
            draw.text((left // 2, y + w // 2), title, anchor="mm", font=font, fill=ink)
            cam = ref["camera"]
            axes = basis(cam["view"])[:2]
            radius = max(
                np.abs((p.v - cam["center_mm"]) @ axes.T).max()
                for model in (old, scene)
                for k, p in model.items()
                if k not in HEAD["meshes"] and k != "F01"
            )
            pad = max(
                18, int(np.ceil(w * 0.5 * (1 - cam["width_mm"] / (2.09 * radius))))
            )
            ref_size = w - 2 * pad
            draw.rectangle((left, y, left + w - 1, y + w - 1), fill="white")
            grid.paste(load(ref, (ref_size, ref_size)), (left + pad, y + pad))
            for j, model in enumerate((old, scene), 1):
                grid.paste(structure(r, model, key, ref, w, pad), (left + j * step, y))
        draw.text(
            (left, grid.height - 31),
            "模型使用相同机位。仅显示实体发束，隐藏猫耳、发饰、呆毛和表面细发片。正面与斜前保留脸部遮挡。",
            font=smaller,
            anchor="lm",
            fill=ink,
        )
        grid.save(out / "Lines.png")
        grid.crop((0, 0, grid.width, top + step * 3)).save(out / "Front-Side-Back.png")
        print("结构图已导出", flush=True)
        w = 720
        views = [(0, 0, 455), (3, -36, 490), (1, 90, 455), (4, 141, 495), (2, 180, 455)]
        gallery = Image.new("RGB", ((w + gap) * 5 - gap, (w + 70) * 3), paper)
        strip = Image.new("RGB", (3 * w + gap * 2, w), paper)
        draw = ImageDraw.Draw(gallery)
        for j, label in enumerate(("夜希原画", "上一版", "新版")):
            draw.text(
                (23, j * (w + 70) + 35),
                label,
                font=font,
                fill=ink if j < 2 else accent,
                anchor="lm",
            )
        folder = ROOT / "midnight-cat/Nyxie-V178-高清参考"
        for i, (idx, yaw, width) in enumerate(views):
            x = i * (w + gap)
            with Image.open(next(folder.glob(f"0{idx}-*.png"))) as art:
                gallery.paste(
                    art.convert("RGB").resize((w, w), Image.Resampling.LANCZOS), (x, 70)
                )
            for j, model in enumerate((old, scene), 1):
                cam = Camera(
                    dict(size=[w, w], width_mm=width, view=yaw, center_mm=[0, 0, 1562]),
                    model,
                )
                frame = r.image(model, cam, "anime")
                gallery.paste(frame, (x, 70 + j * (w + 70)))
            if i in (0, 1, 4):
                strip.paste(frame, ((0, 1, 4).index(i) * (w + gap), 0))
        gallery.save(out / "Compare.jpg", quality=96, subsampling=0)
        strip.save(out / "Nyxie.png")
        print("彩色对比图已导出", flush=True)
    finally:
        r.close()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="按原始线稿重建夜希的短发，另存为新工程"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--draft", action="store_true")
    args = parser.parse_args()
    if args.draft:
        draft()
    else:
        save_project(args.out)
        deliver(args.out)
