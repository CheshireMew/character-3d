"""Sampled attachments for saved Blender meshes. Units are always millimetres."""
from io import BytesIO
import json

import igl
import numpy as np

from .editing import check_update, conform
from .validation import fields, positive, require
from .topology import same_topology
from .serialization import store, unpack


def import_samples(db, parts, path):
    """An optional table keeps the original project format and single-pose path intact."""
    with np.load(path,allow_pickle=False) as src:
        meta=json.loads(str(src["meta"]))
        if "frames" not in meta:
            return
        frames=meta["frames"]
        require(isinstance(frames,list) and len(frames)>1 and all(type(f) is int for f in frames)
                and frames==sorted(set(frames)) and meta["frame"] in frames,"无效采样帧")
        db.execute("CREATE TABLE IF NOT EXISTS poses (part TEXT, frame INTEGER, data BLOB, PRIMARY KEY(part,frame))")
        for i,row in enumerate(meta["parts"]):
            name=row["name"]
            p=parts[name]
            require(np.array_equal(p.v,src[f"v{i}"]) and np.array_equal(p.f,src[f"f{i}"])
                    and np.array_equal(p.source_ids,src[f"ids{i}"]) and p.origin["file"]==meta["file"],
                    "导入过程中快照发生变化","mapping",part=name)
            for index,frame in enumerate(frames):
                if frame==meta["frame"]:
                    continue
                v=src[f"pose{index}_{i}"]
                require(v.shape==p.v.shape and np.isfinite(v).all(),"采样顶点不匹配","mapping",part=name,frame=frame)
                db.execute("INSERT INTO poses VALUES(?,?,?)",(name,frame,store(v=v)))


def posed(db,p,frame):
    if frame==p.origin["frame"]:
        return p
    row=db.connect().execute("SELECT data FROM poses WHERE part=? AND frame=?",(p.name,frame)).fetchone()
    require(row,"缺失采样帧","mapping",part=p.name,frame=frame)
    return p.updated(unpack(row[0])["v"])


def basis(t):
    u=t[:,1]-t[:,0]
    n=np.cross(u,t[:,2]-t[:,0])
    a,b=np.linalg.norm(u,axis=1),np.linalg.norm(n,axis=1)
    require((a>1e-10).all() and (b>1e-10).all(),"附着三角面已退化","fold")
    u,n=u/a[:,None],n/b[:,None]
    return np.stack((u,np.cross(n,u),n),axis=1)


def anchors(child,parent,rule):
    ids=rule.get("vertices")
    if ids is not None:
        require(isinstance(ids,list) and ids and all(type(i) is int and 0<=i<len(child.v) for i in ids)
                and len(ids)==len(set(ids)),"附着顶点需为不重复的有效索引")
        ids=np.asarray(ids)
    else:
        ids=np.arange(len(child.v))
    points=child.v[ids]
    ds,faces,near=igl.point_mesh_squared_distance(points,parent.v,parent.f)
    peak=float(np.sqrt(ds.max()))
    require(peak<=positive(rule["max_bind_mm"],"max_bind_mm"),"参考姿势离附着面过远","miss",
            part=child.name,vertex=int(ids[ds.argmax()]),distance_mm=peak)
    tri=parent.f[faces.ravel()]
    triangles=parent.v[tri]
    axes=basis(triangles)
    weights=igl.barycentric_coordinates(near,*triangles.transpose(1,0,2))
    offsets=np.einsum("nij,nj->ni",axes,points-near)
    return ids,tri,weights,offsets


def follow_points(child,parent,anchor):
    ids,tri,weights,offsets=anchor
    v=child.v.copy()
    triangles=parent.v[tri]
    v[ids]=np.einsum("ni,nij->nj",weights,triangles)+np.einsum("ni,nij->nj",offsets,basis(triangles))
    return child.updated(v)


