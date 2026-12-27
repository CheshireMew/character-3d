"""Public API and command line for the local Form3D studio."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from uuid import uuid4

from . import registry as reg


def sync(character, version, project, out, rev=None, label=None, use=False, blender=None, mode="key", quality="standard"):
    """Write the confirmed snapshot revision to a new master, then register the converted asset."""
    from ..project import Project
    from ..bridge import writeback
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
    db = Project(str(project))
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
        from ..bridge import blender as run_blender
        run_blender(dict(out=dest, blender=blender), master, "studio/blender_export.py", b"")
    if reg.stamp(master) != source:
        raise ValueError("导出期间母版发生更改，未登记本次播放版")
    return reg.publish(character, version, master, dest, label=label, project=project,
                       rev=head if rev is None else rev, use=use, **options)


def environment(item):
    cfg = reg.settings()
    env = dict(os.environ, FORM3D_SELECTION=json.dumps(item, ensure_ascii=False),
               FORM3D_PYTHON=sys.executable, FORM3D_JSON="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1")
    temp = reg.WORK / item["character"] / item["version"]
    temp.mkdir(exist_ok=True, parents=True)
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    tools = Path(sys.executable).resolve().parents[1]
    py = tools / "Python312/python.exe"
    env.setdefault("FORM3D_SPEECH_PYTHON", cfg.get("speechPython") or (str(py) if py.exists() else sys.executable))
    if not any([env.get("NYXIE_WEBGL"), env.get("FORM3D_WEBGL"), cfg.get("headless")]):
        found = sorted((tools / "playwright").glob("chromium_headless_shell-*/**/chrome-headless-shell.exe"))
        if found:
            env["FORM3D_WEBGL"] = str(found[-1])
    return env


def invoke(command, item, args):
    reg.require_ready(item)
    env = environment(item)
    if command in {"compose", "arrange", "plan"} and item["adapter"] == "native":
        raise ValueError("此角色没有绑定口型、台词与动作库")
    if command == "compose":
        program = [env["FORM3D_SPEECH_PYTHON"], "-B", "-X", "utf8", str(reg.CODE / "compose.py")]
    else:
        name = {"serve": "server", "arrange": "arrange"}.get(command, "export")
        program = [reg.settings().get("node") or shutil.which("node") or "node", str(reg.CODE / (name+".mjs"))]
    fixed = {"takes": ["--list"], "actions": ["--catalog"], "plan": ["--plan"],
             "check": ["--check-actions"]}.get(command, [])
    if command == "render" and "--frames" in args and "--tag" not in args:
        fixed += ["--tag", "view-"+uuid4().hex[:10]]
    if command == "serve":
        return subprocess.call(program+args, env=env)
    run = subprocess.run(program+fixed+args, env=env, capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    if run.returncode:
        raise ValueError((run.stderr.strip() or run.stdout.strip() or "演播室执行失败")[-1800:])
    text = run.stdout.strip()
    try:
        return json.loads(text)
    except ValueError:
        return json.loads(text.splitlines()[-1])


def api(op, fields):
    q = dict(fields)
    if op == "versions":
        return dict(versions=reg.versions(**q))
    if op == "status":
        return reg.status(**q)
    if op == "layers":
        from .layers import inspect_layers
        return inspect_layers(**q)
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
    item = reg.selection(**q)
    out = invoke(op, item, args)
    return out if isinstance(out, dict) else {op: out}


def cli(argv):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="form3d studio", description="Form3D 本地演播室")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("adopt-nyxie", help="按角色配置首次登记本机已有的夜希")
    sub.add_parser("versions", help="列出已登记的角色与版本").add_argument("--character")
    for name in ("status", "layers", "activate", "publish", "build", "sync", "serve", "actions", "takes",
                 "check", "render", "plan", "compose", "arrange"):
        make = name in ("publish", "build", "sync")
        p = sub.add_parser(name)
        p.add_argument("--character", required=make)
        p.add_argument("--version", required=make or name=="activate")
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
        return 0
    except (ValueError, RuntimeError, OSError, KeyError, IndexError, TypeError,
            reg.struct.error, reg.sqlite3.Error, subprocess.SubprocessError) as e:
        print(json.dumps(dict(ok=False, error=str(e)), ensure_ascii=False))
        return 1
