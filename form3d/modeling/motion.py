"""Pose correction, continuous constrained IK and sampled secondary motion."""

from copy import deepcopy
from dataclasses import replace

import numpy as np
from scipy.optimize import least_squares
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation, Slerp

from ..validation import fields, require, vec, positive
from ..performance import transforms, pose_scene, skeleton
from . import assembly, cloth, deform
from .selectors import key_of
from .topology import closest, interp

IK = "id source joints targets [root root_limit_mm masses balance continuity iterations tolerance_mm fps]"
BAKE = "id source [fps links cloth hair corrections epsilon_mm limit_mm]"
CORRECT = "id part bone axis peak_deg range_deg [handles vertices pins radius_mm limit_mm]"


def posed(scene, design, pose, state):
    raw = pose_scene(scene, design, pose)
    links = state["links"]
    if not links:
        return raw
    # An already baked offset includes its assembly correction.
    baked = {key for key, row in state["motion"].items() if row.get("kind") == "animate"}
    if any(k.startswith(name + ".offset.") for k in pose.get("expressions", {}) for name in baked):
        return raw
    local = (
        pose_scene(scene, design, dict(expressions=pose["expressions"]))
        if pose.get("expressions")
        else None
    )
    return assembly.propagate(scene, raw, links, links, posed=True, local=local)


def samples(d, key, fps):
    motion = d["motions"][key]
    keys = motion["keys"]
    if fps is not None:
        positive(fps, "fps")
    for i, (t, k) in enumerate(keys):
        a = d["poses"][k]
        yield t, deepcopy(a)
        if fps and i < len(keys) - 1:
            end, next_name = keys[i + 1]
            b = d["poses"][next_name]
            steps = int(np.ceil((end - t) * fps - 1.0e-9))
            for j in range(1, steps):
                u = j / steps
                out = {}
                for f in ("rotate", "translate", "expressions"):
                    left, right = a.get(f, {}), b.get(f, {})
                    for name in left.keys() | right.keys():
                        if f == "expressions":
                            value = (1 - u) * left.get(name, 0) + u * right.get(name, 0)
                        else:
                            x = vec(left.get(name, [0] * 3))
                            y = vec(right.get(name, [0] * 3))
                            if f == "rotate":
                                value = (
                                    Slerp([0, 1], Rotation.from_euler("xyz", [x, y], degrees=True))(u)
                                    .as_euler("xyz", degrees=True)
                                    .tolist()
                                )
                            else:
                                value = ((1 - u) * x + u * y).tolist()
                        out.setdefault(f, {})[name] = value
                yield (1 - u) * t + u * end, out


def begin(ctx, r):
    key = key_of(r)
    d = ctx.design
    require(r["source"] in d.get("motions", {}), "找不到源动作")
    require(key not in d["motions"], "请给新动作使用不同名称", "conflict", motion=key)
    return key, dict(keys=[], loop=d["motions"][r["source"]].get("loop", False))


def append(d, motion, key, t, pose):
    name = f"{key}.{len(motion['keys']):04d}"
    require(name not in d["poses"], "新姿势名称重复", "conflict", pose=name)
    d["poses"][name] = pose
    motion["keys"].append([t, name])


