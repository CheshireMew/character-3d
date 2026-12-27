"""Background-only Blender adapter. Inverse linear skinning adapted from lay()
in Anime Pilot models/coat.ts, Andrew DiZenzo, MIT (LICENSE-anime-pilot.txt).
Only a verified, unchanged vertex correspondence is writable.
"""
from io import BytesIO
import json
from pathlib import Path
import sys

import bpy
import numpy as np


def require(test, text):
    if not test:
        raise ValueError(text)


def capability(obj):
    if obj.type != "MESH" or obj.library or obj.data.library or obj.override_library:
        return "readonly", "仅本地网格可回写"
    if obj.data.users != 1 or obj.is_instancer or obj.parent_type in ("VERTEX", "VERTEX_3"):
        return "readonly", "共享网格、实例或顶点父级"
    keys = obj.data.shape_keys
    if keys and (not keys.use_relative or obj.show_only_shape_key):
        return "readonly", "仅支持相对形态键的正常混合"
    mods = list(obj.modifiers)
    if not mods:
        return "static", ""
    if len(mods) != 1 or mods[0].type != "ARMATURE":
        return "readonly", "修改器栈无法证明对应关系"
    mod = mods[0]
    if (not mod.show_viewport or not mod.show_render or not mod.object or not mod.use_vertex_groups
            or mod.vertex_group or mod.use_bone_envelopes or mod.use_deform_preserve_volume
            or mod.use_multi_modifier):
        return "readonly", "需要单个无蒙版的线性骨骼修改器"
    if any(b.use_deform and b.bbone_segments != 1 for b in mod.object.data.bones):
        return "readonly", "不支持分段柔性骨"
    return "linear", ""


def source_info():
    if not bpy.data.filepath:
        return None
    path = Path(bpy.data.filepath).resolve()
    stat = path.stat()
    return dict(path=str(path), size=stat.st_size, modified_ns=stat.st_mtime_ns,
                scene=bpy.context.scene.name, layer=bpy.context.view_layer.name)


def position(obj, frame, anchor):
    scene = bpy.context.scene
    scene.frame_set(frame)
    graph = bpy.context.evaluated_depsgraph_get()
    target = obj.evaluated_get(graph)
    matrix = target.matrix_world
    if anchor:
        matrix = scene.objects[anchor].evaluated_get(graph).matrix_world.inverted() @ matrix
    m = np.array(matrix)[:3, :]*scene.unit_settings.scale_length*1000
    mesh = target.data
    require(len(mesh.vertices) == len(obj.data.vertices), "求值网格改变了顶点数")
    v = np.empty(len(mesh.vertices)*3, dtype=np.float32)
    mesh.vertices.foreach_get("co", v)
    return v.reshape(-1, 3) @ m[:, :3].T+m[:, 3], m[:, :3], mesh


def inverse_offsets(obj, ids, matrix, delta):
    """Invert only the displacement, retaining all existing shape keys and offsets."""
    transforms = np.broadcast_to(matrix, (len(ids), 3, 3)).copy()
    if obj.modifiers:
        graph = bpy.context.evaluated_depsgraph_get()
        arm = obj.modifiers[0].object.evaluated_get(graph)
        local = obj.evaluated_get(graph).matrix_world.inverted() @ arm.matrix_world
        inv = local.inverted()
        bones = {}
        for group in obj.vertex_groups:
            bone = arm.pose.bones.get(group.name)
            if bone and bone.bone.use_deform:
                motion = local @ bone.matrix @ bone.bone.matrix_local.inverted() @ inv
                bones[group.index] = np.asarray(motion)[:3, :3]
        for i, index in enumerate(ids):
            weights = [(g.weight, bones[g.group]) for g in obj.data.vertices[int(index)].groups
                       if g.group in bones and g.weight > 0]
            total = sum(w for w, _ in weights)
            if total > 1e-6:
                transforms[i] = matrix @ (sum(w*b for w, b in weights)/total)
    s = np.linalg.svd(transforms, compute_uv=False)
    require(np.all(s[:, -1] > np.maximum(s[:, 0]*1e-5, 1e-8)), "骨骼混合接近奇异，无法可靠还原")
    return np.linalg.solve(transforms, delta[..., None])[..., 0]


