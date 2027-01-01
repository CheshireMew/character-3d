"""Attach generated locks to an existing head or a native portrait skeleton."""
from copy import deepcopy
from dataclasses import replace

import numpy as np

from .validation import require
from .hair.geometry import arc
from .glb_space import world


DRIVER = "designerStrands"


def _rigid(part, joint):
    skin = np.zeros((len(part.v), 8), "f")
    skin[:, 0], skin[:, 4] = joint, 1.
    return replace(part, skin=skin)


def bind(scene, additions, center, scale):
    """Append to the source rig without renumbering a single source joint."""
    owner = next((p for p in scene.values() if "_rig" in (p.origin or {})), None)
    moving = any(g["dynamic"] and path is not None for _, path, g in additions)
    rig = list(owner.origin["_rig"]) if owner else []
    aliases = {k: v for p in scene.values() for k, v in (p.origin or {}).get("_bones", {}).items()}
    head = aliases.get("head", "Head")
    if not rig and moving:
        require("head" in scene, "发骨动态需要头部骨架或原生头像")
        owner = scene["head"]
        head = "StrandHead"
        rig = [dict(name=head, head_mm=(center - [0, 0, 68 * scale]).tolist(),
                    tail_mm=(center + [0, 0, 78 * scale]).tolist())]
        for name, p in list(scene.items()):
            if name == "head" or name.startswith("head.") or name in ("scalp", "hair.front", "hair.back"):
                require(not p.locked, "动态绑定的部件已锁定", "locked", part=name)
                scene[name] = _rigid(p, 0)
    names = [b["name"] for b in rig]
    require(not rig or head in names, "当前模型没有头骨映射，不能绑定头发", "mapping")
    head_id = names.index(head) if rig else None
    def chain_id(part, g):
        label = ("HairGroup_" + g["id"] if g["sharedMotion"] else "Strand_" + part.origin["lock"])
        return label + ("_M" if part.origin["mirror"] else "")

    chains = {}
    for part, path, g in additions:
        if not rig:
            scene[part.name] = part
            continue
        if path is None or not g["dynamic"]:
            scene[part.name] = _rigid(part, head_id)
            continue
        chains.setdefault(chain_id(part, g), []).append((part, path, g))

    for key, bundle in chains.items():
        # Include an explicit terminal joint so glTF and VRM see the same chain.
        g = bundle[0][2]
        start = .49 if g["region"] in ("front", "side", "back") else .19
        count = g["bones"]
        stops = np.linspace(start, 1., count + 1)
        weights = [p.origin["width"] for p, _, _ in bundle]
        curves = [np.stack([np.interp(stops, arc(path), a) for a in path.T], axis=1)
                  for _, path, _ in bundle]
        knots = np.average(curves, axis=0, weights=weights)
        require(np.all(np.linalg.norm(np.diff(knots, axis=0), axis=1) > .1), "发骨过短或重叠")
        ids = [key + "_" + str(i) for i in range(count + 1)]
        offset = len(rig)
        radius = min(9., max(1.2, .21 * max(weights))) * scale * .001
        springs = []
        for i, (name, xyz) in enumerate(zip(ids, knots)):
            require(name not in names, "发骨名称与原模型冲突", "mapping")
            names.append(name)
            bone = dict(name=name, parent=ids[i - 1] if i else head, head_mm=xyz.tolist())
            if i < count:
                bone["tail_mm"] = knots[i + 1].tolist()
                springs.append(dict(node=name, child=ids[i + 1], radius=radius,
                                    stiffness=g["stiffness"] * (1. - .25 * i / count),
                                    drag=g["drag"], gravity=[0., -g["gravity"], 0.],
                                    colliders=[0, 1]))
            rig.append(bone)
        # Weight by distance down the lock, not by proximity to neighbouring hairs.
        # A short overlap at the first bone leaves the entire root area rigid.
        knots_u = np.r_[start - .12, (stops[:-1] + stops[1:]) * .5]
        joint_ids = np.r_[head_id, offset + np.arange(count)]
        for i, (part, path, _) in enumerate(bundle):
            if part.origin.get("connected"):
                stations = part.art[:, 1].astype(float)
                stations = (stations - stations.min()) / np.ptp(stations)
            else:
                stations = np.r_[np.repeat(arc(path), part.origin["sides"]), 0., 1.]
            frac = np.interp(stations, knots_u, np.arange(len(knots_u)))
            left = np.minimum(frac.astype(int), count - 1)
            weight = frac - left
            skin = np.zeros((len(stations), 8), "f")
            skin[:, :2] = np.c_[joint_ids[left], joint_ids[left + 1]]
            skin[:, 4:6] = np.c_[1. - weight, weight]
            origin = dict(part.origin, _strand_springs=springs if i == 0 else [])
            scene[part.name] = replace(part, skin=skin, origin=origin)
    if moving:
        require(not owner.locked, "骨架所在部件已锁定", "locked", part=owner.name)
        p = scene[owner.name]
        root = np.array(rig[head_id]["head_mm"])
        # Spring and collider coordinates in Studio are glTF Y-up metres.
        colliders = [dict(node=head, offset=(world(center + scale * np.array(point) - root) * .001).tolist(),
                          radius=radius * scale * .001)
                     for point, radius in (([0, 3, 27], 78.), ([0, -17, -36], 65.))]
        scene[p.name] = replace(p, origin=dict(p.origin, _rig=rig, _strand_colliders=colliders))


def design(scene, config, design):
    """Reconcile the baseline design with explicitly replaced front/back and new locks."""
    out = deepcopy(design)
    if not config:
        return out
    roles = out.setdefault("roles", {})
    for name in ("hair.front", "hair.back"):
        if name in scene:
            continue
        roles.pop(name, None)
        out.get("materials", {}).pop(name, None)
        for path in list(out.get("_files", {})):
            if path.startswith("materials/" + name + "/"):
                out["_files"].pop(path)
    springs, colliders = [], []
    for name, p in scene.items():
        o = p.origin or {}
        if "_strand_colliders" in o:
            colliders = o["_strand_colliders"]
            if o["_rig"][0]["name"] == "StrandHead":
                out.setdefault("bones", {})["head"] = "StrandHead"
        if o.get("kind") != "designer_strand":
            continue
        role = roles[name] = dict(parts=[name], region="hair", use="geometry", source="designer_strand")
        if "_strand_springs" in o:
            role["driver"] = DRIVER
            springs.extend(o["_strand_springs"])
    if springs:
        require(DRIVER not in out.get("drivers", {}), "发束驱动名称冲突")
        out.setdefault("drivers", {})[DRIVER] = deepcopy(dict(springs=springs, colliders=colliders))
    return out
