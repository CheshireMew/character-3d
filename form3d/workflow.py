"""Automatic character construction and review through the public Form3D operations."""

from copy import deepcopy
from pathlib import Path
from time import perf_counter

from . import actor_plan, auto_repair as auto_repair, face_review, build_checks, build_delivery
from .build_motion import SPEECH, speech_patch, runtime_plan as runtime_plan
from .build_delivery import preview, delivery_plan as delivery_plan, summary_delivery as summary_delivery
from .build_history import BuildRun, status, save_run
from .character import prepare
from .validation import fields, require, Problem
from .review import queue

COMMAND = (
    "sources capture rig chains design profile edits if_rev repair review hair_review fit_review face_review runtime speech "
    "delivery out preview authors benchmark writeback studio vrm editable protect feature_check modeling"
)
DELIVERY = "atlas lod cameras wardrobe budget bake appearance look"
RUNTIME = "clips fps views seek framing area_candidates"
REVIEW = "poses expressions uv resolution padding atlases views wardrobe"
CLIP = "name times face face_track face_map tail"


def schema():
    from .modeling import STEPS

    return dict(
        default_operation="build",
        fields=COMMAND.split(),
        profile=actor_plan.PROFILE.split(),
        modeling=list(STEPS),
        modeling_details="model_schema",
        limits=actor_plan.LIMITS.split(),
        defaults=actor_plan.DEFAULTS,
        review=REVIEW.split(),
        hair_review="checks [base], see hair_checks",
        feature_check="checks [base], see feature_check",
        fit_review="checks [poses clips skinning], see refit.fit_review",
        face_review=face_review.BUILD_FIELDS.split(),
        runtime=RUNTIME.split(),
        clip=CLIP.split(),
        speech=SPEECH.split(),
        delivery=DELIVERY.split(),
        framing="camera parts margin_px",
        tail=["report", "hold"],
        capture="source out parts frame frames anchor blender uv",
        capture_part="object material color locked edges flow",
        writeback="out mode key tolerance_mm blender follow",
        benchmark="runs pose clip camera delivery",
        vrm="path baseline require poses settle max_drift_deg modules",
        preview="PNG path or false",
        studio="character version master [adapter label]",
        resume="omit sources to use the current revision; build_status returns the last run",
        policy="authored constraints first; no automatic publication, approval or source replacement",
    )


def build(session, q):
    db = session.project
    work = BuildRun(q)
    prior = db.on_activate
    db.on_activate = work.checkpoint
    try:
        return _build(session, q, work)
    except Exception as exc:
        if not work.commits:
            raise
        code = getattr(exc, "code", "invalid" if isinstance(exc, (ValueError, TypeError)) else "runtime")
        detail = work.fail(db, exc, code)
        if isinstance(exc, Problem):
            exc.details.update(detail)
            raise
        raise Problem(code, str(exc), **detail) from exc
    finally:
        db.on_activate = prior


def _prepare(session, q, work):
    db = session.project
    expected = None
    q = deepcopy(q)
    for key, definition in (
        ("delivery", DELIVERY),
        ("runtime", RUNTIME),
        ("review", REVIEW),
        ("speech", SPEECH),
        ("hair_review", "checks base"),
        ("fit_review", "checks poses clips skinning diagnostic"),
        ("face_review", face_review.BUILD_FIELDS),
        ("feature_check", "checks base"),
        ("studio", "character version master adapter label"),
    ):
        if key in q:
            fields(q[key], definition)
    require(type(q.get("repair", True)) is bool, "repair 需要布尔值")
    if "capture" in q:
        require("sources" not in q, "使用 capture 新建快照工程时请省略 sources")
        require(
            db.db is None and (db.path == ":memory:" or not Path(db.path).exists()), "工程已存在", "exists"
        )
        q["sources"] = [dict(kind="snapshot", path=q["capture"]["out"])]
    require(not ({"rig", "chains"} & q.keys()) or "sources" in q, "骨架仅在新建工程时提供")
    if "studio" in q:
        require(
            "out" in q and db.path != ":memory:" and {"character", "master", "version"} <= q["studio"].keys(),
            "登记播放版需要文件工程、out、角色、版本与母版",
        )
    if "sources" not in q:
        expected = q["if_rev"] if "if_rev" in q else db.head
        db.expect(expected)
        if db.scope:
            from .part_changes import validate_scope

            validate_scope(db.scene(expected), db.design(expected), db.scope)
        previous = status(db)
        if previous.get("current"):
            for k, v in previous.get("options", {}).items():
                q.setdefault(k, v)
    else:
        previous = {}
    profile = actor_plan.read_profile(q.get("profile", previous.get("profile", {})))
    work.started_at = perf_counter()
    result = work.result
    result.update(state="measured", profile=profile, steps=[], issues=[], repairs=[], seconds={})
    # A face comparison belongs to this revision and its reference landmarks.
    result["options"] = {
        k: deepcopy(q[k])
        for k in (
            "delivery",
            "runtime",
            "review",
            "hair_review",
            "fit_review",
            "feature_check",
        )
        if k in q
    }
    appearance = result["options"].get("delivery", {}).get("appearance")
    if isinstance(appearance, dict):
        appearance.pop("blender_out", None)
    if "out" in q:
        target = Path(q["out"])
        require(
            not target.exists() and target.suffix.lower() == ".glb" and target.parent.is_dir(),
            "需要新的 GLB 输出路径",
        )
    if q.get("preview"):
        target = Path(q["preview"])
        require(
            not target.exists() and target.suffix.lower() == ".png" and target.parent.is_dir(),
            "需要新的 PNG 输出路径",
        )
    if "capture" in q:
        result["capture"] = session.execute(dict(op="capture", **q["capture"]))
    return q, previous, expected


