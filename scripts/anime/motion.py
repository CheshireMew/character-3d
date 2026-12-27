"""Blender actions from Anime Pilot samples. Rig-local Z up, -Y forward.
Uses action_tools.clip so the new NLA track can be independently muted.
"""
from math import ceil, radians, cos, sin, sqrt, isfinite

import bpy
from mathutils import Matrix, Quaternion, Vector

from action_tools import clip


def _check(rig, names):
    if rig.type != "ARMATURE" or (rig.animation_data and rig.animation_data.action):
        raise ValueError("请选择当前没有活动 Action 的独立骨架，原动作保留在 NLA")
    if len(set(names)) != len(names):
        raise ValueError("控制骨重复")
    for name in names:
        b = rig.pose.bones[name]
        if b.rotation_mode != "QUATERNION" or b.constraints or b.bone.inherit_scale != "FULL":
            raise ValueError(f"{name} 应为无约束、继承完整缩放的四元数 FK 骨")


def _local(bone, pose, parent_pose):
    kw = {}
    if bone.parent:
        kw.update(parent_matrix=parent_pose, parent_matrix_local=bone.parent.matrix_local)
    return bone.convert_local_to_pose(pose, bone.matrix_local, invert=True, **kw)


def _channels(curves, prev, bone, matrix, time, translate=False):
    q = matrix.to_quaternion()
    if bone.name in prev and prev[bone.name].dot(q) < 0:
        q.negate()
    prev[bone.name] = q
    for i, value in enumerate(q):
        curves.setdefault((bone.path_from_id("rotation_quaternion"), i), []).append((time, value))
    if translate:
        for i, value in enumerate(matrix.translation):
            curves.setdefault((bone.path_from_id("location"), i), []).append((time, value))


def _leg(hip, foot, pole, a, b):
    ray = foot-hip
    d = ray.length
    axis = ray.normalized()
    forward = pole-axis*axis.dot(pole)
    if d < 1e-6 or forward.length < 1e-6:
        raise ValueError("膝盖朝向或腿长退化")
    distance = max(abs(a-b)+1e-6, min(d, a+b-1e-6))
    along = (a*a+distance*distance-b*b)/(2*distance)
    upper = axis*along+forward.normalized()*sqrt(max(0., a*a-along*along))
    return upper, axis*distance-upper, abs(d-distance)


def _aim(rotation, direction):
    return (rotation @ Vector((0, 1, 0))).rotation_difference(direction.normalized()) @ rotation


