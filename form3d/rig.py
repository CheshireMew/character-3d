"""Bind authored vertices and export their rest geometry and weights."""
from dataclasses import replace
from pathlib import Path

import numpy as np

from .glb import Binary
from .glb_space import world
from .validation import fields, positive, require, vec


def skeleton(rig):
    ids={}
    for i,b in enumerate(rig):
        fields(b,"name parent head_mm tail_mm")
        name=b["name"]
        require(name and name not in ids and isinstance(name,str) and not set(".[]:/").intersection(name),
                "骨名须唯一且兼容 Three.js")
        require(not b.get("parent") or b["parent"] in ids,"父骨须先声明")
        vec(b["head_mm"])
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
    # Sum influences per joint before retaining the four strongest.
    links = np.asarray(indices,dtype=int)
    raw = np.asarray(weights,dtype=float)
    require(links.shape==raw.shape and np.isfinite(raw).all() and np.all(raw>=0),"无效的骨骼权重")
    out = np.zeros((len(links),8))
    for index,(joints,values) in enumerate(zip(links,raw)):
        keys,rows = np.unique(joints,return_inverse=True)
        amounts = np.bincount(rows.ravel(),weights=values)
        best = np.argsort(-amounts,kind="stable")[:4]
        total=amounts[best].sum()
        require(total>0,"缺少骨骼影响")
        out[index,:len(best)]=keys[best]
        out[index,4:4+len(best)]=amounts[best]/total
    return out


def attach(part,rule,rig,ids,parts):
    count=len(part.v)
    if rule=="inherit":
        from .surfaces import layout
        parent=parts[part.origin["parent"]]
        require(parent.skin is not None,"底面尚未绑定")
        # Interpolate on the parent sheet so raised trim follows its own attachment.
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
        start=rows*cols if part.origin.get("layer")=="inner" else 0
        for dx,dy,w in [(0,0,(1-a)*(1-b)),(1,0,a*(1-b)),(0,1,(1-a)*b),(1,1,a*b)]:
            src=parent.skin[start+(j+dy)*cols+(i+dx)%cols]
            indices.append(src[:,:4])
            weights.append(src[:,4:]*w[:,None])
        return pack(np.hstack(indices),np.hstack(weights))
    if isinstance(rule,str):
        result=np.zeros((count,8))
        result[:,0]=ids[rule]
        result[:,4]=1
        return result
    fields(rule,"bones power from faces max_mm side axis ends")
    names=rule["bones"]
    require(names and len(set(names))==len(names),"指定不重复的承载骨")
    if "from" in rule:
        require("ends" not in rule,"表面转移与截面绑定不能同时使用")
        import igl

        from .character_regions import indices
        p=parts[rule["from"]]
        require(p is not part and p.skin is not None and p.name!=part.name,"请先绑定权重来源表面")
        ranges=rule.get("faces")
        require(ranges is None or all(0<=a<b<=len(p.f) for a,b in ranges),"权重来源分区越界")
        f=p.f[indices(p,ranges)]
        if "side" in rule:
            axis=rule.get("axis","x")
            require(axis in ("x","y","z") and rule["side"] in (-1,1),"指定解剖轴和正负侧")
            f=f[(p.v[f,"xyz".index(axis)]*rule["side"]>=0).all(axis=1)]
        require(len(f),"来源区域为空")
        d,hit,closest=igl.point_mesh_squared_distance(part.v,p.v,f)
        if "max_mm" in rule:
            require(d.max()<=positive(rule["max_mm"],"max_mm")**2,"衣片与权重来源距离过大","gap")
        tri=f[hit.ravel()]
        weights=igl.barycentric_coordinates(closest,*p.v[tri].transpose(1,0,2))
        source=p.skin[tri]
        bones=source[:,:,:4].reshape(count,-1)
        amounts=(source[:,:,4:]*np.maximum(weights[:,:,None],0)).reshape(count,-1)
        amounts*=np.isin(bones,[ids[n] for n in names])
        require((amounts.sum(1)>0).all(),"该区域没有可传递的允许骨骼","weights")
        return pack(bones,amounts)
    require(not {"faces","max_mm","axis","side"}.intersection(rule),"按表面转移权重需要 from")
    power=positive(rule.get("power",4),"power")
    # Scale proximity to the skeleton rather than to an absolute body size.
    heads = np.array([rig[ids[k]]["head_mm"] for k in names],float)
    tails = np.array([rig[ids[k]].get("tail_mm",start) for k,start in zip(names,heads)],float)
    axis = tails-heads
    lengths = np.linalg.norm(axis,axis=1)
    unit = max(float(np.median(lengths))*.12, .1)
    distances=[]
    for origin,vector,length in zip(heads,axis,lengths):
        displacement=part.v-origin
        t=np.clip(displacement@vector/max(length**2,1.e-10),0,1)
        distances.append(np.linalg.norm(displacement-t[:,None]*vector,axis=1))
    d=np.column_stack(distances)
    order=np.argsort(d,axis=1,kind="stable")[:,:4]
    best=np.take_along_axis(d,order,axis=1)
    score=((unit+best[:,:1])/(unit+best))**power
    weights=pack(np.array([ids[n] for n in names])[order],score)
    if "ends" in rule:
        from .surfaces import layout
        require(part.origin["kind"] in ("loft","profile"),"截面绑定仅适用于封闭放样")
        low,high=rule["ends"]
        require(low in names and high in names and low!=high,"需要指定起止两端承载骨")
        rows,cols,_=layout(part.origin)
        u=np.repeat(np.linspace(0,1,rows),cols)
        u=np.r_[u,0,1]
        u=u*u*(3-2*u)
        weights=pack(np.tile([ids[low],ids[high]],(len(u),1)),np.c_[1-u,u])
    return weights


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
            copy_changed=isinstance(rule,dict) and "from" in rule and parts[rule["from"]] is not before[rule["from"]]
            if follows or copy_changed or (isinstance(rule,dict) and part is not before[name]):
                skin=attach(part,rule,rig,ids,parts)
                if not np.allclose(part.skin,skin):
                    require(not part.locked,"锁定部件的蒙皮将改变","locked",part=name)
                    parts[name]=replace(part,skin=skin)


