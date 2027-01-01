"""Versioned correspondence shared by modelling, reference review and playback."""
from copy import deepcopy
from pathlib import Path

import numpy as np

from .character_materials import painted as painted
from .character_regions import group, identify, nearby_controls, selections
from .character_regions import indices as indices
from .character_regions import subset as subset
from .file_info import stale, stamp
from .validation import fields, positive, require, vec

SCHEMA = {
    "playback": "ground contacts",
    "roles": "parts region side parent use source protect driver mirror_uv hidden",
    "references": "role camera source projection usage image mask polygon valid_px ignore_px landmarks weight layer motifs normals extract colors crop opening_px",
    "reference_choices": "use study retired reason",
    "structure": "camera only eye regions targets advice reference protect allow_loss registered",
    "materials": "base normal orm emissive alpha cutoff double_sided metallic roughness color outline finish emissive_factor normal_scale occlusion_strength pattern",
    "lighting": "direction color intensity",
    "contacts": "a b mode gap_mm views",
    "wardrobe": "body cover relation gap_mm cut preserve",
    "seams": "a b pairs rings tolerance_mm",
    "bones": "semantic name -> bone name",
    "targets": "part deltas shape morph",
    "expressions": "bind excludes",
    "poses": "rotate translate expressions",
    "motions": "keys loop",
    "drivers": "springs fabrics colliders enabled maxGap",
}
FILES = {"references": ("image","mask","normals"), "materials": ("base","normal","orm","emissive")}


def infer(parts):
    """Only infer roles from authored part metadata, never from a name or bounding box."""
    roles={}
    targets={}
    expressions={}
    poses={}
    for name,p in parts.items():
        o=p.origin or {}
        kind=o.get("kind")
        if kind=="base":
            roles[name]=dict(parts=[name],region=o["region"],use="geometry",
                             source=dict(version=o["version"],object=o["object"],credit=o["credit"]))
            for i,control in enumerate(o["controls"]):
                if control in o["adjustments"]:
                    continue
                target=name+"."+control
                require(target not in targets, "形态键目标重名", target=target)
                targets[target]=dict(part=name,morph=i)
                expressions.setdefault(control,dict(bind={}))["bind"][target]=1.
            continue
        if kind in ("hair_wall", "hair_sweep", "hair_ribbon", "hairdeck"):
            roles[name] = dict(parts=[name], region="hair", source=kind, use="geometry")
            if kind == "hair_ribbon" and o["owner"] in parts:
                roles[name]["parent"] = o["owner"]
            continue
        if kind not in ("body","hand","limb","head","eye","mouth","parted","locks","sewing","studio","panel","wrap","drape","profile","loft","ear","measured"):
            continue
        role=roles[name]=dict(parts=[name],region=o.get("region",o.get("mode",o.get("detail",kind))),
                              source=kind,use="geometry")
        if o.get("parent") in roles:
            role["parent"]=o["parent"]
        if kind=="eye":
            role.update(side=o["side"],protect=True)
        if "_shape" in o:
            control=o["parent"]+(".blink" if kind=="eye" else ".open")
            target=name+".shape"
            targets[target]=dict(part=name,shape=True)
            expressions.setdefault(control,dict(bind={}))["bind"][target]=1.
            if kind=="eye":
                single=control+(".L" if o["side"]=="left" else ".R")
                expressions.setdefault(single,dict(bind={}))["bind"][target]=1.
        for shape in o.get("_shapes",{}):
            control=o.get("parent",name)+"."+shape
            target=name+".shape."+shape
            targets[target]=dict(part=name,shape=shape)
            expressions.setdefault(control,dict(bind={}))["bind"][target]=1.
        if kind=="hand":
            role.update(side="left" if o["side"]>0 else "right")
            if "_finger_bones" in o:
                from .anatomy import gestures
                poses.update(gestures(p))
        if kind=="studio":
            role.update(source=dict(character=o["character"],version=o["version"],mesh=o["mesh"]))
            if "side" in o:
                role.update(side=o["side"],protect=True)
            for group,ranges in o.get("_regions",{}).items():
                roles[name+"."+group]=dict(parent=name,parts=[dict(part=name,faces=ranges)],
                    region=group,source=role["source"],protect=True)
    for n,p in parts.items():
        info=p.origin or {}
        if info.get("kind")=="parted" and info["collection"] not in parts:
            roles.setdefault(info["collection"],dict(parts=[],region="hair",source="parted"))["parts"].append(n)
            roles[n]["parent"]=info["collection"]
    result=dict(roles=roles) if roles else {}
    for name,p in parts.items():
        info=p.origin or {}
        if info.get("kind")=="body":
            result.setdefault("bones",{}).update(info["_bones"])
        if info.get("kind")!="base":
            continue
        if info.get("image"):
            result.setdefault("materials",{})[name]=dict(base=info["image"],alpha="MASK")
            result.setdefault("_files",{})[f"materials/{name}/base"]=stamp(info["image"])
        if "_bones" in info:
            result.setdefault("bones",{}).update(info["_bones"])
    for n,p in parts.items():
        if (p.origin or {}).get("kind")=="head" and "open" in p.origin.get("_shapes",{}):
            for vowel,op,rnd,sm in (("aa",1.,0,0),("oh",.78,1.,0),("ih",.24,0,.47),("ee",.42,0,.8),("ou",.36,.95,0)):
                bind={target:w for shape,w in (("open",op),("round",rnd),("smile",sm)) if w
                      for target in expressions[n+"."+shape]["bind"]}
                expressions[n+"."+vowel]=dict(bind=bind)
        for a,b in (("lookLeft","lookRight"),("lookUp","lookDown")):
            if n+"."+a in expressions and n+"."+b in expressions:
                expressions[n+"."+a]["excludes"]=[n+"."+b]
                expressions[n+"."+b]["excludes"]=[n+"."+a]
    if targets:
        result.update(targets=targets,expressions=expressions)
    if poses:
        result["poses"]=poses
    return result


