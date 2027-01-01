"""Creating, editing and restoring project revisions."""

from .registry import Command, group
from .. import bases, modeling, workflow, relief, look, designer_hair_axes


def designer(session, q):
    from ..designer_api import dispatch

    needs_image = q["op"] == "designer_preview" and ("out" in q or q.get("inline"))
    return dispatch(session.project, q, session.get_renderer() if needs_image else session.renderer)


def sculpt(session, q):
    from ..shape_job import run

    return run(q)


def rebuild(session, q):
    from ..shape_job import rebuild as apply_design

    return apply_design(q)


def refine(session, q):
    from ..shape_job import refine

    return refine(q)


def canvas(session, q):
    from ..model_canvas import run

    return run(session, q)


def build_status(session, q):
    db = session.project
    return workflow.status(db, q.get("run"))


def base_model(session, q):
    op = q["op"]
    if op == "base_select":
        return bases.select(q)
    if op == "base_inspect":
        return bases.inspect(q)
    from ..base_sheet import compare

    return compare(q, session.get_renderer())


def surface(session, q):
    db = session.project
    return relief.run(db, q)


def look_change(session, q):
    return look.run(q)


def create(session, q):
    db = session.project
    return db.create(q["sources"], q.get("rig"), q.get("chains"), q.get("design"))


def propose(session, q):
    db = session.project
    return db.propose(q["base"], q.get("edits", []), q.get("label", ""), q.get("design"))


def mirror_trim(session, q):
    db = session.project
    from ..trims import mirror_trim

    return mirror_trim(db, q)


def merge(session, q):
    db = session.project
    return db.merge(q["left"], q["right"], q.get("label", ""))


def compose(session, q):
    db = session.project
    from ..compose import run

    return run(db, q)


def activate(session, q):
    db = session.project
    op = q["op"]
    return getattr(db, op)(q["rev"], q["if_rev"])


def history(session, q):
    db = session.project
    return db.history()


def diff(session, q):
    db = session.project
    result = db.diff(q["base"], q["rev"])
    if "previous" in q:
        from ..part_changes import three_way

        result.update(
            previous=q["previous"],
            by_part=three_way(db, q["base"], q["previous"], q["rev"], result["channels"]),
        )
    return result


DESIGNER_CHANGE = (
    "if_rev values recipe expected variation reset lock unlock unlock_strand_groups freeze release"
)

COMMANDS = {
    **group(modeling.OPS, modeling.run),
    **group({"designer_" + k: v for k, v in designer_hair_axes.ACTIONS.items()}, designer),
    "designer_create": Command("template", designer),
    "designer_state": Command("rev", designer),
    "designer_catalog": Command("sections", designer),
    "designer_fit_hair_edges": Command("if_rev fit prior", designer),
    "designer_check_hair": Command(DESIGNER_CHANGE + " editable protect", designer),
    "designer_measure": Command("if_rev values targets allow_scale", designer),
    "designer_export": Command("if_rev out meta animation", designer),
    "designer_preview": Command(
        DESIGNER_CHANGE + " editable protect out inline views focus size mode expression pose isolate",
        designer,
    ),
    "designer_edit": Command(DESIGNER_CHANGE + " label editable protect", designer),
    "build": Command(workflow.COMMAND, workflow.build),
    "model_sculpt": Command("source blender edits key frame shots samples device patch out", sculpt),
    "model_rebuild": Command("source blender design frame shots samples device out", rebuild),
    "model_refine": Command("source blender layers frame inspect shots samples device out", refine),
    "model_canvas": Command(
        "file design rev only views picks changes actions checks sections image html out", canvas
    ),
    "build_status": Command("run", build_status),
    **group(bases.COMMANDS, base_model),
    **group(relief.OPS, surface),
    **group(look.OPS, look_change),
    "create": Command("sources rig chains design", create),
    "propose": Command("base edits label design editable protect", propose),
    "mirror_trim": Command("base source id center_mm axis flare_deg label", mirror_trim),
    "merge": Command("left right label editable protect", merge),
    "compose": Command("base picks protect editable label", compose),
    "apply": Command("rev if_rev editable protect", activate),
    "restore": Command("rev if_rev", activate),
    "history": Command("", history),
    "diff": Command("base previous rev", diff),
}
