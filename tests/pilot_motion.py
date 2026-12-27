"""Blender smoke test with the generated walk.json and blink/ files. Uses a clean armature."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from anime.motion import gait, springs
from look_tools import eye_sequence
from skin_tools import layer_weights


def exercise(folder):
    scene = bpy.context.scene
    scene.render.fps = 30
    bpy.ops.object.armature_add(enter_editmode=True)
    rig = bpy.context.object
    bones = rig.data.edit_bones
    pelvis = bones[0]
    pelvis.name = "pelvis"
    pelvis.head, pelvis.tail = (0, -.014, .9), (0, -.014, 1.05)

    def joint(name, head, tail, parent, connected=False):
        b = bones.new(name)
        b.head, b.tail = head, tail
        b.parent, b.use_connect = parent, connected
        return b

    chest = joint("chest", pelvis.tail, (0, -.014, 1.35), pelvis, True)
    joint("head", chest.tail, (0, -.014, 1.57), chest, True)
    chains = []
    for x, side in ((.085, ".L"), (-.085, ".R")):
        thigh = joint("thigh"+side, (x, -.024, .905), (x, -.052, .513), pelvis)
        shin = joint("shin"+side, thigh.tail, (x, -.024, .122), thigh, True)
        foot = joint("foot"+side, shin.tail, (x, -.134, .028), shin, True)
        joint("toes"+side, foot.tail, (x, -.189, .028), foot, True)
        upper = joint("upper"+side, (x*2, 0, 1.35), (x*2, 0, 1.11), chest)
        joint("lower"+side, upper.tail, (x*2, .01, .884), upper, True)
        a = joint("cloth1"+side, (x, .10, .92), (x, .12, .74), pelvis)
        b = joint("cloth2"+side, a.tail, (x, .14, .56), a, True)
        chains.append([a.name, b.name])
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.mesh.primitive_plane_add()
    test = bpy.context.object
    test.modifiers.new("Armature", "ARMATURE").object = rig
    group = test.vertex_groups.new(name="pelvis")
    group.add([0], .7, "REPLACE")
    assert layer_weights(test, [(0, 2)]) == 1 and abs(group.weight(2)-.7) < 1e-6
    if "--fixture" in sys.argv:
        path = folder/"actor.blend"
        if path.exists():
            raise FileExistsError(path)
        bpy.ops.wm.save_as_mainfile(filepath=str(path))
        return
    mapping = {b.name:b.name for b in rig.data.bones if not b.name.startswith("cloth")}
    motion = json.loads((folder/"walk.json").read_text())
    walk, reach = gait(rig, motion, mapping, reach_limit=.03)
    assert walk.frame_end > 55
    scene.frame_set(1)
    foot = rig.pose.bones["foot.L"]
    first = foot.head.copy()
    assert (first-Vector(motion["frames"][0]["legs"][0]["ankle"])).length < 1e-4
    scene.frame_set(9)
    assert (first-foot.head).length > .04
    cloth, collision = springs(rig, chains, 1, 56, wind=(0., .6, 0.),
                               colliders=[("pelvis", (0., 0., 0.), .08)], tolerance=.0001)
    scene.frame_set(26)
    tip = rig.pose.bones["cloth2.L"].tail.copy()
    cloth.mute = True
    scene.frame_set(26)
    assert (tip-rig.pose.bones["cloth2.L"].tail).length > 1e-5
    mat = eye_sequence("Blink", folder/"blink/eyes-0001.png", 9)
    tex = next(n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
    assert tex.image_user.frame_duration == 9 and tex.image.source == "SEQUENCE"
    print("BLENDER", dict(ankle_error=reach, tip_in_sphere=collision, eye_frames=9))


exercise(Path(sys.argv[-1]))