def ik(ctx, r):
    fields(
        r,
        "kind id source joints targets root root_limit_mm masses balance continuity iterations tolerance_mm fps",
    )
    key, motion = begin(ctx, r)
    rig = skeleton(ctx.scene)
    idx = {b["name"]: i for i, b in enumerate(rig)}
    names = list(r["joints"])
    root = r.get("root")
    require(rig and names and set(names) <= idx.keys() and (not root or root in idx), "骨骼名称无效")
    bounds = np.array([r["joints"][k] for k in names], float)
    require(
        bounds.shape == (len(names), 2, 3) and np.isfinite(bounds).all(), "每个关节需要两组三轴角度上下限"
    )
    lo, hi = bounds.transpose(1, 0, 2).reshape(2, -1)
    if root:
        reach = positive(r.get("root_limit_mm", 80), "root_limit_mm")
        lo = np.r_[lo, np.repeat(-reach, 3)]
        hi = np.r_[hi, np.repeat(reach, 3)]
    require(np.all(hi >= lo), "关节上下限颠倒")
    free = hi > lo
    require(free.any(), "所有自由度均锁定")
    masses = r.get("masses", {k: 1 for k in idx})
    require(
        masses and masses.keys() <= idx.keys() and all(x > 0 for x in masses.values()),
        "重心权重需要有效骨骼和正数",
    )
    centers = np.array([vec(b["head_mm"]) for b in rig])
    weights = np.array([masses.get(k, 0) for k in idx])
    latest = None
    anchors = {}
    residuals = []
    worst = {}
    for t, pose in samples(ctx.design, r["source"], r.get("fps")):
        previous = np.ravel([pose.get("rotate", {}).get(k, [0] * 3) for k in names]).astype(float)
        if root:
            original = vec(pose.get("translate", {}).get(root, [0] * 3))
            previous = np.r_[previous, np.zeros(3)]

        def world(x):
            angles = x[: 3 * len(names)].reshape(-1, 3)
            pose.setdefault("rotate", {}).update(dict(zip(names, angles.tolist())))
            if root:
                pose.setdefault("translate", {})[root] = (original + x[-3:]).tolist()
            palette = transforms(rig, pose)

            def point(name, offset=(0, 0, 0)):
                j = idx[name]
                return palette[j, :3, :3] @ (centers[j] + offset) + palette[j, :3, 3]

            return point

        start = world(previous)
        goals = []
        for i, a in enumerate(r["targets"]):
            fields(a, "bone start end offset_mm to_mm height_mm weight support")
            if not (a.get("start", 0) <= t <= a.get("end", np.inf)):
                continue
            name = a["bone"]
            offset = vec(a.get("offset_mm", [0, 0, 0]))
            if i not in anchors:
                location = vec(a["to_mm"]) if "to_mm" in a else start(name, offset)
                if "height_mm" in a:
                    location[2] = a["height_mm"]
                anchors[i] = location
            goals.append(
                (
                    name,
                    offset,
                    anchors[i],
                    positive(a.get("weight", 1), "weight"),
                    a.get("support", False),
                )
            )
        feet = [goal for _, _, goal, _, support in goals if support]

        def expand(x):
            v = lo.copy()
            v[free] = x
            return v

        def objective(x):
            v = expand(x)
            point = world(v)
            loss = [(point(n, u) - p) * w for n, u, p, w, _ in goals]
            if feet and r.get("balance", 0.15):
                center = np.average([point(k) for k in idx], axis=0, weights=weights)
                loss.append((center - np.mean(feet, axis=0))[:2] * r.get("balance", 0.15))
            loss.append(0.006 * (v - previous))
            if latest is not None:
                loss.append(r.get("continuity", 0.035) * (v - latest))
            return np.concatenate(loss)

        seed = previous if latest is None else 0.75 * latest + 0.25 * previous
        sol = least_squares(
            objective,
            np.clip(seed, lo, hi)[free],
            bounds=(lo[free], hi[free]),
            max_nfev=r.get("iterations", 48),
        )
        latest = expand(sol.x)
        point = world(latest)
        for n, u, p, _, _ in goals:
            error = float(np.linalg.norm(point(n, u) - p))
            residuals.append(error)
            if not worst or error > worst["mm"]:
                worst = dict(bone=n, time=t, mm=error)
        append(ctx.design, motion, key, t, pose)
    require(residuals, "没有关键帧命中指定支撑区间")
    require(
        max(residuals) <= r.get("tolerance_mm", np.inf),
        "动作目标无法在关节限制内达到",
        "constraint",
        worst=worst,
    )
    ctx.design["motions"][key] = motion
    ctx.state["motion"][key] = r
    return dict(motion=key, frames=len(motion["keys"]), worst=worst)


def corrective(ctx, r):
    fields(r, "kind id part bone axis peak_deg range_deg handles vertices pins radius_mm limit_mm")
    key = key_of(r)
    require(
        r["bone"] in {b["name"] for b in skeleton(ctx.scene)} and r["axis"] in ("x", "y", "z"),
        "请指定骨骼及轴",
    )
    positive(r["range_deg"], "range_deg")
    p = ctx.part(r["part"])
    out, stats, _ = deform.deform(p, r, deform.targets(p, r), ctx.state)
    control = "corrective." + key
    store(ctx.design, control, p.name, out.v - p.v, 1.0e-7)
    ctx.state["motion"][control] = r
    return dict(expression=control, **stats)


def store(d, control, name, values, epsilon):
    indices = np.flatnonzero(np.linalg.norm(values, axis=1) > epsilon)
    require(len(indices), "没有可保存的修正")
    require(
        control not in d.get("expressions", {}) and control not in d.get("targets", {}),
        "修正名称已存在",
        "conflict",
        id=control,
    )
    d.setdefault("targets", {})[control] = dict(
        part=name, deltas={str(i): values[i].tolist() for i in indices}
    )
    d.setdefault("expressions", {})[control] = dict(bind={control: 1.0})


def unskin(p, palette, delta):
    if p.skin is None or not len(palette):
        return delta
    rotation = (palette[p.skin[:, :4].astype(int), :3, :3] * p.skin[:, 4:, None, None]).sum(axis=1)
    require(
        np.all(abs(np.linalg.det(rotation)) > 1.0e-9), "逆蒙皮遇到退化骨骼权重", "mapping", part=p.name
    )
    return np.linalg.solve(rotation, delta[..., None])[:, :, 0]