def solve(db,rev,rules,*,payload=False,preview=None):
    require(isinstance(rules,list) and rules,"follow 需要非空规则列表")
    src,scene=db.scene(0),db.scene(rev)
    require(set(src)==set(scene),"多帧回写需要原快照部件","mapping")
    names=[]
    parents=set()
    for rule in rules:
        fields(rule,"part against method limit_mm gap_mm view max_bind_mm vertices")
        name,other=rule["part"],rule["against"]
        require(name in src and other in src and name!=other and name not in names,
                "每个随动部件只能指定一个不同的承托面")
        names.append(name)
        parents.add(other)
    require(not parents.intersection(names),"承托面不能同时作为待修正件","conflict")
    origin=src[names[0]].origin or {}
    frames=origin.get("frames")
    require(frames and len(frames)>1,"请先用 capture.frames 采集多帧快照","mapping")
    if preview is not None:
        require(type(preview["frame"]) is int and preview["frame"] in frames,
                "需要指定已采样的预览帧","mapping",frames=frames)
    selected=names+sorted(parents)
    for n in selected:
        p=src[n]
        info=p.origin or {}
        require(all(info.get(k)==origin.get(k) for k in ("frame","frames","anchor","file"))
                and info.get("file") and p.source_ids is not None and same_topology(p,scene[n])
                and np.array_equal(p.source_ids,scene[n].source_ids),
                "随动部件需要来自同一套帧与源映射","mapping",part=n)
        if payload and n in names:
            require(not p.locked,"随动部件已锁定","locked",part=n)
            require(info["binding"] in ("static","linear"),"随动部件不支持可逆回写","mapping",part=n)
            for other in src.values():
                o=other.origin or {}
                if other is not p and o.get("file")==info["file"] and o.get("object")==info["object"]:
                    require(not np.intersect1d(p.source_ids,other.source_ids).size,
                            "对象的源顶点在两个部件中重叠","mapping",part=n)
    objects=[src[n].origin["object"] for n in selected]
    require(len(objects)==len(set(objects)),"同一源对象请合并成完整部件","mapping")
    for n,p in src.items():
        if n not in names:
            require(np.array_equal(p.v,scene[n].v),"请把与随动无关的修改分开回写","conflict",part=n)
    records=[]
    arrays={}
    for i,rule in enumerate(rules):
        method=rule.get("method","clearance")
        require(method in ("clearance","attach"),"method 需要 clearance 或 attach")
        fields(rule,"part against method limit_mm "+("gap_mm view" if method=="clearance" else "max_bind_mm vertices"))
        n,other=rule["part"],rule["against"]
        limit=positive(rule["limit_mm"],"limit_mm")
        target=src[other]
        if method=="attach":
            require(target.origin["binding"] in ("static","linear"),"固定面索引需要可证明的承托面映射","mapping")
            binding=anchors(scene[n],target,rule)
            if "vertices" in rule:
                changed=np.flatnonzero(np.any(scene[n].v!=src[n].v,axis=1))
                require(np.isin(changed,binding[0]).all(),"局部随动范围没有覆盖全部提案改动","conflict",part=n)
        else:
            require(np.array_equal(src[n].v,scene[n].v),"间距修正沿用源动作，请从未改动的部件开始","conflict",part=n)
        rows=[]
        for j,frame in enumerate(frames):
            child,parent=posed(db,src[n],frame),posed(db,target,frame)
            info={}
            if method=="attach":
                new=follow_points(child,parent,binding)
            else:
                new,info=conform(child,parent,dict(op="conform",part=n,against=other,limit_mm=limit,
                                                gap_mm=rule["gap_mm"],view=rule.get("view","front")))
            delta=np.linalg.norm(new.v-child.v,axis=1)
            worst=int(delta.argmax())
            peak=float(delta[worst])
            if peak<=limit+1e-8:
                check_update(child,new,limit)
            rows.append(dict(frame=frame,peak_mm=peak,vertex=worst,point_mm=child.v[worst].tolist(),
                             moved=int((delta>1e-8).sum()),over_limit=peak>limit+1e-8,**info))
            if payload:
                arrays[f"new{j}_{i}"]=new.v
            if preview is not None and frame==preview["frame"]:
                preview["before"].update({n:child,other:parent})
                preview["after"].update({n:new,other:parent})
        records.append(dict(part=n,against=other,method=method,frames=rows,
                            binding=src[n].origin["binding"],locked=src[n].locked,
                            first=next((r["frame"] for r in rows if r["moved"]),None),
                            worst=max(rows,key=lambda r:r["peak_mm"])["frame"] if any(r["moved"] for r in rows) else None,
                            peak_mm=max(r["peak_mm"] for r in rows),within_limit=not any(r["over_limit"] for r in rows)))
    report=dict(rev=rev,reference=origin["frame"],frames=frames,rules=records,
                within_limit=all(r["within_limit"] for r in records),scope="sampled_frames")
    report["worst_frame"]=max(records,key=lambda r:r["peak_mm"])["worst"]
    if payload:
        for i,n in enumerate(selected):
            p=src[n]
            arrays[f"ids{i}"]=p.source_ids
            arrays[f"f{i}"]=p.f
            for j,frame in enumerate(frames):
                arrays[f"base{j}_{i}"]=posed(db,p,frame).v
    return report,arrays,selected


def scan(db,q,renderer):
    from .review import require_project
    require_project(db,q.get("rev",db.head))
    preview=None
    if "out" in q or "pixel" in q:
        preview=dict(frame=q.get("frame"),before={},after={})
    else:
        require("frame" not in q and "camera" not in q,"指定预览帧与相机还需要 out 或 pixel")
    report,_,_=solve(db,q.get("rev",db.head),q["follow"],preview=preview)
    if preview is not None:
        from .camera import Camera
        before,after=preview["before"],preview["after"]
        cam=Camera(q.get("camera",{}),{**before,**{("after",n):p for n,p in after.items()}})
        result=report["preview"]=dict(frame=preview["frame"],parts=list(before),camera=cam.as_dict())
        if "pixel" in q:
            result["probe"]={k:cam.probe(preview[k],q["pixel"]) for k in ("before","after")}
        if "out" in q:
            result.update(renderer.render(after,cam,"studio",q["out"],before))
    return report


def write(db,q,meta):
    from .blender_process import blender
    from .review import require_project
    require_project(db,q["rev"])
    report,arrays,names=solve(db,q["rev"],q["follow"],payload=True)
    require(report["within_limit"],"随动位移超出限制，请检查最差帧","limit",scan=report)
    require(any(r["first"] is not None for r in report["rules"]),"采样帧无需修正","unchanged")
    parts=db.scene(0)
    origin=parts[names[0]].origin
    meta.update({k:origin[k] for k in ("file","frames","frame","anchor")})
    meta["count"]=len(q["follow"])
    for n in names:
        meta["parts"].append({k:parts[n].origin.get(k) for k in ("object","binding","material")})
    stream=BytesIO()
    np.savez_compressed(stream,meta=json.dumps(meta),**arrays)
    result=blender(q,meta["file"]["path"],"blender_follow.py",stream.getvalue())
    return dict(rev=q["rev"],scan=report,master=meta["file"]["path"],**result)
