"""Read-only VRM 1.0 checks on finished files, including before/after simplification."""
import json
import math
from pathlib import Path
import shutil
import subprocess

from ..validation import require
from .catalog import glb
from ..runtime_paths import ROOT, settings
from ..file_info import stamp


def inspect(path,options,node):
    file=stamp(path)
    doc=glb(path)
    avatar=doc.get("extensions",{}).get("VRMC_vrm",{})
    require(avatar.get("specVersion")=="1.0","请指定自包含的 VRM 1.0 成品")
    triangles=0
    for mesh in doc["meshes"]:
        for primitive in mesh["primitives"]:
            if primitive.get("mode",4)==4:
                a=primitive.get("indices",primitive["attributes"]["POSITION"])
                triangles+=doc["accessors"][a]["count"]//3
    payload=dict(options,source=file["path"],command="check-runtime")
    proc=subprocess.run([node,str(ROOT/"scripts/avatar.mjs"),json.dumps(payload)],timeout=300,
                        capture_output=True,encoding="utf-8",errors="replace",
                        creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    require(not proc.returncode and proc.stdout.strip(),"读取 VRM 失败","runtime",detail=proc.stderr[-1400:])
    result=json.loads(proc.stdout.strip().splitlines()[-1])
    require(stamp(path)==file,"回放过程中成品已改变","stale")
    report=result["report"]
    result.update(bytes=file["size"],triangles=triangles,human_bones=sorted(avatar["humanoid"]["humanBones"]),
                  active=sorted(k for k,r in report["expressions"].items() if r["movement"]>1e-7))
    return result


def check(q):
    cfg=settings()
    node=cfg.get("node") or shutil.which("node")
    require(node and Path(node).is_file(),"需要 Node.js","dependency")
    folder=Path(q.get("modules") or cfg.get("modules") or ".").resolve()
    for dep in ("three","@pixiv/three-vrm","pngjs","gltf-validator"):
        require((folder/"node_modules"/dep/"package.json").is_file(),
                "请指定已有运行库的 modules 目录","dependency",missing=dep)
    settle=q.get("settle",24)
    drift=q.get("max_drift_deg")
    tags=q.get("require",[])
    require(type(settle) is int and settle>0,"settle 需要正整数")
    require(drift is None or type(drift) in (int,float) and math.isfinite(drift) and drift>=0,
            "max_drift_deg 需要有限非负角度")
    require(isinstance(tags,list) and all(isinstance(v,str) and v for v in tags),"require 需要表情名数组")
    options=dict(modules=str(folder),settle=settle,max_drift=drift,require=tags,
                 ffmpeg=cfg.get("ffmpeg") or shutil.which("ffmpeg"))
    if "poses" in q:
        options["poses"]=str(Path(q["poses"]).resolve(strict=True))
    current=inspect(q["path"],options,node)
    result=dict(current,scope="three-vrm",state="measured" if current["passed"] else "fail")
    if "baseline" in q:
        base=inspect(q["baseline"],options,node)
        require(base["passed"],"基准文件自身未通过回放检查","baseline",report=base["report"])
        old,new=base["report"],current["report"]
        losses=dict(human_bones=sorted(set(base["human_bones"])-set(current["human_bones"])),
                    expressions=sorted(set(old["expressions"])-set(new["expressions"])),
                    movement=sorted(set(base["active"])-set(current["active"])),
                    spring_joints=max(0,old["springs"]-new["springs"]))
        result["comparison"]=dict(baseline=base["file"],losses=losses,
                                  delta_triangles=current["triangles"]-base["triangles"],
                                  delta_bytes=current["bytes"]-base["bytes"],
                                  delta_rest_deg=new["restDriftDeg"]-old["restDriftDeg"])
        if any(losses.values()):
            result.update(passed=False,state="fail")
    if result["passed"] and current["report"]["warnings"]:
        result["state"]="review"
    return result
