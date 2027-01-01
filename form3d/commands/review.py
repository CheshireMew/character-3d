"""Camera, reference and character review commands."""

from .registry import Command
from .. import face_review
from ..validation import require


def control_audit(session, q):
    db = session.project
    from ..control_audit import audit

    specs = q["surfaces"]
    require(
        isinstance(specs, dict) and all(isinstance(s, dict) for s in specs.values()),
        "surfaces 需要按部件名给出检查配置",
    )
    project = isinstance(q["control"], str) or any(isinstance(s["mesh"], str) for s in specs.values())
    require(project or "rev" not in q, "纯外部网格检查不关联工程版本")
    rev = q.get("rev", db.head) if project else None
    return dict(
        rev=rev,
        **audit(
            db.scene(rev) if project else {},
            q["control"],
            specs,
            q["tolerance_mm"],
            q.get("expected_components"),
        ),
    )


def clay_compare(session, q):
    db = session.project
    from ..clay_compare import run

    return run(db, session.get_renderer(), q)


def face(session, q):
    return face_review.run(session, q)


def refit(session, q):
    db = session.project
    op = q["op"]
    from .. import refit

    return getattr(refit, op)(db, q)


def motion_review(session, q):
    db = session.project
    from ..motion_review import review

    return review(db, q)


def fit_review(session, q):
    db = session.project
    from ..fit_review import review

    return review(db, q)


def feature_check(session, q):
    db = session.project
    from ..features import run

    return run(db, q)


def look_check(session, q):
    from ..appearance import assess, document

    return assess(document(q["path"]), {k: v for k, v in q.items() if k not in ("op", "path")})


def describe(session, q):
    db = session.project
    from ..character import inspect

    return inspect(db, q)


def sections(session, q):
    db = session.project
    from ..cross_sections import review

    return review(db, q)


def profile(session, q):
    db = session.project
    from ..profiling import measure

    return measure(db, session.get_renderer(), q)


def character_review(session, q):
    db = session.project
    from ..pose_review import review

    return review(db, session.get_renderer(), q)


def fit_reference(session, q):
    db = session.project
    from ..registration import fit

    return fit(db, session.get_renderer(), q)


def static_review(session, q):
    from ..static_review import submit

    return submit(session.project, q, get_renderer=session.get_renderer)


def review(session, q):
    db = session.project
    from ..review import update

    return update(db, q)


def fitting(session, q):
    db = session.project
    op = q["op"]
    if op == "reference_read":
        from ..fitting.reference import read

        return read(q)
    if op == "material_reel":
        from ..fitting.look import reel

        return reel(db, session.get_renderer(), q)
    from ..fitting.study import run

    return run(db, session.get_renderer(), q)


def compare_variants(session, q):
    db = session.project
    from ..variants import variants

    return variants(db, session.get_renderer(), q)


def details(session, q):
    db = session.project
    from ..detail_review import run

    return run(db, q)


def pixel_compare(session, q):
    from scripts.pixel_compare import compare
    return compare(q["reference"], q["model"], q["out"], q.get("profile"))


COMMANDS = {
    "pixel_compare": Command("reference model out profile", pixel_compare),
    "control_audit": Command("rev control surfaces tolerance_mm expected_components", control_audit),
    "clay_compare": Command("base candidate camera views shots out", clay_compare),
    "face_review": Command(face_review.COMMAND, face),
    "front_measure": Command("reference model", refit),
    "translate": Command("base parts delta_mm top_mm limit_mm label editable protect", refit),
    "garment_weights": Command(
        "base wardrobe center_mm radius_mm core_mm mix max_distance_mm label editable protect", refit
    ),
    "motion_review": Command(
        "source blender rev clips parts exclude links pairs tolerance_mm max_bind_mm follow skinning character version mode strain_mm bend drape",
        motion_review,
    ),
    "fit_review": Command("rev glb checks clips poses skinning diagnostic", fit_review),
    "feature_check": Command("rev base checks", feature_check),
    "look_check": Command("path against requires details", look_check),
    "character": Command("rev part triangle path", describe),
    "sections": Command("role z_mm base rev axis window_mm", sections),
    "character_profile": Command("rev runs pose clip camera delivery", profile),
    "character_review": Command(
        "rev poses expressions uv resolution padding atlases clips baseline views stress runtime wardrobe",
        character_review,
    ),
    "fit_reference": Command(
        "base part references contour normals radius_mm smooth limit_mm label bounds_mm fade_mm editable protect",
        fit_reference,
    ),
    "static_review": Command(
        "coverage base rev only focus hide protect pairs rows_px camera views mode references registered without_iris eye_layer mask_layer columns out task authors",
        static_review,
    ),
    "review_open": Command("title parts rev", review),
    "review_queue": Command("", review),
    "review_verdict": Command("task round rev reviewer verdict note", review),
    "structure_audit": Command("rev base config out enqueue", fitting),
    "structure_fit": Command("base config actions label out enqueue", fitting),
    "reference_read": Command("image drawing crop mode colors zones out", fitting),
    "material_reel": Command("rev shots frames title out", fitting),
    "variants": Command("base choices camera views mode only out references", compare_variants),
    "detail_check": Command("base rev source base_source groups hoops surfaces sections contacts", details),
}
