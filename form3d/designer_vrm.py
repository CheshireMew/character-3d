"""VRM 1.0 export for the two articulated Designer templates.

rig.model supplies an unposed glTF with zero joint rotations and one shared
skin. Work on its private binary copy, including any render-only UV splits.
Neither the project mesh nor its bind pose is changed.
"""
import math

import numpy as np
from scipy.spatial.transform import Rotation

from . import performance
from .glb import Binary, decode
from .glb_space import world
from .validation import fields, require

SIDES = (("left", "L", 1.), ("right", "R", -1.))
DIGITS = ("Thumb", "Index", "Middle", "Ring", "Little")
MTOON = "VRMC_materials_mtoon"
SPRING = "VRMC_springBone"
VRM = "VRMC_vrm"
PERMISSIONS = {
    "avatarPermission": ("onlyAuthor", "onlySeparatelyLicensedPerson", "everyone"),
    "commercialUsage": ("personalNonProfit", "personalProfit", "corporation"),
    "modification": ("prohibited", "allowModification", "allowModificationRedistribution"),
    "creditNotation": ("required", "unnecessary"),
}


def _metadata(scene, info):
    fields(info, "name authors version mtoon allowRedistribution " + " ".join(PERMISSIONS))
    name, authors, version = info.get("name"), info.get("authors"), info.get("version", "1.0")
    require(isinstance(name, str) and name.strip() and isinstance(version, str) and version.strip(),
            "请填写 VRM 角色名称和版本")
    require(isinstance(authors, list) and authors and all(isinstance(a, str) and a.strip() for a in authors),
            "VRM authors 需要至少一位作者的署名")
    require(type(info.get("mtoon", True)) is bool, "mtoon 需要布尔值")
    meta = dict(name=name.strip(), authors=[a.strip() for a in authors], version=version.strip(),
                licenseUrl="https://vrm.dev/licenses/1.0/")
    # Omit unset fields so readers apply the VRM schema defaults. Permission
    # to redistribute the original is independent of modified copies.
    for key, choices in PERMISSIONS.items():
        if key in info:
            require(info[key] in choices, f"无效的 VRM 许可选项 {key}", "mapping", choices=choices)
            meta[key] = info[key]
    if "allowRedistribution" in info:
        require(type(info["allowRedistribution"]) is bool, "allowRedistribution 需要布尔值")
        meta["allowRedistribution"] = info["allowRedistribution"]
    source = (scene["body"].origin or {}).get("credit", {})
    if source.get("url"):
        meta["references"] = [source["url"]]
    if source.get("license"):
        meta["thirdPartyLicenses"] = " ".join([source.get("credit", ""), source["license"]]).strip()
    return meta


def _fingers(side, digit):
    levels = ("Metacarpal", "Proximal", "Distal") if digit == "Thumb" else (
        "Proximal", "Intermediate", "Distal")
    return [side + digit + level for level in levels]


