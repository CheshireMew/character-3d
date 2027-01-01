"""Publish standalone SVG drawings. A reference atlas is optional and is only used on the left."""

import os
from html import escape
from pathlib import Path
from urllib.parse import quote

from .validation import require
from .vector_paths import read_sheet


def paint(d, fill, width, attrs=""):
    color = escape(fill)
    return (
        f'<path {attrs} fill="{color}" stroke="{color}" stroke-width="{width}" '
        f'stroke-linejoin="round" fill-rule="evenodd" d="{escape(d)}"/>'
    )


def svg(size, v, inspect=False):
    w, h = size
    vid = v["id"]
    items = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
        f"<title>{escape(v['name'])} · 二维矢量发型</title>",
    ]

    def layer(name, content):
        items.append(f'<g id="{vid}-{name}" class="{name}">{content}</g>')

    fills = []
    for r in v["regions"]:
        attrs = f'id="{escape(r["id"])}"'
        if inspect:
            info = "　".join(f"{key} {v['guides'][key]['name']}" for key in r["guides"])
            attrs += f' data-info="{escape(info)}"'
        fills.append(paint(r["d"], r["fill"], 2.8, attrs))
    layer("fills", "\n".join(fills))
    layer("context", paint("".join(v["context"]), "#8b858f", 0.96))
    layer("strokes", paint("".join(v["strokes"]), "#211632", 0.98))
    if inspect:
        layer("arrows", "".join(paint("".join(g["paths"]), g["fill"], 0.79) for g in v["arrows"]))
        edges = "".join(escape(e["d"]) for e in v["graph"]["edges"])
        layer(
            "graph",
            f'<path d="{edges}" stroke="#175282" stroke-width="1.8" stroke-linecap="round" fill="none"/>',
        )
        marks = []
        for item in v["repairs"]:
            points = " ".join(f"{x + 0.5},{y + 0.5}" for x, y in item["points"])
            marks.append(
                f'<polyline points="{points}" stroke="#eb2158" stroke-width="5" '
                'stroke-linejoin="round" stroke-linecap="round" fill="none"/>'
            )
        layer("repairs", "".join(marks))
    return "\n".join([*items, "</svg>"])


def comparison(dest, reference, drawing, size):
    """Render only the serialized paths on the right, at the original resolution."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    w, h = size
    renderer = QSvgRenderer(drawing.encode("utf-8"))
    require(renderer.isValid(), "矢量路径无法载入")
    original = QImage(str(reference))
    require((original.width(), original.height()) == (w, h), f"对照图尺寸不符 {reference}")
    panel = QImage(2 * w + 4, h, QImage.Format_RGB32)
    panel.fill(Qt.white)
    painter = QPainter(panel)
    try:
        painter.setRenderHint(QPainter.Antialiasing)
        painter.drawImage(0, 0, original)
        painter.fillRect(w, 0, 4, h, Qt.lightGray)
        renderer.render(painter, QRectF(w + 4, 0, w, h))
    finally:
        painter.end()
    require(panel.save(str(dest), "PNG"), f"无法保存 {dest}")


def gallery(path, data, refs):
    tabs = []
    panels = []
    for v in data["views"]:
        vid = v["id"]
        name = escape(v["name"])
        src = quote(Path(os.path.relpath(refs[vid], path.parent)).as_posix(), safe="/")
        tabs.append(f'<button data-id="{vid}">{name}</button>')
        panels.append(
            f'<section id="{vid}" hidden>'
            f'<figure><figcaption>原始线稿</figcaption><img src="{src}" alt="{name}原稿"></figure>'
            f'<figure><figcaption>矢量重绘<a href="{vid}.svg">打开 SVG ↗</a></figcaption>'
            f"{svg(data['size'], v, True)}</figure></section>"
        )
    template = Path(__file__).with_name("vector_sheet.html").read_text(encoding="utf-8")
    return (
        template.replace("{{title}}", escape(data["title"]))
        .replace("{{tabs}}", "".join(tabs))
        .replace("{{panels}}", "\n".join(panels))
    )


def redraw(data, out, atlas_path=None):
    refs = {}
    if atlas_path:
        atlas = read_sheet(atlas_path, "hairlab.atlas.1")
        refs = {v["id"]: atlas_path.parent / v["image"] for v in atlas["views"]}
        require(
            atlas["size"] == data["size"]
            and all(v["id"] in refs and refs[v["id"]].is_file() for v in data["views"]),
            "对照线稿与矢量文件不匹配",
        )
    # Build the drawing entirely from the saved curves. No scene, GPU or original bitmap required.
    paths = {v["id"]: svg(data["size"], v) for v in data["views"]}
    outputs = [out / f"{k}.svg" for k in paths]
    if refs:
        outputs.extend([out / "index.html", *(out / f"{k}-compare.png" for k in paths)])
    for dest in outputs:
        if dest.exists():
            raise FileExistsError(17, "exists", str(dest))
    out.mkdir(parents=True, exist_ok=True)
    for vid, drawing in paths.items():
        with (out / f"{vid}.svg").open("x", encoding="utf-8") as f:
            f.write(drawing)
        if refs:
            comparison(out / f"{vid}-compare.png", refs[vid], drawing, data["size"])
    if refs:
        with (out / "index.html").open("x", encoding="utf-8") as f:
            f.write(gallery(out / "index.html", data, refs))
    return {"out": str(out), "files": [p.name for p in outputs]}
