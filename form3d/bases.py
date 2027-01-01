"""Form3D adapters for the local character-3d library and supplied .blend files."""

import base64
import hashlib
import json
import re
from io import BytesIO
from pathlib import Path

import numpy as np

from .blender_process import blender
from .geometry import Part
from .validation import fields, positive, require, vec

ROOT = Path(__file__).resolve().parents[1]
LIBRARY = ROOT / "assets" / "bases"
CATALOG = ROOT / "references" / "bases.json"
SOURCE = "kind version select source parts only controls adjustments prefix locked scale offset_mm mount geometry_only blender"
COMMANDS = {
    "base_select": "role requires ratios pixels max_error",
    "base_compare": "sources shots size mode camera out",
    "base_inspect": "version source blender",
}
PROFILES = json.loads(Path(__file__).with_name("actor_profiles.json").read_text(encoding="utf8"))
PARTS = {k: v["objects"] for k, v in PROFILES["bases"].items()}
FACE = {
    "blink": ["blink"],
    "jaw": ["jawOpen"],
    "wink": ["blink.L", "blink.R"],
    "vowels": ["aa", "ih", "ou", "ee", "oh"],
    "smile": ["smile.L", "smile.R"],
}
REGION = PROFILES["regions"]
BONES = {k: v for k,v in PROFILES["bones"].items() if k in ("hips","head","neck","spine")}


def records(path):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = {x["version"]: x for x in data["models"]}
    require(len(rows) == len(data["models"]), "底模清单版本重复", "mapping")
    return rows


def controls(version, catalog):
    result = {}
    head = next((v for v, r in catalog.items() if r.get("pair") == version), version)
    for part in PARTS[version]:
        if part == "face" or part.startswith("eye."):
            for group, keys in catalog[head]["bindings"].items():
                aliases = ["smile"] if group == "smile" and len(keys) == 1 else FACE[group]
                require(len(keys) == len(aliases), f"{head} 的 {group} 数量有变化", "mapping")
                result.setdefault(part, {}).update(zip(aliases, keys))
        elif part == "body" or REGION.get(part) == "clothing":
            for name in catalog[version]["bindings"]["proportion"]:
                if part != "socks" or name != "Spine_Slim":
                    result.setdefault(part, {})[name] = name
    return result


def criteria(q):
    role = q.get("role", "all")
    require(role in ("all", "body", "head", "assembly"), "role 需要 all、body、head 或 assembly")
    features = q.get("requires", [])
    require(
        isinstance(features, list) and all(isinstance(x, str) and x for x in features),
        "requires 需要能力名称数组",
    )
    ratios = q.get("ratios", {})
    if "pixels" in q:
        px = q["pixels"]
        fields(px, "width height eyes depth")
        require("ratios" not in q and {"width", "height"} <= px.keys(), "pixels 和 ratios 二选一，像素需要宽高")
        for k, x in px.items():
            positive(x, k)
        ratios = {"width_height": px["width"] / px["height"]}
        if "eyes" in px:
            ratios["eye_separation"] = px["eyes"] / px["width"]
        if "depth" in px:
            ratios["depth_height"] = px["depth"] / px["height"]
    fields(ratios, "width_height depth_height eye_separation")
    for k, x in ratios.items():
        positive(x, k)
    if ratios:
        require(role != "all", "指定测量值时需明确 role。assembly 按配套头部比例筛选")
    limit = q.get("max_error")
    if "max_error" in q:
        require(
            ratios and type(limit) in (int, float) and np.isfinite(limit) and limit >= 0,
            "max_error 需配合测量值使用，单位是相对误差",
        )
    return role, set(features), ratios, limit


