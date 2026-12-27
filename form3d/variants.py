"""Compare independent proposals under the same calibrated cameras. No implicit apply."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .editing import dependencies, edit_scene
from .geometry import Problem, fields, require
from .view import Camera


def font():
    for name in ("msyh.ttc", "NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, 16)
        except OSError:
            continue
    return ImageFont.load_default()


def same(x, y):
    return all(p is y[n] or (p.style == y[n].style and np.array_equal(p.v, y[n].v)
               and np.array_equal(p.shading, y[n].shading))
               for n, p in x.items())


def variants(db, renderer, q):
    target = Path(q["out"])
    require(target.suffix.lower() == ".png" and not target.exists(), "请使用新的 PNG 路径")
    choices = q["choices"]
    views = q.get("views", ["front", 45, "side"])
    require(isinstance(views, list) and 1 <= len(views) <= 36, "需要 1 至 36 个机位")
    require(isinstance(choices, list) and 1 <= len(choices) <= 20, "需要 1 至 20 个候选")
    base = q["base"]
    start = db.scene(base)
    names = q.get("only", list(start))
    require(isinstance(names, list) and names and set(names) <= start.keys(), "请选择可见部件")
    plans = [(start, dict(rev=base, label="基准"), None)]
    rejected = []
    for index, choice in enumerate(choices):
        try:
            fields(choice, "label edits rev")
            label = choice.get("label", str(index+1))
            require(isinstance(label, str) and label.strip(), "需要候选名称")
            require(("edits" in choice) != ("rev" in choice), "请选择 edits 或 rev")
            if "rev" in choice:
                scene = db.scene(choice["rev"])
                result, info = dict(rev=choice["rev"]), None
            else:
                edits = choice["edits"]
                scene, changes = edit_scene(start, edits)
                result = dict(edits=changes)
                info = dict(op="propose", label=label, edits=edits, reads=dependencies(start, edits))
            require(not any(same({n:scene[n] for n in names}, other) for other, _, _ in plans),
                    "与已有方案相同", "duplicate")
            plans.append((scene, dict(index=index, label=label, **result), info))
        except (Problem, KeyError, ValueError, IndexError, TypeError) as exc:
            rejected.append(dict(index=index, code=getattr(exc, "code", "invalid"),
                                 message=str(exc), **getattr(exc, "details", {})))
    require(len(plans) > 1, "没有可比较的候选", "no_candidates", rejected=rejected)
    frames = [{n: s[n] for n in names} for s, _, _ in plans]
    bounds = {(j, n): p for j, s in enumerate(frames) for n, p in s.items()}
    camera = q.get("camera", {})
    require("view" not in camera, "机位请用 views 指定")
    cameras = [Camera(dict(camera, view=v), bounds) for v in views]
    width = max(c.half[0]*2 for c in cameras)
    cameras = [Camera(dict(c.as_dict(), width_mm=float(width)), bounds) for c in cameras]
    w, h = cameras[0].size
    refs = q.get("references")
    require(refs is None or isinstance(refs, list) and len(refs) == len(views),
            "references 与 views 需一一对应，缺图填 null")
    count = len(plans) + int(refs is not None)
    require(count*(w+4)*len(views)*(h+4) <= 60_000_000, "请减小拼图尺寸或机位数量")
    changed_style = any(p.style != start[n].style for frame in frames for n, p in frame.items())
    mode = q.get("mode", "anime" if changed_style else "studio")
    require(not changed_style or mode == "anime", "比较不同绘制样式请选 anime")
    sheet = Image.new("RGB", (count*(w+4)-4, 36+len(views)*(h+4)-4), "#1d222a")
    draw, face = ImageDraw.Draw(sheet), font()
    labels = (["原画"] if refs is not None else [])+[r["label"] for _, r, _ in plans]
    for i, label in enumerate(labels):
        while label and draw.textlength(label, font=face) > w-12:
            label = label[:-1]
        draw.text((i*(w+4)+6, 6), label, font=face, fill="white")
    for j, cam in enumerate(cameras):
        y = 36+j*(h+4)
        if refs is not None and refs[j]:
            with Image.open(refs[j]) as ref:
                image = ImageOps.pad(ref.convert("RGB"), (w, h), color="#eeeeee")
                sheet.paste(image, (0, y))
        for col, frame in enumerate(frames, int(refs is not None)):
            sheet.paste(renderer.image(frame, cam, mode), (col*(w+4), y))
    with target.open("xb") as stream:
        sheet.save(stream, format="PNG")
    for i, (scene, result, info) in enumerate(plans, int(refs is not None)):
        if info is not None:
            result.update(db.save(base, scene, info))
        result["x"] = i*(w+4)
    return dict(head=db.head, base=base, path=str(target.resolve()), mode=mode,
                columns=[r for _, r, _ in plans], rejected=rejected,
                rows=[dict(y=36+i*(h+4), camera=c.as_dict()) for i, c in enumerate(cameras)])
