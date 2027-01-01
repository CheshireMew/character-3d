"""Bounded edits to skin weights and expression deltas. Never change the reference pose to hide a failed test."""
from dataclasses import replace
import numpy as np
from .validation import require, fields, positive
from .performance import skeleton,transforms,controls


def area(points):
    return np.cross(points[...,1,:]-points[...,0,:],points[...,2,:]-points[...,0,:])


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-15)


def gradient(x,n):
    return np.cross(x[:,[1,2,0]]-x[:,[2,0,1]],n[:,None,:])


def bind(p,rig,poses,steps=240):
    """Keep the four source joint slots. Solve signed area inequalities in their simplex."""
    f=p.f
    base=area(p.v[f])
    size=np.linalg.norm(base,axis=1)
    ix=p.skin[:,:4].astype(int)
    w=p.skin[:,4:].astype(float)
    w/=w.sum(1,keepdims=True)
    initial=w.copy()
    allowed=w>0
    mats=[]
    for pose in poses:
        t=transforms(rig,pose)[ix]
        xyz=np.einsum('nkij,nj->nki',t[:,:,:3,:3],p.v)+t[:,:,:3,3]
        mats.append((xyz-p.v[:,None],t[:,:,:3,:3]))
    def evaluate(j,faces):
        a,r=mats[j]
        ids=f[faces]
        ww=w[ids]
        pts=p.v[ids]+(a[ids]*ww[...,None]).sum(2)
        expected=np.einsum("nmkij,nmk,nj->ni",r[ids],ww,base[faces],optimize=True)
        normal=unit(expected)
        return pts,normal,(area(pts)*normal).sum(1)
    active=[]
    for j in range(len(mats)):
        pts,n,s=evaluate(j,slice(None))
        if np.any(s<.19*size):
            active.append((j,np.flatnonzero(s<.3*size)))
    if not active:
        return p.skin,0.,0.
    def update(j,faces):
        x,n,s=evaluate(j,faces)
        goal=.195*size[faces]
        k=s<goal
        ids=f[faces[k]]
        a=mats[j][0][ids]
        g=np.einsum("nmkj,nmj->nmk",a,gradient(x[k],n[k]))
        valid=allowed[ids].copy()
        # A zero weight cannot provide a correction in the negative direction.
        for i in range(4):
            tangent=(g-(g*valid).sum(2,keepdims=True)/np.maximum(1,valid.sum(2,keepdims=True)))*valid
            if not ((tangent<0)&(w[ids]<1e-8)).any():
                break
            valid&=~((tangent<0)&(w[ids]<1e-8))
        delta=(goal[k]-s[k])/np.maximum(1.e-16,(tangent*tangent).sum((1,2)))
        move=tangent*delta[:,None,None]
        return ids,move
    for i in range(steps):
        correction=np.zeros_like(w)
        count=np.zeros(len(w))
        if i and (i%18==0 or i==steps-1):
            active=[(j,np.flatnonzero(evaluate(j,slice(None))[2]<.30*size)) for j in range(len(mats))]
        for j,faces in active:
            if not len(faces):
                continue
            ids,move=update(j,faces)
            np.add.at(correction,ids,move)
            np.add.at(count,ids,(move**2).sum(2)>0)
        v=count>0
        if not v.any():
            if i%18==0:break
            continue
        w[v]=np.maximum(0,w[v]+np.clip(1.16*correction[v]/count[v,None],-.035,.035))
        w[v]/=w[v].sum(1,keepdims=True)
    changed=(abs(w-initial)>1.e-8).any(1)
    baked=p.skin.copy()
    baked[changed,4:]=w[changed]
    peak=max((np.linalg.norm(np.einsum("nkj,nk->nj",a,w-initial),axis=1).max() for a,_ in mats),default=0.)
    return baked,float(abs(w-initial).max()),float(peak)

def expressions(v,f,delta,weights,limit,steps=80):
    """Minimum local normal displacement to restore thin triangles in a blend of expressions."""
    corrections=np.zeros_like(delta,dtype=float)
    size=np.linalg.norm(area(v[f]),axis=1)
    normal=unit(area(v[f]))
    allowed=np.any(delta!=0,axis=2)
    cases=[]
    for w in weights:
        channels=np.flatnonzero(w)
        if not len(channels):
            continue
        posed=v+np.einsum('i,ijk->jk',w[channels],delta[channels])
        a=area(posed[f])
        if not np.any(np.linalg.norm(a,axis=1)<.17*size):
            continue
        ids=np.flatnonzero(np.linalg.norm(a,axis=1)<.34*size)
        cases.append([w,channels,posed,ids])
    for i in range(steps):
        moved=np.zeros_like(corrections)
        count=np.zeros(delta.shape[:2])
        for item in cases:
            w,ch,posed,ids=item
            if i and (i%12==0 or i==steps-1):
                x=posed+np.einsum("i,ijk->jk",w[ch],corrections[ch])
                ids=item[3]=np.flatnonzero(np.linalg.norm(area(x[f]),axis=1)<.32*size)
            sel=f[ids]
            x=posed[sel]+np.einsum("i,imnj->mnj",w[ch],corrections[ch[:,None,None],sel])
            a=area(x)
            current=np.linalg.norm(a,axis=1)
            low=current<size[ids]*.18
            if not low.any():
                continue
            direction=unit(np.where((current[low]>size[ids[low]]*1e-6)[:,None],a[low],normal[ids[low]]))
            g=gradient(x[low],direction)
            sel=sel[low]
            strength=w[ch,None,None]*allowed[ch[:,None,None],sel]
            den=(((g*g).sum(2))*(strength**2).sum(0)).sum(1)
            factor=(.18*size[ids[low]]-current[low])/np.maximum(den,1.e-16)
            move=g*factor[:,None,None]
            for k,a in zip(ch,strength):
                np.add.at(moved[k],sel,move*a[:,:,None])
                np.add.at(count[k],sel,(a!=0)&(den[:,None]>1e-16))
        if not count.any() and i%12==0:
            break
        sel=count>0
        x=corrections[sel]+1.22*moved[sel]/count[sel,None]
        corrections[sel]=x*np.minimum(1.,limit/np.maximum(1e-9,np.linalg.norm(x,axis=1,keepdims=True)))
    return delta+corrections

