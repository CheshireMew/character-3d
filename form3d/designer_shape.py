"""Smooth, shared rest-space maps for the Form3D and Sick templates.

The same function moves a point on the body, a garment, a joint and a posed
expression endpoint. It has no per-vertex state and never edits the source.
"""

from dataclasses import replace
from functools import lru_cache
from copy import deepcopy

import numpy as np

from .validation import require
from .performance import skeleton


_FACE = (
    ("face.lowerLength", "轮廓", "下半脸长度"),
    ("face.cheekRound", "轮廓", "两颊圆润度"),
    ("face.midLength", "轮廓", "面中长度"),
    ("face.cheekbones", "轮廓", "颧骨宽度"),
    ("face.cheekDepth", "轮廓", "脸颊前后"),
    ("face.jawAngle", "下颌", "下颌转折高低"),
    ("face.jawTaper", "下颌", "下颌收窄"),
    ("face.chinRound", "下颌", "下巴圆弧"),
    ("face.chinWidth", "下颌", "下巴尖宽"),
    ("face.chinDepth", "下颌", "下巴前突"),
    ("face.chinLength", "下颌", "下巴长度"),
    ("face.noseHeight", "鼻子", "鼻尖高低"),
    ("face.noseWidth", "鼻子", "鼻翼宽度"),
    ("face.noseDepth", "鼻子", "鼻尖前突"),
    ("face.bridge", "鼻子", "鼻梁高度"),
    ("eyes.height", "眼形", "眼睛高低"),
    ("eyes.openness", "眼形", "眼眶纵向比例"),
    ("eyes.sweep", "眼形", "眼梢走向"),
    ("eyes.innerLift", "眼形", "内眼角高低"),
    ("eyes.browHeight", "眉毛", "眉毛高低"),
    ("eyes.browHead", "眉毛", "眉头高低"),
    ("eyes.browTail", "眉毛", "眉尾高低"),
    ("eyes.browArch", "眉毛", "眉峰弧度"),
    ("eyes.browAsymmetry", "眉毛", "左右挑眉"),
    ("mouth.height", "嘴形", "嘴巴高低"),
    ("mouth.curve", "嘴形", "嘴角上扬"),
    ("mouth.fullness", "嘴形", "唇部厚度"),
    ("mouth.smileArc", "嘴形", "微笑弧度"),
    ("mouth.smirk", "嘴形", "左右偏笑"),
    ("mouth.spread", "嘴形", "唇角间距"),
)

_PORTRAIT = (
    ("body.headSize", "比例", "头部大小"),
    ("body.neckLength", "肩颈", "颈长"),
    ("body.neckWidth", "肩颈", "颈宽"),
    ("body.shoulders", "肩颈", "肩宽"),
)

_UNIFORM = dict(id="body.scale", group="body", section="比例", label="全身等比缩放",
                min=65, max=165, step=.01, default=100, unit="%")

_BODY = (
    ("body.height", "比例", "身高"),
    ("body.legLength", "比例", "腿身比"),
    *_PORTRAIT,
    ("body.chest", "躯干", "胸廓宽度"),
    ("body.chestDepth", "躯干", "胸廓厚度"),
    ("body.armLength", "手臂", "臂长"),
    ("body.elbow", "手臂", "上臂比例"),
    ("body.upperArm", "手臂", "上臂围"),
    ("body.forearm", "手臂", "前臂围"),
    ("body.handSize", "手臂", "手掌大小"),
    ("body.knee", "腿部", "膝盖高低"),
    ("body.stance", "腿部", "腿间距"),
    ("body.thigh", "腿部", "大腿围"),
    ("body.calf", "腿部", "小腿围"),
    ("body.footSize", "足部", "脚长"),
    ("body.footWidth", "足部", "脚宽"),
)


