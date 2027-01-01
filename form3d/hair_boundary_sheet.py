"""Offline comparisons. References are opened only after geometry is complete."""

import json
import os
from pathlib import Path
from urllib.parse import quote

import numpy as np

from .correspondence_sheet import canvas, label, qt_offline, raster, stroke
from .validation import require
from .hair_boundary_io import edges, save
from .hair_tree_sheet import GRADIENTS, ramp
from .vector_sheet import comparison


def tones(left, right):
    p = (left + right) * 0.5
    delta = (left - right) * 0.5
    width = np.linalg.norm(delta, axis=1)
    t = np.linspace(0, 1, len(left))

    # Taper each stroke in the moving frame of the computed edges.
    def accent(start, end, u, v, thickness, color, alpha):
        ok = (t >= start) & (t <= end)
        if ok.sum() < 6:
            return ""
        x = np.linspace(0, 1, ok.sum())
        band = delta[ok]
        mid = p[ok] + band * (u + (v - u) * x)[:, None]
        w = band * np.sin(x * np.pi)[:, None] ** 0.92 * thickness
        return f'<path fill="{color}" fill-opacity="{alpha}" d="{edges(mid + w, mid - w)[2]}"/>'

    bits = accent(0.10, 0.92, -0.52, -0.74, 0.165, "#78599f", 0.16)
    if width.max() > 12:
        bits += accent(0.14, 0.78, 0.33, 0.56, 0.17, "#fffdfc", 0.72)
        bits += accent(0.32, 0.97, -0.72, -0.43, 0.044, "#5f3d86", 0.55)
    if width.max() > 26:
        bits += accent(0.11, 0.69, 0.65, 0.80, 0.047, "#ffffff", 0.85)
        bits += accent(0.57, 0.98, 0.12, 0.53, 0.028, "#734c9c", 0.48)
    return bits


def layers(view, coords):
    parts = {}
    for k in view["order"]:
        lock = view["locks"][k]
        c = lock["palette"]
        d = lock["d"]
        highlights = tones(*coords[k])
        parts[k] = (
            f'<g id="{k}" class="lock"><path class="body" d="{d}" fill="url(#{c})" stroke="#32213e" stroke-linejoin="round" stroke-width="2.92"/><g class="tone">{highlights}</g></g>'
        )
    return parts


def art(view, parts, size, context=None):
    defs = "".join(ramp(k, c) for k, c in zip(("lilac", "peach", "blue"), GRADIENTS.values()))
    back, face, over = context or ("", "", "")
    drawing = [back]
    for k in view["order"]:
        if face and view["locks"][k]["zone"] != "nape":
            drawing.append(face)
            face = ""
        drawing.append(parts[k])
    return canvas(*size, f"<defs>{defs}</defs>" + "".join(drawing) + face + over)


def sections(coords):
    left, right = coords
    idx = np.rint(np.linspace(0, len(left) - 1, 11)[1:-1]).astype(int)
    return " ".join(f"M{x:.2f} {y:.2f}L{u:.2f} {v:.2f}" for (x, y), (u, v) in zip(left[idx], right[idx]))


