"""Compile speech keys and select playback checks for a build."""

import json
from copy import deepcopy
from pathlib import Path

import numpy as np

from . import actor_plan
from .validation import fields, require

SPEECH = "face_track face_map name keys"


def speech_patch(spec, profile, d):
    """Write a reusable native performance from the actor's own curves and pose keys."""
    from .studio.inspection import speech_curves

    fields(spec, SPEECH)
    name = spec.get("name", "speech")
    raw = json.loads(Path(spec["face_track"]).read_text(encoding="utf-8-sig"))
    aliases = {**profile.get("face_map", {}), **spec.get("face_map", {})}
    for key in set(raw["mouth"]) | set(raw.get("add", {})):
        matches = [k for k in d.get("expressions", {}) if k == key or k.endswith("." + key)]
        if len(matches) == 1:
            aliases.setdefault(key, matches[0])
    mapped = {k: v for k, v in aliases.items() if k in raw["mouth"] or k in raw.get("add", {})}
    track, audit, _ = speech_curves(spec["face_track"], d.get("expressions", {}), 0, mapped)
    fps = track["fps"]
    count = audit["frames"]
    duration = count / fps
    body = spec.get("keys", [])
    require(
        isinstance(body, list)
        and all(k in d.get("poses", {}) and 0 <= t <= duration for t, k in body)
        and all(a[0] < b[0] for a, b in zip(body, body[1:])),
        "口播动作需要按时间排列的已登记姿势",
    )
    targets = track["curves"]
    poses = {}
    keys = []
    times = sorted({i / fps for i in range(count + 1)} | {t for t, _ in body})
    for index, t in enumerate(times):
        tag = f"speech.{name}.{index}"
        pose = {}
        if body:
            for channel in ("rotate", "translate", "expressions"):
                samples = [d["poses"][k].get(channel, {}) for _, k in body]
                for key in set().union(*samples):
                    values = np.array(
                        [row.get(key, 0 if channel == "expressions" else [0, 0, 0]) for row in samples]
                    )
                    clock = [k[0] for k in body]
                    pose.setdefault(channel, {})[key] = (
                        float(np.interp(t, clock, values))
                        if values.ndim == 1
                        else [float(np.interp(t, clock, x)) for x in values.T]
                    )
        pose.setdefault("expressions", {}).update(
            {k: float(np.interp(t * fps, np.arange(count), v)) for k, v in targets.items()}
        )
        require(
            tag not in d.get("poses", {}) or d["poses"][tag] == pose,
            "同名口播姿势已有不同数据",
            "conflict",
            pose=tag,
        )
        poses[tag] = pose
        keys.append([t, tag])
    motion = dict(keys=keys)
    require(
        name not in d.get("motions", {}) or d["motions"][name] == motion,
        "同名动作已存在",
        "conflict",
        name=name,
    )
    return dict(poses=poses, motions={name: motion}), dict(
        name=name,
        source=audit["source"],
        frames=count,
        channels=audit["channels"],
        mapping=mapped,
        duration=duration,
        body_keys=len(body),
    )


def runtime_plan(parts, d, profile, q, info):
    original = any((p.origin or {}).get("_runtime") for p in parts.values())
    clips = list(d.get("motions", {}))
    if original:
        from .studio.playback import runtime

        with runtime(parts) as gl:
            clips = [a["name"] for a in gl.d.get("animations", []) if "name" in a]
    options = deepcopy(q.get("runtime", {}))
    if not clips:
        require(not options, "没有可以回放的动作", "mapping")
        return None
    priority = profile.get("clips", actor_plan.studio_data(parts).get("clips", []))
    require(set(profile.get("clips", [])) <= set(clips), "角色资料引用不存在的动作", "mapping")
    options.setdefault("clips", list(dict.fromkeys([k for k in priority if k in clips] + clips)))
    if original:
        options.setdefault("area_candidates", 0.35)
    if "framing" not in options:
        keys = list(
            dict.fromkeys(
                n for region in ("hand", "eye", "face", "mouth") for n in info["regions"].get(region, [])
            )
        )
        if profile.get("framing"):
            options["framing"] = profile["framing"]
        elif keys:
            options["framing"] = {
                "full": dict(camera=actor_plan.cameras(parts, {})[0], parts=keys, margin_px=8)
            }
    for spec in options["clips"]:
        if isinstance(spec, dict) and "face_track" in spec:
            spec.setdefault("tail", "hold")
            if profile.get("face_map"):
                spec.setdefault("face_map", profile["face_map"])
    return options
