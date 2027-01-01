"""Sample embedded glTF tracks on registered surfaces without altering the Studio runtime."""
import mmap
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

from ..file_info import stamp
from ..glb import GLB
from ..glb_accessors import unpack
from ..glb_container import container
from ..glb_space import millimeters, world
from ..performance import skin_points
from ..validation import fields, require
from .interpolation import sample as sample
from .interpolation import transforms_at


@contextmanager
def runtime(parts,design=None):
    files=[(p.origin or {}).get("_runtime") for p in parts.values()]
    if design and design.get("motions") and not any(files):
        from ..delivery_mesh import prepare
        from ..glb import decode
        from ..rig import model
        expanded,ix,_=prepare(parts,design,{},None)
        yield decode(model(expanded,design,source=parts,mapping=ix))
        return
    require(files and files[0] and all(f==files[0] for f in files),"需要同一播放版导入的部件")
    path=Path(files[0]["path"])
    require(stamp(path)==files[0],"登记的播放文件已改变","stale")
    doc,offset=container(path)
    with path.open("rb") as fp,mmap.mmap(fp.fileno(),0,access=mmap.ACCESS_READ) as raw,memoryview(raw)[offset:] as v:
        yield GLB(doc,v)


def tracks(gl,name):
    clips=[a for a in gl.d.get("animations",[]) if a.get("name")==name]
    require(len(clips)==1,f"动作不存在或重名 {name}")
    clip=clips[0]
    channels={}
    times={}
    for c in clip["channels"]:
        s=clip["samplers"][c["sampler"]]
        prop=c["target"]["path"]
        i=c["target"]["node"]
        interp=s.get("interpolation","LINEAR")
        require(interp in ("STEP","LINEAR","CUBICSPLINE"),"不支持的插值方式")
        if s["input"] not in times:
            ts=unpack(gl,s["input"]).ravel().astype(float)
            require(len(ts)>0 and (np.diff(ts)>0).all(),"动作时间轴非递增")
            times[s["input"]]=ts
        t=times[s["input"]]
        v=unpack(gl,s["output"]).reshape(len(t),-1).astype(float)
        channels[i,prop]=(t,v,interp)
    require(len(channels)==len(clip["channels"]) and channels,"动画轨道重复或缺失")
    return channels


def sample_times(channels,requested):
    duration=max(float(c[0][-1]) for c in channels.values())
    if requested is not None:
        require(isinstance(requested,list) and requested and all(0<=t<=duration+1e-6 for t in requested),
                "指定秒数不在动画内",duration=duration)
        return sorted(set(requested))
    # One maximum excursion for each type of track, plus ends and the midpoint.
    peaks={}
    for (i,prop),(ts,values,interp) in channels.items():
        if interp=="CUBICSPLINE":
            values=np.split(values,3,axis=1)[1]
        dist=(1-np.abs(values@values[0]) if prop=="rotation" else np.linalg.norm(values-values[0],axis=1))
        k=int(dist.argmax())
        peaks[prop]=max(peaks.get(prop,(-1,0)),(float(dist[k]),float(ts[k])))
    return sorted({0.,duration*.5,duration}|{t for d,t in peaks.values() if d>1.e-6})


def dual_points(xyz, joints, weights, palette):
    """Blend rigid transforms in the same quaternion hemisphere as the first influence."""
    used, inverse = np.unique(joints.ravel(), return_inverse=True)
    mats = palette[used]
    r = mats[:, :3, :3]
    require(np.allclose(r.transpose(0, 2, 1) @ r, np.eye(3), atol=2e-5)
            and np.all(np.linalg.det(r) > 0), "双四元数检查不支持缩放或镜像骨骼")
    q = Rotation.from_matrix(r).as_quat()
    t = mats[:, :3, 3]
    d = .5*np.column_stack((q[:, 3:]*t+np.cross(t, q[:, :3]), -(q[:, :3]*t).sum(1)))
    rows = inverse.reshape(joints.shape)
    signs = (q[rows]*q[rows[:, :1]]).sum(2) < 0
    blend = np.einsum("ij,ijk->ik", np.where(signs, -weights, weights), np.hstack((q, d))[rows])
    scale = np.linalg.norm(blend[:, :4], axis=1, keepdims=True)
    require((scale > 1e-8).all(), "权重混合得到无效旋转")
    real, dual = np.split(blend/scale, 2, axis=1)
    shift = real[:, 3:]*dual[:, :3]-dual[:, 3:]*real[:, :3]+np.cross(real[:, :3], dual[:, :3])
    return Rotation.from_quat(real).apply(xyz)+2*shift


