"""Install and verify native, non-destructive live fit modifiers in a .blend."""
import json
from pathlib import Path
import sys

import bpy
from mathutils.bvhtree import BVHTree
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_bind import require, source_info
from blender_live_nodes import Graph

PREFIX = "Form3D Live"
TOLERANCE_MM = .002


def evaluated(ob):
    return ob.evaluated_get(bpy.context.evaluated_depsgraph_get())


def positions(ob):
    obj = evaluated(ob)
    matrix = np.array(obj.matrix_world)
    xyz = np.empty(3*len(obj.data.vertices), dtype=np.float32)
    obj.data.vertices.foreach_get("co", xyz)
    return xyz.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]


def attribute(mesh, name, values, kind="FLOAT_VECTOR"):
    key = "f3d.bind." + name
    require(key not in mesh.attributes, "绑定属性已存在 " + key)
    attr = mesh.attributes.new(key, kind, "POINT")
    attr.data.foreach_set("vector" if kind == "FLOAT_VECTOR" else "value", values.ravel())


def bind(ob, target, r, units):
    """Latch rest triangles on the evaluated support. Preserve the source mesh and its keys."""
    mesh = ob.data
    count = len(mesh.vertices)
    require(mesh.users == 1 and not mesh.library, "附着部件需要独立的本地网格")
    # A point stamp proves the upstream stack still maps the requested vertex IDs.
    stamp = np.arange(count, dtype=np.int32)
    attribute(mesh, "id", stamp, "INT")
    mesh.update()
    incoming = evaluated(ob).data
    check = incoming.attributes.get("f3d.bind.id")
    require(check and len(check.data) == count, "上游修改器未保留源顶点")
    ids = np.empty_like(stamp)
    check.data.foreach_get("value", ids)
    require(np.array_equal(ids, stamp), "附着部件顶点顺序已变化")
    selected = np.asarray(r.get("vertices", stamp), dtype=np.int64)
    require(selected.min() >= 0 and selected.max() < count, "附着顶点编号超出范围")
    if "group" in r:
        group = ob.vertex_groups[r["group"]].index
        selected = [i for i in selected if any(g.group == group and g.weight > 0 for g in mesh.vertices[i].groups)]
        require(len(selected), "附着范围内没有非零顶点权重")
    support = evaluated(target).data
    counts = len(support.vertices), len(support.loops)
    require(max(counts) < 2**24, "附着面索引超出向量属性的精确范围")
    tris = [t for t in support.loop_triangles if "material" not in r or t.material_index == r["material"]]
    vertices = positions(target)
    tree = BVHTree.FromPolygons(vertices, [tuple(t.vertices) for t in tris], all_triangles=True)
    active = np.zeros(count, dtype=np.bool_)
    attrs = {key: np.zeros((count, 3), np.float32) for key in ("points", "corners", "weights", "offset")}
    src = positions(ob)
    peak = 0.
    for i in selected:
        q, _, j, distance = tree.find_nearest(src[i])
        require(j is not None and distance*units <= r["max_bind_mm"],
                f"{ob.name} 顶点 {i} 超过允许的附着距离")
        t = tris[j]
        a, b, c = vertices[list(t.vertices)]
        u, v = b-a, c-a
        normal = np.cross(u, v)
        area = np.linalg.norm(normal)
        require(area > 1.e-18, "附着三角形退化")
        normal /= area
        tangent = u / np.linalg.norm(u)
        q = np.asarray(q)
        wb = np.dot(np.cross(q-a, v), normal)/area
        wc = np.dot(np.cross(u, q-a), normal)/area
        attrs["points"][i] = t.vertices
        attrs["corners"][i] = t.loops
        attrs["weights"][i] = 1.-wb-wc, wb, wc
        attrs["offset"][i] = np.array([tangent, np.cross(normal, tangent), normal]) @ (src[i]-q)
        active[i] = True
        peak = max(peak, distance*units)
    for key, values in attrs.items():
        attribute(mesh, key, values)
    attribute(mesh, "active", active, "BOOLEAN")
    mesh.update()
    return counts, dict(bound=len(selected), farthest_mm=peak)


