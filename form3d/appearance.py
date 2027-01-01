"""Inspect what is in a GLB. This is not an assessment of the artistic result."""

from collections import Counter
from pathlib import Path

from .validation import fields, require
from .file_info import stamp
from .glb_container import container

MAPS = {
    "base": "baseColorTexture",
    "normal_map": "normalTexture",
    "orm": "metallicRoughnessTexture",
    "occlusion": "occlusionTexture",
    "emissive": "emissiveTexture",
}
ATTR = {
    "normals": "NORMAL",
    "uv": "TEXCOORD_0",
    "tangents": "TANGENT",
    "colors": "COLOR_0",
}
FEATURES = (
    *MAPS,
    *ATTR,
    "blend",
    "mask",
    "metal",
    "finish",
    "outline",
    "skin",
    "morphs",
    "lit",
    "unlit",
)
FILE_FEATURES = ("lighting", "animations")


def document(path):
    """Read only the JSON and chunk boundaries, even for a large production model."""
    path = Path(path)
    doc, offset = container(path)
    require(
        len(doc["buffers"]) == 1
        and "uri" not in doc["buffers"][0]
        and offset is not None,
        "需要完整、内嵌的 GLB 2.0",
        "invalid_glb",
    )
    return doc


def inventory(doc):
    def item(key, index):
        rows = doc.get(key, [])
        require(
            type(index) is int and 0 <= index < len(rows),
            "GLB 引用越界",
            table=key,
            index=index,
        )
        return rows[index]

    scene = item("scenes", doc.get("scene", 0))
    used = set()
    seen = set()
    skins = set()
    active = set()
    pending = list(scene.get("nodes", []))
    while pending:
        i = pending.pop()
        if i in seen:
            continue
        seen.add(i)
        node = item("nodes", i)
        pending.extend(node.get("children", []))
        if "mesh" in node:
            item("meshes", node["mesh"])
            active.add(node["mesh"])
            if "skin" in node:
                item("skins", node["skin"])
                skins.add(node["mesh"])
    require(active, "默认场景内没有网格")
    entries, counts, issues = {}, Counter(), []
    for i in sorted(active):
        m = doc["meshes"][i]
        name = m.get("name") or f"#{i}"
        if name in entries:
            name = f"{name}#{i}"
            require(name not in entries, "网格名称冲突")
        rows = entries[name] = []
        for j, p in enumerate(m["primitives"]):
            attrs = p["attributes"]
            pos = item("accessors", attrs["POSITION"])
            mat = item("materials", p["material"]) if "material" in p else {}
            pbr = mat.get("pbrMetallicRoughness", {})
            extras = mat.get("extras", {})
            unlit = "KHR_materials_unlit" in mat.get("extensions", {})
            found = {"unlit" if unlit else "lit"}
            for token, a in ATTR.items():
                if a in attrs:
                    require(
                        item("accessors", attrs[a])["count"] == pos["count"],
                        "顶点通道长度变化",
                        mesh=name,
                    )
                    found.add(token)
            for token, slot in MAPS.items():
                ref = (pbr if token in ("base", "orm") else mat).get(slot)
                if ref is None:
                    continue
                t = item("textures", ref["index"])
                ix = t.get(
                    "source",
                    t.get("extensions", {}).get("KHR_texture_basisu", {}).get("source"),
                )
                image = item("images", ix)
                uv = (
                    ref.get("extensions", {})
                    .get("KHR_texture_transform", {})
                    .get("texCoord", ref.get("texCoord", 0))
                )
                if f"TEXCOORD_{uv}" not in attrs:
                    issues.append(
                        {
                            "mesh": name,
                            "primitive": j,
                            "channel": token,
                            "reason": "missing_uv",
                            "uv": uv,
                        }
                    )
                    continue
                if "bufferView" in image:
                    v = item("bufferViews", image["bufferView"])
                    start = v.get("byteOffset", 0)
                    require(
                        v.get("buffer", 0) == 0
                        and start >= 0
                        and v["byteLength"] > 0
                        and start + v["byteLength"] <= doc["buffers"][0]["byteLength"],
                        "贴图数据越界",
                        mesh=name,
                    )
                elif not image.get("uri", "").startswith("data:"):
                    issues.append(
                        {
                            "mesh": name,
                            "primitive": j,
                            "channel": token,
                            "reason": "external_image",
                        }
                    )
                    continue
                used.add(ix)
                found.add(token)
            if mat.get("alphaMode") in ("BLEND", "MASK"):
                found.add(mat["alphaMode"].lower())
            if not unlit and pbr.get("metallicFactor", 1) > 0:
                found.add("metal")
            if extras.get("form3dFinish"):
                found.add("finish")
            if extras.get("form3dOutline"):
                found.add("outline")
            if p.get("targets"):
                found.add("morphs")
            if i in skins and {"WEIGHTS_0", "JOINTS_0"} <= attrs.keys():
                found.add("skin")
            rows.append(
                {
                    "features": sorted(found),
                    "finish": extras.get("form3dFinish"),
                    "outline": extras.get("form3dOutline"),
                    "emission": mat.get("emissiveFactor", [0, 0, 0]),
                    "normal_scale": mat.get("normalTexture", {}).get("scale", 1),
                    "occlusion_strength": mat.get("occlusionTexture", {}).get(
                        "strength", 1
                    ),
                    "cutoff": mat.get("alphaCutoff", 0.5),
                    "double_sided": mat.get("doubleSided", False),
                    "color": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                    "alpha": mat.get("alphaMode", "OPAQUE"),
                    "roughness": pbr.get("roughnessFactor", 1),
                    "metallic": pbr.get("metallicFactor", 1),
                }
            )
            counts.update(found)
        require(rows, "空网格", mesh=name)
    lights = scene.get("extras", {}).get("form3d", {}).get("lighting")
    return {
        "meshes": len(entries),
        "primitives": sum(map(len, entries.values())),
        "images": len(used),
        "channels": dict(counts),
        "lighting": lights,
        "animations": len(doc.get("animations", [])),
        "by_mesh": entries,
        "issues": issues,
    }


