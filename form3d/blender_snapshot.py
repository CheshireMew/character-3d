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


def extract(spec, extend=None):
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
            if spec.get("uv"):
                layer=next((u for u in mesh.uv_layers if u.active_render),None)
                if layer is not None:
                    loops=read(mesh.loop_triangles,"loops",3,np.int32)
                    if slot is not None:
                        loops=loops[mask]
                    if np.linalg.det(mat[:3,:3])<0:
                        loops=loops[:,::-1]
                    arrays[f"uv{i}"]=read(layer.uv,"vector",2,np.float32)[loops]
            # Preserve evaluated Blender edges separately from tessellation.
            if config.get("edges"):
                to_local = np.full(len(v), -1, dtype=np.int64)
                to_local[ids] = np.arange(len(ids))
                pairs = to_local[read(mesh.edges, "vertices", 2, np.int32)]
                pairs = pairs[(pairs >= 0).all(axis=1)]
                if slot is not None:
                    allowed = {tuple(sorted(edge)) for face in t for edge in zip(face, np.roll(face, 1))}
                    pairs = np.asarray([pair for pair in pairs if tuple(sorted(ids[pair])) in allowed]).reshape(-1, 2)
                arrays[f"wire{i}"] = pairs.astype("<u4")
            if "flow" in config:
                attr = mesh.attributes.get(config["flow"])
                if not attr or attr.domain != 'POINT' or attr.data_type != 'FLOAT':
                    raise ValueError(f"{name} 需要从发根到发梢的点浮点属性")
                values = read(attr.data, "value", 1, np.float32).ravel()[ids]
                if not np.isfinite(values).all() or values.min() < -1e-6 or values.max() > 1.000001 or np.ptp(values) < 1.e-6:
                    raise ValueError(f"{name} 发流参数需要在 0 和 1 之间变化")
                arrays[f"flow{i}"] = values.clip(0, 1).astype("<f4")
            binding, reason = capability(scene.objects[config["object"]])
            meta["parts"].append(dict(config, name=name, binding=binding, reason=reason))
            if extend is not None:
                extend(i, mesh, obj, mat, ids, meta, arrays)
        finally:
            obj.to_mesh_clear()
    if not meta["parts"]:
        raise ValueError("至少选择一个部件")
    return meta, arrays


def sequence(spec):
    """Keep the reference triangulation even if Blender flips a quad diagonal."""
    topology, samples = {}, {}
    reference = None
    frames = spec["frames"]
    if not isinstance(frames,list) or not frames or any(type(f) is not int for f in frames):
        raise ValueError("frames 需要采样帧号数组")
    spec=dict(spec,frame=spec.get("frame",min(frames)))
    frames=sorted(set(frames+[spec["frame"]]))
    if len(frames)<2:
        raise ValueError("需要至少两个不同帧")
    def check(i, mesh, obj, matrix, ids, meta, arrays):
        current = (len(mesh.vertices), np.linalg.det(matrix[:3,:3])<0,
                   read(mesh.loops,"vertex_index",1,np.int32),
                   read(mesh.polygons,"loop_start",1,np.int32),
                   read(mesh.polygons,"material_index",1,np.int32), ids)
        old = topology.setdefault(i,current)
        if not all(np.array_equal(a,b) for a,b in zip(old,current)):
            raise ValueError(f"{obj.name} 在帧 {meta['frame']} 改变了拓扑、材质槽、镜像或顶点映射")
    for index,frame in enumerate(frames):
        meta, arrays = extract(dict(spec,frame=frame,uv=spec.get("uv",False) and frame==spec["frame"]),check)
        if frame==spec["frame"]:
            reference = meta,arrays
        else:
            for i in range(len(meta["parts"])):
                samples[f"pose{index}_{i}"] = arrays[f"v{i}"]
    meta, arrays = reference
    meta["frames"] = frames
    arrays.update(samples)
    return meta,arrays


def capture(spec, path):
    frames = spec.get("frames")
    if frames:
        meta, arrays = sequence(spec)
    else:
        meta, arrays = extract(spec)
    with path.open("xb") as stream:
        np.savez_compressed(stream, meta=json.dumps(meta, ensure_ascii=False), **arrays)
    print("FORM3D", json.dumps(dict(snapshot=str(path), parts=len(meta["parts"]), frame=meta["frame"],
                                    mapping=meta["parts"], **({"frames":meta["frames"]} if frames else {}))))


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    config = sys.stdin.buffer.read() if len(args) == 1 else Path(args[0]).read_bytes()
    capture(json.loads(config.decode("utf-8-sig")), Path(args[-1]))
