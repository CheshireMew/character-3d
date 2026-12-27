"""Bind authored vertices before export and append baked joint tracks without rewriting source data."""
from dataclasses import replace
import base64
import json
from pathlib import Path
import struct

import numpy as np
from scripts.anime.eyes import rgb
from .geometry import fields, positive, require, vec
from .portrait import node, world, art


def skeleton(rig):
    ids={}
    for i,b in enumerate(rig):
        fields(b,"name parent head_mm tail_mm")
        name=b["name"]
        require(name and name not in ids and isinstance(name,str) and not set(".[]:/").intersection(name),
                "骨名须唯一且兼容 Three.js")
        require(not b.get("parent") or b["parent"] in ids,"父骨须先声明")
        p=vec(b["head_mm"])
        if "tail_mm" in b:
            vec(b["tail_mm"])
        ids[name]=i
    require(0<len(ids)<65536,"需要骨架列表")
    return ids


def chain_rig(rig,chains):
    result=list(rig)
    for chain in chains:
        fields(chain,"name parent points_mm")
        points=chain["points_mm"]
        require(len(points)>=2,"一条链至少两个关节")
        parent=chain["parent"]
        for i,a in enumerate(points):
            b=points[min(i+1,len(points)-1)]
            if i+1<len(points):
                require(np.linalg.norm(vec(b)-vec(a))>1e-6,"骨段长度为零")
            name=chain["name"]+"_"+str(i)
            result.append(dict(name=name,parent=parent,head_mm=a,tail_mm=b))
            parent=name
    return result


def pack(indices,weights):
    # Merge repeated bone contributions, retain the largest four and normalize (kit.ts Load).
    values=np.array(weights,float)
    ids=np.array(indices,int)
    for j in range(1,ids.shape[1]):
        for k in range(j):
            duplicate=ids[:,k]==ids[:,j]
            values[duplicate,k]+=values[duplicate,j]
            values[duplicate,j]=0
    order=np.argsort(-values,axis=1,kind="stable")[:,:4]
    ids=np.take_along_axis(ids,order,1)
    weights=np.take_along_axis(values,order,1)
    require((weights.sum(1)>0).all(),"顶点缺少骨骼权重")
    pad=((0,0),(0,4-weights.shape[1]))
    return np.c_[np.pad(ids,pad),np.pad(weights/weights.sum(1,keepdims=True),pad)]


def attach(part,rule,rig,ids,parts):
    count=len(part.v)
    if rule=="inherit":
        from .surfaces import layout
        parent=parts[part.origin["parent"]]
        require(parent.skin is not None,"底面尚未绑定")
        # Use the exact material coordinates, even when a raised buckle is far from the skin.
        from .tailoring import coordinates
        u,v=coordinates(part)
        rows,cols,closed=layout(parent.origin)
        x=(u-(.25 if parent.origin["kind"]=="loft" else 0))*(cols if closed else cols-1)
        y=v*(rows-1)
        i,j=np.floor(x).astype(int),np.minimum(rows-2,np.floor(y).astype(int))
        if not closed:
            i=np.minimum(i,cols-2)
        a,b=x-i,y-j
        indices=[]; weights=[]
        for dx,dy,w in [(0,0,(1-a)*(1-b)),(1,0,a*(1-b)),(0,1,(1-a)*b),(1,1,a*b)]:
            src=parent.skin[(j+dy)*cols+(i+dx)%cols]
            indices.append(src[:,:4])
            weights.append(src[:,4:]*w[:,None])
        return pack(np.hstack(indices),np.hstack(weights))
    if isinstance(rule,str):
        result=np.zeros((count,8))
        result[:,0]=ids[rule]
        result[:,4]=1
        return result
    fields(rule,"bones power")
    names=rule["bones"]
    require(names and len(set(names))==len(names),"指定不重复的承载骨")
    power=positive(rule.get("power",4),"power")
    # sculpt.ts Sculpt.weigh. The original 0.0004 m² lower bound is 400 mm².
    weights=[]
    for name in names:
        bone=rig[ids[name]]
        a=vec(bone["head_mm"])
        axis=vec(bone.get("tail_mm",a))-a
        delta=part.v-a
        u=np.clip(delta@axis/max(1e-3,axis@axis),0,1)
        sq=np.sum((delta-u[:,None]*axis)**2,axis=1)
        weights.append((np.maximum(400.,sq)/400.)**(-power*.5))
    matrix=np.column_stack(weights)
    order=np.argsort(-matrix,axis=1,kind="stable")[:,:4]
    return pack(np.array([ids[n] for n in names])[order],np.take_along_axis(matrix,order,1))