def sample_scene(gl,parts,channels,t,*,skinning="linear"):
    doc=gl.d
    nodes=doc["nodes"]
    parents={kid:i for i,node in enumerate(nodes) for kid in node.get("children",[])}
    meshes={doc["meshes"][node["mesh"]]["name"]:i for i,node in enumerate(nodes) if "mesh" in node}
    matrix,value=transforms_at(nodes,channels,t,parents)
    result={}
    palettes={}
    for k,p in parts.items():
        external=(p.origin or {}).get("_runtime")
        i=meshes[p.origin["mesh"] if external else k]
        node=nodes[i]
        mesh=doc["meshes"][node["mesh"]]
        prim=mesh["primitives"][0]
        ids=p.source_ids if external else slice(None)
        if not external and p.corners is not None:
            control=doc["scenes"][0]["extras"]["form3d"]["controls"][k]
            points=unpack(gl,control["verticesAccessor"]).ravel()
            kept,ids=np.unique(points,return_index=True)
            require(np.array_equal(kept,np.arange(len(p.v))),"面角映射缺少源顶点","mapping")
        xyz=world(p.v)*.001
        targets=prim.get("targets",[])
        weights=value(i,"weights",mesh.get("weights",[0]*len(targets)))
        require(len(targets)==len(weights),"形变权重维度不一致")
        for j,(w,target) in enumerate(zip(weights,targets)):
            if w and "POSITION" in target:
                if external and p.morphs is not None:
                    # Direct .f3d clip review may still be backed by the unedited source binary.
                    xyz+=w*(world(p.morphs[j])*.001).astype('f')
                else:
                    xyz+=w*unpack(gl,target["POSITION"])[ids]
        if "skin" in node:
            j=node["skin"]
            skin=doc["skins"][j]
            if j not in palettes:
                m=np.array([matrix(ix) for ix in skin["joints"]])
                if "inverseBindMatrices" in skin:
                    m=m@unpack(gl,skin["inverseBindMatrices"]).reshape(-1,4,4).transpose(0,2,1)
                palettes[j]=m
            at=prim["attributes"]
            require("JOINTS_1" not in at,"多于四权重的网格需要额外的蒙皮通道")
            if external and p.skin is not None:
                joints=p.skin[:, :4].astype(int)
                influence=p.skin[:, 4:].astype(float)
            else:
                joints=unpack(gl,at["JOINTS_0"])[ids]
                influence=unpack(gl,at["WEIGHTS_0"])[ids].astype(float)
            total=influence.sum(1,keepdims=True)
            require((total>0).all(),"存在无权重的顶点")
            if skinning=="dual":
                xyz=dual_points(xyz,joints,influence/total,palettes[j])
            else:
                require(skinning=="linear","未知蒙皮方式")
                xyz=skin_points(xyz,np.c_[joints,influence/total],palettes[j])
        else:
            mat=matrix(i)
            xyz=xyz@mat[:3,:3].T+mat[:3,3]
        result[k]=replace(p,v=millimeters(xyz),shading=None)
    return result


def review(parts,design,renderer,clips):
    from ..pose_metrics import contacts, face_gaps, seams, shape, visibility
    require(isinstance(clips,list) and clips,"clips 需要动作列表")
    report={}
    with runtime(parts,design) as gl:
        for spec in clips:
            if isinstance(spec,str):
                spec=dict(name=spec)
            fields(spec,"name times views timing")
            name=spec["name"]
            require(name not in report,"重复动作名")
            channels=tracks(gl,name)
            if "timing" in spec:
                from .timing import measure
                timing=measure(gl,channels,spec["timing"])
            frames=[]
            for t in sample_times(channels,spec.get("times")):
                scene=sample_scene(gl,parts,channels,t)
                row=dict(seconds=t,shape=shape(scene,parts),contacts=contacts(scene,design,renderer),seams=seams(scene,design))
                row["visibility"]=visibility(scene,design,renderer,spec.get("views",["front","side","back","left","three"]))
                row["face"]=face_gaps(scene)
                issues=sum(s["collapsed"]+s["degenerate"]+s.get("pinched",0)+s.get("self_intersections",0)
                           for s in row["shape"].values())
                row["issues"]=issues+sum(r["state"] in ("fail","review","not_run") or bool(r.get("weight_mismatches"))
                                            for k in ("contacts","seams","visibility") for r in row[k].values())
                frames.append(row)
            report[name]=dict(frames=frames,scope="embedded_tracks_without_runtime_physics",
                first_issue=next((r["seconds"] for r in frames if r["issues"]),None),
                worst=max(frames,key=lambda r:r["issues"])["seconds"] if any(r["issues"] for r in frames) else None)
            if "timing" in spec:
                report[name]["timing"]=timing
    return report


