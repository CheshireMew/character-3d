"""Blender worker. All pose edits are transient. Only clean writes a new project."""
from collections import Counter
from fnmatch import fnmatchcase
import json
import math
from pathlib import Path
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector
import numpy as np

D, C = bpy.data, bpy.context


def check(ok, message):
    if not ok:
        raise ValueError(message)


def fields(data, keys):
    check(isinstance(data, dict), "配置项应为 JSON 对象")
    extra = data.keys() - set(keys.split())
    check(not extra, f"未知配置项 {sorted(extra)}")


def number(v):
    return type(v) in (int, float) and math.isfinite(v)


def obj(name, kind=None):
    o = C.scene.objects.get(name) if isinstance(name, str) else None
    check(o is not None and (kind is None or o.type == kind), f"当前场景缺少 {kind or '对象'} {name}")
    return o


def patterns(values):
    check(isinstance(values, list) and values and all(isinstance(s,str) and s for s in values),
          "匹配规则需要非空名称列表，支持 * 和 ?")
    return values


def source_fields():
    weak = [x.library_weak_reference for x in D.user_map()
            if x.library_weak_reference and x.library_weak_reference.filepath]
    images = [im for im in D.images if im.packed_file and im.source == "FILE"
              and len(im.packed_files) == 1 and not im.library]
    return weak, [r for im in images for r in (im, *im.packed_files) if r.filepath]


def path_info():
    weak, embedded = source_fields()
    # Weak references to appended datablocks appear in blend_paths even when
    # packed=False. Subtract by multiplicity, never by file name alone.
    paths = Counter(p for p in bpy.utils.blend_paths(packed=False) if p)
    external = paths - Counter(w.filepath for w in weak)
    def exists(p):
        if "<UDIM>" in p or "#" in p or "<UVTILE>" in p:
            return None
        return Path(bpy.path.abspath(p)).exists()
    deps = [dict(file=bpy.path.basename(p), uses=n, exists=exists(p)) for p,n in sorted(external.items())]
    return dict(weak_records=len(weak), packed_path_fields=len(embedded),
                packed_images=sum(bool(im.packed_file) for im in D.images),
                libraries=len(D.libraries), external=deps,
                missing=[item["file"] for item in deps if item["exists"] is False],
                other_paths=sum((Counter(p for p in bpy.utils.blend_paths(packed=True) if p)
                                 - paths - Counter(x.filepath for x in embedded)).values()))


def inventory():
    counts = {k: len(getattr(D,k)) for k in ("objects","meshes","materials","armatures","actions",
                                             "node_groups","shape_keys","texts","images","sounds")}
    s = C.scene
    counts["timeline"] = [s.frame_start, s.frame_end, s.render.fps / s.render.fps_base]
    counts["packed"] = {im.name: [*im.size, [f.packed_file.size for f in im.packed_files]]
                        for im in D.images if im.packed_file}
    return counts


def drivers():
    ids = set(D.user_map())
    ids.update(x.node_tree for x in list(ids) if getattr(x, "node_tree", None))
    rows = [(x.name, d) for x in ids if getattr(x,"animation_data",None)
            for d in x.animation_data.drivers]
    return dict(total=len(rows), invalid=sorted(f"{name} / {d.data_path}[{d.array_index}]"
                 for name,d in rows if not d.is_valid or not d.driver.is_valid))


def point(v):
    check(isinstance(v,list) and len(v)==3 and all(map(number,v)), "局部坐标需要三个有限数值")
    return Vector(v)


def project(s, p):
    q = world_to_camera_view(s, s.camera, p)
    check(q.z > 0, "测量点在相机后面")
    r = s.render
    return Vector((q.x*r.resolution_x, (1-q.y)*r.resolution_y))*(r.resolution_percentage/100)


def joints(rig, bones, rest=False):
    check(isinstance(bones,list) and len(bones)==3 and len(set(bones))==3, "按髋、膝、踝给出三个不同的骨骼名")
    result = []
    for name in bones:
        b = rig.pose.bones.get(name)
        check(b is not None, f"{rig.name} 缺少骨骼 {name}")
        result.append(rig.matrix_world @ (b.bone.head_local if rest else b.head))
    return result


