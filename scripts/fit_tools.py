"""Local contact, attached trim and pose fitting without fixed body proportions."""
from heapq import heappop, heappush
from math import sqrt

import bpy
import numpy as np
from mathutils import Vector
from character_audit import evaluated_mesh
from skin_tools import fit_weights


def joint(origin, pole, end, upper, lower):
    """Middle joint with fixed link lengths on the side indicated by the previous pivot."""
    a,b,c = map(Vector,(origin,pole,end))
    line = c-a
    d = line.length
    if min(upper,lower)<=0 or not abs(upper-lower)<d<upper+lower:
        raise ValueError("目标不可达或链完全伸直")
    axis = line/d
    along = (upper**2-lower**2+d**2)/(2*d)
    normal = (b-a)-axis*(b-a).dot(axis)
    if normal.length<1e-7:
        raise ValueError("参考关节无法确定弯曲方向")
    return a+axis*along+normal.normalized()*sqrt(max(0.,upper**2-along**2))


def edge_distances(ob, seeds, radius, *, region=None):
    """Multi-source shortest paths along rest edges. No jumping between nearby folds."""
    if radius<=0 or not seeds:
        raise ValueError("需要源点和正半径")
    mesh = ob.data
    group = ob.vertex_groups[region].index if region else None
    pos = {v.index:ob.matrix_world@v.co for v in mesh.vertices
           if group is None or any(w.group==group and w.weight>0 for w in v.groups)}
    edges = {i:[] for i in pos}
    for e in mesh.edges:
        a,b = e.vertices
        if a in pos and b in pos:
            d = (pos[a]-pos[b]).length
            edges[a].append((b,d))
            edges[b].append((a,d))
    dist,queue = {},[]
    for i in seeds:
        if i not in pos:
            raise ValueError(f"源点 {i} 不在可用区域")
        heappush(queue,(0.,i))
    while queue:
        d,i = heappop(queue)
        if i in dist:
            continue
        dist[i] = d
        for j,length in edges[i]:
            if j not in dist and d+length<radius:
                heappush(queue,(d+length,j))
    return dist


def contact(ob, name, seeds, *, radius, shift, keys, region=None):
    """Key a local correction on the rest cage. Shift is in world-space rest units."""
    if ob.data.users>1 or not keys or keys[0][1]!=0 or keys[-1][1]!=0:
        raise ValueError("需独立网格，接触区间两端须回零")
    if any(not 0<=w<=1 for f,w in keys) or any(a[0]>=b[0] for a,b in zip(keys,keys[1:])):
        raise ValueError("接触量范围为 0 到 1，帧号须递增")
    old = ob.data.shape_keys
    if old and (not old.use_relative or name in old.key_blocks):
        raise ValueError("请使用唯一名称和相对形态键")
    distance = edge_distances(ob,seeds,radius,region=region)
    basis = old.reference_key if old else ob.shape_key_add(name="Basis",from_mix=False)
    key = ob.shape_key_add(name=name,from_mix=False)
    delta = ob.matrix_world.inverted().to_3x3()@Vector(shift)
    for i,d in distance.items():
        t = 1-d/radius
        key.data[i].co = basis.data[i].co+delta*(t*t*(3-2*t))
    for frame,w in keys:
        key.value = w
        key.keyframe_insert("value",frame=frame,group="Contact")
    return key


def live_surface(ob, support, *, name, mode, region=None, gap=0.):
    """Append a Blender-native constraint. Bind once in the intended rest pose."""
    from surface_tools import active
    if ob == support or ob.type != "MESH" or support.type != "MESH":
        raise ValueError("需要不同的部件网格和支撑网格")
    if not isinstance(name, str) or not name.strip() or ob.modifiers.get(name) is not None:
        raise ValueError("请给贴合修改器指定唯一名称")
    if mode not in {"outside", "attach"} or not np.isfinite(gap) or gap < 0 or (mode == "attach" and gap):
        raise ValueError("outside 可给非负间距，attach 保持绑定姿势的偏移")
    if region is not None:
        group = ob.vertex_groups.get(region)
        if group is None or not any(w.group == group.index and w.weight > 0
                                    for v in ob.data.vertices for w in v.groups):
            raise ValueError("贴合顶点组不存在或没有有效权重")
    # Reject a reverse link before letting Blender evaluate the new stack.
    pending, seen = [support], set()
    while pending:
        item = pending.pop()
        if item == ob:
            raise ValueError("支撑对象反向依赖当前部件")
        if item in seen:
            continue
        seen.add(item)
        if item.parent:
            pending.append(item.parent)
        pending.extend(m.target for m in item.modifiers
                       if m.type in {"SHRINKWRAP", "SURFACE_DEFORM"} and m.target)
    mod = ob.modifiers.new(name, "SHRINKWRAP" if mode == "outside" else "SURFACE_DEFORM")
    try:
        mod.target = support
        if region is not None:
            mod.vertex_group = region
        if mode == "outside":
            mod.wrap_method = "NEAREST_SURFACEPOINT"
            mod.wrap_mode = "OUTSIDE"
            mod.offset = gap
        else:
            with active(ob):
                bpy.context.view_layer.update()
                bpy.ops.object.surfacedeform_bind(modifier=mod.name)
            if not mod.is_bound:
                raise ValueError("附着绑定失败，请检查支撑面的重叠点、凹面和非流形边")
        bpy.context.view_layer.update()
        return mod
    except Exception:
        ob.modifiers.remove(mod)
        raise


