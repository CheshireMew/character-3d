"""Screen-space editing and measurement on authoring surfaces, before render modifiers."""
from copy import deepcopy
from pathlib import Path
import json
import numpy as np

from .geometry import Part, basis
from .validation import fields, require, positive, vec
from .camera import Camera
from .screen_brush import triangles, apply_brush
from .rail_surface import surface, trim, ornaments
from .shape_field import grid_steps
from .fabric import SCHEMA as DRAPE
from .plates import SCHEMA as PLATE, fabricate
from .canvas_geometry import project, ray, section, components

SCHEMA=dict(
    drape=DRAPE+" Set via changes.pieces or action {kind:drape,part,spec}. Ratios in grids are sampled before contour fitting and hand sculpt.",
    plate=PLATE+" Set via changes.pieces or action {kind:plate,part,spec}. Set spec:null to remove. Panels inherit mirror and donor.",
    stud="For a design, add a surface fastener using {kind:stud,part,id,view,pixel,radius_mm,height_mm,material}. Place after detail. It moves with the host. Changes.materials can define a new finish with color.",
    request="file (model_rebuild JSON), design, or a .f3d revision rev. Supply named views, optional only, picks, actions, checks, sections, image, html and out. No writes by default.",
    views="Map of names to {camera:{view,center_mm,width_mm,size}, reference?,rect?,guides?,before?,after?,mirror_x_mm?}. rect is [left,top,width,height] in reference pixels. Guide paths and actions use the camera pixel grid. mirror_x_mm views a mirrored instance while editing its original.",
    backing="changes.recess appends model_rebuild backing rules. Only a full source scene render shows the backing.",
    picks="[{view,pixel:[x,y],parts?}]. Results are ordered from camera to back inside the selected authoring meshes, before thickness, materials and pose.",
    actions="Each brush has id,part,view,kind,path_px,radius_mm,limit_mm. Kinds drag (to_px), inflate or crease (amount_mm), smooth, pinch, flatten, tone. Optional pressure per sample, strength [0..1], lock_rim, preserve_view, tone [0..1], pins, spacing_px, layer. layer indexes intersections of the chosen part from front to back.",
    topology="In design mode, {kind:detail,part,level:0..3} refines the grid with sculpt displacement. cut or reface takes id,part,rect:[col0,row0,col1,row1], reface needs limit_mm. toggle takes id,part,enabled. pair_axis:x|y|z mirrors a stroke on opposite columns of an open grid.",
    changes="In file/design mode changes:{pieces:{meshName:{fields to update}},materials:{id:{fields to update}}}. Existing brush indices require the same grid. To replace topology on an edited part explicitly clear its brushes. For a camera registration supply align:[[cameraX,cameraY,artX,artY],...] in place of rect.",
    constraints="checks:[{parts,view,samples:[[y_px,left_px,right_px],...],tolerance_px?,max_regress_px?}]. Out is written only when all checks pass. Sections take {part,axis:x|y|z,at_mm,segments?}.",
    output="out saves a replayable model_rebuild job. For .f3d pass the returned model_edit arguments to form3d_model_edit with the same project. Defaults to preview. image:{view,mode?,out?,compare?} returns an inline PNG by default. html is an independent inspection page. Geometry previews exclude the rest of a .blend scene.",
)


def piece_mesh(piece,d,cache=None,append=None):
    try:
        return _piece_mesh(piece,d,cache,append)
    except ValueError as err:
        raise ValueError(f"{piece['name']} · {err}") from err


