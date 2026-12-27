"""Called by run.py anime-motion inside background Blender."""
import json
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from anime.motion import gait, springs


def apply(path, out):
    spec = json.loads(path.read_text(encoding="utf-8-sig"))
    if spec.keys()-{"source", "rig", "walk", "cloth","dynamics"}:
        raise ValueError("配置只接受 source、rig、walk、cloth、dynamics")
    if "cloth" in spec and "dynamics" in spec:
        raise ValueError("同一批骨链请选 cloth 或 dynamics")
    if out.exists() or out.suffix.lower() != ".blend":
        raise ValueError("输出需为未使用的 .blend")
    rig = bpy.context.scene.objects[spec["rig"]]
    tracks = []
    if "walk" in spec:
        args = dict(spec["walk"])
        data = json.loads((path.parent/args.pop("motion")).read_text(encoding="utf-8-sig"))
        strip, worst = gait(rig, data, **args)
        tracks.append(dict(action=strip.action.name, ankle_shortfall=worst,
                           start=strip.frame_start, end=strip.frame_end))
    if "cloth" in spec:
        strip, worst = springs(rig, **spec["cloth"])
        tracks.append(dict(action=strip.action.name, tip_penetration=worst,
                           start=strip.frame_start, end=strip.frame_end))
    if "dynamics" in spec:
        from anime.layered import layered
        strip,count=layered(rig,**spec["dynamics"])
        tracks.append(dict(action=strip.action.name,joints=count,
                           start=strip.frame_start,end=strip.frame_end))
    if not tracks:
        raise ValueError("请指定 walk、cloth 或 dynamics")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(out), copy=True, relative_remap=True):
        raise ValueError("另存动作工程失败")
    bpy.ops.wm.open_mainfile(filepath=str(out), load_ui=False, use_scripts=False)
    rig = bpy.context.scene.objects[spec["rig"]]
    actions = {s.action.name for t in rig.animation_data.nla_tracks for s in t.strips if s.action}
    if not all(t["action"] in actions for t in tracks):
        raise ValueError("重开后缺少生成的 NLA 动作")
    return dict(blend=str(out), rig=rig.name, tracks=tracks)


if __name__ == "__main__":
    path, out = sys.argv[sys.argv.index("--")+1:]
    print("MOTION", json.dumps(apply(Path(path), Path(out)), allow_nan=False))
