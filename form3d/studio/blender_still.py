"""Blender side of the still renderer. Open the master read-only and evaluate the current outfit."""
import json
import sys
from pathlib import Path
from math import sin, cos, radians
import bpy
import numpy as np
from mathutils import Vector

work = Path(sys.argv[-1])
plan = json.loads((work / "shot.json").read_text("utf8"))
bpy.ops.wm.open_mainfile(filepath=plan["source"], load_ui=False, use_scripts=False)
scene = bpy.context.scene
if scene.get("NX_BaseColorSource") == "blender":
    plan["baseColorSource"] = "blender"
if abs(scene.unit_settings.scale_length - .01) > 1.e-6:
    raise ValueError("母版必须沿用夜希的厘米坐标")
if not {"HD36_Grain", "HD36_Lip", "HD36_Blood"} <= set(scene.objects["NX_Face"].data.attributes.keys()):
    raise ValueError("没有找到 HD36 面部材质属性")
if "HD36_IrisAxis" not in scene.objects["NX_Eyes"].data.attributes:
    raise ValueError("没有找到 HD36 虹膜材质属性")


def load_detail_controls():
    """Use the same native modifier inputs as the Blender panel, without saving the file."""
    mode = plan.get("requestedMode")
    overrides = plan.get("requestedDetails") or []
    if "NX_HD39" not in scene:
        if mode or overrides:
            raise ValueError("这份母版没有高清材质面板，请改用 HD39")
        return
    spec = json.loads(scene["NX_HD39"])
    board = scene.objects[spec["object"]]
    inputs = board.modifiers[spec["modifier"]].properties.inputs
    def socket(identifier):
        return getattr(inputs, identifier)
    menu = socket(spec["mode"])
    if not mode and overrides:
        mode = "custom"
    if mode:
        menu.value = spec["modes"][mode]
    mode = next(k for k, label in spec["modes"].items() if label == menu.value)
    labels = {v[0]: k for k, v in spec["items"].items()}
    for arg in overrides:
        name, _, value = arg.partition("=")
        key = labels.get(name.strip(), name.strip())
        if key not in spec["items"]:
            raise ValueError("无效项目 " + name + "，可选 " + "、".join(labels))
        _, toggle, power = spec["items"][key]
        value = value.strip().lower()
        if value in ("on", "true", "开", "off", "false", "关"):
            socket(toggle).value = value in ("on", "true", "开")
        else:
            level = float(value.removesuffix("%"))
            if not 0 <= level <= 100:
                raise ValueError("强度须在 0 到 100 之间")
            socket(toggle).value = True
            socket(power).value = level
    board.update_tag()
    bpy.context.view_layer.update()
    plan["mode"] = mode
    plan["details"] = {
        k: (100 if mode == "on" else 0 if mode == "off" or not socket(enabled).value
            else round(socket(level).value, 4))
        for k, (_, enabled, level) in spec["items"].items()
    }
    (work / "shot.json").write_text(json.dumps(plan), "utf8")


load_detail_controls()
clay = plan.get("mode") == "clay"

# Cycles supplies the small-scale material response. The principal lighting and
# drawing come from the same WebGL stage and shader modules as the turntable.
scene.render.engine = "CYCLES"
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "AgX - Medium High Contrast"
scene.view_settings.exposure = .164
scene.view_settings.gamma = 1
scene.render.resolution_percentage = 100
scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
scene.render.use_border = False
scene.render.use_compositing = False
scene.render.use_sequencer = False
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "BW" if clay else "RGB"
scene.render.image_settings.color_depth = "8"
scene.render.use_persistent_data = not clay
scene.cycles.use_denoising = True
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = .028
scene.cycles.max_bounces = 6
scene.cycles.seed = 0
scene.cycles.use_animated_seed = False
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "OPTIX"
prefs.get_devices()
for dev in prefs.devices:
    dev.use = dev.type == "OPTIX"