def diagram(view, coords, parts, root):
    """Follow one family from the fork to the finished occlusion."""
    locks = view["locks"]
    family = [root] + [k for k, s in locks.items() if s["parent"] == root]
    points = np.vstack([p for k in family for p in coords[k]])
    mid = (points.min(0) + points.max(0)) * 0.5
    side = max(np.ptp(points, axis=0)) * 1.12
    box = f"{mid[0] - side / 2:.1f} {mid[1] - side / 2:.1f} {side:.1f} {side:.1f}"
    ink, teal, orange = "#433959", "#00847d", "#d54e21"
    header = label(
        32,
        50,
        "夜希    /    " + view["name"] + "      " + root + "  " + locks[root]["name"],
        29,
        weight=700,
    )
    header += (
        label(994, 48, "左边界", 23, teal, 600)
        + label(1110, 48, "右边界", 23, orange, 600)
        + label(1226, 48, "虚线为主线", 23, ink)
    )
    header += '<path d="M32 78H1450" stroke="#dedbe6" stroke-width="2"/>'
    guides = []
    widths = []
    for i, k in enumerate(family):
        s = locks[k]
        color = ink if not i else "#9165bb"
        guides.append(stroke(s["guide"], color, 5))
        x, y = coords[k][0][0]
        guides.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="{color}"/>')
        widths.append(f'<path d="{s["d"]}" fill="#cfc3ed" fill-opacity=".30"/>')
        widths.append(stroke(sections(coords[k]), "#bbb6c9", 2.1))
        widths.append(stroke(s["guide"], ink, 2.6, "8 8"))
        widths.append(stroke(s["left"], teal, 4.5) + stroke(s["right"], orange, 4.5))
        x, y = coords[k][0][-1]
        guides.append(label(x + 9, y + 8, k, 28, color, 600))
    context = {
        k: part
        if k in family
        else f'<path fill="#f8f7fc" stroke="#d3ccdf" stroke-width="2.1" d="{locks[k]["d"]}"/>'
        for k, part in parts.items()
    }
    drawing = art(view, context, [side, side])
    body = drawing[drawing.index("<defs>") : drawing.rindex("</svg>")]
    for i, (title, panel) in enumerate(
        [("主线与分叉", "".join(guides)), ("补全左右边界", "".join(widths)), ("按前后顺序叠放", body)]
    ):
        x = 24 + 488 * i
        header += label(x + 230, 125, title, 24, ink, 600, "middle")
        header += (
            f'<svg x="{x}" y="145" width="460" height="460" overflow="hidden" viewBox="{box}">{panel}</svg>'
        )
    return canvas(1484, 628, header)


def publish(out, result, coords, references=None, portrait=None):
    require(portrait in (None, "nyxie"), "未知的人物示意图")
    size = result["size"]
    if portrait:
        from .nyxie_portrait import portrait as features

        require(
            size == [1254, 1254] and all(v["id"] in ("F", "Q", "S", "H", "B") for v in result["views"]),
            "夜希示意图需要配套视角与画幅",
        )
    out.mkdir(exist_ok=True, parents=True)
    ids = [v["id"] for v in result["views"]]
    require(ids and len(set(ids)) == len(ids) and all(x.isalnum() for x in ids), "视角编号有误")
    files = ["index.html", "Nyxie-Boundaries.json"] + [k + ".svg" for k in ids]
    refs = {}
    if references:
        for vid in ids:
            p = Path(references) / (vid + ".png")
            require(p.is_file(), f"缺少对照图 {p}")
            refs[vid] = p
            files.append(vid + "-compare.png")
    detail = next(((v, "B04") for v in result["views"] if portrait and "B04" in v["locks"]), None)
    if detail:
        files.append("fork.png")
    for name in files:
        require(not (out / name).exists(), f"{name} 已存在，请换一个输出目录")
    if refs or detail:
        _app = qt_offline()
    payload = {}
    for view in result["views"]:
        vid = view["id"]
        parts = layers(view, coords)
        drawing = art(view, parts, size)
        (out / (vid + ".svg")).write_text(drawing, encoding="utf-8")
        preview = art(view, parts, size, features(vid)) if portrait else drawing
        source = ""
        if vid in refs:
            comparison(out / (vid + "-compare.png"), refs[vid], preview, size)
            source = quote(Path(os.path.relpath(refs[vid], out)).as_posix(), safe="/")
        if detail and view is detail[0]:
            proof = diagram(view, coords, parts, detail[1])
            require(raster(proof).save(str(out / "fork.png"), "PNG"), "无法保存分叉示意")
        items = {
            k: {field: s[field] for field in ("guide", "name", "left", "right", "parent")}
            | {"sections": sections(coords[k])}
            for k, s in view["locks"].items()
        }
        payload[vid] = {"name": view["name"], "ref": source, "art": preview, "locks": items}
    save(out / "Nyxie-Boundaries.json", result)
    template = Path(__file__).with_name("hair_boundary.html").read_text(encoding="utf-8")
    content = json.dumps(
        {"views": payload, "size": size, "portrait": portrait}, ensure_ascii=False, separators=(",", ":")
    ).replace("<", "\\u003c")
    (out / "index.html").write_text(template.replace("@@DATA@@", content), encoding="utf-8")