def model(parts,design=None,*,source=None,mapping=None,rev=None,recipe=None,designer=None):
    from .delivery_manifest import manifest
    from .delivery_material import material, vertex_tint
    from .performance import add_animation, deltas
    from .uv import tangents
    source=source or parts
    mapping=mapping or {}
    design=design or {}
    cache={}
    rig=next((p.origin["_rig"] for p in parts.values() if "_rig" in (p.origin or {})),[])
    ids=skeleton(rig) if rig else {}
    d=dict(asset=dict(version="2.0",generator="Form3D"),scene=0,scenes=[dict(nodes=[])],
           nodes=[],meshes=[],materials=[])
    roots,nodes=d["scenes"][0]["nodes"],d["nodes"]
    buf=Binary(d)
    d["scenes"][0]["extras"]=dict(form3d=manifest(buf,parts,source,design,mapping,rev))
    if "playback" in design:
        from .modeling.runtime_export import embed
        embed(d["scenes"][0]["extras"],design,mapping)
    if recipe:
        d["scenes"][0]["extras"]["form3d"]["recipe"]=recipe
    if designer is not None:
        d["scenes"][0]["extras"]["form3d"]["designer"]=designer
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
        mat=material(buf,p,design,cache)
        tint=vertex_tint(p,source,mapping)
        if p.has_uv:
            at["TEXCOORD_0"]=buf.array(p.art[:,:2],"VEC2")
            if "normalTexture" in mat:
                tangent=tangents(p)
                at["TANGENT"]=buf.array(np.c_[world(tangent[:,:3]),tangent[:,3]],"VEC4")
        if tint is not None:
            at["COLOR_0"]=buf.array(tint,"VEC4")
        if p.style:
            info["extras"]=dict(form3d=p.style)
        if p.skin is not None:
            require(rig and p.skin[:,:4].max()<len(rig),"找不到绑定骨架")
            at.update(JOINTS_0=buf.array(p.skin[:,:4],"VEC4","<u2"),WEIGHTS_0=buf.array(p.skin[:,4:],"VEC4"))
            info["skin"]=0
        roots.append(len(nodes));nodes.append(info)
        d["materials"].append(mat)
        primitive=dict(attributes=at,indices=buf.array(p.f.ravel(),"SCALAR","<u4"),material=len(d["materials"])-1)
        mesh=dict(name=p.name,primitives=[primitive])
        keys=[]
        for k,delta in deltas(source[p.name],design):
            keys.append(k)
            if p.name in mapping:
                delta=delta[mapping[p.name]]
            target=buf.array(world(delta)*.001,"VEC3",bounds=True)
            primitive.setdefault("targets",[]).append(dict(POSITION=target))
        if keys:
            mesh.update(weights=[0.]*len(keys),extras=dict(targetNames=keys))
        d["meshes"].append(mesh)
    add_animation(buf,rig,design)
    return buf.build()


def output(path,raw):
    target=Path(path)
    require(target.suffix.lower()==".glb","请指定新的 .glb 文件")
    with target.open("xb") as f:
        f.write(raw)
    return str(target.resolve())