class Strand:
    def __init__(self, p, guide, carrier=None):
        self.axis = np.asarray(guide["path_mm"], float)
        self.radius = 0.5 * guide["thickness_mm"]
        self.p = p
        self.members = (
            np.rint(np.clip(p.art[:, 1], 0, 1) * (len(self.axis) - 1)).astype(int)
            if p.has_uv
            else cKDTree(self.axis).query(p.v)[1]
        )
        self.carrier = carrier if carrier is not None else p
        hit, w, at, _ = closest(self.carrier, self.axis)
        self.tri = self.carrier.f[hit]
        self.offset = np.einsum("ijk,ik->ij", assembly.frame(self.carrier, self.tri), self.axis - at)
        self.weights = w
        self.length = np.linalg.norm(np.diff(self.axis, axis=0), axis=1)
        self.x = self.old = None
        self.target = None
        self.last_twist = None

    def move(self, scene, r, dt):
        p = scene[self.p.name]
        parent = scene[self.carrier.name]
        path = interp(parent.v, self.tri, self.weights) + np.einsum(
            "ijk,ij->ik", assembly.frame(parent, self.tri), self.offset
        )
        if self.x is None:
            self.x, self.old = path.copy(), path.copy()
            self.target = path.copy()
        parts = [scene[n] for n in r.get("supports", [])]
        count = max(1, int(np.ceil(dt * 90)))
        step = dt / count
        drag = r.get("drag", 0.12)
        follow = r.get("follow", 0.82)
        swing = r.get("swing_deg", 16)
        require(
            0 <= drag <= 1 and 0 <= follow <= 1 and 0 <= swing <= 90 and r.get("stiffness", 50) >= 0,
            "发束弹性参数无效",
        )
        length_fraction = np.r_[0.0, np.cumsum(self.length)] / self.length.sum()
        cone = np.deg2rad(swing) * length_fraction[:-1] ** 2
        carry = (path - self.target) / count * (1 - (1 - follow) * length_fraction[:, None])
        for i in range(count):
            anchor = self.target + (path - self.target) * ((i + 1) / count)
            x = self.x + carry
            xnew = (
                x
                + (self.x - self.old) * (1 - drag) ** (step * 60)
                + step**2
                * ((anchor - x) * r.get("stiffness", 50) + vec(r.get("gravity_mm_s2", [0, 0, -980.0])))
            )
            self.old = x
            self.x = x = xnew
            for _ in range(r.get("iterations", 5)):
                x[:2] = anchor[:2]
                for start in (1, 2):
                    j = np.arange(start, len(x) - 1, 2)
                    v = x[j + 1] - x[j]
                    shift = (v - deform.unit(v) * self.length[j, None]) * 0.5
                    x[j] += shift
                    x[j + 1] -= shift
                for support in parts:
                    n = len(x) - 2
                    cloth.contacts(
                        x[2:],
                        self.old[2:],
                        support,
                        np.full(n, self.radius),
                        np.zeros(n),
                        np.zeros(n),
                        np.ones(n, bool),
                    )
            # A root-relative cone keeps each segment near its authored tangent.
            # Integrate projected directions from the root without accumulating
            # the previous frame's head translation as extra velocity.
            x[:2] = anchor[:2]
            reference = deform.unit(np.diff(anchor, axis=0))
            tangent = deform.unit(np.diff(x, axis=0))
            cosine = (tangent * reference).sum(1)
            normal = deform.unit(tangent - cosine[:, None] * reference)
            angle = np.minimum(cone, np.arccos(np.clip(cosine, -1, 1)))
            angle[np.linalg.norm(normal, axis=1) < 0.99] = 0
            direction = reference * np.cos(angle[:, None]) + normal * np.sin(angle[:, None])
            x[1:] = x[0] + np.cumsum(self.length[:, None] * deform.unit(direction), axis=0)
        self.target = path
        return self.transport(p, path, r)

    def transport(self, p, path, r):
        from .groom_mesh import axes

        x = self.x
        tangents = deform.unit(np.gradient(path, axis=0))
        a = np.eye(3)[np.argmin(abs(tangents[0]))]
        w, h = axes(path, a, 0)
        z = deform.unit(np.gradient(x, axis=0))
        u, v = axes(x, w[0], 0)
        angle = np.arctan2(np.sum(w * v, axis=1), np.sum(w * u, axis=1))
        limit = np.deg2rad(r.get("twist_deg", 30))
        require(0 <= limit <= np.pi, "扭转上限需要 0 到 180 度")
        angle = np.clip(np.unwrap(angle), -limit, limit)
        if self.last_twist is not None:
            angle = np.clip(angle, self.last_twist - limit, self.last_twist + limit)
        self.last_twist = angle
        u = u * np.cos(angle[:, None]) + v * np.sin(angle[:, None])
        v = np.cross(z, u)
        before = np.stack((w, h, tangents), axis=1)
        after = np.stack((u, v, z), axis=1)
        j = self.members
        offset = np.einsum("ijk,ik->ij", before[j], p.v - path[j])
        return replace(p, v=x[j] + np.einsum("ijk,ij->ik", after[j], offset))


