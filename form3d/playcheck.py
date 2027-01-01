"""Read actual GLB buffers and evaluate animated geometry at authored keyframes."""
from pathlib import Path
from dataclasses import replace
import mmap

import numpy as np
from scipy.spatial.transform import Rotation

from .validation import require
from .glb_space import millimeters, world
from .delivery_review import assess_appearance, compare_views, finalize
from .performance import controls,deltas,drivers,pose_scene,skeleton,skin_points
from .glb_accessors import unpack


def same(a,b,label,eps=1e-6):
    x,y=np.asarray(a),np.asarray(b)
    require(x.shape==y.shape and np.allclose(x,y,atol=eps,rtol=2e-7),f"回读不匹配 {label}","roundtrip")


def playback(gl,parts,source,design,mapping,compare=None):
    doc=gl.d
    nodes=doc["nodes"]
    bones=skeleton(source)
    indexed={b["name"]:i for i,b in enumerate(bones)}
    require([a["name"] for a in doc.get("animations",[])]==list(design.get("motions",{})),"动画缺失","roundtrip")
    roots=set(doc["scenes"][0]["nodes"])
    if bones:
        skin=doc["skins"][0]
        require(skin["joints"]==list(range(len(bones))),"蒙皮关节变化","roundtrip")
        inverse=unpack(gl,skin["inverseBindMatrices"]).reshape(-1,4,4).transpose(0,2,1)
        for i,b in enumerate(bones):
            parent=b.get("parent")
            require(nodes[i]["name"]==b["name"] and i in (nodes[indexed[parent]]["children"] if parent else roots),
                    "骨骼层级不符","roundtrip")
            rest=world(b["head_mm"])*.001
            local=rest-world(bones[indexed[parent]]["head_mm"])*.001 if parent else rest
            same(nodes[i]["translation"],local,b["name"])
            mat=np.eye(4)
            mat[:3,3]=-rest
            same(inverse[i],mat,"inverse "+b["name"])
    errors={}
    for anim in doc.get("animations",[]):
        keys=design["motions"][anim["name"]]["keys"]
        channels={}
        for row in anim["channels"]:
            target=row["target"]
            key=target["node"],target["path"]
            sampler=anim["samplers"][row["sampler"]]
            require(key not in channels and sampler.get("interpolation","LINEAR")=="LINEAR","动作通道重复或插值变化")
            same(unpack(gl,sampler["input"]).ravel(),[t for t,k in keys],"时间轴")
            channels[key]=unpack(gl,sampler["output"]).reshape(len(keys),-1)
        peak=0.
        for frame,(t,pose_name) in enumerate(keys):
            pose=design["poses"][pose_name]
            target=pose_scene(source,design,pose)
            weight=controls(design,pose)
            matrices=[]
            for i,b in enumerate(bones):
                def value(k,default):
                    return channels[i,k][frame] if (i,k) in channels else default
                local=np.eye(4)
                q=value("rotation",[0,0,0,1])
                rot=Rotation.from_euler("xyz",pose.get("rotate",{}).get(b["name"],[0]*3),degrees=True).as_quat()
                local[:3,:3]=Rotation.from_quat(q).as_matrix()
                same(local[:3,:3],Rotation.from_quat(np.r_[world(rot[:3]),rot[3]]).as_matrix(),"旋转")
                local[:3,3]=value("translation",nodes[i]["translation"])
                same(local[:3,3],np.array(nodes[i]["translation"])+world(pose.get("translate",{}).get(b["name"],[0]*3))*.001,"平移")
                parent=b.get("parent")
                matrices.append(matrices[indexed[parent]]@local if parent else local)
            if bones:
                palette=np.asarray(matrices)@inverse
            drawn={}
            for i,node in enumerate(nodes):
                if "mesh" not in node:
                    continue
                n=node["name"]
                mesh=doc["meshes"][node["mesh"]]
                prim=mesh["primitives"][0]
                at=prim["attributes"]
                points=unpack(gl,at["POSITION"]).astype(float)
                names=mesh.get("extras",{}).get("targetNames",[])
                if names:
                    amounts=channels[i,"weights"][frame] if (i,"weights") in channels else mesh["weights"]
                    same(amounts,[weight.get(k,0) for k in names],"形变权重")
                    for w,delta in zip(amounts,prim["targets"]):
                        if w:
                            points+=w*unpack(gl,delta["POSITION"])
                if "skin" in node:
                    skin=np.c_[unpack(gl,at["JOINTS_0"]),unpack(gl,at["WEIGHTS_0"])]
                    points=skin_points(points,skin,palette)
                goal=world(target[n].v[mapping.get(n,slice(None))])
                peak=max(peak,float(np.linalg.norm(goal-points*1000,axis=1).max()))
                if compare:
                    drawn[n]=replace(parts[n],v=millimeters(points))
            if compare:
                compare(anim["name"]+"/"+str(frame),target,drawn)
        require(peak<.01,"播放形变与母版不一致","roundtrip",clip=anim["name"],peak_mm=peak)
        errors[anim["name"]]=dict(frames=len(keys),peak_mm=peak,channels=len(channels))
    return errors


