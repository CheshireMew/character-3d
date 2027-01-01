"""Read a selected master in background Blender. Never save or change the input."""

import base64
import json
import sys
from io import BytesIO
from pathlib import Path

import bpy
import numpy as np

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "scripts")]
from base_assets import blocks, coords, inventory
from blender_bind import capability, source_info
from blender_snapshot import extract, read


def inspect():
    data = inventory()
    for item in data["objects"]:
        ob = bpy.context.scene.objects[item["name"]]
        item["binding"], item["reason"] = capability(ob)
        item["height_mm"] = (
            (item["xyz"][1][2] - item["xyz"][0][2]) * bpy.context.scene.unit_settings.scale_length * 1000
        )
        item["shape_keys"] = sorted(set(item.pop("keys")) - set(item.pop("empty_keys")))
        for key in ("xyz", "groups", "topology"):
            item.pop(key, None)
    return dict(file=source_info(), **data)


def rig_data(rig, mm):
    if rig.data.pose_position != "REST" and any(
        not np.allclose(p.matrix, p.bone.matrix_local, atol=1e-5) for p in rig.pose.bones
    ):
        raise ValueError("底模含非静置姿势，请恢复静置姿势或用 geometry_only 读取当前形体")

    def point(v):
        return list((rig.matrix_world @ v) * mm)

    return [
        {
            "name": b.name,
            "parent": b.parent.name if b.parent else None,
            "head_mm": point(b.head_local),
            "tail_mm": point(b.tail_local),
        }
        for b in rig.data.bones
    ]


def skin(ob, ids, rig, names):
    groups = {
        g.index: names[g.name]
        for g in ob.vertex_groups
        if g.name in names and rig.data.bones[g.name].use_deform
    }
    result = np.zeros((len(ids), 8), dtype="f")
    reduced = 0
    for j, vertex in enumerate(ids):
        pairs = sorted(
            (
                (g.weight, groups[g.group])
                for g in ob.data.vertices[int(vertex)].groups
                if g.group in groups and g.weight > 0
            ),
            reverse=True,
        )
        if not pairs:
            raise ValueError(f"{ob.name} 有未绑定顶点 {vertex}，请修复权重或用 geometry_only")
        reduced += len(pairs) > 4
        total = sum(w for w, _ in pairs[:4])
        for k, (w, b) in enumerate(pairs[:4]):
            result[j, k], result[j, k + 4] = b, w / total
    return result, reduced


def artwork(mesh, mat, i, row, arrays):
    layer = mesh.uv_layers.active
    if not layer:
        return
    tri = mesh.loop_triangles
    corners = read(tri, "loops", 3, np.int32)
    if np.linalg.det(mat[:3, :3]) < 0:
        corners = corners[:, ::-1]
    uv = read(layer.data, "uv", 2, np.float32)[corners]
    uv[:, :, 1] = 1 - uv[:, :, 1]
    arrays[f"uv{i}"] = uv
    # Only promote unambiguous colour maps. A tangent normal is not albedo.
    slots = read(tri, "material_index", 1, np.int32).ravel()
    images = {}
    for slot in np.unique(slots):
        m = mesh.materials[int(slot)] if slot < len(mesh.materials) else None
        nodes = m.node_tree.nodes if m and m.node_tree else []
        found = [
            n.image
            for n in nodes
            if n.type == "TEX_IMAGE"
            and n.image
            and not n.image.colorspace_settings.is_data
            and "normal" not in n.image.name.lower()
        ]
        if len(found) != 1:
            return
        images[int(slot)] = found[0]
        for node in nodes:
            if node.type == "MIX" and node.data_type == "RGBA" and node.blend_type == "MULTIPLY":
                # glTF importer stores baseColorFactor as a linear RGB multiplier.
                for socket in node.inputs:
                    if socket.type == "RGBA" and not socket.is_linked and socket.name == "B":
                        row.setdefault("tints", {})[str(slot)] = list(socket.default_value)[:3]
    if all(im.packed_file for im in images.values()):
        arrays[f"slots{i}"] = slots
        row["packed"] = list(images)
        for slot, im in images.items():
            arrays[f"tex{i}_{slot}"] = np.frombuffer(im.packed_file.data, np.uint8)
    elif len(set(images.values())) == 1:
        im = next(iter(images.values()))
        row["image"] = str(Path(bpy.path.abspath(im.filepath, library=im.library)).resolve(strict=True))


def sample(q):
    specs = q["parts"]
    mm = bpy.context.scene.unit_settings.scale_length * 1000

    def extend(i, mesh, evaluated, mat, ids, meta, arrays):
        row = meta["parts"][-1]
        ob = bpy.context.scene.objects[row["object"]]
        artwork(mesh, mat, i, row, arrays)
        if q["geometry_only"]:
            return
        if row["binding"] == "readonly":
            raise ValueError(f"{ob.name} {row['reason']}，可用 geometry_only 只读取求值几何")
        if row["binding"] == "linear":
            rig = ob.modifiers[0].object
            if meta.setdefault("armature", rig.name) != rig.name:
                raise ValueError("一次导入请选择同一套骨架")
            if "rig" not in meta:
                meta["rig"] = rig_data(rig, mm)
            names = {b["name"]: j for j, b in enumerate(meta["rig"])}
            arrays[f"skin{i}"], row["reduced"] = skin(ob, ids, rig, names)
        keys = blocks(ob)
        values = []
        for alias, key in q["controls"].get(row["name"], {}).items():
            if not keys or key not in keys or keys[key] == keys[0]:
                raise ValueError(f"{ob.name} 缺少形态键 {key}")
            block = keys[key]
            if block.vertex_group or block.mute or abs(block.value) > 1e-6:
                raise ValueError(f"{ob.name}/{key} 有蒙版、已禁用或不在零位")
            diff = coords(block.data)[ids] - coords(block.relative_key.data)[ids]
            delta = diff @ mat[:3, :3].T * mm
            # Some companion meshes carry empty copies of a face key.
            if np.abs(delta).max() < 1e-6:
                continue
            row.setdefault("controls", {})[alias] = key
            values.append(delta.astype("f"))
        if values:
            arrays[f"m{i}"] = np.stack(values)

    meta, arrays = extract({"parts": {n: {"object": ob} for n, ob in specs.items()}}, extend)
    payload = BytesIO()
    np.savez_compressed(payload, **arrays)
    return {"meta": meta, "data": base64.b64encode(payload.getvalue()).decode("ascii")}


if __name__ == "__main__":
    request = json.loads(sys.stdin.buffer.read())
    try:
        result = inspect() if request.get("inspect") else sample(request)
    except (ValueError, KeyError, OSError) as error:
        result = {"failure": str(error)}
    print("FORM3D", json.dumps(result, ensure_ascii=True, allow_nan=False))