def _head(scene):
    owners = [p for p in scene.values() if (p.origin or {}).get("kind") == "head" and "_anatomy" in p.origin
              or (p.origin or {}).get("version") in ("sick", "sick-head") and p.origin.get("region") == "face"]
    if len(owners) != 1:
        return None, set()
    owner = owners[0]
    names = {owner.name} | {p.name for p in scene.values() if (p.origin or {}).get("parent") == owner.name
                            and p.origin.get("kind") in ("eye", "mouth")}
    return (None, set()) if any(scene[k].locked for k in names) else (owner, names)


def _anchors(scene):
    bodies = [p for p in scene.values() if "_body" in (p.origin or {})
              or (p.origin or {}).get("version") in ("sick", "siroino") and p.origin.get("region") == "body"]
    if len(bodies) != 1:
        return None
    o = bodies[0].origin
    native = "_body" in o
    aliases = o.get("_bones" if native else "_original_bones", {})
    rig = {b["name"]: np.asarray(b["head_mm"]) for b in skeleton(scene)}
    marks = {}
    for key, name in (("foot", "Foot"), ("knee", "LowerLeg"), ("hip", "UpperLeg"),
                      ("shoulder", "UpperArm"), ("elbow", "LowerArm"), ("wrist", "Hand"),
                      ("chest", "Chest"), ("neck", "Neck"), ("head", "Head")):
        if key in ("chest", "neck", "head"):
            source = name.lower() if native else name
        else:
            source = "Left" + name if native else name + "_L"
        bone = aliases.get(source)
        if bone not in rig:
            return None
        marks[key] = rig[bone]
    return marks


def sections(scene, existing):
    head, _ = _head(scene)
    if head is not None:
        spec = head.origin.get("_anatomy", {})
        for row in _FACE:
            group = row[0].split(".")[0]
            if row[0] in existing or spec.get(group) is False:
                continue
            yield row
    # A shared coordinate map must not move a locked attachment or unrelated
    # characters. Unregistered Blender imports retain their authored keys.
    if any(p.locked for p in scene.values()):
        return
    anchors = _anchors(scene)
    if anchors:
        table = _BODY
    elif head and "_portrait" in head.origin and {"body", "top", "scalp"} <= scene.keys():
        table = _PORTRAIT
    else:
        return
    for row in table:
        if row[0] not in existing and (row[0] != "body.headSize" or head is not None):
            yield row


def controls(scene, existing):
    rows = [dict(id=key, group=key.split(".")[0], section=section, label=label,
                 min=-100, max=100, step=1, default=0, unit="%")
            for key, section, label in sections(scene, existing)]
    if any(r["id"] == "body.height" for r in rows) and _scalable(scene):
        rows.insert(0, dict(_UNIFORM))
    return rows


def _scalable(scene):
    body = scene.get("body")
    if not body or any(p.locked or p.guide is not None for p in scene.values()):
        return False
    info = body.origin or {}
    if "_body" in info:
        return "head" in scene and "_anatomy" in (scene["head"].origin or {})
    return info.get("version") == "sick" and "face" in scene


def _ease(a, lo, hi):
    t = np.clip((a - lo) / (hi - lo), 0., 1.)
    return t * t * (3. - 2. * t)


