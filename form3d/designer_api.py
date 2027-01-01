"""Absolute pose-free shape parameters shared by the editor and Form3D JSON commands."""
import numpy as np

from . import designer_recipe as layers
from .designer_controls import (
    describe as describe,
    guard_restore as guard_restore,
    resolve,
    source_info as source_info,
    state,
)
from .designer_preview import review
from .validation import require


def create(db, template):
    from . import designer_face, designer_hair

    require(template in ("sick", "native", "full"), "模板可选 sick、full 或 native")
    if template == "full":
        sources = designer_face.full_sources()
    else:
        sources = [designer_face.sick_source()] if template == "sick" else designer_hair.native_sources()
    db.create(sources)
    return state(db)


def _prepare_revision(db, current, request, preview_cache=None, *, metadata=None):
    db.expect(request.get("if_rev"))
    require(current["rev"] == request["if_rev"], "当前参数已过期", "stale", head=db.head)
    result = resolve(current, request)
    before = db.scene(current["rev"])
    previous = db.design(current["rev"])
    if all(current[k] == result[k] for k in ("values", "recipe")):
        scene, design = before, previous
    else:
        from .designer_revision import rebuild
        scene, design = rebuild(db, current, result, preview_cache)
        result["expressions"] = list(design.get("expressions", {}))
    info = {} if metadata is None else metadata
    keys = ("base", "anchors", "sources", "design_anchor", "values", "locks", "recipe", "frozen")
    payload = {k: result[k] for k in keys if k in result}
    info.update(op="designer", designer=payload)
    if design != previous:
        info["design"] = design
    released = set(request.get("release", [])) | set(request.get("refreeze", []))
    revision = db.prepare_revision(current["rev"], scene, info, released=released)
    return result, revision, design


def evaluate_full(db, current, request, preview_cache=None, *, metadata=None):
    result, revision, design = _prepare_revision(db, current, request, preview_cache, metadata=metadata)
    return result, revision.scene, design


def evaluate(db, current, request):
    return evaluate_full(db, current, request)[:2]


def apply(db, current, request):
    result, revision, _ = _prepare_revision(db, current, request)
    label = request.get("label", "调整造型")
    require(isinstance(label, str) and len(label) <= 120, "版本名请使用不超过 120 字的文本")
    if result == current:
        return current, revision.scene, []
    revision.info["label"] = label
    saved = revision.commit(activate=True)
    result["rev"] = saved["rev"]
    return result, db.scene(result["rev"]), saved["parts"]


def measure(db, current, request):
    from .designer_measure import catalog, solve
    from . import designer_face

    db.expect(request.get("if_rev"))
    state_now = resolve(current, request)
    baseline = db.scene(current["base"])
    params = state_now["values"]
    targets = request.get("targets")
    if not targets:
        return dict(rev=current["rev"], measurements=catalog(designer_face.deform(baseline, params)))
    allow_scale = request.get("allow_scale", False)
    require(type(allow_scale) is bool, "allow_scale 需要布尔值")
    result = solve(baseline, params, state_now["locks"], targets, allow_scale=allow_scale)
    # Do not offer solved values that conflict with a frozen garment or body.
    final = dict(request, values={**params, **result["values"]})
    evaluate_full(db, current, final)
    return dict(rev=current["rev"], **result)


def dispatch(db, q, renderer=None):
    from . import designer_hair_axes
    if q["op"].removeprefix("designer_") in designer_hair_axes.ACTIONS:
        return designer_hair_axes.dispatch(db, q)
    if q["op"] == "designer_create":
        return create(db, q.get("template", "sick"))
    if q["op"] == "designer_state":
        return state(db, q.get("rev"))
    current = state(db)
    if q["op"] == "designer_measure":
        return measure(db, current, q)
    if q["op"] == "designer_fit_hair_edges":
        from .designer_hair_surface import fit_edges

        db.expect(q.get("if_rev"))
        return dict(rev=current["rev"], **fit_edges(q["fit"], q.get("prior")))
    if q["op"] == "designer_catalog":
        return dict(
            rev=current["rev"],
            controls=current["controls"],
            **layers.catalog(
                db.scene(current["base"]), db.design(current["base"]), q.get("sections", layers.SECTIONS)
            ),
        )
    if q["op"] == "designer_export":
        from .designer_export import export_revision

        return export_revision(db, current, q)
    if q["op"] == "designer_edit":
        result, _, changed = apply(db, current, q)
        return dict(result, parts=changed)
    result, scene, design = evaluate_full(db, current, q)
    if q["op"] == "designer_check_hair":
        from .designer_hair_guard import inspect
        return dict(rev=current["rev"], hair=inspect(scene))
    before = db.scene(current["rev"])
    moved = {}
    for name, p in scene.items():
        if name not in before or before[name].v.shape != p.v.shape:
            moved[name] = dict(vertices=len(p.v), topology=True)
        elif before[name] is not p:
            distance = np.linalg.norm(p.v - before[name].v, axis=1)
            if distance.max() > 0:
                moved[name] = dict(vertices=int(np.count_nonzero(distance)), max_mm=float(distance.max()))
    if "out" in q or q.get("inline"):
        result["image"] = review(renderer, scene, design, q)
    else:
        require(
            not {"views", "size", "focus", "mode", "expression", "pose", "isolate"}.intersection(q),
            "指定视图或表情时需要同时指定 out PNG 路径",
        )
    from .part_changes import changed_channels

    old = db.design(current["rev"])
    changes = {
        name: entry
        for name in sorted(before.keys() | scene.keys())
        if (entry := changed_channels(before.get(name), scene.get(name), old, design, name))
    }
    return dict(
        result, preview=True, movement=moved, changes=changes, removed=sorted(before.keys() - scene.keys())
    )