def segment(points, mm):
    a,b,c = points
    u,v = b-a,c-b
    check(min(u.length,v.length)>1e-9, "关节重合，无法测量")
    return dict(upper_mm=u.length*mm, lower_mm=v.length*mm, total_mm=(u.length+v.length)*mm,
                vertical_mm=(a.z-c.z)*mm, hip_ankle_mm=(a-c).length*mm,
                flex_deg=math.degrees(u.angle(v)))


def extrema(o, matrix=None):
    if o.type == "MESH":
        m = o.data
    else:
        m = o.to_mesh()
    try:
        if m is None or not len(m.vertices):
            return None
        a = np.empty((len(m.vertices),3), "f")
        m.vertices.foreach_get("co", a.ravel())
        M = np.array(o.matrix_world if matrix is None else matrix)
        a = a @ M[:3,:3].T + M[:3,3]
        return np.array([a.min(axis=0), a.max(axis=0)])
    finally:
        if o.type != "MESH":
            o.to_mesh_clear()


def legs_at(s, rig, legs, feet, deps, mm, floor):
    fields(legs,"left right")
    fields(feet,"left right")
    result = {}
    for side in ("left","right"):
        names = legs.get(side)
        pts = joints(rig, names)
        data = segment(pts, mm)
        data["rest"] = segment(joints(rig, names, True), mm)
        if s.camera and s.camera.data.type in ("ORTHO","PERSP"):
            xy = [project(s, p) for p in pts]
            data["projected_px"] = (xy[1]-xy[0]).length + (xy[2]-xy[1]).length
            data["vertical_px"] = xy[2].y-xy[0].y
        if side in feet:
            names = patterns(feet[side])
            boxes = [extrema(o.evaluated_get(deps)) for o in s.objects if o.type=="MESH"
                     and not o.hide_render and any(fnmatchcase(o.name, n) for n in names)]
            bottoms = [b[0,2] for b in boxes if b is not None]
            check(bottoms, f"{side} 没有可测的足部网格")
            data["sole_floor_mm"] = float(min(bottoms))*mm-floor
        result[side] = data
    return result


def prop_at(rig, prop, deps, mm, floor, anchor):
    fields(prop, "object hand grip tip")
    o = obj(prop.get("object")).evaluated_get(deps)
    b = rig.pose.bones.get(prop.get("hand",""))
    check(b is not None, "请指定持物手的骨骼名 hand")
    hand = rig.matrix_world @ b.matrix
    p = o.matrix_world @ point(prop.get("grip",[0,0,0]))
    t = o.matrix_world @ point(prop.get("tip"))
    check((p-t).length>1e-8, "握点和末端重合")
    anchor.setdefault("grip", hand.inverted() @ p)
    anchor.setdefault("tip", t)
    axis = (hand.inverted().to_3x3() @ (t-p)).normalized()
    anchor.setdefault("axis",axis)
    def angle(a,b):
        return math.degrees(math.atan2(a.cross(b).length,a.dot(b)))
    return dict(grip_drift_mm=(hand @ anchor["grip"] - p).length*mm,
                axis_drift_deg=angle(axis, anchor["axis"]),
                tip_drift_mm=(anchor["tip"] - t).length*mm,
                tip_floor_mm=t.z*mm-floor, tip_above_grip_mm=(t.z-p.z)*mm,
                tilt_from_down_deg=math.degrees((t-p).angle(Vector((0,0,-1)))))


