"""HairLab styling, load transfer and revision-safe exchange with Form3D."""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
from scripts.hairlab.engine import Design
from scripts.hairlab.geometry import Lock, arc, ease, length, unit

from . import rods
from .editing import check_update
from .geometry import fields, loft, positive, require, vec


def collection(scene, name=None):
    items = {k: p for k, p in scene.items() if p.guide is not None}
    require(items, "缺少发束导向线，旧静态工程请用原 HairLab 文档重新创建", "guide")
    choices = {p.origin["collection"] for p in items.values()}
    if name is None:
        require(len(choices) == 1, "有多个发型，请指定 collection", choices=sorted(choices))
        name = next(iter(choices))
    require(name in choices, "未找到该发型", choices=sorted(choices))
    return {k: p for k, p in items.items() if p.origin["collection"] == name}, items[name].origin["_spec"]


def as_lock(part):
    meta = part.origin
    return Lock(meta["lock"], meta["group"], part.guide[:, :3], part.guide[:, 3:7],
                np.asarray(meta["axis"]), parent=meta["parent"],
                fit_layer=part.guide[:, 7:12] if part.guide.shape[1] >= 12 else None,
                contour=part.guide[:, 12:] if part.guide.shape[1] > 12 else None)


def guide_data(lock):
    g = np.column_stack((lock.points, lock.profile))
    if lock.fit_layer is not None or lock.contour is not None:
        g = np.column_stack((g,lock.fit_layer if lock.fit_layer is not None else np.zeros((len(g),5))))
    if lock.contour is not None:
        g = np.column_stack((g,lock.contour))
    return g


def rebuild(part, lock):
    rings = lock.rings(part.origin["sides"])
    v, f = loft(rings[:-1], rings[-1,0]) if lock.profile[-1, :3].max() < 1e-8 else loft(rings)
    require(np.array_equal(f, part.f), "造型改变了截面拓扑", "topology")
    return replace(part, v=v, guide=guide_data(lock), shading=None)


def styled(parts, initial, spec):
    """Keep the original recipe, add the changed *final* rods only, never bake a second offset."""
    rows = dict(spec.get("styled_guides", {}))
    for name, part in parts.items():
        key = part.origin["lock"]
        source = rows.get(key, {}).get("source")
        if source is None:
            source = initial[name].guide[:, [0, 1, 2, 6]]
        target = part.guide[:, [0, 1, 2, 6]]
        if np.array_equal(source, target) and part.guide.shape[1] == 7 and part.shading is None:
            rows.pop(key, None)
        else:
            rows[key] = dict(source=np.asarray(source).tolist(), result=target.tolist())
            if part.guide.shape[1] >= 12:
                rows[key].update(fit_layer=part.guide[:,7:12].tolist(),
                                 rest_section=[part.origin["axis"], *part.guide[:,3:6].tolist()])
            if part.guide.shape[1] > 12:
                contour = part.guide[:,12:]
                ids = np.flatnonzero(np.any(contour!=0.,axis=1))
                if len(ids):
                    rows[key]["contour"] = dict(sides=part.origin["sides"],stations=ids.tolist(),
                                                mm=contour[ids].tolist())
            if part.shading is not None:
                ids = np.flatnonzero(np.any(part.shading[:-2]!=0.,axis=1))
                rows[key]["normals"] = dict(sides=part.origin["sides"],vertices=ids.tolist(),
                    values=part.shading[ids].astype(float).round(7).tolist())
    return dict(spec, styled_guides=rows)


def verify(spec):
    model = Design(spec)
    require(not model.issues, "HairLab 硬约束未满足，未保存", "hairlab",
            issues=model.issues)
    report = model.summary()
    return dict(locks=len(model.locks), crossings=len(model.crossings), rules=len(model.rules),
                layer_checks=len(model.layer_checks), min_scalp_mm=report["min_scalp_mm"],
                min_profile_mm=report["min_profile_mm"], eye_hits=report["eye_hits"])


