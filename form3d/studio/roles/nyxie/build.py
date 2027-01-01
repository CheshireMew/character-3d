"""Re-create the Nyxie playback asset from the existing performance rig and an approved master."""
from pathlib import Path
import json
import os
import shutil
import subprocess

from ... import registry as reg


def defaults():
    return json.loads(reg.read(Path(__file__).with_name("profile.json")))


def binding_profile(reference=None):
    """Migrate the original atlas tags once. New exports carry their own labels."""
    import numpy as np
    from . import nyxie_glb
    from .wardrobe import seam_ids
    source = reference or reg.status()
    folder = reg.directory(source["character"])
    cfg = defaults()
    asset, legacy = cfg["bootstrap"], cfg["compatibility"]
    config = folder / "bindings.json"
    if not config.exists():
        # One-time import of the archived Nyxie-06 UV layout.
        folder.mkdir(parents=True, exist_ok=True)
        base = Path(source["home"]).parent
        path = folder / asset["mapping"]
        rig, face = base / asset["rig"], base / asset["face"]
        with np.load(path, allow_pickle=False) as mp:
            def members(group, start, end):
                return mp[group+".objects"][np.unique(mp[group+".oid"][start:end])].tolist()
            profile = dict(schema=1, mapping=str(path), rig=str(rig), face=str(face),
                           trims={k: {slot: members(k, *span) for slot, span in v.items()}
                                  for k, v in legacy["trims"].items()},
                           facing=dict(panel=members("Coat", legacy["facing"]["start"], None)[0],
                                       clearance=legacy["facing"]["clearance"],
                                       ids=np.unique(mp["Coat.v"][legacy["facing"]["start"]:]).tolist()),
                           seamIDs={k:v.tolist() for k,v in seam_ids(nyxie_glb.load(rig)).items()})
        with config.open("x", encoding="utf-8") as fp:
            json.dump(profile, fp, ensure_ascii=False)
    data = json.loads(reg.read(config))
    if data["schema"] != 1:
        raise ValueError("请更新夜希绑定描述")
    return {**cfg, **data}


def convert(master, dest, version, blender=None, verify=False, quality="standard", reference=None):
    cfg = reg.settings()
    exe = blender or cfg.get("blender") or shutil.which("blender")
    if not exe or not Path(exe).is_file():
        raise ValueError("请指定 Blender")
    master = Path(master).resolve(strict=True)
    if master.suffix.lower() != ".blend":
        raise ValueError("夜希转换需要 Blender 母版")
    ref = reference or reg.status()
    profile = binding_profile(ref)
    if quality not in profile["quality"]:
        raise ValueError("没有这个精度配置 " + quality)
    inputs = dict(mapping=profile.pop("mapping"), rig=profile.pop("rig"),
                  appearance=ref["files"]["runtime"]["path"], face=profile.pop("face"))
    if any(x for x in ref["changed"] if x != "master"):
        raise ValueError("参考播放版或角色资源已改变，请检查 " + ref["version"])
    stamps = {k: reg.stamp(p) for k,p in inputs.items()}
    job = dict(version=version, quality=quality, verify=verify, profile=profile, **{k:v["path"] for k,v in stamps.items()})
    tmp = reg.WORK / reg.key(ref["character"]) / reg.key(version)
    tmp.mkdir(parents=True, exist_ok=True)
    opt = Path(cfg.get("modules", reg.ROOT)) / "node_modules/meshoptimizer/meshopt_simplifier.js"
    env = dict(os.environ, TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp), PYTHONDONTWRITEBYTECODE="1",
               PYTHONUTF8="1", FORM3D_NODE=cfg.get("node") or shutil.which("node") or "node")
    env.setdefault("NYXIE_MESHOPT", str(opt))
    if not Path(env["NYXIE_MESHOPT"]).is_file():
        raise ValueError("找不到本机 meshoptimizer")
    run = subprocess.run([str(exe), "-b", "--factory-startup", "--disable-autoexec", str(master),
                          "--python-exit-code", "1", "--python", str(Path(__file__).with_name("blender_nyxie.py")),
                          "--", str(dest)], input=json.dumps(job).encode(), stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, timeout=600, env=env)
    text = run.stdout.decode("utf8", "replace")
    lines = [line[7:] for line in text.splitlines() if line.startswith("FORM3D ")]
    if run.returncode or not lines:
        raise ValueError(text[-1600:])
    report = json.loads(lines[-1])
    if any(reg.stamp(inputs[k]) != v for k, v in stamps.items()):
        raise ValueError("转换期间绑定文件发生变化，请检查并使用新版本名")
    return report