def _humanoid(scene, bones):
    body = (scene["body"].origin or {}) if "body" in scene else {}
    full = body.get("kind") == "body" and "_body" in body
    require(full or body.get("version") == "sick", "VRM 需要 Sick 或原生全身模板", "mapping")
    aliases = body.get("_bones", {})
    ids = {b["name"]: i for i, b in enumerate(bones)}
    human = {}

    def use(key, source, parent=None):
        require(source in ids, "VRM 缺少骨骼 " + key, "mapping")
        bone = ids[source]
        if parent:
            require(bones[bone].get("parent") == bones[human[parent]]["name"],
                    "人形骨骼父子层级不匹配 " + key, "mapping")
        human[key] = bone

    parent = None
    for name in ("hips", "spine", "chest", "neck", "head"):
        use(name, aliases.get(name, name.capitalize()), parent)
        parent = name
    for side, suffix, _ in SIDES:
        if not full:
            use(side + "Eye", "Eye_" + suffix, "head")
        for chain, parent in ((["UpperLeg", "LowerLeg", "Foot"], "hips"),
                              (["UpperArm", "LowerArm", "Hand"], "chest")):
            if not full and chain[0] == "UpperArm":
                use(side + "Shoulder", "Shoulder_" + suffix, parent)
                parent = side + "Shoulder"
            for part in chain:
                use(side + part, aliases.get(side.title() + part, part + "_" + suffix), parent)
                parent = side + part
        if not full:
            use(side + "Toes", "Toe_" + suffix, side + "Foot")
        for digit in DIGITS:
            parent = side + "Hand"
            joints = _fingers(side, digit)
            for i, key in enumerate(joints):
                # The imported thumb uses pre-VRM-1.0 labels for the first two bones.
                source = (f"body_{side.title()}_{digit.lower()}_{i}" if full else
                          digit + ("Proximal", "Intermediate", "Distal")[i] + "_" + suffix)
                use(key, source, parent)
                parent = key
    require(len(set(human.values())) == len(human), "VRM 人形骨骼重复", "mapping")
    return human


def _align(source, target):
    a = source / max(float(np.linalg.norm(source)), 1.e-9)
    b = target / np.linalg.norm(target)
    v = np.cross(a, b)
    require(a @ b > .1, "全身模板的手臂或手指方向异常，无法转换为 T 形姿态", "mapping")
    return Rotation.from_rotvec(v * (math.atan2(np.linalg.norm(v), a @ b)
                                     / max(float(np.linalg.norm(v)), 1.e-12))).as_matrix()


def _pose(bones, human, old, shift):
    """Solve new world transforms from the original world directions, parent first."""
    names = {b["name"]: i for i, b in enumerate(bones)}
    total = len(bones)
    rotations = np.repeat(np.eye(3)[None, ...], total, axis=0)
    pivots = old.copy()
    fixed = set()
    rolls = []
    for side, _, sign in SIDES:
        across = np.array([sign, 0., 0.])
        arm, elbow, wrist = [human[side + k] for k in ("UpperArm", "LowerArm", "Hand")]
        for i, j in ((arm, elbow), (elbow, wrist)):
            rotations[i] = _align(old[j] - old[i], across)
            fixed.add(i)
        # Rotate the index edge towards +Z, putting the thumb in front of the palm.
        index = human[side + "IndexProximal"]
        little = human[side + "LittleProximal"]
        _, dy, dz = old[index] - old[little]
        angle = math.atan2(dy, dz)
        palm = Rotation.from_rotvec([angle, 0., 0.]).as_matrix()
        rotations[wrist] = palm
        fixed.add(wrist)
        if abs(angle) > .4:
            rolls.append((elbow, wrist, angle))
        for digit in DIGITS:
            chain = [human[key] for key in _fingers(side, digit)]
            direction = np.array([sign, 0., float(digit == "Thumb")])
            for k, joint in enumerate(chain):
                # The native distal phalanx shares the last segment's direction.
                distal = names.get(bones[joint]["name"] + "_end")
                if k < 2:
                    v = old[chain[k + 1]] - old[joint]
                elif distal is not None:
                    v = old[distal] - old[joint]
                else:
                    v = old[joint] - old[chain[k - 1]]
                rotations[joint] = _align(palm @ v, direction) @ palm
                fixed.add(joint)
    parents = []
    for i, b in enumerate(bones):
        p = names.get(b.get("parent"))
        parents.append(p)
        if p is None:
            pivots[i] += shift
        else:
            require(p < i, "骨架需按父子顺序排列", "mapping")
            pivots[i] = pivots[p] + rotations[p] @ (old[i] - old[p])
            if i not in fixed:
                rotations[i] = rotations[p]
    return rotations, pivots, parents, rolls