scene.cycles.device = "GPU" if any(d.use for d in prefs.devices) else "CPU"

# Do not inherit lights from an ad-hoc preview in a later revision.
rig = json.loads(Path(__file__).with_name("still-lights.json").read_text("utf8"))
for obj in scene.objects:
    if obj.type == "LIGHT":
        obj.hide_render = True
for key, spec in rig.items():
    if key not in scene.objects or scene.objects[key].type != "LIGHT":
        raise ValueError("母版缺少微距灯光 " + key)
    obj = scene.objects[key]
    obj.hide_render = False
    obj.location = spec[1:4]
    obj.rotation_euler = spec[4:7]
    obj.data.energy, obj.data.color = spec[0], spec[7:10]
    obj.data.shape, obj.data.size, obj.data.size_y = spec[12], spec[10], spec[11]
for key, tone, power in (("Background", (.91,.83,.87,1), .226),
                         ("Background.001", (.78,.755,.77,1), 1.85)):
    bg = scene.world.node_tree.nodes[key]
    bg.inputs[0].default_value, bg.inputs[1].default_value = tone, power


def visible(collection):
    if collection.exclude or collection.collection.hide_render:
        return
    yield from collection.collection.objects
    for sub in collection.children:
        yield from visible(sub)


def take(values, key, width, dtype="f"):
    a = np.empty((len(values), width), dtype)
    values.foreach_get(key, a.ravel())
    return a