def select(q, version=None):
    """Intersect the reviewed catalog and the generated index. Never scan downloads."""
    role, required, ratios, limit = criteria(q)
    catalog = records(CATALOG)
    index = LIBRARY / "library.json"
    local = records(index) if index.is_file() else {}
    matches, excluded = [], []
    for name, item in catalog.items():
        if name not in PARTS or version is not None and name != version:
            continue
        if role not in ("all", item["role"]):
            continue
        row = local.get(name, {})
        profile = item["profile"]
        path = LIBRARY / (name + ".blend")
        paired = next((n for n, x in catalog.items() if x.get("pair") == name), None)
        features = set(row.get("features", []))
        if paired:
            features.update(catalog[paired]["bindings"])
        measured = local.get(paired, {}) if paired else row
        values = measured.get("ratios", {})
        available = sorted(features)
        out = {
            "version": name,
            "role": item["role"],
            "source": {"kind": "base", "version": name},
            "objects": dict(PARTS[name]),
            "features": available,
            "ratios": values,
            "notes": item["notes"],
            "credit": profile["credit"],
            "license": profile["license"],
            "url": profile["url"],
        }
        if paired:
            out.update(measured_from=paired, notes=item["notes"] + " " + catalog[paired]["notes"])
        issues = []
        if not row or not path.is_file():
            issues.append("missing_local")
        elif (
            row.get("role") != item["role"]
            or row.get("object") != item["object"]
            or row.get("bindings") != item["bindings"]
            or not any(c.get("sha256") == profile["sha256"] for c in row.get("credits", []))
        ):
            issues.append("catalog_mismatch")
        elif hashlib.sha256(path.read_bytes()).hexdigest() != row.get("sha256"):
            issues.append("changed_master")
        if row.get("missing_textures") or any(
            not (LIBRARY / "sources" / Path(item["source"]).parent / f).is_file()
            for f in profile.get("colors", {}).values()
        ):
            issues.append("missing_textures")
        missing = sorted(required - features)
        unknown = sorted(ratios.keys() - values.keys())
        if missing:
            issues.append("requirements")
        if unknown:
            issues.append("missing_measurements")
        errors = {k: abs(values[k] / x - 1) for k, x in ratios.items() if k in values}
        out.update(errors=errors, score=sum(errors.values()) / len(errors) if errors and not unknown else None)
        if limit is not None and any(x > limit for x in errors.values()):
            issues.append("over_limit")
        if issues:
            excluded.append(dict(out, reasons=issues, missing=missing, unknown=unknown))
        else:
            matches.append(out)
    matches.sort(key=lambda x: x["score"] or 0)
    return {
        "matches": matches,
        "excluded": excluded,
        "metric": "按各比例平均相对误差升序。max_error 限制每一项。无测量时按清单顺序列出，不判断外观。",
        "guide": str(CATALOG.with_name("bases.md")),
    }


def resolve(q):
    require(
        len({"version", "source", "select"} & q.keys()) == 1, "version、select、自有 .blend 路径 source 三选一"
    )
    if "select" in q:
        spec = q["select"]
        fields(spec, COMMANDS["base_select"])
        require(spec.get("role") in ("body", "head", "assembly"), "自动选模需要明确 role")
        result = select(spec)
        matches = result["matches"]
        require(
            len(matches) == 1,
            "没有唯一匹配，请按原画确定 version 后再建模",
            "ambiguous" if matches else "unavailable",
            **result,
        )
        return LIBRARY / (matches[0]["version"] + ".blend"), matches[0]
    if "version" in q:
        version = q["version"]
        require(isinstance(version, str) and version in PARTS, "未登记的底模版本", "unavailable")
        result = select({}, version)
        require(
            result["matches"] and version in PARTS,
            "底模不在正式库或当前不可用",
            "unavailable",
            version=version,
            excluded=result["excluded"],
            guide=result["guide"],
        )
        return LIBRARY / (version + ".blend"), result["matches"][0]
    path = Path(q["source"]).resolve(strict=True)
    require(
        path.suffix.lower() == ".blend" and path.is_file(), "自有模型请提供 .blend，其他格式先用 base-import"
    )
    require(not path.is_relative_to(LIBRARY), "库中模型请用 version，避免绕过母版状态检查")
    return path, None


