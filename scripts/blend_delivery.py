"""Read an existing production .blend without requiring a project manifest."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUFFIX = {"blend-review": None, "blend-clean": ".blend", "turn-sheet": ".png"}


def absolute(path, suffix):
    if not isinstance(path, (str, Path)) or not Path(path).is_absolute() or Path(path).suffix.lower() != suffix:
        raise ValueError(f"请指定 {suffix} 绝对路径")
    return Path(path).resolve()


def run(kind, source, out=None, profile=None, blender=None, ffmpeg=None):
    source = absolute(source, ".blend")
    if not source.is_file():
        raise FileNotFoundError(source)
    if SUFFIX[kind]:
        out = absolute(out, SUFFIX[kind])
        if out.exists():
            raise FileExistsError(out)
        if not out.parent.is_dir():
            raise FileNotFoundError(out.parent)
    elif out is not None:
        raise ValueError("检查工程不需要输出文件")
    if isinstance(profile, (str, Path)):
        profile = json.loads(absolute(profile, ".json").read_text(encoding="utf-8-sig"))
    if profile is not None and not isinstance(profile, dict):
        raise ValueError("profile 需要 JSON 对象或文件绝对路径")
    config = ROOT / "local.json"
    local = json.loads(config.read_text(encoding="utf-8-sig")) if config.is_file() else {}

    def tool(name, explicit):
        exe = explicit or local.get(name) or shutil.which(name)
        if not exe or not Path(exe).is_file():
            raise FileNotFoundError(f"请在 local.json 或 PATH 指定 {name}")
        return str(Path(exe).resolve())

    exe = tool("blender", blender)
    temp = ROOT / "artifacts" / ".temp"
    temp.mkdir(parents=True, exist_ok=True)
    spec = dict(kind=kind, source=str(source), profile=profile or {}, out=str(out) if out else None)
    if kind == "turn-sheet":
        ffmpeg = tool("ffmpeg", ffmpeg)
        spec["work"] = tempfile.mkdtemp(prefix="turn-sheet-", dir=temp)
    worker = Path(__file__).with_name("blender_delivery.py")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
               TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp))
    args = [exe, "-b", "--factory-startup", "--disable-autoexec", str(source),
            "--python-exit-code", "1", "--python", str(worker)]
    proc = subprocess.run(args, input=json.dumps(spec, allow_nan=False).encode(),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
                          timeout=3600 if kind == "turn-sheet" else 600)
    log = proc.stdout.decode("utf8", "replace")
    replies = [s[9:] for s in log.splitlines() if s.startswith("DELIVERY ")]
    if proc.returncode or not replies:
        saved = f"另存文件未通过回读，请勿交付 {out}\n" if out and out.exists() else ""
        raise RuntimeError(saved + log[-1800:])
    data = json.loads(replies[-1])
    if "invalid" in data:
        raise ValueError(data["invalid"])
    if kind == "turn-sheet":
        cmd = [ffmpeg, "-loglevel", "error", "-n"]
        for view in data["views"]:
            cmd += ["-i", str(Path(spec["work"]) / (view + ".png"))]
        cmd += ["-filter_complex", "[0:v][1:v][2:v]hstack=inputs=3", "-map_metadata", "-1",
                "-frames:v", "1", "-pix_fmt", "rgb24", "-update", "1", str(out)]
        result = subprocess.run(cmd, capture_output=True, timeout=180)
        if result.returncode:
            raise RuntimeError(result.stderr.decode("utf8", "replace")[-1200:])
    if out and (not out.is_file() or not out.stat().st_size):
        raise RuntimeError(f"未生成目标文件 {out}")
    return data