def gait(rig, motion, mapping, *, start=1, scale=1., ground=0., repeat=1, reach_limit=None):
    """Fit ankles to a two-bone chain. Optional torso, upper/lower arms, toes.
    scale is armature units per source metre. ground is local floor Z.
    """
    if motion["format"] != "character-3d-gait-1" or scale <= 0 or (motion["travel"] and repeat != 1):
        raise ValueError("检查步态格式与比例，位移动作请在生成时设置 cycles")
    required = {"pelvis", "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R", "foot.R"}
    optional = {"chest", "head"} | {tag+side for tag in ("upper", "lower", "toes") for side in (".L", ".R")}
    if required-mapping.keys() or mapping.keys()-required-optional:
        raise ValueError(f"检查映射，需要 {sorted(required)}，可选 {sorted(optional)}")
    _check(rig, list(mapping.values()))
    bones = rig.data.bones
    parts = {k: bones[n] for k, n in mapping.items()}
    roles = {n: k for k, n in mapping.items()}
    for side in (".L", ".R"):
        thigh, shin, foot = [parts[tag+side] for tag in ("thigh", "shin", "foot")]
        if (shin.parent != thigh or foot.parent != shin or
                (thigh.tail_local-shin.head_local).length > 1e-5 or
                (shin.tail_local-foot.head_local).length > 1e-5):
            raise ValueError(f"{side} 需要连续 FK 腿链")
    if parts["pelvis"].use_connect:
        raise ValueError("骨盆需能独立平移")
    active = {name for b in parts.values() for name in [b.name]+[p.name for p in b.parent_recursive]}
    order = sorted((bones[n] for n in active), key=lambda b: len(b.parent_recursive))
    scene = bpy.context.scene
    fps = scene.render.fps/scene.render.fps_base
    curves, prev = {}, {}
    worst = {"distance": 0., "frame": start, "side": ""}
    for sample in motion["frames"]:
        t = sample["time"]*fps
        poses, aim, orient = {}, {}, dict(sample["joints"])
        for s, side in enumerate((".L", ".R")):
            limb = sample["legs"][s]
            aim["upper"+side], aim["lower"+side] = Vector(sample["arms"][s]["upper"]), Vector(sample["arms"][s]["lower"])
            orient["foot"+side], orient["toes"+side] = limb["foot"], limb["toes"]
        for bone in order:
            name = bone.name
            tag = roles.get(name)
            parent = poses[bone.parent.name] if bone.parent else None
            rest = bone.matrix_local
            pose = (parent @ bone.parent.matrix_local.inverted() @ rest) if parent else rest.copy()
            if tag:
                if tag == "pelvis":
                    pose.translation = rest.translation + Vector(sample["offset"])*scale
                if tag.startswith("thigh."):
                    side = tag[-2:]
                    limb = sample["legs"][int(side == ".R")]
                    ankle = Vector(limb["ankle"])*scale+Vector((0, 0, ground))
                    angle = radians(limb["yaw"]*.7)
                    upper, lower, error = _leg(pose.translation, ankle, Vector((sin(angle), -cos(angle), 0)),
                                               bone.length, parts["shin"+side].length)
                    if error > worst["distance"]:
                        worst = dict(distance=error, frame=start+t, side=side)
                    aim[tag], aim["shin"+side] = upper, lower
                rot = (_aim(pose.to_quaternion(), aim[tag]) if tag in aim else
                       Quaternion(orient[tag]) @ rest.to_quaternion())
                pose = Matrix.LocRotScale(pose.translation, rot, Vector((1, 1, 1)))
                _channels(curves, prev, rig.pose.bones[name], _local(bone, pose, parent), t, tag == "pelvis")
            poses[name] = pose
    if reach_limit is not None and worst["distance"] > reach_limit:
        raise ValueError(f"腿长不足，最差位置 {worst}")
    track = clip(rig, motion["pace"], curves, start=start, repeat=repeat, interpolation="LINEAR")
    return track, worst


def _project(tip, origin, direction, length, limit, spheres):
    """Bound the angle and keep length. Collision spheres use rig coordinates."""
    for _ in range(4):
        delta = tip-origin
        q = direction.rotation_difference(delta.normalized()) if delta.length > 1e-8 else Quaternion()
        if q.angle > limit:
            q = Quaternion(q.axis, limit)
        tip = origin + (q @ direction)*length
        for center, r in spheres:
            delta = tip-center
            if delta.length < r:
                tip = center + (delta.normalized() if delta.length > 1e-8 else direction)*r
    delta = tip-origin
    q = direction.rotation_difference(delta.normalized()) if delta.length > 1e-8 else Quaternion()
    if q.angle > limit:
        q = Quaternion(q.axis, limit)
    return origin+(q @ direction)*length


