"""Write Designer releases or return in-memory GLB and VRM previews."""
from pathlib import Path

from .validation import require


def build_glb(db, rev, scene, draft=False, *, vrm=None, design=None, out=None, animation=False):
    from . import delivery

    design = design if design is not None else db.design(rev)
    require(
        not any((p.origin or {}).get("_runtime") for p in scene.values()),
        "已有播放版需用原工程的 rig_export 导出",
    )
    if design.get("motions"):
        from .review import require_project

        require(not draft, "带动作的工程需要先保存调整并复核动作")
        require_project(db, rev)
    # Unsaved geometry must not be attributed to a different, saved revision.
    revision = None if draft else rev
    recipe = dict(lod={}, atlas=None, removed={}, bake=None)
    result, raw = delivery.render(scene, design, revision, recipe, {},
                                  designer=dict(animation=animation, vrm=vrm))
    delivery.finalize(result)
    require(result.get("state") != "fail", "模型材质检查失败")
    if vrm is not None:
        from .designer_vrm import avatar
        raw = avatar(raw, scene, design, vrm)
        result.update(bytes=len(raw))
        result["verification"]["scope"] = "vrm"
    if out is not None:
        require(not draft, "草稿无法登记为工程版本")
        db.expect(rev)
        with out.open("xb") as file:
            file.write(raw)
        result["out"] = str(out.resolve())
        db.record_release(result)
        return dict(rev=rev, path=result["out"], bytes=len(raw), release=result["release"],
                    state=result.get("state", result["verification"]["state"]))
    return raw


def export_scene(db, result, scene, design, *, animation=False, vrm=None, draft=False, out=None):
    if animation:
        from .designer_motion import animated

        design = animated(design, result["recipe"])
    return build_glb(db, result["rev"], scene, draft=draft, vrm=vrm, design=design,
                     out=out, animation=animation)


def export_revision(db, current, request):
    path = Path(request["out"])
    suffix = path.suffix.lower()
    require(suffix in (".glb", ".vrm") and not path.exists(), "请指定新的 .glb 或 .vrm 文件")
    db.expect(request.get("if_rev"))
    rev = current["rev"]
    animation = bool(request.get("animation"))
    require(not animation or suffix == ".glb", "带动作导出请使用 GLB")
    vrm = request.get("meta", {}) if suffix == ".vrm" else None
    return export_scene(db, current, db.scene(rev), db.design(rev), animation=animation, vrm=vrm, out=path)