def assemble(gl,parts,base,design,rev):
    """Patch only the selected bind-space attributes in the original scene."""
    from copy import deepcopy

    from ..delivery_manifest import manifest
    from ..glb import Binary
    from ..topology import same_topology
    from ..uv import tangents
    require(not any(design.get(k) for k in ("bones","motions","drivers","poses","targets","materials")),
            "原角色保留模式沿用源绑定与材质，不能覆盖原动画或贴图")
    doc=deepcopy(gl.d)
    indices={m["name"]:i for i,m in enumerate(doc["meshes"])}
    buf=Binary(doc,gl.bin)
    by_mesh={}
    for n,p in parts.items():
        require(n in base and same_topology(base[n],p) and p.origin["mesh"] in indices
                and np.array_equal(p.source_ids,base[n].source_ids),"已登记角色回写需要原拓扑及顶点映射","mapping")
        require(np.array_equal(p.art,base[n].art) and p.style==base[n].style,
                "保留绑定时不能替换原贴图或样式")
        by_mesh.setdefault(p.origin["mesh"],[]).append(p)
    records={}
    area_rules={}
    for mesh,items in by_mesh.items():
        prim=doc["meshes"][indices[mesh]]["primitives"][0]
        at=prim["attributes"]
        arrays={k:unpack(gl,at[k]) for k in ("POSITION","NORMAL","TANGENT") if k in at}
        if any(p.skin is not None for p in items):
            nodes=[o for o in doc["nodes"] if o.get("mesh")==indices[mesh]]
            require(len(nodes)==1 and "skin" in nodes[0] and "JOINTS_1" not in at
                    and doc["accessors"][at["WEIGHTS_0"]]["componentType"]==5126,
                    "保留播放版仅支持原有四影响浮点蒙皮")
            joint_count=len(doc["skins"][nodes[0]["skin"]]["joints"])
            arrays["JOINTS_0"]=unpack(gl,at["JOINTS_0"]).astype(np.uint16)
            arrays["WEIGHTS_0"]=unpack(gl,at["WEIGHTS_0"])
        source_faces=unpack(gl,prim["indices"]).reshape(-1,3)
        assigned=np.zeros(len(arrays["POSITION"]),bool)
        morphs={}
        for p in items:
            ids=p.source_ids
            require(not assigned[ids].any(),"同一角色顶点被重复登记")
            assigned[ids]=True
            mask=np.isin(source_faces,ids).all(1)
            require(np.array_equal(source_faces[mask],ids[p.f]),"源面片与对应分区不一致","mapping",part=p.name)
            records[p.name]=dict(mesh=mesh,triangles=len(p.f))
            if p.skin is not None:
                require(p.skin[:, :4].max()<joint_count, "权重引用了原骨架之外的骨骼", "mapping")
                arrays["JOINTS_0"][ids]=p.skin[:, :4]
                arrays["WEIGHTS_0"][ids]=p.skin[:, 4:]
            if "_area" in p.origin:
                rule=p.origin["_area"]
                merged=area_rules.setdefault(mesh,dict(part=mesh,count=len(assigned),
                    limit_mm=rule["limit_mm"],triangles=[]))
                merged["limit_mm"]=min(merged["limit_mm"],rule["limit_mm"])
                merged["triangles"].extend(np.flatnonzero(mask)[rule["triangles"]].tolist())
            if p.morphs is not None:
                require(p.morphs.shape==(len(prim.get("targets",[])),len(ids),3),"表情映射已变化","mapping")
                for i,delta in enumerate(p.morphs):
                    original=prim["targets"][i]["POSITION"]
                    if i not in morphs:
                        morphs[i]=unpack(gl,original)
                    morphs[i][ids]=world(delta)*.001
            if not mask.all():
                records[p.name]["facesAccessor"]=buf.array(np.flatnonzero(mask),"SCALAR","<u4")
            same_shading=np.array_equal(p.shading,base[p.name].shading)
            if np.array_equal(p.v,base[p.name].v) and same_shading:
                continue
            arrays["POSITION"][ids]=world(p.v)*.001
            if same_shading:
                # Translation of disconnected pieces preserves every edge vector.
                # Keep the original custom normals and tangent handedness intact.
                delta=p.v-base[p.name].v
                if all(np.allclose(delta[p.f[:,0]],delta[p.f[:,k]],rtol=0,atol=1.e-9)
                       for k in (1,2)):
                    continue
            if "NORMAL" in arrays:
                normal=p.normals
                if p.shading is not None and same_shading:
                    import igl
                    before=igl.per_vertex_normals(base[p.name].v,p.f)
                    after=igl.per_vertex_normals(p.v,p.f)
                    axis=np.cross(before,after)
                    c=np.cross(axis,normal)
                    normal=normal+c+np.cross(axis,c)/np.maximum(1+(before*after).sum(1)[:,None],1.e-6)
                normal=normal/np.maximum(np.linalg.norm(normal,axis=1,keepdims=True),1.e-12)
                arrays["NORMAL"][ids]=world(normal)
            if "TANGENT" in arrays and p.has_uv:
                tg=tangents(replace(p,shading=normal) if "NORMAL" in arrays else p)
                arrays["TANGENT"][ids]=np.c_[world(tg[:,:3]),tg[:,3]]
        for i,values in morphs.items():
            target=prim["targets"][i]
            if not np.array_equal(values,unpack(gl,target["POSITION"])):
                target["POSITION"]=buf.array(values,"VEC3",bounds=True)
        for k,values in arrays.items():
            if not np.array_equal(values,unpack(gl,at[k])):
                at[k]=buf.array(values,"VEC4" if values.shape[1]==4 else "VEC3",
                                dtype="<u2" if k=="JOINTS_0" else "<f4",bounds=k=="POSITION")
    extra=doc["scenes"][doc.get("scene",0)].setdefault("extras",{})
    if area_rules:
        live=extra.setdefault("form3dLiveFit",dict(version=1,follow=[]))
        live["areas"]=[r for r in live.get("areas",[]) if r["part"] not in area_rules]+list(area_rules.values())
    trace=manifest(buf,parts,parts,design,{},rev)
    trace.update(members=records,source={k:next(iter(parts.values())).origin[k] for k in ("character","version")})
    extra["form3dRevision"]=trace
    if design.get("lighting"):
        extra.setdefault("form3d",{})["lighting"]=design["lighting"]
    return buf