def export(db, rev, q):
    parts, spec = collection(db.scene(rev), q.get("collection"))
    result = styled(parts, db.scene(0), spec)
    checks = verify(result)
    path = Path(q["out"])
    require(path.suffix.lower() == ".json", "HairLab 导出需要 .json")
    data = json.dumps(result, allow_nan=False, ensure_ascii=False, separators=(",", ":"))
    with path.open("x", encoding="utf-8") as stream:
        stream.write(data)
    return dict(path=str(path.resolve()), edited=list(result["styled_guides"]), hairlab=checks)


def finite(value, key):
    require(type(value) in (int, float) and np.isfinite(value), f"{key} 需为有限数值")
    return float(value)


def reweave(parts, spec, jobs, pinned):
    """Route the over-strand in depth in HairLab's dependency order. Reattach its details."""
    from scripts.hairlab.dressing import supports, weave
    dress = spec["recipe"].get("dress") or {}
    rows = dress.get("crossings", [])
    if not rows:
        return []
    model = {p.origin["lock"]: as_lock(p) for p in parts.values()}
    items = {k: {"group": v.group} for k, v in model.items()}
    routing = {}
    for row in rows:
        targets = supports(row, items)
        if targets and row["over"] in model:
            routing.setdefault(row["over"], []).append(dict(row, _supports=targets))
    fixed = pinned | {job["part"] for job in jobs if "part" in job}
    limit = max(job["limit_mm"] for job in jobs)
    corrected = {}
    # Imported parts normally follow the dependency order. Additional passes
    # allow explicitly reordered subsets. Validation uses the full document.
    for _ in range(3):
        changed = {}
        for key, old in model.items():
            name = "hair."+key
            part = parts[name]
            if name in fixed or part.locked:
                continue
            lock = replace(old)
            if lock.parent in changed:
                lock = rods.follow(lock, changed[lock.parent], model[lock.parent], 1.,
                                   part.origin["at"], jobs[-1].get("material", {}))
            if key in routing:
                mm = np.r_[0., np.cumsum(length(np.diff(lock.points, axis=0)))]
                strip = replace(lock, points=np.column_stack((mm*0, mm*0, -mm)))
                weave(strip, lock, routing[key], model, part.origin["sides"])
            if not np.array_equal(old.points, lock.points):
                updated = rebuild(part, lock)
                check_update(part, updated, limit)
                corrected.setdefault(name, old)
                changed[key] = old
                model[key], parts[name] = lock, updated
        if not changed:
            break
    return list(corrected)


