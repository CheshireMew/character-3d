"""Derive the character contract from declared parts, never from a previous project's indices."""
from collections import defaultdict
from copy import deepcopy
import json
from pathlib import Path

import numpy as np

from . import bases
from .character_regions import group
from .validation import require, fields
from .performance import skeleton
from .camera import Camera

PROFILE = "design controls regions bones limits clips face_map framing"
LIMITS = "limit_mm pose_limit_mm weight_limit area_mm"
DEFAULTS = dict(limit_mm=.32, weight_limit=.45, pose_limit_mm=20., area_mm=.35)


def read_profile(value):
    if isinstance(value,str):
        value=json.loads(Path(value).read_text(encoding="utf-8-sig"))
    fields(value,PROFILE)
    for target,rule in value.get("limits",{}).items():
        fields(rule,LIMITS)
        require(all(type(v) in (int,float) and 0<v<np.inf for v in rule.values()),"限值需要正数",part=target)
    return deepcopy(value)


def sources(q,profile):
    """Resolve catalogue rows before import so a selected and a named base behave alike."""
    rows=deepcopy(q["sources"])
    bodies=[r for r in rows if r["kind"]=="body"]
    if len(bodies)==1 and not any(r["kind"] in ("studio","base") for r in rows):
        from .body import bone_prefix
        body=bodies[0]
        for row in rows:
            if row["kind"]=="head" and "bind" not in row:
                row["bind"]=bone_prefix(body["id"])+"head"
                if "center_mm" not in row:
                    origin=np.asarray(body.get("origin_mm",[0,0,0]),float)
                    row["center_mm"]=(origin+[0.,0.,1470.*body.get("scale",1)]).tolist()
    unused=set(profile.get("controls",{}))
    for row in rows:
        if row["kind"]!="base":
            continue
        if "select" in row:
            _,entry=bases.resolve(row)
            row.pop("select")
            row["version"]=entry["version"]
        if row.get("geometry_only"):
            continue
        version=row.get("version")
        cfg=bases.PROFILES["bases"].get(version,{})
        for name in row.get("only",cfg.get("objects",row.get("parts",{}))):
            tag=row.get("prefix","")+name
            unused.discard(tag)
            # Never displace an authored name or bind the same shape key twice.
            controls=dict(row.get("controls",{}).get(name,{}))
            taken=set(controls.values())|set(row.get("adjustments",{}).get(name,{}).values())
            extra={**cfg.get("controls",{}).get(name,{}),**profile.get("controls",{}).get(tag,{})}
            for k,v in extra.items():
                if k not in controls and v not in taken and k not in row.get("adjustments",{}).get(name,{}):
                    controls[k]=v
                    taken.add(v)
            if controls:
                row.setdefault("controls",{})[name]=controls
    require(not unused,"源模型不存在这些表情部件",parts=sorted(unused))
    return rows


def merge_design(*items):
    result={}
    for item in items:
        for section,values in item.items():
            result.setdefault(section,{}).update(deepcopy(values))
    return result


def studio_data(parts):
    ids={p.origin["character"] for p in parts.values() if (p.origin or {}).get("kind")=="studio"}
    return bases.PROFILES["studio"].get(next(iter(ids)),{}) if len(ids)==1 else {}


def limits(p,profile):
    info=p.origin or {}
    values=DEFAULTS.copy()
    record=bases.PROFILES["bases"].get(info.get("version"),{})
    for name,value in record.get("pose_limits_mm",{}).items():
        if info.get("object")==record["objects"][name]:
            values["pose_limit_mm"]=value
    for key in ("*",p.name):
        values.update(profile.get("limits",{}).get(key,{}))
    return values


