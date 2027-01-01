"""Per-material Blender controls and comparisons of registered render variants."""
import json
from pathlib import Path

import numpy as np

from .validation import fields, require, positive, vec
from .blender_process import blender

OPS = {"look_inspect":"source blender",
       "look_blend":"source out materials lights blender",
       "look_study":"reference regions stages guide marks_px"}
SCHEMA = dict(material="objects tint roughness normal flow outline shade shadow inputs label",
    normal="direction strength",flow="attribute across along depth",
    outline="attribute weight color width strength",shade="direction range gain",
    shadow="attribute color strength",inputs="[{node,socket,value}]",
    lights="by light name: energy color size use_shadow",
    study="reference: image path; regions: {name:[left,top,right,bottom]}; stages: [{label,image,change}] in order")


def number(x,lo=0.,hi=1.):
    require(type(x) in (int,float) and lo<=x<=hi,"控制值超出允许范围")


def color(v,ceiling=1.):
    a=vec(v)
    require(a.min()>=0 and a.max()<=ceiling,"颜色使用非负线性 RGB")


def check(q):
    materials,lights=q.get("materials",{}),q.get("lights",{})
    require(isinstance(materials,dict) and isinstance(lights,dict) and (materials or lights),"请提供材质或光源")
    for name,spec in materials.items():
        fields(spec,SCHEMA["material"])
        require(spec.keys()-{"label","objects"},"材质缺少参数")
        if "objects" in spec:
            names=spec["objects"]
            require(isinstance(names,list) and names and all(isinstance(n,str) and n for n in names)
                    and len(names)==len(set(names)),"objects 需要不重复的对象名")
        if "tint" in spec:
            color(spec["tint"],8.)
        if "roughness" in spec:
            number(spec["roughness"])
        if "inputs" in spec:
            require(isinstance(spec["inputs"],list) and spec["inputs"],"inputs 需要非空列表")
            for e in spec["inputs"]:
                fields(e,"node socket value")
                require(isinstance(e["node"],str) and e["node"] and
                        (isinstance(e["socket"],str) or type(e["socket"]) is int and e["socket"]>=0),
                        "需要节点名与输入端口")
                v=np.asarray(e["value"])
                require(v.ndim<=1 and v.dtype.kind in "iufb" and np.isfinite(v).all(),"节点输入需要有限的数值")
        for key in ("normal","flow","outline","shade","shadow"):
            if key not in spec:
                continue
            o=spec[key]
            fields(o,SCHEMA[key])
            if key in ("normal","shade"):
                require(np.linalg.norm(vec(o["direction"]))>1.e-8,"方向不能为零")
            if key in ("normal","outline","shadow"):
                number(o["strength"])
            if key in ("outline","shadow"):
                color(o["color"])
            if key=="shadow" or "attribute" in o:
                require(isinstance(o["attribute"],str) and o["attribute"],"缺少属性名")
            if key=="outline":
                positive(o["width"],"width")
                if "weight" in o:
                    require(isinstance(o["weight"],str) and o["weight"],"需要描边权重属性名")
            if key=="flow":
                number(o["depth"])
                positive(o["across"],"across")
                positive(o["along"],"along")
            if key=="shade":
                a,b=vec(o["range"],2)
                require(-1<=a<b<=1 and min(vec(o["gain"],2))>=0,"明暗范围无效")
    for spec in lights.values():
        fields(spec,"energy color size use_shadow")
        require(spec,"灯光缺少参数")
        if "color" in spec:
            color(spec["color"])
        if "energy" in spec:
            number(spec["energy"],0.,1.e10)
        if "size" in spec:
            positive(spec["size"],"size")
        if "use_shadow" in spec:
            require(type(spec["use_shadow"]) is bool,"use_shadow 需要布尔值")