def indexed(design,name):
    """Entries which must be rebound if a part's vertex or face numbering changes."""
    for section,rows in design.items():
        if section not in ("roles","references","seams","targets"):
            continue
        for key,r in rows.items():
            if ((section=="roles" and any(n==name and ids for n,ids in selections(r))) or
                (section=="references" and any(a["part"]==name for a in r.get("landmarks",{}).values())) or
                (section=="seams" and name in (r["a"],r["b"])) or
                (section=="targets" and r["part"]==name)):
                yield [section,key]


def vertex(p, index):
    require(type(index) is int and 0<=index<len(p.v),f"{p.name} 控制点越界")
    return index


def check_reference_choices(design):
    """Decisions are per detail/view. An old drawing may still apply to another detail."""
    refs = design.get("references", {})
    for slot, choice in design.get("reference_choices", {}).items():
        use = choice["use"]
        study, retired = choice.get("study", []), choice.get("retired", [])
        require(isinstance(use, str) and use in refs, "选定的参考未登记", "reference", slot=slot, reference=use)
        require(all(isinstance(ids, list) and all(isinstance(k, str) and k.strip() for k in ids)
                    for ids in (study, retired)), "study 和 retired 需要参考编号列表", slot=slot)
        names = [use, *study, *retired]
        require(len(set(names)) == len(names), "同一参考不能同时采用、推定或废弃", "reference", slot=slot)
        require(isinstance(choice.get("reason", ""), str), "reason 需要文字说明")
        for key in study:
            require(refs.get(key, {}).get("usage") == "display",
                    "推定图仅可登记为 display，不能用于拟合或验收", "reference", slot=slot, reference=key)
        for key in retired:
            require(key not in refs, "废弃图号仍在使用，请在同一提案中撤下该参考",
                    "reference", slot=slot, reference=key)


