"""Allocate triangles by observed silhouette, semantic ownership and surface changes."""
from dataclasses import replace
import numpy as np
from .validation import require, fields, positive
from .camera import Camera
from .delivery_mesh import trim
from .performance import pose_scene
from .wardrobe import apply
from .character_regions import identify


def select(source,d,renderer,q,removed):
    rule=q["budget"]
    fields(rule,"triangles error_mm changed_px depth_mm poses parts ratios")
    target=rule["triangles"]
    require(type(target) is int and target>0,"需要正整数三角面预算")
    require(not q.get("lod"),"预算分配和手工指定比例只能选一个")
    error=positive(rule.get("error_mm",1),"error_mm")
    maxpx=rule.get("changed_px",12)
    require(type(maxpx) is int and maxpx>=0,"像素误差上限需要非负整数")
    depth=positive(rule.get("depth_mm",error),"depth_mm")
    parts=apply(source,removed) if removed else source
    ratios=sorted(set(rule.get("ratios",[.75,.45,.22])),reverse=True)
    require(ratios and 0<min(ratios)<=max(ratios)<1,"每档减面比例必须在 0 到 1 之间")
    cameras=q.get("cameras",[dict(view=v,size=[384,384]) for v in ("front","three","side","back")])
    cameras=[*cameras,*[k for k,r in d.get("references",{}).items() if r.get("usage")=="holdout" and k not in cameras]]
    cams=[Camera(d["references"][c]["camera"] if isinstance(c,str) else c,source) for c in cameras]
    require(cams,"预算分配需要机位")
    poses=rule.get("poses",list(d.get("poses",{})))
    frames={"rest":parts,**{k:pose_scene(parts,d,d["poses"][k]) for k in poses}}
    choices={}
    records={}
    requested=rule.get("parts",list(parts))
    require(set(requested)<=parts.keys() and len(requested)==len(set(requested)),"减面对象无效")
    total=sum(len(p.f) for p in parts.values())
    selected={}
    current=dict(parts)
    for n in requested:
        p=parts[n]
        reasons=[]
        if p.corners is not None:
            reasons.append("authored_uv")
        if p.locked or len(p.f)<max(5,1/min(ratios)) or n in removed:
            reasons.append("fixed_topology")
        if any(d["roles"][k].get("protect") and any(a==n for a in d["roles"][k]["parts"] if isinstance(a,str))
               for k in identify(d,n)):
            reasons.append("protected")
        if reasons:
            records[n]=dict(state="preserved",reasons=reasons)
        else:
            choices[n]=p
            records[n]=dict(state="unchanged",candidates=[])
    original={(k,i):renderer.surface(frame,c) for k,frame in frames.items() for i,c in enumerate(cams)}
    def score(copies):
        indexed=list(parts)
        errors={n:[0,0,0] for n in copies}
        worst=0
        exemplar=None
        for (k,i),a in original.items():
            frame=frames[k]
            moved={n:replace(p,v=frame[n].v[ix]) for n,(p,ix) in copies.items()}
            b=renderer.surface({**frame,**moved},cams[i])
            silhouette=(a.labels>0)^(b.labels>0)
            labels=a.labels!=b.labels
            normals=np.linalg.norm(a.normal_xy-b.normal_xy,axis=2)>.22
            surface=(abs(a.depth-b.depth)>depth)|normals
            diff=labels|(surface&(a.labels>0))
            cost=int(diff.sum())
            if cost>worst:
                worst=cost
                exemplar=dict(pose=k,camera=i,changed_px=cost,silhouette_px=int(silhouette.sum()))
            for n in copies:
                v=indexed.index(n)+1
                local=(a.labels==v)|(b.labels==v)
                vals=[int((local&diff).sum()),int((local&silhouette).sum()),int(local.sum())]
                errors[n]=[max(x,y) for x,y in zip(errors[n],vals)]
        return worst,exemplar,errors
    remaining=total
    accepted={}
    for ratio in ratios:
        if remaining<=target or not choices:
            break
        tests={n:dict(ratio=ratio,error_mm=error) for n in choices}
        candidates,mapping,detail=trim(parts,d,tests)
        changes={n:(candidates[n],ix) for n,ix in mapping.items() if len(candidates[n].f)<len(current[n].f)}
        if not changes:
            continue
        _,_,signals=score(changes)
        ranked=[]
        for n,(p,ix) in changes.items():
            cost,edge,visible=signals[n]
            saved=len(current[n].f)-len(p.f)
            records[n]["candidates"].append(dict(ratio=ratio,saved=saved,changed_px=cost,silhouette_px=edge,
                                                   visible_px=visible,error_mm=detail[n]["error_mm"]))
            if cost<=maxpx:
                ranked.append(((cost+2*edge+.02+min(visible,1)*.1)/saved,n))
        # First try the entire batch. Split it only when multiple small errors accumulate.
        def accept(names):
            nonlocal remaining
            batch={}
            estimate=remaining
            for n in names:
                if estimate<=target:
                    break
                batch[n]=changes[n]
                estimate-=len(current[n].f)-len(candidates[n].f)
            if not batch:
                return
            peak,view,_=score({**accepted,**batch})
            if peak>maxpx:
                if len(batch)>1:
                    seq=list(batch)
                    accept(seq[:len(seq)//2])
                    accept(seq[len(seq)//2:])
                return
            remaining=estimate
            for n in batch:
                current[n]=candidates[n]
                accepted[n]=changes[n]
                selected[n]=tests[n]
                records[n].update(state="selected",ratio=ratio)
        accept([n for _,n in sorted(ranked)])
    peak,view,_=score(accepted) if accepted else (0,None,{})
    return selected,dict(state="met" if remaining<=target else "quality_limit",requested=target,
       before=total,after=remaining,changed_px=peak,worst=view,poses=list(frames),parts=records,
       cameras=[c.as_dict() for c in cams],pixel_limit=maxpx)