def exchange(q, path, **payload):
    result = blender(q, path, "blender_base.py", json.dumps(payload).encode(), memory=True)
    require("failure" not in result, result.get("failure", "底模读取失败"), "mapping")
    return result


def inspect(q):
    path, entry = resolve(q)
    data = exchange(q, path, inspect=True)
    if entry:
        data["candidate"] = entry
    else:
        data["source"] = {
            "kind": "base",
            "source": str(path),
            "parts": {f"mesh{i + 1}": o["name"] for i, o in enumerate(data["objects"])},
        }
    return data


def names_for(rig, prefix):
    """Keep a reversible name map for Blender names incompatible with Three.js."""
    names = {}
    used = set()
    for bone in rig:
        name = bone["name"]
        stem = re.sub(r"[.\[\]:/]", "_", prefix + name)
        candidate = stem
        suffix = 1
        while candidate in used:
            candidate = stem + "_" + str(suffix)
            suffix += 1
        names[name] = candidate
        used.add(candidate)
    return names


def artwork(data, i, row, faces, count):
    """Keep corner UVs independent of editable vertices. Atlas packed colour layers in memory."""
    from PIL import Image

    if f"uv{i}" not in data:
        return None, None, None
    uv = data[f"uv{i}"].copy()
    texture = None
    if "packed" in row:
        # Stack material slots with bleed padding. Preserve UVs spanning adjacent tiles.
        slots = data[f"slots{i}"]
        layers = []
        for slot in row["packed"]:
            with Image.open(BytesIO(data[f"tex{i}_{slot}"].tobytes())) as image:
                pixels = np.asarray(image.convert("RGBA"))
            if str(slot) in row.get("tints", {}):
                rgb = np.maximum(0, vec(row["tints"][str(slot)])) ** (1 / 2.2)
                pixels = np.clip(np.rint(pixels * np.r_[rgb, 1.0]), 0, 255).astype(np.uint8)
            mask = slots == slot
            coords = uv[mask]
            lo = np.floor(coords.min(axis=(0, 1)) + 1e-6)
            tiles = np.maximum(1, np.ceil(coords.max(axis=(0, 1)) - lo - 1e-6)).astype(int)
            require(tiles.max() <= 4, "多材质 UV 超出四个重复单元，请先整理贴图")
            tile = np.tile(pixels, (tiles[1], tiles[0], 1))
            uv[mask] = (coords - lo) * pixels.shape[1::-1] + [2, 2 + sum(len(a) for a in layers)]
            layers.append(np.pad(tile, ((2, 2), (2, 2), (0, 0)), mode="wrap"))
        width = max(a.shape[1] for a in layers)
        height = sum(len(a) for a in layers)
        atlas = Image.new("RGBA", (width, height))
        y = 0
        for a in layers:
            atlas.paste(Image.fromarray(a), (0, y))
            y += len(a)
        uv /= [width, height]
        output = BytesIO()
        atlas.save(output, "PNG", compress_level=2)
        texture = np.frombuffer(output.getvalue(), np.uint8)
    art = np.ones((count, 6), dtype="f")
    art[faces, :2] = uv
    return art, None if np.array_equal(art[faces, :2], uv) else uv, texture


