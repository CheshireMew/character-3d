"""Offline SVG plates and linked per-guide views for inferred 2-D curves."""

import json
import os
import re
from html import escape
from pathlib import Path

import numpy as np

from .correspondence_paths import ORDER, TITLES
from .validation import require
from .vector_sheet import svg

COLORS = ("#9A3AB5", "#2366CE", "#CE4719", "#007868", "#BF2769", "#6D48CD", "#94701B")
GRADES = {"strong": "较强", "likely": "候选", "tentative": "有歧义", "single": "未配对"}
TEXT = "#202439"
SUB = "#555C72"
VISIBLE = "#046C75"
GAP = "#ED4518"
OPEN = "#8546BD"


def stroke(d, color, width, dash=""):
    pattern = f' stroke-dasharray="{dash}"' if dash else ""
    return f'<path fill="none" stroke="{color}" stroke-width="{width:.2f}" stroke-linecap="round" stroke-linejoin="round"{pattern} d="{d}"/>'


def line(x, y, end):
    return f'<path d="M{x} {y}H{end}" stroke="#e5e4ee" stroke-width="2"/>'


def label(x, y, txt, size=27, col=TEXT, weight=500, anchor="start"):
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-family="Microsoft YaHei" font-size="{size}" font-weight="{weight}" fill="{col}">{escape(txt)}</text>'


def canvas(w, h, inside):
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><rect fill="white" width="{w}" height="{h}"/>{inside}</svg>'


def subject(size, view):
    base = svg(size, view)
    return base[base.index("<g ") : base.rindex("</svg>")]


def backdrop(size, view, fade):
    return (
        subject(size, view) + f'<rect width="{size[0]}" height="{size[1]}" fill="white" opacity="{fade}"/>'
    )


def trace(pieces, width, fixed=None, after=True):
    halo = []
    marks = []
    for p in pieces:
        kind = p["kind"]
        if not after and kind != "visible":
            continue
        color = fixed or (VISIBLE if kind == "visible" else GAP if kind == "gap" else OPEN)
        dash = "" if kind == "visible" else f"{width * 1.4:.1f} {width * 1.5:.1f}"
        if not fixed and kind == "gap":
            dash = ""
        halo.append(stroke(p["d"], "white", width * 1.52, dash))
        marks.append(stroke(p["d"], color, width, dash))
    return "".join(halo + marks)


def overview(sheet, result, tracks):
    size = sheet["size"]
    obs = result["observations"]
    byid = {v["id"]: v for v in sheet["views"]}
    x0 = 294
    step = 364
    w = x0 + step * 5 + 22
    s = label(32, 60, "夜希  /  五视图发束对应", 41, TEXT, 700)
    s += stroke(f"M{w - 550} 48h64", TEXT, 7) + label(w - 463, 57, "可见走向", 25, SUB)
    s += stroke(f"M{w - 301} 48h64", TEXT, 7, "12 12") + label(w - 213, 57, "遮挡推算", 25, SUB)
    s += line(30, 93, w - 30)
    for j, k in enumerate(ORDER):
        view = byid[k]
        x = x0 + j * step
        s += label(x + step / 2, 145, view["name"], 29, TEXT, 700, "middle")
        art = backdrop(size, view, 0.58)
        scale = (step - 12) / size[0]
        for i, t in enumerate(tracks):
            for key in t["members"]:
                if obs[key]["view"] != k:
                    continue
                art += trace(obs[key]["pieces"], 5.1 / scale, COLORS[i])
        s += f'<g transform="translate({x + 6},166) scale({scale})">{art}</g>'
    s += label(36, 331, "同色为同束候选", 28, TEXT, 700)
    s += label(36, 380, "空缺表示未配对", 24, SUB)
    for i, t in enumerate(tracks):
        y = 536 + i * 67
        color = COLORS[i]
        s += line(30, y, w - 30)
        s += f'<circle fill="{color}" cx="45" cy="{y + 34}" r="10"/>'
        name = obs[t["members"][0]]["name"]
        s += label(70, y + 44, name, 26, TEXT, 700) + label(
            277, y + 43, GRADES[t["grade"]], 22, SUB, 400, "end"
        )
        for j, k in enumerate(ORDER):
            key = next((key for key in t["members"] if obs[key]["view"] == k), "")
            s += label(
                x0 + j * step + step / 2, y + 45, key or "—", 31, color if key else "#C9CDDA", 700, "middle"
            )
    return canvas(w, 554 + 67 * len(tracks), s)


def window(guide, size):
    # Focus on the actual break, with enough visible curve on both sides.
    p = np.array(guide["visible"][0][-1])
    q = np.array(guide["visible"][1][0])
    mid = (p + q) * 0.5
    pts = np.vstack(guide["visible"])
    length = float(np.clip(np.ptp(pts, axis=0).max() + 72, 292, 452))
    center = 0.75 * mid + 0.25 * (pts.min(0) + pts.max(0)) * 0.5
    return np.clip(center - length * 0.5, 0, np.asarray(size) - length), length


