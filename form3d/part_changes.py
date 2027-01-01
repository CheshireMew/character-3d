"""Compare authored data and enforce edit boundaries after dependency propagation."""

import numpy as np

from .validation import require


def different(a, b):
    return a is not b and not np.array_equal(a, b)


def changed_channels(a, b, old, new, name, faces=None):
    """None checks the complete part. A shared boundary vertex belongs to both sides."""
    if a is None and b is None:
        return []
    if a is None or b is None:
        return ["added" if a is None else "removed"]
    changed = []
    if old.get("materials", {}).get(name) != new.get("materials", {}).get(name) or any(
        old.get("_files", {}).get(k) != new.get("_files", {}).get(k)
        for k in old.get("_files", {}).keys() | new.get("_files", {}).keys()
        if k.startswith(f"materials/{name}/")
    ):
        changed.append("material")
    if a is b:
        return changed
    if a.v.shape != b.v.shape or different(a.f, b.f):
        changed.append("topology")
        faces = None
    vertices = None if faces is None else np.unique(a.f[faces])

    def differs(x, y, ids):
        if x is y:
            return False
        if ids is None or x is None or y is None or x.shape != y.shape:
            return different(x, y)
        return different(x[ids], y[ids])

    for field, label in (
        ("v", "position"),
        ("shading", "normal"),
        ("skin", "weights"),
        ("source_ids", "source_ids"),
    ):
        if differs(getattr(a, field), getattr(b, field), vertices):
            changed.append(label)
    if differs(a.corners, b.corners, faces):
        changed.append("corner_uv")
    # A color-only buffer has two placeholder columns, not an authored UV map.
    if a.has_uv != b.has_uv or (
        a.art is not b.art and a.has_uv and differs(a.art[:, :2], b.art[:, :2], vertices)
    ):
        changed.append("uv")
    if a.art is not b.art and (
        a.art is None or b.art is None or differs(a.art[:, 2:6], b.art[:, 2:6], vertices)
    ):
        changed.append("vertex_color")
    # Animation targets, source recipes and textures are shared at the part level.
    for field in ("texture", "guide", "morphs"):
        if different(getattr(a, field), getattr(b, field)):
            changed.append(field)
    for field in ("style", "color", "locked", "origin"):
        if getattr(a, field) != getattr(b, field):
            changed.append(field)
    return changed


def resolve(scene, design, keys):
    from .character_regions import selections

    groups = {}
    for key in keys:
        # A concrete object always refers to the whole mesh, even if a role has the same name.
        if key in scene:
            groups[key] = None
            continue
        require(key in design.get("roles", {}), "范围中存在未知部件或区域", "mapping", part=key)
        for name, ranges in selections(design["roles"][key]):
            if ranges is None:
                groups[name] = None
            elif name not in groups or groups[name] is not None:
                mask = groups.setdefault(name, np.zeros(len(scene[name].f), dtype=bool))
                for start, stop in ranges:
                    mask[start:stop] = True
    return groups


def validate_scope(scene, design, scope):
    groups = []
    for k in ("editable", "protect"):
        names = scope.get(k, [])
        require(
            isinstance(names, list)
            and all(isinstance(x, str) and x for x in names)
            and len(set(names)) == len(names),
            f"{k} 需要不重复的部件或区域名",
        )
        require(k != "editable" or k not in scope or names, "editable 不能为空")
        groups.append(resolve(scene, design, names))
    allow, keep = groups
    conflict = [
        n
        for n in allow.keys() & keep.keys()
        if allow[n] is None or keep[n] is None or (allow[n] & keep[n]).any()
    ]
    require(not conflict, "可改与保护范围重叠", "conflict", parts=sorted(conflict))
    return allow, keep


def enforce(before, after, old, new, scope):
    allow, keep = validate_scope(before, old, scope)
    for key in scope.get("editable", []) + scope.get("protect", []):
        if key not in before:
            require(
                old["roles"][key]["parts"] == new.get("roles", {}).get(key, {}).get("parts"),
                "本次操作不能改写限定范围的面区",
                "protected",
                role=key,
            )
    blocked = {}
    for name in sorted(before.keys() | after.keys()):
        if not allow and name not in keep:
            continue
        faces = None if allow else keep[name]
        if name in allow:
            if allow[name] is None:
                continue
            faces = ~allow[name]
        if faces is not None and not faces.any():
            continue
        changed = changed_channels(before.get(name), after.get(name), old, new, name, faces)
        if changed:
            blocked[name] = changed
    require(not blocked, "改动超出本次范围，请只调整允许的部件", "protected", parts=blocked)


def three_way(db, base, previous, rev, baseline_changes):
    """Two explicit comparators, no inference about approval from the order of revisions."""
    start, last, now = (db.scene(r) for r in (base, previous, rev))
    old, new = db.design(previous), db.design(rev)
    parts = {}
    for name in sorted(start.keys() | last.keys() | now.keys()):
        cumulative = baseline_changes.get(name, [])
        latest = changed_channels(last.get(name), now.get(name), old, new, name)
        if cumulative:
            state = "changed" if latest else "matches_previous"
        else:
            state = "matches_base" if latest else "unchanged"
        parts[name] = dict(state=state, versus_base=cumulative, versus_previous=latest)
    return parts
