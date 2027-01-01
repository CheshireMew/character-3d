"""Surface edits use source vertex indices, independent of the source asset class."""
from copy import deepcopy
from dataclasses import replace

import igl
import numpy as np

from ..editing import check_update
from ..validation import fields, positive, require
from ..surface_layers import encode_layer, compose, consistent, public, layers as layers, mapping as mapping, sources as sources
from ..topology import same_topology
from .patch import Patch, indices, smooth
from .sculpt import BRUSHES, stroke, section, envelope, reshape

OPS = {
    "surface_guides": "rev part region steps samples",
    "surface_layers": "rev part",
    "surface_sculpt": "base part region layers mirror protect limit_mm view_limits preview label activate",
    "surface_blend": "rev out blender",
    "surface_import": "source out blender",
}
SCHEMA = dict(
    operations=OPS,
    view_limits="{name:{camera,max_px,box_px?,rev?}}. Omit to inherit; {} clears. Checks combined mirrored vertex projection.",
    region="faces vertices box_mm seed_mm radius_mm border_mm axis across range_mm",
    layer="id enabled strength region span fade protect tool. Update by id. Omitted fields stay unchanged.",
    tool=dict(brushes=list(BRUSHES),stroke="kind bezier_mm width_mm depth_mm direction ends snap_mm",
              section="stations: [{t,profile_mm|bezier_mm,scale,offset_mm,twist_deg}]",
              reshape="rail bezier_mm steps",
              fit="views: {name:{camera,image,crop,guide:{anchors,exclude,max_error_px},weight,snap_px,usage,traces:[{rail,span,role,marks_px,groove_mm,width_mm}]}} controls smooth preserve_view pin_ends"),
    mirror="part axis offset_mm tolerance_mm",protect="vertices parts radius_mm fade_mm",
    rails=["lower","upper","center","ridge","valley"],roles=["outline","seam","groove","shade","auto"])


def protect(patch,spec,scene):
    fields(spec,"vertices parts radius_mm fade_mm")
    w = np.ones(len(patch.v))
    if "vertices" in spec:
        w[np.isin(patch.ids,indices(spec["vertices"],len(patch.part.v)))] = 0
    if "parts" in spec:
        names = spec["parts"]
        require(isinstance(names,list) and names and all(n in scene for n in names),"保护部件不存在")
        radius = positive(spec["radius_mm"],"radius_mm")
        fade = positive(spec.get("fade_mm",radius),"fade_mm")
        for n in names:
            p = scene[n]
            d2 = igl.point_mesh_squared_distance(patch.v,p.v,p.f)[0]
            w = np.minimum(w,smooth((np.sqrt(d2)-radius)/fade))
    return w


def compute(raw,part,scene,stack):
    patch = Patch(part,raw.get("region",stack["region"]))
    tool = raw["tool"]
    kind = tool["kind"]
    records = None
    if kind=="fit":
        from .fit import fit
        delta,report,records = fit(patch,tool,scene,part.name,stack["limit_mm"])
    elif kind=="section":
        delta,report = section(patch,tool)
    elif kind=="reshape":
        delta,report = reshape(patch,tool)
    else:
        delta,report = stroke(patch,tool)
    if "span" in raw or "fade" in raw or "range_mm" in patch.region:
        patch.frame()
        patch.weight *= envelope(patch.t,raw.get("span",[0,1]),raw.get("fade",[0,0]))
    for mask in (stack["protect"],raw.get("protect",{})):
        patch.weight *= protect(patch,mask,scene)
    delta *= patch.weight[:,None]
    use = np.linalg.norm(delta,axis=1)>1.e-10
    require(use.any(),"该层在可编辑范围内没有位移","unchanged",layer=raw["id"],report=report)
    raw["_data"] = encode_layer(patch.ids[use], delta[use])
    report.update(vertices=int(use.sum()),protected=int((patch.weight==0).sum()))
    return report,records,patch.region


