"""Binary bridge for original patterns and traced boundaries, plus the actual upstream chest relief."""
import json
from pathlib import Path
import numpy as np

from .geometry import Part, fields, positive, require, vec
from .portrait import node, validate, world
from .rig import skeleton
from .surfaces import count


def relief(body, pivot, unit):
    from scipy.ndimage import distance_transform_edt
    # Field in the original working frame. Rays come from the viewer, not from the body centre.
    pitch=.002
    x0,y0=-.30,.93
    width,height=301,264
    j,i=np.indices((height,width))
    x=x0+pitch*i.ravel()
    y=y0+pitch*j.ravel()
    origins=np.column_stack((x,np.full_like(x,-1.006),y-1.446))*unit*1000+pivot
    direction=np.tile([0.,1.,0.],(len(x),1))
    face,t,_=body.tree.intersect_ray_first(body.v,body.f,origins,direction)
    depth=(1.-t.ravel()/(unit*1000)).reshape(height,width)
    miss=face.reshape(height,width)<0
    require(not miss.all(),"胸前测量范围没有命中，请检查 pivot_mm、unit 和目标网格")
    nearest=distance_transform_edt(miss,return_distances=False,return_indices=True)
    depth=depth[tuple(nearest)]
    return dict(pitch=pitch,x0=x0,y0=y0,width=width,height=height,front=depth.ravel().tolist())


def traced(spec,rig,parts):
    fields(spec,"kind edges spans mode steps ease root pivot_mm unit chains against gap_mm blend_mm color locked")
    require(spec["mode"] in ("fringe","back","side","cap","under"),"未知发束分区")
    require(len(spec["edges"])==len(spec["spans"])+1>=2,"N 束需要 N+1 条边界")
    count(spec.get("steps",60),3,1024)
    positive(spec.get("ease",1.15),"ease")
    positive(spec.get("blend_mm",45),"blend_mm")
    ids=skeleton(rig) if rig else {spec.get("root","Head"):0}
    root=spec.get("root","Head")
    require(root in ids,"找不到发根骨")
    pivot=vec(spec.get("pivot_mm",rig[ids[root]]["head_mm"] if rig else [0,6,1446]))
    unit=positive(spec.get("unit",1),"unit")
    for e in spec["edges"]:
        fields(e,"shared split free left right")
        s=e.get("split",1.)
        require(0<s<=1 and s<e.get("free",s+.1),"先分叉再完全分离")
        require(len(e["shared"])>=2,"共边至少两个点")
        require(s<1 or not ("left" in e or "right" in e),"提供分支时需要 split")
        for key in (("shared","left","right") if s<1 else ("shared",)):
            require(len(e[key]) and all(vec(p).size==3 for p in e[key]),"每条边都要给出三维坐标")
    for span in spec["spans"]:
        fields(span,"id range bend_mm thick_mm camber_mm lift_mm bands tint")
        positive(span.get("thick_mm",5),"thick_mm")
        if "range" in span:
            vec(span["range"],2)
    chains=[]
    for c in spec.get("chains",[]):
        fields(c,"name u")
        require("u" in c and (not chains or c["u"]>chains[-1]["u"]),"骨链按 u 递增")
        pts=[]
        while (name:=c["name"]+"_"+str(len(pts))) in ids:
            b=rig[ids[name]]
            require(b.get("parent")== (root if not pts else c["name"]+"_"+str(len(pts)-1)),
                    "骨链需要连续，从 root 开始")
            pts.append(b["head_mm"])
        require(len(pts)>1 and np.all(np.diff(np.array(pts)[:,2])<0),"发链从高到低，末端需有定位骨")
        chains.append(dict(c,points_mm=pts))
    extra={}
    if "against" in spec:
        positive(spec.get("gap_mm",7.5),"gap_mm")
        extra["relief"]=relief(parts[spec["against"]],pivot,unit)
    return dict(spec,chains=chains,names=list(ids),pivot_mm=pivot.tolist(),**extra)


