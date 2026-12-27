"""Reproduce tests/studio.ts in a headless ModernGL context, including the original pose suite."""
import json
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw
from .geometry import Part, positive, require, vec
from .view import Camera
from .variants import font
from .portrait import node, Portrait, world
from .rig import payload


def local(a):
    return np.asarray(a)[...,[0,2,1]]*[1,-1,1]


def decode(data, q, parts):
    offset=int.from_bytes(data[:4],"little")+4
    meta=json.loads(data[4:offset])
    def take(n,cols,dtype="f4"):
        nonlocal offset
        a=np.frombuffer(data,dtype=dtype,count=n*cols,offset=offset).reshape(n,cols)
        offset+=a.nbytes
        return a
    source=Path(q.get("source","")).resolve()
    sheets=Path(q.get("sheets",source.parent.parent/"textures"))
    base={}
    scenes=[]
    for i,frame in enumerate(meta["frames"]):
        scene={}
        for m in meta["meshes"]:
            n,name=m["N"],m["name"]
            if i==0:
                faces=take(m["K"]//3,3,"u4")
                base[name]=(faces,take(n,6) if m["art"] else None)
            faces,packed=base[name]
            xyz=take(n,6)
            style=m.get("style") or {}
            src=(parts or {}).get(name)
            if src:
                style=src.style or {}
            if q.get("pilot") and "pilot" not in style:
                role={"Face":"face","Hair":"hair","Legs":"legs","Pistol":"legs",
                      "Coat":"coat","Torso":"torso"}.get(name)
                require(role and packed is not None,"pilot 模式需要原角色的部位名与专用顶点属性")
                style={"pilot":dict(role=role)}
            if "pilot" in style:
                pilot=dict(style["pilot"])
                if pilot["role"] in ("coat","legs") and ("sheets" in q or "sheet" not in pilot):
                    sheet=sheets/(pilot["role"]+".png")
                    require(sheet.is_file(),"找不到服装图案 "+str(sheet))
                    pilot["sheet"]=str(sheet)
                if "pivot" in frame and pilot["role"] in ("face","hair","ear","skin"):
                    pilot.update(pivot_mm=(local(frame["pivot"])*1000).tolist(),
                                 axes=np.array(frame["axes"]).reshape(3,3).T.tolist(),
                                 unit=frame["unit"]*pilot.get("unit",1))
                style=dict(style,pilot=pilot)
            color="#adc6d0"
            if src:
                color=src.color
            elif m.get("base"):
                color="#"+bytes(np.round(np.clip(m["base"][:3],0,1)**(1/2.2)*255).astype("u1")).hex()
            scene[name]=Part(name,local(xyz[:,:3])*1000,faces,color,origin={"kind":"pose"},
                             shading=local(xyz[:,3:]),style=style,art=packed)
        scenes.append(scene)
    require(offset==len(data),"姿势数据错误")
    return meta,scenes


def crossings(a,b):
    # Directed edges in both directions, excluding touches at their endpoints.
    total=0
    example=None
    for x,y in ((a,b),(b,a)):
        edges=np.unique(np.sort(np.concatenate((x.f[:,[0,1]],x.f[:,[1,2]],x.f[:,[2,0]])),axis=1),axis=0)
        starts=x.v[edges[:,0]]
        directions=x.v[edges[:,1]]-starts
        keep=np.linalg.norm(directions,axis=1)>1e-6
        starts,directions=starts[keep],directions[keep]
        if not len(starts):
            continue
        hit,t,_=y.tree.intersect_ray_first(y.v,y.f,starts,directions)
        idx=np.flatnonzero((hit.ravel()>=0)&(t.ravel()>1e-5)&(t.ravel()<1.-1e-5))
        total+=len(idx)
        if example is None and len(idx):
            i=idx[0]
            example=(starts[i]+t.ravel()[i]*directions[i]).tolist()
    return dict(parts=[a.name,b.name],edge_hits=total,point_mm=example)


def camera(shot,parts,q):
    a=np.deg2rad(shot["turned"])
    factor=positive(q.get("scale",1.),"scale")
    high=shot["high"]*1000*factor
    mid=np.array([shot["x"]*np.cos(a),shot["x"]*np.sin(a),shot["y"]])*1000*factor
    mid+=vec(q.get("offset_mm",[0,0,0]))
    if shot["name"].startswith("turn"):
        mid=vec(q.get("center_mm",mid))
        high=q.get("width_mm",high)
    size=q.get("size",2000)
    c=Camera(dict(center_mm=mid,width_mm=high,view=shot["turned"],size=[size,size]),parts)
    # Original camera uses a 5 degree field of view and a vertical offset for some close-ups.
    up=shot["up"]
    direction=c.axes[2]+np.array([0.,0.,up])
    direction/=np.linalg.norm(direction)
    c.axes[2]=direction
    c.axes[1]=np.cross(direction,c.axes[0])
    c.half[2]=max(np.max(np.abs((part.v-mid)@direction)) for part in parts.values())+80.
    c.distance=high*.5/np.tan(np.deg2rad(2.5))*np.hypot(1.,up)
    c.half[:2]*=np.hypot(1.,up)
    c.half[2]*=1.25
    return c


def review(renderer,q,parts):
    target=Path(q["out"]).resolve()
    require(not target.exists(),"检查图请使用新目录")
    sets=q.get("sets",["turn","poses"])
    require(isinstance(sets,list) and sets and set(sets)<={"full","bust","face","close","turn","poses"},
            "选择 full、bust、face、close、turn、poses")
    require(not ("poses" in sets and "clip" in q),"固定姿势和已有动作分开拍摄")
    spec={k:v for k,v in q.items() if k not in ("op","out","rev","source")}
    data=node("studio",spec|payload(q,parts)|dict(sets=sets),True)
    meta,scenes=decode(data,q,parts)
    checks={}
    for frame,scene in zip(meta["frames"],scenes):
        if q.get("pairs"):
            checks[frame["name"]]=[crossings(scene[a],scene[b]) for a,b in q["pairs"]]
    groups={}
    import re
    for shot in meta["shots"]:
        name=shot["name"]
        group=("poses" if re.fullmatch(r"(?:run|reach|crouch|twist)\d+",name) else
               "turn" if name.startswith("turn") else "bust" if name.startswith("bust") else
               "face" if name.startswith("face") else "full" if name in ("front","back","side","right") else "close")
        groups.setdefault(group,[]).append((shot,camera(shot,scenes[shot["frame"]],q)))
    require(groups,"没有可用机位")
    target.mkdir(parents=True,exist_ok=False)
    summaries={}
    for key,items in groups.items():
        cols=min(len(items),6 if key=="turn" else 4)
        cell=min(360,items[0][1].size[0])
        sheet=Image.new("RGB",(cols*cell,((len(items)+cols-1)//cols)*(cell+26)),"#20232b")
        draw=ImageDraw.Draw(sheet)
        for i,(shot,cam) in enumerate(items):
            scene=scenes[shot["frame"]]
            image=renderer.image(scene,cam,"anime")
            image.save(target/(shot["name"]+".png"))
            x,y=i%cols*cell,i//cols*(cell+26)
            sheet.paste(image.resize((cell,cell),Image.Resampling.LANCZOS),(x,y))
            draw.text((x+8,y+cell+1),shot["name"],fill="white",font=font())
        sheet.save(target/(key+"-sheet.png"))
        summaries[key]=len(items)
    return dict(out=str(target),shots=summaries,frames=[f["name"] for f in meta["frames"]],checks=checks)
