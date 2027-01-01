"""Redraw visible hair from the inferred 2-D family curves and contour paths."""

import json
import os
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter1d, minimum_filter1d

from .correspondence_sheet import canvas, label, line, qt_offline, raster, stroke
from .validation import require
from .hair_paths import directions, flatten, length, mask_paths, resample, sample
from .vector_paths import drawpath, fair, read_sheet
from .vector_sheet import comparison, paint

GRADIENTS = {
    "#edddfb": ("#c0a6e1", "#f1e7ff", "#e7d7fb", "#d2bbed", "#bc9ddb"),
    "#fff0d9": ("#dab3cb", "#fff0e3", "#ffe6dd", "#f4cfd6", "#d7accb"),
    "#dceaff": ("#9788bf", "#c6cef0", "#d1dafa", "#b5bee9", "#9086cc"),
}


def ramp(key, colors):
    stops = "".join(f'<stop offset="{p}%" stop-color="{c}"/>' for p, c in zip((0, 23, 42, 77, 100), colors))
    return f'<linearGradient x1="0" x2="0" y1="0" y2="1" id="{key}">{stops}</linearGradient>'


def ribbon(curve, normal, radius, offset, color, opacity):
    mid = curve + normal * offset[:, None]
    width = normal * radius[:, None]
    ring = np.vstack((mid - width, (mid + width)[::-1]))
    d = drawpath(fair(np.vstack([ring, ring[0]]), 1.18), 0.32) + "Z"
    return f'<path d="{d}" fill="{color}" fill-opacity="{opacity}"/>'


def brush(lock, layout, clear):
    # Only paint where a flow has visible support. Clip the brush width to
    # the local pen boundary; a shared root is painted only by its owner.
    p = resample(next(flatten(lock["d"])), 2.25)
    room = sample(clear, p)
    members = [layout.guides[k] for k in lock["members"]]
    distance = np.minimum.reduce([a.tree.query(p)[0] for a in members])
    available = (room > 3.2) & (distance < room + 9)
    cuts = np.flatnonzero(np.diff(np.r_[False, available, False])).reshape(-1, 2)
    lines = []
    for i, j in cuts:
        if j - i < 13:
            continue
        xy = p[i:j]
        span = length(xy)
        normal = directions(xy)[:, ::-1] * [1, -1]
        t = np.linspace(0, 1, j - i)
        env = np.sin(t * np.pi) ** 0.76
        half = np.minimum(gaussian_filter1d(minimum_filter1d(room[i:j], 7), 5), room[i:j])
        radius = np.minimum(half * 0.36, 14) * env
        strength = max(0.32, min(1, span / 180))
        if span > 55:
            lines.append(
                ribbon(xy, normal, radius * 0.83, -half * 0.26, "#fffaf8", round(0.59 * strength, 2))
            )
        if span > 93:
            lines.append(ribbon(xy, normal, radius * 0.095, -half * 0.69, "#fffdfb", 0.86))
        lines.append(
            ribbon(
                xy,
                normal,
                np.minimum(radius * 0.18, 1.2 * env),
                half * 0.47,
                "#5d3d93",
                round(0.52 * strength, 2),
            )
        )
    return "".join(lines)


