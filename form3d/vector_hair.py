"""Recover the visible, 2-D drawing from a HairLab colour-keyed line atlas.

The bitmap determines every contour and junction. The review annotations
are associated only *after* fitting. Units and thresholds are image pixels
at the Nyxie line-art scale (1254 px, approximately 3 px wide pen strokes).
"""

import json
import re
from collections import Counter
from itertools import combinations, pairwise
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import find_objects, gaussian_filter1d
from scipy.spatial import cKDTree

from .geometry import require

FORMAT = "form3d.hair-drawing.1"
FILLS = (None, "#edddfb", "#fff0d9", "#dceaff")
ARROWS = (None, "#ed1025", "#fb6900", "#123ddd")


def dil(a, n=1):
    return cv2.dilate(
        a.astype("uint8"), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (n * 2 + 1, n * 2 + 1))
    ).astype(bool)


def thin(mask):
    # Two-phase thinning. Only remove simple boundary pixels, retaining endpoints.
    data = mask.astype(np.uint8)
    kernel = np.array([[128, 1, 2], [64, 0, 4], [32, 16, 8]], np.float32)
    bits = (np.arange(256)[:, None] >> np.arange(8)) & 1
    n = bits.sum(1)
    p = (n >= 2) & (n <= 6) & (((bits == 0) & (np.roll(bits, -1, axis=1) == 1)).sum(1) == 1)
    a, b, c, d = bits[:, ::2].T.astype(bool)
    rules = [p & ~(a & b & c) & ~(b & c & d), p & ~(a & b & d) & ~(a & c & d)]
    while True:
        changed = False
        for rule in rules:
            code = cv2.filter2D(data, -1, kernel, borderType=cv2.BORDER_CONSTANT)
            dead = cv2.LUT(code, rule.astype(np.uint8)) & data
            if dead.any():
                data -= dead
                changed = True
        if not changed:
            break
    return data > 0


