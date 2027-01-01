"""Local coverage and surface measurements, separate from artistic approval."""
import numpy as np
from .validation import fields, require, positive, vec
from .trims import plane


def coverage(renderer,parts,cam,full,rule,cache,marks=None):
    """At each annotated row, compare the named cloth with and without the occluder."""
    from .review_samples import selection, sample
    fields(rule,"view_index target cover line_px side band_px tolerance_px")
    target=selection(rule,"target",set(parts))
    cover=selection(rule,"cover",set(parts))
    require(cover and target and not cover&target,"需要不同的前片和后片")
    w,h=cam.size
    line=np.asarray([vec(pt,2) for pt in rule["line_px"]])
    require(len(line)>=2 and (np.diff(line[:,1])>0).all() and (line>=0).all()
            and (line<[w,h]).all(),"标线按画面从上到下给出至少两个像素点")
    side=rule["side"]
    require(side in ("left","right"),"side 指画面上应遮住的一侧 left 或 right")
    band=positive(rule["band_px"],"band_px")
    tol=rule.get("tolerance_px",1)
    require(type(tol) in (int,float) and 0<=tol<band,"边界容差应小于检查带宽")
    # Test the exposed portion with all other occluders in place. A third
    # foreground part must not be counted as an effective cover.
    key=frozenset(target),frozenset(cover)
    if key not in cache:
        exposed=renderer.surface({n:p for n,p in parts.items() if n not in cover},cam).mask(target)
        projected=renderer.surface({n:parts[n] for n in target},cam).labels!=0
        cache[key]=exposed,projected
    exposed,projected=cache[key]
    visible=full.mask(target)
    front=full.mask(cover)
    x,y=line.T
    yy=np.arange(h)
    dx=(np.arange(w)[None,:]-np.interp(yy,y,x)[:,None])*(1 if side=="right" else -1)
    band_area=(yy[:,None]>=y[0]) & (yy[:,None]<=y[-1]) & (abs(dx)<=band)
    hide=band_area & (dx>tol)
    keep=band_area & (dx< -tol)
    leak=hide & visible
    excess=keep & exposed & front
    need=hide & exposed
    want=keep & exposed
    if marks is not None:
        marks[need&front]=[32,211,198,137]
        marks[band_area & (abs(dx)<=.5)]=[255,249,198,220]
        marks[leak]=[252,64,66,255]
        marks[excess]=[255,163,30,255]
    # Locate the transition nearest the mark, rather than the outer silhouette.
    edges=(~front[:,:-1]&front[:,1:]) if side=="right" else (front[:,:-1]&~front[:,1:])
    ey,ex=np.nonzero(edges & band_area[:,1:])
    offset=ex+.5-np.interp(ey,y,x)
    order=np.argsort(abs(offset))
    _,nearest=np.unique(ey[order],return_index=True)
    residual=offset[order[nearest]]
    state="review" if leak.any() or excess.any() or (need & ~front).any() else (
        "insufficient" if not need.any() or not want.any() or not len(residual) else "measured")
    return dict(state=state,target=sorted(target),cover=sorted(cover),side=side,
                assessed_hide_px=int(need.sum()),covered_px=int((need&front).sum()),
                other_blocked_px=int((hide&projected&~exposed).sum()),
                leak_px=int(leak.sum()),leak_at=sample(leak),
                assessed_keep_px=int(want.sum()),kept_px=int((visible&keep).sum()),
                overcovered_px=int(excess.sum()),overcovered_at=sample(excess),
                edge_rows=len(residual),max_edge_offset_px=float(abs(residual).max()) if len(residual) else None,
                edge_rms_px=float(np.mean(residual**2)**.5) if len(residual) else None)


def ring_component(part,seed):
    """Use the nearest surface, joining coincident UV splits for selection only."""
    import igl
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    dist,hit,_=igl.point_mesh_squared_distance(vec(seed)[None,:],part.v,part.f)
    _,mapped=np.unique(part.v.round(4),axis=0,return_inverse=True)
    faces=mapped.reshape(-1)[part.f]
    edges=faces.ravel(),np.roll(faces,-1,axis=1).ravel()
    graph=coo_matrix((np.ones(len(edges[0]),dtype=np.uint8),edges))
    _,group=connected_components(graph,directed=False)
    keep=group[faces[:,0]]==group[faces[hit[0],0]]
    return part.f[keep],float(dist[0]**.5)


