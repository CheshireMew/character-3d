"""Background-only GLB inspection in Blender's importer and Cycles. No open user scene."""
import bpy
from mathutils import Matrix,Vector
import json
import sys


def render(q):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=q["path"],import_pack_images=True)
    scene=bpy.context.scene
    for obj in scene.objects:
        if obj.type=="ARMATURE":
            obj.data.pose_position="REST"
    cam=bpy.data.cameras.new("Form3D proof camera")
    cam.type="ORTHO"
    cam.clip_start=.001
    cam.clip_end=100.
    camera=bpy.data.objects.new("Proof",cam)
    scene.collection.objects.link(camera)
    scene.camera=camera
    scene.world=bpy.data.worlds.new("Form3D")
    # Match the neutral ambient, key and camera-relative fill in fitting/look.py.
    scene.world.use_nodes=True
    background=scene.world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value=(1,1,1,1)
    background.inputs["Strength"].default_value=.63
    scene.render.engine="CYCLES"
    scene.cycles.samples=16
    scene.cycles.max_bounces=2
    scene.cycles.use_denoising=True
    scene.render.resolution_percentage=100
    scene.render.film_transparent=True
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_mode="RGBA"
    scene.view_settings.view_transform="Standard"
    light=bpy.data.lights.new("Key",type="SUN")
    light.energy=1.05
    obj=bpy.data.objects.new("Key",light)
    scene.collection.objects.link(obj)
    fill=bpy.data.lights.new("Fill",type="SUN")
    fill.energy=.30
    second=bpy.data.objects.new("Fill",fill)
    scene.collection.objects.link(second)
    sun=Vector([0,0,-1])
    for job in q["jobs"]:
        w,h=job["size"]
        scene.render.resolution_x=w
        scene.render.resolution_y=h
        cam.ortho_scale=job["width_mm"]*.001*max(1,h/w)
        mat=Matrix(job["axes"]).transposed()
        camera.matrix_world=Matrix.Translation(Vector(job["center_mm"])*.001+mat@Vector([0,0,5]))@mat.to_4x4()
        obj.rotation_euler=sun.rotation_difference(-(mat@Vector(job["light"])).normalized()).to_euler()
        second.rotation_euler=sun.rotation_difference(-(mat@Vector([.68,.24,.63])).normalized()).to_euler()
        scene.render.filepath=job["out"]
        bpy.ops.render.render(write_still=True)
    return dict(version=bpy.app.version_string,meshes=sum(x.type=="MESH" for x in scene.objects),
                materials=len(bpy.data.materials),armatures=len(bpy.data.armatures),images=len(bpy.data.images))


if __name__=="__main__":
    print("FORM3D "+json.dumps(render(json.load(sys.stdin))))