def bind(parts,rig,rules):
    ids=skeleton(rig)
    for n,part in parts.items():
        origin=dict(part.origin or {})
        if n==next(iter(parts)):
            origin["_rig"]=rig
        skin=part.skin
        if n in rules:
            require(skin is None,"不能覆盖生成时已有的发束绑定")
            skin=attach(part,rules[n],rig,ids,parts)
            origin["bind"]=rules[n]
        elif skin is None and origin.get("kind") in ("wrap","drape","sewing") and parts[origin["parent"]].skin is not None:
            skin=attach(part,"inherit",rig,ids,parts)
            origin["bind"]="inherit"
        parts[n]=replace(part,skin=skin,origin=origin)
    return parts


def rebind_layers(parts,before):
    rig=next((p.origin["_rig"] for p in parts.values() if "_rig" in (p.origin or {})),None)
    if rig:
        ids=skeleton(rig)
        for name,part in parts.items():
            rule=part.origin.get("bind")
            upstream=part.origin.get("parent")
            follows=rule=="inherit" and (part is not before[name] or parts[upstream] is not before[upstream])
            if follows or (isinstance(rule,dict) and part is not before[name]):
                skin=attach(part,rule,rig,ids,parts)
                if not np.allclose(part.skin,skin):
                    require(not part.locked,"锁定部件的蒙皮将改变","locked",part=name)
                    parts[name]=replace(part,skin=skin)