def chains(mask):
    skel = thin(mask)
    _h, w = mask.shape
    pixels = set(np.flatnonzero(skel.ravel()).tolist())

    def neighbors(i):
        x = i % w
        for d in [-w, w]:
            if i + d in pixels:
                yield i + d
        for s in [-1, 1]:
            if 0 <= x + s < w:
                if i + s in pixels:
                    yield i + s
                else:
                    for d in [-w, w]:
                        if i + d not in pixels and i + s + d in pixels:
                            yield i + s + d

    graph = {i: sorted(neighbors(i)) for i in sorted(pixels)}
    # A junction may occupy a cluster of adjacent skeleton pixels.
    node = {}
    centers = []

    def xy(i):
        return (i % w + 0.5, i // w + 0.5)

    for v, near in graph.items():
        if v in node or len(near) == 2:
            continue
        group = [v]
        node[v] = len(centers)
        for p in group:
            if len(near) > 2:
                for u in graph[p]:
                    if u not in node and len(graph[u]) > 2:
                        group.append(u)
                        node[u] = node[v]
        centers.append(np.mean([xy(p) for p in group], axis=0))
    seen = set()
    for start in [*node, *graph]:
        for v in graph[start]:
            if (start, v) in seen:
                continue
            if start not in node:
                node[start] = len(centers)
                centers.append(xy(start))
            a = node[start]
            path = [centers[a]]
            last = start
            while True:
                seen.update(((last, v), (v, last)))
                if v in node:
                    break
                path.append(xy(v))
                f, g = graph[v]
                last, v = v, (g if f == last else f)
            b = node[v]
            path.append(centers[b])
            if len(path) <= 4 and (a == b or len(graph[start]) == 1 or len(graph[v]) == 1):
                continue
            if a != b or len(path) > 6:
                yield a, b, np.array(path)


def cubic_fit(points, tol=0.46):
    # Fit a parametric cubic on chord length and split at the worst residual.
    p = points
    if len(p) < 4:
        return [[*p[0], *p[-1], *p[-1]]]
    u = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    u /= max(u[-1], 1e-8)
    B = np.stack([(1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u**3], 1)
    ctrl = np.linalg.lstsq(B[:, 1:3], p - B[:, [0, 3]] @ p[[0, -1]], rcond=None)[0]
    error = np.linalg.norm(B @ np.vstack([p[0], ctrl, p[-1]]) - p, axis=1)
    if error.max() < tol or len(p) < 6:
        return [[*ctrl.ravel(), *p[-1]]]
    k = np.clip(np.argmax(error), max(2, len(p) // 10), min(len(p) - 3, len(p) * 9 // 10))
    return cubic_fit(p[: k + 1], tol) + cubic_fit(p[k:], tol)


def fair(p, sigma=1.35):
    if len(p) < 5:
        return p
    if np.array_equal(p[0], p[-1]):
        a = gaussian_filter1d(p[:-1], sigma, axis=0, mode="wrap")
        return np.vstack([a, a[0]])
    n = len(p)
    x = np.vstack([2 * p[0] - p[:0:-1], p, 2 * p[-1] - p[-2::-1]])
    return gaussian_filter1d(x, sigma, axis=0)[n - 1 : 2 * n - 1]


def drawpath(p, tol=0.46):
    return "M" + fmt(p[0]) + "C" + " ".join(fmt(seg) for seg in cubic_fit(p, tol))


def fmt(x):
    return " ".join(str(round(float(xx), 2)) for xx in x)


def heads(color):
    edt = cv2.distanceTransform(color.astype("uint8"), cv2.DIST_L2, 5)
    _n, _l, stat, cent = cv2.connectedComponentsWithStats((edt > 3.1).astype("uint8"))
    for i, (x, y) in enumerate(cent[1:], 1):
        if stat[i, 4] < 3:
            continue
        x0 = max(0, int(x) - 30)
        y0 = max(0, int(y) - 30)
        iy, ix = np.nonzero(color[y0 : int(y) + 31, x0 : int(x) + 31])
        pts = np.column_stack([x0 + 0.5 + ix, y0 + 0.5 + iy])
        p = np.array([x + 0.5, y + 0.5])
        offset = p - pts
        dist = np.linalg.norm(offset, axis=1)
        tail = offset[(dist >= 13) & (dist < 25)]
        if not len(tail):
            continue
        tangent = tail.mean(0)
        if np.linalg.norm(tangent) < 9:
            continue
        tangent /= np.linalg.norm(tangent)
        pro = offset @ tangent
        if not (dist < 14).any():
            continue
        end = np.min(pro[dist < 14])
        if not -14 <= end <= -5:
            continue
        point = pts[(dist < 14) & (pro < end + 1)].mean(0)
        yield p, tangent, point


def bridge(ink, face, color):
    """Reconnect only interrupted strokes supported by an arrow crossing the gap."""
    wall = ink | face
    runs = list(chains(wall))
    degree = Counter(n for a, b, p in runs for n in (a, b))
    near = dil(color, 7)
    dark = dil(ink, 5)
    tips = []
    for a, b, p in runs:
        if len(p) < 6:
            continue
        for node, pts in ((a, p), (b, p[::-1])):
            x, y = pts[0].astype(int)
            if degree[node] != 1 or not near[y, x] or not dark[y, x]:
                continue
            v = pts[0] - pts[min(len(p) - 1, 9)]
            tips.append((pts[0], v / max(np.linalg.norm(v), 1e-6)))
    options = []
    for i, j in sorted(cKDTree([p for p, v in tips]).query_pairs(17)) if tips else []:
        p, u = tips[i]
        q, v = tips[j]
        d = np.linalg.norm(q - p)
        axis = (q - p) / max(d, 1e-6)
        if min(u @ axis, -v @ axis) > 0.70:
            x, y = ((p + q) / 2).astype(int)
            if not near[y, x]:
                continue
            options.append((d, i, j, [p, q], "bridge"))
    # At an arrow covering a pointed end, both edges travel forward.
    # Restore the taper only if both edges follow the same strip of pigment.
    corridor = dil(color, 5)
    for _, axis, tip in heads(color):
        candidates = []
        for i, (p, u) in enumerate(tips):
            d = np.linalg.norm(tip - p)
            if not (4 <= d < 47 and u @ axis > 0.62 and (tip - p) @ u > 0.77 * d):
                continue
            t = np.linspace(0, 1, 15)[:, None]
            curve = (1 - t) ** 2 * p + 2 * t * (1 - t) * (p + 0.52 * d * u) + t**2 * tip
            x, y = curve.T.astype(int)
            if (
                x.min() < 0
                or y.min() < 0
                or x.max() >= wall.shape[1]
                or y.max() >= wall.shape[0]
                or not corridor[y, x].all()
            ):
                continue
            candidates.append((d, i, curve))
        for (a, i, c), (b, j, e) in combinations(candidates, 2):
            if min(a, b) > 24:
                continue
            gap = abs((c[0] - e[0]) @ np.array([-axis[1], axis[0]]))
            if 2 < gap < 14:
                options.append(((a + b) * 0.07, i, j, np.vstack([c, e[-2::-1]]), "taper"))
    taken = set()
    patch = np.zeros_like(wall, dtype="uint8")
    repaired = []
    for cost, i, j, pts, kind in sorted(options, key=lambda a: a[0]):
        if i in taken or j in taken:
            continue
        coords = np.array(pts).astype("int32")
        cv2.polylines(patch, [coords], False, 1, thickness=1 if kind == "taper" else 2)
        if kind == "taper":
            # Blend into the pen width without rounding off the very tip.
            cv2.polylines(patch, [coords[:6], coords[-6:]], False, 1, thickness=2)
        taken.update((i, j))
        repaired.append({"kind": kind, "points": coords.tolist()})
    return patch > 0, repaired


def mask(im):
    r, g, b = im.astype(np.int16).transpose(2, 0, 1)
    hi = np.maximum(np.maximum(r, g), b)
    sat = hi - np.minimum(np.minimum(r, g), b)
    color = (sat > 94) & (hi > 152)
    ink = (hi < 161) & ((sat < 93) | (hi < 110))
    gray = (hi < 184) & (sat < 47)
    black = cv2.dilate((hi < 66).astype("uint8"), np.ones((5, 5), "uint8")) > 0
    face = gray & ~black
    ink &= ~face
    sample = sat < 84
    tone = np.where(sat < 9, 0, np.where((g > r + 1) & (b > r + 7), 3, np.where(r > b + 4, 2, 1)))
    arrow = np.where(b > r, 3, np.where(g - b > 0.24 * (r - b), 2, 1))
    tone = np.where(color, arrow, tone)
    vote = color | (sample & (hi > 219))
    return ink, face, tone, vote, color, arrow


def partition(im):
    ink, face, tone, vote, color, arrow = mask(im)
    patch, repairs = bridge(ink, face, color)
    wall = ink | face | patch
    # Separate distinct interiors across narrow openings before growing back to the strokes.
    distance = cv2.distanceTransform((~wall).astype("uint8"), cv2.DIST_L2, 5)
    z = np.zeros_like(distance, dtype=np.int32)
    for rad in (5.0, 3.0, 1.5, 0.0):
        _, group, stats, _ = cv2.connectedComponentsWithStats(
            (distance > rad).astype("uint8"), connectivity=4
        )
        found = np.bincount(group[z > 0], minlength=len(stats))
        ok = np.flatnonzero((found == 0) & (stats[:, 4] >= 9))
        ok = ok[ok > 0]
        mapping = np.zeros(len(stats), "int32")
        mapping[ok] = np.arange(len(ok)) + 1 + z.max()
        z += mapping[group]
    # Grow only across uninked pixels. Thin pen lines still block the flood.
    cross = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    z = z.astype("float32")
    for i in range(42):
        target = (~wall) & (z == 0)
        if not target.any():
            break
        spare = cv2.dilate(z, cross)
        target &= spare > 0
        if not target.any():
            break
        z[target] = spare[target]
    z = z.astype("int32")
    weights = np.where(color, 3.8, 1.0)
    hist = np.bincount(
        4 * z[vote] + tone[vote], weights=weights[vote], minlength=4 * (z.max() + 1)
    ).reshape(-1, 4)
    hist[:, 0] *= 0.52
    pal = hist.argmax(1)
    saturated = np.bincount((4 * z + arrow)[color], minlength=4 * (z.max() + 1)).reshape(-1, 4)
    blue = (
        (saturated[:, 3] > 20)
        & (saturated[:, 3] > 0.022 * hist.sum(1))
        & (hist[:, 0] > hist[:, 1] + hist[:, 2])
    )
    pal[blue] = 3
    pal[0] = 0
    pal[hist.sum(1) < 14] = 0
    ink, face = separate_ink(im, wall, color, patch)
    return ink, face, z, pal, repairs, color, arrow


def separate_ink(im, wall, color, patch):
    """Use local pen density to separate the grey underdrawing from hair.

    Keep dark red mixtures only when supported by a stroke. These pixels
    explain pen weight, but should not block the earlier region flood.
    """
    r, g, b = im.astype(np.int16).transpose(2, 0, 1)
    hi = np.maximum(np.maximum(r, g), b)
    gray = (hi < 184) & ((hi - np.minimum(np.minimum(r, g), b)) < 47)
    ink = wall | ((r < 181) & (g < 55) & (b < 79))
    deep = (hi < 43) | ((hi < 67) & (b > g + 11) & (b > r + 6))

    def within(a):
        return cv2.boxFilter(a.astype("float32"), -1, (13, 13), normalize=False)

    black = (within(deep) > 0.29 * within(ink)) & dil(deep, 5)
    face = gray & ~black
    ink &= ~face
    ink |= dil(color, 2) & cv2.morphologyEx(
        ink.astype("uint8"), cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    ).astype(bool)
    n, cc, stats, _ = cv2.connectedComponentsWithStats(ink.astype("uint8"))
    reliable = (np.bincount(cc[deep & ink], minlength=n) >= 3) | (stats[:, 4] > 130)
    face |= ink & ~reliable[cc] & gray
    ink &= reliable[cc]
    ink |= patch | (dil(patch, 8) & face)
    return ink, face & ~ink


def loops(mask, min_area, rad=1.4, tol=0.4, origin=(0, 0)):
    contours, _ = cv2.findContours(mask.astype("uint8"), cv2.RETR_TREE, cv2.CHAIN_APPROX_NONE)
    for contour in contours:
        if len(contour) < 5 or cv2.contourArea(contour) < min_area:
            continue
        p = contour[:, 0].astype(float) + 0.5 + origin
        path = np.vstack([p, p[:1]])
        yield drawpath(fair(path, rad), tol) + "Z"


def area_paths(z, pal):
    for i, box in enumerate(find_objects(z), 1):
        if pal[i] == 0 or box is None:
            continue
        parts = list(loops(z[box] == i, 6, 1.65, 0.54, (box[1].start, box[0].start)))
        if parts:
            yield i, "".join(parts)


def sample(labels, xy):
    x, y = xy.T.astype(int)
    return labels[y.clip(0, labels.shape[0] - 1), x.clip(0, labels.shape[1] - 1)]


def graph(ink, face, labels, regions):
    """Trace shared boundary strokes once, independent of the brush outline.

    Side labels are mode samples in image coordinates, where +y is down.
    The same id on both sides is legal for interior detail strokes.
    """
    nodes = {}
    edges = []
    width = cv2.distanceTransform((ink | face).astype("uint8"), cv2.DIST_L2, 5)
    for a, b, p in chains(ink | face):
        xy = fair(p)
        xy[[0, -1]] = p[[0, -1]]
        side = np.gradient(xy, axis=0)[:, ::-1] * [1, -1]
        side /= np.maximum(1e-6, np.linalg.norm(side, axis=1, keepdims=True))
        offset = (sample(width, xy) + 1.2)[:, None] * side

        def beside(pos):
            index = np.bincount(sample(labels, pos)).argmax()
            return regions[index]["id"] if index else None

        # Only keep strokes belonging to or touching hair.
        left, right = beside(xy + offset), beside(xy - offset)
        if not (left or right or sample(ink, p).mean() > 0.5):
            continue
        for n, pt in ((a, p[0]), (b, p[-1])):
            nodes.setdefault(n, {"xy": np.round(pt, 2).tolist(), "degree": 0})
            nodes[n]["degree"] += 1
        edges.append({"a": a, "b": b, "left": left, "right": right, "d": drawpath(xy, 0.55)})
    return {"nodes": {str(k): v for k, v in nodes.items()}, "edges": edges}


def annotate(locks, labels, regions):
    """Attach pre-existing HairLab annotations to the visible regions they cross.

    No new divider is drawn between directions. Do not span gaps between runs.
    """
    guides = {}
    for key, lock in locks.items():
        votes = Counter()
        for run in lock["visible"]:
            pts = np.asarray(run, dtype=float)
            for start, end in pairwise(pts):
                xy = np.linspace(start, end, max(1, int(np.linalg.norm(end - start))), endpoint=False)
                votes.update(sample(labels, xy).tolist())
        total = sum(votes.values())
        votes.pop(0, None)
        hits = [
            {"region": regions[num]["id"], "share": round(n / total, 3)} for num, n in votes.most_common()
        ]
        best = hits[0] if hits else None
        primary = best["region"] if best and best["share"] >= 0.30 else None
        if primary:
            regions[votes.most_common(1)[0][0]]["guides"].append(key)
        guides[key] = dict(lock, region=primary, overlaps=hits)
    return guides


def arrow_paths(color, arrow):
    # Classify connected pigments as a whole to keep antialiased arrow edges intact.
    _, cc = cv2.connectedComponents(color.astype("uint8"))
    counts = np.bincount((4 * cc + arrow)[color], minlength=4 * (cc.max() + 1)).reshape(-1, 4)
    dominant = counts.argmax(1)[cc]
    return [{"fill": ARROWS[k], "paths": list(loops(dominant == k, 5, 1.03, 0.38))} for k in (1, 2, 3)]


def trace(im, view):
    ink, face, z, pal, repairs, color, arrow = partition(im)
    vid = view["id"]
    regions = {
        i: {"id": f"{vid}-r{i}", "fill": FILLS[pal[i]], "d": path, "guides": []}
        for i, path in area_paths(z, pal)
    }
    lut = np.zeros(len(pal), dtype="int32")
    for i in regions:
        lut[i] = i
    labels = lut[z]
    structure = graph(ink, face, labels, regions)
    guides = annotate(view.get("locks", {}), labels, regions)
    return {
        "id": vid,
        "name": view["name"],
        "regions": list(regions.values()),
        "graph": structure,
        # Trace both edges of every stroke to preserve taper and pen weight.
        "strokes": list(loops(ink, 2, 1.4, 0.45)),
        "context": list(loops(face | (dil(face, 4) & ink), 2, 1.24, 0.45)),
        "arrows": arrow_paths(color, arrow),
        "repairs": repairs,
        "guides": guides,
        "contacts": view.get("contacts", []),
    }


def read_sheet(path, kind):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(data["format"] == kind and data["views"], f"需要非空的 {kind} 文件")
    ids = [v["id"] for v in data["views"]]
    require(
        len(set(ids)) == len(ids) and all(re.fullmatch("[A-Za-z0-9_-]+", s) for s in ids),
        "视角编号无效或重复",
    )
    return data


def extract(atlas_path, out):
    atlas = read_sheet(atlas_path, "hairlab.atlas.1")
    if out.exists():
        raise FileExistsError(17, "exists", str(out))
    views = []
    for view in atlas["views"]:
        path = atlas_path.parent / view["image"]
        im = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        require(im is not None and list(im.shape[1::-1]) == atlas["size"], f"线稿尺寸不符 {path}")
        views.append(trace(im[:, :, ::-1], view))
    sheet = {
        "format": FORMAT,
        "title": atlas.get("title", atlas_path.stem),
        "size": atlas["size"],
        "coordinates": "image_px",
        "annotation_source": atlas_path.name,
        "views": views,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as f:
        json.dump(sheet, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return {
        "out": str(out),
        "views": [
            {
                "id": v["id"],
                "regions": len(v["regions"]),
                "edges": len(v["graph"]["edges"]),
                "guides": len(v["guides"]),
                "matched": sum(bool(g["region"]) for g in v["guides"].values()),
                "contacts": len(v["contacts"]),
                "repairs": len(v["repairs"]),
            }
            for v in views
        ],
    }


def run(q):
    if q["op"] == "hair_vectorize":
        return extract(Path(q["atlas"]), Path(q["out"]))
    from .vector_sheet import redraw

    data = read_sheet(Path(q["source"]), FORMAT)
    return redraw(data, Path(q["out"]), Path(q["atlas"]) if q.get("atlas") else None)
