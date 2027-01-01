"""Build independent, closed locks from the paired cuts of hair_preserve.

Use the same original frame and the conforming cut cache used by the first split.
blender -b Nyxie-Fusion04.blend -P form3d/blender_preserve.py -- capture JOB
python -m form3d.hair_preserve SOLID_CACHE JOB/panels.npz
blender -b Nyxie-Fusion04-HairSplit01.blend -P form3d/blender_preserve.py -- JOB OUTPUT.blend
The input scene supplies the studio, pivots, ornament animation and materials.
All 190 meshes, both key shapes, and the texture channels are rebuilt.
"""

import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


def get(data, field, cols=3, dtype="f"):
    values = np.empty(len(data) * cols, dtype)
    data.foreach_get(field, values)
    return values.reshape(-1, cols)


def put(data, field, values, dtype="f"):
    data.foreach_set(field, np.ascontiguousarray(values, dtype=dtype).ravel())


def material_frame(scene, mat, transform):
    basis = bpy.data.objects.new("原画高光 · 拆分前坐标", None)
    scene.collection.objects.link(basis)
    basis.matrix_world = Matrix(transform.tolist())
    basis.empty_display_size = 0.006
    basis.hide_select = True
    mat.node_tree.nodes["Group"].node_tree.nodes["Texture Coordinate"].object = basis


def shade_back(outer, inside):
    # Keep the new walls in the same head-local indigo gradient as the ends.
    # Only the dedicated internal material is touched.
    basis = outer.node_tree.nodes["Group"].node_tree.nodes["Texture Coordinate"].object
    nodes = inside.node_tree.nodes
    links = inside.node_tree.links
    shader = nodes.get("Principled BSDF")
    xyz = nodes.new("ShaderNodeTexCoord")
    xyz.object = basis
    xyz.location = (-1170, 80)
    axes = nodes.new("ShaderNodeSeparateXYZ")
    axes.location = (-965, 80)
    links.new(xyz.outputs["Object"], axes.inputs[0])
    remap = nodes.new("ShaderNodeMapRange")
    remap.location = (-765, 80)
    remap.clamp = True
    remap.inputs["From Min"].default_value = -0.190
    remap.inputs["From Max"].default_value = -0.090
    links.new(axes.outputs["Z"], remap.inputs[0])
    ramp = nodes.new("ShaderNodeValToRGB")
    ramp.location = (-545, 80)
    ramp.color_ramp.interpolation = "EASE"
    ramp.color_ramp.elements[0].color = (0.012, 0.023, 0.102, 1.0)
    ramp.color_ramp.elements[1].color = (0.0052, 0.0042, 0.012, 1.0)
    ramp.color_ramp.elements.new(0.56).color = (0.0042, 0.0058, 0.029, 1.0)
    links.new(remap.outputs[0], ramp.inputs[0])
    for field in ("Base Color", "Emission Color"):
        links.new(ramp.outputs[0], shader.inputs[field])
    shader.inputs["Emission Strength"].default_value = 0.82
    shader.inputs["Specular IOR Level"].default_value = 0.035


def capture(folder):
    """Read the matching evaluated frame of the unsplit mesh."""
    bpy.context.scene.frame_set(1)
    ob = bpy.data.objects["夜希 · Edge2 头发"].evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = ob.data
    tri = get(mesh.loop_triangles, "vertices", dtype="i")
    src = np.load(folder.parent / "nyxie-fusion04-locks" / "hair.npz")
    if not np.array_equal(tri, src["f0"]):
        raise ValueError("Hair topology has changed")
    transform = np.array(ob.matrix_world)
    xyz = get(mesh.vertices, "co") @ transform[:3, :3].T + transform[:3, 3]
    if np.max(abs(xyz * 1000.0 - src["v0"])) > 0.00015:
        raise ValueError("Rest positions changed")
    loops = get(mesh.loop_triangles, "loops", dtype="i")
    norms = get(mesh.corner_normals, "vector")[loops] @ np.linalg.inv(transform[:3, :3])
    norms /= np.maximum(1.0e-11, np.linalg.norm(norms, axis=2, keepdims=True))
    np.savez_compressed(folder / "corners.npz", n=norms.astype("f"))
    arrays = {"T": transform}
    for attr in mesh.attributes:
        if attr.name.startswith(".") or attr.domain != "POINT" or attr.name == "position":
            continue
        typ = attr.data_type
        fields = {"FLOAT": ("value", 1), "FLOAT_VECTOR": ("vector", 3), "BYTE_COLOR": ("color", 4)}
        if typ in fields:
            key, width = fields[typ]
            arrays[attr.name] = get(attr.data, key, width)
    np.savez_compressed(folder / "point.npz", **arrays)
    np.savez_compressed(folder / "uv.npz", **{u.name: get(u.data, "uv", 2)[loops] for u in mesh.uv_layers})