def mount_head(spec, meta, data, rig, objects, scale, offset):
    """Replace the donor head joint with the host joint and retain its weighted descendants."""
    fields(spec, "bone from_bone height_mm anchor_mm")
    host = {bone["name"]: i for i, bone in enumerate(rig)}
    target = spec["bone"]
    require(target in host, "先导入身体，再指定已有的头骨", "mapping", available=list(host))
    bones = meta.get("rig", [])
    bone_ids = {bone["name"]: i for i, bone in enumerate(bones)}
    source = spec.get("from_bone", next((b for b in BONES["head"] if b in bone_ids), None))
    if "height_mm" in spec:
        require("face" in objects, "按脸高适配需要名为 face 的部件")
        face = data[f"v{list(objects).index('face')}"]
        scale = positive(spec["height_mm"], "height_mm") / positive(float(np.ptp(face[:, 2])), "脸高")
    if bones:
        require(source in bone_ids and "anchor_mm" not in spec, "有骨架的头部用 from_bone 指定头骨")
        anchor = vec(bones[bone_ids[source]]["head_mm"])
    else:
        require("anchor_mm" in spec and not source, "无骨架头部请给出原坐标系的 anchor_mm")
        anchor = vec(spec["anchor_mm"])
    location = vec(rig[host[target]]["head_mm"]) + offset - anchor * scale
    retain = set()
    for i in range(len(objects)):
        skin = data.get(f"skin{i}")
        if skin is None:
            continue
        for j in np.unique(skin[:, :4][skin[:, 4:] > 0]).astype(int):
            name = bones[j]["name"]
            while name != source:
                require(name in bone_ids, "所选网格受头骨之外的骨骼影响，无法独立挂接", "mapping")
                retain.add(name)
                name = bones[bone_ids[name]]["parent"]
    children = [b for b in bones if b["name"] in retain]
    remap = np.full(len(bones), host[target], dtype=int)
    for i, b in enumerate(children, len(rig)):
        remap[bone_ids[b["name"]]] = i
    for i in range(len(objects)):
        key = f"skin{i}"
        if key in data:
            skin = data[key]
            skin[:, :4] = remap[skin[:, :4].astype(int)]
        else:
            skin = np.zeros((len(data[f"v{i}"]), 8), dtype="f")
            skin[:, 0], skin[:, 4] = host[target], 1
            data[key] = skin
    return children, source, target, scale, location