def _skin_matrices(pos, ids, weights, old, new, rotations, rolls):
    """Bake the corrected rest geometry once, keeping all skin weights and IDs."""
    offset = new - np.einsum("nij,nj->ni", rotations, old)
    matrix = np.einsum("nk,nkij->nij", weights, rotations[ids])
    shift = np.einsum("nk,nki->ni", weights, offset[ids])
    for elbow, wrist, angle in rolls:
        # Distribute large palm corrections down the distal forearm. Applying
        # ninety degrees at a single ring would narrow or split the wrist.
        keep = np.sum(weights * ((ids == elbow) | (ids == wrist)), axis=1) > .99999
        if not keep.any():
            continue
        t = (pos[keep, 0] - old[elbow, 0]) / (old[wrist, 0] - old[elbow, 0])
        t = np.clip((t - .32) / .68, 0., 1.)
        turn = Rotation.from_euler("x", angle * t * t * (3. - 2. * t)).as_matrix()
        matrix[keep] = turn @ rotations[elbow]
        shift[keep] = new[wrist] - matrix[keep] @ old[wrist]
    return matrix, shift


def _bake(gl, bones, human):
    d = gl.d
    nodes = d["nodes"]
    skin = d["skins"][0]
    require(skin["joints"] == list(range(len(bones))) and
            all(nodes[i].get("name") == b["name"] for i, b in enumerate(bones)),
            "GLB 蒙皮关节与工程不一致", "mapping")
    old = world([b["head_mm"] for b in bones]) * .001
    feet = old[[human["leftFoot"], human["rightFoot"]]]
    shift = -feet.mean(0)
    # Ground the visible sole, not the ankle. Ignore free hair below the body.
    floor = [d["accessors"][p["attributes"]["POSITION"]]["min"][1]
             for m in d["meshes"] if m["name"] in ("body", "socks", "shoes") or m["name"].startswith("wear.shoes")
             for p in m["primitives"]]
    require(floor, "找不到脚底网格", "mapping")
    shift[1] = -min(floor)
    rotations, new, parents, rolls = _pose(bones, human, old, shift)
    for i, parent in enumerate(parents):
        nodes[i]["translation"] = (new[i] - (new[parent] if parent is not None else 0.)).tolist()
    # Column-major MAT4 with identity rest axes, as in rig.model.
    gl.values(skin["inverseBindMatrices"], 16)[:, 12:15] = -new
    for mesh in d["meshes"]:
        for primitive in mesh["primitives"]:
            attrs = primitive["attributes"]
            pos = gl.values(attrs["POSITION"], 3)
            matrix = None
            if "JOINTS_0" in attrs:
                ids = gl.values(attrs["JOINTS_0"], 4)
                weights = gl.values(attrs["WEIGHTS_0"], 4)
                ids[weights == 0] = 0
                matrix, delta = _skin_matrices(pos, ids, weights, old, new, rotations, rolls)
                pos[:] = np.einsum("nij,nj->ni", matrix, pos) + delta
            else:
                pos += shift
            d["accessors"][attrs["POSITION"]].update(min=pos.min(0).tolist(), max=pos.max(0).tolist())
            for key in ("NORMAL", "TANGENT"):
                if key not in attrs:
                    continue
                v = gl.values(attrs[key], 4 if key == "TANGENT" else 3)[:, :3]
                if matrix is not None:
                    v[:] = np.einsum("nij,nj->ni", matrix, v)
                norm = np.linalg.norm(v, axis=1)
                v[norm < 1.e-8] = [0., 1., 0.] if key == "NORMAL" else [1., 0., 0.]
                v[norm >= 1.e-8] /= norm[norm >= 1.e-8, None]
            if matrix is not None:
                for target in primitive.get("targets", []):
                    for key, ref in target.items():
                        v = gl.values(ref, 3)
                        v[:] = np.einsum("nij,nj->ni", matrix, v)
                        if key == "POSITION":
                            d["accessors"][ref].update(min=v.min(0).tolist(), max=v.max(0).tolist())
    return old, rotations


