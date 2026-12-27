"""Blender background entry. Extract evaluated surfaces, never save the scene."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_bind import capability, source_info


def read(items, attribute, count, dtype):
    result = np.empty(len(items) * count, dtype=dtype)
    items.foreach_get(attribute, result)
    return result.reshape(len(items), count)


def capture(spec, path):
    scene = bpy.context.scene
    if "frame" in spec:
        scene.frame_set(spec["frame"])
    graph = bpy.context.evaluated_depsgraph_get()
    anchor = spec.get("anchor")
    inverse = scene.objects[anchor].evaluated_get(graph).matrix_world.inverted() if anchor else None
    mm = scene.unit_settings.scale_length * 1000
    meta = dict(format=1, file=source_info(), source=Path(bpy.data.filepath).name, frame=scene.frame_current,
                anchor=anchor, parts=[], space="evaluated-mm")
    arrays = {}
    for i, (name, config) in enumerate(spec["parts"].items()):
        obj = scene.objects[config["object"]].evaluated_get(graph)
        world = obj.matrix_world
        mat = np.array(inverse @ world if inverse is not None else world)
        mesh = obj.to_mesh()
        if mesh is None:
            raise ValueError(f"{obj.name} 无法转换为网格")
        try:
            mesh.calc_loop_triangles()
            v = read(mesh.vertices, "co", 3, np.float32)
            t = read(mesh.loop_triangles, "vertices", 3, np.int32)
            slot = config.get("material")
            if slot is not None:
                mask = read(mesh.loop_triangles, "material_index", 1, np.int32).ravel() == slot
                t = t[mask]
            if not len(t):
                raise ValueError(f"{name} 没有三角面")
            ids, idx = np.unique(t.ravel(), return_inverse=True)
            points = (v[ids] @ mat[:3, :3].T + mat[:3, 3]) * mm
            faces = idx.reshape(-1, 3).astype(np.int32)
            arrays[f"v{i}"] = points
            arrays[f"f{i}"] = faces if np.linalg.det(mat[:3, :3]) > 0 else faces[:, ::-1]
            arrays[f"ids{i}"] = ids
            binding, reason = capability(scene.objects[config["object"]])
            meta["parts"].append(dict(config, name=name, binding=binding, reason=reason))
        finally:
            obj.to_mesh_clear()
    if not meta["parts"]:
        raise ValueError("至少选择一个部件")
    with path.open("xb") as stream:
        np.savez_compressed(stream, meta=json.dumps(meta, ensure_ascii=False), **arrays)
    print("FORM3D", json.dumps(dict(snapshot=str(path), parts=len(meta["parts"]), frame=meta["frame"],
                                    mapping=meta["parts"])))


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    config = sys.stdin.buffer.read() if len(args) == 1 else Path(args[0]).read_bytes()
    capture(json.loads(config.decode("utf-8-sig")), Path(args[-1]))