def _piece_mesh(piece,d,cache,append):
    reports=[]
    name=piece["name"]
    if append is None:
        metrics={}
        v,f,c=surface(piece,d.get("drawings",{}),reports,metrics)
    else:
        v,f,c,reports,metrics=cache[name]
        width=grid_steps(piece,piece.get("detail",0))[0]
        cols=None if "rings" in piece else width*(len(piece["rows"][0])-1)+1
        v,c,report=apply_brush(v,f,c,append,cols)
        reports=reports+[dict(report,level=append["level"])]
    if cache is not None:
        cache[name]=v,f,c,reports,metrics
    def part(key,v,f,material):
        return Part(key,v,triangles(f),color=d["materials"][material]["color"])
    meshes={}
    if piece.get("plate"):
        panels=[]
        for suffix,style,points,quads,colors in fabricate(piece,v,f,c):
            front=style["front"]
            key=name+suffix
            require(not style["edge"] or style["edge"] in d["materials"],"缺少侧壁材质")
            require(all(k in d["materials"] for k,_ in style["bands"]),"缺少边缘材质")
            meshes[key]=part(key,points,quads,style["material"])
            panels.append(dict(name=key,front_quads=front,wall_quads=len(quads)-2*front))
        metrics["plate"]=panels
    else:
        meshes[name]=part(name,v,f,piece["material"])
    for suffix,material,points,quads in ornaments(piece,v,f):
        meshes[name+suffix]=part(name+suffix,points,quads,material)
    for i,spec in enumerate(piece.get("tracks",[])):
        path,quads=trim(piece,v,spec)
        key=name+".edge"+str(i+1)
        meshes[key]=part(key,path,quads,spec["material"])
    if "mirror_x_mm" in piece:
        for key,p in list(meshes.items()):
            reflected=p.v.copy()
            reflected[:,0]=2*piece["mirror_x_mm"]-reflected[:,0]
            target=name+".mirror"+key[len(name):]
            meshes[target]=Part(target,reflected,p.f[:,::-1],color=p.color)
    step=grid_steps(piece,piece.get("detail",0))[0]
    w=step if "rings" in piece else step*(len(piece["rows"][0])-1)+1
    return meshes,dict(columns=w,rows=len(v)//w,level=piece.get("detail",0),layers=reports,**metrics)


def attach(part,action,cams):
    fields(action,"kind id view part path_px to_px pressure amount_mm radius_mm strength tone limit_mm "
           "lock_rim pins preserve_view spacing_px layer direction_mm pair_axis")
    name=action["view"]
    cam=cams[name]
    path=np.asarray(action["path_px"],float)
    require(path.ndim==2 and path.shape[1]==2 and 0<len(path)<=1024 and np.isfinite(path).all(),"需要像素点列")
    radius=positive(action["radius_mm"],"radius_mm")
    spacing=positive(action.get("spacing_px",max(1.,float(radius*cam.size[0]/cam.half[0]/5))),"spacing_px")
    pressure=vec(action.get("pressure",[1]*len(path)),len(path))
    drag=action['kind']=='drag'
    if drag:
        end=np.asarray(action['to_px'],float)
        require(end.shape==path.shape and np.isfinite(end).all(),"目标与来源曲线的控制点数须一致")
        delta=((end-path)*[1,-1])@cam.axes[:2]*2*cam.half[0]/cam.size[0]
    counts=np.maximum(1,np.ceil(np.linalg.norm(np.diff(path,axis=0),axis=1)/spacing))
    require(counts.sum()<1024,"请缩短笔触或增大 spacing_px")
    positions=[0.]
    for i,n in enumerate(counts.astype(int)):
        positions.extend(i+np.arange(1,n+1)/n)
    layer=action.get("layer",0)
    require(type(layer)==int and layer>=0,"layer 必须是非负整数")
    anchors=[]
    for t in positions:
        i=int(t)
        def interp(x):
            return x[i]+(x[min(i+1,len(x)-1)]-x[i])*(t-i)
        xy=interp(path)
        hits=ray(cam,{part.name:part},xy)
        require(len(hits)>layer,f"笔触没有命中 {part.name} 的第 {layer+1} 层，像素 {xy.round(2).tolist()}")
        h=hits[layer]
        anchor=dict(vertices=h["vertices"],barycentric=h["barycentric"],pressure=float(interp(pressure)))
        if drag:
            anchor["delta_mm"]=interp(delta).tolist()
        anchors.append(anchor)
    out={k:v for k,v in action.items() if k not in ("view","path_px","part","to_px","pressure","spacing_px","layer","preserve_view")}
    if "preserve_view" in action:
        protected=action["preserve_view"]
        out["restrict_mm"]=(cams[protected].axes[2] if protected in cams else basis(protected)[2]).tolist()
    return dict(out,anchors=anchors)


def evaluate(parts,cam,spec):
    fields(spec,"view parts samples tolerance_px max_regress_px")
    samples=np.asarray(spec['samples'],float)
    require(samples.ndim==2 and samples.shape[1]==3 and len(samples) and np.isfinite(samples).all()
            and (samples[:,1]<samples[:,2]).all(),"需要 [行,左边界,右边界] 列表")
    results=[]
    work=[]
    for p in components(parts,spec["parts"]).values():
        xy=project(cam,p.v)
        ids=p.f[:,[[0,1],[1,2],[2,0]]].reshape(-1,2)
        work.append((xy[ids[:,0]],xy[ids[:,1]]))
    for y,left,right in samples:
        spans=[]
        for a,b in work:
            m=(a[:,1]>y)!=(b[:,1]>y)
            if m.any():
                v,u=a[m],b[m]
                x=v[:,0]+(y-v[:,1])*(u[:,0]-v[:,0])/(u[:,1]-v[:,1])
                spans.append([x.min(),x.max()])
        if spans:
            bounds=np.array([min(x[0] for x in spans),max(x[1] for x in spans)])
            results.append(dict(y_px=float(y),bounds=bounds.round(3).tolist(),error_px=(bounds-[left,right]).round(3).tolist()))
        else:
            results.append(dict(y_px=float(y),bounds=None,error_px=None))
    return results


def validate_views(before,after,cams,requested):
    checks=[]
    for spec in requested:
        a,b=[evaluate(group,cams[spec["view"]],spec) for group in (before,after)]
        ok=True
        for first,last in zip(a,b):
            if last["bounds"] is None:
                ok=False
                continue
            err=np.abs(last["error_px"])
            if "tolerance_px" in spec and np.any(err>spec["tolerance_px"]):
                ok=False
            if "max_regress_px" in spec and (first["bounds"] is None or
                    np.any(err>np.abs(first["error_px"])+spec["max_regress_px"])):
                ok=False
        checks.append(dict(view=spec["view"],parts=spec["parts"],before=a,after=b,passed=ok))
    return checks


def register(size,pairs):
    pts=np.asarray(pairs,float)
    require(pts.ndim==2 and pts.shape[1]==4 and len(pts)>1 and np.isfinite(pts).all(),"需要至少两组配准点")
    src,tgt=pts[:,:2],pts[:,2:]
    a,b=src-src.mean(0),tgt-tgt.mean(0)
    require((a*a).sum()>0,"配准点重合")
    scale=float((a*b).sum()/(a*a).sum())
    require(scale>0,"参考图方向与机位不符")
    offset=tgt.mean(0)-scale*src.mean(0)
    return dict(rect=np.r_[offset,np.array(size)*scale].tolist(),
                residual_px=np.linalg.norm(src*scale+offset-tgt,axis=1).round(3).tolist())


def run(session,q):
    sources=set(q)&{"file","design","rev"}
    require(len(sources)<=1,"指定一种几何来源")
    native=not (sources&{"file","design"})
    only=q.get("only",[])
    specs={}
    cache={}
    if native:
        require(not q.get("changes"),"原生工程请使用 edits")
        require("out" not in q,"工程修订请通过 model_edit 提交")
        db=session.project
        rev=q.get("rev",db.head)
        parts={k:p for k,p in db.scene(rev).items() if not only or k in only}
    else:
        job=json.loads(Path(q["file"]).read_text(encoding="utf-8-sig")) if "file" in q else dict(design=deepcopy(q["design"]))
        d=job["design"]
        pieces={p["name"]:p for p in d["pieces"]}
        require(len(pieces)==len(d["pieces"]),"部件重名")
        parts={}
        for k,p in pieces.items():
            if only and k not in only:
                continue
            group,specs[k]=piece_mesh(p,d,cache)
            parts.update({n:mesh for n,mesh in group.items() if not only or not n.startswith(k+".mirror")})
    require(parts and (not only or set(only)<=parts.keys()),"未找到选中的网格")
    views=deepcopy(q["views"])
    require(isinstance(views,dict) and views,"需要至少一个命名视图")
    cams={k:Camera(row["camera"],parts) for k,row in views.items()}
    alignments={}
    for k,row in views.items():
        fields(row,"camera reference rect align guides before after mirror_x_mm")
        if "mirror_x_mm" in row:
            plane=row["mirror_x_mm"]
            require(type(plane) in (float,int) and np.isfinite(plane),"镜像平面无效")
            cam=cams[k]
            cam.center[0]=2*plane-cam.center[0]
            cam.axes[:,0]*=-1
        if "align" in row:
            require("rect" not in row,"rect 和 align 只能选一项")
            alignments[k]=register(cams[k].size,row["align"])
            row["rect"]=alignments[k]["rect"]
    baseline=dict(parts)
    if q.get("changes"):
        changes=q["changes"]
        fields(changes,"pieces materials recess")
        if changes.get("recess"):
            from .rail_surface import recess
            for rule in changes["recess"]:
                recess(np.zeros((0,3)),rule)
            d.setdefault("recess",[]).extend(changes["recess"])
        for name,change in changes.get("materials",{}).items():
            require(name in d["materials"] or "color" in change,"新材质需要基础颜色")
            d["materials"].setdefault(name,{}).update(change)
        for name,change in changes.get("pieces",{}).items():
            require(name in specs and "name" not in change,"请指定选中的主面")
            old=pieces[name]
            if old.get("studs") and change.get("studs")!=[]:
                require(not set(change)&{"rings","rows","steps","reverse","detail"},"重排控制网前请移除饰钉")
            if old.get("brushes") and change.get("brushes")!=[]:
                require(not set(change)&{"rings","rows","steps","reverse","detail","brushes"},
                        "重排控制网时需要重新附着笔触")
            old.update(change)
        parts={}
        for name in specs:
            group,specs[name]=piece_mesh(pieces[name],d,cache)
            parts.update({k:p for k,p in group.items() if not only or not k.startswith(name+".mirror")})
    def fit_depth():
        lo,hi=np.vstack([p.bounds for p in parts.values()]).reshape(-1,2,3).transpose(1,0,2)
        for cam in cams.values():
            dist=np.maximum(abs(lo.min(0)-cam.center),abs(hi.max(0)-cam.center))
            cam.half[2]=max(cam.half[2],float(abs(cam.axes[2])@dist)+1)
    fit_depth()
    edits=[]
    records=[]
    for action in q.get("actions",[]):
        name=action["part"]
        kind=action["kind"]
        require(name in parts and not parts[name].locked and parts[name].guide is None,"请指定可编辑网格")
        if native:
            layer=attach(parts[name],action,cams)
            change=dict(part=name,op="canvas_sculpt",layer=layer,limit_mm=layer['limit_mm'])
            from .editing import edit_scene
            parts,info=edit_scene(parts,[change])
            records.extend(info)
            edits.append(change)
            fit_depth()
            continue
        require(name in specs,"请编辑主面，附属镜像和饰线会跟随")
        piece=pieces[name]
        if piece.get("plate"):
            require(kind in ("plate","detail","toggle"),"请先关闭分片，再对原控制网雕刻")
        layers=piece.setdefault("brushes",[])
        append=None
        all_layers=layers+piece.get("studs",[])
        if kind not in ("toggle","detail","drape","plate"):
            require(isinstance(action.get("id"),str) and action["id"] and
                    all(a["id"]!=action["id"] for a in all_layers),"笔触名称为空或重复")
        if kind in ("drape","plate"):
            fields(action,"part kind spec")
            if action["spec"] is None:
                piece.pop(kind,None)
            else:
                require(isinstance(action["spec"],dict) and action["spec"],"需要非空造型参数，或传 null 取消")
                piece[kind]=action["spec"]
        elif kind=="detail":
            fields(action,"part kind level")
            require(not piece.get("studs"),"请先细分，再附着饰钉")
            piece["detail"]=action["level"]
        elif kind=="stud":
            fields(action,"kind id part view pixel radius_mm height_mm material")
            hits=ray(cams[action["view"]],{name:parts[name]},action["pixel"])
            require(hits,"饰钉位置没有命中表面")
            item={k:action[k] for k in ("id","material","radius_mm","height_mm")}
            item.update({k:hits[0][k] for k in ("vertices","barycentric")})
            piece.setdefault("studs",[]).append(item)
        elif kind=="toggle":
            fields(action,"part kind id enabled")
            match=[r for r in all_layers if r["id"]==action["id"]]
            require(match and type(action["enabled"])==bool,"找不到笔触或开关无效")
            match[0]["enabled"]=action["enabled"]
        else:
            level=piece.get("detail",0)
            if kind in ("cut","reface"):
                layer={k:v for k,v in action.items() if k!="part"}
            else:
                layer=attach(parts[name],action,cams)
            layers.append(dict(layer,level=level))
            if kind not in ("cut","reface"):
                append=layers[-1]
        group,specs[name]=piece_mesh(piece,d,cache,append)
        parts={n:p for n,p in parts.items() if not n.startswith((name+".stud",name+".mirror.stud",
                                                                 name+".panel",name+".mirror.panel"))}
        parts.update({n:mesh for n,mesh in group.items() if not only or not n.startswith(name+".mirror")})
        records.append(dict(kind=kind,part=name,id=action.get('id')))
        fit_depth()
    checks=validate_views(baseline,parts,cams,q.get("checks",[]))
    result=dict(views={k:cam.as_dict() for k,cam in cams.items()},registration=alignments,actions=records,grids=specs,
                checks=checks,passed=all(row["passed"] for row in checks),picks=[],sections=[])
    if native:
        result.update(rev=rev,edits=edits)
        if edits and result["passed"]:
            result["model_edit"]=dict(if_rev=rev,steps=[dict(kind="edit",edits=edits)],preview=True)
    for name,view in views.items():
        if "mirror_x_mm" in view:
            result["views"][name]=dict(view["camera"],mirror_x_mm=view["mirror_x_mm"])
    for pick in q.get("picks",[]):
        fields(pick,"view pixel parts")
        group=components(parts,pick["parts"]) if "parts" in pick else parts
        hits=ray(cams[pick['view']],group,pick['pixel'])
        for hit in hits:
            hit['projections']={k:project(cam,np.asarray(hit['point_mm'])).round(3).tolist() for k,cam in cams.items()}
        result["picks"].append(dict(pick,first=hits[0] if hits else None,layers=hits))
    for cut in q.get("sections",[]):
        fields(cut,"part axis at_mm segments")
        group=components(parts,[cut["part"]])
        pts=np.concatenate([section(p,["x","y","z"].index(cut["axis"]),float(cut["at_mm"]))
                            for p in group.values()])
        data=dict(part=cut["part"],count=len(pts),axis=cut["axis"],at_mm=cut["at_mm"])
        if len(pts):
            data["bounds_mm"]=[x(pts,axis=(0,1)).round(4).tolist() for x in (np.min,np.max)]
        if cut.get("segments"):
            data["segments_mm"]=pts.round(5).tolist()
        result["sections"].append(data)
    if "image" in q or "html" in q:
        from .canvas_review import inspect_views
        result.update(inspect_views(dict(q,views=views),session.get_renderer(),cams,baseline,parts,result["picks"]))
    if "out" in q and result["passed"]:
        path=Path(q["out"]).resolve()
        require(path.suffix.lower()==".json" and path.parent.is_dir() and not path.exists(),"需要新的 JSON 输出路径")
        with path.open("x",encoding="utf-8") as stream:
            json.dump(job,stream,ensure_ascii=False,allow_nan=False,indent=2)
        result["out"]=str(path)
    return result
