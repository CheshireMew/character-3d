"""Vector plots of hair guides. Curves and branch junctions share the same projection."""

import html
from pathlib import Path

import numpy as np

from .designer_axis_types import NAMES
from .geometry import basis
from .serialization import b64, encode
from .validation import require

COLORS = {
    "front": "#d62c61",
    "temple": "#7751cb",
    "side": "#1378bc",
    "back": "#008878",
    "crown": "#c37014",
}
VIEWS = {
    "front": "正面",
    "three": "斜侧",
    "side": "右侧",
    "back": "背面",
    "left": "左侧",
    "top": "俯视",
}
ASSETS = Path(__file__).with_name("designer")


def selected(rows, keys):
    if not keys:
        return rows
    require(
        isinstance(keys, list) and all(isinstance(k, str) for k in keys),
        "isolate 需要轴线编号",
    )
    ids = set(keys)
    require(ids <= {r["id"] for r in rows}, "选取的轴线不存在")
    keep = []
    for r in rows:
        if r["id"] in ids or r["parent"] in ids:
            ids.add(r["id"])
            keep.append(r)
    return keep


def reference(image, frame):
    # Link the unchanged reference to the orthographic frame. Never bake lines into it.
    from PIL import Image

    require(frame, "叠加原稿需要 frame")
    with Image.open(image) as im:
        w, h = im.size
        mime = Image.MIME.get(im.format)
    require(
        mime in ("image/png", "image/jpeg", "image/webp") and max(w, h) <= 12000,
        "参考图应为 PNG、JPEG 或 WebP",
    )
    uri = b64(Path(image).read_bytes())
    return (w, h, "data:" + mime + ";base64," + uri)


def plot(rows, view, frame, ref=None):
    right, up, towards = basis(view)
    transform = np.array([right, -up])
    projected = [(row, np.asarray(row["samples"]) @ transform.T) for row in rows]
    all_points = (
        np.vstack([xy for _, xy in projected])
        if rows
        else np.array([[-145, -150], [145, 150]])
    )
    lo, hi = all_points.min(0), all_points.max(0)
    extent = max(35, float(max(hi - lo)))
    pad = extent * 0.046
    lo -= pad
    size = hi - lo + pad
    # Full-head views keep the whole registered drawing. Isolated locks
    # still get their own close crop without changing the calibration.
    if ref and extent * frame["pixelsPerMm"] >= 0.62 * max(ref[:2]):
        corner = -np.array(frame["origin"], dtype=float) / frame["pixelsPerMm"]
        opposite = corner + np.array(ref[:2]) / frame["pixelsPerMm"]
        far = np.maximum(opposite, lo + size)
        lo = np.minimum(corner, lo)
        size = far - lo
    scale = extent / 320
    w, h = np.round(1440 * size / size.max()).astype(int)
    box = " ".join(f"{v:.5f}" for v in [*lo, *size])
    parts = [
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="{box}" '
            f'data-view="{view}" data-scale="{scale:.6f}" fill="none" stroke-linecap="round" stroke-linejoin="round">'
        ),
        '<rect x="-10000" y="-10000" width="20000" height="20000" fill="white"/>',
    ]
    if ref:
        x, y = frame["origin"]
        s = frame["pixelsPerMm"]
        rw, rh, uri = ref
        parts.append(
            f'<image class="reference" x="{-x / s}" y="{-y / s}" width="{rw / s}" height="{rh / s}" opacity=".26" href="{uri}"/>'
        )

    def order(entry):
        return np.asarray(entry[0]["samples"]).mean(axis=0) @ towards

    # Draw junctions above all curves, including those at exactly the same depth.
    marks = []
    roots = []
    for row, xy in sorted(projected, key=order):
        group = row["group"]
        color = COLORS[group]
        name = html.escape(row["label"])
        meta = f'data-id="{row["id"]}" data-root="{row["root"]}" data-group="{group}"'
        sw = scale * (1.54, 1.23, 1.04)[min(row["level"], 2)]
        cutoff = row["showFrom"].get(view, 0)
        if cutoff:
            from .hair.geometry import arc

            end = np.searchsorted(arc(np.asarray(row["samples"])), cutoff)
            buried = "M" + " ".join(f"{x:.3f},{y:.3f}" for x, y in xy[: end + 1])
            parts.append(
                f'<path {meta} class="under" display="none" stroke="{color}" stroke-width="{sw:.3f}" stroke-dasharray="2 2" d="{buried}"/>'
            )
            xy = xy[end:]
        d = "M" + " ".join(f"{x:.3f},{y:.3f}" for x, y in xy)
        parts += [
            f'<g {meta}><title>{name}</title><path stroke="#fff" stroke-width="{sw + scale * 0.93:.3f}" d="{d}"/>',
            f'<path stroke="{color}" stroke-width="{sw:.3f}" d="{d}"/></g>',
        ]
        x, y = np.asarray(row["samples"][0]) @ transform.T
        if cutoff:
            meta += ' display="none"'
        if row["parent"]:
            marks.append(
                f'<circle {meta} class="junction" cx="{x:.3f}" cy="{y:.3f}" r="{2.23 * scale:.3f}" '
                f'stroke="{color}" stroke-width="{0.99 * scale:.3f}" fill="white"/>'
            )
        else:
            roots.append(
                f'<circle {meta} class="origin" cx="{x:.3f}" cy="{y:.3f}" r="{2.12 * scale:.3f}" '
                f'fill="{color}" stroke="white" stroke-width="{0.65 * scale:.3f}"/>'
            )
    return "".join(parts + roots + marks + ["</svg>"])


def page(plots, curves):
    style = (ASSETS / "hair_axes.css").read_text(encoding="utf8")
    js = (ASSETS / "hair_axes.mjs").read_text(encoding="utf8")
    dataset = {
        "plots": plots,
        "curves": [
            {k: c[k] for k in ("id", "label", "parent", "root", "group", "level")}
            for c in curves
        ],
        "groups": NAMES,
        "colors": COLORS,
        "views": VIEWS,
    }
    payload = encode(dataset).replace("<", r"\u003c")
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Form3D · 发束中轴</title><style>body{margin:0}" + style + "</style>"
        '<main id="axes"></main><script type="module">'
        + js
        + '\nmountAxes(document.getElementById("axes"),'
        + payload
        + ");</script></html>"
    )


def preview(curves, doc, q):
    rows = selected(curves, q.get("isolate"))
    out = Path(q["out"]) if "out" in q else None
    standalone = out and out.suffix.lower() == ".html"
    views = q.get(
        "views", ["front", "three", "side", "back", "top"] if standalone else ["front"]
    )
    require(
        isinstance(views, list)
        and views
        and all(v in VIEWS for v in views)
        and len(set(views)) == len(views),
        "请指定不重复的正交视图",
    )
    plots = {}
    for v in views:
        frame = doc.get({"back": "backFrame", "side": "sideFrame"}.get(v, "frame"))
        src = (
            q.get("backImage")
            if v == "back"
            else q.get("image")
            if v == "front"
            else q.get("sideImage")
            if v == "side"
            else None
        )
        plots[v] = plot(rows, v, frame, reference(src, frame) if src else None)
    if not out:
        return {"plots": plots, "groups": NAMES, "colors": COLORS, "views": VIEWS}
    require(
        standalone or (out.suffix.lower() == ".svg" and len(views) == 1),
        "请用 .html 或单视图 .svg",
    )
    content = page(plots, rows) if standalone else plots[views[0]]
    with out.open("x", encoding="utf8") as stream:
        stream.write(content)
    return {"out": str(out.resolve()), "views": views, "displayed": len(rows)}