def record_modeling(ctx, before, kind):
    """Store structural edits as independent, reversible sculpt layers."""
    reports = {}
    changed = {name:ctx.scene.get(name) for name,src in before.items() if ctx.scene.get(name) is not src}
    for name, part in changed.items():
        src = before[name]
        meta = src.origin or {}
        stack = meta.get("_surface_stack")
        if part is src or not (stack or "_surface_owner" in meta):
            continue
        require(part is not None and same_topology(src,part), "分层曲面须保留原来的拓扑", "mapping", part=name)
        if np.array_equal(part.v,src.v):
            continue
        require(stack is not None, "请从镜像源部件编辑", "mapping", part=name, owner=meta.get("_surface_owner"))
        stack = deepcopy(stack)
        base = ctx.db.scene(stack["base"])
        consistent(base,before,name,stack)
        patch = Patch(base[name],stack["region"])
        if "range_mm" in patch.region:
            patch.frame()
        weight = patch.weight * protect(patch,stack["protect"],before)
        ctx.reads.update(stack["protect"].get("parts",[]))
        delta = (part.v-src.v)[patch.ids] * weight[:,None]
        use = np.linalg.norm(delta,axis=1)>1.e-10
        require(use.any(),"修改落在雕刻选区之外或被遮罩保护","constraint",part=name)
        number = len(stack["layers"])+1
        while any(item["id"]==f"{kind}.{number}" for item in stack["layers"]):
            number += 1
        layer = dict(id=f"{kind}.{number}",enabled=True,strength=1.,
                     tool=dict(kind="displacement",operation=kind),
                     _data=encode_layer(patch.ids[use], delta[use]))
        stack["layers"].append(layer)
        metrics = {}
        for n,v in compose(base,name,stack).items():
            old = before[n]
            require(n == name or ctx.scene[n] is old, "同一步不能同时改动镜像两端", "conflict",part=n)
            ctx.reads.add(n)
            current = ctx.scene[n]
            origin = dict(current.origin or {})
            if n == name:
                origin["_surface_stack"] = stack
            updated = replace(current,v=v,origin=origin)
            check_update(base[n],updated,stack["limit_mm"])
            metrics[n] = check_update(old,updated,max(2*stack["limit_mm"],1.))
            ctx.scene[n] = updated
        reports[name] = dict(layer=layer["id"],delta=metrics,protected=int((weight==0).sum()))
        if stack.get("view_limits"):
            from .projection import limits
            reports[name]["view_limits"]=limits(ctx.db,stack["view_limits"],{n:ctx.scene[n] for n in metrics})
    return reports


