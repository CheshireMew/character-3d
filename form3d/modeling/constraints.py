"""Persistent part approvals and geometric contracts shared by every revision writer."""

from copy import deepcopy
from dataclasses import replace

import numpy as np

from ..geometry import basis
from ..part_changes import changed_channels
from ..topology import same_topology
from ..validation import fields, require
from .selectors import expression_records, ids, key_of, target_records, turn

CHANNELS = {
    "shape": ("position", "guide", "topology"),
    "normal": ("normal",),
    "uv": ("uv", "corner_uv"),
    "material": ("color", "material", "texture", "style", "vertex_color"),
    "rig": ("weights", "binding"),
    "expression": ("morphs", "targets"),
    "whole": ("*",),
}


def channel_diff(a, b, old, new, name):
    result = set(changed_channels(a, b, old, new, name))
    if not a or not b:
        return list(CHANNELS)
    if target_records(old, name) != target_records(new, name) or expression_records(
        old, name
    ) != expression_records(new, name):
        result.add("targets")
    for k in ("bind", "_rig", "binding"):
        if (a.origin or {}).get(k) != (b.origin or {}).get(k):
            result.add("binding")
    return [
        k for k, checks in CHANNELS.items() if result and ("*" in checks or result.intersection(checks))
    ]


def validate_channels(names):
    require(
        isinstance(names, list)
        and names
        and len(set(names)) == len(names)
        and set(names) <= CHANNELS.keys()
        and ("whole" not in names or len(names) == 1),
        "通道可选择 shape、normal、material、uv、rig、expression 或单独的 whole",
    )
    return names


def copy_channels(p, donor, design, src, names, remap=False, max_distance=None):
    """Restoring one channel must never replace the rest of a part."""
    key = p.name
    validate_channels(names)
    require(not p.locked, "部件已锁定", "locked", part=key)
    require(key == donor.name, "取回时必须同名", "mapping")
    if "whole" in names:
        updated = donor
    else:
        if not same_topology(p, donor):
            require(
                remap and max_distance is not None,
                "拓扑不一致，需要显式选择迁移和距离上限",
                "mapping",
                part=key,
            )
            from .topology import transfer

            donor, src = transfer(donor, p, src, max_distance)
        updates = {}
        if "shape" in names:
            require(
                (p.origin or {}).get("kind") == (donor.origin or {}).get("kind") or remap,
                "来源类型不一致，请选择整件",
                "mapping",
            )
            updates.update(v=donor.v, guide=donor.guide)
        if "normal" in names:
            updates["shading"] = donor.shading
        if "material" in names:
            updates.update(color=donor.color, texture=donor.texture, style=donor.style)
        if "rig" in names:
            require(
                (donor.origin or {}).get("_rig") == (p.origin or {}).get("_rig"),
                "骨架不兼容，请先重新绑定",
                "mapping",
            )
            origin = dict(p.origin or {})
            for field in ("bind", "binding"):
                origin.pop(field, None)
                if field in (donor.origin or {}):
                    origin[field] = donor.origin[field]
            updates.update(skin=donor.skin, origin=origin)
        if "expression" in names:
            updates["morphs"] = donor.morphs
        uv, paint = (donor if "uv" in names else p), (donor if "material" in names else p)
        if "uv" in names or "material" in names:
            origin = dict(updates.get("origin", p.origin) or {})
            if "material" in names:
                for field in ("image", "alpha", "_baked", "single_sided"):
                    origin.pop(field, None)
                    if field in (donor.origin or {}):
                        origin[field] = donor.origin[field]
            art = None
            origin.pop("_color_only", None)
            if paint.art is not None or uv.has_uv:
                art = np.ones((len(p.v), 6), np.float32)
                art[:, :2] = uv.art[:, :2] if uv.has_uv else 0
                if not uv.has_uv:
                    origin["_color_only"] = True
                if paint.art is not None:
                    art[:, 2:] = paint.art[:, 2:]
            updates.update(art=art, origin=origin, corners=uv.corners)
        updated = replace(p, **updates)
    if "material" in names or "whole" in names:
        for section in ("materials", "_files"):

            def belongs(k):
                return k == key if section == "materials" else k.startswith(f"materials/{key}/")

            table = {k: v for k, v in design.get(section, {}).items() if not belongs(k)}
            table.update({k: deepcopy(v) for k, v in src.get(section, {}).items() if belongs(k)})
            if table:
                design[section] = table
            else:
                design.pop(section, None)
    if "expression" in names or "whole" in names:
        targets = design.setdefault("targets", {})
        expressions = design.setdefault("expressions", {})
        prev = expression_records(design, key)
        incoming = expression_records(src, key)
        for name, entry in prev.items():
            for t in entry["bind"]:
                expressions[name]["bind"].pop(t)
            if not expressions[name]["bind"]:
                del expressions[name]
        for name, entry in incoming.items():
            if name not in expressions:
                expressions[name] = deepcopy(entry)
            else:
                expressions[name]["bind"].update(entry["bind"])
        if not expressions:
            design.pop("expressions")
        for k in target_records(design, key):
            del targets[k]
        for k, v in target_records(src, key).items():
            require(k not in targets, "形态键名称已被占用", "conflict", target=k)
            targets[k] = deepcopy(v)
        if not targets:
            design.pop("targets")
    return updated


