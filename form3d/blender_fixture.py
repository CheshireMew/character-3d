"""A small synthetic round-trip target for the background Blender test only."""
import bpy
import sys
from pathlib import Path


def build(path):
    if path.exists():
        raise FileExistsError(path)
    data = bpy.data.armatures.new("OffsetTest")
    rig = bpy.data.objects.new("OffsetTest",data)
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for i,name in enumerate(("Upper","Lower")):
        bone=data.edit_bones.new(name)
        bone.head=(0,0,i*.25)
        bone.tail=(0,0,(i+1)*.25)
        if i:
            bone.parent=data.edit_bones["Upper"]
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.pose.bones["Lower"].rotation_quaternion = (.94,.29,.08,0.)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12,ring_count=8,radius=.05,location=(0,0,.25))
    sleeve=bpy.context.object
    sleeve.name="Cuff"
    for name,value in (("Upper",.38),("Lower",.62)):
        group=sleeve.vertex_groups.new(name=name)
        group.add(list(range(len(sleeve.data.vertices))),value,"REPLACE")
    mod=sleeve.modifiers.new("Pose","ARMATURE")
    mod.object=rig
    sleeve.shape_key_add(name="Basis")
    key=sleeve.shape_key_add(name="Bend")
    key.data[2].co.y+=.003
    key.value=.5
    for i,name in enumerate(("Trim","Unsupported")):
        bpy.ops.mesh.primitive_cube_add(size=.025,location=(.12+i*.06,0,.25))
        bpy.context.object.name=name
    bpy.context.object.modifiers.new("Topology","SUBSURF")
    # Separate moving support for static trim and an animated sleeve.
    bpy.ops.mesh.primitive_plane_add(size=.45,location=(0,.11,.25),rotation=(1.5707963267948966,0,0))
    support=bpy.context.object
    support.name="Support"
    for f,value in [(1,.11),(6,.106),(12,.11)]:
        support.location.y=value
        support.keyframe_insert("location",frame=f)
    for f,value in [(1,.5),(6,.9),(12,.5)]:
        key.value=value
        key.keyframe_insert("value",frame=f)
    bpy.context.scene.frame_set(12)
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


if __name__=="__main__":
    build(Path(sys.argv[-1]))
