"""Hair document operations, reconstruction and shape changes."""

from .registry import Command, group
from ..hair import api, rebuild, split, workbench


def api_command(session, q):
    db = session.project
    return api.run(db, q)


def workbench_command(session, q):
    db = session.project
    return workbench.run(db, q)


def rebuild_command(session, q):
    db = session.project
    return rebuild.run(db, q)


def split_command(session, q):
    db = session.project
    return split.run(db, q)


def guides(session, q):
    db = session.project
    from ..hair.guide_sheet import run

    return run(db, q)


def strand_review(session, q):
    from ..hair.strand_review import run

    return run(session, q)


def deck_check(session, q):
    db = session.project
    from ..hair.native import check

    return check(db, q)


def lines(session, q):
    from ..line_groom import run

    return run(q)


def reconstruct(session, q):
    from ..reconstruct import run

    return run(q)


def review(session, q):
    from ..reconstruction_review import run

    return run(q)


def boundaries(session, q):
    from ..hair_boundaries import run

    return run(q)


def tree(session, q):
    from ..hair_tree import run

    return run(q)


def correspond(session, q):
    from ..correspondence import run

    return run(q)


def vector(session, q):
    from ..vector_hair import run

    return run(q)


def flow(session, q):
    db = session.project
    from ..flow import run

    return run(db, q)


def section_view(session, q):
    db = session.project
    from ..section import section

    return section(
        db.scene(q["base"]), db.scene(q["rev"]), q, db.scene(q["middle"]) if "middle" in q else None
    )


def relations(session, q):
    db = session.project
    from ..relations import inspect

    rev = q.get("rev", db.head)
    return dict(rev=rev, **inspect(db, rev, q))


def groom(session, q):
    db = session.project
    from ..groom import propose

    return propose(db, q)


def contour(session, q):
    db = session.project
    from ..contour import propose

    return propose(db, q)


def crown_shape(session, q):
    db = session.project
    op = q["op"]
    from .. import crown

    if op == "hair_seams":
        return crown.inspect(db, q.get("rev", db.head), q)
    return crown.propose(db, q)


def volume(session, q):
    db = session.project
    from ..fullness import inspect

    return inspect(db, q.get("rev", db.head), q)


def scene(session, q):
    db = session.project
    op = q["op"]
    from ..hair import scene as hair

    if op == "hair_edit":
        return hair.propose(db, q)
    rev = q.get("rev", db.head)
    run = hair.inspect if op == "hair_audit" else hair.export
    return dict(rev=rev, **run(db, rev, q))


COMMANDS = {
    **group(api.COMMANDS, api_command),
    **group(workbench.OPS, workbench_command),
    **group(rebuild.OPS, rebuild_command),
    **group(split.OPS, split_command),
    "hair_guides": Command("rev path space center_mm only stages views mode out", guides),
    "hair_strand_review": Command(
        "source baseline protect_mm rev context scalp max_root_mm shots samples out", strand_review
    ),
    "hairdeck_check": Command("rev path space center_mm glb", deck_check),
    "hair_lines": Command("plan out", lines),
    "hair_reconstruct": Command(
        "source head references cameras out previous overlap artwork layout reference_sheet reference_top",
        reconstruct,
    ),
    "hair_reconstruction_review": Command("source details preview fit flow", review),
    "hair_widths": Command("tree links out", boundaries),
    "hair_boundaries": Command("source out references portrait", boundaries),
    "hair_tree": Command("source links atlas out examples", tree),
    "hair_correspond": Command("source out highlights examples", correspond),
    "hair_vectorize": Command("atlas out", vector),
    "hair_redraw": Command("source out atlas", vector),
    "hair_flow": Command("base collection atlas plan out", flow),
    "hair_flow_check": Command("base collection atlas plan", flow),
    "hair_fork": Command("base collection forks atlas plan out", flow),
    "hair_section": Command("base middle rev only collection center_mm width_mm size out", section_view),
    "hair_relations": Command("rev collection rules only details", relations),
    "hair_groom": Command("base collection rules gap_mm limit_mm label preserve", groom),
    "hair_contour": Command("base collection reference radius_mm normal_strength limit_mm label", contour),
    "hair_crown": Command("base collection reference radius_mm normal_strength limit_mm label", crown_shape),
    "hair_seams": Command("rev collection reference radius_mm", crown_shape),
    "hair_volume": Command("rev collection reference close_mm", volume),
    "hair_edit": Command("base edits label collection contacts threshold_mm weave", scene),
    "hair_audit": Command("base rev collection threshold_mm details", scene),
    "hair_export": Command("rev collection out", scene),
}
