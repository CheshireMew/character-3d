"""Project-aware display and preview of editable hair panels."""
from dataclasses import replace
from pathlib import Path

import numpy as np

from .designer_hair_cage import faces
from .designer_panel_build import make
from .designer_panel_export import glb, obj
from .designer_panel_layout import (
    Panel as Panel,
)
from .designer_panel_layout import (
    join as join,
)
from .designer_panel_layout import (
    seam_gap as seam_gap,
)
from .designer_panel_layout import (
    settings as settings,
)
from .designer_panel_layout import (
    validate_flow as validate_flow,
)
from .designer_panel_layout import (
    value as value,
)
from .geometry import Part, basis
from .hair.geometry import length
from .serialization import b64
from .validation import require


def head_scene(db):
    from .designer_hair_frame import head_frame as _head

    scene = db.scene(db.head)
    center, scale = _head(scene)
    require(scale > 0, "当前工程没有头部素体")
    result = {}
    for key, p in scene.items():
        if key in ("head", "face", "scalp") or key.startswith(("head.", "face.")):
            result[key] = replace(p, v=(p.v - center) / scale)
    require(result, "当前工程没有头部网格")
    return result


def compare(model, frame, view, path, size):
    """Draw the registered orthographic projections of the actual triangles."""
    import skia

    require(frame and path, "对照需要参考图和对应视角标定")
    ref = skia.Image.MakeFromEncoded(skia.Data.MakeWithCopy(Path(path).read_bytes()))
    require(ref is not None, "无法读取参考图")
    right, up, normal = basis(view)
    matrix = np.array([right, -up]).T * frame["pixelsPerMm"]
    data = [(p, p.v @ matrix + frame["origin"]) for p in model.values()]
    allxy = np.vstack([xy for _, xy in data])
    low = allxy.min(0)
    high = allxy.max(0)
    span = max(high - low)
    require(span > 0, "投影为空")
    require(type(size) is int and 128 <= size <= 2048, "对照图边长无效")
    surface = skia.Surface(2 * size + 2, size)
    draw = surface.getCanvas()
    draw.clear(skia.ColorWHITE)
    scale = size / (span * 1.28)
    for i in range(2):
        draw.save()
        draw.translate((size + 2) * i, 0)
        draw.clipRect(skia.Rect.MakeWH(size, size))
        draw.translate(size * 0.5, size * 0.5)
        draw.scale(scale, scale)
        draw.translate(*(-0.5 * (low + high)))
        draw.drawImage(ref, 0, 0, skia.SamplingOptions(skia.FilterMode.kLinear))
        if i:
            region = skia.Path()
            links, triangles = [], []
            offset = 0
            for part, xy in data:
                a, b, c = xy[part.f].transpose(1, 0, 2)
                visible = part.f[
                    (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1])
                    < (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
                ]
                for tri in xy[visible]:
                    region.moveTo(*tri[0]).lineTo(*tri[1]).lineTo(*tri[2]).close()
                ne, cnt = np.unique(
                    np.sort(visible[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1),
                    axis=0,
                    return_counts=True,
                )
                links.append(ne[cnt == 1] + offset)
                triangles.append(part.f + offset)
                offset += len(part.v)
            draw.drawPath(region, skia.Paint(Color=0x5037C3B1, AntiAlias=True))
            edges = visible_edges(
                np.vstack([p.v for p, _ in data]),
                np.vstack(triangles),
                np.vstack(links),
                allxy,
                normal,
                scale * frame["pixelsPerMm"],
            )
            draw.drawPath(
                edges,
                skia.Paint(
                    Color=0xFF007472,
                    AntiAlias=True,
                    Style=skia.Paint.kStroke_Style,
                    StrokeWidth=2 / scale,
                ),
            )
        draw.restore()
    draw.drawRect(skia.Rect.MakeXYWH(size, 0, 2, size), skia.Paint(Color=0xFFBCC7CB))
    return bytes(surface.makeImageSnapshot().encodeToData())


def wire_view(cages, view, size):
    """Draw original cage perimeters with hidden-line removal via depth rays."""
    import skia

    right, up, normal = basis(view)
    vertices = []
    tris = []
    edges = []
    offset = 0
    for net in cages.values():
        vertices.append(net.vertices)
        tris.append(faces(net) + offset)
        for polys in (net.quads, net.triangles):
            links = np.stack([polys, np.roll(polys, -1, axis=1)], axis=2)
            edges.append(links.reshape(-1, 2) + offset)
        offset += len(net.vertices)
    v = np.vstack(vertices)
    f = np.vstack(tris)
    links = np.unique(np.sort(np.vstack(edges), axis=1), axis=0)
    xy = v @ np.array([right, -up]).T
    scale = 0.88 * size / max(np.ptp(xy, axis=0))
    xy = (xy - 0.5 * (xy.min(0) + xy.max(0))) * scale + size / 2
    surface = skia.Surface(size, size)
    canvas = surface.getCanvas()
    canvas.clear(skia.ColorWHITE)
    path = visible_edges(v, f, links, xy, normal, scale)
    canvas.drawPath(
        path,
        skia.Paint(
            Color=0xFF1C2934,
            Style=skia.Paint.kStroke_Style,
            StrokeWidth=max(0.8, size / 930),
            AntiAlias=True,
        ),
    )
    return bytes(surface.makeImageSnapshot().encodeToData())


def visible_edges(v, f, links, xy, normal, scale):
    """Hide contours occluded by nearer layers in the requested projection."""
    import skia

    path = skia.Path()
    tree = Part("cage", v, f).tree
    start = np.max(v @ normal) + 1.0
    for batch in range(0, len(links), 512):
        block = links[batch : batch + 512]
        a, b = v[block].transpose(1, 0, 2)
        n = max(4, int(np.ceil(max(length(b - a)) * scale / 2)))
        x = (
            a[:, None] + (b - a)[:, None] * ((np.arange(n) + 0.5) / n)[None, :, None]
        ).reshape(-1, 3)
        depth = start - x @ normal
        rays = np.tile(-normal, (len(x), 1))
        hit, dist, _ = tree.intersect_ray_first(v, f, x + depth[:, None] * normal, rays)
        visible = ((hit < 0) | (dist >= depth - 0.025)).reshape(-1, n)
        for edge, mask in zip(block, visible):
            t = np.flatnonzero(np.diff(np.r_[False, mask, False])).reshape(-1, 2) / n
            pt, tail = xy[edge]
            for i, j in t:
                path.moveTo(*(pt + i * (tail - pt))).lineTo(*(pt + j * (tail - pt)))
    return path


def panel_sheet(renderer, model):
    """Render individual panels in place after all neighbour corrections."""
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageFont

    from .designer_contours import contours

    size = 232
    cols = min(4, len(model))
    rows = (len(model) + cols - 1) // cols
    w, h = 2 * size + 18, size + 38
    page = Image.new("RGB", (cols * w + 2, rows * h + 2), "#dae0e5")
    pen = ImageDraw.Draw(page)
    try:
        font = ImageFont.truetype("arial.ttf", 17)
    except OSError:
        font = ImageFont.load_default()
    for i, (name, part) in enumerate(model.items()):
        lo, hi = part.bounds
        extent = max((hi - lo).max(), 1.0)
        duo = contours(
            renderer, {name: part}, {}, ["front", "side"], (hi + lo) / 2, extent, size
        )
        x, y = 2 + (i % cols) * w, 2 + (i // cols) * h
        pen.rectangle((x, y, x + w - 3, y + h - 3), fill="white")
        pen.text(
            (x + 14, y + 9),
            f"{i + 1:02}   {name.removeprefix('hair.')}",
            font=font,
            fill="#384856",
        )
        page.paste(duo, (x + 7, y + 32))
    buf = BytesIO()
    page.save(buf, format="PNG")
    return buf.getvalue()


def preview(db, curves, doc, q):
    from .designer_preview import review
    from .view import Renderer

    layout = doc.get("layout")
    require(layout, "请传 layout 或先保存发面方案")
    if "inner" in q:
        require("bob" in doc and q.get("mode") != "compare", "里层视图需要 bob 无色预览")
    if "solid" in q:
        require(q.get("mode") != "compare", "白模图请选择 contour 或 geometry 模式")
    outputs = {}
    for key, ext in (
        ("glb", ".glb"),
        ("cage", ".obj"),
        ("compare", ".png"),
        ("wire", ".png"),
        ("sheet", ".png"),
        ("inner", ".png"),
        ("solid", ".png"),
        ("out", ".png"),
    ):
        if key in q:
            target = Path(q[key])
            require(
                target.suffix.lower() == ext
                and not target.exists()
                and target.parent.is_dir()
                and target.resolve() not in outputs.values(),
                f"{key} 需要未使用的 {ext} 路径",
            )
            outputs[key] = target.resolve()
    head = head_scene(db) if q.get("head", "bob" in doc) else {}
    if "fit" in q:
        require("bob" not in doc, "参考线拟合需要独立的 cut 或手绘中轴")
        from .designer_axis_fit import refine

        require("surface" in layout, "多视角拟合需要曲面中轴")
        model, cages, result = refine(doc, q["fit"], head, q.get("sections", {}))
    else:
        model, cages, result = make(curves, layout, q.get("sections", {}), head, bob=doc.get("bob"))
    view = q.get("projection", "front")
    frame = doc.get({"front": "frame", "back": "backFrame", "side": "sideFrame"}[view])
    if frame:
        right, up, _ = basis(view)
        for p in result["panels"]:
            p["cutPixels"] = [
                np.round(
                    x @ np.array([right, -up]).T * frame["pixelsPerMm"]
                    + frame["origin"],
                    1,
                ).tolist()
                for x in p["forks"]
            ]
    contents = {}
    if "wire" in outputs:
        size = q.get("size", 900)
        require(type(size) is int and 128 <= size <= 2048, "网格图尺寸无效")
        contents["wire"] = wire_view(cages, view, size)
    if "compare" in outputs or q.get("mode") == "compare":
        contents["compare"] = compare(
            model, frame, view, q.get("image"), q.get("size", 820)
        )
    if "glb" in outputs:
        contents["glb"] = glb(model)
    if "cage" in outputs:
        contents["cage"] = obj(cages)
    params = {
        "views": q.get("views", ["front", "three", "side"]),
        "size": q.get("size", 720),
        "mode": q.get("mode", "contour"),
        "focus": "body",
        "inline": True,
    }
    if params["mode"] == "compare":

        require("sheet" not in outputs, "逐束检查图请选择 contour 或 geometry 模式")

        image = {"data": b64(contents['compare'])}
    else:
        require(params["mode"] in ("contour", "geometry"), "仅支持无色预览")
        renderer = Renderer()
        try:
            image = review(
                renderer, {**head, **model}, db.design(db.head) if head else {}, params
            )
            if "sheet" in outputs:
                contents["sheet"] = panel_sheet(renderer, model)
            if "solid" in outputs:
                from base64 import b64decode

                clay = image if params["mode"] == "geometry" else review(
                    renderer, {**head, **model}, db.design(db.head) if head else {},
                    dict(params, mode="geometry")
                )
                contents["solid"] = b64decode(clay["data"])
            if "inner" in outputs:
                from base64 import b64decode

                base = {"underlayer", "fringe.base", "fringe.L", "fringe.R", "nape"}
                inner = {k: p for k, p in model.items()
                         if k.removeprefix("hair.") in base or k.startswith(("hair.rim.", "hair.side."))}
                image_base = review(
                    renderer, {**head, **inner}, db.design(db.head) if head else {}, params
                )
                contents["inner"] = b64decode(image_base["data"])
                result["innerPanels"] = list(inner)
        finally:
            renderer.close()
    if "out" in outputs:
        from base64 import b64decode

        contents["out"] = b64decode(image["data"])
    else:
        result["image"] = image
    for key, path in outputs.items():
        with path.open("xb") as f:
            f.write(contents[key])
        result[key] = str(path)
    return result