def _face_map(head, value):
    o = head.origin
    if "_anatomy" in o:
        spec = o["_anatomy"]
        offset = spec["center_mm"]
        scale = np.array([spec.get("width_mm", 164) / 164, spec.get("depth_mm", 178) / 178,
                          spec.get("height_mm", 218) / 218])
        chin, mouth, nose, eye = -101., -75.65, -48., -21.15
        brow = eye + (spec.get("eyes") or {}).get("height_mm", 22.) / scale[2] * 1.13
    else:
        offset = o.get("offset_mm", [0, 0, 0])
        scale = o.get("scale", 1.)
        chin, mouth, nose, eye, brow = 1082., 1106., 1131., 1156., 1186.

    # Evaluate broad silhouette changes *after* local feature edits. Translation
    # across the lower face preserves lip spacing and the chin transition even
    # at short proportions. Leave the neck and its shared ring completely fixed.
    shape = any(value[key] for key in ("face.lowerLength", "face.cheekRound", "face.jawTaper", "face.chinRound"))
    orbit = any(value[key] for key in ("eyes.openness", "eyes.sweep", "eyes.browArch", "eyes.browAsymmetry"))
    lips = any(value[key] for key in ("mouth.smileArc", "mouth.smirk", "mouth.spread"))

    def silhouette(vertices):
        if not (shape or orbit or lips):
            return vertices
        x, y, z = ((vertices - offset) / scale).T
        ax = np.abs(x)
        facial = _ease(-y, 18., 53.)
        diff = np.zeros_like(vertices)
        dx, dy, dz = diff.T
        if orbit:
            # One continuous field for the eyelid, iris, lash and surrounding
            # face. The far side of the head and the nose bridge are excluded.
            gate = _ease(ax, 1, 17) * (1 - _ease(ax, 56, 79))
            vertical = z - eye
            # End the falloff above the nose instead of letting a long
            # Gaussian tail nudge the teeth and lip vertices in a vowel pose.
            gate *= _ease(vertical, -27, -16)
            orbit_scale = .32 * value["eyes.openness"] * 14 * np.tanh(vertical / 14)
            outer = 5.4 * value["eyes.sweep"] * np.tanh((ax - 35) / 18)
            dz += gate * (orbit_scale + outer) * np.exp(-(vertical / 19)**2)
            peak = 5.7 * value["eyes.browArch"] * (np.exp(-((ax - 36) / 17)**2) - .4)
            left = 4.7 * value["eyes.browAsymmetry"] * np.tanh(x / 22)
            dz += gate * (peak + left) * np.exp(-((z - brow) / 15)**2)
        if lips:
            radius = 11.5 if "_anatomy" in o else 8.
            area = np.exp(-((z - mouth) / 15)**2) * (1 - _ease(ax, 1.3*radius, 3.3*radius))
            smile = 4. * value["mouth.smileArc"] * (.78 - np.exp(-(x/radius)**2))
            lean = 2.35 * value["mouth.smirk"] * np.tanh(x/radius)
            dz += area * (smile + lean)
            dx += area * .34 * value["mouth.spread"] * x
        if shape:
            lower = _ease(eye - z, 6., eye - chin)
            jaw = _ease(nose + 9 - z, 0., nose - chin)
            cheek = np.exp(-((z - nose + 5.) / 34.)**2) * _ease(ax, 5., 43.)
            dx += x * (.092 * value["face.cheekRound"] * cheek - .24 * value["face.jawTaper"] * jaw)
            dy -= 2. * value["face.cheekRound"] * cheek
            dz -= 11.5 * value["face.lowerLength"] * lower
            arc = 5.2 * np.exp(-(x/19.)**2) - 2.4
            dz += value["face.chinRound"] * arc * np.exp(-((z - chin) / 18.)**2)
        return vertices + diff * facial[:, None] * scale

    def move(vertices):
        x, y, z = ((vertices - offset) / scale).T
        ax = np.abs(x)
        front = _ease(-y, 27, 64)
        diff = np.zeros_like(vertices)
        dx, dy, dz = diff.T

        def spot(cx, cz, width, height):
            # Compact smooth falloff leaves the scalp, throat and seams fixed.
            distance = ((ax - cx) / width)**2 + ((z - cz) / height)**2
            return np.maximum(1 - distance, 0.)**3

        if value["face.midLength"]:
            dz -= 3.2 * value["face.midLength"] * spot(0, (nose + mouth) / 2, 79, 42)
        if value["face.cheekbones"]:
            dx += 4. * value["face.cheekbones"] * np.sign(x) * spot(56, nose + 2, 44, 41)
        if value["face.cheekDepth"]:
            dy -= 3.3 * value["face.cheekDepth"] * spot(41, nose - 4, 32, 32)
        if value["face.jawAngle"]:
            dz += 3.6 * value["face.jawAngle"] * spot(47, mouth + 2, 34, 31)
        if value["face.chinWidth"]:
            dx += .22 * value["face.chinWidth"] * x * spot(0, chin + 5, 42, 19)
        if value["face.chinDepth"]:
            dy -= 3.2 * value["face.chinDepth"] * spot(0, chin + 4, 45, 23)
        if value["face.chinLength"]:
            dz -= 2.8 * value["face.chinLength"] * spot(0, chin, 44, 22)
        if value["face.noseHeight"]:
            dz += 3.25 * value["face.noseHeight"] * spot(0, nose, 25, 21)
        if value["face.noseDepth"]:
            dy -= 3.5 * value["face.noseDepth"] * spot(0, nose, 18, 17)
        if value["face.noseWidth"]:
            dx += .34 * value["face.noseWidth"] * x * spot(0, nose - 1, 21, 19)
        if value["face.bridge"]:
            dy -= 2.35 * value["face.bridge"] * spot(0, nose + 14, 16, 25)
        if value["eyes.height"]:
            dz += 3.9 * value["eyes.height"] * _ease(z, eye - 38, eye - 12) * (
                1 - _ease(z, eye + 20, eye + 52)) * (1 - _ease(ax, 56, 82))
        if value["eyes.innerLift"]:
            dz += 2.6 * value["eyes.innerLift"] * spot(14, eye, 19, 22)
        if value["eyes.browHeight"]:
            dz += 3.1 * value["eyes.browHeight"] * spot(34, brow, 57, 13)
        if value["eyes.browHead"]:
            dz += 2.6 * value["eyes.browHead"] * spot(17, brow, 24, 13)
        if value["eyes.browTail"]:
            dz += 2.6 * value["eyes.browTail"] * spot(52, brow, 24, 13)
        if value["mouth.height"]:
            dz += 3.2 * value["mouth.height"] * spot(0, mouth, 47, 24)
        if value["mouth.curve"]:
            dz += 2.1 * value["mouth.curve"] * spot(12, mouth, 14, 16) * _ease(ax, 0, 9)
        if value["mouth.fullness"]:
            dz += .24 * value["mouth.fullness"] * (z - mouth) * spot(0, mouth, 26, 16)
        return silhouette(vertices + diff * front[:, None] * scale)

    return move