def validate(r):
    obj, target = (bpy.context.view_layer.objects.get(r[k]) for k in ("part", "against"))
    for ob, key in [(obj, "part"), (target, "against")]:
        require(ob and ob.type == "MESH" and ob.mode == "OBJECT", "需要当前视图层中的网格 " + r[key])
        require(abs(evaluated(ob).matrix_world.determinant()) > 0, "物体变换不可逆 " + ob.name)
    require(not obj.library and not obj.override_library and not obj.is_instancer, "需要本地可编辑部件 " + obj.name)
    require(not any(m.type == "NODES" and m.node_group and m.node_group.get("form3d_live")
                    for m in obj.modifiers), "已安装实时规则，请从未添加该层的版本重新配置 " + obj.name)
    if "group" in r:
        require(r["group"] in obj.vertex_groups, "缺少顶点组 " + r["group"])
    if "anchor" in r:
        require(r["anchor"] in bpy.context.view_layer.objects, "缺少朝向锚点 " + r["anchor"])
    support = evaluated(target).data
    require(len(support.polygons) > 0, "承托面为空 " + target.name)
    if "material" in r:
        indices = np.empty(len(support.polygons), np.int32)
        support.polygons.foreach_get("material_index", indices)
        require(np.any(indices == r["material"]), "承托面上没有指定材质槽 " + target.name)
    return obj, target


def snapshot(rules):
    return {r["part"]: positions(bpy.context.scene.objects[r["part"]]) for r in rules}


def toggle(records, enabled):
    for row in records:
        mod = bpy.context.scene.objects[row["part"]].modifiers[row["modifier"]]
        mod.show_viewport = mod.show_render = enabled
    bpy.context.view_layer.update()


def difference(a, b, units):
    require(a.shape == b.shape and len(a), "求值网格为空或顶点数已变化")
    dist = np.linalg.norm(a-b, axis=1)*units
    require(np.isfinite(dist).all(), "贴合出现非有限坐标")
    return dist


def install(rules):
    units = 1000.*bpy.context.scene.unit_settings.scale_length
    before = snapshot(rules)
    records = []
    for r in rules:
        ob, target = validate(r)
        counts, binding = None, {}
        if r["method"] == "attach":
            counts, binding = bind(ob, target, r, units)
        name = PREFIX + " · " + r["method"]
        tree = Graph(name, r["strength"]).build(r, target, units, counts)
        tree["form3d_live"] = json.dumps(r, ensure_ascii=False)
        mod = ob.modifiers.new(name, "NODES")
        mod.node_group = tree
        records.append(dict(part=ob.name, against=target.name, method=r["method"],
                            modifier=mod.name, **binding))
    bpy.context.view_layer.update()
    after = snapshot(rules)
    for row, r in zip(records, rules):
        key = row["part"]
        dist = difference(after[key], before[key], units)
        limit = r["limit_mm"]*r["strength"]
        require(dist.max() <= limit+TOLERANCE_MM, "实时位移超限 " + key)
        if r["method"] == "attach":
            require(dist.max() <= TOLERANCE_MM, "附着初始位置偏移 " + key)
        row.update(vertices=len(dist), moved=int((dist > TOLERANCE_MM).sum()),
                   peak_mm=float(dist.max()), at_limit=int((dist >= limit-min(limit*.01, TOLERANCE_MM)).sum()))
    return records, before, after


def verify(rules, records, expected, field):
    actual = snapshot(rules)
    for row in records:
        key = row["part"]
        error = difference(actual[key], expected[key], 1000.*bpy.context.scene.unit_settings.scale_length)
        require(error.max() <= TOLERANCE_MM, "实时层回读不一致 " + key)
        row[field] = float(error.max())


def run(rules, out):
    original = source_info()
    records, before, after = install(rules)
    if out:
        require(not out.exists() and source_info() == original, "输出重名或母版已变化")
        done = bpy.ops.wm.save_as_mainfile(filepath=str(out), copy=True, relative_remap=True,
                                          check_existing=True, compress=True)
        require("FINISHED" in done, "另存失败")
        bpy.ops.wm.open_mainfile(filepath=str(out), load_ui=False, use_scripts=False)
        verify(rules, records, after, "reopened_error_mm")
    toggle(records, False)
    verify(rules, records, before, "disabled_error_mm")
    toggle(records, True)
    verify(rules, records, after, "enabled_error_mm")
    return dict(mode="geometry_nodes", path=str(out) if out else None, reopened=bool(out),
                frame=bpy.context.scene.frame_current, objects=records)


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:]
    print("FORM3D", json.dumps(run(json.load(sys.stdin.buffer), Path(args[0]) if args else None),
                               allow_nan=False))