def assess(doc, options=None):
    options = {} if options is None else options
    fields(options, "against requires details")
    require(type(options.get("details", False)) is bool, "details 需要布尔值")
    now = inventory(doc)
    meshes = now.pop("by_mesh")
    need = options.get("requires", {})
    require(isinstance(need, dict), "requires 需要部件名到通道列表的映射")
    for name, expected in need.items():
        require(
            isinstance(expected, list)
            and expected
            and all(
                k in FEATURES or (name == "*" and k in FILE_FEATURES) for k in expected
            ),
            "检查通道无效",
            mesh=name,
        )
        if name == "*":
            present = set(now["channels"]) | {k for k in FILE_FEATURES if now[k]}
            rows = [present]
        else:
            rows = [set(r["features"]) for r in meshes.get(name, [])]
        if not rows:
            now["issues"].append({"mesh": name, "reason": "missing_mesh"})
        for i, present in enumerate(rows):
            lost = sorted(set(expected) - present)
            if lost:
                now["issues"].append(
                    {
                        "mesh": name,
                        "primitive": None if name == "*" else i,
                        "reason": "missing",
                        "channels": lost,
                    }
                )
    broken = bool(now["issues"])
    if "against" in options:
        old = inventory(document(options["against"]))
        previous = old.pop("by_mesh")
        missing = sorted(previous.keys() - meshes.keys())
        changed = {}
        for name in sorted(previous.keys() & meshes.keys()):
            left, right = previous[name], meshes[name]
            if left != right:
                changed[name] = {"before": left, "after": right}
        now["comparison"] = {
            "source": stamp(options["against"]),
            "baseline": old,
            "missing_meshes": missing,
            "added_meshes": sorted(meshes.keys() - previous.keys()),
            "changed": changed,
            "lost_channels": sorted(old["channels"].keys() - now["channels"].keys()),
            "lighting_changed": old["lighting"] != now["lighting"],
        }
        if (
            missing
            or changed
            or meshes.keys() - previous.keys()
            or old["issues"]
            or old["lighting"] != now["lighting"]
            or old["animations"] > now["animations"]
        ):
            now["issues"].append({"reason": "baseline_change"})
    if options.get("details"):
        now["by_mesh"] = meshes
    now.update(
        state="fail" if broken else "review" if now["issues"] else "measured",
        scope="active_scene_declarations",
        runtime="not_rendered",
        colors_only=bool(now["channels"].get("colors")) and not now["images"],
    )
    return now