def build(folder, scene):
    scene.frame_set(1)
    panels = np.load(folder / "panels.npz")
    base = folder.parent
    triangles = np.load(base / "nyxie-fusion04-locks" / "hair.npz")["f0"]
    archive = np.load(
        folder / "uv.npz" if (folder / "uv.npz").exists() else base / "nyxie-fusion04-solid" / "lookdata.npz"
    )
    uv = {k: archive[k] for k in ("UVMap", "UV_Paint")}
    normals = np.load(folder / "corners.npz")["n"]
    paint = np.load(
        folder / "point.npz"
        if (folder / "point.npz").exists()
        else base / "nyxie-fusion04-surface" / "point.npz"
    )
    data = {k: paint[k] for k in paint.files if k != "T"}
    locks = {o["分区编号"]: o for o in scene.objects if "分区编号" in o}
    assert set(locks) == set(range(1, 191))
    mat, inside = locks[1].data.materials
    material_frame(scene, mat, paint["T"])
    # The new backs face into the hair. Do not paint their lighting onto the fringe.
    shade_back(mat, inside)
    nfaces = 0
    for k, obj in sorted(locks.items()):

        def panel(name, k=k):
            return panels[f"{name}{k}"]

        xyz, spread, faces, center = [panel(j) for j in ("v", "o", "f", "c")]
        case, source, indices = [panel(j) for j in ("case", "src", "idx")]
        outer = source >= 0
        corner = panel("b")[outer]
        ref = source[outer]
        local = faces[outer]
        mesh = bpy.data.meshes.new(f"发束 {k:03d} · 保留原表面")
        mesh.vertices.add(len(xyz))
        put(mesh.vertices, "co", xyz)
        mesh.loops.add(faces.size)
        put(mesh.loops, "vertex_index", faces, "i")
        mesh.polygons.add(len(faces))
        put(mesh.polygons, "loop_start", np.arange(len(faces)) * 3, "i")
        mesh.update(calc_edges=True)
        mesh.materials.append(mat)
        mesh.materials.append(inside)
        put(mesh.polygons, "material_index", ~outer, "i")
        put(mesh.polygons, "use_smooth", np.ones(len(faces), bool), "?")
        edges = get(mesh.loops, "edge_index", 1, "i").ravel()
        seam = np.bincount(edges, weights=np.repeat(outer, 3), minlength=len(mesh.edges)) == 1
        for name in ("sharp_edge", "uv_seam"):
            attr = mesh.attributes.get(name) or mesh.attributes.new(name, "BOOLEAN", "EDGE")
            put(attr.data, "value", seam, "?")
        # Retain provenance for later edits. A cut triangle keeps the parent's ID.
        for key, arr in [("原三角面", source), ("原面直传", case)]:
            put(mesh.attributes.new(key, "INT", "FACE").data, "value", arr, "i")
        positions = triangles[ref]
        exact = case[outer] == 1
        copy = indices >= 0
        # Vertex data do not depend on atlas seams. Original vertices win
        # over any interpolant, even next to an irregular cap triangulation.
        for key, values in data.items():
            n = values.shape[1]
            kind, field = {1: ("FLOAT", "value"), 3: ("FLOAT_VECTOR", "vector"), 4: ("BYTE_COLOR", "color")}[
                n
            ]
            result = np.zeros((len(xyz), n), "f")
            projected = corner @ values[positions]
            result[local] = projected
            result[local[exact]] = projected[exact]
            result[copy] = values[indices[copy]]
            put(mesh.attributes.new(key, kind, "POINT").data, field, result)
        back = xyz[faces[~outer]]
        axis = np.argmax(abs(np.cross(back[:, 1] - back[:, 0], back[:, 2] - back[:, 0])), axis=1)
        slots = (axis[:, None] + [1, 2]) % 3
        box = np.take_along_axis(back, slots[:, None, :], axis=2) * 1.8 + 0.5
        for name, values in uv.items():
            # Per CORNER, so adjacent UV charts never bleed into one another.
            dst = np.empty((len(faces), 3, 2), "f")
            dst[outer] = corner @ values[ref]
            dst[~outer] = box
            layer = mesh.uv_layers.new(name=name, do_init=False)
            put(layer.data, "uv", dst)
            check = get(layer.data, "uv", 2).reshape(-1, 3, 2)
            if not np.array_equal(check[outer], dst[outer]):
                raise ValueError((k, name))
        mesh.uv_layers.active = mesh.uv_layers["UV_Paint"]
        mesh.uv_layers["UVMap"].active_render = True
        mesh.update()
        ns = get(mesh.corner_normals, "vector").reshape(-1, 3, 3)
        ns[outer] = corner @ normals[ref]
        ns /= np.maximum(np.linalg.norm(ns, axis=2, keepdims=True), 1.0e-10)
        mesh.normals_split_custom_set(ns.reshape(-1, 3))
        mesh.update()
        obj.data = mesh
        obj.location = center + np.array([0, 0, 1.55])
        obj["原表面三角形"] = int(outer.sum())
        obj["内侧三角形"] = int((~outer).sum())
        obj["体积 mm³"] = round(float(panel("vol")), 3)
        obj["完整继承的外侧三角形"] = int(exact.sum())
        obj.shape_key_add(name="合拢", from_mix=False)
        key = obj.shape_key_add(name="轻拉开", from_mix=False)
        put(key.data, "co", spread)
        for frame, val in ((1, 0.0), (31, 1.0)):
            key.value = val
            key.keyframe_insert(data_path="value", frame=frame)
        if (
            not mesh.has_custom_normals
            or not np.array_equal(get(mesh.vertices, "co"), xyz)
            or not np.array_equal(get(key.data, "co"), spread)
        ):
            raise ValueError("Key or normals lost in Blender for lock " + str(k))
        nfaces += len(faces)
        if k % 50 == 0:
            print("Updated", k, flush=True)
    scene.name = "夜希 · 原面分束 08"
    scene["查看"] = "第 1 帧合拢，第 31 帧轻拉开。选中一束后按小键盘 / 查看。"
    scene["材质"] = "原表面按原三角面保留双 UV、发色、法线和统一头部坐标。切面单独着色。"
    scene.render.filepath = "//Nyxie-HairSplit08-"
    scene.frame_set(1)
    bpy.context.view_layer.update()
    print("Panels:", len(locks), "triangles:", nfaces, flush=True)
    return locks


def main(args):
    if args[0] == "capture":
        folder = Path(args[1]).resolve()
        folder.mkdir(exist_ok=True, parents=True)
        capture(folder)
        return
    folder, dest = (Path(s).resolve() for s in args)
    if dest.exists() or dest.suffix.lower() != ".blend":
        raise FileExistsError(dest)
    if Path(bpy.data.filepath).name != "Nyxie-Fusion04-HairSplit01.blend":
        raise ValueError("Wrong input file")
    build(folder, bpy.context.scene)
    cam = bpy.context.scene.camera
    cam.location = (0, -4, 1.573)
    cam.rotation_euler = (np.pi * 0.5, 0.0, 0.0)
    cam.data.ortho_scale = 0.478
    bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=True, compress=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1 :])