def load(q, rig):
    """Return parts plus their rest skeleton. All Blender transfer is in memory."""
    fields(q, SOURCE)
    path, entry = resolve(q)
    require(not entry or "parts" not in q, "正式库的部件名固定，请用 only 选择")
    objects = entry["objects"] if entry else q.get("parts")
    require(
        isinstance(objects, dict)
        and objects
        and all(isinstance(x, str) and x for x in objects.values())
        and len(set(objects.values())) == len(objects),
        "parts 需要部件名到唯一 Blender 网格名的映射",
    )
    only = q.get("only", list(objects))
    require(
        isinstance(only, list) and only and len(only) == len(set(only)) and set(only) <= objects.keys(),
        "only 中有未知或重复部件",
        "mapping",
        available=list(objects),
    )
    selected = {name: objects[name] for name in only}
    scale = positive(q.get("scale", 1), "scale")
    offset = vec(q.get("offset_mm", [0, 0, 0]))
    prefix = q.get("prefix", "")
    require(
        isinstance(prefix, str) and re.fullmatch(r"[\w-]*", prefix), "prefix 请用文字、数字、下划线或短横线"
    )
    geometry = q.get("geometry_only", False)
    require(
        type(geometry) is bool and not (geometry and (q.get("controls") or q.get("adjustments"))),
        "geometry_only 不导入形态键和权重",
    )
    requested = q.get("controls", {})
    adjustments = q.get("adjustments", {})
    mapping = controls(entry["version"], records(CATALOG)) if entry and not geometry else {}
    static = {n: set(items) for n, items in mapping.items() if n == "body" or REGION.get(n) == "clothing"}
    for group in (requested, adjustments):
        require(isinstance(group, dict) and group.keys() <= selected.keys(), "形态键映射需按已选部件指定")
        for n, items in group.items():
            require(
                isinstance(items, dict)
                and all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in items.items()),
                "需要控制名到原形态键名的映射",
            )
            if group is adjustments:
                require(not items.keys() & requested.get(n, {}).keys(), "同一控制不能同时用于表情与调形")
                static.setdefault(n, set()).update(items)
            else:
                static.setdefault(n, set()).difference_update(items)
            mapping.setdefault(n, {}).update(items)
            require(len(set(mapping[n].values())) == len(mapping[n]), "一个形态键不能重复映射")
    payload = exchange(q, path, parts=selected, controls=mapping, geometry_only=geometry)
    meta = payload["meta"]
    with np.load(BytesIO(base64.b64decode(payload.pop("data"))), allow_pickle=False) as raw:
        data = dict(raw)
    original = meta.get("rig", [])
    joint = None
    if "mount" in q:
        require(
            not geometry and not ("scale" in q and "height_mm" in q["mount"]),
            "mount 需保留绑定，scale 与 height_mm 二选一",
        )
        original, joint, target, scale, offset = mount_head(
            q["mount"], meta, data, rig, selected, scale, offset
        )
    names = names_for(original, prefix)
    bones = [
        {
            "name": names[b["name"]],
            "parent": target if joint and b["parent"] == joint else names.get(b["parent"]),
            "head_mm": (vec(b["head_mm"]) * scale + offset).tolist(),
            "tail_mm": (vec(b["tail_mm"]) * scale + offset).tolist(),
        }
        for b in original
    ]
    aliases = {prefix + k: names[n] for k, options in BONES.items() for n in options if n in names}
    require(
        not (set(names.values()) & {b["name"] for b in rig}),
        "骨名冲突。原配头身请从同一来源用 only 选择部件，独立骨架请设置 prefix",
        "mapping",
    )
    out = []
    for i, part in enumerate(meta["parts"]):
        n = part["name"]
        morphs = data.get(f"m{i}")
        links = part.get("controls", {})
        absent = (requested.get(n, {}).keys() | adjustments.get(n, {}).keys()) - links.keys()
        require(not absent, "指定的形态键没有实际位移", "mapping", part=n, controls=sorted(absent))
        skin = data.get(f"skin{i}")
        if skin is not None and "mount" not in q:
            skin[:, :4] += len(rig)
        v = data[f"v{i}"] * scale + offset
        faces = data[f"f{i}"]
        art, corners, texture = artwork(data, i, part, faces, len(v))
        info = {
            "kind": "base",
            "version": entry["version"] if entry else None,
            "region": REGION.get(n, n.split(".")[0]),
            "file": meta["file"],
            "object": part["object"],
            "frame": meta["frame"],
            "anchor": None,
            "binding": part["binding"],
            "reason": part["reason"],
            "material": None,
            "credit": {k: entry[k] for k in ("credit", "license", "url")}
            if entry
            else {"license": "unverified"},
            "controls": {prefix + k: key for k, key in links.items()},
            "adjustments": [prefix + k for k in links if k in static.get(n, set())],
            "reduced_weights": part.get("reduced", 0),
            "scale": scale,
            "offset_mm": offset.tolist(),
            "geometry_only": geometry,
            "alpha": "MASK" if texture is not None else "OPAQUE",
        }
        if "image" in part:
            info["image"] = part["image"]
        if "mount" in q:
            info["mount"] = q["mount"]
        if i == 0 and bones:
            info.update(_bones=aliases, _original_bones=names)
        color = "#ffffff" if texture is not None or "image" in part else "#adc6d0"
        out.append(
            Part(
                prefix + n,
                v,
                faces,
                color,
                q.get("locked", False),
                info,
                data[f"ids{i}"],
                skin=skin,
                morphs=morphs * scale if morphs is not None else None,
                art=art,
                corners=corners,
                texture=texture,
            )
        )
    rig.extend(bones)
    return out


def summary(parts, design):
    from .performance import skeleton

    items = {}
    for n, p in parts.items():
        o = p.origin or {}
        if o.get("kind") != "base":
            continue
        items[n] = {
            "version": o["version"],
            "object": o["object"],
            "binding": o["binding"],
            "mount": o.get("mount"),
            "bound": p.skin is not None,
            "locked": p.locked,
            "reduced_weights": o["reduced_weights"],
            "height_mm": float(np.ptp(p.v[:, 2])),
            "controls": list(o["controls"]),
            "adjustments": o["adjustments"],
            "texture": "embedded" if p.texture is not None else "external" if "image" in o else None,
        }
    return {
        "parts": items,
        "bones": len(skeleton(parts)),
        "expressions": list(design.get("expressions", {})),
        "scope": "工程保存选中的网格、权重和控制。回写仅在原母版上另存几何改动，不自动合并骨架。",
    }


