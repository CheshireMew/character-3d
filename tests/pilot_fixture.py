"""Run in Blender background with -- <new.blend>. A two-bone posed cuff and an unbound trim."""
from pathlib import Path
import sys

import bpy
from mathutils import Vector


def sample(path):
    if path.exists():
        raise FileExistsError(path)
    bpy.ops.object.armature_add(enter_editmode=True)
    arm = bpy.context.object
    arm.name = "TestRig"
    first = arm.data.edit_bones[0]
    first.name = "Arm"
    second = arm.data.edit_bones.new("Forearm")
    second.head = first.tail
    second.tail = (0, 0, 2)
    second.parent = first
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.pose.bones["Forearm"].rotation_mode = "XYZ"
    arm.pose.bones["Forearm"].rotation_euler.x = .82
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=.1, depth=.45, location=(0, 0, 1))
    sleeve = bpy.context.object
    sleeve.name = "Cuff"
    for name, weight in (("Arm", .25), ("Forearm", .75)):
        group = sleeve.vertex_groups.new(name=name)
        group.add(list(range(32)), weight, "REPLACE")
    sleeve.modifiers.new("Skin", "ARMATURE").object = arm
    sleeve.shape_key_add(name="Basis")
    key = sleeve.shape_key_add(name="Existing", from_mix=False)
    key.data[7].co += Vector((0, .001, 0))
    key.value = .35
    bpy.ops.mesh.primitive_cube_add(size=.03, location=(.2, 0, 1))
    bpy.context.object.name = "Trim"
    bpy.ops.mesh.primitive_cube_add(size=.05, location=(.3, 0, 1))
    bpy.context.object.name = "Unsupported"
    bpy.context.object.modifiers.new("Subdiv", "SUBSURF")
    bpy.ops.wm.save_as_mainfile(filepath=str(path))


sample(Path(sys.argv[-1]))
