"""Read-only, calibrated front views of revisions or existing portrait renders."""
import numpy as np

from .face_measure import SIDES, EYE, Frame, guide_source, validate_marks, metrics, difference
from .geometry import basis
from .validation import fields, positive, require, vec
from .camera import Camera

BUILD_FIELDS = "base head references anchor anchors span rows camera pose expressions mode show boxes out"
COMMAND = BUILD_FIELDS + " rev model initial"
SOURCE = "label image size anchors eyes points widths"
SCHEMA = dict(
    source=SOURCE, eye=EYE, sides="left right (screen coordinates, never mirrored)",
    reference="kind original|redraw and source fields, or kind index id [image label]",
    units="native pixels from top left, pupil_size is [width,height] after levelling, before scale",
    anchor="pupils (default) or fixed: supply two stable points from left to right in each source",
    rows="optional {name: y} below anchor midpoint, normalized units. Head-only vs. visible skin, project only",
    show="current: references and current only, series: add fixed base, changes: base and current only",
    frames="base/rev for project, initial/model with image or size for external pairs in the same framing",
    boxes="eyes/head [left,top,right,bottom], relative to anchor midpoint, units normalized by span",
    out="optional {eyes,head,marks}: new PNG paths. marks is the annotated eye crop",
    state="diagnostic only, does not authorize a revision or infer gaze angles")


def _native(renderer, parts, camera, owner):
    """ID projections retain true occlusion. Suppress only glints to read the dark core."""
    layers = {s:{} for s in SIDES}
    for name,part in parts.items():
        o = part.origin or {}
        if o.get("kind")=="eye" and o.get("parent")==owner and o.get("region")!="brow":
            side = "left" if o["side"]=="right" else "right"
            layers[side][o["region"]] = name
    require(all({"sclera","iris","pupil"}<=g.keys() for g in layers.values()),
            "需要分层参数眼睛，导入网格请按实际投影提供 model.eyes", "mapping")
    glints = {g.get("glint") for g in layers.values()}
    visual = renderer.surface({k:v for k,v in parts.items() if k not in glints},camera)
    marks, missing = {},{}
    for side,names in layers.items():
        selected = {v:parts[v] for v in names.values() if v not in glints}
        solo = renderer.surface(selected,camera)
        region = [names[t] for t in ("sclera","iris","pupil")]
        opening = solo.mask(region)
        y,x = np.where(opening)
        if not len(x):
            missing[side] = "closed_or_outside"
            continue
        if x.min()==0 or y.min()==0 or x.max()==camera.size[0]-1 or y.max()==camera.size[1]-1:
            missing[side] = "cropped"
            continue
        if (opening & ~visual.mask(region)).any():
            missing[side] = "occluded"
            continue
        def tip(j):
            return [float(j)+.5, float(y[x==j].mean())+.5]
        l,r = tip(x.min()),tip(x.max())
        a,b = (r,l) if side=="left" else (l,r)
        if r[0]-l[0]<3:
            missing[side] = "insufficient_resolution"
            continue
        marks[side] = row = dict(inner=a,outer=b)
        py,px = np.where(visual.mask([names["pupil"]]))
        if not len(px) or np.ptp(px) < 2 or np.ptp(py) < 2:
            missing[side] = "pupil_not_resolved"
            continue
        u,v = (int(px.min())+int(px.max())+1)/2,(int(py.min())+int(py.max())+1)/2
        i,j = int(u),int(v)
        ys = np.flatnonzero(opening[:,i])
        xs = np.flatnonzero(visual.mask([names["iris"], names["pupil"]])[j])
        if not len(ys) or not len(xs) or py.min()<=ys.min() or py.max()>=ys.max():
            missing[side] = "pupil_clipped"
            continue
        row.update(upper=[u,float(ys.min())],lower=[u,float(ys.max()+1)],
                   iris=[[float(xs.min()),v],[float(xs.max()+1),v]],
                   pupil=[u,v],pupil_size=[int(np.ptp(px))+1,int(np.ptp(py))+1])
    return marks,missing


def _read(src, images):
    if "image" in src:
        from PIL import Image
        with Image.open(src["image"]) as pic:
            require(list(pic.size)==list(src.get("size",pic.size)), "原图尺寸与取点资料不一致")
            src["size"] = list(pic.size)
            if images:
                return pic.convert("RGBA")
    else:
        require(not images,"要生成对照图，需提供原尺寸 image 或工程修订")
    return None


