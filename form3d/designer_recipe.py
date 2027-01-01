"""Rebuild layers in dependency order. The baseline is immutable, including its rig."""

from copy import deepcopy
from importlib import import_module
import random

from .character import validate
from .validation import fields, require
from .part_changes import changed_channels
from .file_info import stamp

SECTIONS = ("sculpt", "strands", "wardrobe", "materials", "motion")
LABELS = {"strands": "发束", "wardrobe": "衣橱", "materials": "材质", "motion": "动作", "sculpt": "修形"}


def module(section):
    return import_module(".designer_" + section, __package__)


def presets(scene):
    from .designer_face import presets as shape_presets

    return shape_presets(scene)


def catalog(scene, design, names=SECTIONS):
    require(isinstance(names, (tuple, list)) and all(isinstance(k, str) for k in names), "分组需要名称数组")
    requested = set(names)
    needs = {"strands", "materials", "wardrobe"}
    result = dict(presets=presets(scene), sections=LABELS)
    keys = dict.fromkeys([*names, *sorted(needs)] if "looks" in requested else names)
    for key in keys:
        if key in ("looks", "presets"):
            continue
        require(key in SECTIONS, "未知编辑分组")
        tool = module(key)
        result[key] = tool.catalog(scene, design) if key == "motion" else tool.catalog(scene)
    if needs <= result.keys():
        from .designer_presets import looks

        has_eyes = (
            "face" in result["materials"]["regions"] or {"head.iris.L", "head.iris.R"} <= scene.keys()
        )
        result["looks"] = looks(result) if has_eyes and result["strands"]["enabled"] else []
        for key in needs - requested:
            result.pop(key)
    return result


def variation(current, spec, locked):
    """One reproducible, bounded variation. Keep neutral or approved groups intact."""
    fields(spec, "groups amount seed fromDefault")
    amount = spec.get("amount", 0.32)
    seed = spec.get("seed", 0)
    require(
        type(amount) in (int, float) and 0 <= amount <= 1 and type(seed) is int,
        "变化幅度需要在 0 到 1，种子需为整数",
    )
    available = {c["group"] for c in current["controls"]}
    groups = spec.get("groups", sorted(available))
    require(isinstance(groups, list) and groups and set(groups) <= available, "请选择有效的参数分组")
    values = {}
    for c in current["controls"]:
        k = c["id"]
        if k == "body.scale" or c["group"] not in groups or locked & {k, c["group"]}:
            continue
        center = c["default"] if spec.get("fromDefault", False) else current["values"][k]
        radius = (c["max"] - c["min"]) * amount * 0.5
        low, high = max(center - radius, c["min"]), min(center + radius, c["max"])
        rng = random.Random(f"{seed}/{k}")
        v = rng.triangular(low, high, center)
        values[k] = max(c["min"], min(c["max"], round(v / c["step"]) * c["step"]))
    return values


def resolve(current, q, locked, reset):
    recipe = dict(current.get("recipe", {}))
    changes = q.get("recipe", {})
    fields(changes, " ".join(SECTIONS))
    unlock = q.get("unlock_strand_groups", [])
    require(isinstance(unlock, list), "unlock_strand_groups 需要发组编号数组")
    require(not unlock or ("strands" not in locked and "strands" in changes),
            "临时解锁发组需要同时提交可编辑的 strands 配置", "locked", section="strands")
    for section in SECTIONS:
        fixed = section in locked
        clear = not fixed and (section in reset or "all" in reset)
        if section not in changes and not clear:
            continue
        new = changes.get(section, {})
        require(isinstance(new, dict), "每个分组应提供完整参数对象，空对象恢复默认", section=section)
        require(
            not fixed or recipe.get(section, {}) == new,
            f"{LABELS[section]}已锁定",
            "locked",
            section=section,
        )
        if section == "strands":
            new = module(section).resolve_groups(recipe.get(section, {}), new, unlock)
        if new:
            recipe[section] = new
        else:
            recipe.pop(section, None)
    return recipe


