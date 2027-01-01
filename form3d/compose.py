"""Select previously reviewed channels without activating a candidate or replaying a whole branch."""
from copy import deepcopy
from dataclasses import replace

import numpy as np

from .validation import fields, require
from .topology import same_topology
from .anime import parameters

MATERIAL_KEYS = {"color","metallic","roughness","alpha","cutoff","double_sided","outline"}
SURFACE_KEYS = ("color","locked","opacity","fold_shade")


def select_keys(target, source, keys, allowed=None):
    """Allow restoring a default by selecting an absent source key. Never mutate cached revisions."""
    require(isinstance(keys,list) and keys and all(isinstance(k,str) and k for k in keys),
            "请选择要取回的具体字段")
    for key in keys:
        if allowed is not None:
            require(key in allowed,"不支持这个材质字段",field=key)
        path=key.split(".")
        require(len(path)<=2 and all(path),"字段路径无效")
        branch=path[0]
        if len(path)==2:
            require(branch in ("eyes","lashes"),"只有 eyes 和 lashes 支持子字段")
            child=target.setdefault(branch,{})
            select_keys(child,source.get(branch,{}),[path[1]])
            if not child:
                target.pop(branch)
        elif key in source:
            target[key]=deepcopy(source[key])
        else:
            require(key in target,"两版都没有该字段",field=key)
            target.pop(key)


def linked(scene, key):
    """Geometry on the same support must come from a compatible state."""
    part=scene[key]
    spec=part.origin or {}
    peers=set()
    if spec.get("parent") in scene:
        peers.add(spec["parent"])
    for name,other in scene.items():
        meta=other.origin or {}
        if meta.get("parent")==key or (spec.get("collection") and
                                        meta.get("collection")==spec["collection"]):
            peers.add(name)
        if isinstance(meta.get("bind"),dict) and meta["bind"].get("from")==key:
            peers.add(name)
    for anchor in ("bind","against"):
        dep=spec.get(anchor)
        if isinstance(dep,dict):
            dep=dep.get("from")
        if isinstance(dep,str) and dep in scene:
            peers.add(dep)
    return peers-{key}


def same_form(a,b):
    return a is b or (same_topology(a,b) and all(np.array_equal(getattr(a,k),getattr(b,k))
                          for k in ("v","guide","skin","source_ids")))


def shape(part, sample):
    require(same_topology(part,sample) and all(np.array_equal(getattr(part,k),getattr(sample,k))
            for k in ("source_ids","corners","morphs","texture")), "形体取回需要相同拓扑、源映射和绑定目标",
            "mapping",part=part.name)
    now,old=part.origin or {},sample.origin or {}
    require(all(now.get(k)==old.get(k) for k in ("kind","parent","_pair","collection","_rig","bind")),
            "形体所属的部件、骨架或父级不一致","mapping",part=part.name)
    origin=dict(old)
    for k in SURFACE_KEYS:
        if k in now:
            origin[k]=now[k]
        else:
            origin.pop(k,None)
    return replace(part,v=sample.v,guide=sample.guide,shading=sample.shading,skin=sample.skin,
                   origin=origin)


def take_whole(design, source, part, sample):
    """Bring over a compatible authored part and its material, never global animation or references."""
    name = part.name
    a, b = part.origin or {}, sample.origin or {}
    require(same_topology(part, sample) and part.locked == sample.locked
            and np.array_equal(part.source_ids, sample.source_ids)
            and all(a.get(k) == b.get(k) for k in ("kind", "parent", "_pair", "collection", "_rig",
                                                   "bind", "_runtime", "_targets", "owner")),
            "整件取回要求拓扑、源映射、绑定和所属结构兼容", "mapping", part=name)
    for section in ("materials", "_files"):
        target = design.setdefault(section, {})
        entries = source.get(section, {})
        keys = [name] if section == "materials" else [
            k for k in target.keys() | entries.keys() if k.startswith(f"materials/{name}/")]
        for key in keys:
            if key in entries:
                target[key] = deepcopy(entries[key])
            else:
                target.pop(key, None)
        if not target:
            design.pop(section)
    return sample


def run(db,q):
    base=q["base"]
    old=db.scene(base)
    scene=dict(old)
    design=deepcopy(db.design(base))
    picks=q["picks"]
    protect=q.get("protect",[])
    require(isinstance(protect,list) and all(n in old or n in design.get("roles", {}) for n in protect),
            "protect 需要存在的部件或区域")
    require(isinstance(picks,list) and picks, "需要列出采用的来源和字段")
    selected, forms, reads = set(),{},set()
    for choice in picks:
        fields(choice,"rev part geometry style material whole")
        rev,name=choice["rev"],choice["part"]
        require(name in scene,"基准版本没有此部件","mapping",part=name)
        part=scene[name]
        require(not part.locked and name not in protect,"部件已锁定或受保护","locked",part=name)
        whole = choice.get("whole", False)
        require(type(whole) is bool and type(choice.get("geometry",False)) is bool and
                (whole or choice.get("geometry") or "style" in choice or "material" in choice),
                "请选择 whole、geometry、style 或 material")
        require(not (whole and {"geometry","style","material"} & choice.keys()) and
                not (whole and name in reads) and (name,"whole") not in selected,
                "整件取回不能与该件的其他选择混用", "conflict", part=name)
        source=db.scene(rev)
        require(name in source,"来源版本没有此部件","mapping",part=name)
        sample=source[name]
        if whole:
            scene[name] = take_whole(design, db.design(rev), part, sample)
            selected.add((name, "whole"))
            reads.add(name)
            forms[name] = rev
            continue
        for channel in ("style","material","geometry"):
            if channel not in choice or choice[channel] is False:
                continue
            keys=["shape"] if channel=="geometry" else choice[channel]
            require(isinstance(keys,list) and keys and all(isinstance(k,str) for k in keys),"字段需要非空列表")
            for field in keys:
                path=(name,channel,field.split(".")[0])
                names={s[-1] for s in selected if s[:3]==path}
                require(not names or (field not in names and "." in field and path[2] not in names),
                        "不能从多处重复选取同一字段","conflict",part=name,field=field)
                selected.add((*path,field))
        if choice.get("geometry"):
            part=shape(part,sample)
            forms[name]=rev
        if "style" in choice:
            style=deepcopy(part.style or {})
            select_keys(style,sample.style or {},choice["style"])
            parameters(style)
            part=replace(part,style=style or None)
        if "material" in choice:
            dest=design.setdefault("materials",{}).setdefault(name,{})
            select_keys(dest,db.design(rev).get("materials",{}).get(name,{}),
                        choice["material"],MATERIAL_KEYS)
            if not dest:
                design["materials"].pop(name)
            if not design["materials"]:
                design.pop("materials")
        scene[name]=part
        reads.add(name)
    for name,rev in forms.items():
        source=db.scene(rev)
        deps=linked(scene,name) | linked(source,name)
        reads.update(deps)
        bad=sorted(k for k in deps if k not in scene or k not in source or not same_form(scene[k],source[k]))
        require(not bad, "关联形体不一致，请明确选取相容的上游和附属件", "conflict",part=name,parts=bad)
        group=(scene[name].origin or {}).get("_pair")
        if group:
            from .trims import validate_pair
            validate_pair(scene,group)
            reads.update((group+".upper",group+".lower"))
    info=dict(op="compose",label=q.get("label",""),picks=picks,protect=protect,reads=sorted(reads))
    if design!=db.design(base):
        info["design"]=design
    saved=db.save(base,scene,info)
    return dict(**saved,picks=picks,changes=db.diff(base,saved["rev"]))