def springs(rig, chains, first, last, *, colliders=(), stiffness=(15., 9.), damping=.55,
            bend=11., gravity=(0., 0., -.25), wind=(0., 0., 0.), coupling=.15, tolerance=None):
    """Secondary FK track from the evaluated animation. Springs adapted from Anime Pilot
    src/player/springs.ts, Andrew DiZenzo (MIT, ../../LICENSE-anime-pilot.txt).
    Colliders: (bone name, local XYZ, radius). Adjacent chains follow in supplied order.
    """
    names = [n for chain in chains for n in chain]
    if not names or first >= last or not all(chains):
        raise ValueError("需要非空骨链和至少两帧")
    if not (0 < bend <= 90 and 0 <= coupling <= 1 and 0 < damping <= 2 and len(stiffness) == 2
            and all(isfinite(k) and 0 < k <= 80 for k in stiffness)):
        raise ValueError("检查弯曲上限、联动、阻尼和刚度")
    _check(rig, names)
    bones = rig.data.bones
    for chain in chains:
        if bones[chain[0]].parent and bones[chain[0]].parent.name in names:
            raise ValueError("每条骨链的父级应为独立锚点")
        for a, b in zip(chain, chain[1:]):
            if bones[b].parent != bones[a] or not bones[b].use_connect:
                raise ValueError("每条骨链需要首尾相接")
    if any(n in names or r <= 0 for n, offset, r in colliders):
        raise ValueError("碰撞球须绑定在驱动骨链之外")
    scene = bpy.context.scene
    before = scene.frame_current
    dt = scene.render.fps_base/scene.render.fps
    steps = max(1, ceil(dt/.008))
    h = dt/steps
    states, prev, curves, previous_targets = {}, {}, {}, {}
    peak = dict(depth=0., frame=first, bone="")
    initial = Vector((0., 0., 0.))
    try:
        for frame in range(first, last+1):
            scene.frame_set(frame)
            posed = rig.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
            targets = {n: posed[n].matrix.copy() for n in names}
            spheres = [(posed[n].matrix @ Vector(offset), radius) for n, offset, radius in colliders]
            for sub in range(steps):
                fraction = (sub+1)/steps
                old = {k: x.copy() for k, (x, _) in states.items()}
                solved = {}
                for line, chain in enumerate(chains):
                    for i, name in enumerate(chain):
                        bone = bones[name]
                        goal = previous_targets.get(name, targets[name]).lerp(targets[name], fraction)
                        direction = goal.to_3x3().col[1].normalized()
                        root = states[chain[i-1]][0] if i else goal.translation
                        rest = root + direction*bone.length
                        x, speed = states.get(name, (rest.copy(), initial.copy()))
                        if i and coupling:
                            neighbours = []
                            for j in (line-1, line+1):
                                if not 0 <= j < len(chains) or len(chains[j]) <= i:
                                    continue
                                other = chains[j][i]
                                if other in old:
                                    neighbours.append(old[other]-targets[other] @ Vector((0, bones[other].length, 0)))
                            if neighbours:
                                rest += (sum(neighbours, initial.copy())/len(neighbours)-(x-rest))*coupling
                        t = i/max(1, len(chain)-1)
                        k = stiffness[0]+(stiffness[1]-stiffness[0])*t
                        force = (Vector(wind)+Vector(gravity))*(.35+.65*t)
                        speed += ((rest-x)*k*k - 2*damping*k*speed + force)*h
                        tip = _project(x+speed*h, root, direction, bone.length, radians(bend), spheres)
                        direction_actual = (tip-root).normalized()
                        speed -= direction_actual*speed.dot(direction_actual)
                        states[name] = (tip, speed)
                        rot = direction.rotation_difference(direction_actual) @ goal.to_quaternion()
                        solved[name] = Matrix.LocRotScale(root, rot, Vector((1., 1., 1.)))
            for name, pose in solved.items():
                bone = bones[name]
                parent = solved.get(bone.parent.name, posed[bone.parent.name].matrix) if bone.parent else None
                _channels(curves, prev, rig.pose.bones[name], _local(bone, pose, parent), frame-first)
                for center, radius in spheres:
                    depth = radius-(states[name][0]-center).length
                    if depth > peak["depth"]:
                        peak = dict(depth=depth, frame=frame, bone=name)
            previous_targets = targets
    finally:
        scene.frame_set(before)
    if tolerance is not None and peak["depth"] > tolerance:
        raise ValueError(f"碰撞球与骨段约束有冲突 {peak}")
    return clip(rig, "Cloth springs", curves, start=first, interpolation="LINEAR"), peak
