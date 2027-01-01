"""Build the Form3D common preset in a fresh Blender process."""

import sys
from pathlib import Path
import collections
import json
import re

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cel_nodes import frame_scene, ink, install, surface
from cel_style import classify
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from blender_culling import respect_culling


def coords(obj):
    mesh = obj.data
    xyz = np.empty(len(mesh.vertices) * 3, "f")
    mesh.vertices.foreach_get("co", xyz)
    return xyz.reshape(-1, 3) @ np.array(obj.matrix_world.to_3x3(), "f").T + np.array(
        obj.matrix_world.translation, "f"
    )


def bind_hair(meshes):
    # Height and centre are measured in rest space. No per-avatar UV atlas.
    if not meshes:
        return
    points = {o: coords(o) for o in meshes}
    p = np.concatenate(list(points.values()))
    high = p[:, 2].max()
    top = p[p[:, 2] > high - max(np.ptp(p[:, 0]) * 0.22, 1.0e-6)]
    left, right = np.percentile(top, [0.25, 99.75], axis=0)
    width = max(right[0] - left[0], 1.0e-5)
    pivot = np.array([(left[0] + right[0]) * 0.5, (left[1] + right[1]) * 0.5, high])
    for obj, q in points.items():
        attr = obj.data.attributes
        loc = attr.get("F3D_Crown") or attr.new("F3D_Crown", "FLOAT_VECTOR", "POINT")
        loc.data.foreach_set(
            "vector", np.ascontiguousarray((q - pivot) / width, "f").ravel()
        )
        obj.data.update()


def prepare(scene, layer, cfg, *, unlit=False):
    objects = []
    # The glTF importer can add a hidden helper sphere for bone controls.
    widgets = {
        bone.custom_shape
        for arm in scene.objects if arm.type == "ARMATURE"
        for bone in arm.pose.bones if bone.custom_shape
    }
    for o in scene.objects:
        if o.type != "MESH" or o.hide_render or not len(o.data.vertices):
            continue
        if o in widgets or any(re.search(p, o.name, re.I) for p in cfg["exclude"]):
            o.hide_render = True
            continue
        if o.visible_get(view_layer=layer):
            objects.append(o)
    if not objects:
        raise ValueError("没有可见角色网格")
    hair = set()
    jobs = {}
    groups = {}
    origin = {}
    count = collections.Counter()
    for idx, o in enumerate(objects, 1):
        o.pass_index = idx
        if not o.material_slots:
            o.data.materials.append(bpy.data.materials.new("Form3D Base"))
        for slot in o.material_slots:
            mat = slot.material
            if not mat:
                mat = bpy.data.materials.new("Form3D Base")
                slot.material = mat
            role, pal = classify(mat.name, o.name, cfg)
            if role == "hair":
                hair.add(o)
            key = mat, role, pal
            if mat in origin and origin[mat] != key:
                if key not in jobs:
                    jobs[key] = mat.copy()
                slot.link = "OBJECT"
                slot.material = jobs[key]
            else:
                origin[mat] = key
                jobs[key] = mat
    bind_hair(hair)
    layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    verts = np.concatenate([coords(o.evaluated_get(deps)) for o in objects])
    if not len(verts):
        raise ValueError("角色网格在当前帧中为空")
    h, floor = frame_scene(scene, verts, cfg)
    for (_, role, pal), mat in jobs.items():
        count[role] += 1
        # GLBs imported into an empty scene have no studio lighting. Preserve
        # the texture on protected features without turning the face black.
        protected = unlit and role == "keep" and mat.node_tree and any(
            n.type == "BSDF_PRINCIPLED" for n in mat.node_tree.nodes)
        if protected:
            role, pal = "flat", None
        if role != "keep" and role not in groups:
            groups[role] = surface(role, cfg, h)
        install(mat, role, pal, groups.get(role), cfg)
        if protected:
            mat.pass_index = 3
    if cfg["respectCulling"]:
        respect_culling(objects)
    ink(scene, layer, h, floor, cfg)
    return dict(count)


def main(spec, out):
    if spec["source"]:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=spec["source"])
    ctx = bpy.context
    scene = ctx.scene
    if spec["frame"] is not None:
        scene.frame_set(spec["frame"])
    cfg = spec["settings"]
    r = scene.render
    r.engine = "CYCLES"
    r.resolution_x, r.resolution_y = spec["size"] or [1536, 2048]
    r.resolution_percentage = 100
    r.pixel_aspect_x = r.pixel_aspect_y = 1.0
    r.film_transparent = True
    r.use_border = False
    r.use_freestyle = False
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.gamma = 1.0
    scene.view_settings.look = "None"
    scene.view_settings.exposure = cfg["exposure"]
    scene.cycles.samples = cfg["samples"]
    scene.cycles.use_denoising = True
    scene.cycles.denoiser = "OPENIMAGEDENOISE"
    scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.max_bounces = 2
    scene.cycles.transparent_max_bounces = 8
    unlit = scene.world is None and not any(o.type == "LIGHT" and not o.hide_render for o in scene.objects)
    roles = prepare(scene, ctx.view_layer, cfg, unlit=bool(spec["source"]) or unlit)
    scene["form3d_style"] = "anime-cel-common"
    if spec.get("preset"):
        scene["form3d_preset"] = json.dumps(spec["preset"], ensure_ascii=False)
    scene["form3d_profile"] = json.dumps(cfg, ensure_ascii=False)
    if out.suffix.lower() == ".blend":
        r.filepath = "//" + out.stem + ".png"
        for screen in bpy.data.screens:
            for a in screen.areas:
                if a.type == "VIEW_3D":
                    space = a.spaces.active
                    space.region_3d.view_perspective = "CAMERA"
                    space.overlay.show_overlays = False
                    if space.use_local_camera:
                        space.camera = scene.camera
        bpy.ops.wm.save_as_mainfile(
            filepath=str(out), compress=True, relative_remap=True
        )
    else:
        r.filepath = str(out)
        bpy.ops.render.render(scene=scene.name, write_still=True)
    print(
        "FORM3D "
        + json.dumps(
            dict(
                out=str(out),
                roles=roles,
                frame=scene.frame_current,
                style=scene["form3d_style"],
            )
        )
    )


if __name__ == "__main__":
    main(json.load(sys.stdin), Path(sys.argv[-1]))
