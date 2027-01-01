"""Public API and command line for the local Form3D studio."""
import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import registry as reg
from .process import environment as environment
from .process import invoke


def sync(character, version, project, out, rev=None, label=None, use=False, blender=None, mode="key", quality="standard"):
    """Write the confirmed snapshot revision to a new master, then register the converted asset."""
    from ..bridge import writeback
    from ..project_storage import ProjectStore
    folder = reg.directory(character)
    name = reg.key(version)
    dest = Path(out).resolve()
    if dest.exists() or dest.suffix.lower() != ".blend":
        raise ValueError("请指定一个新的 .blend 母版输出路径")
    if (folder / "versions" / (name+".json")).exists() or (folder / "runtime" / (name+".glb")).exists():
        raise ValueError("演播室版本已存在，请使用新版本名")
    head = reg.revision(Path(project).resolve(), rev)
    if rev is not None and head != rev:
        raise ValueError(f"当前工程为修订 {head}，请先在 Form3D 确认需要的修订")
    db = ProjectStore(project)
    try:
        result = writeback(db, dict(rev=head, out=str(dest), mode=mode, blender=blender))
    finally:
        db.close()
    if not result.get("verified"):
        raise ValueError("新母版回读检查失败")
    return dict(build(character, name, dest, label, project, head, use, blender, quality), writeback=result)


def build(character, version, master, label=None, project=None, rev=None, use=False, blender=None, quality="standard"):
    """Use the registered character converter when the native GLB would lose rig data."""
    folder = reg.directory(character)
    dest = folder / "runtime" / (reg.key(version) + ".glb")
    if (folder / "versions" / (version + ".json")).exists() or dest.exists():
        raise ValueError("该版本或输出已经存在，请使用新名称")
    dest.parent.mkdir(parents=True, exist_ok=True)
    source = reg.stamp(master)
    head = reg.revision(Path(project).resolve(), rev) if project else None
    options = dict(origin="blender")
    current = reg.active(character)
    if not current and character == "nyxie":
        raise ValueError("请先登记并启用夜希的基准播放版")
    ref = reg.status(character, current) if current else None
    adapter = ref["adapter"] if ref else "native"
    if adapter == "native" and quality != "standard":
        raise ValueError("此角色未配置多精度导出")
    if adapter == "nyxie":
        from .roles.nyxie.build import convert
        convert(master, dest, version, blender, quality=quality, reference=ref)
        options.update(adapter=ref["adapter"], origin=character+"-"+ref["version"], home=ref["home"],
                       voice=ref["voice"], sheen=ref["files"]["sheen.png"]["path"])
        label = label or ref["label"]
    else:
        from ..blender_process import blender as run_blender
        run_blender(dict(out=dest, blender=blender), master, "studio/blender_export.py", b"")
    if reg.stamp(master) != source:
        raise ValueError("导出期间母版发生更改，未登记本次播放版")
    return reg.publish(character, version, master, dest, label=label, project=project,
                       rev=head if rev is None else rev, use=use, **options)


def api(op, fields):
    q = dict(fields)
    if op == "styles":
        from .style_library import api as styles
        return styles(**q)
    if op == "illustrate":
        from .illustrate import illustrate
        return illustrate(**q)
    if op == "still":
        from .still import render
        q.setdefault("master", None)
        return render(**q)
    if op == "vrm":
        from .roles.nyxie.vrm import export
        return export(**q)
    if op == "versions":
        return dict(versions=reg.versions(**q))
    if op == "status":
        from .clearance import check
        item = reg.selection(**q)
        if item.get("adapter") == "nyxie":
            from .turn import appearance
            item = dict(item, appearance=appearance(item))
        return dict(item, staticReview=check(item))
    if op in ("review","approve"):
        from .clearance import attach, start
        item = reg.status(q.pop("character",None),q.pop("version",None))
        return (start if op=="review" else attach)(item,**q)
    if op == "layers":
        from .layers import inspect_layers
        return inspect_layers(**q)
    if op == "compare":
        from .compare import versions
        return versions(**q)
    if op == "reconcile":
        from .reconcile import reconcile
        return reconcile(**q)
    if op == "diagnose":
        from .evidence import diagnose
        return diagnose(**q)
    if op == "turn":
        from .turn import turn
        return turn(**q)
    if op == "publish":
        if q.get("character") == "nyxie" and q.get("adapter", "native") != "nyxie":
            raise ValueError("请显式使用 nyxie 表演配置")
        return reg.publish(**q)
    if op == "build":
        return build(**q)
    if op == "sync":
        return sync(**q)
    if op == "activate":
        return reg.activate(**q)
    if op == "adopt-nyxie":
        return reg.adopt_nyxie()
    args = q.pop("args", [])
    if not isinstance(args, list) or not all(isinstance(v, str) for v in args):
        raise ValueError("args 需要字符串列表")
    preset = q.pop("preset", None)
    revision = q.pop("preset_revision", None)
    item = reg.selection(**q)
    if preset or revision is not None:
        from .style_library import Library
        if op != "render" or not preset or any(v.split("=")[0]=="--style" for v in args):
            raise ValueError("实时导出使用 --preset，可附 --preset-revision，不能同时指定 --style")
        row = Library(item["character"],item["version"]).show(preset,revision)
        if not row["compatible"] or row["channel"] != "realtime":
            raise ValueError(row["reason"] or "静帧风格请使用 studio illustrate")
        item["renderPreset"] = row
    out = invoke(op, item, args)
    return out if isinstance(out, dict) else {op: out}


