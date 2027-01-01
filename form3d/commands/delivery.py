"""Playback verification, export and Blender exchange."""

from .registry import Command
from ..validation import require


def vrm_check(session, q):
    from ..studio.avatar_check import check

    return check(q)


def rig(session, q):
    db = session.project
    op = q["op"]
    needs_renderer = any(k in q for k in ("wardrobe", "appearance", "budget"))
    if q.get("cameras") and db.design(q.get("rev", db.head)).get("motions"):
        from ..review import require_project

        require_project(db, q.get("rev", db.head))
    if op == "rig_export" and (q.get("lod") or q.get("budget")) and "cameras" not in q:
        refs = db.design(q.get("rev", db.head)).get("references", {})
        q = dict(
            q,
            cameras=[dict(view=v, size=[384, 384]) for v in ("front", "three", "side", "back")]
            + [k for k, r in refs.items() if r.get("usage") == "holdout"],
        )
    if "cameras" in q:
        require(isinstance(q["cameras"], list) and q["cameras"], "需要至少一个相机")
        needs_renderer = True
    renderer = session.get_renderer() if needs_renderer else session.renderer
    if op == "rig_export":
        from ..delivery import release

        return db.record_release(release(db, q, renderer))
    from ..playcheck import readback

    return readback(db, q, renderer)


def live_fit(session, q):
    from ..live_fit import install

    return install(q)


def pose_scan(session, q):
    db = session.project
    from ..follow import scan

    return scan(db, q, session.get_renderer() if "out" in q else session.renderer)


def exchange(session, q):
    db = session.project
    op = q["op"]
    from ..bridge import capture, writeback

    return capture(q) if op == "capture" else writeback(db, q)


def blend(session, q):
    from scripts.blend_delivery import run
    require(q.get("source"), "请指定 .blend 绝对路径")
    return run(q["op"].replace("_", "-"), **{k: v for k, v in q.items() if k != "op"})


COMMANDS = {
    "blend_review": Command("source profile blender", blend),
    "blend_clean": Command("source out blender", blend),
    "turn_sheet": Command("source out profile blender ffmpeg", blend),
    "vrm_check": Command("path baseline require poses settle max_drift_deg modules", vrm_check),
    "rig_export": Command("rev out atlas lod cameras wardrobe budget bake appearance look", rig),
    "rig_check": Command("rev path cameras appearance look", rig),
    "live_fit": Command(
        "source follow out blender modules checks protect fit_checks contacts contact_map", live_fit
    ),
    "pose_scan": Command("rev follow frame camera pixel out", pose_scan),
    "capture": Command("source out parts frame frames anchor blender uv", exchange),
    "writeback": Command("rev out mode key tolerance_mm blender follow", exchange),
}
