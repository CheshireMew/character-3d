"""Export one neutral-pose, static, textured Nyxie bust in glTF coordinates."""

import numpy as np

from .glb import GLB
from .glb_space import millimeters
from .glb_space import world as xyz
from .validation import require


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
    builder = GLB(doc, bytearray())

    def attr(a, position=False):
        if a.dtype.kind in "ui":
            return builder.acc(a.ravel(), "I", target=34963)
        return builder.acc(a, target=34962, limits=position)

    texture_id = {}
    for key, (mime, raw) in textures.items():
        texture_id[key] = len(doc["textures"])
        doc["textures"].append({"source": len(doc["images"])})
        doc["images"].append({"bufferView": builder.view(raw), "mimeType": mime})
    materials = {}
    for mesh in meshes:
        key = (mesh.kind, mesh.texture)
        if key not in materials:
            pbr = {
                "metallicFactor": 0.56 if mesh.kind == 5 else 0.0,
                "roughnessFactor": 0.43 if mesh.kind == 1 else 0.72,
            }
            mat = {
                "name": {0: "Roots", 1: "Violet", 5: "Champagne", 6: "Midnight"}.get(mesh.kind, mesh.key),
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
            if mesh.kind in (1, 6):
                u, t = mesh.uv.T
                rgb = rgb * (0.95 + 0.13 * (1 - u**2) + 0.07 * np.cos(u * 8.0 + mesh.phase))[:, None]
                if mesh.kind == 1:
                    rgb += np.array([0.08, 0.065, 0.11]) * np.clip((t - 0.53) * 2, 0, 1)[:, None]
                attributes["TEXCOORD_0"] = attr(np.c_[(u + 1) / 2, t])
            attributes["COLOR_0"] = attr(np.clip(rgb, 0, 1) ** 2.2)
        prim = {"attributes": attributes, "indices": attr(mesh.f), "material": materials[key]}
        node = {"name": mesh.key, "mesh": len(doc["meshes"])}
        doc["meshes"].append({"name": mesh.key, "primitives": [prim]})
        if mesh.key in records:
            node["extras"] = {k: records[mesh.key][k] for k in ("parent", "zone", "views", "reflected")}
        doc["nodes"][int(mesh.kind in (0, 1, 6))]["children"].append(len(doc["nodes"]))
        doc["nodes"].append(node)
    if not textures:
        doc.pop("textures")
        doc.pop("images")
    for i in (0, 1):
        if not doc["nodes"][i]["children"]:
            doc["nodes"][i].pop("children")
            doc["scenes"][0]["nodes"].remove(i)
    return builder.build()


def register(meshes):
    # Validate the exact positions that survive glTF's float32 conversion.
    for m in meshes:
        raw = (xyz(m.v) * 0.001).astype("<f4")
        m.v = np.ascontiguousarray(millimeters(raw))
        require(np.isfinite(m.normal).all(), f"{m.key} 法线无效")
