"""Side-by-side base review. Rendering never creates revisions or temporary projects."""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .character import infer, prepare
from .character_materials import painted
from .geometry import basis
from .validation import fields, positive, require, vec
from .performance import pose_scene, skeleton
from .sources import build
from .review_layers import font
from .camera import Camera

VIEWS = {"front": "正面", "three": "45°", "side": "侧面", "back": "背面", "top": "俯视", "left": "左侧"}
LABELS = {
    "sick-head": "Sick",
    "victoria-head": "Victoria Rubin",
    "iris-head": "Iris",
    "sick": "Sick   /   原配服装",
    "siroino": "SiroinoSotai   /   PC",
}


def compare(q, renderer):
    out = Path(q["out"]).resolve()
    require(out.suffix.lower() == ".png" and out.parent.is_dir(), "请指定已有目录中的 PNG 文件")
    require(not out.exists(), "对照图已存在，请换用新文件名", "exists")
    sources = q["sources"]
    require(isinstance(sources, list) and 1 <= len(sources) <= 8, "sources 需要 1 至 8 个底模")
    shots = q.get("shots", [{"view": v} for v in ("front", "three", "side")])
    require(isinstance(shots, list) and 1 <= len(shots) <= 8, "shots 需要 1 至 8 个视角")
    size = q.get("size", 320)
    require(type(size) is int and 96 <= size <= 768, "每格边长需要 96 至 768 像素")
    mode = q.get("mode", "anime")
    require(mode in ("material", "anime", "clay", "studio"), "使用 material、anime、clay 或 studio")
    width = len(shots) * size
    camera = q.get("camera", {})
    fields(camera, "center_mm width_mm")
    if camera:
        require(set(camera) == {"center_mm", "width_mm"}, "统一取景需要 center_mm 和 width_mm")
        vec(camera["center_mm"])
        positive(camera["width_mm"], "width_mm")
    sheet = Image.new("RGB", (width, 40 + len(sources) * (size + 36)), "#f1f0f4")
    draw = ImageDraw.Draw(sheet)
    face = font()
    draw.rectangle((0, 0, width, 39), fill="#172535")
    for j, shot in enumerate(shots):
        fields(shot, "view expressions label rotate")
        basis(shot.get("view", "front"))
        view = shot.get("view", "front")
        controls = shot.get("expressions", {})
        require(
            isinstance(controls, dict)
            and all(type(x) in (float, int) and 0 <= x <= 1 for x in controls.values()),
            "表情强度需要 0 至 1 的数字",
        )
        label = shot.get("label") or (" + ".join(controls) if controls else VIEWS.get(view, str(view) + "°"))
        draw.text(((j + 0.5) * size, 20), label, font=face, fill="white", anchor="mm")
    rows = []
    for i, source in enumerate(sources):
        row = {"kind": "base", "version": source} if isinstance(source, str) else dict(source)
        if "sources" in row:
            fields(row, "sources label")
            require(
                isinstance(row["sources"], list) and isinstance(row.get("label"), str) and row["label"].strip(),
                "组合对照需要 sources 和 label",
            )
            configs = row["sources"]
        else:
            row.setdefault("kind", "base")
            configs = [row]
        require(all(spec.get("kind") == "base" for spec in configs), "对照只接受底模来源")
        parts = build(configs)
        design = prepare(parts, {}, infer(parts))
        version = next(iter(parts.values())).origin["version"]
        title = row.get("label") or (LABELS[version] if version else Path(row["source"]).stem)
        label_y = 40 + i * (size + 36)
        draw.rectangle((0, label_y, width, label_y + 35), fill="#dce5ee")
        draw.text((14, label_y + 17), title, font=face, fill="#14293d", anchor="lm")
        views = [s.get("view", "front") for s in shots]
        frames = []
        for shot in shots:
            values = shot.get("expressions", {})
            require(
                values.keys() <= design.get("expressions", {}).keys(),
                f"{title} 缺少指定表情",
                "mapping",
                available=list(design.get("expressions", {})),
            )
            rotate = shot.get("rotate", {})
            require(
                isinstance(rotate, dict) and rotate.keys() <= {b["name"] for b in skeleton(parts)},
                f"{title} 缺少指定骨骼",
                "mapping",
            )
            for angle in rotate.values():
                vec(angle)
            frames.append(
                pose_scene(parts, design, {"expressions": values, "rotate": rotate})
                if values or rotate
                else parts
            )
        bounds = np.vstack([p.bounds for scene in frames for p in scene.values()])
        center = (bounds.min(0) + bounds.max(0)) / 2
        # Project actual points instead of the box corners of a T-pose.
        span = max(
            np.abs((p.v - center) @ basis(view)[:2].T).max()
            for frame, view in zip(frames, views)
            for p in frame.values()
        )
        row_info = {
            "source": row,
            "parts": list(parts),
            "center_mm": camera.get("center_mm", center.tolist()),
            "width_mm": camera.get("width_mm", float(span * 2.18)),
            "height_mm": float(np.ptp(bounds[:, 2])),
            "y": label_y + 36,
        }
        rows.append(row_info)
        for j, (frame, view) in enumerate(zip(frames, views)):
            cam = Camera(
                {
                    "view": view,
                    "size": [size, size],
                    "center_mm": row_info["center_mm"],
                    "width_mm": row_info["width_mm"],
                },
                frame,
            )
            visible = painted(frame, design) if mode in ("anime", "material") else frame
            image = renderer.image(visible, cam, mode)
            sheet.paste(image, (j * size, label_y + 36))
    with out.open("xb") as writer:
        sheet.save(writer, format="PNG")
    return {
        "out": str(out),
        "rows": rows,
        "shots": shots,
        "size": size,
        "mode": mode,
        "scope": "所有行共用指定取景。"
        if camera
        else "各行独立取景，同一行各列共用尺度。实际高度见 height_mm。",
    }
