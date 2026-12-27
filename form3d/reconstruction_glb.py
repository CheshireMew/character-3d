"""Export one neutral-pose, static, textured Nyxie bust in glTF coordinates."""

import json
import struct

import numpy as np


def xyz(v):
    return v[:, [0, 2, 1]] * [1, 1, -1]


def asset(meshes, textures, records):
    doc = {
        "asset": {"version": "2.0", "generator": "Form3D / Hair reconstruction"},
        "scene": 0,
        "scenes": [{"name": "Nyxie", "nodes": [0, 1]}],
        "nodes": [{"name": "Nyxie", "children": []}, {"name": "Hair", "children": []}],
        "meshes": [],
        "materials": [],
        "textures": [],
        "images": [],
        "accessors": [],
        "bufferViews": [],
    }
    data = bytearray()

    def store(raw, target=0):
        item = {"buffer": 0, "byteOffset": len(data), "byteLength": len(raw)}
        if target:
            item["target"] = target
        doc["bufferViews"].append(item)
        data.extend(raw)
        data.extend(bytes((-len(data)) % 4))
        return len(doc["bufferViews"]) - 1

    def attr(a, position=False):
        indices = a.dtype.kind in "ui"
        if indices:
            a = a.ravel().astype("<u4")
        else:
            a = np.asarray(a, dtype="<f4")
        info = {
            "bufferView": store(a.tobytes(), 34963 if indices else 34962),
            "componentType": 5125 if indices else 5126,
            "count": len(a),
            "type": "SCALAR" if indices else "VEC" + str(a.shape[1]),
        }
        if position:
            info.update(min=a.min(0).tolist(), max=a.max(0).tolist())
        doc["accessors"].append(info)
        return len(doc["accessors"]) - 1

    texture_id = {}
    for key, (mime, raw) in textures.items():
        texture_id[key] = len(doc["textures"])
        doc["textures"].append({"source": len(doc["images"])})
        doc["images"].append({"bufferView": store(raw), "mimeType": mime})
    materials = {}
    for mesh in meshes:
        key = (mesh.kind, mesh.texture)
        if key not in materials:
            pbr = {
                "metallicFactor": 0.56 if mesh.kind == 5 else 0.0,
                "roughnessFactor": 0.43 if mesh.kind == 1 else 0.72,
            }
            mat = {
                "name": {0: "Roots", 1: "Violet", 5: "Champagne"}.get(mesh.kind, mesh.key),
                "doubleSided": mesh.key != "NX_Face",
                "pbrMetallicRoughness": pbr,
            }
            if mesh.texture >= 0:
                tex = {"index": texture_id[mesh.texture]}
                pbr["baseColorTexture"] = tex
                mat["emissiveTexture"] = tex
                mat["emissiveFactor"] = [0.18, 0.18, 0.18]
            materials[key] = len(doc["materials"])
            doc["materials"].append(mat)
        attributes = {"POSITION": attr(xyz(mesh.v) * 0.001, True), "NORMAL": attr(xyz(mesh.normal))}
        if mesh.texture >= 0:
            attributes["TEXCOORD_0"] = attr(mesh.uv)
        else:
            rgb = mesh.color
            if mesh.kind == 1:
                u, t = mesh.uv.T
                rgb = rgb * (0.95 + 0.13 * (1 - u**2) + 0.07 * np.cos(u * 8.0 + mesh.phase))[:, None]
                rgb += np.array([0.08, 0.065, 0.11]) * np.clip((t - 0.53) * 2, 0, 1)[:, None]
                attributes["TEXCOORD_0"] = attr(np.c_[(u + 1) / 2, t])
            attributes["COLOR_0"] = attr(np.clip(rgb, 0, 1) ** 2.2)
        prim = {"attributes": attributes, "indices": attr(mesh.f), "material": materials[key]}
        node = {"name": mesh.key, "mesh": len(doc["meshes"])}
        doc["meshes"].append({"name": mesh.key, "primitives": [prim]})
        if mesh.key in records:
            node["extras"] = {k: records[mesh.key][k] for k in ("parent", "zone", "views", "reflected")}
        doc["nodes"][int(mesh.kind in (0, 1))]["children"].append(len(doc["nodes"]))
        doc["nodes"].append(node)
    doc["buffers"] = [{"byteLength": len(data)}]
    h = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    h += b" " * ((-len(h)) % 4)
    return (
        struct.pack("<4sIII4s", b"glTF", 2, 28 + len(h) + len(data), len(h), b"JSON")
        + h
        + struct.pack("<I4s", len(data), b"BIN\0")
        + data
    )
