"""Joined-lock inspection, rigid ornaments and anchored comparison revisions."""
from dataclasses import replace
from pathlib import Path

import igl
import numpy as np

from ..editing import check_update
from ..validation import fields, positive, require, vec
from . import drawing, workbench

OPS = {
    "hair_rebuild": "base sources start label checks",
    "hair_connectivity": "rev only intersections base checks",
    "hair_sculpt": "base part camera strokes against from_flow limit_mm checks label",
    "hair_mount": "base accessory hair vertices gap_mm limit_mm max_error_mm",
    "hair_compare": "rev baseline only focus accessories hosts layers references view title out three",
}


def inspect(part,intersections=False):
    """Count edge-connected face islands, never coordinate proximity."""
    f = part.f
    def islands(faces):
        return int(igl.facet_components(faces)[0]) if len(faces) else 0
    edges = np.vstack([f[:,[i,(i+1)%3]] for i in range(3)])
    pairs = np.sort(edges,axis=1)
    _,idx,count = np.unique(pairs[:,0]*len(part.v)+pairs[:,1], return_inverse=True,return_counts=True)
    signs = np.bincount(idx.ravel(),np.where(edges[:,0]<edges[:,1],1,-1))
    result = dict(part=part.name, islands=islands(f), open_edges=int((count==1).sum()),
                  nonmanifold_edges=int((count>2).sum()), flipped_edges=int(((count==2)&(signs!=0)).sum()))
    meta = part.origin or {}
    result["construction"] = drawing.construction(part)
    tail = workbench.unpack(part,"terminal","u1")
    if meta.get("tips")==1:
        flow = workbench.flow(part)
        if flow is not None:
            tail = (flow>.85)*2
    elif tail is None and "split" in meta:
        flow = workbench.flow(part)
        if flow is not None:
            tail = (flow>meta["split"]+1e-6)*2
    if tail is not None:
        # Exclude the one row spanning the cut, shared by adjoining blades.
        after = tail[f]
        result.update(shaft_islands=islands(f[(after==0).all(1)]), tip_islands=islands(f[(after==2).all(1)]),
                      expected_tips=meta.get("tips"))
    if "reoriented" in meta:
        result["reoriented_triangles"] = meta["reoriented"]
    result["closed_single"] = (result["islands"]==1 and
                               not any(result[k] for k in ("open_edges","nonmanifold_edges","flipped_edges")))
    if "surface" in meta:
        result["surface"] = meta["surface"]
    for key in ("volume", "edge_fit", "layers"):
        if key in meta:
            result[key] = meta[key]
    if meta.get("kind") == "hair_ribbon":
        result.update(owner=meta["owner"], layer=meta["layer"], strips=meta["strips"])
    if intersections:
        from igl.copyleft.cgal import remesh_self_intersections
        hits = remesh_self_intersections(part.v,part.f,True,False)[2]
        result.update(self_intersections=len(hits),examples=hits[:5].tolist())
    return result


def anchor(db,rev):
    while rev is not None:
        parent,info = db.version(rev)
        if "rebuild_from" in info:
            return info["rebuild_from"]
        rev = info["source"] if info["op"]=="restore" else parent
    return None


