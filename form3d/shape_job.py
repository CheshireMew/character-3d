"""Portable Blender application of the same profile edits as Form3D drafts."""
import json
from pathlib import Path
from .validation import fields, require, positive, vec
from .shape_field import Profile


def run(q):
    job=dict(q)
    edits=job["edits"]
    require(isinstance(edits,list) and edits,"至少给出一项截面塑形")
    for e in edits:
        Profile(e)
        require(e.get("op","profile_sculpt")=="profile_sculpt" and ("part" in e)!=("parts" in e),
                "使用 profile_sculpt 并指定 part 或 parts")
        names=e["parts"] if "parts" in e else [e["part"]]
        require(isinstance(names,list) and names and all(isinstance(n,str) and n.strip() for n in names)
                and len(set(names))==len(names),"网格名不能为空或重复")
    key=job.get("key","Form3D.Profile")
    require(isinstance(key,str) and key.strip() and len(key.encode())<64,"形态键名称过长或为空")
    return execute(job,"blender_shape.py")


def rebuild(q):
    from .rail_surface import instances
    from .plates import fabricate
    design=q["design"]
    require(isinstance(design,dict) and isinstance(design.get('pieces'),list) and design["pieces"],
            "需要 design.pieces")
    for part in design["pieces"]:
        for name,_,v,f,c in instances(part,design.get("drawings",{})):
            if name==part["name"] and part.get("plate"):
                for _,style,*_ in fabricate(part,v,f,c):
                    finishes=[style["material"],*(m for m,_ in style["bands"])]
                    if style.get("edge"):
                        finishes.append(style["edge"])
                    require(all(k in design["materials"] for k in finishes),"分片使用了未定义的材质")
    return execute(dict(q),"blender_rebuild.py")


def refine(q):
    from .refine_field import validate
    validate(q)
    return execute(dict(q),"blender_refine.py")


def execute(job,script):
    from .blender_process import blender
    require(type(job.get("frame",1)) is int,"frame 需要整数")
    require(job.get("device","SCENE") in ("SCENE","CPU","OPTIX","CUDA"),"不支持的渲染设备")
    require(type(job.get("samples",12)) is int and 1<=job.get("samples",12)<=4096,"请指定 1 至 4096 次采样")
    outputs=set()
    def target(d,k,suffix):
        if k not in d:
            return
        p=Path(d[k]).resolve()
        require(p.suffix.lower()==suffix and p.parent.is_dir() and not p.exists() and p not in outputs,
                f"请指定新文件，扩展名为 {suffix}，路径不可重复 {p}")
        d[k]=str(p)
        outputs.add(p)
    target(job,"patch",".npz")
    target(job,"out",".blend")
    require(isinstance(job.get('shots',[]),list),"shots 需要数组")
    shots=[]
    for item in job.get("shots",[]):
        fields(item,"center_mm width_mm size yaw_deg elevation_deg before after")
        shot=dict(item)
        require({"before","after"} & shot.keys(),"需要 before 或 after 输出路径")
        vec(shot["center_mm"])
        positive(shot["width_mm"],"width_mm")
        vec([shot.get("yaw_deg",0),shot.get("elevation_deg",0)],2)
        require(isinstance(shot["size"],list) and len(shot["size"])==2 and all(type(x) is int and
                64<=x<=8192 for x in shot["size"]),"size 需要 [宽,高]，各 64 至 8192 像素")
        for label in ("before","after"):
            target(shot,label,".png")
        shots.append(shot)
    job.update(shots=shots,source=str(Path(job['source']).resolve()))
    result = blender(job,job['source'],script,json.dumps(job,allow_nan=False).encode(),memory=True,timeout=1800)
    saved = job.get("out")
    require(result.get("out") == saved and (not saved or Path(saved).is_file() and Path(saved).stat().st_size),
            "工程另存结果与请求不符", "blender", output=saved)
    missing = [str(p) for p in outputs if not p.is_file() or not p.stat().st_size]
    require(not missing, "预览或补丁缺失", "partial_output" if saved else "blender", saved=saved, missing=missing)
    return result