def validate(parts, design):
    fields(design," ".join(SCHEMA)+" _files")
    for section in SCHEMA:
        rules=design.get(section,{})
        require(isinstance(rules,dict),f"{section} 需要以标识为键的对象")
        for key,item in rules.items():
            require(isinstance(key,str) and key.strip(),f"{section} 的标识不能为空")
            if section!="bones":
                fields(item,SCHEMA[section])
    check_reference_choices(design)
    if "playback" in design:
        from .modeling.runtime import validate as validate_runtime
        validate_runtime(parts,design["playback"])
    roles=design.get("roles",{})
    for key,role in roles.items():
        require(isinstance(role["parts"],list) and role["parts"],f"{key} 需要对应部件")
        used=set()
        for raw,(n,ranges) in zip(role["parts"],selections(role)):
            require(n in parts and n not in used, f"{key} 对应部件缺失或重复", "mapping",part=n)
            used.add(n)
            o=parts[n].origin or {}
            side=o.get("side") if o.get("kind") in ("eye","studio") else None
            if o.get("kind")=="hand":
                side="left" if o["side"]>0 else "right"
            if side in ("left","right") and role.get("side") in ("left","right"):
                require(role["side"]==side,f"{key} 与来源部件的左右标记不一致","mapping",part=n)
            if isinstance(raw,dict):
                fields(raw,"part faces")
                require(isinstance(ranges,list) and ranges, "faces 需要非空区间列表")
                last=0
                for a,b in ranges:
                    require(type(a) is type(b) is int and last<=a<b<=len(parts[n].f),
                            f"{key} 的三角面区间须有序、无重叠且不越界","mapping")
                    last=b
        require(key not in parts or used=={key},f"角色标识 {key} 与其他部件重名")
        require(role.get("side","center") in ("left","right","center","both"),"未知侧别")
        if "driver" in role:
            require(role["driver"] in design.get("drivers",{}),f"{key} 没有对应的物理驱动","mapping")
        for flag in ("protect","mirror_uv","hidden"):
            require(type(role.get(flag,False)) is bool,f"{flag} 应为布尔值")
        parent=key
        visited=set()
        while parent is not None:
            require(parent in roles and parent not in visited,f"{key} 的父件缺失或循环","mapping")
            visited.add(parent)
            parent=roles[parent].get("parent")
    for view in design.get("structure",{}).values():
        if "registered" in view:
            require(view["registered"] in design.get("references",{}),"结构检查引用了不存在的机位")
        else:
            require("camera" in view and "only" in view,"结构检查需要机位与部件范围")
        if "only" in view:
            require(set(view["only"])<=parts.keys(),"结构检查部件缺失")
    for name,ref in design.get("references",{}).items():
        from .camera import Camera
        spec=ref["camera"]
        require({"view","size","center_mm","width_mm"}<=spec.keys(),"配准参考需要完整相机")
        cam=Camera(spec,parts)
        require(ref.get("projection","ortho") in ("ortho","perspective"),"未知投影")
        require(ref.get("usage","fit") in ("fit","holdout","display"),"参考用途应为 fit、holdout 或 display")
        require(ref.get("projection","ortho")=="ortho" or ref.get("usage")=="display",
                "透视图只能用于目视对照，不能直接当作正交目标")
        require(len({"mask","polygon","extract"}&ref.keys())<=1,"参考遮罩、多边形或图像提取三选一")
        if "extract" in ref:
            require("image" in ref,"图像提取需要已配准的原图")
        require(ref.get("layer","visible") in ("visible","isolated","opening","iris","sclera","lashes"),"未知参考层")
        positive(ref.get("weight",1),"weight")
        region=group(parts,design,ref["role"])
        for ident,a in ref.get("landmarks",{}).items():
            fields(a,"part vertex pixel weight")
            n=a["part"]
            require(n in region and vertex(parts[n],a["vertex"]) in parts[n].f[region[n]],
                    f"{ident} 不属于指定参考区域")
            pos=vec(a["pixel"],2)
            require(np.all(pos>=0) and np.all(pos<cam.size),"参考坐标超出画面")
            positive(a.get("weight",1),"weight")
    if design.get("wardrobe"):
        from .wardrobe import validate as validate_wardrobe
        validate_wardrobe(parts,design)
    for pair in design.get("contacts",{}).values():
        for k in ("a","b"):
            group(parts,design,pair[k])
        require(pair["mode"] in ("allow","fit","clear","internal"),"未知接触类型")
        require(np.isfinite(pair.get("gap_mm",0)) and pair.get("gap_mm",0)>=0,"间距须为非负数")
    for seam in design.get("seams",{}).values():
        require(seam["pairs"],"接缝需指定成对的顶点")
        positive(seam.get("tolerance_mm",.01),"tolerance_mm")
        for a,b in seam["pairs"]:
            vertex(parts[seam["a"]],a)
            vertex(parts[seam["b"]],b)
    for slot,light in design.get("lighting",{}).items():
        import re
        require(slot in ("key","fill","rim") and light,"灯位需要 key、fill 或 rim")
        require(np.linalg.norm(vec(light.get("direction",[0,1,0]),3))>1e-8,"光源方向不能为空向量")
        require(re.fullmatch(r"#[0-9a-fA-F]{6}",light.get("color","#ffffff")),"灯光颜色需要 #rrggbb")
        intensity=light.get("intensity",1.)
        require(type(intensity) in (int,float) and np.isfinite(intensity) and intensity>=0,"灯光强度无效")
    for n,m in design.get("materials",{}).items():
        require(n in parts and m.get("alpha","OPAQUE") in ("OPAQUE","MASK","BLEND"),"材质部件或透明模式无效")
        for k in ("cutoff","roughness","metallic","occlusion_strength"):
            require(0<=m.get(k,0)<=1,"材质系数越界")
        scale=m.get("normal_scale",1.)
        require(type(scale) in (int,float) and np.isfinite(scale) and scale>=0,"法线贴图强度无效")
        if "emissive_factor" in m:
            rgb=vec(m["emissive_factor"],3)
            require(np.all((rgb>=0)&(rgb<=1)),"自发光需要 0 到 1 的 RGB")
        if "pattern" in m:
            from .patterns_pbr import recipe
            recipe(m["pattern"])
            require(not ({"normal","orm"}&m.keys()),"程序纹理会产生法线和 ORM，请勿覆盖已有贴图")
        for k,slot in (("normal_scale","normal"),("occlusion_strength","orm")):
            require(k not in m or slot in m or "pattern" in m,f"{k} 需要对应的 {slot} 贴图")
        if "finish" in m:
            f=m["finish"]
            fields(f,"kind strength color width level")
            require(f["kind"] in ("skin","hair","metal","cloth"),"材质效果需要 skin、hair、metal 或 cloth")
            require(0<=f.get("strength",.25)<=1 and .001<=f.get("width",.12)<=1 and
                    -1<=f.get("level",.42)<=1,"材质效果参数越界")
            c=vec(f.get("color",[1,1,1]),3)
            require(np.all((c>=0)&(c<=1)),"效果颜色需要 0 到 1 的线性 RGB")
        if "color" in m:
            rgba=vec(m["color"],4)
            require(np.all((rgba>=0)&(rgba<=1)),"需要 0 到 1 的 RGBA")
        if "outline" in m:
            import re
            outline=m["outline"]
            fields(outline,"width_mm color")
            positive(outline["width_mm"],"width_mm")
            require(re.fullmatch(r"#[0-9a-fA-F]{6}",outline["color"]),"描边颜色需要 #rrggbb")
    if any(design.get(k) for k in ("bones","poses","expressions","motions","drivers","targets")):
        from .performance import validate as validate_playback
        validate_playback(parts,design)