def fit_pose(vertices,pose):
    """Estimate the mounting plane and centre only. Never fit or move the measured faces."""
    origin=vertices.mean(0)
    xyz=vertices-origin
    if "normal" not in pose:
        _,_,axes=np.linalg.svd(xyz,full_matrices=False)
        normal=axes[-1]
        if normal[1]>0:
            normal=-normal
        pose["normal"]=normal.tolist()
    if "center_mm" not in pose:
        axes=plane(pose)
        xy=xyz@axes[:2].T
        center,_,rank,_=np.linalg.lstsq(np.c_[2*xy,np.ones(len(xy))],(xy*xy).sum(1),rcond=None)
        require(rank==3,"圆心拟合需要不共线的测点")
        pose["center_mm"]=(origin+center[:2]@axes[:2]).tolist()


def hoop_dimensions(part,rule):
    """Intersect the actual triangular mesh with four half-planes through the mounting axis."""
    fields(rule,"part center_mm normal up seed_mm")
    spec=part.origin or {}
    if spec.get("kind")!="hoop":
        spec={}
    pose=dict(spec,**rule)
    tri=part.f
    distance=None
    if "seed_mm" in rule:
        tri,distance=ring_component(part,rule["seed_mm"])
    estimated=[k for k in ("center_mm","normal") if k not in pose]
    if estimated:
        require(distance is not None,"导入圆环需要指定环身上的 seed_mm 或安装面圆心和法线")
        fit_pose(part.v[np.unique(tri)],pose)
    frame=plane(pose)
    points=(part.v[tri]-vec(pose["center_mm"]))@frame.T
    # A solid plate, an unrelated clasp, or another loop across the aperture
    # invalidates a radial reading. Check whether any triangle spans the axis.
    p,q=points[:,:,:2],np.roll(points[:,:,:2],-1,axis=1)
    det=p[:,:,0]*q[:,:,1]-p[:,:,1]*q[:,:,0]
    require(not (((det>=-1.e-10).all(1)|(det<=1.e-10).all(1)) &
                 (abs(det.sum(1))>1.e-9)).any(),"所选区域遮住环心，请单独选取环身")
    readings={}
    for name,k,d in (("right",0,1),("top",1,1),("left",0,-1),("bottom",1,-1)):
        a=points[:,:,1-k]
        b=np.roll(a,-1,axis=1)
        hits=((a<=0)&(b>0)) | ((a>0)&(b<=0))
        require(hits.any(),"测量平面未穿过环身",part=part.name)
        v=d*points[:,:,k]
        t=-a[hits]/(b[hits]-a[hits])
        radii=(1-t)*v[hits]+t*np.roll(v,-1,axis=1)[hits]
        radii=radii[radii>0]
        require(len(radii)>1,"缺少半圈截面，请检查圆心与方向",part=part.name)
        lo,hi=float(radii.min()),float(radii.max())
        require(hi-lo>1.e-8,"截面没有可测的环丝宽度")
        readings[name]=dict(inner_mm=lo,outer_mm=hi,radius_mm=(lo+hi)/2,wire_mm=hi-lo)
    return dict(part=part.name,sections=readings,faces=len(tri),estimated=estimated,
                center_mm=pose["center_mm"],normal=frame[2].tolist(),seed_distance_mm=distance,
                radius_spread_mm=float(np.ptp([s["radius_mm"] for s in readings.values()])),
                wire_spread_mm=float(np.ptp([s["wire_mm"] for s in readings.values()])))


