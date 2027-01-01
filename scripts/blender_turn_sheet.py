"""Render front, profile and back from one evaluated pose, in one Blender process."""
from fnmatch import fnmatchcase
import math
from pathlib import Path
import bpy
import numpy as np
from mathutils import Matrix, Vector
from blender_delivery import check, obj, fields, patterns, extrema, number
from blender_culling import respect_culling

D, C = bpy.data, bpy.context


def pose(p):
    """Optional pose overrides for previews only. Never written back to the .blend."""
    fields(p, "detach action rig slot rotation_mode reset properties")
    for name in p.get("detach", []):
        o = obj(name)
        if o.animation_data:
            o.animation_data.action = None
            o.animation_data.use_nla = False
    if "action" in p:
        rig = obj(p.get("rig"), "ARMATURE")
        action = D.actions.get(p["action"])
        check(action is not None, f"缺少动作 {p['action']}")
        anim = rig.animation_data_create()
        anim.use_nla = False
        anim.action = action
        if action.slots:
            slot = p.get("slot", 0)
            check(type(slot) == int and 0 <= slot < len(action.slots), "动作插槽编号无效")
            anim.action_slot = action.slots[slot]
        if "rotation_mode" in p:
            check(p["rotation_mode"] in ("XYZ","XZY","YXZ","YZX","ZXY","ZYX","QUATERNION"), "旋转模式无效")
            for b in rig.pose.bones:
                b.rotation_mode = p["rotation_mode"]
    else:
        check(not set(p).intersection(("rig","rotation_mode","slot")), "姿势的 rig、rotation_mode 和 slot 需搭配 action")
    for row in p.get("reset", []):
        fields(row, "rig bones restore_copy_rotation")
        rig = obj(row.get("rig"), "ARMATURE")
        names = patterns(row.get("bones"))
        bones = [b for b in rig.pose.bones if any(fnmatchcase(b.name,n) for n in names)]
        check(bones, f"没有匹配的骨骼 {names}")
        for b in bones:
            b.matrix_basis = Matrix.Identity(4)
            if row.get("restore_copy_rotation", False):
                for c in b.constraints:
                    if c.type == "COPY_ROTATION":
                        c.influence = 1.
                        c.mute = False
    for name, changes in p.get("properties", {}).items():
        o = obj(name)
        for key, value in changes.items():
            check(key in o and number(value) and number(o[key]), f"找不到可调的数值属性 {name}.{key}")
            o[key] = type(o[key])(value)
        o.update_tag()


def bounds(s, excludes):
    hidden = set()
    for pattern in patterns(excludes) if excludes else []:
        for o in s.objects:
            if fnmatchcase(o.name, pattern):
                hidden.add(o)
                hidden.update(o.children_recursive)
    widgets = {b.custom_shape for o in s.objects if o.type == "ARMATURE"
               for b in o.pose.bones if b.custom_shape}
    for o in hidden | widgets:
        if o.animation_data:
            for driver in o.animation_data.drivers:
                if driver.data_path == "hide_render":
                    driver.mute = True
        o.hide_render = True
    C.view_layer.update()
    deps = C.evaluated_depsgraph_get()
    check(all(o.evaluated_get(deps).hide_render for o in hidden), "排除项仍被动画显示，请选择另一帧或解除对应动作")
    boxes = []
    for entry in deps.object_instances:
        o = entry.object
        if (o.type not in ("MESH", "CURVE", "SURFACE", "FONT") or o.hide_render
                or not o.visible_camera or o.original in hidden or o.original in widgets):
            continue
        if entry.is_instance and entry.parent and entry.parent.original in hidden:
            continue
        box = extrema(o, entry.matrix_world)
        if box is not None:
            boxes.append(box)
    check(boxes, "没有可见的角色几何")
    points = np.vstack(boxes)
    lo,hi = points.min(axis=0),points.max(axis=0)
    check(np.isfinite(points).all() and hi[2]-lo[2] > 1e-7, "取景范围无效")
    return Vector((lo+hi)/2), hi-lo, len(hidden)