def _portrait_map(head, value):
    center = np.asarray(head.origin["_anatomy"]["center_mm"])
    pivot = center + [0, 13.35, -117.72]

    def move(vertices, attached=False):
        z = vertices[:, 2] - center[2]
        raised = np.ones_like(z) if attached else _ease(z, -150, -118)
        base = vertices - pivot
        diff = .105 * value["body.headSize"] * base * raised[:, None]
        diff[:, 2] += 8 * value["body.neckLength"] * raised
        neck = _ease(z, -148, -123) * (1 - _ease(z, -115, -91)) * (1 - _ease(np.abs(base[:, 1]), 30, 48))
        diff[:, :2] += .105 * value["body.neckWidth"] * base[:, :2] * neck[:, None]
        if not attached:
            diff[:, 0] += .17 * value["body.shoulders"] * base[:, 0] * (1 - _ease(z, -212, -155))
        return vertices + diff

    return move


def _body_map(marks, value):
    """A continuous displacement in the rest T pose, driven by actual joints."""
    ankle, knee, hip, shoulder, elbow, wrist, chest, neck, head = (
        marks[k] for k in ("foot", "knee", "hip", "shoulder", "elbow", "wrist", "chest", "neck", "head"))
    sx, ex, wx = (j[0] - head[0] for j in (shoulder, elbow, wrist))
    az, kz, hz, sz, nz, top = (j[2] for j in (ankle, knee, hip, shoulder, neck, head))
    reach, leg, trunk = wx - sx, hz - az, sz - hz
    length = .105 * (top - az) * value["body.height"]
    split = .115 * trunk * value["body.legLength"]
    leg_move = length * leg / (leg + trunk) + split
    height_arm = .075 * value["body.height"]
    nudge = .18 * (top - nz) * value["body.neckLength"]
    skull = .14 * value["body.headSize"]

    def move(vertices, attached=False):
        if attached:
            return vertices + (vertices - head) * skull + [0., 0., length + nudge]
        x, y, z = vertices.T
        dx = x - head[0]
        ax, sign = abs(dx), np.sign(dx)
        diff = np.zeros_like(vertices)
        out, away, up = diff.T
        if length or split:
            up += leg_move * _ease(z, az, hz) + (length - leg_move) * _ease(z, hz, sz)
        if value["body.knee"]:
            up += .047 * leg * value["body.knee"] * _ease(z, az, kz) * (1 - _ease(z, kz, hz))
        if value["body.stance"]:
            out += .14 * (hip[0] - head[0]) * value["body.stance"] * np.tanh(dx / (leg * .04)) * (
                1 - _ease(z, hz - leg * .13, hz + leg * .18))
        if value["body.thigh"] or value["body.calf"]:
            # Native legs share a central crotch. Keep its centre fixed as
            # the two sides widen or narrow about their own bone axes.
            thigh = _ease(z, kz, kz + .20 * leg) * (1 - _ease(z, hz - .12 * leg, hz + .06 * leg))
            calf = _ease(z, az, az + .22 * leg) * (1 - _ease(z, kz - .12 * leg, kz))
            amount = .11 * (value["body.thigh"] * thigh + value["body.calf"] * calf)
            out += amount * (dx - np.tanh(dx / (leg * .025)) * (hip[0] - head[0]))
            away += amount * (y - knee[1])
        if value["body.footSize"] or value["body.footWidth"]:
            foot = 1 - _ease(z, az - leg * .05, az + leg * .09)
            away += .14 * value["body.footSize"] * foot * (y - ankle[1])
            out += .14 * value["body.footWidth"] * foot * (dx - sign * (ankle[0] - head[0]))
        if value["body.chest"] or value["body.chestDepth"]:
            rib = (_ease(z, hz + .21 * trunk, sz - .17 * trunk)
                   * (1 - _ease(z, sz - .12 * trunk, nz + .1 * trunk))
                   * (1 - _ease(ax, sx * .75, sx + .20 * reach)))
            out += .10 * value["body.chest"] * rib * dx
            away += .12 * value["body.chestDepth"] * rib * (y - chest[1])
        # In a T pose a flared skirt can be wider than the shoulder joints.
        # Keep the arm field above the waist, tapering lower on long sleeves.
        band = np.maximum(_ease(z, hz + .52 * trunk, sz - .14 * trunk),
                          _ease(ax, sx + .12 * reach, sx + .32 * reach) * _ease(z, hz, hz + .33 * trunk))
        if value["body.shoulders"]:
            out += .145 * sx * value["body.shoulders"] * band * (1 - _ease(z, sz + .11 * trunk, top)) * np.tanh(dx / (.69 * sx))
        if value["body.armLength"] or height_arm or value["body.elbow"]:
            out += sign * reach * band * ((.135 * value["body.armLength"] + height_arm) * _ease(ax, sx, wx)
                                   + .057 * value["body.elbow"] * _ease(ax, sx, ex) * (1 - _ease(ax, ex, wx)))
        if value["body.upperArm"] or value["body.forearm"]:
            arm = (_ease(ax, sx + .045 * reach, sx + .19 * reach) * (1 - _ease(ax, ex - .18 * reach, ex)))
            lower = _ease(ax, ex - .02 * reach, ex + .14 * reach) * (1 - _ease(ax, wx - .18 * reach, wx))
            thickness = .13 * band * (value["body.upperArm"] * arm + value["body.forearm"] * lower)
            up += thickness * np.clip(z - sz, -.18 * reach, .18 * reach)
            away += thickness * (y - shoulder[1])
        if value["body.handSize"]:
            palm = .155 * value["body.handSize"] * _ease(ax, wx - .06 * reach, wx + .05 * reach)
            out += palm * (dx - sign * wx)
            up += palm * (z - wrist[2])
            away += palm * (y - wrist[1])
        if nudge or skull or value["body.neckWidth"]:
            central = 1 - _ease(ax, sx * .75, sx * 1.45)
            head_blend = _ease(z, nz + .05 * (top - nz), top - .30 * (top - nz))
            up += nudge * head_blend * central
            diff += (vertices - head) * (skull * head_blend * central)[:, None]
            if value["body.neckWidth"]:
                neck_band = _ease(z, sz, nz + .38 * (top - nz)) * (1 - _ease(z, top - .3 * (top - nz), top))
                diff[:, :2] += (vertices - head)[:, :2] * (.13 * value["body.neckWidth"] * neck_band * central)[:, None]
        return vertices + diff

    return move