def surface(part,rule):
    """Rank thin triangles, sharp adjacent faces and divergent authored normals independently."""
    fields(rule,"part bounds_mm min_angle_deg crease_deg")
    min_angle,crease=vec([rule.get("min_angle_deg",5),rule.get("crease_deg",55)],2)
    require(0<=min_angle<=60 and 0<crease<=180,"检查角度范围无效")
    tri=part.f
    pts=part.v[tri]
    if "bounds_mm" in rule:
        lo,hi=[vec(v) for v in rule["bounds_mm"]]
        require((hi>lo).all(),"检查框需为三维起点和终点")
        local=((pts.mean(1)>=lo)&(pts.mean(1)<=hi)).all(axis=1)
    else:
        local=np.ones(len(tri),bool)
    require(local.any(),"框内没有三角面中心",part=part.name)
    sides=pts-np.roll(pts,1,axis=1)
    lengths=np.linalg.norm(sides,axis=2)
    normal=np.cross(sides[:,0],sides[:,1])
    area=np.linalg.norm(normal,axis=1)
    normal/=np.maximum(area,1e-14)[:,None]
    product=np.sort(lengths,axis=1)[:,1:].prod(axis=1)
    smallest=np.degrees(np.arcsin(np.clip(area/np.maximum(product,1e-14),0,1)))
    import igl
    adj=igl.triangle_triangle_adjacency(tri)[0]
    i,k=np.where(adj>np.arange(len(tri))[:,None])
    j=adj[i,k]
    valid=local[i]&local[j]&(area[i]>1e-12)&(area[j]>1e-12)
    i,j=i[valid],j[valid]
    bends=np.degrees(np.arccos(np.clip((normal[i]*normal[j]).sum(1),-1,1)))
    sharp=np.flatnonzero(bends>crease)
    worst=int(np.argmax(bends)) if len(bends) else None
    result=dict(part=part.name,faces=int(local.sum()),degenerate=int((local&(area<1e-12)).sum()),
                thin_triangles=int((local&(smallest<min_angle)).sum()),
                smallest_angle_deg=float(smallest[local].min()),
                thinnest_face=int(np.argmin(np.where(local,smallest,np.inf))),
                sharp_edges=len(sharp),adjacent_pairs=len(i),
                max_turn_deg=float(bends[worst]) if len(i) else None,
                sharpest_faces=[int(i[worst]),int(j[worst])] if len(i) else None)
    ids=np.unique(tri[local])
    if part.has_uv or part.corners is not None:
        uv=part.corners[local].reshape(-1,2) if part.corners is not None else part.art[ids,:2]
        result.update(unique_uv=len(np.unique(uv,axis=0)),uv_span=np.ptp(uv,axis=0).tolist())
    if part.art is not None and (part.origin or {}).get("_review_color",True):
        rgb=part.art[ids,2:5]
        result["vertex_rgb"]=dict(low=rgb.min(0).tolist(),high=rgb.max(0).tolist(),
                                  mean=rgb.mean(0,dtype=float).tolist())
    if part.shading is not None:
        ids=ids[np.linalg.norm(part.shading[ids],axis=1)>1.e-6]
        if len(ids):
            ref=igl.per_vertex_normals(part.v,tri)[ids]
            custom=part.shading[ids]
            cos=(custom*ref).sum(axis=1)/np.linalg.norm(custom,axis=1)
            angles=np.degrees(np.arccos(np.clip(cos,-1,1)))
            result.update(max_normal_diff_deg=float(angles.max()),normal_vertex=int(ids[np.argmax(angles)]))
    return result


