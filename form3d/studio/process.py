"""Run Studio tools with the selected character and runtime."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from . import registry as reg


def environment(item):
    cfg = reg.settings()
    env = dict(
        os.environ,
        FORM3D_SELECTION=json.dumps(item, ensure_ascii=False),
        FORM3D_PYTHON=sys.executable,
        FORM3D_JSON="1",
        PYTHONIOENCODING="utf-8",
        PYTHONDONTWRITEBYTECODE="1",
    )
    temp = reg.WORK / item["character"] / item["version"]
    temp.mkdir(exist_ok=True, parents=True)
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    tools = Path(sys.executable).resolve().parents[1]
    py = tools / "Python312/python.exe"
    env.setdefault(
        "FORM3D_SPEECH_PYTHON", cfg.get("speechPython") or (str(py) if py.exists() else sys.executable)
    )
    if not any([env.get("NYXIE_WEBGL"), env.get("FORM3D_WEBGL"), cfg.get("headless")]):
        found = sorted((tools / "playwright").glob("chromium_headless_shell-*/**/chrome-headless-shell.exe"))
        if found:
            env["FORM3D_WEBGL"] = str(found[-1])
    return env


def invoke(command, item, args, *, turn=None, other=None, root=None):
    reg.require_ready(item)
    from .clearance import MOTION, require_motion

    if command in MOTION:
        require_motion(item, root=root if other is None else None)
    env = environment(item)
    env.pop("FORM3D_TURN", None)
    if turn is not None:
        if root and other is None:
            env["FORM3D_STUDIO_HOME"] = str(root)
        env["FORM3D_TURN"] = json.dumps(
            dict(spec=turn, other=other, root=str(root) if root else None), ensure_ascii=False
        )
    if command in {"compose", "arrange", "plan"} and item["adapter"] == "native":
        raise ValueError("此角色没有绑定口型、台词与动作库")
    if command == "compose":
        program = [env["FORM3D_SPEECH_PYTHON"], "-B", "-X", "utf8", str(reg.CODE / "compose.py")]
    else:
        name = {"serve": "server", "arrange": "arrange"}.get(command, "export")
        program = [
            reg.settings().get("node") or shutil.which("node") or "node",
            str(reg.CODE / (name + ".mjs")),
        ]
    fixed = {
        "takes": ["--list"],
        "actions": ["--catalog"],
        "plan": ["--plan"],
        "check": ["--check-actions"],
    }.get(command, [])
    if command in ("render", "turn") and "--frames" in args and "--tag" not in args:
        fixed += ["--tag", "view-" + uuid4().hex[:10]]
    if command == "serve":
        return subprocess.call(program + args, env=env)
    run = subprocess.run(
        program + fixed + args, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if run.returncode:
        raise ValueError((run.stderr.strip() or run.stdout.strip() or "演播室执行失败")[-1800:])
    text = run.stdout.strip()
    try:
        return json.loads(text)
    except ValueError:
        return json.loads(text.splitlines()[-1])