@lru_cache(maxsize=6)
def _active(part):
    return np.nonzero(np.any(part.morphs != 0, axis=2))


def _transport(part, base, move):
    """Move both endpoints of a morph, including the closed-lid destination."""
    v = move(part.v)
    if np.array_equal(v, part.v):
        return part
    o = dict(part.origin or {})
    frames = part.morphs
    if frames is not None:
        rows, idx = _active(base)
        frames = frames.copy()
        endpoints = part.v[idx] + frames[rows, idx]
        # Preserve even sub-micron source deltas outside the edited region.
        frames[rows, idx] += (move(endpoints) - endpoints) - (v[idx] - part.v[idx])
    if "_shape" in o:
        o["_shape"] = (move(part.v + np.asarray(o["_shape"])) - v).tolist()
    if "_shapes" in o:
        o["_shapes"] = {name: (move(part.v + np.asarray(shape)) - v).tolist()
                        for name, shape in o["_shapes"].items()}
    if o.get("kind") == "hand" and "wrist_mm" in o:
        o["wrist_mm"] = move(np.array([o["wrist_mm"]], dtype=float))[0].tolist()
        o["joints_mm"] = {name: move(np.array(points, dtype=float)).tolist()
                          for name, points in o["joints_mm"].items()}
    return replace(part, v=v, origin=o, morphs=frames)