def edit(db,q):
    rev = q["base"]
    require(type(q.get("activate",False)) is bool and type(q.get("preview",False)) is bool
            and not (q.get("preview") and q.get("activate")),"preview 和 activate 是互斥的布尔选项")
    name = q["part"]
    scene = db.scene(rev)
    require(name in scene and not scene[name].locked,"部件不存在或已锁定")
    origin = scene[name].origin or {}
    require("_surface_owner" not in origin,"请从镜像源部件编辑",owner=origin.get("_surface_owner"))
    stack = deepcopy(origin.get("_surface_stack"))
    if stack:
        for key in ("region","mirror","protect"):
            require(key not in q or stack[key]==q[key],"全局选区、镜像与保护区从首版继承，局部变化请写在层内")
        base = db.scene(stack["base"])
        consistent(base,scene,name,stack)
    else:
        stack = dict(base=rev,region=q.get("region",{}),mirror=q.get("mirror"),protect=q.get("protect",{}),layers=[])
        base = scene
    stack["limit_mm"] = positive(q.get("limit_mm",stack.get("limit_mm")),"limit_mm")
    if "view_limits" in q:
        views=deepcopy(q["view_limits"])
        require(isinstance(views,dict),"view_limits 需按名称给出保护机位")
        for rule in views.values():
            require(isinstance(rule,dict) and {"camera","max_px"}<=rule.keys(),"保护机位需要 camera 和 max_px")
            rule.setdefault("rev",rev)
        stack["view_limits"]=views
    changes = q["layers"]
    require(isinstance(changes,list) and changes,"请指定要添加或修改的图层")
    rows = {row["id"]:row for row in stack["layers"]}
    reports,fit_records,reads = {},{},set()
    for update in changes:
        fields(update,"id tool region span fade protect strength enabled")
        key = update["id"]
        require(isinstance(key,str) and key.strip() and key not in reports, "图层名为空或重复")
        row = rows.setdefault(key,dict(id=key,enabled=True,strength=1.))
        row.update(deepcopy(update))
        require(type(row["enabled"]) is bool and "tool" in row,"新图层需要 tool，enabled 为布尔值")
        strength = row["strength"]
        require(type(strength) in (int,float) and np.isfinite(strength) and strength>=0,"图层强度需非负")
        if update.keys()-{"id","enabled","strength"}:
            require(row["tool"]["kind"]!="displacement","结构建模位移层只支持开关或强度，请用新步骤继续调整")
            report,records,region = compute(row,base[name],base,stack)
            if records:
                fit_records[key] = records,region
            reports[key] = report
        else:
            reports[key] = dict(enabled=row["enabled"],strength=strength)
    stack["layers"] = list(rows.values())
    for row in stack["layers"]:
        reads.update(row.get("protect",{}).get("parts",[]))
        if row["tool"]["kind"]=="fit":
            reads.update(base)
    reads.update(stack["protect"].get("parts",[]))
    positions = compose(base,name,stack)
    updated,metrics = dict(scene),{}
    for n,v in positions.items():
        require(n in scene and not scene[n].locked,"目标被锁定或不存在")
        meta = dict(scene[n].origin or {})
        if n==name:
            meta["_surface_stack"] = stack
        else:
            require("_surface_stack" not in meta and meta.get("_surface_owner",name)==name,"镜像目标已有独立图层")
            meta["_surface_owner"] = name
        updated[n] = replace(scene[n],v=v,origin=meta)
        metrics[n] = check_update(base[n],updated[n],stack["limit_mm"])
    if fit_records:
        from .fit import evaluate
        for key,(rec,region) in fit_records.items():
            reports[key]["current"]=evaluate(scene[name],region,rec) if base is not scene else reports[key]["before"]
            reports[key]["after"] = evaluate(updated[name],region,rec)
    result = dict(layers=reports,delta=metrics,base=rev)
    if stack.get("view_limits"):
        from .projection import limits
        result["view_limits"]=limits(db,stack["view_limits"],{n:updated[n] for n in positions},q.get("preview",False))
    if q.get("preview",False):
        db.check_scene(rev,updated,dict(op="surface_sculpt"))
    if not q.get("preview",False):
        result.update(db.save(rev,updated,dict(op="surface_sculpt",label=q.get("label",""),
                                               reads=sorted(reads-set(positions))),activate=q.get("activate",False)))
    return result


def run(db,q):
    op = q["op"]
    if op in ("surface_blend","surface_import"):
        from .bridge import export, import_glb
        return import_glb(q) if op=="surface_import" else export(db,q)
    if op=="surface_sculpt":
        return edit(db,q)
    rev = q.get("rev",db.head)
    scene = db.scene(rev)
    name = q["part"]
    require(name in scene,"部件不存在")
    if op=="surface_guides":
        p = Patch(scene[name],q.get("region",{}))
        return dict(rev=rev,part=name,**p.frame().sample(q.get("steps",17),q.get("samples",33)).describe())
    owner = (scene[name].origin or {}).get("_surface_owner",name)
    stack = (scene[owner].origin or {}).get("_surface_stack",dict(layers=[]))
    return dict(rev=rev,part=owner,**public(stack))
