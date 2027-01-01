"""Expression mixes and reusable poses. Authoring a key does not start a performance."""

from copy import deepcopy
from math import isfinite
from .validation import fields, require
from . import performance


def fashion_pose(bones, tilt=False):
    """Open the arms for flared skirts, leave the wrists and fingers relaxed."""
    rotations = {}

    def put(name, value):
        if name in bones:
            rotations[name] = value

    for suffix, side, sign in (("L", "Left", 1), ("R", "Right", -1)):
        native = "body_" + side
        shoulder = 61 if not tilt else (64 if sign > 0 else 61)
        for name, key, degrees in (
            ("UpperArm", "UpperArm", [0, sign * shoulder, -sign * 3]),
            ("LowerArm", "LowerArm", [0, -sign * 4, -sign * 8]),
            ("Hand", "_wrist", [0, sign * 5, sign * 3]),
        ):
            put(name + "_" + suffix, degrees)
            put(native + key, degrees)
        for finger, curl, spread in (("Index", 3, -4), ("Middle", 6, 0), ("Ring", 9, 3), ("Little", 13, 6)):
            put(finger + "Proximal_" + suffix, [0, sign * curl, sign * spread])
            put(finger + "Intermediate_" + suffix, [0, sign * curl, 0])
    if tilt:
        put("Head", [0, 11, -2])
        put("body_head", [0, 11, -2])
    return dict(rotate=rotations)


def catalog(scene, design):
    rig = performance.skeleton(scene)
    bones = {b["name"]: b for b in rig}
    expressions = list(design.get("expressions", {}))
    presets = []
    for label, blend in [
        ("眨眼", {"blink": 1.0}),
        ("微笑", {"smile.L": 0.75, "smile.R": 0.75, "smile": 0.75}),
        ("眨左眼", {"blink.L": 1.0, "smile.L": 0.4}),
        ("惊讶", {"surprise": 0.8, "surprise.L": 0.8, "surprise.R": 0.8, "oh": 0.65}),
        ("轻声", {"aa": 0.25, "smile.R": 0.25}),
    ]:
        weights = {k: blend[k.split("head.")[-1]] for k in expressions if k.split("head.")[-1] in blend}
        if weights:
            presets.append(dict(label=label, pose=dict(expressions=weights)))
    if {"UpperArm_L", "UpperArm_R", "Head"} <= bones.keys() or "body_LeftUpperArm" in bones:
        for label, rotate in [
            ("自然垂臂", {"UpperArm_L": [0, 72, 0], "UpperArm_R": [0, -72, 0]}),
            ("侧头", {"Head": [0, 12, -6], "UpperArm_L": [0, 62, 0], "UpperArm_R": [0, -62, 0]}),
            ("抬手", {"UpperArm_L": [0, 36, -12], "LowerArm_L": [0, -100, -12], "UpperArm_R": [0, -67, 0]}),
        ]:
            if "body_LeftUpperArm" in bones:
                full = {
                    "Head": "body_head",
                    "UpperArm_L": "body_LeftUpperArm",
                    "UpperArm_R": "body_RightUpperArm",
                    "LowerArm_L": "body_LeftLowerArm",
                }
                rotate = {full[k]: v for k, v in rotate.items()}
            if rotate.keys() <= bones.keys():
                presets.append(dict(label=label, pose=dict(rotate=rotate)))
    if "UpperArm_L" in bones or "body_LeftUpperArm" in bones:
        presets.append(dict(label="展裙", pose=fashion_pose(bones)))
        presets.append(dict(label="歪头", pose=fashion_pose(bones, True)))
    for key, pose in design.get("poses", {}).items():
        presets.append(dict(label=key, pose=pose))
    return dict(
        enabled=bool(bones or expressions),
        bones=list(bones),
        expressions=expressions,
        presets=presets,
        humanoid={"Head", "Hips", "Hand_L", "Hand_R", "Foot_L", "Foot_R"} <= bones.keys()
        or {
            "body_head",
            "body_hips",
            "body_Left_wrist",
            "body_Right_wrist",
            "body_LeftFoot",
            "body_RightFoot",
        }
        <= bones.keys(),
    )


def validate_pose(scene, design, pose):
    fields(pose, "expressions rotate translate")
    names = {bone["name"] for bone in performance.skeleton(scene)}
    for channel, limit in (("rotate", 180), ("translate", 500)):
        group = pose.get(channel, {})
        require(isinstance(group, dict) and group.keys() <= names, "姿势使用了不存在的骨骼")
        for v in group.values():
            require(
                isinstance(v, list)
                and len(v) == 3
                and all(type(x) in (int, float) and isfinite(x) and abs(x) <= limit for x in v),
                f"姿势需要三个分量，幅度不超过 {limit}",
            )
    expr = pose.get("expressions", {})
    require(isinstance(expr, dict) and expr.keys() <= design.get("expressions", {}).keys(), "找不到表情")
    require(all(type(x) in (int, float) and 0 <= x <= 1 for x in expr.values()), "表情强度应为 0 到 1")
    return performance.controls(design, pose)


def group(config, key, existing):
    data = config.get(key, {})
    require(
        isinstance(data, dict)
        and len(data) <= 256
        and all(
            isinstance(name, str) and name.strip() and len(name) <= 64 and name not in existing
            for name in data
        ),
        "名称为空、过长或占用了已有名称",
    )
    return data


def design(scene, config, design):
    fields(config, "expressions poses clips")
    original = design.get("expressions", {})
    mixes = {}
    for name, weights in group(config, "expressions", original).items():
        values = validate_pose(scene, design, dict(expressions=weights))
        require(any(values.values()), "请给表情设置至少一个有效强度")
        mixes[name] = dict(bind={k: min(1.0, v) for k, v in values.items() if v > 0})
    if mixes:
        design.setdefault("expressions", {}).update(mixes)
    for name, pose in group(config, "poses", design.get("poses", {})).items():
        validate_pose(scene, design, pose)
        design.setdefault("poses", {})[name] = deepcopy(pose)
    poses = design.get("poses", {})
    for name, clip in group(config, "clips", design.get("motions", {})).items():
        fields(clip, "keys loop")
        keys = clip.get("keys", [])
        require(isinstance(keys, list) and 2 <= len(keys) <= 1024, "动作需要 2 至 1024 个关键帧")
        last = -1.0
        for t, key in keys:
            require(
                key in poses and type(t) in (int, float) and last < t <= 600 and t >= 0,
                "请按时间先后设置姿势，最长 600 秒",
            )
            last = t
    return design


def animated(design, recipe):
    """Only the explicit animated GLB route publishes clips, subject to the Studio review."""
    clips = recipe.get("motion", {}).get("clips")
    require(clips or design.get("motions"), "当前角色还没有已保存的动作")
    result = deepcopy(design)
    result.setdefault("motions", {}).update(deepcopy(clips or {}))
    return result
