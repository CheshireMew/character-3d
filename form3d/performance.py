"""One set of rest-space controls for deformation, GLB motion and Studio."""
from dataclasses import replace

import numpy as np
from scipy.spatial.transform import Rotation

from .validation import require, vec
from .glb_space import world


def skeleton(parts):
    return next((p.origin["_rig"] for p in parts.values() if "_rig" in (p.origin or {})),[])


def drivers(d):
    result={"springs":[],"fabrics":[],"colliders":[]}
    for key,spec in d.get("drivers",{}).items():
        base=len(result["colliders"])
        count=len(spec.get("colliders",[]))
        for prop in ("enabled","maxGap"):
            if prop in spec:
                require(prop not in result or result[prop]==spec[prop],"运动参数冲突")
                result[prop]=spec[prop]
        result["colliders"].extend(spec.get("colliders",[]))
        for kind in ("springs","fabrics"):
            for entry in spec.get(kind,[]):
                used=entry.get("colliders",list(range(count)))
                require(all(type(i) is int and 0<=i<count for i in used),"碰撞组越界")
                result[kind].append(dict(entry,colliders=[base+i for i in used]))
    return result


def controls(design,pose):
    weights={}
    expressions=design.get("expressions",{})
    active={k for k,w in pose.get("expressions",{}).items() if w}
    for name,strength in pose.get("expressions",{}).items():
        require(0<=strength<=1,"表情强度越界")
        expr=expressions[name]
        require(not strength or not active.intersection(expr.get("excludes",[])),
                f"{name} 与其他表情冲突","expression_conflict")
        for t,w in expr["bind"].items():
            weights[t]=weights.get(t,0)+w*strength
            require(weights[t]<=1.000001,f"形变 {t} 多个控制叠加超过 1","expression_conflict")
    return weights


def validate(parts,d):
    bones=skeleton(parts)
    names={b["name"] for b in bones}
    mapping=d.get("bones",{})
    require(set(mapping.values())<=names and len(mapping)==len(set(mapping.values())),"骨骼对应重复或不存在")
    for key,entry in d.get("targets",{}).items():
        p=parts[entry["part"]]
        if "morph" in entry:
            i=entry["morph"]
            require(set(entry)=={"part","morph"} and p.morphs is not None and
                    type(i) is int and 0<=i<len(p.morphs) and p.morphs[i].shape==p.v.shape
                    and np.isfinite(p.morphs[i]).all(), "底模形态键映射无效")
            continue
        if entry.get("shape"):
            data=shape_values(p,entry)
            require("deltas" not in entry and np.shape(data)==p.v.shape
                    and np.isfinite(data).all(),"参数形变与来源不匹配")
            continue
        require(isinstance(entry["deltas"],dict) and entry["deltas"],"形变需要顶点编号和毫米增量")
        for i,v in entry["deltas"].items():
            require(isinstance(i,str) and str(int(i))==i and 0<=int(i)<len(p.v),"形变顶点越界")
            vec(v)
    for name,expr in d.get("expressions",{}).items():
        require(expr["bind"] and set(expr["bind"])<=d.get("targets",{}).keys() and
                all(0<=w<=1 for w in expr["bind"].values()),"表情缺少有效目标或权重")
        require(set(expr.get("excludes",[]))<=d["expressions"].keys(),"未知互斥表情")
    motion=drivers(d)
    parent={b["name"]:b.get("parent") for b in bones}
    used=set()
    for row in motion["colliders"]:
        require(row["node"] in names and row["radius"]>0,"碰撞体骨骼或半径无效")
        for k in ("offset","tail"):
            if k in row:
                vec(row[k])
    for row in motion["springs"]:
        name=row["node"]
        require(name in names-used and ("child" in row)!=("tail" in row),"弹簧驱动重复或缺少末端")
        if "child" in row:
            require(parent.get(row["child"])==name,"末端必须是直接子骨骼")
        else:
            require(np.linalg.norm(vec(row["tail"]))>0,"弹簧末端不能为零")
        require(0<=row.get("drag",0)<=1 and row.get("stiffness",0)>=0,"弹簧阻尼或刚度无效")
        if "center" in row:
            require(row["center"] in names,"弹簧中心不存在")
        used.add(name)
    for row in motion["fabrics"]:
        count=len(row["particles"])
        for particle in row["particles"]:
            require(particle["node"] in names,"布片缺少骨骼")
            if particle.get("invMass",1):
                require(particle["node"] not in used,"同一骨骼被多个系统驱动")
                used.add(particle["node"])
        for a,b,*_ in row["links"]:
            require(0<=a<count and 0<=b<count and a!=b,"布片连接越界")
    for pose in d.get("poses",{}).values():
        for channel in ("rotate","translate"):
            for n,x in pose.get(channel,{}).items():
                vec(x)
                require(n in names-used,f"骨骼 {n} 不存在或已由物理驱动")
        controls(d,pose)
    for m in d.get("motions",{}).values():
        last=-1
        require(len(m["keys"])>=2,"每段动作至少两帧")
        for t,k in m["keys"]:
            require(k in d.get("poses",{}) and np.isfinite(t) and 0<=t and t>last,"姿势不存在或时间未递增")
            last=t