def derive(parts,d,profile):
    """Fill missing declarations only. Return the patch and unmet prerequisites separately."""
    patch=defaultdict(dict)
    unknown=[]
    regions=defaultdict(list)
    aliases=profile.get("regions",{})
    require(aliases.keys()<=parts.keys(),"区域映射含未加载部件","mapping",missing=sorted(aliases.keys()-parts.keys()))
    studio=studio_data(parts)
    roles=d.get("roles",{})
    for name,p in parts.items():
        info=p.origin or {}
        role=roles.get(name,{})
        kind=info.get("kind")
        region=role.get("region",info.get("region",kind))
        if kind=="studio" and region in (None,"studio"):
            region=studio.get("regions",{}).get(name,region)
        if name in aliases:
            region=aliases[name]
        elif kind in ("parted","hair","locks","hair_web","hair_wall","hair_sweep","lock_bank","strand_cards","hairdeck") and (
                region==kind or role.get("source")==kind):
            region="hair"
        elif kind=="wrap" and region=="wrap" and info.get("parent") in regions["body"]:
            region="clothing"
        elif kind=="head" and region=="head":
            region="face"
        elif kind=="eye" and region in ("sclera","iris","pupil","glint","eye"):
            region="eye"
        if region in (None,"file","mesh","snapshot","studio") or (
                kind=="base" and not info.get("version") and name not in aliases and
                region==info.get("region") and isinstance(role.get("source"),dict)
                and role["source"].get("version") is None):
            if not any(name in r.get("parts",[]) and r.get("region") not in (None,region) for r in roles.values()):
                unknown.append(name)
            continue
        regions[region].append(name)
        if name in aliases or (kind=="studio" and region!=role.get("region")) or not role:
            patch["roles"][name]=dict(role or dict(parts=[name],source=kind or "profile"),region=region)
        if kind=="base":
            cfg=bases.PROFILES["bases"].get(info.get("version"),{})
            for key,combo in cfg.get("expressions",{}).items():
                source=next((k for k,v in cfg["objects"].items() if v==info.get("object")),None)
                if not source:
                    continue
                prefix=name[:-len(source)]
                bind={prefix+k:v for k,v in combo["bind"].items()}
                if all(t in d.get("targets",{}) and d["targets"][t]["part"]==name for t in bind):
                    rule=dict(bind=bind)
                    if "excludes" in combo:
                        rule["excludes"]=[prefix+k for k in combo["excludes"]]
                    patch["expressions"][prefix+key]=rule
    combos=patch["expressions"]
    for k,r in list(combos.items()):
        if k in d.get("expressions",{}) or set(r.get("excludes",[]))-combos.keys()-d.get("expressions",{}).keys():
            combos.pop(k)
    names={b["name"] for b in skeleton(parts)}
    bones=dict(d.get("bones",{}))
    for k,n in profile.get("bones",{}).items():
        require(n in names,"骨骼不存在","mapping",bone=n)
        if k not in bones:
            bones[k]=patch["bones"][k]=n
    for key,options in bases.PROFILES["bones"].items():
        match=names.intersection(options)
        if len(match)==1 and key not in bones and not match.intersection(bones.values()):
            bones[key]=patch["bones"][key]=next(iter(match))
    # A hand embedded in a body is a face range, not a second mesh. Require
    # all three vertices to have majority weight in the same hand subtree.
    rig=skeleton(parts)
    if not regions["hand"] and len(regions["body"])==1:
        name=regions["body"][0]
        skin=parts[name].skin
        for side in ("Left","Right"):
            root=bones.get(side+"Hand")
            if not root or skin is None:
                continue
            tag="auto.hand."+side
            if tag in roles:
                regions["hand"].append(tag)
                continue
            tree={root}
            for bone in rig:
                if bone.get("parent") in tree:
                    tree.add(bone["name"])
            ids=[i for i,b in enumerate(rig) if b["name"] in tree]
            owned=(np.isin(skin[:,:4],ids)*skin[:,4:]).sum(1)>.5
            mask=owned[parts[name].f].all(1)
            runs=np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape(-1,2)
            if len(runs):
                patch["roles"][tag]=dict(region="hand",side=side.lower(),source="skin",parent=name,
                                         parts=[dict(part=name,faces=runs.tolist())])
                regions["hand"].append(tag)
    # Explicit groups may represent only some triangles in a combined mesh.
    inferred={k for k,v in regions.items() if v}
    for key,role in roles.items():
        if key not in parts and role.get("region") and role["region"] not in inferred:
            regions[role["region"]].append(key)
    explicit=d.get("contacts",{})
    def members(key):
        if key in patch["roles"]:
            return {r if isinstance(r,str) else r["part"] for r in patch["roles"][key]["parts"]}
        return set(group(parts,d,key))
    def identity(key):
        role=patch["roles"].get(key,roles.get(key,{}))
        if any(isinstance(x,dict) for x in role.get("parts",[])):
            return {("partial",key)}
        return members(key)
    used=[(identity(row["a"]),identity(row["b"])) for row in explicit.values()]
    def pair(a,b,mode):
        aa,bb=identity(a),identity(b)
        if aa&bb or any((aa<=x and bb<=y) or (aa<=y and bb<=x) for x,y in used):
            return
        tag="auto/"+a+"/"+b
        if tag not in explicit:
            patch["contacts"][tag]=dict(a=a,b=b,mode=mode)
            used.append((aa,bb))
    for a,b in studio.get("contacts",[]):
        if a in parts and b in parts:
            pair(a,b,"clear")
    for key,role in roles.items():
        parent=role.get("parent")
        if parent and (role.get("source")=="sewing" or role.get("region")=="accessory"):
            pair(key,parent,"internal")
    def cluster(region):
        values=regions[region]
        if len(values)<2:
            return values
        if any(n not in parts for n in values) or any(set(values)&(x|y) for x,y in used):
            return values
        for key,r in roles.items():
            if all(isinstance(p,str) for p in r["parts"]) and set(r["parts"])==set(values):
                return [key]
        key="auto."+region
        if key in roles or key in parts:
            return values
        patch["roles"][key]=dict(parts=values,region=region,source="assembly")
        return [key]
    groups={k:cluster(k) for k in ("hair","eye","hand","ear","face","clothing","skirt","cuff","accessory")}
    for a,b,mode in (("hair","eye","clear"),("hair","face","internal"),("hand","ear","clear"),
                     ("hand","face","clear"),("hand","eye","clear"),
                     ("hand","skirt","clear"),("hand","clothing","internal"),("accessory","cuff","clear")):
        for x in groups[a]:
            for y in groups[b]:
                pair(x,y,mode)
    bodies=regions["body"]
    if len(bodies)==1:
        body=bodies[0]
        if body in parts:
            for face in regions["face"]:
                if face not in parts or any({r["a"],r["b"]}=={face,body} for r in d.get("seams",{}).values()):
                    continue
                if all(isinstance(parts[n].origin.get("rings"),dict) and
                       "neck" in parts[n].origin["rings"] for n in (face,body)):
                    patch["seams"]["auto/neck/"+face]=dict(a=face,b=body,rings=["neck","neck"])
            for coat in regions["clothing"]+regions["skirt"]:
                if not any(body in members(r["body"]) and coat in members(r["cover"]) for r in d.get("wardrobe",{}).values()):
                    patch["wardrobe"]["auto/"+coat]=dict(body=body,cover=coat,relation="layer",cut=False)
    # Do not invent missing reference targets or assume the scalp must clear every lock.
    for row in list(d.get("wardrobe",{}).values())+list(patch["wardrobe"].values()):
        pair(row["cover"],row["body"],"clear" if row["relation"]=="clear" else "internal")
    patch={s:{k:v for k,v in rows.items() if v!=d.get(s,{}).get(k)} for s,rows in patch.items()}
    return {s:v for s,v in patch.items() if v},dict(regions={k:v for k,v in regions.items() if v},
                                                     unmapped=unknown, missing_references=not bool(d.get("references")))