def configure(ctx, row):
    kind, key = row["kind"], key_of(row)
    if kind == "release":
        fields(row, "kind id section")
        section = row["section"]
        require(section in ctx.state and key in ctx.state[section], "未找到要解除的规则", "mapping")
        if section == "recipes":
            require(not ctx.state[section][key].get("locked"), "请先解除发组锁定", "locked")
        del ctx.state[section][key]
        return dict(released=key, section=section)
    if kind == "guard":
        fields(
            row,
            "kind id part vertices channels view max_mm max_stretch max_turn_deg baseline against min_gap_mm max_gap_mm side",
        )
        part = row["part"]
        require(row.get("baseline", "base") in ("base", "result"), "约束基准应为 base 或 result")
        here = row.get("baseline") == "result" or part not in ctx.db.scene(ctx.base)
        p = ctx.part(part) if here else ctx.db.scene(ctx.base)[part]
        require(key not in ctx.state["guards"], "需要先解除同名约束", "conflict")
        if "vertices" in row:
            ids(row, len(p.v))
        if "channels" in row:
            validate_channels(row["channels"])
        if "view" in row:
            basis(row["view"])
        if "against" in row:
            other = ctx.part(row["against"])
            require(
                other.name != part and row.get("side", "outside") in ("outside", "inside", "nearest"),
                "请选择不同的接触对象和有效方向",
            )
            require(row.get("min_gap_mm", 0) <= row.get("max_gap_mm", np.inf), "接触间隙上下限颠倒")
        else:
            require(not set(row) & {"min_gap_mm", "max_gap_mm", "side"}, "接触约束需要 against")
        for field in ("max_mm", "max_stretch", "max_turn_deg"):
            if field in row:
                require(type(row[field]) in (int, float) and 0 <= row[field] < np.inf, "上限必须非负")
        if "max_turn_deg" in row:
            ids(row, len(p.v), minimum=3)
        rev = "result" if here else ctx.base
        ctx.state["guards"][key] = dict(row, rev=rev)
        return dict(guard=key, baseline=rev)
    if kind == "remember":
        fields(row, "kind id part rev channels status note")
        require(row["status"] in ("accepted", "trial", "rejected"), "未知取舍状态")
        require(key not in ctx.state["choices"], "需要先解除同名取舍", "conflict")
        rev = row.get("rev", ctx.base if row["part"] in ctx.db.scene(ctx.base) else "result")
        require(row["part"] in (ctx.scene if rev == "result" else ctx.db.scene(rev)), "来源没有指定部件")
        validate_channels(row["channels"])
        ctx.state["choices"][key] = dict(
            row,
            rev=rev,
            dependencies={
                k: v["parent"] for k, v in ctx.state["links"].items() if v["part"] == row["part"]
            },
        )
        return dict(choice=key, source=rev)
    fields(row, "kind id remap max_distance_mm")
    source = ctx.state["choices"][key]
    require(source["status"] != "rejected", "该版本已否决", "conflict", choice=key)
    part, rev = source["part"], source["rev"]
    require(rev != "result", "保存该版本后才能取回")
    if part not in ctx.scene:
        require(source["channels"] == ["whole"], "缺少目标网格，只有整个部件才能取回", "mapping")
        ctx.scene[part] = replace(ctx.db.scene(rev)[part], locked=False)
    ctx.scene[part] = copy_channels(
        ctx.scene[part],
        ctx.db.scene(rev)[part],
        ctx.design,
        ctx.db.design(rev),
        source["channels"],
        row.get("remap", False),
        row.get("max_distance_mm"),
    )
    if row.get("remap") and source["status"] == "accepted":
        source.update(source_rev=source.get("source_rev", rev), rev="result")
    ctx.reads.add(part)
    return dict(source=rev, part=part, channels=source["channels"])