def cli(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="form3d studio", description="Form3D 本地演播室")
    sub = parser.add_subparsers(dest="command", required=True)
    from .illustrate import arguments as illustration_arguments
    from .style_library import arguments as style_arguments
    style_arguments(sub.add_parser("styles",help="管理共享风格、角色适配与分版本默认值"))
    illustration_arguments(sub.add_parser("illustrate", help="插画动态 · 通用线稿，输出可编辑 Blender 工程或静帧"))
    still = sub.add_parser("still", help="夜希高清母版 · Gold10 二次元部分开启静帧")
    still.add_argument("--master", help="夜希 .blend，默认取演播室当前版本登记的母版")
    still.add_argument("--out-dir", required=True, help="静帧目录")
    from .still import SHOTS
    still.add_argument("--views", nargs="+", default=["portrait", "full"], choices=list(SHOTS))
    still.add_argument("--mode", choices=("custom", "on", "off", "clay"),
                       help="HD39 材质模式，省略则读取母版设置")
    still.add_argument("--detail", action="append", metavar="部位=百分比",
                       help="临时调整一项，可重复。例如 --detail 猫耳短绒=off --detail 发束细丝=65")
    sub.add_parser("adopt-nyxie", help="按角色配置首次登记本机已有的夜希")
    sub.add_parser("versions", help="列出已登记的角色与版本").add_argument("--character")
    vrm = sub.add_parser("vrm", help="从夜希播放版拟合头发物理并导出 VRM 1.0")
    vrm.add_argument("--character", default="nyxie")
    vrm.add_argument("--version", help="未指定时采用当前启用版本")
    vrm.add_argument("--author", help="模型署名")
    action = vrm.add_mutually_exclusive_group(required=True)
    action.add_argument("--plan", action="store_true",help="只检查发束和骨架")
    action.add_argument("--out", help="新 .vrm 文件")
    evidence = sub.add_parser("diagnose", help="只读分析实时播放、物理烘焙和录制记录，以第一份为对照")
    evidence.add_argument("--trace", dest="traces", action="append", required=True, help="演播室记录 JSON，可重复")
    for name in ("status", "review", "approve", "layers", "compare", "reconcile", "turn", "activate", "publish", "build", "sync", "serve", "actions", "takes",
                 "check", "render", "plan", "compose", "arrange"):
        make = name in ("publish", "build", "sync")
        p = sub.add_parser(name)
        p.add_argument("--character", required=make)
        p.add_argument("--version", required=make or name in ("activate", "reconcile"))
        if name in ("reconcile", "activate"):
            p.add_argument("--take", nargs=3, action="append", required=name=="reconcile",
                           metavar=("SOURCE","MESH","CHANNEL"), help="核对来源版本的指定通道，其余保持基准，可重复")
        if name == "reconcile":
            p.add_argument("--against", required=True, help="合并前的基准版本")
        if name == "turn":
            from .turn import arguments
            arguments(p)
        if name in ("compare", "activate"):
            p.add_argument("--against", required=name=="compare", help="基准播放版本")
            p.add_argument("--protect", action="append", help="要求保持不变的网格名，可重复")
            p.add_argument("--materials-only", action="store_true", help="仅允许修改材质及贴图")
            p.add_argument("--appearance-only", action="store_true", help="允许材质、贴图、顶点 RGB 和金饰光泽，保留形体与绑定")
            p.add_argument("--expect-groups", type=json.loads, help="按网格和分区名指定应保留的件数，JSON 对象")
        if name == "compare":
            p.add_argument("--out", help="另存同机位静态对比图 PNG")
            p.add_argument("--mode", choices=["material","clay","wireframe","checker"])
            p.add_argument("--size", type=int, nargs=2, metavar=("W", "H"))
            p.add_argument("--views", nargs="+", help="front three left-three side left back below above 或 水平角,仰角")
            p.add_argument("--focus", action="append", help="按指定部件取景，可重复")
            p.add_argument("--isolate", action="store_true", help="只显示取景部件")
            p.add_argument("--reference", help="另附正面原画")
        if name in ("review","approve"):
            p.add_argument("--project",required=True)
        if name=="review":
            p.add_argument("--out",required=True)
            p.add_argument("--author",action="append",dest="authors",required=True)
        if name == "layers":
            p.add_argument("--front", required=True, help="预计在前方的播放版网格名")
            p.add_argument("--back", required=True, help="预计在后方的播放版网格名")
            p.add_argument("--at-mm", action="append", nargs=2, type=float, metavar=("X", "Y"),
                           help="GLB 正面投影的毫米坐标，可重复。默认取前层中心和周围四点")
        if make:
            if name in ("build", "sync"):
                p.add_argument("--quality", default="standard", help="角色精度配置，如 standard 或 light")
            if name == "sync":
                p.add_argument("--out", required=True, help="新的 Blender 母版路径")
                p.add_argument("--mode", choices=["key", "mesh"], default="key")
            else:
                p.add_argument("--master", required=True)
            p.add_argument("--label")
            p.add_argument("--project", required=name=="sync")
            p.add_argument("--rev", type=int)
            p.add_argument("--use", action="store_true", help="登记成功后立即设为活动版本")
            if name=="publish":
                p.add_argument("--runtime", required=True)
                p.add_argument("--adapter", choices=["native","nyxie"], default="native")
                for path in ("home","voice","sheen"):
                    p.add_argument("--"+path)
            else:
                p.add_argument("--blender")
        if name=="serve":
            p.add_argument("--port", type=int)
        if name in ("render","plan","arrange","compose","check"):
            p.epilog = "表演参数和示例见 form3d/studio/README.md"
            p.allow_abbrev = False
        if name == "render":
            p.add_argument("--preset")
            p.add_argument("--preset-revision", type=int)
            p.epilog = ("默认自动烘焙和复用。可传 --bake-only 只计算物理，--rebake 31-60 局部更新，"
                        "--bake auto|refresh|off，--physics auto|gpu|cpu。"
                        "实时播放用 --benchmark 秒数。示例见 form3d/studio/README.md")
        if name == "check":
            p.epilog = ("默认取每个动作的代表帧。--continuous 逐帧模拟。"
                        "可指定 --action lowlook、--id 表演名 或 --transitions lowlook:spring,spring:lowlook。"
                        "通用角色可传 --contact-map 文件.json。--ground auto 或 in-place，--mesh-contacts correct、detect 或 off。"
                        "--transitions all 检查全部有向切换。结果见 motion 和 checked，详见 form3d/studio/README.md。")
    opts, extra = parser.parse_known_args(argv)
    q = vars(opts)
    op = q.pop("command")
    try:
        if op in ("render","compose","arrange","plan","check"):
            q["args"] = extra
        elif extra:
            parser.error("参数错误 "+" ".join(extra))
        if op == "serve":
            port = q.pop("port")
            return invoke("serve", reg.selection(**q), [] if port is None else [str(port)])
        result = api(op, q)
        print(json.dumps(dict(ok=True, **result), ensure_ascii=False, allow_nan=False), flush=True)
        return 1 if op in ("compare","reconcile") and result.get("passed") is False else 0
    except (ValueError, RuntimeError, OSError, KeyError, IndexError, TypeError,
            reg.struct.error, reg.sqlite3.Error, subprocess.SubprocessError) as e:
        print(json.dumps(dict(ok=False, error=str(e)), ensure_ascii=False))
        return 1
