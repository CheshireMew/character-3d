"""Prepare playback geometry while retaining source-vertex correspondence."""
from dataclasses import replace

import numpy as np

from .file_info import stale
from .character_regions import identify, indices, selections
from .performance import deltas
from .validation import fields, positive, require


def skin_channels(skin, budget, locked):
    """Keep weight channels aligned by joint ID, never by descending slot rank."""
    ids=skin[:,:4].astype(int)
    values=skin[:,4:]
    vertices,slots=np.nonzero(values>0)
    joints=ids[vertices,slots]
    used,idx,freq=np.unique(joints,return_inverse=True,return_counts=True)
    order=np.argsort(-freq,kind="stable")
    rank=np.empty(len(order),int)
    rank[order]=np.arange(len(order))
    columns=rank[idx.ravel()]
    keep=columns<budget
    locked[vertices[~keep]]=True
    data=np.zeros((len(skin),min(len(used),budget)),dtype=np.float32)
    np.add.at(data,(vertices[keep],columns[keep]),values[vertices[keep],slots[keep]])
    return data


def trim(parts,design,lod):
    from .mesh_reduction import simplify
    result=dict(parts)
    mapping={}
    detail={}
    for n,rule in lod.items():
        fields(rule,"ratio error_mm")
        p=parts[n]
        ratio=rule["ratio"]
        limit=positive(rule["error_mm"],"error_mm")
        require(0<ratio<1 and ratio*len(p.f)>=1,"减面比例需要保留至少一个三角形")
        locked=np.full(len(p.v),p.locked,dtype=bool)
        edges=np.sort(np.vstack([p.f[:,[0,1]],p.f[:,[1,2]],p.f[:,[2,0]]]),axis=1)
        uniq,count=np.unique(edges,axis=0,return_counts=True)
        locked[uniq[count!=2]]=True
        for owner in parts.values():
            for seam in (owner.origin or {}).get("_shared",[])+([(owner.origin or {})["_shared_next"]]
                    if "_shared_next" in (owner.origin or {}) else []):
                if n in (owner.name,seam["part"]):
                    locked[np.asarray(seam["pairs"])[:,int(n!=owner.name)]]=True
        for key in identify(design,n):
            role=design["roles"][key]
            for part,ranges in selections(role):
                if part==n and (ranges or role.get("protect")):
                    locked[p.f[indices(p,ranges)]]=True
        for ref in design.get("references",{}).values():
            for a in ref.get("landmarks",{}).values():
                if a["part"]==n:
                    locked[a["vertex"]]=True
        for seam in design.get("seams",{}).values():
            for i,k in enumerate(("a","b")):
                if seam[k]==n:
                    locked[np.asarray(seam["pairs"])[:,i]]=True
        for k,delta in deltas(p,design):
            locked[(delta!=0).any(1)]=True
        target=round(ratio*len(p.f))
        attrs=p.normals
        weights=[.32]*3
        if p.art is not None:
            attrs=np.c_[attrs,p.art]
            weights.extend([7,7,1,1,1,1])
        if p.skin is not None:
            channels=skin_channels(p.skin,32-len(weights),locked)
            attrs=np.c_[attrs,channels]
            weights.extend([.8]*channels.shape[1])
            # Preserve the transition between articulation zones even with equal weights.
            joint=p.skin[np.arange(len(p.v)),p.skin[:,4:].argmax(1)]
            locked[uniq[joint[uniq[:,0]]!=joint[uniq[:,1]]]]=True
        if locked.all() or target==len(p.f):
            detail[n]=dict(before=len(p.f),after=len(p.f),state="protected" if locked.all() else "preserved",
                           protected=int(locked.sum()),target=target,reached=len(p.f)<=target)
            continue
        faces,error=simplify(p.f,p.v,attrs,weights,locked,ratio,limit)
        old,idx=np.unique(faces,return_inverse=True)
        require(len(old) and old.min()>=0 and old.max()<len(p.v) and error<=limit*1.001,"减面误差超过目标")
        require(np.isin(np.flatnonzero(locked),old).all(),"保护顶点发生丢失","protected")
        result[n]=replace(p,v=p.v[old],f=idx.reshape(-1,3),shading=p.normals[old],
            skin=p.skin[old] if p.skin is not None else None,art=p.art[old] if p.art is not None else None,
            source_ids=p.source_ids[old] if p.source_ids is not None else old)
        mapping[n]=old
        detail[n]=dict(before=len(p.f),after=len(faces),error_mm=float(error),protected=int(locked.sum()),
                       target=target,reached=len(faces)<=target,
                       state="reduced" if len(faces)<len(p.f) else "preserved")
    return result,mapping,detail


def prepare(parts,design,lod,atlas,removed=None,bake=None):
    from .uv import layout, split_corners
    require(not stale(design),"资料中的文件发生变化，请更新对应版本","stale")
    source=parts
    if removed:
        from .wardrobe import apply
        require(not (removed.keys()&lod.keys()),"已经裁剪的身体不再进行二次减面")
        parts=apply(parts,removed)
    expanded, splits = {}, {}
    for name,part in parts.items():
        expanded[name],ix=split_corners(part)
        if ix is not None:
            require(name not in lod,"带有面角 UV 的底模请保留原拓扑",part=name)
            splits[name]=ix
    result,mapping,detail=trim(expanded,design,lod)
    mapping.update(splits)
    for n in removed or {}:
        mapping.setdefault(n,np.arange(len(parts[n].v)))
    info=dict(lod=detail)
    if atlas is not None:
        result,unwrap,info["atlas"]=layout(result,atlas)
        for name,ix in unwrap.items():
            mapping[name]=mapping[name][ix] if name in mapping else ix
    if bake:
        from .baking import bake_copy
        result,info["bake"]=bake_copy(result,source,design,mapping,bake)
    return result,mapping,info
