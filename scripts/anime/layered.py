"""Transfer evaluated Blender drivers to the original layered spring solver and back to NLA."""
import json
import math
from pathlib import Path
import shutil
import subprocess

import bpy
from mathutils import Matrix, Quaternion
from action_tools import clip
from anime.motion import _check, _channels


def layered(rig, first, last, chest, lines, swings, root=None, velocity=None, gust=0, contacts=None):
    if not lines or not swings or first>=last:
        raise ValueError("需要骨链、分层求解参数和至少两帧")
    scene=bpy.context.scene
    dt=scene.render.fps_base/scene.render.fps
    unit=scene.unit_settings.scale_length
    rot=Matrix.Rotation(-math.pi/2,4,"X")
    drivers={chest}
    if root:
        drivers.add(root)
    def transform(m):
        p,q,scale=m.decompose()
        if max(abs(s-1) for s in scale)>1e-4:
            raise ValueError("请使用单位缩放的 FK 骨架，驱动骨不支持缩放关键帧")
        return [*(p*unit),*q]
    bones=rig.data.bones
    refs={}
    names={}
    for key,chain in lines.items():
        if not chain or not bones[chain[0]].parent:
            raise ValueError("每条链都需要独立的父骨")
        parent=bones[chain[0]].parent
        drivers.add(parent.name)
        offsets=[]
        for i,name in enumerate(chain):
            b=bones[name]
            if b.parent!=parent or (i and not b.use_connect):
                raise ValueError("链中的关节需要首尾相连")
            offsets.append(transform(parent.matrix_local.inverted()@b.matrix_local))
            names[key+"_"+str(i)]=name
            parent=b
        offsets.append([0,b.length*unit,0,1,0,0,0])
        refs[key]=dict(anchor=bones[chain[0]].parent.name,offsets=offsets)
    _check(rig,list(names.values()))
    surfaces={}
    if sorted(k for g in swings for k in g["chains"])!=sorted(lines):
        raise ValueError("每条链需要且只能属于一层")
    for g in [*swings,*(contacts or {}).values()]:
        for l in g.get("inside",[])+g.get("outside",[]):
            drivers.update((l["a"],l["b"]))
        if "glove" in g:
            drivers.add(g["glove"])
        if "lies" in g:
            n=g["lies"]["on"]
            ob=scene.objects[n]
            if ob.type!="MESH" or not ob.data.vertices:
                raise ValueError("胸前约束需要绑定空间的参考网格")
            mat=rot@ob.matrix_world
            surfaces[n]=[list((mat@v.co)*unit) for v in ob.data.vertices]
    if drivers.intersection(names.values()) or drivers.intersection(surfaces):
        raise ValueError("驱动骨、求解骨和表面不能重名")
    # The chest relief and chain orientations are measured in rest space.
    rest={n:transform(rot@rig.matrix_world@bones[n].matrix_local) for n in drivers}
    frames=[]
    before=scene.frame_current
    try:
        for frame in range(first,last+1):
            scene.frame_set(frame)
            obj=rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
            frames.append({n:transform(rot@obj.matrix_world@obj.pose.bones[n].matrix) for n in drivers})
    finally:
        scene.frame_set(before)
    job=dict(rest=rest,frames=frames,surface=surfaces,dt=dt,lines=refs,chest=chest,
             swings=swings,contacts=contacts,root=root,velocity=velocity,gust=gust)
    here=Path(__file__).resolve().parent
    config=here.parents[1]/"local.json"
    local=json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
    host=local.get("node") or shutil.which("node")
    if not host:
        raise ValueError("请配置 Node")
    proc=subprocess.run([host,str(here/"solve.mts")],input=json.dumps(job,allow_nan=False).encode(),
                        capture_output=True,timeout=300)
    if proc.returncode:
        raise ValueError(proc.stderr.decode("utf8","replace")[-1400:])
    rotations=json.loads(proc.stdout)
    if names.keys()!=rotations.keys():
        raise ValueError("返回的骨骼与输入不符")
    curves,prev={},{}
    for key,track in rotations.items():
        if len(track)!=len(frames):
            raise ValueError("求解帧数不符")
        for i,row in enumerate(track):
            _channels(curves,prev,rig.pose.bones[names[key]],Quaternion(row).to_matrix().to_4x4(),i)
    return clip(rig,"Pilot layers",curves,start=first,interpolation="LINEAR"),len(names)