def review(profile):
    fields(profile,"frames rig legs feet prop floor_mm")
    s = C.scene
    frames = profile.get("frames",[s.frame_current])
    check(isinstance(frames,list) and 1<=len(frames)<=512 and all(type(f)==int for f in frames)
          and frames==sorted(set(frames)), "frames 需要 1 到 512 个递增的整数帧号")
    floor = profile.get("floor_mm",0)
    check(number(floor), "floor_mm 需要有限数值")
    check("feet" not in profile or "legs" in profile, "feet 需要同时指定 legs")
    mm = s.unit_settings.scale_length*1000
    rows, comparison, anchor = [], {}, {}
    for f in frames:
        s.frame_set(f)
        C.view_layer.update()
        deps = C.evaluated_depsgraph_get()
        row = dict(frame=f, drivers=drivers())
        if "legs" in profile or "prop" in profile:
            rig = obj(profile.get("rig"),"ARMATURE").evaluated_get(deps)
        if "legs" in profile:
            row["legs"] = legs_at(s, rig, profile["legs"], profile.get("feet",{}), deps, mm, floor)
            a,b = row["legs"].values()
            for k in ("total_mm","upper_mm","lower_mm","vertical_mm","vertical_px","projected_px","sole_floor_mm"):
                if k in a and k in b:
                    key = "max_delta_"+k
                    comparison[key] = max(comparison.get(key,0),abs(a[k]-b[k]))
            comparison["max_delta_rest_mm"] = max(comparison.get("max_delta_rest_mm",0),
                                                    abs(a["rest"]["total_mm"]-b["rest"]["total_mm"]))
        if "prop" in profile:
            row["prop"] = prop_at(rig, profile["prop"], deps, mm, floor, anchor)
            for k in ("grip_drift_mm","axis_drift_deg","tip_drift_mm","tip_floor_mm"):
                key = "max_abs_"+k
                comparison[key] = max(comparison.get(key,0),abs(row["prop"][k]))
        rows.append(row)
    return dict(source=D.filepath, inventory=inventory(), paths=path_info(), frames=rows, comparison=comparison)


def clean(source, out):
    before = review({})
    info = before["paths"]
    check(not info["libraries"] and not info["external"] and not info["other_paths"],
          "有外链或尚未归类的路径，请先用 blend-review 核实。未改动工程。")
    check(not any(x.is_missing for x in D.user_map()), "存在缺失的数据块，未另存")
    check(all(min(width, height, *sizes)>0 for width, height, sizes in before["inventory"]["packed"].values()),
          "存在无法读取的内嵌图像，未另存")
    weak, embedded = source_fields()
    check(weak or embedded, "没有可清除的路径记录")
    counts = dict(weak_records=len(weak), packed_path_fields=len(embedded))
    for field in weak + embedded:
        old = field.filepath
        field.filepath = " " * len(old.encode("utf8"))
        field.filepath = ""
        check(not field.filepath, "无法清空来源字段")
    check(not any(bpy.utils.blend_paths(packed=True)), "仍有文件引用，未另存")
    C.preferences.filepaths.save_version = 0
    check(not Path(out).exists(), "输出文件已存在")
    bpy.ops.wm.save_as_mainfile(filepath=out, copy=True, compress=True, relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=out, load_ui=False, use_scripts=False)
    after = review({})
    if not (Path(D.filepath).samefile(out) and before["inventory"] == after["inventory"]
            and not any(x.is_missing for x in D.user_map())
            and before["frames"] == after["frames"] and not any(bpy.utils.blend_paths(packed=True))
            and not after["paths"]["weak_records"] and not after["paths"]["packed_path_fields"]):
        raise RuntimeError("另存后回读不一致，未通过核对")
    return dict(source=source, out=out, cleared=counts, verified=True, review=after)


def execute(spec):
    check(Path(D.filepath).samefile(spec["source"]), "加载文件与输入不符")
    if spec["kind"] == "blend-review":
        return review(spec["profile"])
    if spec["kind"] == "blend-clean":
        return clean(spec["source"], spec["out"])
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from blender_turn_sheet import render
    return render(spec)


if __name__ == "__main__":
    try:
        result = execute(json.load(sys.stdin))
    except ValueError as error:
        result = {"invalid": str(error)}
    print("DELIVERY " + json.dumps(result, allow_nan=False), flush=True)
