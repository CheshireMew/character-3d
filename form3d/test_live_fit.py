"""python -m form3d.test_live_fit rig.blend new.blend (rig from blender_fixture.py)."""
import sys
from pathlib import Path


def check_reopened():
    import bpy
    import numpy as np
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from blender_live import positions

    scene = bpy.context.scene
    support, trim, cuff, shell = [scene.objects[n] for n in ("Support", "Trim", "Cuff", "Unsupported")]
    ref = positions(cuff)
    scene.frame_set(6)
    assert np.allclose(positions(cuff), ref + [0, -.004, 0], atol=2e-6, rtol=0)
    assert np.isclose(positions(trim)[:, 1].max(), .006, atol=2e-6)
    # Create an action and a shape *after* reopening the saved file. They
    # cannot have contributed to the bind or to any precomputed samples.
    support.animation_data.action = None
    support.location.y = .107
    support.keyframe_insert("location", frame=81)
    support.location.y = .103
    support.keyframe_insert("location", frame=83)
    support.shape_key_add(name="Basis")
    wrinkle = support.shape_key_add(name="New contact")
    for v in wrinkle.data:
        v.co.z += .002
    wrinkle.value = .75
    trim.scale.y = 1.2
    scene.frame_set(82)
    # New surface Y = .105 - .0015. A second layer of skinning would
    # incorrectly add the sleeve's own animated bend to this translation.
    assert np.allclose(positions(cuff), ref + [0, -.0065, 0], atol=2e-6, rtol=0)
    assert np.isclose(positions(trim)[:, 1].max(), .0035, atol=2e-6)
    assert np.isclose(positions(shell)[:, 1].max(), .0035, atol=2e-6)
    layer = trim.modifiers[-1]
    strength = layer.node_group.interface.items_tree["Strength"].identifier
    getattr(layer.properties.inputs, strength).value = .5
    trim.update_tag()
    bpy.context.view_layer.update()
    assert np.isclose(positions(trim)[:, 1].max(), .00925, atol=2e-6)
    trim.modifiers[-1].show_viewport = False
    bpy.context.view_layer.update()
    assert np.isclose(positions(trim)[:, 1].max(), .015, atol=2e-6)
    assert trim.data.shape_keys is None and list(cuff.data.shape_keys.key_blocks.keys()) == ["Basis", "Bend"]
    support.rotation_euler.z = .05
    bpy.context.view_layer.update()
    c, s = np.cos(.05), np.sin(.05)
    # The new shape's local normal displacement also rotates with the plane.
    rotated = (ref-[0,.1115,.25]) @ np.array([[c,s,0],[-s,c,0],[0,0,1]]) + [0,.105,.25]
    assert np.allclose(positions(cuff), rotated, atol=2e-6, rtol=0)
    support.modifiers.new("Different topology", "SUBSURF")
    bpy.context.view_layer.update()
    guarded = positions(cuff)
    cuff.modifiers[-1].show_viewport = False
    bpy.context.view_layer.update()
    assert np.allclose(guarded, positions(cuff), atol=2e-6, rtol=0)
    print("Form3D live fit: action, shape, scale, rotation, strength, disable and topology guard passed")


def check_job(source, dest):
    import subprocess
    from .bridge import blender_path
    from .session import Session
    follow = [dict(part="Cuff", against="Support", method="attach", max_bind_mm=200, limit_mm=20),
              dict(part="Trim", against="Support", view="top", gap_mm=100, limit_mm=15, search_mm=120),
              dict(part="Unsupported", against="Support", method="normal", gap_mm=100, limit_mm=10, search_mm=120)]
    request = dict(op="live_fit", source=source, out=dest, follow=follow)
    with Session() as s:
        for bad in [follow*2, [dict(follow[0], against="Cuff")], [dict(follow[1], gap_mm=-1)],
                    [dict(follow[0], against="Trim"), dict(follow[1], against="Cuff")]]:
            assert s.call(dict(request, follow=bad))["error"]["code"] == "invalid"
        result = s.execute(request)
        assert result["reopened"] and result["objects"][0]["bound"] == 86
        assert all(r["disabled_error_mm"] < .002 for r in result["objects"])
        assert s.call(request)["error"]["code"] == "exists"
    subprocess.run([blender_path({}), "-b", "--factory-startup", "--disable-autoexec", dest,
                    "--python-exit-code", "1", "--python", str(Path(__file__).resolve())], check=True)


if __name__ == "__main__":
    if "bpy" in sys.modules:
        check_reopened()
    else:
        check_job(*sys.argv[1:])