def _anchor(head, body_map):
    """Give hair and accessories the transformed frame without altering the recipe."""
    info = head.origin
    if "_designer_head" in info:
        source = info["_designer_head"]
        center, scale = np.asarray(source["origin"]), source["scale"]
    elif "_anatomy" in info:
        spec = info["_anatomy"]
        center = np.asarray(spec["center_mm"], dtype=float)
        scale = spec.get("height_mm", 218.) / 218.
    else:
        center = np.asarray(info["offset_mm"]) + np.array([0., -12., 1185.]) * info["scale"]
        scale = .985 * info["scale"]
    samples = np.array([center, center + [0., 0., scale]])
    new = body_map(samples, True)
    if np.array_equal(new, samples):
        return head
    frame = dict(origin=new[0].tolist(), scale=float(np.linalg.norm(new[1] - new[0])))
    return replace(head, origin=dict(info, _designer_head=frame))


def scale_scene(scene, design, percent):
    """Apply the final similarity transform once, after generated accessories.

    Stored recipes remain in source coordinates. All visible and posed points
    use the same foot-level pivot. Offsets and distances have no translation.
    """
    require(type(percent) in (int, float) and _UNIFORM["min"] <= percent <= _UNIFORM["max"],
            "全身等比缩放超出范围", "range", control=_UNIFORM["id"])
    if percent == 100:
        return scene, design
    head, _ = _head(scene)
    require(_scalable(scene) and head and _anchors(scene),
            "全身缩放需要完整且未锁定的全身模板", "mapping")
    body = scene["body"]
    info = body.origin
    center = info["_body"].get("origin_mm", [0., 0., 0.]) if "_body" in info else info.get("offset_mm", [0., 0., 0.])
    pivot = np.array([center[0], center[1], body.v[:, 2].min()])
    ratio = percent / 100.

    def point(x, attached=False):
        return (np.asarray(x) - pivot) * ratio + pivot

    def vector(x):
        return (np.asarray(x) * ratio).tolist()

    def driver(row):
        adjusted = dict(row)
        for name in ("offset", "tail"):
            if name in row:
                adjusted[name] = vector(row[name])
        if "radius" in row:
            adjusted["radius"] = row["radius"] * ratio
        return adjusted

    output = {}
    for name, part in scene.items():
        origin = dict(part.origin or {})
        if "_rig" in origin:
            origin["_rig"] = [dict(b, **{k: point(b[k]).tolist() for k in ("head_mm", "tail_mm") if k in b})
                              for b in origin["_rig"]]
        if "_shape" in origin:
            origin["_shape"] = vector(origin["_shape"])
        if "_shapes" in origin:
            origin["_shapes"] = {k: vector(v) for k, v in origin["_shapes"].items()}
        if "wrist_mm" in origin and origin.get("kind") == "hand":
            origin["wrist_mm"] = point(origin["wrist_mm"]).tolist()
            origin["joints_mm"] = {k: point(v).tolist() for k, v in origin["joints_mm"].items()}
        for group in ("_strand_springs", "_strand_colliders"):
            if group in origin:
                origin[group] = [driver(row) for row in origin[group]]
        frames = None if part.morphs is None else part.morphs * ratio
        output[name] = replace(part, v=point(part.v), morphs=frames, origin=origin)
    output[head.name] = _anchor(output[head.name], point)
    if not design:
        return output, design
    adjusted = deepcopy(design)
    for target in adjusted.get("targets", {}).values():
        if "deltas" in target:
            target["deltas"] = {k: vector(v) for k, v in target["deltas"].items()}
    for pose in adjusted.get("poses", {}).values():
        if "translate" in pose:
            pose["translate"] = {k: vector(v) for k, v in pose["translate"].items()}
    for group in adjusted.get("drivers", {}).values():
        for key in ("colliders", "springs"):
            if key in group:
                group[key] = [driver(row) for row in group[key]]
    return output, adjusted