def surface_gaps(ob, support, *, region=None, frames=None):
    """Sample the evaluated surfaces in world units, without baking any motion."""
    from mathutils.bvhtree import BVHTree
    if ob == support or ob.type != "MESH" or support.type != "MESH":
        raise ValueError("需要不同的部件网格和支撑网格")
    group = ob.vertex_groups[region].index if region is not None else None
    scene = bpy.context.scene
    old = scene.frame_current, scene.frame_subframe
    times = [None] if frames is None else list(frames)
    if not times or frames is not None and not all(isinstance(t, (int, float)) and np.isfinite(t) for t in times):
        raise ValueError("需要非空的有限帧号列表")
    rows = []
    try:
        for t in times:
            if t is not None:
                first = int(np.floor(t))
                scene.frame_set(first, subframe=float(t-first))
            graph = bpy.context.evaluated_depsgraph_get()
            body, part = support.evaluated_get(graph), ob.evaluated_get(graph)
            with evaluated_mesh(body, graph) as mesh:
                if not mesh.loop_triangles:
                    raise ValueError("支撑网格没有三角面")
                tree = BVHTree.FromPolygons([body.matrix_world @ v.co for v in mesh.vertices],
                                            [tuple(f.vertices) for f in mesh.loop_triangles], all_triangles=True)
            with evaluated_mesh(part, graph) as mesh:
                points = {v.index: part.matrix_world @ v.co for v in mesh.vertices
                          if group is None or any(w.group == group and w.weight > 0 for w in v.groups)}
                if not points:
                    raise ValueError("求值后的选区没有顶点")
                faces = [tuple(f.vertices) for f in mesh.loop_triangles if all(i in points for i in f.vertices)]
                edges = {tuple(sorted((f[k-1], f[k]))) for f in faces for k in range(3)}
                samples = list(points.values())
                samples.extend((points[i]+points[j])*.5 for i,j in edges)
                samples.extend((points[i]+points[j]+points[k])/3 for i,j,k in faces)
            nearest = float("inf")
            farthest = 0.
            negative = 0
            for point in samples:
                hit, normal, _, distance = tree.find_nearest(point)
                if hit is None or not np.isfinite(distance) or not normal.length_squared:
                    raise ValueError("未找到有效支撑面")
                behind = (point-hit).dot(normal) < 0
                negative += int(behind)
                nearest = min(nearest, -distance if behind else distance)
                farthest = max(farthest, distance)
            rows.append(dict(frame=scene.frame_current+scene.frame_subframe, vertices=len(points),
                             triangles=len(faces), samples=len(samples), behind=negative,
                             min_signed=nearest, max_distance=farthest))
    finally:
        if frames is not None:
            scene.frame_set(old[0], subframe=old[1])
    return rows


def sample_skin(ob, rig, bones, vertices, frames, *, limit=4):
    """Fit LBS to evaluated poses including correctives. Return candidates for review."""
    if not bones or len(set(bones))!=len(bones) or not vertices or not frames:
        raise ValueError("请指定局部骨组、顶点和姿态帧")
    if ob.find_armature()!=rig or any(not rig.data.bones[n].use_deform for n in bones):
        raise ValueError("骨架或变形骨不匹配")
    if any(i<0 or i>=len(ob.data.vertices) for i in vertices):
        raise ValueError("采样点超出范围")
    scene = bpy.context.scene
    old = scene.frame_current
    rest = [ob.data.vertices[i].co.copy() for i in vertices]
    topology = [p.vertices[:] for p in ob.data.polygons]
    predicted,observed = [],[]
    try:
        for frame in frames:
            scene.frame_set(frame)
            graph = bpy.context.evaluated_depsgraph_get()
            arm = rig.evaluated_get(graph)
            mesh = ob.evaluated_get(graph)
            with evaluated_mesh(mesh,graph) as data:
                if len(data.vertices)!=len(ob.data.vertices) or topology!=[p.vertices[:] for p in data.polygons]:
                    raise ValueError("拟合前请关闭改变拓扑的修改器")
                observed.append([mesh.matrix_world@data.vertices[i].co for i in vertices])
            world = arm.matrix_world
            rel = world.inverted()@mesh.matrix_world
            matrices = [world@arm.pose.bones[n].matrix@arm.data.bones[n].matrix_local.inverted()@rel for n in bones]
            predicted.append([[m@p for m in matrices] for p in rest])
    finally:
        scene.frame_set(old)
    x,y = np.asarray(predicted),np.asarray(observed)
    result = {}
    for j,i in enumerate(vertices):
        fit = fit_weights(x[:,j],y[:,j],limit)
        result[i] = dict(rms=fit["rms"],weights={n:w for n,w in zip(bones,fit["weights"]) if w>1e-8})
    return result