def rebuild(db,q):
    from ..sources import build
    base = q["base"]
    before = db.scene(base)
    require(type(q.get("start",False)) is bool,"start 需为布尔值")
    baseline = None if q.get("start") else anchor(db,base)
    if baseline is None:
        baseline = base
    rows = q["sources"]
    from .wall import SOURCES
    require(isinstance(rows,list) and rows and all(row["kind"] in ("hair_web","lock_bank","hairdeck",*SOURCES) for row in rows),
            "重建需要 hair_web、hair_wall、hair_sweep、hair_arch、hairdeck 或 lock_bank")
    decks = [row["id"] for row in rows if row["kind"] == "hairdeck"]
    require(len(decks) == len(set(decks)), "同组发片应在同一来源中求解")
    parts = build(rows, supports=before)
    def members(scene, deck):
        return {k for k, p in scene.items() if (p.origin or {}).get("kind") == "hairdeck"
                and p.origin.get("deck") == deck}
    for deck in decks:
        require(members(parts, deck) == members(before, deck),
                "请提交同组全部原生发片，保持名称与原版一致", deck=deck)
    def owner(p):
        o = p.origin or {}
        return o.get("owner") if o.get("kind") == "hair_ribbon" else None

    # An optional layer can appear or vanish in this revision only. Never
    # appropriate a similarly named object or overwrite an independent lock.
    roots = {n for n, p in parts.items() if owner(p) is None}
    previous = {n for n, p in before.items() if owner(p) in roots}
    retired = previous - parts.keys()
    for name in sorted(parts.keys() | retired):
        parent = owner(parts[name]) if name in parts else owner(before[name])
        if name not in before:
            require(parent in roots, f"{name} 没有同名原束，请核对工程和重建范围")
            continue
        old = before[name]
        require(owner(old) == parent, f"{name} 与已有部件或其他发束的发片重名")
        old_kind = (old.origin or {}).get("kind")
        if old_kind == "hairdeck":
            require(old.texture is None, f"{name} 带有单独贴图，不能直接替换")
            require(name in parts and parts[name].origin.get("kind") == "hairdeck",
                    f"{name} 需要同组原生发片，不能改用其他截面")
        procedural = old_kind in SOURCES or old_kind == "hairdeck" or parent is not None
        require(not old.locked and old.guide is None and old.source_ids is None
                and all(getattr(old,k) is None for k in ("skin","morphs","corners","style"))
                and (procedural or (old.art is None and old.texture is None)),
                f"{name} 已锁定或带控制线、绑定、材质或源映射，不能直接替换")
    reads = {row["support"]["part"] for row in rows if "support" in row}
    info = dict(op="hair_rebuild",label=q.get("label",""),rebuild_from=baseline,reads=sorted(reads))
    if decks:
        from .native import audit
        native = audit(parts)
        require(not native["failed"], "原生发片未通过头皮、几何或投影检查", "constraint",
                failed=native["failed"], parts=native["parts"])
        info["hairdeck"] = native
    scene = {n: p for n, p in before.items() if n not in retired}
    scene.update(parts)
    if previous or roots != parts.keys():
        from ..character import infer

        design = db.design(base)
        roles = design.setdefault("roles", {})
        old_roles = infer({k: before[k] for k in previous | roots}).get("roles", {})
        new_roles = infer(parts).get("roles", {})
        for name in retired:
            if name in roles and roles[name] == old_roles.get(name):
                del roles[name]
        for name in parts.keys() - roots - previous:
            require(name not in roles, f"发片 {name} 与已有区域重名")
            role = new_roles[name]
            if role.get("parent") not in roles:
                role.pop("parent", None)
            roles[name] = role
        info["design"] = design
    details = {n:dict(before=drawing.construction(before[n]), after=drawing.construction(parts[n]))
               for n in sorted(roots)}
    checks = {}
    if "checks" in q:
        checks = drawing.review(scene,q["checks"],before,True)
        info.update(checks=q["checks"], reads=sorted(reads | (drawing.reads(q["checks"], scene) - parts.keys())))
    return dict(db.save(base,scene,info),baseline=baseline,construction=details,checks=checks,
                **({"hairdeck": native} if decks else {}))


def mount(db,q):
    base = q["base"]
    scene = db.scene(base)
    item,hair = scene[q["accessory"]],scene[q["hair"]]
    require(item is not hair and not item.locked and item.guide is None and item.skin is None,
            "发饰应为独立、未锁定的刚性网格")
    ids = q["vertices"]
    require(isinstance(ids,list) and len(set(ids))==len(ids)>=3
            and all(type(i) is int and 0<=i<len(item.v) for i in ids),"请指定发饰背面至少三个不同的顶点")
    gap = q.get("gap_mm",.2)
    require(type(gap) in (float,int) and np.isfinite(gap) and gap>=0,"gap_mm 应为非负数")
    source = item.v[ids]
    origin = source.mean(0)
    centered = source-origin
    require(np.linalg.matrix_rank(centered)>=2,"发饰接触点不能共线")
    a,b,c = hair.v[hair.f].transpose(1,0,2)
    normals = np.cross(b-a,c-a)
    length = np.linalg.norm(normals,axis=1)
    def targets(points):
        _,faces,p = igl.point_mesh_squared_distance(points,hair.v,hair.f)
        faces = faces.ravel()
        require((length[faces]>1e-9).all(),"目标发面退化")
        return p+gap*normals[faces]/length[faces,None]
    dest = targets(source)
    u,_,vh = np.linalg.svd(centered.T@(dest-dest.mean(0)))
    rot = u @ np.diag([1,1,np.sign(np.linalg.det(u@vh))]) @ vh
    moved = replace(item,v=(item.v-origin)@rot+dest.mean(0),
                    shading=None if item.shading is None else item.shading@rot)
    delta = check_update(item,moved,positive(q["limit_mm"],"limit_mm"))
    contacts = moved.v[ids]
    residual = float(np.linalg.norm(contacts-targets(contacts),axis=1).max())
    require(residual<=positive(q["max_error_mm"],"max_error_mm"),"刚性贴合残差过大，检查发饰背面锚点或发面朝向",
            "fit",error_mm=residual)
    info = dict(op="hair_mount",reads=[hair.name],request=q)
    return dict(db.save(base,{**scene,item.name:moved},info),error_mm=residual,peak_mm=delta["peak_mm"])