def _model(session, spec, q, rev, camera, images):
    from .character_materials import painted
    from .performance import pose_scene
    db = session.project
    parts, design = db.scene(rev),db.design(rev)
    if "pose" in q or "expressions" in q:
        pose = dict(design["poses"][q["pose"]]) if "pose" in q else {}
        if "expressions" in q:
            pose["expressions"] = q["expressions"]
        parts = pose_scene(parts,design,pose)
    owner = q.get("head")
    if owner is None:
        heads = [k for k,p in parts.items() if (p.origin or {}).get("kind")=="head"]
        if len(heads)==1:
            owner = heads[0]
    if owner is not None:
        require(owner in parts, "不存在指定头部", "mapping", part=owner)
    if camera is None:
        region = {owner:parts[owner]} if owner else parts
        setup = dict(size=[1120,1120]) | q.get("camera",{})
        camera = Camera(setup,region)
        require(np.allclose(camera.axes, basis("front")),
                "眼角和瞳心校正只用于正面")
        if owner and "width_mm" not in setup:
            camera = Camera(dict(camera.as_dict(),width_mm=float(camera.half[0]*2.45)),parts)
    # Match the baseline's XY framing even if the candidate's bounds change.
    cam = Camera(camera.as_dict(),parts)
    require("size" not in spec or list(cam.size)==list(spec["size"]), "手工取点图与模型机位尺寸不同")
    spec["size"] = list(cam.size)
    parent,meta = db.version(rev)
    spec.update(rev=rev,parent=parent)
    spec.setdefault("label",meta.get("label") or "")
    if images or "eyes" not in spec or "rows" in q:
        session.get_renderer()
    if "eyes" not in spec:
        spec["eyes"],spec["unavailable"] = _native(session.renderer,parts,cam,owner)
        spec["method"] = "visible_mesh_without_glints"
    if "rows" in q:
        require(owner and (parts[owner].origin or {}).get("kind")=="head",
                "自动量脸宽需要指定独立头部网格。合并网格请用 widths 标注可见范围")
        spec["_skin"] = (session.renderer.surface(parts,cam).mask([owner]),
                         session.renderer.surface({owner:parts[owner]},cam).mask([owner]))
    pic = None
    if images:
        mode = q.get("mode","material")
        pic = session.renderer.image(painted(parts,design) if mode in ("anime","material") else parts, cam, mode)
    return cam, pic


def _sections(src, rows, frame):
    """Read the same horizontal transects in registered space for both revisions."""
    skin,bare = src.pop("_skin")
    require(isinstance(rows,dict) and rows,"rows 为名称到相对高度的映射")
    height,width = skin.shape
    offsets = np.arange(-max(width,height),max(width,height))
    inverse = np.linalg.inv(frame.matrix)
    data = {}
    for name,value in rows.items():
        line = np.array([offsets*frame.scale,np.full(len(offsets),vec([value],1)[0])])
        x,y = np.floor(inverse@line+frame.origin[:,None]).astype(int)
        valid = (x>=0)&(x<width)&(y>=0)&(y<height)
        ix,iy = x[valid],y[valid]
        entry = data[name] = dict(at_y=value)
        for key,mask in (("bare",bare),("visible",skin)):
            hits = np.flatnonzero(mask[iy,ix])
            if not len(hits) or hits[0]==0 or hits[-1]==len(ix)-1:
                src.setdefault("unavailable",{})[name+"."+key] = "hidden_or_cropped"
                continue
            entry[key] = float((hits[-1]-hits[0]+1)*frame.scale)
            if key=="visible":
                entry["covered_between"] = int(hits[-1]-hits[0]+1-len(hits))*frame.scale
    src["sections"] = data


def _record(src, frame, anchor):
    data = metrics(src,frame,anchor)
    return dict(**{k:v for k,v in src.items() if k not in ("eyes","widths","points","anchors")},
                marks={k:src[k] for k in ("eyes","widths","points") if k in src},
                transform=frame.info(), measurements=data)


def _deltas(current,other):
    tol = max(current["transform"]["scale"],other["transform"]["scale"])*1.5
    delta = difference(current["measurements"],other["measurements"],tol)
    if "sections" in current and "sections" in other:
        delta["sections"] = {name:{k:row[k]-other["sections"][name][k] for k in ("bare","visible")
                                  if k in row and k in other["sections"][name]}
                             for name,row in current["sections"].items()}
    return delta


