"""Nyxie — recover the two cheek curls on each side from the ink sheet.

Run from character-3d: python -m form3d.examples.nyxie_cheek --out <new directory>.
All tracing coordinates are on the original sheets, not on a previous model.
"""

from pathlib import Path
import argparse
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from scipy.interpolate import BSpline, CubicSpline
from scipy.spatial import cKDTree

from form3d.geometry import basis
from form3d.hair.edge_fit import knots
from form3d.examples.nyxie_sketch import ORIGIN
from form3d.examples.nyxie_wall import HEAD
from form3d.session import Session
from form3d.sources import build
from form3d.view import Camera, Renderer

ROOT = Path(__file__).resolve().parents[2]
TMP = ROOT / "artifacts/.temp/form3d"
OUT = ROOT / "artifacts/midnight-cat/Form3D-CheekStudy"
NAMES = ("BFrame", "BCheek")
# A and B are the short and long locks respectively. Order is root to tip.
# For the second lock the inside border is visible only below the first curl.
# The hidden continuation is kept apart from ink, never used as an observation.
DRAWING = {
    "F": [
        [
            (273, 93),
            (279, 89),
            (291, 84),
            (303, 87),
            (316, 98),
            (330, 115.5),
            (347, 140),
            (367, 180),
            (379.5, 220),
            (385, 260),
            (384, 290),
            (381, 310),
            (375.5, 325),
            (369, 335),
            (361, 340.5),
            (352, 343.7),
            (343, 342),
        ],
        [
            (273, 72),
            (281, 64),
            (297, 60.5),
            (315, 62.5),
            (330, 68.5),
            (345, 79.5),
            (362, 95),
            (387, 125),
            (397, 145),
            (407, 174),
            (414.5, 208),
            (419.7, 258),
            (418.5, 280),
            (414, 300),
            (407.5, 315),
            (395, 330),
            (382, 340),
            (368, 346),
            (356, 346.5),
            (343, 342),
        ],
        [
            (385.5, 338),
            (383.5, 345),
            (379, 355),
            (373, 365),
            (365, 370),
            (357, 373.2),
            (349, 374),
            (342, 373),
            (336, 370),
        ],
        [
            (273, 61),
            (280, 54),
            (295, 48),
            (310, 46.7),
            (330, 50.5),
            (350, 56),
            (373, 76),
            (389, 100),
            (400, 115),
            (411, 145),
            (420, 182),
            (426, 212),
            (433, 280),
            (435.7, 308),
            (435.5, 324),
            (431, 340),
            (423.5, 355),
            (409, 369.5),
            (393, 378),
            (375, 382.3),
            (360, 382),
            (347, 378.8),
            (340, 374.5),
            (336, 370),
        ],
    ],
    "S": [
        [
            (663, 80),
            (668, 79),
            (673, 85),
            (681.5, 104),
            (691, 134),
            (701, 174),
            (707, 214),
            (709, 244),
            (706.5, 274),
            (701, 294),
            (694.5, 314),
            (687.5, 324),
            (677, 332),
            (668, 335),
            (660, 334.5),
        ],
        [
            (666, 69),
            (675, 65),
            (687, 67),
            (700, 73.5),
            (715, 92.5),
            (728.5, 119),
            (740.5, 154),
            (749, 194),
            (751.6, 229),
            (749.5, 254),
            (745, 274),
            (737, 294),
            (727.5, 309),
            (718, 319),
            (707, 329),
            (695, 335),
            (682, 338.3),
            (673, 338.5),
            (665, 337),
            (660, 334.5),
        ],
        [
            (711.5, 325),
            (708, 335),
            (703.5, 347),
            (696, 359),
            (686, 365),
            (674, 369),
            (665, 369.5),
            (659, 368),
            (654, 364.5),
        ],
        [
            (677, 60),
            (687, 60),
            (700, 62.5),
            (715, 73.5),
            (730, 91.5),
            (745, 119),
            (756, 153),
            (762, 189),
            (763.5, 222),
            (760, 262),
            (754, 292),
            (748, 312),
            (741.5, 330),
            (734.5, 342),
            (726, 354),
            (713.5, 366),
            (704, 372),
            (686, 377.5),
            (673, 376.5),
            (663, 373),
            (654, 364.5),
        ],
    ],
    "Q": [
        [
            (391, 589),
            (400, 581),
            (410, 579),
            (424, 584),
            (441.5, 610),
            (459, 640),
            (476, 680),
            (488, 720),
            (494, 760),
            (493.5, 780),
            (490, 810),
            (483.5, 825),
            (475.5, 835),
            (468.5, 840),
            (460, 843.5),
            (452, 843),
        ],
        [
            (392, 574),
            (402, 565),
            (418, 564),
            (438, 567),
            (460, 578.5),
            (476, 595),
            (498.5, 625),
            (516.5, 660),
            (530.5, 700),
            (537, 740),
            (537.5, 760),
            (532.5, 790),
            (523.5, 810),
            (511.5, 825),
            (500, 835),
            (482, 843),
            (470, 846),
            (460, 845.7),
            (452, 843),
        ],
        [
            (502, 834),
            (498, 845),
            (494, 855),
            (489.5, 865),
            (483, 870),
            (471, 875),
            (460, 876.5),
            (453, 875),
            (448, 872.5),
        ],
        [
            (397, 566),
            (411, 558),
            (429, 556.5),
            (445, 559),
            (460, 565),
            (475, 573.5),
            (490, 586),
            (505, 602),
            (527.5, 660),
            (538, 699),
            (544, 740),
            (545, 777),
            (542, 810),
            (538.5, 825),
            (530, 845),
            (520.5, 860),
            (510, 870),
            (494.5, 880),
            (477, 884),
            (463, 882),
            (454, 878),
            (448, 872.5),
        ],
    ],
    "T": [
        [
            (632, 617),
            (642, 610),
            (656, 599),
            (673, 591),
            (689, 589),
            (708, 593),
            (729, 606),
        ],
        [
            (633, 595),
            (642, 576),
            (655, 564),
            (670, 558),
            (690, 556),
            (713, 561),
            (734, 571),
        ],
        [],
        [
            (633, 563),
            (642, 541),
            (657, 529),
            (682, 515),
            (705, 509),
            (731, 507),
            (754, 507),
            (779, 513),
            (805, 521),
        ],
    ],
}