def preserved(db,q,read=False,renderer=None):
    from ..glb import decode
    rev=q.get("rev",db.head)
    parts,design=db.scene(rev),db.design(rev)
    require(not q.get("lod") and "atlas" not in q,"原播放版不重排 UV 或更改拓扑，请在角色母版设置精度")
    with runtime(parts) as original:
        if not read and "out" in q and original.d.get("animations"):
            from ..review import require_project
            require_project(db,rev)
        buf=assemble(original,parts,db.scene(0),design,rev)
        raw=Path(q["path"]).read_bytes() if read else buf.build()
        gl=decode(raw)
        # Validate the complete source prefix, including sparse morphs, weights,
        # animation tracks and images. The only new arrays are appended after it.
        require(gl.d==dict(buf.doc,buffers=gl.d["buffers"]) and len(gl.bin)>=len(buf.blob) and
                len(gl.bin)-len(buf.blob)<4 and gl.bin[:len(buf.blob)]==buf.blob,
                "原始角色、绑定或动作回读发生变化","roundtrip")
        doc=gl.d
        verify=dict(state="verified",scope="original_scene",meshes=len(doc["meshes"]),
                    images=len(doc.get("images",[])),animations=[a.get("name") for a in doc.get("animations",[])],
                    joints=[len(s["joints"]) for s in doc.get("skins",[])],
                    targets=sum(len(p.get("targets",[])) for m in doc["meshes"] for p in m["primitives"]))
        from ..delivery_review import assess_appearance, compare_views, finalize
        drawn=parts
        if q.get("cameras") or q.get("appearance"):
            meshes={m["name"]:m["primitives"][0] for m in doc["meshes"]}
            drawn={n:replace(p,v=millimeters(unpack(gl,meshes[p.origin["mesh"]]["attributes"]["POSITION"])[p.source_ids]))
                   for n,p in parts.items()}
            if q.get("cameras"):
                verify["projections"]=dict(rest=compare_views(renderer,q["cameras"],parts,drawn,design,design.get("roles",{}),{}))
        assess_appearance(verify, doc, q, renderer, parts, drawn, design, raw, path=q["path"] if read else None)
        result=dict(rev=rev,verification=verify,bytes=len(raw),parts=len(parts))
        return finalize(result, None if read else q.get("out"), raw)
