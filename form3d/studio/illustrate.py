"""Role-independent counterpart to the studio's actor-specific anime-cel-fit."""

import json
from pathlib import Path


def arguments(p):
    p.add_argument("--source", help="原始 .blend 或 .glb，省略时取登记的播放版")
    p.add_argument("--character")
    p.add_argument("--version")
    p.add_argument("--preset", help="风格库中的静帧预设")
    p.add_argument("--revision", type=int)
    p.add_argument("--options", help="临时覆盖参数 JSON")
    p.add_argument("--out", required=True, help="新的 .blend 或 .png")
    p.add_argument("--style", default="anime-cel-common", choices=["anime-cel-common"])
    p.add_argument("--profile", help="可选的局部配色、材质分组和机位 JSON")
    p.add_argument("--frame", type=int, help="默认沿用原文件的当前帧")
    p.add_argument("--size", type=int, nargs=2, metavar=("W", "H"))
    p.add_argument("--blender")


def illustrate(
    source=None,
    out=None,
    profile=None,
    frame=None,
    size=None,
    blender=None,
    style="anime-cel-common",
    character=None,
    version=None,
    preset=None,
    revision=None,
    options=None,
):
    from ..blender_process import blender as run
    from ..validation import require
    from .cel_style import validate

    from .style_library import Library, _object
    from .catalog import require_ready

    lib = Library(character, version)
    if source is None:
        require(lib.item is not None, "请提供 --source 或登记过的 --character")
        require_ready(lib.item)
        from .clearance import require_motion

        require_motion(lib.item)
        source = lib.item["files"]["runtime"]["path"]
    source, out = Path(source).resolve(), Path(out).resolve()
    require(style == "anime-cel-common", "请选择 anime-cel-common")
    require(out.suffix.lower() in (".png", ".blend"), "输出格式为 .png 或 .blend")
    if isinstance(profile, (str, Path)):
        profile = json.loads(Path(profile).read_text(encoding="utf-8-sig"))
    require(revision is None or preset, "指定修订号时需要 --preset")
    row = (
        lib.current("illustration")
        if character and not preset
        else lib.show(preset or style, revision)
    )
    require(row["channel"] == "illustration", "实时风格请使用 studio render")
    settings = validate(
        {
            **row["settings"],
            **(_object(profile) if profile is not None else {}),
            **(_object(options) if options is not None else {}),
        }
    )
    identity = dict(
        id=row["id"], revision=row["revision"], character=character, version=lib.version
    )
    if size is not None:
        require(
            len(size) == 2 and all(isinstance(i, int) and i >= 64 for i in size),
            "尺寸应为两个不小于 64 的整数",
        )
    glb = source.suffix.lower() == ".glb"
    spec = dict(
        settings=settings,
        source=str(source) if glb else None,
        frame=frame,
        size=size,
        preset=identity,
    )
    result = run(
        dict(out=str(out), blender=blender),
        source,
        "studio/blender_illustrate.py",
        json.dumps(spec).encode(),
        import_glb=glb,
        timeout=900,
    )
    return dict(result, preset=identity)