def generate(row,rig,parts):
    original=row["kind"]=="pilot_pattern"
    if original:
        fields(row,"kind parts pivot_mm unit tables hem_mm sheets locked bands")
        require(not rig and not parts,"原版型自带骨架，放在第一个来源，其他附件可接在后面")
        roles=row.get("parts",["face","hair"])
        require(roles and set(roles)<={"face","hair","torso","coat","legs"},"检查版型部件名")
        fields(row.get("tables",{}),"SKULL PROFILE TORSO ARM LEG CAP_SIDE CAP_FRONT CAP_BACK DRAPE "
                                    "CUTS OPEN FRINGES COMB LOCK_IN LOCK_OUT LOCK_SIDE FINE_IN FINE_OUT FOLDS")
        vec([row.get("hem_mm",0)],1)
        positive(row.get("unit",1),"unit")
        spec=dict(row,parts=roles)
        if {"coat","legs"}.intersection(roles):
            for role in {"coat","legs"}.intersection(roles):
                require("sheets" in row and (Path(row["sheets"])/(role+".png")).is_file(),
                        "请提供包含 "+role+".png 的 sheets 目录")
    else:
        spec=traced(row,rig,parts)
    pivot=vec(spec.get("pivot_mm",[0,6,1446])).tolist()
    data=node("patterns",spec,True)
    offset=int.from_bytes(data[:4],"little")+4
    meta=json.loads(data[4:offset])
    if original:
        rig.extend(meta["skeleton"])
        skeleton(rig)
    def take(n,k,dtype="f4"):
        nonlocal offset
        a=np.frombuffer(data,dtype=dtype,count=n*k,offset=offset).reshape(n,k)
        offset+=a.nbytes
        return a
    for i,item in enumerate(meta["parts"]):
        n,role=item["count"],item["role"]
        f=take(item["indices"]//3,3,"u4")
        v=take(n,3)[:,[0,2,1]]*[1000,-1000,1000]
        if not original:
            # A side wall tapers to one point at full separation. The last
            # quad there has two identical corners and only one real face.
            a,b,c=v[f].transpose(1,0,2)
            f=f[(a!=b).any(1)&(b!=c).any(1)&(c!=a).any(1)]
        normals=take(n,3)[:,[0,2,1]]*[1,-1,1]
        art=np.column_stack((take(n,2),take(n,4)))
        skin=np.column_stack((take(n,4,"u2"),take(n,4)))
        cfg=dict(pivot_mm=pivot,unit=item["unit"],role=role)
        origin=dict(kind=row["kind"],source_role=role)
        if i==0:
            origin["_pattern"]=row
        if role=="hair":
            param=row if original else row["spans"][i]
            cfg.update({k:param[k] for k in ("bands","tint") if k in param})
            if not original:
                origin.update(mode=row["mode"],span=i,collection=row["spans"][0]["id"])
                if "against" in row:
                    origin["against"]=row["against"]
        if role in ("coat","legs"):
            cfg["sheet"]=str((Path(row["sheets"])/(role+".png")).resolve())
        validate(cfg)
        color={"hair":"#383b61","face":"#e8d3c5","coat":"#eceaf2","torso":"#3a414d","legs":"#35404f"}
        yield Part(item["name"],v,f,row.get("color",color[role]),row.get("locked",False),origin,
                   shading=normals,style={"pilot":cfg},art=art,skin=skin if rig else None)
    require(offset==len(data),"发束模型二进制长度不匹配")


def retrace(scene,edit,check):
    """Move one named edge on every sharing strand, retaining local edits on top."""
    fields(edit,"op part edge set limit_mm")
    part=scene[edit["part"]]
    require(part.origin.get("kind")=="locks","retrace 只编辑共边发束")
    owner=scene[part.origin["collection"]]
    row=owner.origin["_pattern"]
    edges=list(row["edges"])
    i=edit["edge"]
    require(type(i) is int and 0<=i<len(edges),"边界编号超出范围")
    limit=positive(edit["limit_mm"],"limit_mm")
    edges[i]=dict(edges[i],**edit["set"])
    nextrow=dict(row,edges=edges)
    linked=regenerate(scene,scene,owner,nextrow,limit,check)
    return dict(op="retrace",part=part.name,edge=i,linked=linked)


def regenerate(scene,previous,owner,nextrow,limit,check):
    """Fit the old and new strokes against their respective chest surfaces."""
    from dataclasses import replace
    row=owner.origin["_pattern"]
    rig=next((p.origin["_rig"] for p in scene.values() if "_rig" in (p.origin or {})),[])
    old=list(generate(row,rig,previous))
    fresh=list(generate(nextrow,rig,scene))
    linked=[]
    for basis,item in zip(old,fresh):
        current=scene[item.name]
        if (item.name!=owner.name or row==nextrow) and np.array_equal(basis.v,item.v) and np.array_equal(basis.art,item.art):
            continue
        require(not current.locked,"相邻发束或边界已锁定","locked",part=item.name)
        require(np.array_equal(item.f,current.f),"不能改变已有发束的拓扑")
        revised=replace(current,v=item.v+(current.v-basis.v),art=item.art,
                        shading=item.shading,skin=item.skin,origin=dict(current.origin,**item.origin))
        linked.append(check(current,revised,limit))
        scene[item.name]=revised
    return linked
