"""Coordinate verified playback exports for project revisions and in-memory designs."""
from .delivery_manifest import manifest as manifest, ranges_for as ranges_for
from .delivery_material import add_texture as add_texture, material as material, vertex_tint as vertex_tint
from .delivery_mesh import prepare, skin_channels as skin_channels, trim as trim
from .delivery_review import assess_appearance, finalize
from .glb import decode
from .validation import require


def release(db,q,renderer=None):
    rev=q.get("rev",db.head)
    source,design=db.scene(rev),db.design(rev)
    if "out" in q and design.get("motions"):
        from .review import require_project
        require_project(db,rev)
    if any((p.origin or {}).get("_runtime") for p in source.values()):
        require(not any(q.get(k) for k in ("wardrobe","budget","bake")),"保留原始角色的 UV 和拓扑，请在母版编辑")
        from .studio.playback import preserved
        return preserved(db,q,renderer=renderer)
    options={}
    removed={}
    lod=q.get("lod",{})
    if q.get("wardrobe"):
        from .wardrobe import inspect
        from .studio.inspection import check
        def live(callback):
            from .review import require_project
            require_project(db,rev)
            check(source,design,renderer,True,db.scene(0),rev,callback)
        require(not design.get("drivers") or design.get("motions"),"物理衣物需要动作进行裁剪复核")
        wardrobe=options["wardrobe"]=inspect(renderer,source,design,q["wardrobe"],live if design.get("motions") else None)
        removed=wardrobe["removed"]
    if q.get("budget"):
        from .budget import select
        lod,options["budget"]=select(source,design,renderer,q,removed)
    recipe=dict(lod=lod,atlas=q.get("atlas"),removed=removed,bake=q.get("bake"))
    result,raw=render(source,design,rev,recipe,q,renderer)
    result.update(options)
    return finalize(result, q.get("out"), raw)


def render(source,design,rev,recipe,q,renderer=None,*,designer=None):
    from . import rig
    from .playcheck import verify
    parts,mapping,result=prepare(source,design,**recipe)
    raw=rig.model(parts,design,source=source,mapping=mapping,rev=rev,recipe=recipe,designer=designer)
    gl=decode(raw)
    report=verify(gl,parts,source,design,mapping,rev,renderer,q.get("cameras"))
    assess_appearance(report, gl.d, q, renderer, source, parts, design, raw)
    result.update(rev=rev,parts=len(parts),bound=[n for n,p in parts.items() if p.skin is not None],
                  verification=report,bytes=len(raw))
    return result,raw
