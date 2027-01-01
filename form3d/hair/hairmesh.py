"""Optional HairMesh conversion. Inputs are the selected Form3D lock sections in mm."""
from importlib import import_module

import numpy as np

from .geometry import arc


def rails(lock, tolerance=.32):
    """Thin the entire cross-section together, so twisting and asymmetric tips survive."""
    points = lock.rings(8)[:, [4, 3, 2, 1, 0, 7, 6, 5]]
    t = arc(lock.points)
    keep = {0, len(t)-1}
    spans = [(0, len(t)-1)]
    while spans:
        i, j = spans.pop()
        if j <= i+1:
            continue
        w = ((t[i+1:j]-t[i]) / (t[j]-t[i]))[:, None, None]
        chord = points[i] + (points[j]-points[i])*w
        error = np.linalg.norm(points[i+1:j]-chord, axis=2).max(axis=1)
        k = int(error.argmax())
        if error[k] > tolerance:
            mid = i+1+k
            keep.add(mid)
            spans.extend(((i, mid), (mid, j)))
    return points[sorted(keep)]


def flow(lock, xyz):
    """Project plugin vertices onto the authored centre line, independent of mesh order."""
    tangent = np.diff(lock.points, axis=0)
    scale = np.einsum("ij,ij->i", tangent, tangent)
    w, n = lock.frames()
    t = arc(lock.points)
    result = []
    for block in np.array_split(xyz, max(1, (len(xyz)+511)//512)):
        delta = block[:, None] - lock.points[:-1]
        a = np.clip(np.einsum("ijk,jk->ij", delta, tangent)/scale, 0, 1)
        off = delta - a[..., None]*tangent
        k = np.einsum("ijk,ijk->ij", off, off).argmin(axis=1)
        row = np.arange(len(block))
        frac = a[row, k]
        def interp(table):
            return table[k]+(table[k+1]-table[k])*frac[:, None]
        dist = off[row, k]
        x = (dist*interp(w)).sum(axis=1)
        y = (dist*interp(n)).sum(axis=1)
        left, right, depth = np.maximum(interp(lock.profile[:, :3]), 1e-7).T
        u = np.arctan2(2*y/depth, x/np.where(x<0, left, right))/(2*np.pi) % 1
        result.append(np.column_stack((u, t[k]+(t[k+1]-t[k])*frac)))
    return np.vstack(result)


def enable():
    import addon_utils
    addon = next((m for m in addon_utils.modules()
                  if m.__name__.startswith("bl_ext.") and m.__name__.endswith(".hairmesh")), None)
    if addon is None:
        raise ValueError("指定的 Blender 未安装 HairMesh 扩展。请安装后重试，或选用 solid。")
    name = addon.__name__
    if not addon_utils.check(name)[1] and addon_utils.enable(name, default_set=False) is None:
        raise ValueError(f"无法在本次 Blender 进程启用 {name}")
    return name, ".".join(map(str, addon.bl_info["version"]))


def convert(locks, scene, keep_source):
    """Build the native edit scene without importing another hair scene or a temp file."""
    import bpy
    name, version = enable()
    def module(path):
        return import_module(name+"."+path)
    edit, groups, walls = map(module, ("core.edit", "core.groups", "core.walls"))
    vec = module("core.vec3").Vec3
    project = edit.new_project("Form3D.hairmesh")
    project.settings.step = .0025
    for key, lock in locks.items():
        group = groups.createGroup(project, name=key)
        def anchor(p):
            return edit.newAnchor(project, vec(float(p[0]/1000), float(p[2]/1000), float(-p[1]/1000)))
        sections = []
        for ring in rails(lock):
            if np.ptp(ring, axis=0).max() < 1.e-7:
                sections.append([anchor(ring[0])]*len(ring))
            else:
                sections.append([anchor(p) for p in ring])
        curves = []
        for j, chain in enumerate(zip(*sections)):
            curve = edit.makeCurve(project, group.id)
            curve.name = f"{key} · {j+1}"
            curve.anchors = list(chain)
            curve.round, curve.fair = .86, .015
            curves.append(curve)
        panels, _ = walls.createSurfaces(project, curves, True, exact=True)
        for panel in panels:
            panel.p.update(segs=2, bulge=.025, bfade=.12)
    module("core.scene").settle(project)
    src = module("core.hairmesh_io").project_file_text(project) if keep_source else None
    editing = bpy.data.scenes.new("Form3D · HairMesh")
    ctx = bpy.context
    ctx.window.scene = editing
    try:
        root, _ = module("blender.scene_build").build_project(ctx, project, curve_objects=False)
        root.select_set(True)
        ctx.view_layer.objects.active = root
        module("blender.live").update(ctx, root)
        for op in (bpy.ops.hairmesh.convert, bpy.ops.hairmesh.confirm_conversion):
            if "FINISHED" not in op():
                raise ValueError(f"HairMesh 转换失败 {op.idname()}")
        ctx.view_layer.update()
        current = module("blender.session").get_project(root)
        objects = module("blender.meshes").mesh_objects(root)
        output = {current.items[current.items[k].parent].name: obj for k, obj in objects.items()}
        if len(objects) != len(locks) or output.keys() != locks.keys():
            raise ValueError("HairMesh 输出与选中的发束不一致，请检查发束截面和分组")
        info = dict(module=name, version=version, curves=len(list(current.curves())),
                    locks=len(output), input="Form3D sections")
        if src is not None:
            doc = bpy.data.texts.new("Form3D.hairmesh")
            doc.use_fake_user = True
            # Compact HairMesh JSON is one long line. Text.write inserts character
            # by character, making whole-head builds quadratic in the file size.
            doc.lines[0].body = src
            info.update(edit_scene=editing.name, source_text=doc.name)
        return output, info
    finally:
        ctx.window.scene = scene


def surface(raw, lock, col, mat):
    import bpy
    from .binding import get, put, units
    from .binding import finish
    mesh = raw.data.copy()
    mesh.transform(raw.matrix_world)
    mesh.materials.clear()
    mesh.polygons.foreach_set("use_smooth", np.ones(len(mesh.polygons), bool))
    uv = flow(lock, get(mesh.vertices, "co")*units())
    put(mesh.attributes.new("HairAlong", "FLOAT", "POINT").data, "value", uv[:, 1])
    loops = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("vertex_index", loops)
    tex = uv[loops]
    # Unwrap only the loops of faces straddling the longitudinal seam.
    starts = np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_start", starts)
    u = tex[:, 0]
    span = np.maximum.reduceat(u, starts)-np.minimum.reduceat(u, starts)
    seam = np.repeat(span > .5, np.diff(np.r_[starts, len(u)]))
    u[seam & (u < .5)] += 1
    put(mesh.uv_layers.new(name="Flow").data, "uv", tex)
    return finish(bpy.data.objects.new("HairMesh "+lock.key, mesh),
                  lock.key, "hairmesh", col, mat)