def _expressions(d, design):
    targets = {}
    for i, node in enumerate(d["nodes"]):
        if "mesh" not in node:
            continue
        mesh = d["meshes"][node["mesh"]]
        for j, key in enumerate(mesh.get("extras", {}).get("targetNames", [])):
            targets[key] = (i, j)
    presets = {"happy", "angry", "sad", "relaxed", "surprised", "neutral",
               "aa", "ih", "ou", "ee", "oh", "blink", "blinkLeft", "blinkRight",
               "lookLeft", "lookRight", "lookUp", "lookDown"}
    aliases = {"blink.L": "blinkLeft", "blink.R": "blinkRight", "smile": "happy",
               "surprise": "surprised"}
    authored = design.get("expressions", {})
    standard, custom = {}, {}

    def expression(names):
        mix = {}
        for name in names:
            for target, amount in authored[name]["bind"].items():
                require(target in targets, "表情缺少导出的形态键 " + target, "mapping")
                mix[target] = min(1., mix.get(target, 0.) + amount)
        return dict(morphTargetBinds=[dict(node=targets[k][0], index=targets[k][1], weight=w)
                                      for k, w in mix.items() if w > 0])

    for name in authored:
        data = expression([name])
        if not data["morphTargetBinds"]:
            continue
        if name in presets:
            standard[name] = data
        else:
            # Preserve user expression names and expose the native aliases too.
            custom[name] = data
            short = name.removeprefix("head.")
            alias = aliases.get(short, short)
            if alias in presets:
                standard.setdefault(alias, data)
    for name, keys in (("happy", ("smile.L", "smile.R")), ("surprised", ("surprise.L", "surprise.R")),
                       ("lookLeft", ("lookOut.L", "lookIn.R")), ("lookRight", ("lookOut.R", "lookIn.L"))):
        if name not in standard and all(k in authored for k in keys):
            standard[name] = expression(keys)
    return {key: table for key, table in (("preset", standard), ("custom", custom)) if table}


def _eyes(scene, old, human):
    bone = "leftEye" in human
    if bone:
        center = old[[human["leftEye"], human["rightEye"]]].mean(0)
    else:
        center = world([scene["head.iris." + k].bounds.mean(0) for k in ("L", "R")]).mean(0) * .001
    gaze = dict(type="bone" if bone else "expression", offsetFromHeadBone=(center - old[human["head"]]).tolist())
    for key, degrees, scale in (("HorizontalInner", 70., 9.), ("HorizontalOuter", 80., 14.),
                                ("VerticalUp", 45., 9.), ("VerticalDown", 55., 11.)):
        gaze["rangeMap" + key] = dict(inputMaxValue=degrees, outputScale=scale if bone else 1.)
    return gaze


def _springs(d, design, rotations):
    spec = performance.drivers(design)
    if not spec.get("enabled", True) or not spec["springs"]:
        return None
    ids = {n["name"]: i for i, n in enumerate(d["nodes"]) if "mesh" not in n}
    colliders, groups, springs = [], {}, []
    for source in spec["colliders"]:
        node = ids[source["node"]]
        data = dict(offset=(rotations[node] @ source.get("offset", [0., 0., 0.])).tolist(),
                    radius=source["radius"])
        if "tail" in source:
            data["tail"] = (rotations[node] @ source["tail"]).tolist()
        colliders.append(dict(node=node, shape={"capsule" if "tail" in source else "sphere": data}))
    pending = {link["node"]: link for link in spec["springs"]}
    children = {link["child"] for link in pending.values() if "child" in link}
    roots = [name for name in pending if name not in children]
    for name in roots:
        source = pending[name]
        used = tuple(source["colliders"])
        chain = dict(name=name, joints=[])
        if source.get("center"):
            chain["center"] = ids[source["center"]]
        if used:
            chain["colliderGroups"] = [groups.setdefault(used, len(groups))]
        while name in pending:
            link = pending.pop(name)
            require(tuple(link["colliders"]) == used and link.get("center") == source.get("center"),
                    "同一 VRM 弹簧链需要共用碰撞组和参考骨骼")
            force = np.asarray(link.get("gravity", [0., 0., 0.]), float)
            power = float(np.linalg.norm(force))
            direction = (force / power).tolist() if power else [0., -1., 0.]
            i = ids[name]
            chain["joints"].append(dict(node=i, hitRadius=link.get("radius", 0.),
                                        stiffness=link.get("stiffness", 1.), dragForce=link.get("drag", .4),
                                        gravityPower=power, gravityDir=direction))
            if "child" in link:
                name = link["child"]
                end = ids[name]
            else:
                end = len(d["nodes"])
                d["nodes"][i].setdefault("children", []).append(end)
                d["nodes"].append(dict(name=name + "_terminal", translation=(rotations[i] @ link["tail"]).tolist()))
                break
        chain["joints"].append(dict(node=end))
        springs.append(chain)
    require(not pending, "发骨存在无效环路", "mapping")
    extension = dict(specVersion="1.0", springs=springs)
    if colliders:
        extension["colliders"] = colliders
    if groups:
        extension["colliderGroups"] = [dict(name="Collision " + str(i + 1), colliders=list(key))
                                        for key, i in groups.items()]
    return extension