def verify(gl,parts,source,design,mapping,rev,renderer=None,cameras=None):
    from .delivery_material import material, vertex_tint
    from .delivery_manifest import role_ranges
    from .glb import Binary
    from .uv import tangents
    doc=gl.d
    extra=doc["scenes"][0]["extras"]
    meta=extra["form3d"]
    require(meta.get("lighting",{})==design.get("lighting",{}),"灯光预设不符","roundtrip")
    require(meta["revision"]==rev and meta["bones"]==design.get("bones",{}) and
            meta["expressions"]==design.get("expressions",{}),"工程修订或控制关系不符","stale")
    require(extra.get("form3dMotion")== (drivers(design) if design.get("drivers") else None),"物理驱动对应不符")
    roles=role_ranges(parts,source,design,mapping)
    require(meta["roles"]==roles,"角色区域发生变化","roundtrip")
    meshes=doc["meshes"]
    require([m["name"] for m in meshes]==list(parts),"网格缺失或顺序变化","roundtrip")
    scratch=Binary({})
    cache={}
    report={}
    drawn={}
    for i,mesh in enumerate(meshes):
        n=mesh["name"]
        p=parts[n]
        root=next((j for j,node in enumerate(doc["nodes"]) if node.get("mesh")==i),None)
        require(root in doc["scenes"][0]["nodes"] and doc["nodes"][root]["name"]==n,"网格节点缺失")
        prim=mesh["primitives"][0]
        expected_mat=material(scratch,p,design,cache)
        require(doc["materials"][prim["material"]]==expected_mat,"材质通道发生变化","roundtrip",part=n)
        at=prim["attributes"]
        def check(key,values):
            require(key in at,"缺少 "+key,"roundtrip",part=n)
            same(unpack(gl,at[key]),values,n+" "+key)
        check("POSITION",world(p.v)*.001)
        if cameras:
            drawn[n]=replace(p,v=millimeters(unpack(gl,at["POSITION"])))
        check("NORMAL",world(p.normals))
        if n in mapping:
            same(unpack(gl,meta["controls"][n]["verticesAccessor"]).ravel(),mapping[n],"源顶点")
        if source[n].source_ids is not None:
            same(unpack(gl,meta["controls"][n]["originalAccessor"]).ravel(),p.source_ids,"母版顶点")
        tint=vertex_tint(p,source,mapping)
        if tint is not None:
            check("COLOR_0",tint)
        if p.has_uv:
            check("TEXCOORD_0",p.art[:,:2])
            if "normalTexture" in expected_mat:
                tan=tangents(p)
                check("TANGENT",np.c_[world(tan[:,:3]),tan[:,3]])
        if p.skin is not None:
            require(doc["nodes"][root].get("skin")==0,"网格缺少骨架")
            check("JOINTS_0",p.skin[:,:4])
            check("WEIGHTS_0",p.skin[:,4:])
        require(np.array_equal(unpack(gl,prim["indices"]).ravel(),p.f.ravel()),"面索引变化","roundtrip")
        names=[]
        for k,delta in deltas(source[n],design):
            target=prim["targets"][len(names)]
            same(unpack(gl,target["POSITION"]),world(delta[mapping.get(n,slice(None))])*.001,k,1.e-8)
            names.append(k)
        require(names==mesh.get("extras",{}).get("targetNames",[]) and len(names)==len(prim.get("targets",[])),
                "形变目标缺失","roundtrip")
        report[n]=dict(triangles=len(p.f),vertices=len(p.v),targets=names,channels=list(at))
    require(doc.get("textures")==scratch.doc.get("textures") and
            len(doc.get("images",[]))==len(scratch.doc.get("images",[])),"贴图索引不一致")
    for img,expected in zip(doc.get("images",[]),scratch.doc.get("images",[])):
        def image_bytes(d,data,info):
            view=d["bufferViews"][info["bufferView"]]
            start=view.get("byteOffset",0)
            return memoryview(data)[start:start+view["byteLength"]]
        require(img["mimeType"]==expected["mimeType"] and image_bytes(doc,gl.bin,img)==image_bytes(scratch.doc,scratch.blob,expected),
                "嵌入贴图不匹配","roundtrip")
    projections={}
    if cameras:
        from .camera import Camera
        cameras=[c if isinstance(c,str) else Camera(c,source).as_dict() for c in cameras]
    def compare(label,base,actual):
        projections[label]=compare_views(renderer,cameras,base,actual,design,roles,mapping)
    if cameras:
        compare("rest",source,drawn)
    animations=playback(gl,parts,source,design,mapping,compare if cameras else None)
    return dict(state="verified",meshes=report,images=len(doc.get("images",[])),
                animations=animations,projections=projections,
                physics="studio_only" if design.get("drivers") else "not_applicable")


