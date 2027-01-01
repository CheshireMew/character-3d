"""Real, read-only regression. python -m form3d.test_nyxie_live [recipe.json]"""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
POSES = [
    ("ef01", 226, {}),
    ("hello", 32, dict(Blink_L=1, Blink_R=.45, Brow_L=-.6, Smile=.6, Arch_R=.9, Joy_R=.25)),
    ("laugh", 31, {}),
    ("think", 40, dict(Blink_L=.48, Brow_L=-.3, Blink_R=.31, Arch_L=.67, Joy_L=.14)),
    ("compare", 51, dict(Blink_L=.33, Blink_R=.47, Smile=.3, Brow_L=-.21, Brow_R=-.34, Arch_R=.61))
]


def check(rules):
    import bpy
    import numpy as np
    from mathutils import Vector, Quaternion
    from mathutils.bvhtree import BVHTree
    sys.path[:0] = [str(HERE), str(Path(bpy.data.filepath).parent)]
    import blender_live as live
    import nyxie_motion as motion

    sc = bpy.context.scene
    objects = sc.objects
    scale = sc.unit_settings.scale_length*1000

    def mesh(name):
        return live.evaluated(objects[name]).data

    def indices(items, width):
        ids = np.empty(len(items)*width, np.int32)
        items.foreach_get("vertices", ids)
        return ids.reshape(-1, width)

    def support(name, slot):
        data = mesh(name)
        triangles = indices(data.loop_triangles, 3)
        if slot is not None:
            slots = np.empty(len(triangles), np.int32)
            data.loop_triangles.foreach_get("material_index", slots)
            triangles = triangles[slots == slot]
        return BVHTree.FromPolygons(live.positions(objects[name])*scale, triangles, all_triangles=True)

    def measure(v, faces, edges, tree, front, reach):
        pairs = tree.overlap(BVHTree.FromPolygons(v, faces, all_triangles=True))
        pts = np.vstack((v, v[edges].mean(axis=1), v[faces].mean(axis=1)))
        if front is not None:
            shift = front*reach
            d = [t-reach for p in pts if (t := tree.ray_cast(Vector(p)+shift, -front, reach*2)[3]) is not None]
        else:
            d = [(Vector(p)-h[0]).dot(h[1]) for p in pts if (h := tree.find_nearest(p, reach))[0] is not None]
        assert d, "未命中承托面"
        return dict(intersections=len(pairs), behind=sum(x < -.002 for x in d), min_mm=round(min(d), 4))

    records, initial, _ = live.install(rules)
    live.toggle(records, False)
    live.verify(rules, records, initial, "disabled_error_mm")
    live.toggle(records, True)
    results = []
    for code, frame, combo in POSES:
        motion.use(code, frame)
        if code == "compare":
            # New action created after installation. Keep the wrist and sleeve
            # dynamics, but replace an upper-arm pose in the copied action.
            rig = motion.rig
            motion.stage.slot(rig, rig.animation_data.action.copy())
            arm = rig.pose.bones[motion.S("UpperArm", "L")]
            arm.rotation_quaternion = arm.rotation_quaternion @ Quaternion((1, 0, 0), .12)
            arm.keyframe_insert(data_path="rotation_quaternion", frame=frame)
            sc.frame_set(frame)
            code = "new-arm"
        if combo:
            sc.animation_data.action = None
            for k, x in combo.items():
                sc[k] = float(x)
            sc.update_tag()
        bpy.context.view_layer.update()
        live.toggle(records, False)
        old = live.snapshot(rules)
        live.toggle(records, True)
        new = live.snapshot(rules)
        trees = {}
        for r in rules:
            key = r["against"], r.get("material")
            if key not in trees:
                trees[key] = support(*key)
            front = None
            if r["method"] == "clearance":
                matrix = live.evaluated(objects[r["against"]]).matrix_world
                front = (matrix.to_3x3() @ Vector(r["axis"])).normalized()
            name = r["part"]
            a, b = old[name]*scale, new[name]*scale
            delta = b-a
            peak = float(np.linalg.norm(delta, axis=1).max())
            assert peak <= r["limit_mm"]+.002, (code, name, peak)
            if r.get("rigid"):
                assert np.linalg.norm(delta-delta.mean(axis=0), axis=1).max() < .002
            data = mesh(name)
            args = indices(data.loop_triangles, 3), indices(data.edges, 2), trees[key], front, r["search_mm"]
            before = measure(a, *args)
            after = measure(b, *args) if peak > 0 else before
            results.append(dict(action=code, frame=frame, part=name, before=before, after=after,
                                peak_mm=round(peak, 4), at_limit=peak >= r["limit_mm"]-.002))
    return dict(poses=results, disabled_error_mm=max(r["disabled_error_mm"] for r in records))


def main():
    from .bridge import blender
    from .live_fit import rules
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE/"examples/nyxie-live-fit.json"
    job = json.loads(path.read_text(encoding="utf-8-sig"))
    report = blender(job, job["source"], Path(__file__).name, json.dumps(rules(job["follow"])).encode(), memory=True)
    print("Disabled error (mm)", report["disabled_error_mm"])
    for r in report["poses"]:
        a, b = r["before"], r["after"]
        print(r["action"], r["frame"], r["part"], "pairs", a["intersections"], b["intersections"],
              "behind", a["behind"], b["behind"], "min mm", a["min_mm"], b["min_mm"], "peak", r["peak_mm"])
    failed = [(r["action"], r["part"]) for r in report["poses"]
              if r["after"]["intersections"] or r["after"]["behind"] or r["at_limit"]]
    assert not failed, failed


if __name__ == "__main__":
    if "bpy" in sys.modules:
        print("FORM3D", json.dumps(check(json.load(sys.stdin.buffer)), allow_nan=False))
    else:
        main()
