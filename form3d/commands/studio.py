"""Studio requests may inherit the current project's file name."""

from .registry import Command
from ..validation import require


def studio(session, q):
    db = session.project
    op = q["op"]
    from ..studio import api

    spec = {k: v for k, v in q.items() if k != "op"}
    if (
        op == "studio_sync" or (op in ("studio_publish", "studio_build") and "rev" in spec)
    ) and "project" not in spec:
        require(db.path != ":memory:", "请指定已保存的 Form3D 工程")
        spec["project"] = db.path
    return api(op[7:], spec)


def illustrate(session, q):
    from ..studio.illustrate import illustrate as render
    require(q.get("out"), "请指定新的 .png 或 .blend 输出路径")
    return render(**{k: v for k, v in q.items() if k != "op"})


COMMANDS = {
    "studio_styles": Command(
        "action character version id name source options profile revision expected channel", studio
    ),
    "studio_illustrate": Command(
        "source out profile style frame size blender character version preset revision options", illustrate
    ),
    "studio_versions": Command("character", studio),
    "studio_status": Command("character version", studio),
    "studio_review": Command("character version project out authors", studio),
    "studio_approve": Command("character version project", studio),
    "studio_layers": Command("character version front back at_mm", studio),
    "studio_turn": Command(
        "character version version_home against style left_style compare_style white_border without_fit diagnose proportions size seconds background plan frames continuous name flip out_dir face_study head_study full_body layers",
        studio,
    ),
    "studio_compare": Command(
        "character version against protect materials_only appearance_only expect_groups out mode size views focus isolate reference",
        studio,
    ),
    "studio_reconcile": Command("character version against take", studio),
    "studio_diagnose": Command("traces", studio),
    "studio_publish": Command(
        "character version master runtime adapter label home voice sheen project rev use", studio
    ),
    "studio_build": Command("character version master label project rev use blender quality", studio),
    "studio_sync": Command("character version project rev out label use blender mode quality", studio),
    "studio_activate": Command(
        "character version against protect materials_only appearance_only expect_groups take", studio
    ),
    "studio_actions": Command("character version", studio),
    "studio_takes": Command("character version", studio),
    "studio_render": Command("character version args preset preset_revision", studio),
    "studio_plan": Command("character version args", studio),
    "studio_check": Command("character version args", studio),
    "studio_compose": Command("character version args", studio),
    "studio_arrange": Command("character version args", studio),
}