def evaluate(db, scene, design, state, *, strict=True):
    checks, failures = {}, []
    for section in ("guards", "choices"):
        for key, rule in state.get(section, {}).items():
            part, rev = rule["part"], rule["rev"]
            a, b = (scene if rev == "result" else db.scene(rev))[part], scene.get(part)
            name = section + "/" + key
            delta = channel_diff(a, b, design if rev == "result" else db.design(rev), design, part)
            changes = sorted(set(rule.get("channels", [])) & set(delta))
            result = checks[name] = dict(part=part, rev=rev, changed=changes)
            if section == "choices":
                status = rule["status"]
                result.update(
                    status=status, matches=not changes, dependencies=rule.get("dependencies", {})
                )
                if status == "accepted" and changes:
                    failures.append(name)
                continue
            if changes or not b:
                failures.append(name)
                continue
            if "channels" in rule and not (
                set(rule) & {"vertices", "view", "max_mm", "max_turn_deg", "max_stretch", "against"}
            ):
                continue
            if not same_topology(a, b):
                failures.append(name)
                result["topology"] = "changed"
                continue
            vert = ids(rule, len(a.v)) if "vertices" in rule else np.arange(len(a.v))
            dv = b.v[vert] - a.v[vert]
            if "view" in rule:
                dv = dv @ basis(rule["view"])[:2].T
            distances = np.linalg.norm(dv, axis=1)
            result.update(peak_mm=float(distances.max()), vertex=int(vert[distances.argmax()]))
            failed = (
                "max_mm" in rule
                or "view" in rule
                or not {"max_stretch", "max_turn_deg", "against"} & rule.keys()
            ) and result["peak_mm"] > rule.get("max_mm", 0) + 1.0e-7
            if "against" in rule:
                from .deform import unit
                from .topology import closest, interp

                other = scene.get(rule["against"])
                require(other is not None, "接触对象缺失", "mapping", guard=key, against=rule["against"])
                face, w, q, _ = closest(other, b.v[vert])
                offset = b.v[vert] - q
                side = rule.get("side", "outside")
                distance = np.linalg.norm(offset, axis=1)
                if side != "nearest":
                    normal = unit(interp(other.geometric_normals, other.f[face], w))
                    distance *= np.where((offset * normal).sum(1) < 0, -1.0, 1.0) * (
                        -1 if side == "inside" else 1
                    )
                error = np.maximum(
                    rule.get("min_gap_mm", 0) - distance, distance - rule.get("max_gap_mm", np.inf)
                )
                i = error.argmax()
                result.update(
                    against=other.name,
                    min_gap_mm=float(distance.min()),
                    max_gap_mm=float(distance.max()),
                    gap_vertex=int(vert[i]),
                    against_face=int(face[i]),
                )
                failed |= error[i] > 1.0e-7
            if "max_turn_deg" in rule:
                result["turn_deg"] = float(turn(b.v[vert]).max())
                failed |= result["turn_deg"] > rule["max_turn_deg"] + 1.0e-7
            if "max_stretch" in rule:
                edges = np.concatenate([a.f[:, [0, 1]], a.f[:, [1, 2]], a.f[:, [2, 0]]])
                if "vertices" in rule:
                    edges = edges[np.isin(edges, vert).all(axis=1)]
                require(len(edges), "选区内没有可测的边")
                lengths = [np.linalg.norm(p.v[edges[:, 1]] - p.v[edges[:, 0]], axis=1) for p in (a, b)]
                result["stretch"] = float(
                    np.max(abs(lengths[1] - lengths[0]) / np.maximum(1.0e-9, lengths[0]))
                )
                failed |= result["stretch"] > rule["max_stretch"] + 1.0e-7
            if failed:
                failures.append(name)
    if strict:
        require(
            not failures,
            "修改违反已保存的约束",
            "constraint",
            conflicts={name: checks[name] for name in failures},
        )
    return dict(checks=checks, failed=failures, passed=not failures)