def ring(part,label):
    info=part.origin
    rings=info.get("rings")
    if isinstance(rings,dict) and label in rings:
        ids=rings[label]
    elif isinstance(rings,list) and type(label) is int and 0<=label<len(rings):
        ids=rings[label]
    elif info.get("kind") in ("profile","loft","panel","wrap") and label in ("bottom","top"):
        from .surface_grid import layout
        rows,cols,_=layout(info)
        start=(rows-1)*cols if label=="top" else 0
        ids=list(range(start,start+cols))
    else:
        require(False,"无法定位截面",part=part.name,ring=label)
    require(np.ndim(ids)==1,"需要单个截面",part=part.name)
    return ids


def prepare(parts, patch, current):
    """Replace named entries, not whole sections. Keep old file stamps on unrelated edits."""
    fields(patch," ".join(SCHEMA))
    result=deepcopy(current)
    files=result.setdefault("_files",{})
    for section, entries in patch.items():
        require(isinstance(entries,dict),f"{section} 需要对象")
        rules=result.setdefault(section,{})
        for key,item in deepcopy(entries).items():
            if section=="seams" and item and "rings" in item:
                require("pairs" not in item,"接缝用截面或顶点对指定一种即可")
                a,b=item.pop("rings")
                left,right=ring(parts[item["a"]],a),ring(parts[item["b"]],b)
                require(len(left)==len(right),"截面数量不一致，请指定逐顶点对应","mapping")
                item["pairs"]=[list(pair) for pair in zip(left,right)]
            if section in FILES:
                for k in FILES[section]:
                    token=f"{section}/{key}/{k}"
                    files.pop(token,None)
                    if item and k in item:
                        files[token]=stamp(item[k])
                        item[k]=files[token]["path"]
            if item is None:
                rules.pop(key,None)
            else:
                rules[key]=item
        if not rules:
            result.pop(section)
    if not files:
        result.pop("_files")
    validate(parts,result)
    return result