def settings(s, p):
    r = s.render
    r.use_compositing = False
    r.use_sequencer = False
    r.use_border = r.use_stamp = r.use_multiview = False
    r.use_motion_blur = r.use_freestyle = False
    r.resolution_percentage = 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    r.image_settings.color_depth = "8"
    r.film_transparent = False
    r.engine = "CYCLES"
    r.use_persistent_data = True
    c = s.cycles
    c.samples = p.get("samples", 24)
    c.use_denoising = True
    c.denoiser = "OPENIMAGEDENOISE"
    c.denoising_use_gpu = False
    c.device = "CPU"
    if p.get("gpu", True):
        prefs = C.preferences.addons["cycles"].preferences
        for backend in ("OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"):
            try:
                prefs.compute_device_type = backend
            except TypeError:
                continue
            prefs.get_devices()
            if any(d.type == backend for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == backend
                c.device = "GPU"
                break


def lighting(s, p, center, extent):
    choice = p.get("lighting", "auto")
    check(choice in ("auto","scene","neutral"), "lighting 应为 auto、scene 或 neutral")
    lights = [o for o in s.objects if o.type=="LIGHT" and not o.hide_render]
    if choice == "scene" or (choice == "auto" and (lights or s.world)):
        return "scene", [(o,o.matrix_world.copy()) for o in lights]
    for lamp in lights:
        lamp.hide_render = True
    world = D.worlds.new("Turn sheet · Fill")
    world.color = (.53,.55,.60)
    world.use_nodes = True
    world.node_tree.nodes.get("Background").inputs["Color"].default_value = (.53,.55,.60,1)
    s.world = world
    lamps = []
    for name, direction, power, size in [
            ("Key", (-.8,-1.35,1.05), 5.0, 1.35), ("Rim", (.85,.65,.5), 2.25, .85)]:
        data = D.lights.new(name, "AREA")
        data.shape, data.size = "DISK", size*extent
        data.energy = power*extent**2
        lamp = D.objects.new(name,data)
        s.collection.objects.link(lamp)
        transform = Matrix.Translation(center+Vector(direction)*extent)
        transform @= (-Vector(direction)).to_track_quat("-Z","Y").to_matrix().to_4x4()
        lamp.matrix_world = transform
        lamps.append((lamp,transform))
    return "neutral", lamps


def render(spec):
    p = spec["profile"]
    fields(p, "frame pose exclude height samples margin side gpu rotate_lights box_mm lighting respect_culling")
    s = C.scene
    height, samples = p.get("height", 2048), p.get("samples",24)
    check(type(height)==int and 128 <= height <= 8192 and type(samples)==int and 1<=samples<=4096,
          "高度应为 128 到 8192，采样应为 1 到 4096")
    margin, side = p.get("margin",.06), p.get("side","right")
    check(side in ("left","right") and number(margin) and .01 <= margin <= .4, "side 或 margin 无效")
    check(all(type(p[k])==bool for k in ("gpu","rotate_lights","respect_culling") if k in p), "开关应为布尔值")
    frame = p.get("frame", s.frame_current)
    check(type(frame)==int, "frame 应为整数")
    pose(p.get("pose", {}))
    s.frame_set(frame)
    settings(s, p)
    center, span, excluded = bounds(s, p.get("exclude", []))
    culled = respect_culling(o for o in s.objects if not o.hide_render) if p.get("respect_culling",True) else 0
    mm = s.unit_settings.scale_length*1000
    if "box_mm" in p:
        box = p["box_mm"]
        check(isinstance(box,list) and len(box)==6 and all(map(number,box)) and min(box[3:])>0,
              "box_mm 需要毫米单位的 [中心X,中心Y,中心Z,宽,深,高]")
        center = Vector(box[:3])/mm
        span = np.asarray(box[3:])/mm
    box = [float(x*mm) for x in (*center,*span)]
    extent = float(span[2])/(1-2*margin)
    scale = extent/height
    widths = [max(16, math.ceil((span[i]/scale + 2*margin*height)/2)*2) for i in (0,1,0)]
    check(sum(widths)*height < 110_000_000 and max(widths) < height*4,
          "取景范围过大，请检查接影地板、布景或降低输出高度")
    data = D.cameras.new("Turn sheet")
    cam = D.objects.new(data.name, data)
    s.collection.objects.link(cam)
    data.type = "ORTHO"
    data.sensor_fit = "VERTICAL"
    data.ortho_scale = extent
    distance = max(extent, float(max(span)))*2
    data.clip_start = max(.00001,distance*.001)
    data.clip_end = max(1.,distance*3)
    mode, lights = lighting(s,p,center,extent)
    views = ["front",side,"back"]
    s.render.resolution_y = height
    for key, angle, width in zip(views,[0,90 if side=="right" else -90,180],widths):
        rot = Matrix.Rotation(math.radians(angle),4,"Z")
        if p.get("rotate_lights", mode=="neutral"):
            for light,matrix in lights:
                light.matrix_world = Matrix.Translation(center) @ rot @ Matrix.Translation(-center) @ matrix
        s.camera = cam
        cam.matrix_world = rot @ Matrix.Rotation(math.pi/2,4,"X")
        cam.location = center + rot.to_3x3() @ Vector((0,-distance,0))
        s.render.resolution_x = width
        path = Path(spec["work"]) / (key + ".png")
        s.render.filepath = str(path)
        C.view_layer.update()
        check(bpy.ops.render.render(write_still=True)=={"FINISHED"} and path.is_file(), f"{key} 渲染失败")
    return dict(source=spec["source"], out=spec["out"], views=views, widths=widths,
                frame=frame, size=[sum(widths),height], mm_per_pixel=scale*mm, box_mm=box,
                excluded=excluded, device=s.cycles.device, lighting=mode, single_sided=culled)
