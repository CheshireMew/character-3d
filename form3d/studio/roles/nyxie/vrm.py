"""Bake the active Nyxie rig into a self-contained VRM 1.0 avatar."""
from copy import deepcopy
import json
import operator
from pathlib import Path
import shutil
import subprocess

import numpy as np

from ... import registry
from ....glb import Binary
from .nyxie_glb import GLB, load
from .reduction import unpack
from .vrm_pose import Pose, combine


def hair_fit(parts, pose):
    points = {key.lower():pos for key,pos in pose.old.items() if key in ("Head","Neck")}
    points.update(left=pose.old["UpperArm_L"],right=pose.old["UpperArm_R"])
    if "Moon" in pose.old:
        points["clip"] = pose.old["Moon"]
    data = {k:v.tolist() for k,v in points.items()}
    arrays = []
    for key in ("Hair","Face","Eyes"):
        p = parts[key]["positions"]
        data[key.lower()] = len(p)
        arrays.append(p.astype("<f4",copy=False).tobytes())
    node = registry.settings().get("node") or shutil.which("node")
    if not node:
        raise ValueError("请先配置本机 Node.js")
    process = subprocess.run([node, str(registry.CODE/"vrm-hair.mjs")],
        input=json.dumps(data).encode()+b"\n"+b"".join(arrays), capture_output=True,
        timeout=60, creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    if process.returncode:
        raise ValueError(process.stderr.decode("utf8","replace")[:900])
    header, packed = process.stdout.split(b"\n",1)
    plan = json.loads(header)
    size = data["hair"]*4
    if len(packed)!=size*6 or plan["stats"]["vertices"]!=data["hair"]:
        raise ValueError("发束拟合结果大小不符")
    indices = np.frombuffer(packed,"<u2",size).reshape(-1,4)
    weights = np.frombuffer(packed,"<f4",size,2*size).reshape(-1,4)
    if indices.max()!=plan["stats"]["joints"] or not np.allclose(weights.sum(1),1):
        raise ValueError("发梢未绑定，或权重和不为 1")
    slots = np.where(indices==0,pose.slots["Head"],indices+len(pose.slots)-1)
    parts["Hair"]["skin"] = combine(slots,weights)
    return plan


def regions(source, pose):
    parts = {}
    for node in source.d["nodes"]:
        if "mesh" not in node:
            continue
        key = node.get("extras",{}).get("nyxiePart")
        mesh = source.d["meshes"][node["mesh"]]
        if not key or key in parts or len(mesh["primitives"])!=1 or node.get("skin")!=0:
            raise ValueError("需要夜希的独立部件和蒙皮，无法识别 "+node.get("name",""))
        prim = mesh["primitives"][0]
        a = prim["attributes"]
        xyz = unpack(source,a["POSITION"])
        if not np.isfinite(xyz).all():
            raise ValueError("部件含无效顶点 "+key)
        parts[key] = dict(node=node,prim=prim,positions=xyz)
    required = {"Face","Hair","Eyes","Lids","Mouth","Body","Shoes","Hands"}
    if not required.issubset(parts):
        raise ValueError("缺少部件 "+str(sorted(required-set(parts))))
    attr = parts["Hair"]["prim"]["attributes"]
    weights, ids = (unpack(source,attr[k]) for k in ("WEIGHTS_0","JOINTS_0"))
    if not np.all((ids==pose.bones.index("Head"))|(weights<1e-6)):
        raise ValueError("头发已有独立骨骼，不能覆盖既有绑定")
    return parts


# Bake the evaluated endpoints of the role's non-linear drivers. Portable
# players only blend morph deltas and do not know the presenter's expressions.
def both(**values):
    return {k+"_"+side:amount for k,amount in values.items() for side in ("L","R")}


PRESETS = {
    "blink":both(Blink=1), "blinkLeft":dict(Blink_L=1), "blinkRight":dict(Blink_R=1),
    "aa":dict(Jaw_Open=.91,Stretch=.10), "ih":dict(Jaw_Open=.23,Stretch=.83),
    "ou":dict(Jaw_Open=.27,Round=.88,Pout=.20), "ee":dict(Jaw_Open=.42,Stretch=.61,Smile=.20),
    "oh":dict(Jaw_Open=.70,Round=.69),
    "lookLeft":dict(Look_X=.85), "lookRight":dict(Look_X=-.85),
    "lookUp":dict(Look_Up=.75), "lookDown":dict(Look_Up=-.75),
    "happy":dict(Smile=1,Jaw_Open=.24,**both(Joy=1,Brow=.38)),
    "angry":dict(Pout=.63,**both(Arch=.74,Brow=-.55)),
    "sad":dict(Smile=-.73,**both(Arch=-.71,Brow=-.19)),
    "relaxed":dict(Smile=.58,**both(Brow=.11,Arch=-.17)),
    "surprised":dict(Jaw_Open=.63,Round=.54,**both(Wide=.92,Brow=.92)),
}
OPS = {"+":operator.add,"-":operator.sub,"*":operator.mul,"/":operator.truediv,"min":min,"max":max}


def evaluate(rule, controls):
    tokens, low, high = rule
    stack = []
    for token in tokens:
        if isinstance(token,(float,int)):
            stack.append(token)
        elif token in OPS:
            b, a = stack.pop(), stack.pop()
            stack.append(OPS[token](a,b))
        else:
            stack.append(controls.get(token,0))
    if len(stack)!=1 or not np.isfinite(stack[0]):
        raise ValueError("表情规则求值失败")
    return max(low,min(high,stack[0]))


def expressions(out,source,part,index,mesh,bindings):
    rules = part["node"]["extras"].get("nyxieDrivers")
    if not rules:
        return
    targets = part["prim"]["targets"]
    if len(targets)!=len(rules):
        raise ValueError("形态键与驱动数量不符")
    deltas = [unpack(source,t["POSITION"]) for t in targets]
    labels, result = [], []
    for tag,values in PRESETS.items():
        factors = [evaluate(rule,values) for rule in rules]
        if not any(factors):
            continue
        delta = sum(w*d for d,w in zip(deltas,factors) if w)
        if np.abs(delta).max()<1e-8:
            continue
        settings = bindings.setdefault(tag,dict(morphTargetBinds=[]))
        if tag in ("happy","angry","surprised","sad","relaxed"):
            settings["overrideMouth"] = "blend"
        if tag in ("happy","surprised"):
            settings.update(overrideBlink="blend",overrideLookAt="blend")
        settings["morphTargetBinds"].append(dict(node=index,index=len(labels),weight=1.))
        labels.append(tag)
        result.append(dict(POSITION=out.acc(delta,limits=True,sparse=True,target=34962)))
    if result:
        mesh.update(weights=[0.]*len(labels),extras=dict(targetNames=labels))
        mesh["primitives"][0]["targets"] = result


def texture_data(source,out):
    for key in ("materials","textures","samplers"):
        if key in source.d:
            out.d[key] = deepcopy(source.d[key])
    for image in source.d["images"]:
        view = source.d["bufferViews"][image["bufferView"]]
        at = view.get("byteOffset",0)
        block = memoryview(source.bin)[at:at+view["byteLength"]]
        out.d["images"].append(dict(image,bufferView=out.view(block)))
    for material in out.d["materials"]:
        # Portable metallic/roughness fallback. The studio-specific velvet
        # sheen shader is not a VRM 1.0 material feature.
        if "extensions" in material:
            material["extensions"].pop("KHR_materials_sheen",None)
            if not material["extensions"]:
                del material["extensions"]


def geometry(out,source,part,pose,ground):
    prim = part["prim"]
    a = prim["attributes"]
    pos = part["positions"]
    norm = unpack(source,a["NORMAL"])
    if "skin" in part:
        ids, weights = part["skin"]
    else:
        pos,norm,ids,weights = pose.transform(pos,norm,unpack(source,a["JOINTS_0"]),
                                             unpack(source,a["WEIGHTS_0"]))
    pos = pos-np.array([0.,ground,0.])
    sizes = np.linalg.norm(norm,axis=1,keepdims=True)
    if not np.isfinite(sizes).all() or (sizes<1e-8).any():
        raise ValueError("法线缺失 "+part["node"]["name"])
    attrs = dict(POSITION=out.acc(pos,target=34962,limits=True),
                 NORMAL=out.acc(norm/sizes,target=34962),
                 JOINTS_0=out.acc(ids,"H",target=34962),WEIGHTS_0=out.acc(weights,target=34962))
    for k in ("TEXCOORD_0","TEXCOORD_1","COLOR_0"):
        if k in a:
            values = unpack(source,a[k])
            if k=="COLOR_0":
                values = np.clip(values,0.,1.)
            attrs[k] = out.acc(values,target=34962)
    tri = unpack(source,prim["indices"]).ravel()
    indices = out.acc(tri,"I" if len(pos)>65535 else "H",target=34963)
    return dict(attributes=attrs,material=prim["material"],indices=indices)


def build(source, pose, parts, fit, author, version):
    doc = dict(asset=dict(version="2.0",generator="Form3D / Nyxie VRM"),
               scene=0, scenes=[dict(nodes=[])], nodes=[], meshes=[], images=[],
               accessors=[], bufferViews=[], extensionsUsed=["VRMC_vrm","VRMC_springBone"])
    out = GLB(doc,bytearray())
    texture_data(source,out)
    ground = float(parts["Shoes"]["positions"][:,1].min())
    human,spring,joints,matrices = pose.hierarchy(doc,fit,ground)
    inv = out.acc(matrices.reshape(-1,16))
    doc["skins"] = [dict(joints=joints,inverseBindMatrices=inv,skeleton=human["hips"]["node"])]
    preset,annotations = {},[]
    for key,part in parts.items():
        name = part["node"]["name"]
        mesh = dict(name=name,primitives=[geometry(out,source,part,pose,ground)])
        index = out.add("nodes",dict(name=name,mesh=out.add("meshes",mesh),skin=0))
        doc["scenes"][0]["nodes"].append(index)
        expressions(out,source,part,index,mesh,preset)
        if key in {"Hair","Ears","Face","Lids","Eyes","Mouth"}:
            annotations.append(dict(node=index,type="thirdPersonOnly"))
    if set(preset)!=set(PRESETS):
        raise ValueError("缺少可用表情 "+str(sorted(set(PRESETS)-set(preset))))
    eye = parts["Eyes"]["positions"].mean(axis=0)-pose.old["Head"]
    look = dict(type="expression",offsetFromHeadBone=[0.,float(eye[1]),float(eye[2])])
    for k in ("HorizontalInner","HorizontalOuter","VerticalDown","VerticalUp"):
        look["rangeMap"+k] = dict(inputMaxValue=35 if k.startswith("Horizontal") else 25,outputScale=1.)
    meta = dict(name="夜希 Nyxie",version=version,authors=[author],
                licenseUrl="https://vrm.dev/licenses/1.0/",avatarPermission="onlyAuthor",
                allowRedistribution=False,modification="allowModification")
    doc["extensions"] = dict(VRMC_springBone=spring,VRMC_vrm=dict(
        specVersion="1.0",meta=meta,humanoid=dict(humanBones=human),
        firstPerson=dict(meshAnnotations=annotations),lookAt=look,expressions=dict(preset=preset)))
    return Binary(doc,out.bin).build()


def export(character=None,version=None,out=None,author=None,plan=False):
    item = registry.status(character,version)
    registry.require_ready(item)
    if item["adapter"]!="nyxie":
        raise ValueError("当前支持夜希演员骨架，需要选择 nyxie 的整模版本")
    if plan and out:
        raise ValueError("预检不写出文件，请移除 --out")
    dest = Path(out).resolve() if out else None
    if not plan and (not dest or dest.suffix.lower()!=".vrm" or dest.exists()):
        raise ValueError("请提供尚不存在的 .vrm 输出路径")
    source = load(item["files"]["runtime"]["path"])
    pose = Pose(source)
    parts = regions(source,pose)
    fit = hair_fit(parts,pose)
    report = dict(character=item["character"],version=item["version"],hair=fit["stats"],
                  colliders=len(fit["colliders"]),humanoid=len(pose.human),meshes=len(parts))
    if plan:
        return dict(report,state="planned")
    raw = build(source,pose,parts,fit,(author or "").strip() or "未署名",item["version"])
    current = registry.status(item["character"],version)
    registry.require_ready(current)
    if current["version"]!=item["version"] or current["files"]["runtime"]!=item["files"]["runtime"]:
        raise ValueError("导出期间播放版本改变，请重新导出")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with dest.open("xb") as fp:
        fp.write(raw)
    return dict(report,state="exported",out=str(dest),bytes=len(raw),expressions=list(PRESETS))
