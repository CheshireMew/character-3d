"""Complete frozen five-view hair reconstruction job for the Nyxie atlas."""

import json
from pathlib import Path

import numpy as np
from PIL import Image

from .geometry import require
from .hair_reconstruction import Reconstruction
from .hair_solid import build, foundation
from .nyxie_crescent import moon
from .reconstruction_check import audit
from .reconstruction_glb import asset, xyz
from .reconstruction_view import Painter, studio
from .strand_cards import Scalp


def records(model, center):
    result = {}
    for k, a in model.locks.items():
        rings = a.points
        guide = (rings[:, 0] + rings[:, 8]) * 0.5
        lateral = rings[:, 0] - rings[:, 8]
        thickness = rings[:, 4] - rings[:, 12]
        result[k] = {
            "zone": a.region,
            "views": [{"id": name, "weight": cf} for name, cf in a.evidence],
            "parent": a.parent,
            "reflected": a.mirror,
            "guide_mm": (guide + center).round(4).tolist(),
            "width_axis_mm": lateral.round(4).tolist(),
            "depth_axis_mm": thickness.round(4).tolist(),
        }
        if a.parent:
            result[k]["parent_station"] = int(a.origin)
            result[k]["root_gap_mm"] = round(a.gap, 4)
    return result


def register(meshes):
    # Validate the exact positions that survive glTF's float32 conversion.
    for m in meshes:
        raw = (xyz(m.v) * 0.001).astype("<f4")
        m.v = np.ascontiguousarray(raw[:, [0, 2, 1]] * [1000.0, -1000.0, 1000.0])
        require(np.isfinite(m.normal).all(), f"{m.key} 法线无效")


def publish(q, out, model, parts, hair, textures, center):
    names = model.views
    meshes = parts + hair
    register(meshes)
    stats, contacts, errors = audit(model, hair, parts, center)
    require(
        stats["hair_triangle_intersections"] == 0 and stats["obstacle_triangle_intersections"] == 0,
        "发束仍有三角面交叉，未写出模型",
        **stats,
    )
    locks = records(model, center)
    info = {
        "format": "form3d.hair-reconstruction.1",
        "space": "mm, Z up, front -Y",
        "head_center_mm": center.tolist(),
        "frozen": q["source"],
        "cameras": model.cameras,
        "summary": stats,
        "locks": locks,
        "observations": model.owner,
        "unassigned": sorted(model.info.keys() - model.owner.keys()),
        "projected_contacts": contacts,
        "median_error_px": errors,
    }
    glb = asset(meshes, textures, locks)
    manifest = json.dumps(info, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    template = Path(__file__).with_name("reconstruction.html").read_text(encoding="utf8")
    gallery = (
        template.replace("@@TABS@@", json.dumps(names, ensure_ascii=False))
        .replace("@@N@@", str(len(hair)))
        .replace("@@B@@", str(stats["branches"]))
    )
    painter = Painter(meshes, textures, center, 2508)
    try:
        panels = {}
        for vid in names:
            frame = painter.draw(model.cameras[vid]).resize((1254, 1254), Image.Resampling.LANCZOS)
            with Image.open(Path(q["references"]) / (vid + ".png")) as ref:
                require(ref.size == frame.size, f"{vid} 画幅有误")
                panel = Image.new("RGB", (2512, 1254), (226, 223, 232))
                panel.paste(ref, (0, 0))
                panel.paste(frame, (1258, 0))
            panels[vid] = panel
    finally:
        painter.close()
    out.mkdir(exist_ok=True, parents=True)
    (out / "Nyxie.glb").write_bytes(glb)
    (out / "Nyxie-3D.json").write_text(manifest, encoding="utf8")
    for vid, panel in panels.items():
        panel.save(out / (vid + "-compare.png"), compress_level=4)
    (out / "index.html").write_text(gallery, encoding="utf8")
    return {"out": str(out), **stats}


def run(q):
    out = Path(q["out"])
    require(not out.exists() or out.is_dir() and not any(out.iterdir()), "请使用新的三维输出目录")
    require(set(q["cameras"]) == set("FQSHB"), "需要配套的五个视角")
    for vid in q["cameras"]:
        require((Path(q["references"]) / (vid + ".png")).is_file(), f"缺少 {vid} 线稿")
    model = Reconstruction(q)
    parts, textures = studio(q["head"])
    center = Scalp.fit(next(m for m in parts if m.key == "NX_Face")).center
    parts.append(foundation(center))
    hair = build(model, parts, center)
    parts.append(moon(hair, center))
    return publish(q, out, model, parts, hair, textures, center)
