"""Locate Blender and run an isolated script with a JSON payload."""

import json
import os
import shutil
import subprocess
from pathlib import Path

from .validation import require

HERE = Path(__file__).resolve().parent


def blender_path(q):
    config = HERE.parent / "local.json"
    local = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
    exe = q.get("blender") or local.get("blender") or shutil.which("blender")
    require(exe and Path(exe).is_file(), "请在 local.json 或 blender 字段指定 Blender")
    return str(Path(exe).resolve())


def blender(q, source, script, payload, *, memory=False, import_glb=False, timeout=300):
    exe = blender_path(q)
    source = Path(source).resolve()
    suffix = ".glb" if import_glb else ".blend"
    require(source.suffix.lower() == suffix and source.is_file(), f"请指定已保存的 {suffix}")
    out = None if memory else Path(q["out"]).resolve()
    if not memory:
        require(out.parent.is_dir() and not out.exists(), "请指定已有目录中的新文件名", "exists")
    tmp = HERE.parent / "artifacts" / ".temp"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    if tmp.is_dir():
        env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    args = [
        str(exe),
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        *([] if import_glb else [str(source)]),
        "--python-exit-code",
        "1",
        "--python",
        str(HERE / script),
        "--",
        *([] if memory else [str(out)]),
    ]
    try:
        proc = subprocess.run(
            args, input=payload, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, timeout=timeout
        )
        text = proc.stdout.decode("utf-8", "replace")
        ok = proc.returncode == 0
    except subprocess.TimeoutExpired as exc:
        text = (exc.stdout or b"").decode("utf-8", "replace") + "\nBlender 执行超时"
        ok = False
    replies = [line[7:] for line in text.splitlines() if line.startswith("FORM3D ")]
    if not ok or not replies:
        saved = q.get("out")
        if saved and "FORM3D_SAVED " + json.dumps(str(saved)) in text.splitlines() and Path(saved).is_file():
            require(
                False,
                "工程已另存，后续预览或补丁未完成",
                "partial_output",
                saved=str(saved),
                log=text[-1500:],
            )
        require(False, text[-1500:], "blender", output=str(out) if out else None)
    require(memory or out.is_file(), text[-1500:], "blender", output=str(out))
    return json.loads(replies[-1])