def run(session, q):
    refs = q.get("references",[])
    require(isinstance(refs,list),"references 需要有序的参考图数组")
    anchor, span = q.get("anchor","pupils"), positive(q.get("span",224),"span")
    require(anchor in ("fixed","pupils"), "anchor 应为 fixed 或 pupils")
    images = bool(q.get("out"))
    if "out" in q:
        fields(q["out"],"eyes head marks")
        require(images, "请指定需要输出的图")
    require(q.get("mode","material") in ("flat","studio","material","anime","shaded","clay"),"未知预览方式")
    model, initial = dict(q.get("model",{})),dict(q.get("initial",{}))
    for src in (model,initial):
        fields(src,SOURCE)
    external = "image" in model or ("size" in model and "rev" not in q and "base" not in q)
    if external:
        require(not set(q).intersection(("base","rev","camera","head","pose","expressions","mode","rows")),
                "已有渲染请用 initial、model，同一请求不能混用工程版本")
        require(model.get("label"), "已有渲染需写清 model.label 版本名")
        if initial:
            require(initial.get("label") and initial["label"]!=model["label"], "起点和当前版需写明不同的实际版名")
    else:
        require("image" not in initial and ("initial" not in q or "base" in q),
                "工程版 initial 用于标注指定的 base 修订")
    has_base = bool(initial) if external else "base" in q
    show = q.get("show","series" if has_base and refs else "changes" if has_base else "current")
    require(show in ("current","series","changes"),"show 只接受 current、series 或 changes")
    require(show=="current" or has_base, "累计对照请指定动工前的 base 或 initial，不猜上一版")
    require(show!="series" or refs,"series 需要指定参考图，只有两版时用 changes")
    if has_base:
        require("anchors" not in model, "初始版有固定定标，不能跟随当前瞳心再次对齐")
    if "anchors" in q:
        target = initial if has_base else model
        require("anchors" not in target, "模型的定标点只填一次")
        target["anchors"] = q["anchors"]
    if not external:
        current_rev = q["rev"] if "rev" in q else session.project.head
    camera = None
    result = dict(state="measured",anchor=anchor,span=span,show=show,
                  units="normalized_px",delta_sign="current_minus_target",
                  references=[],vs_references=[],warnings=[])
    if anchor=="pupils":
        result["warnings"].append("pupil_distance_used_for_alignment")
    views = []
    for ref in refs:
        fields(ref,SOURCE+" kind index id")
        require(ref.get("kind") in ("original","redraw"),"参考图分 original 原图与 redraw 高清重绘")
        if "index" in ref:
            require(anchor=="pupils","手册保存的是瞳距标尺，固定标志请按原图另给测点")
            src = guide_source(ref,images)
        else:
            require("id" not in ref,"按手册图号取点需要 index")
            src = dict(ref)
        pic = _read(src,images and show!="changes")
        validate_marks(src)
        frame = Frame.fit(src,span,anchor)
        data = _record(src,frame,anchor)
        result["references"].append(data)
        views.append((src,frame,pic))
    models = {}
    for key in (["initial","model"] if has_base else ["model"]):
        src = initial if key=="initial" else model
        if external:
            pic = _read(src,images)
            if key=="model" and has_base:
                require(initial.get("size")==model.get("size") and "size" in model,
                        "两版模型必须来自同一机位、同尺寸画框")
        else:
            rev = q["base"] if key=="initial" else current_rev
            camera,pic = _model(session,src,q,rev,camera,images and (key!="initial" or show!="current"))
        validate_marks(src)
        if key=="initial" or not has_base:
            if (not external and src.get("unavailable") and anchor=="pupils" and "anchors" not in src
                    and not all("pupil" in src["eyes"].get(s,{}) for s in SIDES)):
                # A blink/obstruction cannot supply the scale. Preserve the reason;
                # never normalize using just the remaining eye or guess the other.
                result["warnings"].append(dict(source=key,unavailable=src["unavailable"],
                                               reason="missing_calibration",needs="anchors"))
                result.update(state="partial",camera=camera.as_dict(),rev=current_rev,
                              active_rev=session.project.head)
                result[key] = dict(rev=src["rev"],unavailable=src["unavailable"],
                                   marks=dict(eyes=src["eyes"]),measurements={})
                return result
            fixed = Frame.fit(src,span,anchor)
        if "_skin" in src:
            _sections(src,q["rows"],fixed)
        src["kind"] = key
        result[key] = _record(src,fixed,anchor)
        models[key] = (src,fixed,pic)
        if src.get("unavailable"):
            result["state"]="partial"
            result["warnings"].append(dict(source=key,unavailable=src["unavailable"]))
    if camera:
        result.update(camera=camera.as_dict(),mode=q.get("mode","material"),
                      normalized_px_per_mm=camera.size[0]*fixed.scale/(2*float(camera.half[0])),
                      rev=current_rev,active_rev=session.project.head)
        if has_base:
            result["base"] = q["base"]
            result["since_base"] = session.project.diff(q["base"],current_rev)["channels"]
            parent = model["parent"]
            if parent is not None:
                result["last_step"] = (result["since_base"] if parent==q["base"]
                                       else session.project.diff(parent,current_rev)["channels"])
            # Reuse this recipe on the *next* revision. Never copy its output filenames,
            # candidate landmarks or candidate label into a later comparison.
            reuse = {k:q[k] for k in BUILD_FIELDS.split() if k in q and k not in ("out","anchors")}
            reuse.update(op="face_review",camera=camera.as_dict(),base=q["base"],rev=current_rev,
                         initial={**q.get("initial",{}),"anchors":fixed.anchors.tolist()})
            result["repeat"] = reuse
    elif not any(result["model"]["measurements"].values()):
        result["state"] = "aligned"
    if has_base:
        result["vs_initial"] = _deltas(result["model"], result["initial"])
    result["vs_references"] = [_deltas(result["model"],ref) for ref in result["references"]]
    if images:
        from .face_sheet import write
        result.update(write(q,views,models,span,show))
    return result