def curve(points, n=241):
    p = np.asarray(points, float)
    d = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    return CubicSpline(d / d[-1], p, bc_type="natural")(np.linspace(0, 1, n))


# T is a reference for the opening of the roots, not a sketch of the complete
# lengths seen from above. Q is kept out of the surface solver.
# Frame registration in full-sheet units: horizontal/vertical origins and pitch.
FRAMES = {
    "F": (0, 273, 200, 0.77),
    "S": (90, 812, 193.5, 0.77),
    "Q": (25, 455, 698, 0.755),
    "T": ("top", 634, 317, 0.379),
}
WINDOW = {
    "F": (74, 0, 398),
    "S": (517, 0, 401),
    "Q": (193, 512, 403),
    "T": (193, 103, 882),
}
ACC = [(8, 127, 129), (182, 78, 41)]
DARK = (35, 35, 48)
SHEET = (242, 242, 246)


def ink_path(key):
    return TMP / ("nyxie-top-ref.png" if key == "T" else "nyxie-parting-ref.png")


def original(key):
    with Image.open(ink_path(key)) as ref:
        return ref.convert("RGB")


FAR_Q = [
    [
        (390, 589),
        (378, 587),
        (361, 605),
        (341, 635),
        (327, 679),
        (320, 706),
        (313, 727),
        (306, 769),
        (305.5, 800),
        (310, 824),
        (317, 840),
        (331, 844),
    ],
    [
        (390, 575),
        (376, 565),
        (351, 582),
        (325, 625),
        (306, 660),
        (293, 700),
        (288, 739),
        (289, 765),
        (295.5, 800),
        (303, 820),
        (310, 830),
        (317, 840),
        (331, 844),
    ],
    [(313, 846), (316, 857), (320, 867), (326, 871), (334, 872.5), (340, 869)],
    [
        (396, 567),
        (375, 557),
        (345, 580),
        (310, 615),
        (282, 660),
        (271, 700),
        (263, 755),
        (262, 786),
        (265, 820),
        (274, 840),
        (289, 864),
        (308, 879),
        (319, 881),
        (330, 878),
        (340, 869),
    ],
]


