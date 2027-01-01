"""Card mesh geometry and GLB export shared by hair and ink decks."""

from dataclasses import dataclass

import numpy as np

from .glb import GLB
from .glb_space import world as xyz
from .hair.geometry import clearance, ease, length, unit


def outside(p, head, gap):
    margin, normal = clearance(head, p)
    return p + normal * np.maximum(0.0, gap - margin)[..., None]


@dataclass
class Mesh:
    name: str
    v: np.ndarray
    f: np.ndarray
    uv: np.ndarray
    color: np.ndarray
    normal: np.ndarray
    group: str


def face_normals(v, f):
    a, b, c = v[f].transpose(1, 0, 2)
    ns = np.cross(b - a, c - a)
    n = np.zeros_like(v)
    for i in range(3):
        np.add.at(n, f[:, i], ns)
    valid = length(n) > 1e-9
    n[~valid] = [0, 0, 1]
    return unit(n)


def deck_model(meshes, center, head=None):
    """Static GLB in the Fusion model's metre system, one named node per card."""
    doc = {
        "asset": {"version": "2.0", "generator": "Form3D / custom re-loft"},
        "scene": 0,
        "scenes": [{"nodes": []}],
        "extensionsUsed": ["KHR_materials_unlit"],
        "nodes": [],
        "meshes": [],
        "materials": [],
        "accessors": [],
        "bufferViews": [],
    }
    builder = GLB(doc, bytearray())

    def attr(a, pos=False, index=False):
        if index:
            return builder.acc(a.ravel(), "H" if a.max() < 65536 else "I")
        return builder.acc(a, limits=pos)

    def material(name, textured):
        pbr = {"metallicFactor": 0.0, "roughnessFactor": 0.84}
        if textured:
            pbr["baseColorTexture"] = {"index": 0}
        doc["materials"].append(
            {
                "name": name,
                "pbrMetallicRoughness": pbr,
                "doubleSided": True,
                "extensions": {"KHR_materials_unlit": {}},
            }
        )

    def add(m, mat):
        attrs = {
            "POSITION": attr(xyz(m.v + center) * 0.001, True),
            "NORMAL": attr(xyz(m.normal)),
            "TEXCOORD_0": attr(m.uv),
            "COLOR_0": attr(m.color),
        }
        primitive = {
            "attributes": attrs,
            "indices": attr(m.f, index=True),
            "material": mat,
        }
        i = len(doc["nodes"])
        doc["nodes"].append({"name": m.name, "mesh": i, "extras": {"region": m.group}})
        doc["scenes"][0]["nodes"].append(i)
        doc["meshes"].append({"name": m.name, "primitives": [primitive]})

    material("Midnight", False)
    for m in meshes:
        add(m, 0)
    if head is not None:
        parts, mime, bitmap = head
        doc["images"] = [{"bufferView": builder.view(bitmap), "mimeType": mime}]
        doc["textures"] = [{"source": 0}]
        material("Nyxie", True)
        material("Face", True)
        doc["materials"][-1]["doubleSided"] = False
        for p in parts:
            light = ease((p.shading @ unit(np.array([-0.4, -0.87, 0.52])) + 0.56) / 1.50)
            tint = np.array([0.80, 0.73, 0.81]) + light[:, None] * [0.2, 0.27, 0.19]
            add(
                Mesh(
                    p.name,
                    p.v - center,
                    p.f,
                    p.art[:, :2],
                    tint**2.2,
                    p.shading,
                    "head",
                ),
                2 if p.name == "NX_Face" else 1,
            )
    return builder