def deform(base, scene, values, existing, guard):
    from collections import defaultdict

    amounts = defaultdict(float)
    for key, _, label in sections(base, existing):
        amount = values.get(key, 0)
        require(type(amount) in (int, float) and -100 <= amount <= 100,
                f"{label} 超出范围", "limit", control=key)
        if amount:
            amounts[key] = amount / 100
    face_change = any(not k.startswith("body.") for k in amounts)
    body_change = any(k.startswith("body.") for k in amounts)
    if not amounts:
        return scene
    head, names = _head(scene)
    face_map = _face_map(head, amounts) if face_change else None
    body_map = None
    if body_change:
        marks = _anchors(scene)
        body_map = _body_map(marks, amounts) if marks else _portrait_map(head, amounts)
    result = dict(scene)
    for name, part in scene.items():
        if (part.origin or {}).get("_default_outfit"):
            # Rebuilt from the final body surface, never transformed twice.
            continue
        local = face_map if name in names else None
        if not local and not body_map:
            continue
        o = part.origin or {}
        attached = name in names or o.get("region") in ("hair", "scalp") or name in ("hair.front", "hair.back", "scalp")

        def move(vertices):
            if local:
                vertices = local(vertices)
            return body_map(vertices, attached) if body_map else vertices

        changed = _transport(part, base[name], move)
        if changed is not part:
            # Use the unmodified baseline: an initially degenerate seam can
            # gain a small area during a shape-key pass before this map runs.
            guard(base[name], changed)
            result[name] = changed
    if head and body_map:
        result[head.name] = _anchor(result[head.name], body_map)
    rig = skeleton(scene)
    if body_map and rig:
        owner = next(k for k, p in scene.items() if "_rig" in (p.origin or {}))
        out = [dict(b) for b in rig]
        attached = set()
        for b in rig:
            if b["name"].lower().split("_")[-1] == "head" or b.get("parent") in attached:
                attached.add(b["name"])
        for attr in ("head_mm", "tail_mm"):
            indices = [i for i, b in enumerate(rig) if attr in b]
            if not indices:
                continue
            points = np.array([rig[i][attr] for i in indices], dtype=float)
            mask = np.array([rig[i]["name"] in attached for i in indices])
            moved = body_map(points)
            moved[mask] = body_map(points[mask], True)
            for i, v in zip(indices, moved):
                out[i][attr] = v.tolist()
        result[owner] = replace(result[owner], origin=dict(result[owner].origin, _rig=out))
    return result