def traces(key):
    for n, p in enumerate(DRAWING[key]):
        if p:
            line = curve(p)
            yield n, line
            if key in ("F", "T"):
                yield n, line * [-1, 1] + [2 * FRAMES[key][1], 0]

    if key == "Q":
        for i, guide in enumerate(FAR_Q):
            yield i, curve(guide)


def strokes(key):
    # The outer edge fades out behind a crossing strand. Reserve the dashed
    # span for this interpolation and exclude it from direct ink observations.
    for n, line in traces(key):
        inferred = np.zeros(len(line), bool)
        if n == 3 and key != "T":
            a, b = {"F": (92, 245), "S": (125, 303), "Q": (620, 807)}[key]
            inferred = (line[:, 1] >= a) & (line[:, 1] <= b)
        idx = np.flatnonzero(np.diff(inferred)) + 1
        for lo, hi in zip(np.r_[0, idx], np.r_[idx, len(line)]):
            yield n, line[lo : hi + 1], inferred[lo]


def drawing(key, w, back=True):
    x, y, a = WINDOW[key]
    s = max(2 * w, a)
    if back:
        with original(key) as ref:
            raw = ref.crop((x, y, x + a, y + a)).resize(
                (s, s), Image.Resampling.LANCZOS
            )
        page = Image.blend(raw, Image.new("RGB", (s, s), "white"), 0.52)
    else:
        page = Image.new("RGB", (s, s), "white")
    d = ImageDraw.Draw(page)
    for n, points, dashed in strokes(key):
        xy = (points - [x - 0.5, y - 0.5]) * s / a
        if dashed:
            arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(xy, axis=0), axis=1))]
            for start in np.arange(0.0, arc[-1], s * 0.024):
                d.line(
                    [
                        tuple(np.interp(t, arc, z) for z in xy.T)
                        for t in (start, start + s * 0.013)
                    ],
                    fill=ACC[n // 2],
                    width=round(s / 250),
                )
        else:
            d.line(
                list(map(tuple, xy)),
                fill=ACC[n // 2],
                width=round(s / 230),
                joint="curve",
            )
    return page.resize((w, w), Image.Resampling.LANCZOS)


# Station pairs refer to landmarks in the two pencil strokes, not 3-D
# control points. Extra landmarks bracket the two horizontal tangents.
PAIRS = {
    0: [
        ((291, 84), (668, 79)),
        ((320, 102), (677, 96)),
        ((358, 160), (696, 154)),
        ((383, 240), (709, 234)),
        ((382, 300), (701, 294)),
        ((375, 325), (692, 319)),
        ((361, 341), (670, 335)),
    ],
    1: [
        ((301, 61), (677, 65)),
        ((345, 79), (700, 74)),
        ((386, 125), (728, 119)),
        ((414, 206), (750, 200)),
        ((419, 260), (750, 254)),
        ((410, 310), (732, 304)),
        ((382, 340), (696, 334)),
        ((362, 347), (675, 339)),
    ],
    2: [((380, 354), (702, 348)), ((373, 365), (696, 359)), ((357, 373), (677, 369))],
    3: [
        ((302, 47), (690, 60)),
        ((347, 55), (712, 70)),
        ((386, 95), (729, 90)),
        ((416, 160), (756, 154)),
        ((431, 261), (761, 255)),
        ((436, 310), (751, 304)),
        ((431, 340), (740, 334)),
        ((414, 366), (720, 360)),
        ((372, 383), (682, 378)),
    ],
}
M = 20
SPL = BSpline(knots(M), np.eye(M), 3)


def intersect_strokes(i):
    from scipy.interpolate import PchipInterpolator

    a, b = [curve(DRAWING[k][i], 1201) for k in ("F", "S")]
    x, y = (
        np.array(
            [0]
            + [np.linalg.norm(c - q[j], axis=1).argmin() for q in PAIRS[i]]
            + [len(c) - 1]
        )
        for j, c in enumerate((a, b))
    )
    u = PchipInterpolator(x, y)(np.arange(len(a)))
    side = CubicSpline(np.arange(len(b)), b)(u)
    samples = np.c_[a[:, 0], side[:, 0], (a[:, 1] + side[:, 1] + 6.5) / 2]
    if i == 2:
        # Under the first lock, inferred from the shared part down to the
        # point where the second inner border emerges below it.
        hidden = [
            [273, 674, 72],
            [302, 692, 70],
            [335, 702, 80],
            [366, 721, 120],
            [395, 739, 181],
            [404, 745, 252],
            [400, 739, 293],
            [390, 722, 323],
        ]
        samples = np.vstack([hidden, samples])
    return (samples - [273, FRAMES["S"][1], 200]) * [0.77, 0.77, -0.77] + ORIGIN


def primary():
    # Use a common point along the central part and one pole per curl.
    pts = [intersect_strokes(i) for i in range(4)]
    pts[1][0] = pts[2][0] = np.array([0, (670 - FRAMES["S"][1]) * 0.77, 98.5]) + ORIGIN
    pts[0][0] = np.array([0, (663 - FRAMES["S"][1]) * 0.77, 82.4]) + ORIGIN
    pts[3][0] = np.array([0, (682 - FRAMES["S"][1]) * 0.77, 106.8]) + ORIGIN
    controls = []
    for p in pts:
        s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        target = CubicSpline(s, p, bc_type="natural")(np.linspace(0, s[-1], 401))
        weights = SPL(np.linspace(0, 1, len(target)))
        fixed = np.vstack([p[0], p[-1]])
        penalty = np.diff(np.eye(M), n=2, axis=0)
        mat = np.vstack([weights, penalty * 0.31])
        rhs = np.vstack([target, np.zeros((M - 2, 3))]) - mat[:, [0, -1]] @ fixed
        controls.append(
            np.vstack([p[0], np.linalg.lstsq(mat[:, 1:-1], rhs, rcond=None)[0], p[-1]])
        )
    return np.array(controls).reshape(2, 2, M, 3)


def recipes(c):
    for j, name in enumerate(NAMES):
        d = np.interp(
            np.linspace(0, 1, M),
            [0, 0.06, 0.18, 0.4, 0.6, 0.76, 0.9, 1],
            [1.6, 6, 9.5, 12.6, 11.5, 8, 3.6, 0],
        ) * (1 if j == 0 else 0.9)
        for sign, suffix in ((1, ".L"), (-1, ".R")):
            yield dict(
                id=name + suffix,
                kind="hair_wall",
                steps=125,
                columns=18,
                edges_mm=(c[j] * [sign, 1, 1]).tolist(),
                depth_mm=d.tolist(),
                color=("#737591", "#9299b7")[j],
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


def project_model(renderer, model, k, w):
    cam = Camera(camera(k, w), model)
    return renderer.surface(model, cam)


def render_lines(renderer, model, k, w, overlay=False):
    factor = 2
    surf = project_model(renderer, model, k, factor * w)
    mask = surf.lines().convert("L").filter(ImageFilter.MinFilter(3))
    if overlay:
        x, y, a = WINDOW[k]
        with original(k) as im:
            source = im.crop((x, y, x + a, y + a)).resize(
                mask.size, Image.Resampling.LANCZOS
            )
        page = Image.blend(source, Image.new("RGB", mask.size, "white"), 0.37)
        col = Image.new("RGB", mask.size, (133, 53, 164))
        page.paste(col, (0, 0), mask.point(lambda x: 255 - x))
    else:
        page = mask.convert("RGB")
    return page.resize((w, w), Image.Resampling.LANCZOS)


def fan(c):
    # The top drawing describes the short lift at the part. Pair the foremost
    # ridge with the short curl; the longer ridge starts further back.
    arcs = [
        [
            (273, 665.5),
            (278, 667.3),
            (290, 671),
            (304, 674.5),
            (317, 678),
            (328, 682),
            (353, 694),
        ],
        [
            (273, 674.5),
            (279, 685),
            (292, 692),
            (311, 695),
            (328, 697),
            (346, 702),
            (370, 717),
        ],
        [
            (273, 674.5),
            (279, 685),
            (292, 691),
            (311, 696),
            (327, 700),
            (347, 706),
            (371, 722),
        ],
        [
            (273, 688),
            (280, 700),
            (294, 705),
            (317, 710),
            (334, 713),
            (358, 718),
            (380, 727),
            (404, 743),
        ],
    ]
    # Interpolate the top guide onto the same material coordinates as the
    # front elevation, with the anchors along both sides of the seam locked.
    from scipy.interpolate import PchipInterpolator

    t = np.linspace(0, 0.50, 90)
    mat = SPL(t)
    for p, path in zip(c.reshape(4, M, 3), arcs):
        xx, yy = np.array(path).T
        x = (mat @ p[:, 0]) / 0.77 + 273
        mask = x <= xx[-1]
        y = (PchipInterpolator(xx, yy)(x[mask]) - FRAMES["S"][1]) * 0.77
        delta = y - mat[mask] @ p[:, 1]
        D = np.diff(np.eye(M), 2, axis=0)
        a = np.vstack([mat[mask], D * 0.32, np.eye(M) * 0.42])
        b = np.r_[delta, np.zeros(2 * M - 2)]
        p[:10, 1] += np.linalg.lstsq(a[:, :10], b, rcond=None)[0]
        p[0, 1] = (yy[0] - FRAMES["S"][1]) * 0.77
    # Avoid a fold where the central ridge turns into side curtains.
    c[:, :, 1, 0] = np.maximum(c[:, :, 1, 0], 3.5)
    return c


def samples(model, k, renderer, w=805):
    # Recover where the visible edge really comes from on the closed loft.
    # The silhouette may fall between the two authoring rails. The depth
    # buffer gives the contributing surface, even at a crossing.
    import cv2

    cam = Camera(camera(k, w), model)
    surf = renderer.surface(model, cam)
    ox, oy, a = WINDOW[k]
    for j, name in enumerate(NAMES):
        part = model[name + ".L"]
        visible = surf.mask([part.name]).astype("uint8")
        boundary = visible - cv2.erode(visible, np.ones((3, 3), "uint8"))
        y, x = np.nonzero(boundary)
        xy = np.column_stack([x, y]) + 0.5
        uv = np.column_stack(
            [(xy - w / 2) * [surf.pitch, -surf.pitch], surf.depth[y, x]]
        )
        world = cam.center + uv @ cam.axes
        ids = cKDTree(part.v).query(world)[1]
        # Ring topology is the paired hair_wall loft, ordered root to tip.
        row = part.origin["recipe"]
        n = row["steps"]
        m = row["columns"]
        s = (ids // (2 * m)) / n
        t = s - 0.54 * np.sin(2 * np.pi * s) / (2 * np.pi)
        u = 0.5 - 0.5 * np.cos(np.pi * ((ids % (2 * m)) / m))
        yield j, xy * (a / w) + [ox - 0.5, oy - 0.5], t, u, cam


def observations(model, k, renderer):
    for j, xy, t, u, cam in samples(model, k, renderer):
        for side in range(2):
            idx = j * 2 + side
            guide = DRAWING[k][idx]
            if not guide:
                continue
            target = curve(guide, 601)
            normal = np.gradient(target, axis=0)[:, ::-1] * [-1, 1]
            normal /= np.linalg.norm(normal, axis=1)[:, None]
            d, ii = cKDTree(target).query(xy)
            mask = (u > 0.53 if side else u < 0.47) & (t > 0.008) & (t < 0.992)
            if idx == 2:
                mask &= t > 0.795
            if k == "T":
                mask &= (t < 0.285) & (ii < 596)
            if k == "S" and idx == 3:
                mask &= (xy[:, 1] < 125) | (xy[:, 1] > 303)
            if k == "F" and idx == 3:
                mask &= (xy[:, 1] < 92) | (xy[:, 1] > 245)
            # A covered border is not a target. Reject the seam at the back of
            # the inner lock unless it belongs to the intended observed arc.
            mask &= d < (44 if k == "T" else 20)
            if not np.any(mask):
                continue
            nrm = normal[ii[mask]]
            want = np.sum(nrm * (target[ii[mask]] - xy[mask]), axis=1) * FRAMES[k][3]
            n3 = (nrm * [1, -1]) @ cam.axes[:2]
            basis_t = SPL(t[mask])[:, 1:-1]
            bu = u[mask, None]
            basis_u = np.column_stack([(1 - bu) * basis_t, bu * basis_t])
            jac = (basis_u[:, :, None] * n3[:, None, :]).reshape(len(want), -1)
            weight = 1 / np.sqrt(1 + (want / 5.0) ** 2)
            weight *= np.sqrt(260.0 / len(want)) * (0.53 if k == "T" else 1)
            yield j, jac * weight[:, None], want * weight


def correct(c, renderer, iterations=4):
    # Solve the two orthographic silhouettes jointly. Both sides share the
    # fitted result; a separate three-quarter view stays unseen by the solver.
    seed = c.copy()
    D = np.diff(np.eye(M), 2, axis=0)
    D3 = np.diff(np.eye(M), 3, axis=0)
    for _ in range(iterations):
        model = build([r for r in recipes(c) if r["id"].endswith(".L")])
        obs = [item for key in "FST" for item in observations(model, key, renderer)]
        for j in range(2):
            mats = [a for i, a, b in obs if i == j]
            vals = [b for i, a, b in obs if i == j]
            # Regularize both curvature variation and change from the
            # specified arch. Clamp the seam, the common pole and its tangent.
            for diff, amount, blend in [
                (D, 3.4, 0.155),
                (D3, 2.5, 0.28),
                (np.eye(M), 1.65, 0),
            ]:
                mats.append(
                    np.kron(np.eye(2), np.kron(diff[:, 1:-1], np.eye(3))) * amount
                )
                vals.append((amount * (diff @ ((1 - blend) * seed[j] - c[j]))).ravel())
            A, b = np.vstack(mats), np.concatenate(vals)
            step = np.linalg.solve(A.T @ A, A.T @ b).reshape(2, M - 2, 3)
            c[j, :, 1:-1] += 0.60 * step
            c[j, :, 1, 0] = np.maximum(c[j, :, 1, 0], 3.6)
            # The outer rail behind another surface has no direct screen
            # observation over that interval. Prefer its measured guide.
            if j == 0:
                c[0, 1, 5:14, 1] = 0.73 * seed[0, 1, 5:14, 1] + 0.27 * c[0, 1, 5:14, 1]
    # Ease the turn where the Y-directed part opens into the crown.
    # Preserve the descending tangent of the hooked inner boundary in profile.
    c[:, 1, 1, 2] += 1.45
    c[1, 1, 3:6, 2] -= [0.8, 1.8, 0.95]
    c[1, 0, -5:-1, 1] += [0.5, 1.75, 1.3, 0.5]
    # Roll the long ridge over a wider arc in profile, let the nearest
    # edge leave the part more gently before descending over the temple.
    c[1, 1, 2:8, 1] += 0.77 * np.array([-1.4, 3.5, 8, 9, 6, 2])
    c[1, 1, 2:7, 2] -= 0.77 * np.array([0.6, 1.8, 3.8, 3, 1.5])
    c[0, 0, :3, 2] += 0.77 * np.array([2.6, 1.5, 0.5])
    c[0, 0, 1:5, 1] += 0.77 * np.array([1.3, 1.3, 1, 0.5])
    c[0, 1, 2:6, 1] += 0.77 * np.array([-3.6, 1.4, 2.1, 0.8])
    return c


def clear_temples(c, head):
    # Cast from either temple, then solve for ONE smooth displacement of
    # the inner edge. Keep both tips and the front parting fixed.
    from scipy.optimize import minimize

    pair = build([r for r in recipes(c) if r["id"].startswith("BFrame")])
    coord = np.linspace(0, 1, 126)[:-1]
    coord -= 0.54 * np.sin(2 * np.pi * coord) / (2 * np.pi)
    begin, end = 4, 16
    gaps = []
    for sign, p in zip((1, -1), pair.values()):
        v = p.v[:-1]
        o = v.copy()
        o[:, 0] = sign * 200
        idx, d, _ = head.tree.intersect_ray_first(
            head.v, head.f, o, np.tile([-float(sign), 0, 0], (len(o), 1))
        )
        need = np.where(idx.ravel() >= 0, 200 - d.ravel() - sign * v[:, 0] + 0.95, -200)
        gaps.append(need.reshape(-1, 36).max(axis=1))
    rhs = np.max(gaps, axis=0)
    active = (coord > 0.21) & (coord < 0.82)
    mat = SPL(coord[active])[:, begin:end]
    reg = (
        np.eye(end - begin)
        + 12
        * np.diff(np.eye(M), 2, axis=0)[:, begin:end].T
        @ np.diff(np.eye(M), 2, axis=0)[:, begin:end]
    )
    fit = minimize(
        lambda a: 0.5 * a @ reg @ a,
        np.full(end - begin, 6.0),
        jac=lambda a: reg @ a,
        method="SLSQP",
        bounds=[(0, 14)] * (end - begin),
        constraints={
            "type": "ineq",
            "fun": lambda a: mat @ a - rhs[active],
            "jac": lambda a: mat,
        },
        tol=1e-8,
    )
    if not fit.success:
        raise RuntimeError(fit.message)
    c[0, 0, begin:end, 0] += fit.x
    return c


def footings(c):
    # A buried root on each side of the part. First rail follows the inner
    # shoulder, second rail enters the actual scalp at the same longitude.
    seam = c[0, 1, 0] - ORIGIN
    samples = [
        [0, seam[1] + 1.6, seam[2] + 1.2, 0, -68, 54, 5],
        [16, -89, 100, 18, -69, 52, 10],
        [41, -89, 93, 39, -66, 48, 14],
        [58, -80, 78, 57, -62, 34, 15],
        [75, -67, 58, 70, -58, 18, 13],
        [82, -61, 40, 78, -56, 7, 10],
        [90, -55, 17, 83, -55, 0, 7],
        [88, -52, -4, 88, -52, -4, 0],
    ]
    q = np.array(samples)
    for sign, side in ((1, ".L"), (-1, ".R")):
        edges = q[:, :6].reshape(-1, 2, 3).transpose(1, 0, 2) * [sign, 1, 1]
        yield dict(
            id="Root" + side,
            kind="hair_wall",
            steps=75,
            columns=16,
            edges_mm=(edges + ORIGIN).tolist(),
            depth_mm=q[:, 6].tolist(),
            color="#696d88",
        )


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


def review(out, locks, w=520):
    labels = {"F": "正面", "S": "侧面", "Q": "斜前", "T": "俯视"}
    titles = ["原始线稿", "二维描线", "三维黑白轮廓", "三维轮廓叠原稿"]
    gap, left, right = 10, 98, 22
    header, footer = 129, 74
    top0, top1 = round(0.282 * w), round(0.724 * w)
    width = left + 4 * w + 3 * gap + right
    height = header + 3 * (w + gap) + top1 - top0 + footer
    sheet = Image.new("RGB", (width, height), SHEET)
    d = ImageDraw.Draw(sheet)
    big = ImageFont.truetype("msyhbd.ttc", 35)
    title = ImageFont.truetype("msyhbd.ttc", 26)
    legend = ImageFont.truetype("msyh.ttc", 22)
    d.text(
        (left, 43), "夜希    /    中央发缝与脸侧双勾", font=big, anchor="lm", fill=DARK
    )
    violet = (133, 53, 164)
    for offset, colour, msg in [
        (865, ACC[0], "短束"),
        (1045, ACC[1], "长束"),
        (1220, ACC[1], "遮挡段推定"),
        (1488, violet, "三维实体投影"),
    ]:
        x = left + offset
        for lo, hi in [(0, 12), (21, 33), (42, 54)] if offset == 1220 else [(0, 54)]:
            d.line((x + lo, 44, x + hi, 44), fill=colour, width=4)
        d.text((x + 68, 43), msg, font=legend, anchor="lm", fill=DARK)
    for i, label in enumerate(titles):
        d.text(
            (left + i * (w + gap) + w // 2, header - 31),
            label,
            font=title,
            anchor="mm",
            fill=DARK,
        )
    # Separate inspection of the traced strokes over the full original ink.
    trace = Image.new("RGB", (2 * w + gap, 2 * w + gap), SHEET)
    r = Renderer()
    try:
        for i, (k, lab) in enumerate(labels.items()):
            y = header + i * (w + gap)
            d.text(
                (left // 2, y + ((top1 - top0) if k == "T" else w) // 2),
                lab,
                font=title,
                anchor="mm",
                fill=DARK,
            )
            x0, y0, a = WINDOW[k]
            with original(k) as art:
                raw = art.crop((x0, y0, x0 + a, y0 + a)).resize(
                    (w, w), Image.Resampling.LANCZOS
                )
            trace.paste(drawing(k, w), (i % 2 * (w + gap), i // 2 * (w + gap)))
            panels = [
                raw,
                drawing(k, w, False),
                render_lines(r, locks, k, w),
                render_lines(r, locks, k, w, True),
            ]
            for j, im in enumerate(panels):
                if k == "T":
                    im = im.crop((0, top0, w, top1))
                sheet.paste(im, (left + j * (w + gap), y))
    finally:
        r.close()
    d.text(
        (left, height - footer // 2),
        "四个视角均使用同一组发束。对照图隐藏了头模和两片发根内衬。",
        font=legend,
        anchor="lm",
        fill=DARK,
    )
    d.text(
        (width - right, height - footer // 2),
        "斜前图用于独立检查，俯视图只取发缝附近的走向。",
        font=legend,
        anchor="rm",
        fill=DARK,
    )
    sheet.save(out / "Review.png")
    trace.save(out / "Traces.png")


def deliver(out):
    from form3d import rig
    from form3d.character import infer
    from form3d.delivery import decode
    from form3d.playcheck import verify

    with Session(out / "Nyxie.f3d") as project:
        scene = project.project.scene(0)
        primary_names = [stem + side for stem in NAMES for side in (".L", ".R")]
        locks = {name: scene[name] for name in primary_names}
        hair = {name: scene[name] for name in [*primary_names, "Root.L", "Root.R"]}
        standalone = infer(hair)
        raw = rig.model(hair, standalone, rev=0)
        state = verify(decode(raw), hair, hair, standalone, {}, 0)
        review(out, locks)
        rig.output(out / "Nyxie-Curls.glb", raw)
        print(dict(out=str(out.resolve()), parts=list(hair), glb=state["state"]))


def make(out):
    if out.exists():
        raise FileExistsError("请指定新的输出目录，保留原工程。")
    host = dict(HEAD, meshes=["NX_Face", "NX_Eyes", "NX_Lids", "NX_Mouth"])
    head = build([host])["NX_Face"]
    r = Renderer()
    try:
        c = clear_temples(correct(fan(primary()), r), head)
    finally:
        r.close()
    locks = list(recipes(c))
    roots = list(footings(c))
    roles = dict(
        Hair=dict(parts=[row["id"] for row in locks], region="hair"),
        Roots=dict(parts=[row["id"] for row in roots], region="hair"),
    )
    out.mkdir(parents=True, exist_ok=False)
    with Session(out / "Nyxie.f3d") as project:
        project.execute(
            dict(
                op="create",
                sources=[host, *locks, *roots],
                design=dict(roles=roles, references=reference_views()),
            )
        )
    deliver(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="由夜希多视图原稿重建中缝和四束脸侧卷发"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    make(parser.parse_args().out)
