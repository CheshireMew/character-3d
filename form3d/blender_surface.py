"""Blender bridge for the repaired Fusion04 hair.

Run on HairSplit06 at rest. The original B4 material is still in the
scene, used by the older per-lock material slots. Reuse its UV islands
and the master's object coordinate system; retain all 190 local pivots.
"""

from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix


def get(data, attr, width=3, dtype="f"):
    a = np.empty(len(data) * width, dtype)
    data.foreach_get(attr, a)
    return a.reshape(-1, width)


def put(data, attr, array):
    data.foreach_set(attr, np.ascontiguousarray(array, dtype="f").ravel())


def key_data(obj):
    return [obj.data.shape_keys.key_blocks[s].data for s in ("合拢", "轻拉开")]


def reference_frame(scene, points):
    mat = next(m for m in bpy.data.materials if "M04 13" in m.name and "墨紫柔光" in m.name)
    g = mat.node_tree.nodes["Group"].node_tree
    ref = bpy.data.objects.new("原画高光 · 头部坐标", None)
    scene.collection.objects.link(ref)
    ref.matrix_world = Matrix(points["T"].tolist())
    ref.empty_display_size = 0.008
    ref.hide_select = True
    g.nodes["Texture Coordinate"].object = ref
    return mat


def crown(scene):
    ob = next(o for o in scene.objects if o.get("底衬"))
    home, spread = key_data(ob)
    for key in (home, spread):
        v = get(key, "co").astype("d")
        z = v[:, 2] * 1000.0
        # Limit the cap to the skull. Stop clear of the temple and cheek.
        z = np.where(z < 44, 44.0 - (44.0 - z) / (1.0 + (44.0 - z) / 82.0), z)
        v[:, 2] = 0.001 * z
        v[:, :2] *= 0.988
        put(key, "co", v)
        if key == home:
            put(ob.data.vertices, "co", v)
    ob.data.update()


def transfer_uv(old, tri, b, face, fade, mesh, name):
    layer = mesh.uv_layers[name]
    sample = np.einsum("ijk,ij->ik", old[face], b)
    uv = sample[tri]
    # Never interpolate from one atlas island to the next. The best
    # reference triangle gives the chart at a split UV seam.
    discontinuous = (np.ptp(uv, axis=1) > 0.030).any(1)
    hidden = fade[tri].max(1) < 0.02
    if discontinuous.any() or hidden.any():
        previous = get(layer.data, "uv", 2).reshape(-1, 3, 2)
        same = (np.ptp(previous, axis=1) < 0.030).all(1)
        take = discontinuous | hidden
        uv[take] = previous[take]
        bad = take & ~same
        if bad.any():
            pick = tri[bad, np.argmax(fade[tri[bad]], axis=1)]
            uv[bad] = old[face[pick]]
    put(layer.data, "uv", uv)


def restore(folder, scene):
    scene.frame_set(1)
    data = np.load(folder / "point.npz")
    pts = {k: data[k] for k in data.files}
    mask = np.load(folder.parent / "nyxie-fusion04-locks" / "hair.npz")["f0"]
    look = np.load(folder.parent / "nyxie-fusion04-solid" / "lookdata.npz")
    uv = {k: look[k] for k in ("UVMap", "UV_Paint")}
    mat = reference_frame(scene, pts)
    crown(scene)
    obs = {o["分区编号"]: o for o in scene.objects if "分区编号" in o}
    assert set(obs) == set(range(1, 191))
    for k, o in sorted(obs.items()):
        m = o.data
        v = np.load(folder / f"s{k:03d}.npy")
        src = np.load(folder / f"look{k:03d}.npz")
        home, spread = key_data(o)
        delta = get(spread, "co").astype("d") - get(home, "co")
        inv = np.asarray(o.matrix_world.inverted())
        xyz = (v + [0, 0, 1550]) * 0.001 @ inv[:3, :3].T + inv[:3, 3]
        apart = xyz + delta
        # For near-coplanar patches keep the validated, object-local float keys.
        stable = folder / f"stable{k}.npy"
        if stable.exists():
            xyz, apart = np.load(stable)
        put(m.vertices, "co", xyz)
        put(home, "co", xyz)
        put(spread, "co", apart)
        m.materials[0] = mat
        f = get(m.loop_triangles, "vertices", 3, "i")
        face, b, fade = src["near"], src["weight"], src["fade"]
        ids = mask[face]
        for name, source in pts.items():
            attr = m.attributes.get(name)
            if attr is None:
                continue
            dim = source.shape[1]
            key = {1: "value", 3: "vector", 4: "color"}[dim]
            a = np.einsum("ijk,ij->ik", source[ids], b)
            prior = get(attr.data, key, dim)
            amount = np.minimum(1.0, fade * 2.3)[:, None]
            put(attr.data, key, amount * a + (1.0 - amount) * prior)
        for name, atlas in uv.items():
            transfer_uv(atlas, f, b, face, fade, m, name)
        m.uv_layers["UVMap"].active_render = True
        m.update()
        m.normals_split_custom_set_from_vertices(src["normal"].tolist())
        m.update()
        x, y, z = (v[f] - v.mean(0)).transpose(1, 0, 2)
        o["体积 mm³"] = round(float(np.sum(x * np.cross(y, z)) / 6.0), 3)
        o["建模"] = "逐束贴合原表面 · 内侧补厚"
        if k % 50 == 0:
            print("surfaces", k, flush=True)
    scene.name = "夜希 · 原表面校正"
    scene["材质"] = "共用拆分前的头部坐标、B4 原材质、法线贴图与外侧法线。"
    scene["查看"] = "第 1 帧合拢，第 31 帧轻拉开。选择发束后按小键盘 / 单独查看。"
    scene.render.filepath = "//Nyxie-HairSplit07-"
    scene.frame_set(1)
    bpy.context.view_layer.update()
    return obs


if __name__ == "__main__":
    import sys

    # blender -b Nyxie-Fusion04-HairSplit06.blend -P form3d/blender_surface.py -- JOB OUTPUT.blend
    folder, dest = (Path(s).resolve() for s in sys.argv[sys.argv.index("--") + 1 :])
    if Path(bpy.data.filepath).name != "Nyxie-Fusion04-HairSplit06.blend":
        raise ValueError("Expected Nyxie-Fusion04-HairSplit06.blend at rest")
    if dest.exists() or dest.suffix.lower() != ".blend":
        raise ValueError("Specify a new .blend file")
    restore(folder, bpy.context.scene)
    bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=True, compress=True)