def detail(sheet, result, examples):
    obs = result["observations"]
    size = sheet["size"]
    byid = {v["id"]: v for v in sheet["views"]}
    step = 498
    left = 142
    w = left + len(examples) * step + 20
    s = label(27, 58, "被遮挡的走向", 37, TEXT, 700)
    offset = w - 758
    for i, (title, color) in enumerate((("可见段", VISIBLE), ("断口补线", GAP), ("发根或发梢推测", OPEN))):
        x = offset + i * 223
        s += stroke(f"M{x} 46h54", color, 7, "11 12" if i == 2 else "")
        s += label(x + 72, 54, title, 24, SUB)
    s += line(26, 90, w - 26)
    for j, key in enumerate(examples):
        a = obs[key]
        v = byid[a["view"]]
        x = left + j * step
        s += label(x + step / 2, 143, f"{key}   {v['name']} · {a['name']}", 27, TEXT, 700, "middle")
        corner, span = window(v["guides"][key], size)
        scale = 460 / span
        for row in range(2):
            y = 168 + row * 480
            if not j:
                s += label(24, y + 230, "补全后" if row else "原可见段", 27, TEXT, 700)
            # Use a clipped SVG viewport, rendered separately for the raster proof.
            art = backdrop(size, v, 0.52) + trace(a["pieces"], 6.6 / scale, after=bool(row))
            art = re.sub(r' id="[^"]+"', "", art)
            s += f'<svg x="{x + 19}" y="{y}" width="460" height="460" overflow="hidden" viewBox="{corner[0]} {corner[1]} {span} {span}">{art}</svg>'
        gap = next(p for p in a["pieces"] if p["kind"] == "gap")
        note = "两端切线推算" if not gap["ref"] else "参考 " + gap["ref"] + " 的可见走向"
        s += label(x + step / 2, 1173, note, 25, SUB, 500, "middle")
    return canvas(w, 1214, s)


def raster(doc):
    """Qt supports root viewBoxes. Render nested crop viewports individually."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    nested = re.compile(
        r'<svg x="([\d.]+)" y="([\d.]+)" width="460" height="460" overflow="hidden" viewBox="([^"]+)">(.*?)</svg>',
        re.DOTALL,
    )
    root = QSvgRenderer(nested.sub("", doc).encode("utf-8"))
    require(root.isValid(), "无效的二维对比图")
    output = QImage(root.defaultSize(), QImage.Format_RGB32)
    output.fill(Qt.white)
    p = QPainter(output)
    try:
        p.setRenderHint(QPainter.Antialiasing)
        root.render(p)
        for x, y, bbox, inside in nested.findall(doc):
            part = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{bbox}" width="460" height="460">{inside}</svg>'
            p.save()
            rect = QRectF(float(x), float(y), 460, 460)
            p.setClipRect(rect)
            QSvgRenderer(part.encode("utf-8")).render(p, rect)
            p.restore()
    finally:
        p.end()
    return output


def qt_offline():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtGui import QFontDatabase, QGuiApplication

    app = QGuiApplication.instance() or QGuiApplication(["Form3D"])
    if "Microsoft YaHei" not in QFontDatabase.families():
        for filename in ("msyh.ttc", "msyhbd.ttc"):
            path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / filename
            if path.exists():
                QFontDatabase.addApplicationFont(str(path))
    return app


def publish(sheet, result, out, highlights, examples):
    obs = result["observations"]
    table = {t["id"]: t for t in result["tracks"]}
    if not highlights:
        highlights = [t["members"][0] for t in table.values() if t["grade"] == "strong"][:5]
    if not examples:
        examples = [k for k, a in obs.items() if any(p["kind"] == "gap" for p in a["pieces"])][:3]
    require(0 < len(highlights) <= len(COLORS) and all(k in obs for k in highlights), "高亮编号无效")
    require(
        2 <= len(examples) <= 5
        and all(k in obs and any(p["kind"] == "gap" for p in obs[k]["pieces"]) for k in examples),
        "请选择 2 到 5 条含断口的走向",
    )
    selected = [table[obs[k]["track"]] for k in highlights]
    drawings = {
        "correspondence": overview(sheet, result, selected),
        "completion": detail(sheet, result, examples),
    }
    _app = qt_offline()
    images = {key: raster(doc) for key, doc in drawings.items()}
    bases = {v["id"]: subject(sheet["size"], v) for v in sheet["views"]}
    meta = {
        "data": result,
        "bases": bases,
        "names": {v["id"]: v["name"] for v in sheet["views"]},
        "zones": TITLES,
        "grades": GRADES,
        "focus": [t["id"] for t in selected],
        "palette": COLORS,
        "examples": examples,
    }
    page = Path(__file__).with_name("correspondence.html").read_text(encoding="utf-8")

    def pack(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    html = page.replace("{{payload}}", pack(meta).replace("<", r"\u003c"))
    files = {"index.html": html, "Nyxie-Links.json": pack(result)}
    files.update({name + ".svg": doc for name, doc in drawings.items()})
    out.mkdir(exist_ok=True, parents=True)
    for name in [*files, *(k + ".png" for k in images)]:
        dest = out / name
        if dest.exists():
            raise FileExistsError(17, "exists", str(dest))
    for name, content in files.items():
        with (out / name).open("x", encoding="utf-8") as f:
            f.write(content)
    for name, im in images.items():
        require(im.save(str(out / (name + ".png"))), "无法保存发束对比图")