def inspect(db,q):
    rev=q.get("rev",db.head)
    parts,design=db.scene(rev),db.design(rev)
    result=dict(rev=rev,head=db.head,design=design,changed_files=stale(design),releases=db.releases(rev),
                unmapped=[n for n in parts if not identify(design,n)])
    result["unconfirmed"]=[]
    for key,r in design.get("roles",{}).items():
        for n,ranges in selections(r):
            info=parts[n].origin or {}
            if r.get("side") in ("left","right") and info.get("kind") not in ("eye","hand") and not r.get("source"):
                result["unconfirmed"].append(dict(role=key,part=n,reason="side_without_source"))
            if not r.get("source") and r.get("region") and not r.get("parent") and (
                (info.get("region") and r["region"]!=info["region"]) or
                (len(r["parts"])>1 and not info.get("region"))):
                result["unconfirmed"].append(dict(role=key,part=n,reason="region_without_source",original=info.get("region")))
    if "path" in q:
        from .playcheck import trace
        require("triangle" in q and "part" in q,"播放版查询需要网格名与三角面编号")
        return dict(rev=rev,**trace(db,q,parts,design,rev))
    if "triangle" in q:
        n=q["part"]
        p=parts[n]
        i=q["triangle"]
        require(type(i) is int and 0<=i<len(p.f),"三角面越界")
        verts=p.f[i]
        result.update(nearby_controls(p,verts))
        result.update(part=n,triangle=i,roles=identify(design,n,i),vertices=verts.tolist(),
                      source_vertices=(p.source_ids[verts] if p.source_ids is not None else verts).tolist(),
                      origin=p.summary()["origin"])
        if p.skin is not None:
            v=p.skin[verts]
            result["joints"]=np.unique(v[:,:4][v[:,4:]>0]).astype(int).tolist()
    elif "part" in q:
        result["members"]={n:len(ids) for n,ids in group(parts,design,q["part"]).items()}
    return result