def animate(ctx, r):
    fields(r, "kind id source fps links cloth hair corrections epsilon_mm limit_mm")
    key, motion = begin(ctx, r)
    scene = ctx.scene
    source = deepcopy(ctx.design)
    rig = skeleton(scene)
    links = ctx.state["links"] if r.get("links", True) else {}
    recipes = ctx.state["recipes"]
    fabrics = []
    locks = []
    driven = set()
    for k in r.get("cloth", []):
        system = cloth.Fabric(scene, recipes, recipes["cloth." + k])
        require(not set(system.blocks) & driven, "裁片重复驱动", "conflict")
        driven.update(system.blocks)
        fabrics.append(system)
    for hair in r.get("hair", []):
        fields(
            hair, "id groups supports gravity_mm_s2 drag stiffness twist_deg swing_deg follow iterations"
        )
        recipe = recipes["groom." + hair["id"]]
        for name, guide in recipe["axes"].items():
            if "groups" in hair and guide["group"] not in hair["groups"]:
                continue
            for part in (name, name + ".fine"):
                if part not in scene:
                    continue
                require(part not in driven, "发束重复驱动", "conflict", part=part)
                driven.add(part)
                locks.append((Strand(ctx.part(part), guide, ctx.part(name)), hair))
    for history in ctx.state["motion"].values():
        if history.get("kind") == "animate" and history["id"] == r["source"]:
            require(
                not (driven or links or r.get("corrections")),
                "源动作已经烘焙，请从原始动作生成",
                "conflict",
            )
    previous = None
    peak = 0.0
    corrections = 0
    max_strain = 0.0
    worst = 0.0
    epsilon = positive(r.get("epsilon_mm", 1.0e-5), "epsilon_mm")
    for t, pose in samples(source, r["source"], r.get("fps")):
        for id0 in r.get("corrections", []):
            expr = "corrective." + id0
            c = ctx.state["motion"][expr]
            angle = pose.get("rotate", {}).get(c["bone"], [0, 0, 0])["xyz".index(c["axis"])]
            u = np.clip(1 - abs(angle - c["peak_deg"]) / c["range_deg"], 0.0, 1.0)
            require(expr not in pose.get("expressions", {}), "同一纠正不能重复叠加", "conflict")
            if u > 0:
                pose.setdefault("expressions", {})[expr] = float(u * u * (3 - 2 * u))
        raw = pose_scene(scene, source, pose)
        local = (
            pose_scene(scene, source, dict(expressions=pose["expressions"]))
            if links and pose.get("expressions")
            else None
        )
        frame = dict(assembly.propagate(scene, raw, links, links, posed=True, local=local))
        dt = t - previous if previous is not None else 0.0
        for sim in fabrics:
            if dt > 0:
                n = max(1, int(np.ceil(dt / sim.rule.get("dt", 1 / 90))))
                sim.advance(frame, n, dt / n)
                out, stats = sim.result(frame)
                max_strain = max(max_strain, stats["max_strain"])
                frame.update(out)
            else:
                sim.advance(frame, 1, 1.0e-6)
        for strand, hair in locks:
            frame[strand.p.name] = strand.move(frame, hair, dt)
            worst = max(
                worst, float(abs(np.linalg.norm(np.diff(strand.x, axis=0), axis=1) - strand.length).max())
            )
        palette = transforms(rig, pose)
        for name, p in frame.items():
            if p is raw[name]:
                continue
            diff = p.v - raw[name].v
            distance = float(np.linalg.norm(diff, axis=1).max())
            if distance <= epsilon:
                continue
            peak = max(peak, distance)
            require(
                peak <= r.get("limit_mm", np.inf),
                "姿势修正位移超限",
                "constraint",
                part=name,
                time=t,
                mm=peak,
            )
            require(not p.locked, "模拟部件已锁定", "locked", part=name)
            control = f"{key}.offset.{len(motion['keys'])}.{name}"
            store(ctx.design, control, name, unskin(p, palette, diff), epsilon * 0.1)
            pose.setdefault("expressions", {})[control] = 1.0
            corrections += 1
        append(ctx.design, motion, key, t, pose)
        previous = t
    ctx.design["motions"][key] = motion
    ctx.state["motion"][key] = r
    return dict(
        motion=key,
        frames=len(motion["keys"]),
        corrections=corrections,
        peak_mm=peak,
        max_strain=max_strain,
        max_length_error_mm=worst,
    )