def mesh_buffer(obj, stream):
    ev = obj.evaluated_get(graph)
    geo = ev.data
    geo.calc_loop_triangles()
    if not geo.loop_triangles:
        return
    mat = obj.material_slots[0].material
    name = obj.name
    if name.startswith("NX_") and name not in plan["materials"]:
        raise ValueError("请为新部件明确指定上色 " + name)
    atlas = None
    if name.startswith("NX_") and name != "NX_Slit":
        im = next((n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"
                   and n.image and n.image.colorspace_settings.name == "sRGB"), None)
        if not im or not im.packed_file:
            raise ValueError("缺少内嵌底色 " + name)
        if im.name not in textures:
            filename = "map-%d.png" % len(textures)
            (work / filename).write_bytes(im.packed_file.data)
            textures[im.name] = filename
        atlas = textures[im.name]
    v = take(geo.vertices, "co", 3)
    basis = np.asarray(ev.matrix_world, dtype="f")[:3]
    v = (v @ basis[:, :3].T + basis[:, 3])[:, [0, 2, 1]]
    v *= np.array([.01, .01, -.01], dtype="f")
    n = take(geo.corner_normals, "vector", 3) @ np.linalg.inv(basis[:, :3])
    n = n[:, [0, 2, 1]]
    n[:, 2] *= -1
    n /= np.maximum(np.linalg.norm(n, axis=1)[:, None], 1e-8)
    uv = geo.uv_layers.get("UVMap") or geo.uv_layers.active
    coords = take(uv.data, "uv", 2) if uv else np.zeros((len(n), 2), "f")
    loops = take(geo.loops, "vertex_index", 1, "i").ravel()
    tri = take(geo.loop_triangles, "loops", 3, "i")
    tag = np.zeros((len(n), 1), "f")
    if name in ("NX_Hosiery", "NX_Details"):
        tag = take(geo.attributes["_NXTRIM"].data, "value", 1)[loops]
    if name == "NX_Face":
        # The lip contour has its own material and cannot take the skin tint.
        tag[tri[take(geo.loop_triangles, "material_index", 1, "i").ravel() == 1]] = 1
    buf = np.concatenate([v[loops], n, coords, tag], axis=1).astype("<f4", copy=False)
    parts.append(dict(name=name, atlas=atlas, offset=stream.tell(), count=len(n),
                      indices=tri.size, material=mat.name))
    if name == "NX_Hair":
        # Slot 0 keeps Gold10's atlas for the ink pass. Only opt in when the
        # evaluated hair actually wears the native shader, not after restore.
        slots = [i for i, slot in enumerate(obj.material_slots)
                 if slot.material and slot.material.get("nx_hairflow")]
        if slots:
            used = np.unique(take(geo.polygons, "material_index", 1, "i"))
            if len(used) == 1 and int(used[0]) in slots:
                active = obj.material_slots[int(used[0])].material
                if not active.node_tree.nodes.get("HairFlow NPR") or "HF_UV" not in geo.uv_layers:
                    raise ValueError("缺少 HairFlow 发色节点或毛流 UV")
                parts[-1].update(material=active.name, hairFlow=True)
                if active.get("nx_white_hair"):
                    parts[-1]["whiteHair"] = True
    buf.tofile(stream)
    tri.tofile(stream)
    # A palette is authored in the master, never in the shared Gold10 preset.
    # Export its linear-light ramp and the local (bind-space) pigment multiplier.
    pigment = geo.attributes.get("NX_Pigment")
    if pigment is not None and plan.get("baseColorSource") == "blender":
        palette = mat.node_tree.nodes.get("NX Ink Palette")
        if not palette or not palette.node_tree or pigment.domain != "POINT" or pigment.data_type != "FLOAT_VECTOR":
            raise ValueError("原画校色缺少颜色节点或顶点颜色 " + name)
        if not palette.mute:
            ramp = palette.node_tree.nodes["NX Tone"].color_ramp
            if ramp.interpolation != "LINEAR" or ramp.color_mode != "RGB":
                raise ValueError("原画校色需要 RGB 线性插值 " + name)
            stops = [[*(4.0 * c for c in e.color[:3]), e.position] for e in ramp.elements]
            parts[-1].update(pigment=stream.tell(), tones=stops)
            remap = palette.node_tree.nodes.get("NX Remap")
            if remap and not remap.mute:
                rc = remap.color_ramp
                if rc.interpolation != "LINEAR" or rc.color_mode != "RGB":
                    raise ValueError("局部分色需要 RGB 线性插值 " + name)
                parts[-1]["remap"] = [[e.position, *e.color] for e in rc.elements]
            take(pigment.data, "vector", 3)[loops].astype("<f4").tofile(stream)
    field = geo.attributes.get("HD38_Strands")
    if field:
        # The original UV atlas is cut across the locks. The flow is continuous
        # across those cuts and belongs to the three-dimensional mesh.
        parts[-1]["flow"] = stream.tell()
        t = take(field.data, "vector", 3) @ basis[:, :3].T
        t = t[:, [0, 2, 1]]
        t[:, 2] *= -1
        t[loops].astype("<f4").tofile(stream)