def cameras(parts,regions):
    cams=[Camera(dict(view=v,size=[320,384]),parts).as_dict() for v in ("front","three","side","back")]
    faces={k:parts[k] for k in regions.get("face",[]) if k in parts}
    if faces:
        cams.append(Camera(dict(view="three",size=[320,320]),faces).as_dict())
    return cams


def eye_probes(parts,d,renderer):
    """Diagnostic cameras are not reference art and must never drive a fit."""
    from .performance import pose_scene
    from .reference_metrics import evaluate
    by_eye=defaultdict(list)
    for n,p in parts.items():
        o=p.origin or {}
        if o.get("kind")=="eye" and o["region"] in ("sclera","iris","pupil","glint","lashes"):
            by_eye[o["parent"],o["side"]].append(n)
    results={}
    for (owner,side),names in by_eye.items():
        key=owner+"."+side
        role=dict(parts=names,side=side,region="eye")
        selected={n:parts[n] for n in names}
        refs={v:dict(usage="holdout",role=key,layer="opening",source="geometry",
                     camera=Camera(dict(view=v,size=[164,112]),selected).as_dict())
              for v in ("front","three","side")}
        scene=dict(d,roles={**d["roles"],key:role},references=refs)
        blink=owner+".blink"
        for strength in (0.,.5,1.):
            if strength and blink not in d.get("expressions",{}):
                continue
            moved=pose_scene(parts,d,dict(expressions={blink:strength})) if strength else parts
            measurements=evaluate(renderer,moved,scene)
            results.setdefault(key,{})[str(strength)]={v:{k:m.get(k) for k in
                ("visible_px","iris_visible_ratio","corners_px","state")} for v,m in measurements.items()}
    return results