def reconcile(before, scene, design):
    """Persist materials with their owner. Never carry an old base map onto a replaced piece."""
    for name in before.keys() - scene.keys():
        design.get("roles", {}).pop(name, None)
        design.get("materials", {}).pop(name, None)
        for token in list(design.get("_files", {})):
            if token.startswith("materials/" + name + "/"):
                del design["_files"][token]
    for name, p in scene.items():
        old = before.get(name)
        if p is old:
            continue
        if not old and name not in design.get("roles", {}):
            role = "hair" if name.startswith("hair.") else "clothing"
            design.setdefault("roles", {})[name] = dict(parts=[name], region=role, use="geometry")
        a = (old.origin or {}).get("image") if old else None
        b = (p.origin or {}).get("image")
        if a == b and (old is None or p.texture is old.texture):
            continue
        style = design.get("materials", {}).get(name, {})
        file = f"materials/{name}/base"
        if b and p.texture is None:
            design.setdefault("materials", {}).setdefault(name, {})["base"] = b
            design.setdefault("_files", {})[file] = stamp(b)
        else:
            design.get("_files", {}).pop(file, None)
            style.pop("base", None)
            if not style:
                design.get("materials", {}).pop(name, None)
    return design


def rebuild(baseline, design0, values, recipe, cache=None, *, resolve_materials=None):
    from . import designer_face, designer_hair

    # A workspace keeps at most one result per step. Never mutate the stored
    # inputs or share this cache with commits, CLI jobs or other projects.
    scale = values.get("body.scale", 100)
    values = {k: v for k, v in values.items() if k != "body.scale"}
    key_values = tuple(sorted(values.items()))
    shape = cache.get("shape") if cache is not None else None
    if shape and shape[0] == key_values:
        scene = shape[1]
    else:
        scene = designer_face.deform(baseline, values)
        scene = designer_hair.deform(scene, values)
        if cache is not None:
            cache["shape"] = (key_values, scene)
    design = deepcopy(design0)
    for key in SECTIONS:
        if key == "motion":
            continue
        spec = recipe.get(key)
        if not spec:
            continue
        prev = cache.get(key) if cache is not None else None
        if prev and prev[0] is scene and prev[1] == spec and prev[2] == design:
            scene, design = prev[3], deepcopy(prev[4])
            continue
        source = (scene, deepcopy(spec), deepcopy(design)) if cache is not None else None
        m = module(key)
        if key == "materials":
            # Cache the small, immutable layer references. Resolve image bytes
            # only when this paint pass actually needs to run.
            if resolve_materials is not None:
                spec = resolve_materials(spec)
            scene, design = m.paint(scene, spec, design, baseline)
        else:
            before = scene
            scene = m.apply(before, spec)
            if hasattr(m, "design"):
                design = m.design(scene, spec, design)
            reconcile(before, scene, design)
        if cache is not None:
            cache[key] = (*source, scene, deepcopy(design))
    if scale != 100:
        from .designer_shape import scale_scene

        prev = cache.get("scale") if cache is not None else None
        if prev and prev[0] is scene and prev[1] == scale and prev[2] == design:
            scene, design = prev[3], deepcopy(prev[4])
        else:
            before = scene
            source_design = design
            scene, design = scale_scene(scene, design, scale)
            if cache is not None:
                cache["scale"] = (before, scale, source_design, scene, deepcopy(design))
    # New pose translations use the final viewport's world millimetres.
    if recipe.get("motion"):
        design = module("motion").design(scene, recipe["motion"], design)
    for name, original in baseline.items():
        if original.locked:
            require(
                not changed_channels(original, scene.get(name), design0, design, name),
                "部件已锁定",
                "locked",
                part=name,
            )
    if recipe:
        validate(scene, design)
    return scene, design