def _toon(d):
    # MToon 1.0 ignores COLOR_0. Keep glTF PBR for vertex-painted faces, hair
    # streaks and procedural fabric, and for materials relying on metal/ORM.
    tinted = {p["material"] for m in d["meshes"] for p in m["primitives"]
              if "COLOR_0" in p["attributes"]}
    count = 0
    for i, m in enumerate(d["materials"]):
        base = m.get("pbrMetallicRoughness", {})
        if (i in tinted or base.get("metallicFactor", 0.) > .01 or "metallicRoughnessTexture" in base
                or "occlusionTexture" in m or "normalTexture" in m):
            continue
        color = np.asarray(base.get("baseColorFactor", [1., 1., 1., 1.]))[:3]
        data = dict(specVersion="1.0", shadeColorFactor=(color * [.73, .66, .78]).tolist(),
                    shadingShiftFactor=-.07, shadingToonyFactor=.78, giEqualizationFactor=.84)
        if "baseColorTexture" in base:
            data["shadeMultiplyTexture"] = dict(base["baseColorTexture"])
        m.setdefault("extensions", {})[MTOON] = data
        count += 1
    return count


def avatar(raw, scene, design, meta):
    """Convert an unposed rig.model GLB into a self-contained VRM 1.0 avatar."""
    bones = performance.skeleton(scene)
    human = _humanoid(scene, bones)
    metadata = _metadata(scene, meta)
    gl = decode(raw)
    d = gl.d
    require(len(d.get("skins", [])) == 1 and not d.get("animations"),
            "请使用单套骨架的静态绑定姿态导出 VRM")
    gl.bin = bytearray(gl.bin[:d["buffers"][0]["byteLength"]])
    old, rotations = _bake(gl, bones, human)
    head = ("face", "head", "scalp")
    annotations = [dict(node=i, type="thirdPersonOnly") for i, n in enumerate(d["nodes"])
                   if "mesh" in n and (n["name"] in head or n["name"].startswith(("head.", "hair.")))]
    ext = d.setdefault("extensions", {})
    ext[VRM] = dict(specVersion="1.0", meta=metadata, lookAt=_eyes(scene, old, human),
                    humanoid=dict(humanBones={key: dict(node=i) for key, i in human.items()}),
                    expressions=_expressions(d, design), firstPerson=dict(meshAnnotations=annotations))
    spring = _springs(d, design, rotations)
    if spring:
        ext[SPRING] = spring
    tags = [*d.get("extensionsUsed", []), *ext]
    if meta.get("mtoon", True) and _toon(d):
        tags.append(MTOON)
    d["extensionsUsed"] = list(dict.fromkeys(tags))
    return Binary(d, gl.bin).build()
