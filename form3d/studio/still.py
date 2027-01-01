"""Fixed Gold10 look for stills from an editable Nyxie master. No registration or activation."""
from pathlib import Path
import json
import shutil
import subprocess

from . import registry as reg
from .process import environment

HERE = Path(__file__).resolve().parent
# Width, height, horizontal and vertical center (cm), camera width on the long axis,
# yaw and elevation (degrees). Keep the framing independent of edited object bounds.
SHOTS = {
    "portrait": [1080, 1280, 0, 133.4, 88, 0, 0, 24],
    "full": [1152, 2048, 0, 86.6, 184.2, 0, 0, 28],
    "face": [1380, 1588, 0, 151.05, 47.45, 0, 0, 32],
    "fringe": [1632, 1200, 0, 155.15, 17.8, 0, 0, 34],
    "tips": [1456, 1136, -12.0, 144.6, 13.4, 0, 0, 32],
    "ear": [1320, 1200, -12.55, 162.95, 14.25, -10, 1.8, 32],
    "hair-turn": [1360, 1360, 3.4, 154.0, 43.4, 21, 4, 30],
    "eye": [1440, 960, 4.36, 149.69, 7.78, 0, 0, 44],
    "chest": [1440, 1200, 0, 129.8, 17.1, 0, 0, 36],
    "shoes": [1440, 1152, 0, 12.3, 25.8, 0, 37, 36],
    "back": [1080, 1280, 0, 133.4, 88, 180, 0, 24],
}


def render(master, out_dir, views=("portrait", "full"), mode=None, detail=None):
    if master is None:
        current = reg.selection(character="nyxie")
        reg.require_ready(current)
        master = current["files"]["master"]["path"]
        if Path(master).suffix.lower() != ".blend":
            raise ValueError("当前播放版没有登记 Blender 母版，请指定 --master")
    source = Path(master).resolve(strict=True)
    if source.suffix.lower() != ".blend" or not views or any(v not in SHOTS for v in views):
        raise ValueError("请选择夜希 .blend 母版和已定义的机位")
    if mode not in (None, "custom", "on", "off", "clay"):
        raise ValueError("无效的高清材质模式")
    if detail and mode in ("on", "off"):
        raise ValueError("请使用 custom 或 clay 模式进行单项调整")
    if isinstance(detail, dict):
        detail = [f"{k}={v}" for k, v in detail.items()]
    if isinstance(detail, str):
        detail = [detail]
    item = reg.selection(character="nyxie", version="Fusion10-Gold10")
    reg.require_ready(item)
    if item["defaultStyle"] != "anime-partial" or not Path(item["files"]["sheen.png"]["path"]).is_file():
        raise ValueError("请检查 Gold10 部分开启配置和发丝高光资源")
    env = environment(item)
    cfg = reg.settings()
    blender = cfg.get("blender") or shutil.which("blender")
    if not blender or not Path(blender).is_file():
        raise ValueError("请在 local.json 配置 Blender")
    out = Path(out_dir).resolve()
    work = Path(env["TEMP"]) / "still"
    work.mkdir(exist_ok=True)
    if shutil.disk_usage(work).free < 450 * 1024**2:
        raise ValueError("临时目录空间不足")
    # The GLB supplies the studio's material coefficients only. No GLB mesh or pose.
    with open(item["files"]["runtime"]["path"], "rb") as f:
        f.seek(12)
        size = int.from_bytes(f.read(4), "little")
        if f.read(4) != b"JSON":
            raise ValueError("Gold10 材质描述无法读取")
        gltf = json.loads(f.read(size))
    data = gltf["scenes"][0]["extras"]["nyxie"]
    plan = dict(style=item["defaultStyle"], look=data["look"], background="#f2f1f9",
                materials={m["name"]: m for m in gltf["materials"]},
                shots={v: SHOTS[v] for v in views}, source=str(source),
                requestedMode=mode, requestedDetails=detail)
    env.update(OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    # The shared GPU scratch buffers must describe exactly one master at a time.
    import msvcrt
    with (work / "render.lock").open("a+b") as lock:
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise ValueError("上一组夜希静帧仍在渲染") from exc
        (work / "shot.json").write_text(json.dumps(plan), "utf8")
        def run(command):
            p = subprocess.run(command, env=env, cwd=work, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, encoding="utf8", errors="replace")
            if p.returncode:
                raise ValueError(p.stdout[-2200:])
        run([blender, "-b", "--factory-startup", "--disable-autoexec", "-t", "5",
             "--python-exit-code", "1", "-P", str(HERE / "blender_still.py"), "--", str(work)])
        out.mkdir(parents=True, exist_ok=True)
        plan = json.loads((work / "shot.json").read_text("utf8"))
        clay = plan.get("mode") == "clay"
        images = {v: str(out / f"{source.stem}-{v}.png") for v in plan["shots"]}
        if clay:
            for key, path in images.items():
                shutil.copyfile(work / (key + ".png"), path)
        else:
            run(["node", str(HERE / "still.mjs"), str(out)])
    result = dict(master=str(source), style="clay" if clay else plan["style"],
                  reference=item["version"], images=images)
    if not clay and plan.get("baseColorSource"):
        result["baseColorSource"] = plan["baseColorSource"]
    if "mode" in plan:
        result.update(mode=plan["mode"], details=plan["details"])
    return result