def shape_values(p,entry):
    key=entry["shape"]
    return p.origin.get("_shape") if key is True else p.origin.get("_shapes",{}).get(key)


def deltas(p,design):
    for k,t in design.get("targets",{}).items():
        if t["part"]==p.name:
            if "morph" in t:
                yield k,p.morphs[t["morph"]]
                continue
            if t.get("shape"):
                yield k,np.asarray(shape_values(p,t))
                continue
            delta=np.zeros_like(p.v)
            for i,v in t["deltas"].items():
                delta[int(i)]=v
            yield k,delta


def transforms(rig,pose):
    frames={}
    result=[]
    for bone in rig:
        n=bone["name"]
        head=vec(bone["head_mm"])
        t=vec(pose.get("translate",{}).get(n,[0]*3))
        mat=Rotation.from_euler("xyz",pose.get("rotate",{}).get(n,[0]*3),degrees=True).as_matrix()
        transform=np.eye(4)
        transform[:3,:3]=mat
        transform[:3,3]=head+t-mat@head
        if bone.get("parent"):
            transform=frames[bone["parent"]]@transform
        frames[n]=transform
        result.append(transform)
    return np.asarray(result)


def skin_points(points,skin,palette,*,directions=False):
    result=np.zeros_like(points)
    for col in range(4):
        sel=skin[:,4+col]>0
        if not sel.any():
            continue
        mat=palette[skin[sel,col].astype(int)]
        p=np.einsum('nij,nj->ni',mat[:,:3,:3],points[sel])
        if not directions:
            p+=mat[:,:3,3]
        result[sel]+=skin[sel,4+col,None]*p
    if directions:
        result/=np.maximum(np.linalg.norm(result,axis=1,keepdims=True),1.e-12)
    return result


def pose_scene(parts,d,pose):
    moving=bool(pose.get("rotate") or pose.get("translate"))
    palette=transforms(skeleton(parts),pose) if moving else None
    weights=controls(d,pose)
    scene={}
    for name,p in parts.items():
        v=p.v
        for key,delta in deltas(p,d):
            if weights.get(key):
                v=v+delta*weights[key]
        shading=p.shading if v is p.v else None
        if moving and p.skin is not None:
            v=skin_points(v,p.skin,palette)
            # Skin authored normals with the same rotations as the mesh. Translation
            # must not change the light, even when only the arms are posed.
            if shading is not None:
                shading=skin_points(shading,p.skin,palette,directions=True)
        scene[name]=replace(p,v=v,shading=shading) if v is not p.v else p
    return scene


def add_animation(buf,rig,d):
    doc=buf.doc
    scene=doc["scenes"][0]
    if d.get("drivers"):
        scene.setdefault("extras",{})["form3dMotion"]=drivers(d)
    for name,m in d.get("motions",{}).items():
        anim=dict(name=name,channels=[],samplers=[],extras=dict(loop=m.get("loop",False)))
        poses=[d["poses"][k] for t,k in m["keys"]]
        weights=[controls(d,p) for p in poses]
        times=buf.array([t for t,k in m["keys"]],"SCALAR",bounds=True)
        def channel(index,key,values,typ):
            target=dict(node=index,path=key)
            anim["channels"].append(dict(sampler=len(anim["samplers"]),target=target))
            anim["samplers"].append(dict(input=times,output=buf.array(values,typ),interpolation="LINEAR"))
        for i,bone in enumerate(rig):
            n=bone["name"]
            if any(n in p.get("rotate",{}) for p in poses):
                rot=Rotation.from_euler("xyz",[p.get("rotate",{}).get(n,[0]*3) for p in poses],degrees=True)
                quats=rot.as_quat()
                quats[:,:3]=world(quats[:,:3])
                channel(i,"rotation",quats,"VEC4")
            if any(n in p.get("translate",{}) for p in poses):
                delta=world([p.get("translate",{}).get(n,[0]*3) for p in poses])*.001
                channel(i,"translation",delta+doc["nodes"][i]["translation"],"VEC3")
        for i,node in enumerate(doc["nodes"]):
            if "mesh" not in node:
                continue
            keys=doc["meshes"][node["mesh"]].get("extras",{}).get("targetNames",[])
            if keys and any(set(keys)&w.keys() for w in weights):
                channel(i,"weights",[w.get(k,0) for w in weights for k in keys],"SCALAR")
        require(anim["channels"],f"{name} 动作没有任何驱动通道")
        doc.setdefault("animations",[]).append(anim)
