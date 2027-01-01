"""Render multiview previews of an evaluated scene, without a project or UI."""
import numpy as np

from .validation import require


def review(renderer, scene, design, q, *, framing=None):
    """Render a proposed shape in several views without committing a project revision."""
    from pathlib import Path
    from PIL import Image
    from .character_materials import painted
    from .performance import pose_scene
    from .camera import Camera

    inline = q.get("inline", False)
    path = Path(q["out"]) if q.get("out") else None
    require(
        (inline and not path) or (path and path.suffix.lower() == ".png" and not path.exists()),
        "请指定新的 .png 预览路径或使用内存预览",
    )
    views = q.get("views", ["front", "three", "side", "back"])
    size = q.get("size", 512)
    mode = q.get("mode", "material")
    focus = q.get("focus", "head")
    require(
        isinstance(views, list)
        and 1 <= len(views) <= 5
        and all(v in ("front", "three", "side", "left", "back", "crown", "top") for v in views),
        "请指定 1 到 5 个机位",
    )
    require(type(size) is int and 128 <= size <= 2048, "每个视图边长需要在 128 到 2048 像素之间")
    require(mode in ("material", "clay", "geometry", "illumination", "contour","normals","flat","checker","wireframe","studio") and focus in ("head", "body"),
            "预览模式或取景范围无效")
    if q.get("expression") or q.get("pose"):
        from .designer_motion import validate_pose

        pose = q.get("pose") or {"expressions": {q["expression"]: 1.0}}
        validate_pose(scene, design, pose)
        scene = pose_scene(scene, design, pose)
    if "isolate" in q:
        ids = q["isolate"]
        require(isinstance(ids, list) and ids and all(isinstance(k,str) for k in ids),
                "请指定需要单独查看的发束编号")
        # Filter after posing and collision resolution. Removing neighbours
        # from the recipe instead would cause the solver to repack the lock.
        names=set(ids)&scene.keys()
        scene = {k:p for k,p in scene.items() if k in names or (k.startswith("hair.strand.") and
                 (p.origin or {}).get("lock") in ids)}
        require(set(ids) <= names|{(p.origin or {}).get("lock") for p in scene.values()}, "找不到指定的部件或发束")
    head = [
        p
        for n, p in scene.items()
        if n in ("face", "head", "scalp")
        or n.startswith(("hair.", "wear.ears", "wear.head"))
        or (p.origin or {}).get("region") in ("face", "hair")
        or (p.origin or {}).get("kind") == "head"
    ]
    bounds = np.vstack([p.bounds for p in (head if focus == "head" and head else scene.values())])
    center = (bounds.min(0) + bounds.max(0)) / 2
    extent = float(np.ptp(bounds, axis=0).max())
    if focus == "head" and head:
        center[2] -= extent * 0.06
    if framing is not None:
        # A pre-mesh guide drawing and its model can share one physical window.
        center, width_mm = framing
        extent = width_mm / (1.21 if mode == "contour" else 1.27)
    source = painted(scene, design) if mode == "material" else scene
    if mode == "geometry":
        from dataclasses import replace

        source = {n: replace(p, shading=None) if p.shading is not None else p
                  for n, p in scene.items()}
    strip = Image.new("RGB", ((size + 2) * len(views) - 2, size), "white")
    if mode == "contour":
        from .designer_contours import contours
        strip = contours(renderer, scene, design, views, center, extent, size)
    for i, view in enumerate(views if mode != "contour" else ()):
        direction = {"yaw_deg": 0, "elevation_deg": 42} if view == "crown" else view
        cam = Camera(dict(view=direction, center_mm=center, size=[size, size], width_mm=extent * 1.27), scene)
        # Keep the full requested output when 2× supersampling would exceed
        # the material renderer's ten-megapixel working buffer.
        if mode == "material" and (2 * size) ** 2 > 10_000_000:
            frame = renderer.material().image(source, cam, samples=1)
        else:
            frame = renderer.image(source, cam, "clay" if mode in ("geometry", "illumination") else mode)
        strip.paste(frame, ((size + 2) * i, 0))
    if inline:
        from io import BytesIO
        from .serialization import b64

        out = BytesIO()
        strip.save(out, format="PNG")
        return dict(
            data=b64(out.getvalue()), views=views, size=size, mode=mode
        )
    with path.open("xb") as out:
        strip.save(out, format="PNG")
    return dict(path=str(path.resolve()), views=views, size=size, mode=mode)