def fit(scene, edit, check_update):
    """Absolute sliders on a proposal, using the same named key on matching clothes."""
    from dataclasses import replace

    fields(edit, "op part values follow limit_mm")
    name = edit["part"]
    origin = scene[name].origin or {}
    require(origin.get("kind") == "base", "base_fit 只接受底模部件")
    values = edit["values"]
    require(
        isinstance(values, dict) and values and set(values) <= set(origin["adjustments"]),
        "请用已导入的调形控制",
        available=origin["adjustments"],
    )
    require(all(type(v) in (int, float) and 0 <= v <= 1 for v in values.values()), "调形强度范围是 0 到 1")
    limit = positive(edit["limit_mm"], "limit_mm")
    follow = edit.get("follow", origin["region"] == "body")
    require(type(follow) is bool, "follow 应为布尔值")
    updates = []
    for n, p in scene.items():
        info = p.origin or {}
        if n != name and (not follow or info.get("kind") != "base" or info["file"] != origin["file"]):
            continue
        if n != name and "follow" not in edit and info["region"] != "clothing":
            continue
        linked = {
            k: v
            for k, v in values.items()
            if k in info["adjustments"] and info["controls"][k] == origin["controls"][k]
        }
        if not linked:
            continue
        current = info.get("values", {})
        delta = np.zeros_like(p.v)
        for k, v in linked.items():
            delta += p.morphs[list(info["controls"]).index(k)].astype(float) * (v - current.get(k, 0))
        if not np.any(delta):
            continue
        require(not p.locked, f"联动会修改锁定部件 {n}", "locked", part=n)
        updated = replace(p, v=p.v + delta, origin=dict(info, values={**current, **linked}))
        result = check_update(p, updated, limit)
        scene[n] = updated
        updates.append(dict(result, values=linked))
    require(updates, "调形值没有变化", "unchanged")
    return {"op": "base_fit", "part": name, "changes": updates}


def deformation(rest0, pose0, rest1, pose1):
    """Compare the same triangulated edges under the same controls in two revisions."""
    moves = [np.linalg.norm(p.v - r.v, axis=1) for r, p in ((rest0, pose0), (rest1, pose1))]
    old_peak, peak = (float(a.max()) for a in moves)
    if max(old_peak, peak) <= 1e-3:
        return None
    faces = rest0.f
    edges = np.vstack([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    a, b = np.unique(np.sort(edges, axis=1), axis=0).T

    def lengths(p):
        return np.linalg.norm(p.v[a] - p.v[b], axis=1)

    old, now = lengths(rest0), lengths(rest1)
    valid = (old > 1.0e-4) & (now > 1.0e-4)
    before = np.divide(lengths(pose0), old, out=np.ones_like(old), where=valid)
    after = np.divide(lengths(pose1), now, out=np.ones_like(now), where=valid)
    active = valid & (np.maximum(moves[1][a], moves[1][b]) > 1.0e-3)
    worse = int(((after > 3) & (after > before * 1.1)).sum())
    collapsed = int(((after < 0.01) & (before >= 0.01)).sum())
    return {
        "baseline_peak_mm": old_peak,
        "peak_mm": peak,
        "p99_edge_ratio": float(np.percentile(after[active], 99)) if active.any() else None,
        "over_limit": int((after > 3).sum()),
        "collapsed": int((after < 0.01).sum()),
        "worse_over_limit": worse,
        "new_collapsed": collapsed,
        "regression_free": bool(not worse and not collapsed and peak > 1.0e-3 and peak >= old_peak * 0.5),
    }