def illustration(layout, tree):
    size = layout.size
    w, h = size
    v = layout.view
    ident = v["id"]
    tones = {f: f"{ident}-tone-{i}" for i, f in enumerate(GRADIENTS)}
    defs = "".join(ramp(tones[k], colors) for k, colors in GRADIENTS.items())
    cells = []
    for r in v["regions"]:
        by_flow = defaultdict(int)
        for key in r["guides"]:
            lock_id = tree["owner"][key]
            by_flow[tree["locks"][lock_id]["family"]] += len(layout.guides[key].xy)
        c = tones[r["fill"]]
        attrs = f'id="{r["id"]}"'
        if by_flow:
            owner = max(by_flow, key=by_flow.get)
            attrs += f' data-family="{owner}"'
        cells.append(paint(r["d"], f"url(#{c})", 2.8, attrs))
    ink = paint("".join(v["strokes"]), "#30213e", 0.83)
    context = paint("".join(v["context"]), "#87818e", 0.94)
    boundary = layout.ink.copy()
    mask_paths(boundary, v["context"], 1)
    clear = cv2.distanceTransform(((layout.labels > 0) & (boundary == 0)).astype("uint8"), cv2.DIST_L2, 5)
    locks = tree["locks"]

    def layer(key):
        lock = locks[key]
        marks = brush(lock, layout, clear)
        subs = "".join(layer(child) for child in lock["children"])
        return f'<g id="lock-{key}" data-guides="{" ".join(lock["members"])}">{marks}{subs}</g>'

    layers = "".join(layer(k) for k, l in locks.items() if not l["parent"])
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
        f'<defs>{defs}</defs><g class="surfaces">{"".join(cells)}</g><g class="families">{layers}</g>'
        f'<g class="reference">{context}</g><g class="ink">{ink}</g></svg>'
    )


TEAL = "#00766e"
RED = "#d04023"
PURPLE = "#7348bc"
DARK = "#222039"
GREY = "#68627A"


def spot(p, c, r):
    return f'<circle cx="{p[0]}" cy="{p[1]}" r="{r}" fill="{c}" stroke="white" stroke-width="{0.48 * r}"/>'


def inspect(tree, links, selection):
    obs = links["observations"]
    root = selection if isinstance(selection, str) else selection[0]
    lock = tree["locks"][tree["owner"][root]]
    members = lock["members"]
    shots = []
    dots = []

    def add(d, c, dash=False):
        shots.append((d, c, dash))

    if isinstance(selection, list):
        require(len(selection) == 2, "交叉示例需要两条走向")
        hit = next((c for c in tree["crossings"] if set(c["pair"]) == set(selection)), None)
        require(hit, "原标注里没有这对遮挡")
        title = "前后遮挡"
        first, second = hit["over"], hit["under"]
        names = [(first, TEAL), ("遮住", GREY), (second, PURPLE)]
        for k, c in ((second, PURPLE), (first, TEAL)):
            for p in obs[k]["pieces"]:
                if p["kind"] == "visible":
                    add(p["d"], c)
    elif len(members) > 1:
        title = "同一束里的走向"
        names = [(" + ".join(members), TEAL)]
        for k in members:
            for p in obs[k]["pieces"]:
                if p["kind"] == "visible":
                    add(p["d"], PURPLE, True)
        add(lock["d"], TEAL)
    else:
        family = [
            lock,
            *[item for item in tree["locks"].values() if item["family"] == lock["id"] and item["parent"]],
        ]
        family.sort(key=lambda s: (s["depth"], s.get("join", [0, 0])[1]))
        nested = any(l["depth"] > 1 for l in family)
        title = "子束再次分叉" if nested else "主束分叉"
        names = []
        for j, l in enumerate(family):
            tone = [TEAL, RED, PURPLE, "#cc7c0c"][min(j, 3)]
            if j:
                names.append(("→" if nested or j == 1 else "和", GREY))
            names.append((l["id"], tone))
            add(l["d"], tone)
            if j:
                dots.append((l["join"], tone))
    pts = np.vstack([next(flatten(d)) for d, c, ds in shots])
    span = float(np.ptp(pts, axis=0).max() * 1.16)
    corner = (pts.min(0) + pts.max(0) - span) * 0.5
    pen = span * 0.013
    marks = []
    for d, c, ds in shots:
        if ds:
            marks.append(stroke(d, c, pen * 0.46, f"{pen * 0.97} {pen * 1.19}"))
        else:
            marks.append(stroke(d, "#ffffff", pen * 1.66))
            marks.append(stroke(d, c, pen))
    marks.extend(spot(pt, c, pen * 1.22) for pt, c in dots)
    return title, names, corner, span, "".join(marks)


