"""Complete frozen five-view hair reconstruction job for the Nyxie atlas."""

import json
from pathlib import Path


from PIL import Image

from .validation import require
from .hair_reconstruction import Reconstruction
from .hair_solid import build, foundation
from .nyxie_crescent import moon
from .reconstruction_check import audit, compare
from .reconstruction_glb import asset
from .reconstruction_review import gallery, summarize
from .reconstruction_view import Painter, studio
from .strand_cards import Scalp
from .reconstruction_glb import register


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


def publish(q, out, model, parts, hair, textures, center):
    names = model.views
    meshes = parts + hair
    register(meshes)
    stats, contacts, errors = audit(model, hair, parts, center)
    require(
        stats["blocked_intersections"] == 0
        and stats["obstacle_triangle_intersections"] == 0,
        "发束仍有未获允许的交叉，未写出模型",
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
    previous = q.get("previous")
    if previous:
        info["previous"] = previous
        info["comparison"] = compare(model, hair, center)
    review = info["review"] = summarize(info, contacts, previous)
    artwork = q.get("artwork")
    if artwork:
        info["artwork"] = artwork
    glb = asset(meshes, textures, locks)
    manifest = json.dumps(
        info, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    page = gallery(info, contacts, review)
    painter = Painter(meshes, textures, center, 2508)
    try:
        panels = {}
        for vid in names:
            frame = painter.draw(model.cameras[vid]).resize(
                (1254, 1254), Image.Resampling.LANCZOS
            )
            source = Path(artwork[vid]) if artwork else Path(q["references"]) / (vid + ".png")
            with Image.open(source) as ref:
                require(ref.size == frame.size, f"{vid} 画幅有误")
                panel = Image.new(
                    "RGB", (3770 if previous else 2512, 1254), (226, 223, 232)
                )
                panel.paste(ref, (0, 0))
                if previous:
                    with Image.open(Path(previous) / (vid + "-compare.png")) as prior:
                        require(
                            prior.height == 1254 and prior.width >= 2512,
                            "旧版画幅不一致",
                        )
                        panel.paste(
                            prior.crop((prior.width - 1254, 0, prior.width, 1254)),
                            (1258, 0),
                        )
                panel.paste(frame, (panel.width - 1254, 0))
            panels[vid] = panel
    finally:
        painter.close()
    out.mkdir(exist_ok=True, parents=True)
    (out / "Nyxie.glb").write_bytes(glb)
    (out / "Nyxie-3D.json").write_text(manifest, encoding="utf8")
    for vid, panel in panels.items():
        panel.save(out / (vid + "-compare.png"), compress_level=4)
    (out / "index.html").write_text(page, encoding="utf8")
    return {"out": str(out), "state": review["state"], "review": review, **stats}


def run(q):
    out = Path(q["out"])
    require(
        not out.exists() or out.is_dir() and not any(out.iterdir()),
        "请使用新的三维输出目录",
    )
    if "layout" in q:
        from .parting import reconstruct
        return reconstruct(q, out)
    require(set(q["cameras"]) == set("FQSHB"), "需要配套的五个视角")
    artwork = q.get("artwork")
    if artwork is not None:
        require(isinstance(artwork, dict) and set(artwork) == set(q["cameras"]), "需要五张配套原画")
    for vid in q["cameras"]:
        source = Path(artwork[vid]) if artwork else Path(q["references"]) / (vid + ".png")
        require(source.is_file(), f"缺少 {vid} 对照图")
    model = Reconstruction(q)
    parts, textures = studio(q["head"])
    center = Scalp.fit(next(m for m in parts if m.key == "NX_Face")).center
    parts.append(foundation(center))
    hair = build(model, parts, center)
    parts.append(moon(hair, center))
    return publish(q, out, model, parts, hair, textures, center)
