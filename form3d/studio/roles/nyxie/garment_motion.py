"""Read keyed garment corrections and evaluated leg motion on Fusion07 and newer."""
import bpy
import numpy as np
from mathutils import Euler, Matrix, Quaternion


def legs(context, rig, action, count):
    # Evaluate constrained IK after all vertex and morph data have been read.
    scene = context.scene
    hidden = [o for o in scene.objects if o.type == "MESH" and not o.hide_viewport]
    ad = rig.animation_data
    old, slot, frame = ad.action, ad.action_slot, scene.frame_current
    names = [b+"_"+side for side in "LR" for b in ("UpperLeg","LowerLeg","Foot","FootIK","ShinSkin")]
    rows = {k: [] for k in names}
    try:
        for o in hidden:
            o.hide_viewport = True
        ad.action = action
        ad.action_slot = action.slots[0]
        for f in range(1, count+1):
            scene.frame_set(f)
            pose = rig.evaluated_get(context.evaluated_depsgraph_get()).pose.bones
            for name in names:
                b = pose[name]
                m = b.parent.matrix.inverted_safe() @ b.matrix
                x, y, z = m.translation
                w, i, j, k = m.to_quaternion()
                rows[name].append((x, z, -y, i, k, -j, w))
    finally:
        ad.action = old
        if slot:
            ad.action_slot = slot
        scene.frame_set(frame)
        for o in hidden:
            o.hide_viewport = False
    return {k: np.array(v) for k,v in rows.items()}


def bake(gl, fields, meta, bank, rig, fx):
    if not fields:
        return
    data = gl.d
    joints = data["skins"][0]["joints"]
    names = meta["bones"]
    matrices = gl.values(data["skins"][0]["inverseBindMatrices"], 16).copy()
    rest_axes = np.linalg.inv(matrices.reshape(-1, 4, 4).transpose(0, 2, 1))
    xyz = Matrix(((1,0,0),(0,0,1),(0,-1,0))).to_quaternion()
    drape = {"fields": {group: list(v) for group, v in fields.items()}, "curves": {}}
    meta["look"]["drape"] = drape
    for clip in data["animations"]:
        code = clip["name"]
        entry = bank[code]
        n = entry["frames"]
        action = bpy.data.actions[entry["acts"][2]]
        curves = action.layers[0].strips[0].channelbag(action.slots[0]).fcurves
        controls = drape["curves"][code] = {}
        for curve in curves:
            if curve.data_path.startswith('["F07.'):
                controls[curve.data_path[2:-2]] = [round(curve.evaluate(i+1), 6) for i in range(n)]
        # The old motion library predates the IK orientation fix and fob clearance.
        tracks = {(c["target"]["node"], c["target"]["path"]): clip["samplers"][c["sampler"]]
                  for c in clip["channels"]}

        def write(name, key, points):
            target = tracks.get((joints[names.index(name)], key))
            if target is None:
                return
            times = gl.values(target["input"], 1).ravel().copy()
            rows = np.clip(np.rint(times * entry["fps"]).astype(int), 0, n-1)
            out = np.asarray(points, dtype="f")[rows]
            if key == "rotation":
                dots = (out[1:]*out[:-1]).sum(1)
                out[1:] *= np.cumprod(np.where(dots < 0, -1., 1.))[:, None]
            target["output"] = gl.acc(out)

        body = bpy.data.actions[entry["acts"][0]]
        if bpy.context.scene.get("Form3D.PinFromRig"):
            # Convert the revised Blender pendant axes back to the shared gesture skeleton.
            fc = body.layers[0].strips[0].channelbag(body.slots[0]).fcurves
            for name in ("Moon","Star","Cross"):
                b = rig.pose.bones[name]
                channels = [fc.find(b.path_from_id("rotation_quaternion"), index=i) for i in range(4)]
                if not all(channels):
                    continue
                axis = xyz @ b.bone.matrix_local.to_quaternion()
                previous = Matrix(rest_axes[names.index(b.parent.name)]).to_quaternion().inverted() @ axis
                after = axis.inverted() @ Matrix(rest_axes[names.index(name)]).to_quaternion()
                points = []
                for f in range(1,n+1):
                    rotation = Quaternion(tuple(c.evaluate(f) for c in channels)).normalized()
                    w,x,y,z = (previous @ rotation @ after).normalized()
                    points.append([x,y,z,w])
                write(name, "rotation", points)
        if code == "walk":
            for name, points in legs(bpy.context, rig, body, n).items():
                write(name, "rotation", points[:, 3:])
                write(name, "translation", points[:, :3])
        for name in ("Fob.0", "Fob.1", "Fob.2", "Ribbon.L", "Ribbon.R"):
            b = fx.pose.bones[name]
            rest = (b.parent.bone.matrix_local.inverted_safe() @ b.bone.matrix_local).to_quaternion()
            axes = [curves.find(b.path_from_id("rotation_euler"), index=j) for j in range(3)]
            if not any(axes):
                continue
            points = []
            for f in range(1, n+1):
                rot = Euler(tuple(c.evaluate(f) if c else 0. for c in axes), b.rotation_mode)
                w, x, y, z = rest @ rot.to_quaternion()
                points.append([x, z, -y, w])
            write(name, "rotation", points)