def _assemble(session, q, work, previous, expected):
    db = session.project
    result = work.result
    profile = result["profile"]
    creating = "sources" in q
    extras = actor_plan.merge_design(
        profile.get("design", {}) if creating or "profile" in q else {}, q.get("design", {})
    )
    if creating:
        procedural = (
            q["sources"] == []
            and bool(q.get("modeling"))
            and q["modeling"][0].get("kind") in ("pattern", "head", "groom", "panels")
        )
        result["created"] = db.create(
            actor_plan.sources(q, profile),
            q.get("rig"),
            q.get("chains"),
            {} if procedural else extras,
            procedural=procedural,
        )
        if procedural and extras:
            q["modeling"].append(dict(kind="design", patch=extras))
    start = rev = result["created"]["head"] if creating else expected
    db.expect(rev)
    result.update(start=start, rev=rev)
    work.mark("create" if creating else "open")

    def change(patch=None, edits=None):
        nonlocal rev
        if patch or edits:
            if not edits and prepare(db.scene(rev), patch, db.design(rev)) == db.design(rev):
                return
            # Check the expected head and commit the revision together. A lost
            # race must not leave an unrequested candidate in project history.
            update = db.propose(rev, edits or [], "Form3D build", patch, activate=True)
            result["rev"] = rev = update["rev"]

    if db.scope:
        result["scope"] = db.scope
        work.stage = "edits" if q.get("edits") else "design"
        change(None if creating else extras, q.get("edits"))
    else:
        if not creating and extras:
            work.stage = "design"
            change(extras)
        if q.get("edits"):
            work.stage = "edits"
            change(edits=q["edits"])
    if "modeling" in q:
        work.stage = "modeling"
        from .modeling import edit

        result["modeling"] = edit(
            db, dict(if_rev=rev, steps=q["modeling"], activate=True, label="Form3D build"), session
        )
        result["rev"] = rev = result["modeling"]["rev"]
        work.mark("modeling")
    work.stage = "assembly"
    parts = db.scene(rev)
    patch, info = actor_plan.derive(parts, db.design(rev), profile)
    change(patch)
    result["assembly"] = dict(**info, added={k: list(v) for k, v in patch.items()})
    from .measured import summary as measured_summary

    measured = measured_summary(parts)
    if measured:
        result["reconstruction"] = measured
    if info["unmapped"]:
        work.flag("unmapped", parts=info["unmapped"])
    unconfirmed = session.execute(dict(op="character", rev=rev))["unconfirmed"]
    if unconfirmed:
        work.flag("unconfirmed", roles=unconfirmed)
    if previous.get("speech") and previous["speech"]["name"] in db.design(rev).get("motions", {}):
        result["speech"] = previous["speech"]
    if "speech" in q:
        work.stage = "speech"
        require(
            not any(p.origin.get("_runtime") for p in parts.values()),
            "保留原播放场景时，请在 runtime.clips 提供口播",
            "mapping",
        )
        spoken, result["speech"] = speech_patch(q["speech"], profile, db.design(rev))
        change(spoken)
    d = db.design(rev)
    result["controls"] = dict(
        roles=len(d.get("roles", {})),
        bones=d.get("bones", {}),
        poses=len(d.get("poses", {})),
        expressions=list(d.get("expressions", {})),
        drivers=list(d.get("drivers", {})),
        motions=list(d.get("motions", {})),
    )
    work.mark("assembly")
    return parts, d, info


def _build(session, q, work):
    db = session.project
    result = work.result
    q, previous, expected = _prepare(session, q, work)
    parts, design, info = _assemble(session, q, work, previous, expected)
    review, report = build_checks.check_model(session, q, work, parts, design)
    report, live, pending = build_checks.check_playback(session, q, work, design, info, review, report)
    build_checks.audit(session, q, work, report, pending)
    rev, start = result["rev"], result["start"]
    if not (live and not pending and queue(db)["accepted_at_head"] and q.get("preview") is None):
        try:
            result["preview"] = preview(session, q, rev, start, pending)
        except Exception as exc:
            # Edits are already durable. Keep their revision and reusable options,
            # never replay mutating requests or presume an external path is free.
            resume = work.resume(rev)
            result["preview"] = dict(
                state="fail", code=getattr(exc, "code", "preview"), message=str(exc), resume=resume
            )
            work.flag("preview", "fail", reason=str(exc))
            work.mark("views")
            return save_run(db, result, rev, work.started_at)
        if result["preview"].get("clipped"):
            work.flag("clipped")
        work.mark("views")
    else:
        result["preview"] = dict(state="already_reviewed")
    build_delivery.check_export(session, q, work, design, info, pending)
    build_delivery.finish(session, q, work)
    return save_run(db, result, rev, work.started_at)