def edit(parts, head, job):
    fields(job, "scope part group side at station delta_mm spread_mm twist_deg pin_tip "
                "neighbors_mm strength radius material limit_mm")
    scope = job.get("scope", "lock")
    require(scope in ("all", "group", "lock", "detail"), "scope 需要 all/group/lock/detail")
    global_edit = scope in ("group", "all")
    delta = vec(job.get("delta_mm", [0., 0., 0.]))
    spread = finite(job.get("spread_mm", 0.), "spread_mm")
    angle = finite(job.get("twist_deg", 0.), "twist_deg")
    require(np.any(delta) or spread or angle, "请指定有效位移、扩张量或扭转角")
    require(abs(angle) <= 180, "单次扭转范围为正负 180 度")
    limit = positive(job["limit_mm"], "limit_mm")
    require(length(delta) <= limit and abs(spread) <= limit, "指定位移超过上限", "limit")
    pin = job.get("pin_tip", False)
    require(type(pin) is bool, "pin_tip 需要布尔值")
    material = job.get("material", {})
    locks = {name: as_lock(p) for name, p in parts.items()}
    parents = {k: "hair."+v.parent for k, v in locks.items() if "hair."+v.parent in locks}
    at = finite(job.get("at", .6), "at")
    require(0 < at <= 1, "at 是从根部到发梢的弧长比例")
    moved, roles = {}, {}
    if global_edit:
        require(not set(job).intersection({"part", "station", "neighbors_mm", "strength"}),
                "分组或整头编辑请用 at 指定作用位置")
        require(("group" in job) == (scope == "group"), "group 仅用于分组编辑")
        side = job.get("side", "both")
        require(side in ("left", "right", "both"), "side 需要 left/right/both")
        radius = positive(job.get("radius", .21), "radius")
        selection = {k for k, v in locks.items() if scope == "all" or v.group == job["group"]}
        for name, lock in locks.items():
            if name not in selection or parents.get(name) in selection:
                continue
            index = int(np.argmin(abs(arc(lock.points)-at)))
            radial = (lock.points[index]-head["center"])*[1, 1, 0]
            if (side == "left" and radial[0] >= 0) or (side == "right" and radial[0] < 0):
                continue
            moved[name] = rods.field(lock, at, delta+spread*unit(radial), angle, radius, pin, material)
            roles[name] = scope
    else:
        require(not set(job).intersection({"group", "side", "spread_mm", "radius"}),
                "单束编辑请用 delta_mm 指定方向")
        require("station" not in job or "at" not in job, "station 与 at 二选一")
        name = job["part"]
        target = locks[name]
        station = job.get("station", int(np.argmin(abs(arc(target.points)-at))))
        require(type(station) is int, "station 需为整数，首站为 0")
        if scope == "detail":
            require(name not in parents.values(), "有子束的导向线请用 lock 联动编辑")
        moved[name] = rods.drag(target, station, delta, angle, pin, material)
        roles[name] = scope
        radius = finite(job.get("neighbors_mm", 0.), "neighbors_mm")
        strength = finite(job.get("strength", .85), "strength")
        require(radius >= 0 and 0 <= strength <= 1, "邻域半径需非负，联动强度在 0 到 1 之间")
        require(not radius or scope == "lock", "细节编辑不扩散到周边")
        if radius and strength:
            frac = arc(target.points)[station]
            for other, lock in locks.items():
                if other == name or other in parents or other == parents.get(name):
                    continue
                point = rods.sample([frac], arc(lock.points), lock.points)[0]
                w = float(strength*ease(1-length(point-target.points[station])/radius))
                if w > .001:
                    moved[other] = rods.follow(lock, target, moved[name], w, None, material)
                    roles[other] = "neighbor"
    require(moved, "没有选中可修改的发束")
    # Resolve in dependency order, including descendants that live in another group.
    while True:
        children = [k for k, p in parents.items() if p in moved and k not in moved]
        if not children:
            break
        for k in children:
            p = parents[k]
            moved[k] = rods.follow(locks[k], locks[p], moved[p], 1., parts[k].origin["at"], material)
            roles[k] = "child"
    result, records = dict(parts), []
    for name, new in moved.items():
        part, old = parts[name], locks[name]
        require(not part.locked, f"{name} 已锁定", "locked")
        updated = rebuild(part, new)
        info = check_update(part, updated, limit)
        result[name] = updated
        records.append(dict(part=name, role=roles[name], parent=parents.get(name),
                            center_mm=round(float(length(new.points-old.points).max()), 5),
                            peak_mm=round(info["peak_mm"], 5)))
    return result, records


def relieve(before, after, head, jobs, threshold):
    """Transfer motion at a new/deepened contact to a free neighbouring rod.

    One driver per neighbour, strongest first. Never move an authored handle.
    Final acceptance is a fresh independent mesh and HairLab check.
    """
    from .contacts import changes, scan
    from .geometry import Problem
    transfers = []
    limit = min(j["limit_mm"] for j in jobs)
    for _ in range(3):
        moved = {k for k in before if after[k] is not before[k]}
        if len(moved) == len(before):
            break
        baseline, trial = scan(before, head, moved), scan(after, head, moved)
        report = changes(baseline, trial, threshold)
        pending = []
        for row in report["new"]+report["deeper"]:
            a, b = row["parts"]
            if a not in moved:
                a, b = b, a
            if b in moved or after[b].locked:
                continue
            pos = trial.location(after, tuple(row["parts"]))
            driving, receiving = after[a].guide[:, :3], after[b].guide[:, :3]
            i = length(driving-pos).argmin()
            # Keep a lever behind the free end, not at a pointed pole.
            n = len(receiving)-1
            j = int(np.clip(length(receiving-pos).argmin(), max(2, round(.1*n)), round(.85*n)))
            delta = driving[i]-before[a].guide[i, :3]
            if length(delta) > 1e-5:
                pending.append((row["after_mm"]-row["before_mm"], a, b, j, delta))
        count = len(transfers)
        for _, a, b, j, delta in sorted(pending, key=lambda p: -p[0]):
            if b in moved:
                continue
            job = dict(part=b, station=j, delta_mm=delta.tolist(), limit_mm=limit,
                       material=jobs[-1].get("material", {}))
            try:
                candidate, records = edit(after, head, job)
            except Problem:
                continue
            affected = {r["part"] for r in records}
            if not affected & moved:
                after.update(candidate)
                transfers.append(dict(driver=a, **job, followers=sorted(affected)))
                moved.update(affected)
        if len(transfers) == count:
            break
    return transfers