def slivers(p):
    # Repair sub-micron altitude in almost collinear import triangles before float32 export.
    v=p.v.copy()
    tri=p.f
    a=v[tri]
    lengths=np.linalg.norm(a[:,[1,2,0]]-a[:,[2,0,1]],axis=2)
    worst=lengths.argmax(1)
    heights=np.linalg.norm(area(a),axis=1)/lengths.max(1)
    for t in np.flatnonzero(heights<.001):
        j=worst[t]
        i,b,c=np.roll(tri[t],-j)
        axis=unit(v[c]-v[b])
        h=v[i]-v[b]
        h-=axis*(axis@h)
        if np.linalg.norm(h)>=.001:
            continue
        require(np.linalg.norm(h)>1.e-10,"完全重合的顶点需要重新布线",triangle=int(t))
        v[np.all(p.v==p.v[i],axis=1)]+=unit(h)*.012
    return replace(p,v=v)

def samples(scene,p,d):
    from .stress import suite
    poses=list(suite(scene,d)[0].values())+list(d.get('poses',{}).values())
    targets=[(k,x['morph']) for k,x in d.get('targets',{}).items() if x['part']==p.name and 'morph' in x]
    weights=[]
    for pose in poses:
        w=controls(d,pose)
        if w and targets:
            a=np.zeros(len(p.morphs))
            for k,i in targets:
                a[i]=w.get(k,0.)
            weights.append(a)
    if targets:
        weights.extend(np.eye(len(p.morphs))[[i for k,i in targets]])
    return [p for p in poses if p.get("rotate")],np.unique(np.array(weights),axis=0)

def studio_shapes(p,clips):
    from .studio.playback import runtime, unpack, tracks, sample_times
    from .studio.interpolation import sample
    with runtime({p.name:p}) as gl:
        node=next(i for i,a in enumerate(gl.d["nodes"]) if "mesh" in a and
                  gl.d["meshes"][a["mesh"]]["name"]==p.origin["mesh"])
        m=gl.d["meshes"][gl.d["nodes"][node]["mesh"]]
        targets=m["primitives"][0].get("targets",[])
        require(len(m["primitives"])==1 and targets and all("POSITION" in a for a in targets),
                "需要有位置形态键的单一网格","mapping")
        raw=np.stack([unpack(gl,t["POSITION"])[p.source_ids] for t in targets])
        data=raw[:,:,[0,2,1]].astype(float)*[1000.,-1000.,1000.]
        weights=list(np.eye(len(data)))
        for clip in clips:
            spec={"name":clip} if isinstance(clip,str) else clip
            fields(spec,"name times")
            channels=tracks(gl,spec["name"])
            require((node,"weights") in channels,"该动作缺少对应的表情轨","mapping",part=p.name)
            for t in sample_times(channels,spec.get("times")):
                weights.append(sample(channels[node,"weights"],t,False))
        return data if p.morphs is None else p.morphs,np.unique(np.array(weights),axis=0)


def stabilize(scene,edit,d,check):
    fields(edit,"op part clips limit_mm weight_limit pose_limit_mm triangles")
    p=scene[edit["part"]]
    limit=positive(edit["limit_mm"],"limit_mm")
    require(p.origin.get("kind")=="base" or p.origin.get("_runtime"),"仅对导入的角色部件执行形变修整")
    peak=pose_peak=weight_peak=0.
    if "triangles" in edit:
        ids=edit["triangles"]
        require(p.origin.get("_runtime") and isinstance(ids,list) and ids and
                all(type(i) is int and 0<=i<len(p.f) for i in ids) and "clips" not in edit,
                "动态面积保护需要播放版的三角面编号","mapping")
        rule=dict(triangles=sorted(set(ids)),limit_mm=limit)
        scene[p.name]=replace(p,origin=dict(p.origin,_area=rule))
        return dict(op="stabilize",part=p.name,protected=len(rule["triangles"]),limit_mm=limit)
    if p.origin.get("_runtime"):
        require(isinstance(edit.get("clips",[]),list),"clips 需要动作列表")
        data,weights=studio_shapes(p,edit.get("clips",[]))
        updated=p
    else:
        require("clips" not in edit,"底模使用已登记姿势和压力测试")
        updated=slivers(p)
        data=p.morphs
        poses,weights=samples(scene,p,d)
        if p.skin is not None and "weight_limit" in edit:
            skin,weight_peak,pose_peak=bind(updated,skeleton(scene),poses)
            require(weight_peak<=positive(edit["weight_limit"],"weight_limit") and
                    pose_peak<=positive(edit["pose_limit_mm"],"pose_limit_mm"),
                    "权重修正超过限定范围","limit",weight_peak=weight_peak,pose_peak_mm=pose_peak)
            updated=replace(updated,skin=skin)
    if len(weights):
        revised=expressions(updated.v,p.f,data.astype(float),weights,limit)
        peak=float(np.linalg.norm(revised-data,axis=2).max())
        if peak:
            updated=replace(updated,morphs=revised)
    result=check(p,updated,limit)
    scene[p.name]=updated
    return dict(result,op="stabilize",target_peak_mm=peak,weights_peak=weight_peak,
                skin_pose_peak_mm=pose_peak,expression_samples=len(weights))