def vertex_art(gl, attrs, count, selection=slice(None)):
    """Read the UV and linear vertex colour attributes independently."""
    import numpy as np

    from .glb_accessors import unpack

    if "TEXCOORD_0" not in attrs and "COLOR_0" not in attrs:
        return None
    art = np.ones((count, 6), dtype=np.float32)
    art[:, :2] = 0.0
    for key, start in (("TEXCOORD_0", 0), ("COLOR_0", 2)):
        if key not in attrs:
            continue
        index = attrs[key]
        a = unpack(gl, index)[selection]
        if a.dtype.kind == "u":
            require(
                gl.d["accessors"][index].get("normalized"),
                "整数 UV 和颜色必须按比例归一化",
            )
            a = a / np.iinfo(a.dtype).max
        require(a.shape[1] in ((2,) if start == 0 else (3, 4)), "顶点通道维数无效")
        art[:, start : start + a.shape[1]] = a
    return art


def decoded_parts(gl, parts):
    """Reconstruct the inspection draw from exported buffers, never the source paint."""
    import numpy as np

    from .geometry import Part
    from .glb_space import millimeters
    from .glb_accessors import image_range as _image
    from .glb_accessors import unpack

    doc = gl.d
    meshes = {m["name"]: m for m in doc["meshes"]}
    images, result = {}, {}
    for name, old in parts.items():
        original = old.origin or {}
        external = bool(original.get("_runtime"))
        mesh = meshes[original["mesh"] if external else name]
        require(len(mesh["primitives"]) == 1, "材质回读需要逐部件单图元", part=name)
        prim = mesh["primitives"][0]
        attrs = prim["attributes"]
        # Preserved actors can split the eyes in the inspector only. Their index
        # sets were checked against the original topology in playback.preserved.
        ix = old.source_ids if external else slice(None)

        v = millimeters(unpack(gl, attrs["POSITION"])[ix])
        normals = (
            millimeters(unpack(gl, attrs["NORMAL"])[ix]) * 0.001
            if "NORMAL" in attrs
            else None
        )
        faces = unpack(gl, prim["indices"]).reshape(-1, 3)
        if external:
            inverse = np.full(
                doc["accessors"][attrs["POSITION"]]["count"], -1, dtype=np.int64
            )
            inverse[ix] = np.arange(len(v))
            mapped = inverse[faces]
            keep = mapped >= 0
            require(
                np.array_equal(keep.all(1), keep.any(1)), "拆件存在跨区面", part=name
            )
            faces = mapped[keep.all(1)]
            require(np.array_equal(faces, old.f), "回读索引与拆件不符", part=name)
        art = vertex_art(gl, attrs, len(v), ix)
        mat = doc["materials"][prim["material"]]
        pbr = mat.get("pbrMetallicRoughness", {})
        info = {
            "kind": "readback",
            "_material": mat,
            "_decoded": {},
            "_color_only": "TEXCOORD_0" not in attrs,
            "_color": pbr.get("baseColorFactor", [1] * 4),
            "_metal": pbr.get("metallicFactor", 1.0),
            "_rough": pbr.get("roughnessFactor", 1.0),
            "alpha": mat.get("alphaMode", "OPAQUE"),
            "single_sided": not mat.get("doubleSided", False),
        }
        for token, key in (
            ("base", "_albedo"),
            ("orm", "_mr"),
            ("normal_map", "_normal"),
            ("occlusion", "_occlusion"),
            ("emissive", "_emissive"),
        ):
            ref = (pbr if token in ("base", "orm") else mat).get(MAPS[token])
            if ref is None:
                continue
            start, length = info[key] = _image(doc, 0, ref)
            if (start, length) not in images:
                images[start, length] = bytes(gl.bin[start : start + length])
            info["_decoded"][key] = images[start, length]
        result[name] = Part(
            name, v, faces, "#ffffff", origin=info, art=art, shading=normals
        )
    return result