def check_topology(mesh, ids, faces, material, mirrored):
    mesh.calc_loop_triangles()
    triangles = np.empty(len(mesh.loop_triangles)*3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    triangles = triangles.reshape(-1, 3)
    if material is not None:
        slots = np.empty(len(triangles), dtype=np.int32)
        mesh.loop_triangles.foreach_get("material_index", slots)
        selected = slots == material
        require(not np.intersect1d(triangles[~selected], ids).size,
                "选定材质与未选材质共享顶点，请读取整个对象后编辑")
        triangles = triangles[selected]
    require(np.array_equal(triangles, ids[faces[:, ::-1] if mirrored else faces]),
            "顶点或三角面的对应关系已变化")


def verify(records, q, enabled):
    results = {}
    for name, record in records.items():
        ob = bpy.context.scene.objects[name]
        if q["mode"] == "key":
            key = ob.data.shape_keys.key_blocks[record["key"]]
            key.value = float(enabled)
    bpy.context.view_layer.update()
    for name, record in records.items():
        ob = bpy.context.scene.objects[name]
        actual = position(ob, q["frame"], q["anchor"])[0]
        target = record["target" if enabled else "base"]
        err = np.linalg.norm(actual-target, axis=1)
        peak = float(err.max())
        require(peak <= q["tolerance_mm"], f"{name} 顶点 {err.argmax()} 残差 {peak:.6f} mm")
        results[name] = peak
    return results


def apply(payload, out):
    q = json.loads(str(payload["meta"]))
    require(q["file"] == source_info(), "源文件或场景已变化，请重新采样")
    require(out.suffix.lower() == ".blend" and not out.exists(), "请选择新的 .blend 路径")
    scene = bpy.context.scene
    frame_before = scene.frame_current
    scene.frame_set(q["frame"])
    records = {}
    for i, part in enumerate(q["parts"]):
        name = part["object"]
        require(name not in records, "同一对象请合成一份完整快照后修改")
        ob = scene.objects[name]
        kind, reason = capability(ob)
        require(kind in ("static", "linear") and kind == part["binding"], reason or "绑定已变更")
        original, matrix, mesh = position(ob, q["frame"], q["anchor"])
        ids = payload[f"ids{i}"]
        check_topology(mesh, ids, payload[f"f{i}"], part["material"], np.linalg.det(matrix) < 0)
        base, desired = payload[f"base{i}"], payload[f"new{i}"]
        require(np.max(np.linalg.norm(original[ids]-base, axis=1)) < 0.0005,
                "快照与重开的姿势不符，请确认帧、驱动和修改器")
        mask = np.any(desired != base, axis=1)
        take = ids[mask]
        local = inverse_offsets(ob, take, matrix, (desired-base)[mask])
        target = original.copy()
        target[take] = desired[mask]
        keyname = None
        if q["mode"] == "key":
            if not ob.data.shape_keys:
                ob.shape_key_add(name="Basis", from_mix=False)
            key = ob.shape_key_add(name=q["key"], from_mix=False)
            keyname = key.name
            points = key.data
            key.value = 1.
        else:
            require(not ob.data.shape_keys, "已有形态键时请用 key 模式")
            points = ob.data.vertices
        for idx, delta in zip(take, local):
            p = points[int(idx)]
            p.co = np.asarray(p.co)+delta
        ob.data.update()
        records[name] = dict(base=original, target=target, binding=kind, key=keyname, moved=len(take))
    if q["mode"] == "key":
        verify(records, q, False)
    verify(records, q, True)
    scene.frame_set(frame_before)
    require(not out.exists(), "输出已存在")
    done = bpy.ops.wm.save_as_mainfile(filepath=str(out), copy=True, relative_remap=True, check_existing=True)
    require("FINISHED" in done, "另存失败")
    bpy.ops.wm.open_mainfile(filepath=str(out), load_ui=False, use_scripts=False)
    residual = verify(records, q, True)
    baseline = verify(records, q, False) if q["mode"] == "key" else {}
    return dict(path=str(out), frame=q["frame"], mode=q["mode"], verified=True,
                objects=[dict(object=n, binding=r["binding"], key=r["key"], moved=r["moved"],
                              max_error_mm=residual[n], disabled_error_mm=baseline.get(n))
                         for n, r in records.items()])


if __name__ == "__main__":
    out = Path(sys.argv[sys.argv.index("--")+1])
    with np.load(BytesIO(sys.stdin.buffer.read()), allow_pickle=False) as data:
        print("FORM3D", json.dumps(apply(data, out), allow_nan=False))