def examples_page(arts, trees, links, examples):
    width = 32 + 484 * len(examples)
    s = label(27, 57, "夜希  /  发束关系", 39, DARK, 700)
    if len(examples) > 1:
        s += label(width - 28, 54, "虚线表示原有走向，圆点表示推算的分叉位置", 24, GREY, 400, "end")
    s += line(28, 90, width - 28)
    for i, example in enumerate(examples):
        key = example if isinstance(example, str) else example[0]
        vid = links["observations"][key]["view"]
        tree = trees[vid]
        title, names, corner, span, marks = inspect(tree, links, example)
        x = 28 + 484 * i
        cx = x + 230
        s += label(cx, 146, title, 33, DARK, 700, "middle")
        s += label(cx, 187, tree["name"], 24, GREY, 400, "middle")
        art = arts[vid]
        art = art[art.index("<defs>") : art.rindex("</svg>")]
        # Keep ids distinct when two crops show the same view.
        art = (
            art.replace(f'id="{vid}-', f'id="p{i}-{vid}-')
            .replace(f"url(#{vid}-", f"url(#p{i}-{vid}-")
            .replace('id="lock-', f'id="p{i}-lock-')
        )
        s += f'<svg x="{x}" y="216" width="460" height="460" overflow="hidden" viewBox="{corner[0]} {corner[1]} {span} {span}">{art}<rect fill="#fff" opacity=".64" width="{links["size"][0]}" height="{links["size"][1]}"/>{marks}</svg>'
        dx = 79
        for j, (name, c) in enumerate(names):
            s += label(cx + dx * (j - (len(names) - 1) / 2), 735, name, 32, c, 700, "middle")
    return canvas(width, 778, s)


def publish(layouts, result, links, out, atlas_path, examples):
    atlas = read_sheet(atlas_path, "hairlab.atlas.1")
    refs = {v["id"]: atlas_path.parent / v["image"] for v in atlas["views"]}
    require(
        result["size"] == atlas["size"] and all(k in refs and refs[k].exists() for k in layouts),
        "需要同尺寸的五视图原稿",
    )
    trees = {v["id"]: v for v in result["views"]}
    outputs = ["index.html", "Nyxie-Tree.json"]
    for key in layouts:
        outputs.extend([f"{key}.svg", f"{key}-compare.png"])
    if examples:
        outputs.extend(["relations.svg", "relations.png"])
    for name in outputs:
        if (out / name).exists():
            raise FileExistsError(17, "exists", str(out / name))
    _app = qt_offline()
    arts = {key: illustration(l, trees[key]) for key, l in layouts.items()}
    docs = {key + ".svg": art for key, art in arts.items()}
    if examples:
        docs["relations.svg"] = examples_page(arts, trees, links, examples)

    def pack(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    docs["Nyxie-Tree.json"] = pack(result)
    page = Path(__file__).with_name("hair_tree.html").read_text(encoding="utf-8")
    names = {
        k: {"name": a["name"], "lines": [p["d"] for p in a["pieces"] if p["kind"] == "visible"]}
        for k, a in links["observations"].items()
    }
    relative = {k: quote(Path(os.path.relpath(p, out)).as_posix(), safe="/") for k, p in refs.items()}
    payload = {
        "trees": trees,
        "names": names,
        "arts": arts,
        "refs": relative,
        "examples": examples,
        "tracks": {t["id"]: t for t in links["tracks"]},
    }
    docs["index.html"] = page.replace("{{payload}}", pack(payload).replace("<", r"\u003c"))
    out.mkdir(parents=True, exist_ok=True)
    for name, content in docs.items():
        with (out / name).open("x", encoding="utf-8") as f:
            f.write(content)
    if examples:
        require(raster(docs["relations.svg"]).save(str(out / "relations.png")), "无法保存发束示例")
    for key, art in arts.items():
        comparison(out / f"{key}-compare.png", refs[key], art, result["size"])