def strand_buffer(obj, stream):
    ev = obj.evaluated_get(graph)
    g = ev.data
    surface = obj["fiber_surface"]
    if not any(p["name"] == surface and "flow" in p for p in parts):
        raise ValueError("细丝缺少毛流来源 " + surface)
    offsets = take(g.curve_offset_data, "value", 1, "i").ravel()
    points = take(g.position_data, "vector", 3)
    if len(points) != offsets[-1] or not len(points) or np.min(np.diff(offsets)) < 2:
        raise ValueError("无效毛发曲线 " + obj.name)
    mat = np.asarray(ev.matrix_world, "f")[:3]
    points = (points @ mat[:, :3].T + mat[:, 3])[:, [0, 2, 1]]
    points *= np.array([.01, .01, -.01], "f")
    tangent = np.gradient(points, axis=0)
    ends = offsets[1:] - 1
    roots = offsets[:-1]
    tangent[roots] = points[roots+1] - points[roots]
    tangent[ends] = points[ends] - points[ends-1]
    slopes = tangent.copy()
    tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1.e-9)
    rgb = take(g.attributes["HD38_Pigment"].data, "vector", 3)
    light = take(g.attributes["HD38_Lustre"].data, "value", 1)
    radius_mm = take(g.attributes["radius"].data, "value", 1)*10
    buf = np.hstack((points, tangent, rgb, light, radius_mm))
    # Match the HD38 Catmull-Rom splines at tight turns without tessellating straight lengths.
    # The midpoint's departure from its chord is |m0 - m1| / 8, in metres.
    error_mm = 125 * np.linalg.norm(slopes - np.roll(slopes, -1, axis=0), axis=1)
    steps = 1 + np.searchsorted([.017, .073, .135], error_mm)
    steps[ends] = 1
    marks = np.r_[0, np.cumsum(steps)]
    offsets = marks[offsets]
    refined = np.empty((marks[-1], buf.shape[1]), 'f')
    refined[marks[:-1]] = buf
    for j in range(1, 4):
        i = np.flatnonzero(steps > j)
        t = (j / steps[i, None]).astype('f')
        delta = points[i+1] - points[i]
        segment = (1-t)*buf[i] + t*buf[i+1]
        segment[:, :3] += t*(1-t)*((1-t)*(slopes[i]-delta) - t*(slopes[i+1]-delta))
        refined[marks[i]+j] = segment
    buf = refined
    if not np.isfinite(buf).all() or np.min(radius_mm) <= 0:
        raise ValueError("无效细丝半径或坐标 " + obj.name)
    parts.append(dict(name=obj.name, surface=surface, offset=stream.tell(),
                      points=len(buf), curves=len(roots)))
    offsets.astype("<u4").tofile(stream)
    buf.astype("<f4", copy=False).tofile(stream)


parts, textures = [], {}
renderable = {o for o in visible(bpy.context.view_layer.layer_collection)
              if o.type == "MESH" and not o.hide_render and o.visible_camera}
for o in renderable:
    for mod in o.modifiers:
        if mod.show_viewport != mod.show_render:
            mod.show_viewport = mod.show_render
        if mod.type == "SUBSURF":
            mod.levels = mod.render_levels
bpy.context.view_layer.update()
graph = bpy.context.evaluated_depsgraph_get()
if not clay:
    with (work / "mesh.bin").open("wb") as stream:
        for obj in sorted(renderable, key=lambda o: o.name):
            mesh_buffer(obj, stream)
        strands = {o for o in visible(bpy.context.view_layer.layer_collection)
                   if o.type == "CURVES" and o.get("fiber_surface") and not o.hide_render and o.visible_camera}
        for obj in sorted(strands, key=lambda o: o.name):
            if plan.get("details", {}).get(obj.get("HD39_channel"), 100) > 0:
                strand_buffer(obj, stream)
    missing = set(plan["materials"]) - {p["name"] for p in parts}
    if missing:
        raise ValueError("母版缺少 " + ", ".join(sorted(missing)))
    (work / "parts.json").write_text(json.dumps(parts), "utf8")
elif any(p.material_index == 1 for p in scene.objects['NX_Face'].evaluated_get(graph).data.polygons):
    raise ValueError("灰模仍有脸部描边，请检查显示模式")
c = bpy.data.objects.new("Gold10 proof", bpy.data.cameras.new("Gold10 orthographic"))
scene.collection.objects.link(c)
scene.camera = c
c.data.type = "ORTHO"
c.data.clip_end = 1000
for key, (w, h, x, z, span, yaw, tilt, samples) in plan["shots"].items():
    az, el = radians(yaw), radians(tilt)
    axis = Vector((sin(az)*cos(el), -cos(az)*cos(el), sin(el)))
    c.location = Vector((x, -10, z)) + 300*axis
    c.rotation_euler = (-axis).to_track_quat("-Z", "Y").to_euler()
    c.data.ortho_scale = span
    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.cycles.samples = samples
    scene.render.filepath = str(work / (key + ".png"))
    bpy.context.view_layer.update()
    bpy.ops.render.render(scene=scene.name, write_still=True)