def study(q):
    """Ablation with region-specific measures; no combined beauty score."""
    import cv2
    from .art_reference import Artwork, allowed, box, inside
    from .fitting.reference import load
    rows=q["stages"]
    require(isinstance(rows,list) and len(rows)>=2 and isinstance(q["regions"],dict) and q["regions"],
            "请给出原画、至少两版同机位渲染和比较区域")
    source=load(dict(image=q["reference"]))
    first=load(rows[0])
    guide=q.get("guide",{})
    art=Artwork(source,first.size,guide)
    ref=art.image
    w,h=ref.size
    # Keep the support of the blur out of excluded artwork, in every variant.
    valid=art.interior(12)
    targets=q.get("marks_px",{})
    require(isinstance(targets,dict) and not set(targets).intersection(guide.get("anchors",{})),
            "实测点与对齐点需分别命名")
    marks={}
    for key,p in targets.items():
        point=vec(p,2)
        require(inside(point,art.info["art_size"]),"原画测量点越界",mark=key)
        aligned=art.project(point[None,:])
        require(allowed(art.valid,aligned)[0],"原画测量点在排除区或画幅外",mark=key)
        marks[key]=aligned[0]
    boxes={}
    for name,b in q["regions"].items():
        x,y,u,v=box(b,(w,h),8)
        require(valid[y:v,x:u].sum()>=64,"排除无效区域后可比较的像素不足",region=name)
        boxes[name]=(slice(y,v),slice(x,u))
    def analyse(im):
        require(im.size==ref.size,"请先用同样的画幅和对齐方式渲染")
        rgb=np.asarray(im,dtype=np.float32)
        gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
        sm=cv2.GaussianBlur(gray,(0,0),.8)
        detail=sm-cv2.GaussianBlur(gray,(0,0),3.)
        line=(cv2.Canny(np.uint8(sm),18,42,L2gradient=True)>0)&valid
        result={}
        for name,i in boxes.items():
            mask=valid[i]
            result[name]=(rgb[i][mask].mean(0,dtype=np.float64),np.std(gray[i][mask]),
                          np.std(detail[i][mask]),line[i])
        return result
    def contour(a,b):
        if not a.any() and not b.any():
            return None
        def gap(x,y):
            if not y.any() or not x.any():
                return 12.
            dist=cv2.distanceTransform(np.uint8(~y),cv2.DIST_L2,5)
            return float(np.minimum(dist[x],12.).mean())
        return round(.5*(gap(a,b)+gap(b,a)),3)
    truth=analyse(ref)
    output=[]
    for row in rows:
        fields(row,"label image change marks_px")
        require(isinstance(row["label"],str) and row["label"] and (not output or row.get("change")),
                "首版之后请说明相对上一版改了什么")
        require(all(row["label"]!=stage["label"] for stage in output),"阶段名重复")
        observed=row.get("marks_px",{})
        require(isinstance(observed,dict) and set(observed)==set(marks),"各版需实测相同标志点")
        residuals={}
        for key,target in marks.items():
            pos=vec(observed[key],2)
            require(inside(pos,first.size),"候选测量点越界",mark=key)
            delta=pos-target
            norm=float(np.linalg.norm(delta))
            entry=dict(offset_px=delta.round(3).tolist(),distance_px=round(norm,3))
            if output:
                base=output[0]["marks"][key]
                entry["baseline_gain_px"]=round(base["distance_px"]-norm,3)
            residuals[key]=entry
        metrics={}
        for name,(rgb,contrast,detail,edge) in analyse(load(row) if output else first).items():
            c,k,d,e=truth[name]
            now=dict(tone=float(abs(rgb-c).mean()),contrast=abs(float(contrast-k)),detail=abs(float(detail-d)),
                     edges_px=contour(edge,e))
            err={key:round(value,3) for key,value in now.items() if value is not None}
            previous=output[-1]["regions"][name]["error"] if output else {}
            initial=output[0]["regions"][name]["error"] if output else {}
            metrics[name]=dict(error=err,gain={key:round(previous[key]-value,3) for key,value in err.items()
                                                if key in previous},rgb_delta=[round(float(n),1) for n in rgb-c],
                               baseline_gain={key:round(initial[key]-value,3) for key,value in err.items()
                                              if key in initial})
        output.append(dict(label=row["label"],change=row.get("change","baseline"),regions=metrics,marks=residuals))
    return dict(stages=output,registration=art.info,
                coverage={name:int(valid[i].sum()) for name,i in boxes.items()},
                interpretation="gain 对上一步，baseline_gain 对首版，正值表示更接近原画。offset_px 为模型减原画，向右下为正。仅单因素对照可归因。边线距离在 12 px 截断。")


def run(q):
    if q["op"]=="look_study":
        return study(q)
    inspect=q["op"]=="look_inspect"
    if not inspect:
        require(Path(q["out"]).suffix.lower()==".blend","请指定新的 .blend 文件")
        check(q)
    return blender(q,q["source"],"blender_look.py",json.dumps(q,allow_nan=False).encode(),memory=inspect)