VIEWS = dict(front=0,three=45,side=90,rear_three=135,back=180,left=-90,
             top=dict(yaw_deg=0,elevation_deg=90),high=dict(yaw_deg=0,elevation_deg=55))


def compare(db,q):
    rev = q.get("rev",db.head)
    base = q.get("baseline",anchor(db,rev))
    require(type(base) is int and base!=rev,"请指定重建前的 baseline 或使用 hair_rebuild 建立对比起点")
    scenes = [db.scene(r) for r in (base,rev)]
    all_names = set(scenes[0])|set(scenes[1])
    extras = workbench.names(q.get("accessories",[]),all_names)
    keys = workbench.names(q.get("only",sorted(all_names-set(extras))),all_names)
    require(keys and not set(keys)&set(extras), "请将独立发饰与发束分开列出")
    hosts = q.get("hosts",{})
    require(isinstance(hosts,dict) and hosts.keys()<=set(extras) and all(v in keys for v in hosts.values()),
            "hosts 应从发饰 ID 指向所属发束")
    focus = q.get("focus")
    require(focus is None or focus in keys,"选中发束必须在展示范围内")
    layers = q.get("layers",{})
    require(isinstance(layers,dict) and all(k and isinstance(k,str) for k in layers),"layers 应为分层名称与部件列表")
    for names in layers.values():
        workbench.names(names,keys)
    refs = q.get("references",{})
    fields(refs," ".join(VIEWS))
    images = {}
    for key,spec in refs.items():
        fields(spec,"image center_mm width_mm")
        images[key] = workbench.reference(dict(image=spec["image"]))
        if "width_mm" in spec or "center_mm" in spec:
            images[key].update(width=positive(spec["width_mm"],"width_mm"),center=vec(spec["center_mm"]).tolist())
    view = q.get("view","back")
    require(view in VIEWS,"请选用标准初始视角")
    out = Path(q["out"])
    require(out.suffix.lower()==".html","请使用 .html 扩展名")
    require(not out.exists(),"请另选输出文件名","exists")
    meta = dict(base=base,rev=rev,keys=keys,focus=focus,accessories=extras,views=VIEWS,view=view,
                refs=images,layers=layers,hosts=hosts,
                title=q.get("title","发型重建对照"))
    spread = {}
    for name in keys:
        p = scenes[1].get(name)
        record = p.origin if p and p.origin else {}
        if record.get("kind") != "hair_split" or record["baseline"] != base:
            continue
        source = scenes[0][record["original"]]
        # A display-only rigid translation. Never edit a root, recalculate a tip or save a pose.
        delta = (p.v.mean(0) - source.bounds.mean(0)) * .16
        if record["retained"]:
            delta[:] = 0
        spread[name] = {"source":source.name, "delta":delta.tolist()}
    if spread:
        meta["spread"] = spread
        meta["title"] = q.get("title", "发束拆分对照")
    items = []
    for i,scene in enumerate(scenes):
        for name in keys+extras:
            if name not in scene:
                continue
            part = scene[name]
            if i and part is scenes[0].get(name):
                items.append(dict(name=name,copy=True))
                continue
            if spread and part.corners is not None and part.texture is not None:
                from ..uv import split_corners
                part = split_corners(part)[0]
            data = workbench.arrays(part,False,normals=bool(spread) or part.shading is not None)
            data.pop("flow",None)
            items.append(dict(name=name,side=i,color=part.color,**data))
    workbench.page("pair",items,meta,q)
    return dict(path=str(out.resolve()),baseline=base,rev=rev,locks=len(keys),references=list(refs),
                missing=[[n for n in keys+extras if n not in scene] for scene in scenes])


def run(db,q):
    if q["op"]=="hair_sculpt":
        from .sculpt import edit
        start = anchor(db,q["base"])
        return edit(db,q,q["base"] if start is None else start)
    if q["op"]=="hair_rebuild":
        return rebuild(db,q)
    if q["op"]=="hair_mount":
        return mount(db,q)
    if q["op"]=="hair_compare":
        return compare(db,q)
    rev = q.get("rev",db.head)
    scene = db.scene(rev)
    names = workbench.names(q["only"],scene)
    require(names,"请指定要检查的发束")
    check = q.get("intersections",False)
    require(type(check) is bool,"intersections 需为布尔值")
    result = dict(rev=rev,parts=[inspect(scene[k],check) for k in names])
    before = db.scene(q["base"]) if "base" in q else None
    if before is not None:
        result.update(base=q["base"],before={k:drawing.construction(before[k]) for k in names})
    if "checks" in q:
        result["checks"] = drawing.review(scene,q["checks"],before)
        result["failed"] = [n for n,v in result["checks"].items() if not v["passed"]]
    return result