def file_parts(path, names, aliases, surfaces):
    """Load only the requested bind surfaces; no player, visibility or scene edits."""
    from pathlib import Path
    from .geometry import Part
    from .studio.compare import opened
    from .studio.layers import binding
    from .file_info import stamp
    require(isinstance(path, str) and Path(path).suffix.lower() in (".glb", ".vrm"),
            "source 需要 GLB 或 VRM 路径")
    info = stamp(path)
    parts, spaces, cache = {}, {}, {}
    for key, label in aliases.items():
        fields(label, "mesh group index")
        require(isinstance(label.get("mesh"), str) and isinstance(label.get("group"), str),
                "分区需要 mesh 和 group", part=key)
    inspect = {aliases[n]["mesh"] if n in aliases else n for n in surfaces}
    with opened({"files": {"runtime": info}}) as asset:
        require(not (set(aliases) & asset.meshes.keys()), "分区别名不能覆盖实际网格名")
        for key in sorted(names):
            label = aliases.get(key)
            name = label["mesh"] if label else key
            if name not in cache:
                index, node, prim = binding(asset.d, name)
                attr = prim["attributes"]
                normals = asset.array(attr["NORMAL"]) if "NORMAL" in attr else None
                vertices = asset.array(attr["POSITION"]).astype(float)*1000
                art = None
                if name in inspect and {"COLOR_0","TEXCOORD_0"} & attr.keys():
                    art = np.ones((len(vertices),6),dtype=np.float32)
                    for channel,start,valid in (("TEXCOORD_0",0,(2,)),("COLOR_0",2,(3,4))):
                        if channel in attr:
                            values = asset.array(attr[channel])
                            require(len(values)==len(vertices) and values.shape[1] in valid,
                                    f"{name} 的 {channel} 与顶点不匹配")
                            art[:,start:start+values.shape[1]] = values
                origin = dict(_color_only="TEXCOORD_0" not in attr, _review_color="COLOR_0" in attr)
                cache[name] = (index, node.get("skin"), vertices, normals, asset.triangles(prim),
                               asset.groups(prim), art, origin)
            index, skin, vertices, normals, faces, groups, art, origin = cache[name]
            if label:
                group = groups.get(label["group"])
                require(group, "找不到指定分区", part=key, mesh=name)
                if "index" in label:
                    j = label["index"]
                    require(type(j) is int and 0 <= j < len(group), "分区序号越界", part=key)
                    group = [group[j]]
                require(all(len(t) for t in group), "分区缺少完整三角面", part=key)
                ids, inv = np.unique(np.vstack(group), return_inverse=True)
                vertices, faces = vertices[ids], inv.reshape(-1, 3)
                normals = None if normals is None else normals[ids]
                art = None if art is None else art[ids]
            parts[key] = Part(f"mesh_{index}", vertices, faces, shading=normals, art=art, origin=origin)
            spaces[key] = skin
    require(stamp(path) == info, "检查期间来源已变化")
    return parts, spaces


def run(db, q):
    checks = dict(hoops=hoop_dimensions, surfaces=surface)
    if q.get("sections") or q.get("contacts"):
        from .contact_metrics import contact, section
        checks.update(sections=section, contacts=contact)
    else:
        for key in ("sections", "contacts"):
            require(isinstance(q.get(key, []), list), f"{key} 应为规则列表")
    names = set()
    for key in checks:
        rules = q.get(key, [])
        require(isinstance(rules, list), f"{key} 应为规则列表")
        for rule in rules:
            for attr in (("part", "against") if key == "contacts" else ("part",)):
                require(isinstance(rule, dict) and isinstance(rule.get(attr), str) and rule[attr],
                        f"{key} 缺少 {attr}")
                names.add(rule[attr])
    require(names, "需指定 hoops、surfaces、sections 或 contacts")
    external = "source" in q
    aliases = q.get("groups", {})
    require(isinstance(aliases, dict) and aliases.keys() <= names, "groups 只能定义本次使用的部件别名")
    require(not (q.keys() & ({"base", "rev"} if external else {"base_source", "groups"})),
            "文件检查使用 source、base_source，工程检查使用 rev、base")

    def read(r):
        surfaces = {rule["part"] for rule in q.get("surfaces", [])}
        scene, spaces = file_parts(r, names, aliases, surfaces) if external else (db.scene(r), {})
        require(names <= scene.keys(), "缺少指定部件", parts=sorted(names-scene.keys()))
        result = dict(sections=[], contacts=[])
        for kind, measure in checks.items():
            rows = []
            for item in q.get(kind, []):
                name = item["part"]
                if kind == "contacts":
                    require(spaces.get(name) == spaces.get(item["against"]), "两个表面未共用蒙皮空间")
                    row = measure(scene, item)
                else:
                    row = measure(scene[name], item)
                rows.append(dict(row, part=name))
            result[kind] = rows
        return result

    if external:
        result = dict(source=q["source"], space="GLB bind +Y up, mm", candidate=read(q["source"]))
        if "base_source" in q:
            result.update(base_source=q["base_source"], baseline=read(q["base_source"]))
    else:
        rev = q.get("rev", db.head)
        result = dict(rev=rev, space="Form3D +Z up, mm", candidate=read(rev))
        if "base" in q:
            result.update(base=q["base"], baseline=read(q["base"]))
    verified = [r["passed"] for r in result["candidate"]["contacts"] if r["passed"] is not None]
    result["passed"] = all(verified) if verified else None
    if verified:
        result["state"] = "pass" if result["passed"] else "fail"
    return result