def readback(db,q,renderer=None):
    from .glb import decode
    from .delivery_mesh import prepare
    rev=q.get("rev",db.head)
    source,design=db.scene(rev),db.design(rev)
    if any((p.origin or {}).get("_runtime") for p in source.values()):
        from .studio.playback import preserved
        return preserved(db,q,read=True,renderer=renderer)
    with Path(q["path"]).open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as raw:
        gl=decode(raw)
        try:
            trace=gl.d["scenes"][0]["extras"]["form3d"]
            require(trace.get("revision")==rev, "工程修订不符，草稿无法绑定工程", "stale")
            recipe=trace.get("recipe")
            designer=trace.get("designer",{})
            if recipe is None:
                require(gl.d.get("asset",{}).get("generator")=="Form3D", "缺少导出配方", "mapping")
                recipe=dict(lod={},atlas=None)
                if gl.d.get("animations") and not design.get("motions"):
                    designer=dict(animation=True)
                if "VRMC_vrm" in gl.d.get("extensions",{}):
                    from .designer_vrm import PERMISSIONS, MTOON, VRM
                    meta=gl.d["extensions"][VRM]["meta"]
                    keys=("name","authors","version","allowRedistribution",*PERMISSIONS)
                    designer=dict(vrm=dict({k:meta[k] for k in keys if k in meta},
                                           mtoon=MTOON in gl.d.get("extensionsUsed",[])))
            if designer.get("animation"):
                from .designer_motion import animated
                design=animated(design,(db.version(rev)[1].get("designer") or {}).get("recipe",{}))
                if q.get("cameras"):
                    from .review import require_project
                    require_project(db,rev)
            parts,mapping,_=prepare(source,design,**recipe)
            checked=gl
            if designer.get("vrm") is not None:
                from .designer_vrm import avatar
                from .rig import model
                # VRM bakes the skeleton and vertex buffers into a T-pose. Verify the
                # authored rig and the resulting conversion, each in its own space.
                parent=model(parts,design,source=source,mapping=mapping,rev=rev,
                             recipe=trace.get("recipe"),designer=trace.get("designer"))
                expected=decode(avatar(parent,source,design,designer["vrm"]))
                require(gl.d==expected.d and gl.bin==expected.bin, "VRM 与工程导出不一致", "roundtrip")
                checked=decode(parent)
            report=verify(checked,parts,source,design,mapping,rev,renderer,q.get("cameras"))
            if checked is not gl:
                report["scope"]="vrm"
            assess_appearance(report, checked.d, q, renderer, source, parts, design, raw, path=q["path"])
            return finalize(dict(rev=rev, verification=report))
        finally:
            gl.bin.release()


def trace(db,q,parts,design,rev):
    """A collapsed triangle can have three valid source vertices but no original face."""
    from .glb import decode
    from .character_regions import identify
    from .file_info import stamp
    path=Path(q["path"])
    current=stamp(path)
    if not any(r["current"] and r["file"]==current for r in db.releases(rev)):
        readback(db,q)
    gl=decode(path.read_bytes())
    doc=gl.d
    extra=doc["scenes"][doc.get("scene",0)]["extras"]
    trace=extra.get("form3dRevision",extra.get("form3d"))
    mesh=q["part"]
    i=q["triangle"]
    prim=next((m["primitives"][0] for m in doc["meshes"] if m["name"]==mesh),None)
    require(prim is not None and trace["revision"]==rev,"未找到指定的播放网格或修订","mapping")
    faces=unpack(gl,prim["indices"]).reshape(-1,3)
    require(type(i) is int and 0<=i<len(faces),"播放三角面越界")
    out=faces[i]
    n=mesh
    if "members" in trace:
        n=None
        for name,member in trace["members"].items():
            if member["mesh"]!=mesh:
                continue
            if "facesAccessor" in member:
                valid=unpack(gl,member["facesAccessor"]).ravel()
                j=int(np.searchsorted(valid,i))
                if j==len(valid) or valid[j]!=i:
                    continue
            else:
                j=i
            n=name
            break
        require(n is not None,"这个三角面未包含在当前工程导入的区域","mapping")
        verts=parts[n].f[j]
        roles=identify(design,n,j)
    else:
        link=trace["controls"][n]
        verts=out if "verticesAccessor" not in link else unpack(gl,link["verticesAccessor"]).ravel()[out]
        f=parts[n].f
        hits=np.flatnonzero(np.logical_or.reduce([(f==np.roll(verts,k)).all(1) for k in range(3)]))
        j=int(hits[0]) if len(hits)==1 else None
        roles=identify(trace,n,i)
    p=parts[n]
    original=verts if p.source_ids is None else p.source_ids[verts]
    from .character_regions import nearby_controls
    result=dict(mesh=mesh,output_triangle=i,output_vertices=out.tolist(),part=n,vertices=verts.tolist(),
                source_vertices=original.tolist(),triangle=j,roles=roles,origin=p.summary()["origin"],
                **nearby_controls(p,verts))
    if "JOINTS_0" in prim["attributes"]:
        joints=unpack(gl,prim["attributes"]["JOINTS_0"])[out]
        weights=unpack(gl,prim["attributes"]["WEIGHTS_0"])[out]
        result["joints"]=np.unique(joints[weights>0]).astype(int).tolist()
    return result