class Binary:
    def __init__(self,meta,data=b""):
        self.doc,self.blob=meta,bytearray(data)

    def array(self,a,typ,dtype="<f4",bounds=False):
        d=self.doc
        values=np.ascontiguousarray(a,dtype=dtype)
        require(np.isfinite(values).all(),"GLB 数值溢出")
        self.blob.extend(b"\0"*(-len(self.blob)%4))
        views=d.setdefault("bufferViews",[])
        attr=dict(bufferView=len(views),componentType={"<f4":5126,"<u4":5125,"<u2":5123}[dtype],
                  type=typ,count=len(values))
        if bounds:
            tmp=values.reshape(len(values),-1)
            attr.update(min=tmp.min(0).tolist(),max=tmp.max(0).tolist())
        views.append(dict(buffer=0,byteOffset=len(self.blob),byteLength=values.nbytes))
        self.blob.extend(values.tobytes())
        d.setdefault("accessors",[]).append(attr)
        return len(d["accessors"])-1

    def build(self):
        self.doc["buffers"]=[dict(byteLength=len(self.blob))]
        text=json.dumps(self.doc,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()
        text+=b" "*(-len(text)%4)
        self.blob.extend(b"\0"*(-len(self.blob)%4))
        return struct.pack("<4sIII4s",b"glTF",2,28+len(text)+len(self.blob),len(text),b"JSON")+text+struct.pack("<I4s",len(self.blob),b"BIN\0")+self.blob


def model(parts):
    rig=next((p.origin["_rig"] for p in parts.values() if "_rig" in (p.origin or {})),[])
    ids=skeleton(rig) if rig else {}
    d=dict(asset=dict(version="2.0",generator="Form3D"),scene=0,scenes=[dict(nodes=[])],
           nodes=[],meshes=[],materials=[])
    roots,nodes=d["scenes"][0]["nodes"],d["nodes"]
    buf=Binary(d)
    if rig:
        xyz=world([b["head_mm"] for b in rig])*.001
        inverse=np.repeat(np.eye(4)[None],len(rig),0)
        inverse[:,3,:3]=-xyz
        for i,b in enumerate(rig):
            parent=b.get("parent")
            anchor=xyz[ids[parent]] if parent else 0
            (nodes[ids[parent]].setdefault("children",[]) if parent else roots).append(i)
            nodes.append(dict(name=b["name"],translation=(xyz[i]-anchor).tolist()))
        d["skins"]=[dict(joints=list(range(len(rig))),inverseBindMatrices=buf.array(inverse,"MAT4"))]
    for p in parts.values():
        require(p.name not in ids,"骨名与网格同名")
        at=dict(POSITION=buf.array(world(p.v)*.001,"VEC3",bounds=True),
                NORMAL=buf.array(world(p.normals),"VEC3"))
        info=dict(name=p.name,mesh=len(d["meshes"]))
        cfg=(p.style or {}).get("pilot")
        if cfg:
            packed=art(p,cfg)
            at.update(TEXCOORD_0=buf.array(packed[:,:2],"VEC2"),_PILOT=buf.array(packed[:,2:],"VEC4"))
            style=p.style
            if "sheet" in cfg and not cfg["sheet"].startswith("data:image/png;base64,"):
                png=Path(cfg["sheet"]).read_bytes()
                require(png.startswith(b"\x89PNG\r\n\x1a\n"),"服装图案需要 PNG")
                uri="data:image/png;base64,"+base64.b64encode(png).decode("ascii")
                style=dict(style,pilot=dict(cfg,sheet=uri))
            info["extras"]=dict(form3d=style)
        if p.skin is not None:
            require(rig and p.skin[:,:4].max()<len(rig),"找不到绑定骨架")
            at.update(JOINTS_0=buf.array(p.skin[:,:4],"VEC4","<u2"),WEIGHTS_0=buf.array(p.skin[:,4:],"VEC4"))
            info["skin"]=0
        roots.append(len(nodes));nodes.append(info)
        color=np.array(rgb(p.color))**2.2
        d["materials"].append(dict(doubleSided=True,pbrMetallicRoughness=dict(
            baseColorFactor=[*color,1],metallicFactor=0,roughnessFactor=.75)))
        d["meshes"].append(dict(name=p.name,primitives=[dict(attributes=at,
            indices=buf.array(p.f.ravel(),"SCALAR","<u4"),material=len(d["materials"])-1)]))
    return buf.build()


def output(path,raw):
    target=Path(path)
    require(target.suffix.lower()==".glb","请指定新的 .glb 文件")
    with target.open("xb") as f:
        f.write(raw)
    return str(target.resolve())


def payload(q,parts):
    if "source" in q:
        src=Path(q["source"]).resolve()
        require(src.suffix.lower()==".glb" and src.is_file(),"需要已有 .glb")
        return {"source":str(src)}
    return {"bytes":base64.b64encode(model(parts)).decode()}


def physics(q,parts):
    inp=payload(q,parts)
    spec={k:v for k,v in q.items() if k not in ("op","out","rev","name")}
    data=node("studio",spec|inp|{"physics":True})
    raw=Path(inp["source"]).read_bytes() if "source" in inp else base64.b64decode(inp["bytes"])
    n=int.from_bytes(raw[12:16],"little")
    meta=json.loads(raw[20:20+n])
    size=meta["buffers"][0]["byteLength"]
    require(28+n+((size+3)//4)*4==len(raw),"仅支持单个内嵌 BIN 数据块")
    buf=Binary(meta,raw[28+n:28+n+size])
    animations=meta.setdefault("animations",[])
    clip=next((a for a in animations if a.get("name")==q.get("clip")),None) if "clip" in q else None
    name=q.get("name",(q.get("clip") or data.get("pace") or "Idle")+".Dynamics")
    require(name and all(a.get("name")!=name for a in animations),"目标动作同名")
    driven={(t["index"],t.get("path","rotation")) for t in data["tracks"]}
    require(all(idx is not None for idx,_ in driven) and len(driven)==len(data["tracks"]),"找不到骨骼节点或通道重复")
    result=dict(name=name,channels=[],samplers=[])
    if clip:
        for channel in clip["channels"]:
            target=channel["target"]
            if (target["node"],target["path"]) in driven:
                continue
            result["channels"].append(dict(channel,sampler=len(result["samplers"])))
            result["samplers"].append(clip["samplers"][channel["sampler"]])
        duration=max(meta["accessors"][s["input"]]["max"][0] for s in clip["samplers"])
        require(abs(duration-data["times"][-1])<1e-4,"合成时长必须与源动作相同")
    time=buf.array(data["times"],"SCALAR",bounds=True)
    for t in data["tracks"]:
        path=t.get("path","rotation")
        cols=4 if path=="rotation" else 3
        values=np.asarray(t["values"]).reshape(-1,cols)
        require(len(values)==len(data["times"]) and np.isfinite(values).all(),"无效姿势")
        if path=="rotation":
            require(np.allclose(np.linalg.norm(values,axis=1),1),"无效旋转")
        result["channels"].append(dict(sampler=len(result["samplers"]),target=dict(node=t["index"],path=path)))
        result["samplers"].append(dict(input=time,output=buf.array(values,"VEC"+str(cols)),interpolation="LINEAR"))
    animations.append(result)
    return dict(out=output(q["out"],buf.build()),clip=name,frames=len(data["times"]),joints=len({n for n,_ in driven}),
                duration=data["times"][-1])
