"""Blender background bridge for Form3D curved hair blades.

Run each bridge step on the same HairSplit scene. Use a new work directory.
  blender -b INPUT.blend -P form3d/blender_blades.py -- capture JOB
  python -m form3d.hair_blades JOB --settings form3d/examples/nyxie-fusion04-blades.json
  blender -b INPUT.blend -P form3d/blender_blades.py -- build JOB OUTPUT.blend

The bridge reads numbered locks with exterior material slot 0. Any previously
rebuilt locks tagged with 建模 keep their geometry and animation.
"""

import json
import sys
from pathlib import Path

import bpy
import numpy as np


def get(source, key, width=1, dtype="f"):
    v = np.empty(len(source) * width, dtype)
    source.foreach_get(key, v)
    return v.reshape(-1, width) if width > 1 else v


def locks(scene):
    return {int(ob["分区编号"]): ob for ob in scene.objects if "分区编号" in ob}


def capture(folder, scene):
    scene.frame_set(1)
    data = {}
    kept = []
    for number, ob in sorted(locks(scene).items()):
        if ob.get("建模"):
            kept.append(number)
            continue
        mesh = ob.data
        pos = get(mesh.vertices, "co", 3).astype("d")
        a = np.asarray(ob.matrix_world)
        world = 1000 * (pos @ a[:3, :3].T + a[:3, 3])
        faces = get(mesh.loop_triangles, "vertices", 3, "i")
        exterior = get(mesh.loop_triangles, "material_index", 1, "i") == 0
        idx, loc = np.unique(faces[exterior], return_inverse=True)
        data[f"v{number}"] = world[idx].astype("f")
        data[f"f{number}"] = loc.reshape(-1, 3).astype("i")
        data[f"i{number}"] = idx.astype("i")
    data["keep"] = np.array(kept, dtype="i")
    data["source"] = np.array(bpy.data.filepath)
    with (folder / "exterior.npz").open("xb") as stream:
        np.savez(stream, **data)
    print(json.dumps({"parts": (len(data) - 2) // 3, "keep": kept}))


def uvs(folder, scene):
    scene.frame_set(1)
    data = {}
    for number, ob in sorted(locks(scene).items()):
        if ob.get("建模"):
            continue
        mesh = ob.data
        tris = mesh.loop_triangles
        exterior = get(tris, "material_index", 1, "i") == 0
        idx = get(tris, "loops", 3, "i")[exterior]
        data[f"u{number}"] = np.stack(
            [get(mesh.uv_layers[name].data, "uv", 2)[idx] for name in ("UVMap", "UV_Paint")], axis=1
        )
    with (folder / "source_uv.npz").open("xb") as stream:
        np.savez(stream, **data)
    print("Source UVs", len(data))


def put(data, field, values, dtype="f"):
    data.foreach_set(field, np.ascontiguousarray(values, dtype=dtype).ravel())


def keyframes(ob, opened):
    ob.shape_key_add(name="合拢", from_mix=False)
    key = ob.shape_key_add(name="轻拉开", from_mix=False)
    put(key.data, "co", opened)
    for frame, value in ((1, 0.0), (31, 1.0)):
        key.value = value
        key.keyframe_insert(data_path="value", frame=frame)


def liner_mesh(radii):
    """Follow the forehead, clear the cheekbones and turn down at the nape."""
    n, m = 80, 26
    u = np.arange(n) * 2 * np.pi / n
    f = []
    temple = np.clip((0.895 - np.cos(u)) / 0.885, 0, 1)
    nape = np.clip((0.05 - np.cos(u)) / 0.64, 0, 1)
    end = 1.31 + 0.59 * temple**2 * (3 - 2 * temple) + 0.70 * nape**2 * (3 - 2 * nape)
    # Dip behind the central fringe and each side lock. Keep the arches
    # above the eyebrows and the ends by the cheek clear.
    fringe = np.clip((np.cos(u) - 0.924) / 0.04, 0, 1)
    end += 0.165 * fringe**2 * (3 - 2 * fringe)
    end += 0.278 * np.exp(-(((np.cos(u) - 0.485) / 0.17) ** 2))
    phi = np.linspace(0.0, 1.0, m + 1)[1:, None] * end[None, :]
    shell = np.stack([np.sin(phi) * np.sin(u), -np.sin(phi) * np.cos(u), np.cos(phi)], axis=2)
    outer = np.vstack(([0, 0, 1], shell.reshape(-1, 3)))
    v = np.vstack([outer * radii, outer * (radii - 3.6)]) * 0.001
    count = len(outer)
    for j in range(n):
        k = (j + 1) % n
        f.append([0, 1 + j, 1 + k])
        for i in range(m - 1):
            q = 1 + n * i
            f.append([q + j, q + j + n, q + k + n, q + k])
    f.extend([[j + count for j in reversed(face)] for face in list(f)])
    for j in range(n):
        k = (j + 1) % n
        q = 1 + n * (m - 1)
        f.append([q + k, q + j, q + j + count, q + k + count])
    return v, f


def underlay(scene, origin, settings):
    """A thin, closed crown liner. Remains separate from the editable locks."""
    center, radii, motion = settings
    v, f = liner_mesh(radii)
    mesh = bpy.data.meshes.new("发根底衬 · 弧面")
    mesh.from_pydata(v.tolist(), [], f)
    put(mesh.polygons, "use_smooth", np.ones(len(f), bool), "?")
    ob = bpy.data.objects.new("发根底衬 · 可隐藏", mesh)
    ob.location = (origin + center) * 0.001
    scene.collection.children.get("02 · 头部参照", scene.collection).objects.link(ob)
    mat = bpy.data.materials.new("发根 · 暗紫")
    if not mat.node_tree:
        mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (0.014, 0.009, 0.026, 1)
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Specular IOR Level"].default_value = 0.16
    mat.diffuse_color = ob.color = (0.125, 0.076, 0.20, 1)
    mesh.materials.append(mat)
    keyframes(ob, v * (1.0 + motion))
    ob["底衬"] = True
    return ob


def paint_mesh(mesh, old, source, k, field, material):
    attributes = {
        "FLOAT": ("value", 1),
        "FLOAT_VECTOR": ("vector", 3),
        "BYTE_COLOR": ("color", 4),
        "FLOAT_COLOR": ("color", 4),
    }
    put(mesh.polygons, "use_smooth", np.ones(len(mesh.polygons), bool), "?")
    textured = (f"b{k}_albedo1" in source and f"b{k}_albedo0" in source) or (
        "albedo1" in source and "albedo0" in source
    )
    mesh.materials.append(material if material and textured else old.materials[0])
    tris = old.loop_triangles
    outer = get(tris, "material_index", 1, "i") == 0
    index = get(tris, "vertices", 3, "i")[outer][field("near")]
    weights = field("weight")[:, :, None]
    for at in old.attributes:
        name, typ = at.name, at.data_type
        if at.domain != "POINT" or typ not in attributes or name.startswith(".") or name == "position":
            continue
        prop, dim = attributes[typ]
        a = get(at.data, prop, dim).reshape(-1, dim)
        value = (a[index] * weights).sum(1)
        if name == "原画 · 发色倍率":
            value *= field("gain")[:, None]
        put(mesh.attributes.new(name, typ, "POINT").data, prop, value)
    for i, name in enumerate(("UVMap", "UV_Paint")):
        layer = mesh.uv_layers.new(name=name, do_init=False)
        put(layer.data, "uv", field(name))
        if textured:
            dest_color = mesh.attributes.new("取色 · " + name, "FLOAT_COLOR", "POINT")
            put(dest_color.data, "color", field("albedo" + str(i)))
    mesh.uv_layers.active = mesh.uv_layers["UV_Paint"]
    mesh.uv_layers["UVMap"].active_render = True
    ins = mesh.attributes.new("发片 · 内侧", "BOOLEAN", "FACE")
    put(ins.data, "value", field("inside"), "?")
    mesh.update()


def build(folder, scene, dest):
    if dest and dest.exists():
        raise FileExistsError(dest)
    source = np.load(folder / "curves.npz")
    if Path(str(source["source"])).resolve() != Path(bpy.data.filepath).resolve():
        raise ValueError("Please load the scene used to capture these locks")
    scene.frame_set(1)
    objects = locks(scene)
    if set(objects) != set(source["numbers"]) | set(source["keep"]):
        raise ValueError("Mismatched hair regions")
    origin = source["origin"]
    # The reference locks already use the continuous B4 material.
    material = next(
        (
            objects[k].data.materials[0]
            for k in source["keep"]
            if "取色 · UVMap" in objects[k].data.attributes
        ),
        None,
    )
    for ob in objects.values():
        ob.color = (0.373, 0.285, 0.588, 1)
    for k in source["numbers"]:
        ob = objects[k]
        old = ob.data

        def field(name, k=k):
            return source[f"b{k}_{name}"]

        v = field("v").astype("d")
        q, t = field("quad"), field("tri")
        inv = np.asarray(ob.matrix_world.inverted())
        closed = (v + origin) * 0.001 @ inv[:3, :3].T + inv[:3, 3]
        mesh = bpy.data.meshes.new(f"弧形发片 · {k:03d}")
        mesh.from_pydata(closed.tolist(), [], q.tolist() + t.tolist())
        paint_mesh(mesh, old, source, k, field, material)
        ob.data = mesh
        keyframes(ob, closed + field("change") * 0.001 @ inv[:3, :3].T)
        sub = ob.modifiers.new(name="弧面细分", type="SUBSURF")
        sub.levels = 1
        sub.render_levels = 2
        sub.show_only_control_edges = True
        ob["建模"] = "连续截面 · 分叉发片" if field("fork") else "连续截面 · 封闭弧形发片"
        ob["体积 mm³"] = round(float(field("volume")), 3)
        for name in ("原表面三角形", "内侧三角形"):
            if name in ob:
                del ob[name]
    if "underlay" in source:
        underlay(scene, origin, source["underlay"])
    for ob in bpy.context.selected_objects:
        ob.select_set(False)
    bpy.context.view_layer.objects.active = None
    scene.name = "夜希 · 独立弧形发片"
    scene["查看"] = "第 1 帧合拢，第 31 帧轻拉开。选中一束后按小键盘 / 单独查看，再按一次返回。"
    if "中心三束" in scene:
        del scene["中心三束"]
    scene["发片数量"] = len(objects)
    scene.render.filepath = "//Nyxie-HairSplit03-"
    scene.frame_set(31)
    from mathutils import Vector

    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                sp = area.spaces.active
                rv = sp.region_3d
                rv.view_perspective = "ORTHO"
                rv.view_location = (0, 0, 1.57)
                rv.view_distance = 0.57
                rv.view_rotation = Vector((-0.58, -0.815, -0.1)).to_track_quat("-Z", "Y")
    print("Fitted", len(source["numbers"]), "retained", len(source["keep"]), flush=True)
    if dest:
        dest.parent.mkdir(parents=True, exist_ok=True)
        bpy.context.preferences.filepaths.save_version = 0
        result = bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=True, compress=True)
        print("Saved", result, dest, flush=True)


def seat_roots(scene, shifts, origin):
    """Keep the split at the crown narrow and part the free lengths below.
    Offsets apply only to the short rim beside the part, in head-space mm.
    """

    def ramp(t):
        t = np.clip(t, 0.0, 1.0)
        return t * t * (3.0 - 2.0 * t)

    toward = {int(i): dx for i, dx in shifts}
    scene.frame_set(1)
    objects = locks(scene)
    liner = next(o for o in scene.objects if o.get("底衬"))
    for k, ob in [(0, liner), *objects.items()]:
        m = ob.data
        T = np.asarray(ob.matrix_world)
        key = m.shape_keys.key_blocks
        home = key["合拢"].data
        open_key = key["轻拉开"].data
        p = get(home, "co", 3).astype(float)
        delta = (get(open_key, "co", 3).astype(float) - p) @ T[:3, :3].T * 1000
        v = (p @ T[:3, :3].T + T[:3, 3]) * 1000 - origin
        x, y, z = v.T
        if k == 0:
            rise = ramp((z - 46.0) / 66.0) * (5.9 * ramp((y + 51.0) / 45.0) - 4.1 * ramp((-y - 12.0) / 44.0))
            v[:, 2] += rise
            v[:, 1] += ramp((z - 28.0) / 70.0) * (5.0 + 4.7 * ramp((y - 23.0) / 45.0))
            v[:, 0] *= 1.04
        elif k in toward:
            v[:, 0] += toward[k] * ramp((z - 76) / 34.0) * ramp((47.0 - np.abs(x)) / 36.0)
        anchor = ramp((z - 13.0) / 84.0) * ramp((167.0 - np.abs(x)) / 79.0)
        if k == 15:
            anchor = np.ones(len(z))
        # The upper ends move in the same frame as the independent liner.
        change = 0.80 * delta * (1.0 - anchor[:, None]) + anchor[:, None] * (v - [0.0, -14.0, 0.0]) * [
            0.012,
            0.013,
            0.010,
        ]
        inv = np.asarray(ob.matrix_world.inverted())
        base = (v + origin) * 0.001 @ inv[:3, :3].T + inv[:3, 3]
        if k == 0 or k in toward:
            if k:
                f = get(m.loop_triangles, "vertices", 3, "i")
                a, b, c = (v[f] - v.mean(0)).transpose(1, 0, 2)
                ob["体积 mm³"] = round(float(np.sum(a * np.cross(b, c)) / 6.0), 3)
            put(home, "co", base)
            put(m.vertices, "co", base)
        put(open_key, "co", base + change * 0.001 @ inv[:3, :3].T)
        m.update()
    scene.frame_set(31)


def build_flow(folder, scene, dest):
    """Apply a complete flow study to the split scene, preserving the head and lighting."""
    from mathutils import Vector

    if dest is not None and dest.exists():
        raise FileExistsError(dest)
    info = np.load(folder / "flow.npz")
    if Path(str(info["source"])).resolve() != Path(bpy.data.filepath).resolve():
        raise ValueError("Load the original exterior capture scene")
    scene.frame_set(1)
    items = locks(scene)
    if set(items) != set(info["numbers"]):
        raise ValueError("Incomplete lock selection")
    origin = info["origin"]
    # Transfer sampled albedo instead of interpolating across UV seams on
    # the new inside. Let actual ridges supply the normal on both sides.
    material = next(iter(items.values())).data.materials[0].copy()
    material.name = "发片 · 墨紫柔光 · 保留原面"
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    for original, uv in (("Image Texture", "UVMap"), ("NX.BaseColor", "UV_Paint")):
        node = nodes[original]
        attr = nodes.new("ShaderNodeAttribute")
        attr.attribute_name = attr.label = "取色 · " + uv
        attr.location = node.location + Vector((12, -370))
        for link in list(node.outputs["Color"].links):
            links.new(attr.outputs["Color"], link.to_socket)
    for link in list(nodes["Principled BSDF"].inputs["Normal"].links):
        links.remove(link)
    for k, ob in sorted(items.items()):
        old = ob.data
        with np.load(folder / f"lock{k:03d}.npz") as data, np.load(folder / f"paint{k:03d}.npz") as paint:
            v, f, kind = data["v"], data["f"], data["kind"]
            inv = np.asarray(ob.matrix_world.inverted())
            closed = (v + origin) * 0.001 @ inv[:3, :3].T + inv[:3, 3]
            mesh = bpy.data.meshes.new(f"薄弧发片 · {k:03d}")
            mesh.from_pydata(closed.tolist(), [], f.tolist())
            paint_mesh(mesh, old, paint, k, paint.__getitem__, material)
            for name, selection in (("修复 · 补面", kind > 0), ("修复 · 发根缺口", kind == 1)):
                put(mesh.attributes.new(name, "BOOLEAN", "FACE").data, "value", selection, "?")
            ob.data = mesh
            ob.color = (0.395, 0.30, 0.60, 1)
            keyframes(ob, closed + paint["change"] * 0.001 @ inv[:3, :3].T)
            ob["建模"] = "保留外表面 · 顺发流修补"
            ob["体积 mm³"] = round(float(paint["volume"]), 3)
            ob["原表面三角形"] = int(np.count_nonzero(kind == 0))
            ob["内侧三角形"] = int(paint["inside"].sum())
            if k % 40 == 0:
                print("hair", k, flush=True)
    if "underlay" in info:
        underlay(scene, origin, info["underlay"])
        if "parting" in info:
            seat_roots(scene, info["parting"], origin)
    for ob in bpy.context.selected_objects:
        ob.select_set(False)
    bpy.context.view_layer.objects.active = None
    scene.name = "夜希 · 顺发流修复"
    scene["发片数量"] = len(items)
    scene["查看"] = "第 1 帧合拢，第 31 帧轻拉开。选择一束，按小键盘 / 单独查看。"
    scene.render.filepath = "//Nyxie-HairSplit06-"
    scene.frame_set(31)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                rv = space.region_3d
                rv.view_perspective = "ORTHO"
                rv.view_location = (0, 0, 1.57)
                rv.view_distance = 0.565
                rv.view_rotation = Vector((-0.40, 0.92, -0.11)).to_track_quat("-Z", "Y")
                space.overlay.show_overlays = False
    if dest is None:
        return
    bpy.context.preferences.filepaths.save_version = 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    result = bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=True, compress=True)
    print("Flow", len(items), result, dest, flush=True)


def study(folder, dest):
    """Make a standalone lock study. No subdivision or remeshing on the retained skin."""
    from mathutils import Vector

    if dest.exists():
        raise FileExistsError(dest)
    if not bpy.app.background or bpy.data.filepath:
        raise ValueError("Use Blender --background --factory-startup without an input scene for study")
    source = np.load(folder / "patches.npz")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    context = bpy.context
    scene = context.scene
    scene.name = "夜希 · 三束发片"
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.length_unit = "MILLIMETERS"
    scene.frame_end = 61
    origin = source["origin"]
    numbers = source["numbers"]
    # Load only the selected regions and their source shader.
    with bpy.data.libraries.load(str(source["source"]), link=False) as (catalog, data):
        data.objects = [f"发束 · {k:03d}" for k in numbers]
        data.materials = [name for name in catalog.materials if name.startswith("发片 · 墨紫柔光 · B4")]
    material = data.materials[0] if data.materials else None
    objects = []
    for k, src in zip(numbers, data.objects):

        def field(name, k=k):
            return source[f"b{k}_{name}"]

        v = field("v").astype("d")
        f = field("f")
        c = (v.max(0) + v.min(0)) * 0.5
        points = (v - c) * 0.001
        mesh = bpy.data.meshes.new(f"保留原面 · {k:03d}")
        mesh.from_pydata(points.tolist(), [], f.tolist())
        paint_mesh(mesh, src.data, source, k, field, material)
        n = int(field("source_count"))
        put(mesh.attributes.new("修复 · 补面", "BOOLEAN", "FACE").data, "value", np.arange(len(f)) >= n, "?")
        if f"b{k}_root_count" in source and (count := int(field("root_count"))):
            roots = mesh.attributes.new("修复 · 发根缺口", "BOOLEAN", "FACE")
            mask = np.zeros(len(f), dtype=bool)
            mask[n : n + count] = True
            put(roots.data, "value", mask, "?")
        put(mesh.attributes.new("修复 · 原顶点编号", "INT", "POINT").data, "value", field("original"), "i")
        ob = bpy.data.objects.new(f"试片 · {k:03d}", mesh)
        scene.collection.objects.link(ob)
        ob.color = field("color")
        for title, mask in (
            ("原面 · 未移动", field("fixed")),
            ("原边界", field("border")),
            ("补面", field("original") < 0),
        ):
            group = ob.vertex_groups.new(name=title)
            group.add(np.flatnonzero(mask).tolist(), 1.0, "REPLACE")
        ob["分区编号"] = int(k)
        ob["体积 mm³"] = round(float(field("volume")), 3)
        ob["建模"] = "保留原面 · 局部补面"
        ob["沿用原始三角面占比（面积）"] = round(float(field("source_area")), 5)
        ob["原位未动三角面占比（面积）"] = round(float(field("fixed_area")), 5)
        ob.location = (c + origin) * 0.001
        ob.keyframe_insert("location", frame=1)
        ob.keyframe_insert("rotation_euler", frame=1)
        objects.append((ob, points, np.radians(field("view"))))
    for frame, title in ((1, "原位"), (31, "外侧"), (61, "内侧")):
        scene.timeline_markers.new(title, frame=frame)
    max_width = 0.0
    for idx, frame in enumerate([31, 61]):
        row = []
        left = 0.0
        for ob, pts, angles in objects:
            a = angles[idx]
            view = pts @ np.array(
                [[np.cos(a), -np.sin(a), 0.0], [np.sin(a), np.cos(a), 0.0], [0.0, 0.0, 1.0]]
            )
            lo, hi = view.min(0), view.max(0)
            shift = np.array([left - lo[0], -0.5 * (hi[1] + lo[1]), -0.5 * (hi[2] + lo[2])])
            row.append((ob, shift, a))
            left += hi[0] - lo[0] + 0.035
        width = left - 0.035
        max_width = max(width, max_width)
        for ob, shift, a in row:
            ob.rotation_euler[2] = -a
            ob.location = shift + np.array([-width * 0.5, 0.0, origin[2] * 0.001])
            ob.keyframe_insert("location", frame=frame)
            ob.keyframe_insert("rotation_euler", frame=frame)
    scene["查看"] = "第 1 帧是原位，第 31 帧看外侧，第 61 帧看内侧。原面和补面可通过顶点组选择。"
    scene.frame_set(31)
    center = Vector((0.0, 0.0, origin[2] * 0.001))
    rot = Vector((0.0, 1.0, 0.0)).to_track_quat("-Z", "Y")

    def style(shading):
        shading.light = "STUDIO"
        shading.color_type = "OBJECT"
        shading.show_cavity = True
        shading.cavity_type = "WORLD"
        shading.show_object_outline = False

    scene.render.engine = "BLENDER_WORKBENCH"
    style(scene.display.shading)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                space = area.spaces.active
                style(space.shading)
                space.overlay.show_overlays = False
                rv = space.region_3d
                rv.view_perspective = "ORTHO"
                rv.view_location = center
                rv.view_distance = max(0.47, max_width * 1.05)
                rv.view_rotation = rot
    dest.parent.mkdir(parents=True, exist_ok=True)
    context.preferences.filepaths.save_version = 0
    print(
        "Study",
        len(objects),
        bpy.ops.wm.save_as_mainfile(filepath=str(dest), compress=True, relative_remap=True),
        dest,
        flush=True,
    )


if __name__ == "__main__":
    op, directory, *args = sys.argv[sys.argv.index("--") + 1 :]
    folder = Path(directory).resolve()
    if op == "capture":
        folder.mkdir(parents=True, exist_ok=True)
        capture(folder, bpy.context.scene)
        uvs(folder, bpy.context.scene)
    elif op == "uvs":
        uvs(folder, bpy.context.scene)
    elif op == "study":
        study(folder, Path(args[0]).resolve())
    elif op == "flow":
        build_flow(folder, bpy.context.scene, Path(args[0]).resolve())
    elif op == "build":
        build(folder, bpy.context.scene, Path(args[0]).resolve())
    else:
        raise ValueError(op)
