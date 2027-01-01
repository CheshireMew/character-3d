"""Disposable Blender process. Fit per-sample residuals above existing animation."""
from io import BytesIO
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parent))
from blender_bind import capability, check_topology, inverse_offsets, position, require, source_info
from blender_snapshot import extract


def sample(q,frame):
    cfg=dict(frame=frame,anchor=q["anchor"],parts={str(i):p for i,p in enumerate(q["parts"])})
    return extract(cfg)[1]


def weight(key,ob,prop,frames,j):
    """A linear hat function, including zero-weight neighbours omitted from the file."""
    frame=frames[j]
    left=frames[j-1] if j else frame-1
    right=frames[j+1] if j+1<len(frames) else frame+1
    d=key.driver_add("value").driver
    v=d.variables.new()
    v.name,v.type="strength","SINGLE_PROP"
    v.targets[0].id=ob
    v.targets[0].data_path='["'+bpy.utils.escape_identifier(prop)+'"]'
    d.type="SCRIPTED"
    d.expression=(f"strength*max(0,min((frame-({left}))/{frame-left},"
                  f"({right}-frame)/{right-frame}))")


def verify(q,data,records,enabled):
    scene=bpy.context.scene
    for item in records:
        ob=scene.objects[item["object"]]
        ob[item["control"]]=float(enabled)
        ob.update_tag()
    peaks=[]
    for j,frame in enumerate(q["frames"]):
        actual=sample(q,frame)
        peak=0.
        for i,p in enumerate(q["parts"]):
            require(np.array_equal(data[f"ids{i}"],actual[f"ids{i}"]),"源顶点映射变化")
            tag="new" if enabled and i<q["count"] else "base"
            err=np.linalg.norm(actual[f"v{i}"]-data[f"{tag}{j}_{i}"],axis=1)
            high=float(err.max())
            require(high<=q["tolerance_mm"],f"{p['object']} 帧 {frame} 顶点 {err.argmax()} 残差 {high:.6f} mm")
            peak=max(peak,high)
        peaks.append(peak)
    return peaks


def apply(data,out):
    q=json.loads(str(data["meta"]))
    require(q["file"]==source_info(),"母版已变化，请重新采样")
    require(out.suffix.lower()==".blend" and not out.exists(),"请指定新的 .blend 文件")
    scene=bpy.context.scene
    old=scene.frame_current
    records=[]
    prop=q["key"]
    require(isinstance(prop,str) and prop and len(prop.encode("utf8"))<=46,"请使用简短的修正层名称")
    for i,p in enumerate(q["parts"][:q["count"]]):
        ob=scene.objects[p["object"]]
        kind,reason=capability(ob)
        require(kind in ("static","linear") and kind==p["binding"],reason or "绑定已变更")
        require(prop not in ob,"同名控制已存在")
        _,matrix,mesh=position(ob,q["frame"],q["anchor"])
        check_topology(mesh,data[f"ids{i}"],data[f"f{i}"],p["material"],np.linalg.det(matrix)<0)
        records.append(dict(object=ob.name,binding=kind,control=prop,keys=[]))
    # Solve before adding any controls. Disabled drivers must reproduce this same baseline.
    edits=[]
    for j,frame in enumerate(q["frames"]):
        actual=sample(q,frame)
        for i,p in enumerate(q["parts"]):
            ids=data[f"ids{i}"]
            original=data[f"base{j}_{i}"]
            require(np.array_equal(ids,actual[f"ids{i}"]) and
                    np.linalg.norm(actual[f"v{i}"]-original,axis=1).max()<.0005,
                    f"{p['object']} 帧 {frame} 与源快照不一致")
            if frame==q["frame"]:
                require(np.array_equal(data[f"f{i}"],actual[f"f{i}"]),"源三角面发生变化")
            if i>=q["count"]:
                continue
            ob=scene.objects[p["object"]]
            delta=data[f"new{j}_{i}"]-original
            changed=np.linalg.norm(delta,axis=1)>1e-8
            if changed.any():
                _,matrix,_=position(ob,frame,q["anchor"])
                offsets=inverse_offsets(ob,ids[changed],matrix,delta[changed])
                edits.append((i,j,ids[changed],offsets))
    for item in records:
        ob=scene.objects[item["object"]]
        ob[prop]=1.
        ob.id_properties_ui(prop).update(min=0.,max=1.,description="Form3D sampled correction")
    for i,j,ids,offsets in edits:
        item=records[i]
        ob=scene.objects[item["object"]]
        if not ob.data.shape_keys:
            ob.shape_key_add(name="Basis",from_mix=False)
        key=ob.shape_key_add(name=f"{prop}.{q['frames'][j]}",from_mix=False)
        for idx,offset in zip(ids,offsets):
            point=key.data[int(idx)]
            point.co=np.asarray(point.co)+offset
        weight(key,ob,prop,q["frames"],j)
        item["keys"].append(dict(frame=q["frames"][j],name=key.name,vertices=len(ids)))
        ob.data.update()
    verify(q,data,records,False)
    verify(q,data,records,True)
    scene.frame_set(old)
    require(not out.exists() and q["file"]==source_info(),"输出重名或母版已变化")
    done=bpy.ops.wm.save_as_mainfile(filepath=str(out),copy=True,relative_remap=True,
                                    check_existing=True,compress=True)
    require("FINISHED" in done,"另存失败")
    bpy.ops.wm.open_mainfile(filepath=str(out),load_ui=False,use_scripts=False)
    enabled=verify(q,data,records,True)
    disabled=verify(q,data,records,False)
    return dict(path=str(out),mode="sampled_keys",verified=True,objects=records,
                frames=[dict(frame=f,max_error_mm=a,disabled_error_mm=b)
                        for f,a,b in zip(q["frames"],enabled,disabled)])


if __name__=="__main__":
    path=Path(sys.argv[sys.argv.index("--")+1])
    with np.load(BytesIO(sys.stdin.buffer.read()),allow_pickle=False) as data:
        print("FORM3D",json.dumps(apply(data,path),allow_nan=False))