def propose(db, q):
    from .hair_check import audit
    scene, initial = db.scene(q["base"]), db.scene(0)
    before, spec = collection(scene, q.get("collection"))
    jobs = q["edits"]
    require(isinstance(jobs, list) and jobs, "需要非空编辑列表")
    policy = q.get("contacts", "report")
    require(policy in ("report", "protect", "resolve"), "contacts 需要 report/protect/resolve")
    threshold = positive(q.get("threshold_mm", .5), "threshold_mm")
    weave = q.get("weave", True)
    require(type(weave) is bool, "weave 需要布尔值")
    after, steps, pinned = before, [], set()
    for job in jobs:
        after, records = edit(after, spec["head"], job)
        steps.append(records)
        if job.get("pin_tip"):
            pinned.update(r["part"] for r in records if r["role"] in ("all","group"))
    routed = reweave(after, spec, jobs, pinned) if weave else []
    transfers = relieve(before, after, spec["head"], jobs, threshold) if policy == "resolve" else []
    if transfers and weave:
        routed = list(dict.fromkeys(routed+reweave(after, spec, jobs, pinned)))
    for name in routed:
        if len(jobs) == 1:
            check_update(before[name], after[name], jobs[0]["limit_mm"])
    checks = verify(styled(after, initial, spec))
    result = audit(before, after, spec["head"], threshold, False)
    c = result["contacts"]
    if policy != "report":
        require(not (c["new"] or c["deeper"] or c["scalp_new"] or
                     c["after"]["scalp_peak_mm"] > c["before"]["scalp_peak_mm"]+1e-5),
                "出现新相交、原相交明显加深或侵入头皮，未保存", "collision", contacts=c)
    info = dict(op="hair_edit", edits=jobs, reads=sorted(before), label=q.get("label", ""),
                weave=weave, rerouted=routed, transfers=transfers, contacts=policy, threshold_mm=c["threshold_mm"])
    return dict(**db.save(q["base"], {**scene, **after}, info), steps=steps, rerouted=routed, transfers=transfers,
                hairlab=checks, **result)


def inspect(db, rev, q):
    from .hair_check import audit
    base = q.get("base", 0)
    before, spec = collection(db.scene(base), q.get("collection"))
    after, _ = collection(db.scene(rev), q.get("collection"))
    details = q.get("details", False)
    require(type(details) is bool, "details 需要布尔值")
    return dict(base=base, **audit(before, after, spec["head"], q.get("threshold_mm", .5), True, details))


def linkage(before, after, info):
    """Identical role colours on both halves, even when the pre-edit curves coincide."""
    transfers = {key for t in info["transfers"] for key in t["followers"]}
    palette = dict(driver="#d99542", child="#36acaa", neighbor="#8e84c1", avoidance="#e26272")
    roles = {}
    for key, part in after.items():
        if part.guide is None or key not in info["parts"]:
            continue
        if key in transfers:
            role = "avoidance"
        elif any(job.get("part") == key for job in info["edits"]):
            role = "driver"
        elif part.origin.get("parent"):
            role = "child"
        elif any(job.get("scope") == "all" or job.get("group") == part.origin["group"]
                 for job in info["edits"]):
            role = "driver"
        else:
            role = "neighbor"
        roles[key] = role
    def tint(scene):
        return {k: replace(p, color=palette[roles[k]]) if k in roles else p for k,p in scene.items()}
    return tint(before), tint(after), dict(palette=palette, roles=roles)
