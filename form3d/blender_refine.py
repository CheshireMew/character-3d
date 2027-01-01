"""Non-destructive, layered local modelling in an authored Blender file."""
import json
import math
from pathlib import Path
import sys

import bpy
import bmesh
import numpy as np
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))

from form3d.refine_field import check, fields, number, vector, validate, deform, guard, stabilize
from form3d.blender_shape import save_copy, render


def array(rows, prop="co", n=3, dtype="f"):
    a = np.empty((len(rows),n),dtype)
    rows.foreach_get(prop,a.ravel())
    return a


def weights(obj, name):
    group = obj.vertex_groups.get(name)
    check(group is not None,"没有顶点组 "+name)
    return np.array([next((g.weight for g in v.groups if g.group==group.index),0.)
                     for v in obj.data.vertices])


def coords(obj, unit):
    d = obj.data
    mat = np.asarray(obj.matrix_world,dtype=float)[:3]*unit
    keys = d.shape_keys
    basis = array(keys.reference_key.data if keys else d.vertices)
    mix = basis.astype(float)
    if keys:
        check(keys.use_relative,"需要相对形态键")
        for key in keys.key_blocks:
            if key != keys.reference_key and not key.mute and key.value:
                diff = array(key.data)-array(key.relative_key.data)
                if key.vertex_group:
                    diff *= weights(obj,key.vertex_group)[:,None]
                mix += diff*key.value
    return mix@mat[:,:3].T+mat[:,3], basis, mat


def indices(ids, total):
    check(isinstance(ids,list) and ids and all(type(i) is int and 0<=i<total for i in ids),
          f"编号应在 0 到 {total-1} 之间")
    return set(ids)


def island(start,boundary=False):
    visited = {start}
    stack = [start]
    while stack:
        v = stack.pop()
        for e in v.link_edges:
            if boundary and not e.is_boundary:
                continue
            other = e.other_vert(v)
            if other not in visited:
                stack.append(other)
                visited.add(other)
    return {v.index for v in visited}


def select(obj, bm, p, spec):
    fields(spec,"vertices edges faces islands rims near_mm materials group features angle_deg box_mm")
    mask = np.ones(len(p),dtype=bool)
    edges,faces = None,None

    def restrict(items):
        nonlocal mask
        chosen = np.zeros(len(p),dtype=bool)
        chosen[list(items)] = True
        mask &= chosen

    if "vertices" in spec:
        restrict(indices(spec["vertices"],len(p)))
    if "box_mm" in spec:
        lo,hi = map(vector,spec["box_mm"])
        check(np.all(lo<=hi),"选框范围反向")
        mask &= ((lo<=p)&(p<=hi)).all(axis=1)
    if "group" in spec:
        mask &= weights(obj,spec["group"])>0
    if "islands" in spec:
        merged = set()
        for i in indices(spec["islands"],len(p)):
            if i not in merged:
                merged.update(island(bm.verts[i]))
        restrict(merged)
    if "near_mm" in spec:
        merged = set()
        for pt in spec["near_mm"]:
            seed = np.argmin(np.sum((p-vector(pt))**2,axis=1))
            merged.update(island(bm.verts[int(seed)]))
        restrict(merged)
    if "faces" in spec:
        faces = {bm.faces[i] for i in indices(spec["faces"],len(bm.faces))}
    if "materials" in spec:
        slots = indices(spec["materials"],len(obj.material_slots))
        keep = {f for f in bm.faces if f.material_index in slots}
        faces = keep if faces is None else faces & keep
    if faces is not None:
        restrict({v.index for f in faces for v in f.verts})
        edges = {e for f in faces for e in f.edges}
    if "edges" in spec:
        keep = {bm.edges[i] for i in indices(spec["edges"],len(bm.edges))}
        edges = keep if edges is None else edges & keep
    if "rims" in spec:
        rim = set()
        for i in indices(spec["rims"],len(p)):
            check(bm.verts[i].is_boundary,"请指定开口边上的顶点")
            rim.update(island(bm.verts[i],True))
        keep = {e for i in rim for e in bm.verts[i].link_edges if e.is_boundary}
        edges = keep if edges is None else edges & keep
    if "features" in spec:
        flags = set(spec["features"])
        check(flags and flags <= {"boundary","sharp","seam","material","crease"},"未知结构特征")
        angle = math.radians(number(spec.get("angle_deg",45)))
        crease = bm.edges.layers.float.get("crease_edge")
        def match(e):
            return (("boundary" in flags and e.is_boundary) or ("seam" in flags and e.seam)
                    or ("sharp" in flags and (not e.smooth or e.calc_face_angle(0.)>=angle))
                    or ("material" in flags and len({f.material_index for f in e.link_faces})>1)
                    or ("crease" in flags and crease and e[crease]>0))
        edges = {e for e in (edges if edges is not None else bm.edges) if match(e)}
    if edges is not None:
        restrict({v.index for e in edges for v in e.verts})
    return mask,edges,faces


def region(obj, bm, v, layer):
    points = v
    if "mirror_x_mm" in layer:
        plane = number(layer["mirror_x_mm"])
        points = v.copy()
        points[:,0] = plane + abs(v[:,0]-plane)
    mask,edges,faces = select(obj,bm,points,layer.get("select",{}))
    if "protect" in layer:
        mask &= ~select(obj,bm,points,layer["protect"])[0]
    return mask,edges,faces


def elements(bm, selected):
    mask,edges,faces = selected
    def inside(items):
        return [e for e in items if all(mask[v.index] for v in e.verts)]
    return (inside(bm.edges if edges is None else sorted(edges,key=lambda e:e.index)),
            inside(bm.faces if faces is None else sorted(faces,key=lambda f:f.index)))


def roll(bm,edges,layer):
    """Sweep a circular return along an open rim, continuing the source UVs."""
    r = number(layer["radius_mm"])
    arc = math.radians(number(layer.get("angle_deg",180)))
    steps = layer.get("segments",5)
    check(0<abs(arc)<=math.pi*1.5 and 0<r and type(steps) is int and 2<=steps<=32,
          "卷边半径、角度或段数不正确")
    directions = {}
    for e in edges:
        check(e.is_boundary,"仅可沿开放边卷边")
        loop = e.link_loops[0]
        tangent = (loop.link_loop_next.vert.co-loop.vert.co).normalized()
        outward = tangent.cross(loop.face.normal)
        for v in e.verts:
            directions.setdefault(v,[]).append(outward)
    frame = {}
    for v,values in directions.items():
        normal = v.normal.normalized()
        direction = sum(values,Vector((0,0,0)))
        direction -= normal*normal.dot(direction)
        check(len(values)<=2 and direction.length>.001,"边界存在分叉或折返")
        frame[v] = (v.co.copy(),direction.normalized()*r,normal*math.copysign(r,arc))
    for step in range(1,steps+1):
        t = abs(arc)*step/steps
        result = bmesh.ops.extrude_edge_only(bm,edges=edges)["geom"]
        new = {e for e in result if isinstance(e,bmesh.types.BMVert)}
        edges = [e for e in result if isinstance(e,bmesh.types.BMEdge) and all(v in new for v in e.verts)]
        following = {}
        for v in new:
            parent = next(e.other_vert(v) for e in v.link_edges if e.other_vert(v) in frame)
            origin,out,normal = following[v] = frame[parent]
            v.co = origin + out*math.sin(t) + normal*(1-math.cos(t))
        for face in (e for e in result if isinstance(e,bmesh.types.BMFace)):
            base = next(e for e in face.edges if all(v in frame for v in e.verts))
            source = next(f for f in base.link_faces if f!=face)
            face.smooth = True
            face.material_index = source.material_index
            for loop in face.loops:
                parent = loop.vert if loop.vert in frame else next(
                    e.other_vert(loop.vert) for e in loop.vert.link_edges if e.other_vert(loop.vert) in frame)
                ref = next(x for x in source.loops if x.vert==parent)
                for uv in bm.loops.layers.uv.values():
                    loop[uv].uv = ref[uv].uv
        check(edges and len(following)==len(frame),"卷边中断")
        frame = following


def topology(obj, bm, selection, mat, layer):
    edges,faces = elements(bm,selection)
    check(edges,"选区没有完整边")
    op = layer["op"]
    if op=="assign":
        slot = layer["slot"]
        indices([slot],len(obj.material_slots))
        check(faces,"选区没有完整面")
        for face in faces:
            obj.data.polygons[face.index].material_index = slot
        obj.data.update()
        return dict(slot=slot,faces=len(faces))
    check(not obj.data.shape_keys,"带形态键的网格不能直接改拓扑，请先编辑无键网格")
    before = (len(bm.verts),len(bm.edges),len(bm.faces))
    # Operate in world millimetres even on a non-uniformly scaled object.
    from mathutils import Matrix
    transform = Matrix(mat[:,:3])
    original = [v.co.copy() for v in bm.verts]
    bmesh.ops.transform(bm,matrix=transform.to_4x4(),verts=list(bm.verts))
    untouched = [(v,v.co.copy(),base) for v,base in zip(bm.verts,original)]
    bm.normal_update()
    ops = bmesh.ops
    if op == "extrude":
        mode = layer.get("element","faces")
        shift = vector(layer["delta_mm"])
        check(np.linalg.norm(shift)>1e-7,"挤出量为零")
        if mode == "faces":
            check(faces,"选区没有完整面")
            region_edges = {e for f in faces for e in f.edges}
            check(set(edges)>=region_edges,"挤出面需要完整边界")
            result = ops.extrude_face_region(bm,geom=faces+list(region_edges),use_keep_orig=False)
        else:
            check(mode=="edges" and all(e.is_boundary or e.is_wire for e in edges),"仅可挤出开放边")
            result = ops.extrude_edge_only(bm,edges=edges)
        ops.translate(bm,verts=[e for e in result["geom"] if isinstance(e,bmesh.types.BMVert)],
                      vec=Vector(shift))
    elif op == "roll":
        roll(bm,edges,layer)
    elif op == "bridge":
        check(all(e.is_boundary or e.is_wire for e in edges),"桥接需要开口边")
        ops.bridge_loops(bm,edges=edges,twist_offset=layer.get("twist",0))
    elif op == "cut":
        normal = Vector(vector(layer["normal"]))
        check(normal.length>0 and faces,"请指定切割平面和面区域")
        geo = faces + list({e for f in faces for e in f.edges}) + list({v for f in faces for v in f.verts})
        ops.bisect_plane(bm,geom=geo,dist=1e-5,plane_co=Vector(vector(layer["point_mm"])-mat[:,3]),
                         plane_no=normal.normalized())
    elif op == "bevel":
        width,segments = number(layer["width_mm"]),layer.get("segments",2)
        check(width>0 and type(segments) is int and 1<=segments<=32,"倒角宽度或段数不正确")
        ops.bevel(bm,geom=edges+list({v for e in edges for v in e.verts}),offset=width,
                  segments=segments,profile=number(layer.get("profile",.5)),affect="EDGES",
                  clamp_overlap=True,loop_slide=True)
    elif op == "subdivide":
        cuts = layer.get("cuts",1)
        check(type(cuts) is int and 1<=cuts<=20,"切分次数为 1 至 20")
        ops.subdivide_edges(bm,edges=edges,cuts=cuts,use_grid_fill=True)
    elif op == "rewire":
        mode = layer.get("mode","beautify")
        selected_faces = set(faces)
        # An explicitly selected diagonal has only two selected endpoints.
        # Only this case may reference faces outside a face selection.
        direct = mode=="flip" and "edges" in layer["select"] and "faces" not in layer["select"]
        safe = [e for e in edges if e.is_manifold and e.smooth and not e.seam
                and len({f.material_index for f in e.link_faces})==1
                and (direct or all(f in selected_faces for f in e.link_faces))]
        if mode == "flip":
            check(len(edges)==len(safe),"翻边会跨越结构边")
            check(ops.rotate_edges(bm,edges=safe)["edges"],"无法翻转所选边")
        elif mode == "quads":
            check(faces,"合并三角形需要面选区")
            merged = ops.join_triangles(bm,faces=faces,cmp_seam=True,cmp_sharp=True,cmp_uvs=True,cmp_materials=True,
                                        angle_face_threshold=.7,angle_shape_threshold=.7)
            check(merged["faces"],"没有可以合并的三角形")
        else:
            check(mode=="beautify" and faces and safe,"需要含可调整对角线的面选区")
            check(ops.beautify_fill(bm,faces=faces,edges=safe)["geom"],"无须调整三角线")
    after = (len(bm.verts),len(bm.edges),len(bm.faces))
    check(before!=after or op=="rewire","操作未改变拓扑")
    restore = [(v,base) for v,co,base in untouched if v.is_valid and v.co==co]
    bmesh.ops.transform(bm,matrix=transform.inverted().to_4x4(),verts=list(bm.verts))
    for v,base in restore:
        v.co = base
    bm.normal_update()
    bm.to_mesh(obj.data)
    obj.data.update()
    return dict(before=before,after=after)


def shaped(obj, v, basis, mat, mask, layer):
    data = obj.data
    edges = array(data.edges,"vertices",2,"i")
    tri = array(data.loop_triangles,"vertices",3,"i")
    corrected = 0
    if layer["op"] == "profile":
        from form3d.shape_field import Profile
        opts = {k:layer[k] for k in ("axis","right","sections","ribs","mirror_x_mm","fade_mm","radius_mm") if k in layer}
        delta = Profile(dict(opts,limit_mm=layer.get("limit_mm",1e6))).transform(v)
        delta *= number(layer.get("strength",1))
        delta[~mask] = 0.
        corrected = stabilize(v,tri,delta,mask)
    elif layer["op"] == "slide":
        pairs = layer["pairs"]
        a,b = np.array(pairs).T
        for ids in (a,b):
            indices(ids.tolist(),len(v))
        factor = number(layer["factor"])*number(layer.get("strength",1))
        check(0<factor<1 and len(set(a))==len(a) and mask[a].all(),"滑移比例或起点无效")
        needed = {tuple(sorted(e)) for e in pairs}
        check(not needed.difference(map(tuple,np.sort(edges,axis=1))),"滑移终点必须相邻")
        delta = np.zeros_like(v)
        delta[a] = (v[b]-v[a])*factor
    else:
        fade = None
        if "feather_mm" in layer and not mask.all():
            from mathutils.kdtree import KDTree
            distance = number(layer["feather_mm"])
            check(distance>0,"渐变距离需要正数")
            tree = KDTree(int((~mask).sum()))
            for i in np.flatnonzero(~mask):
                tree.insert(v[i],int(i))
            tree.balance()
            fade = np.array([tree.find(x)[2] for x in v])/distance
        delta = deform(v,edges,mask,layer,fade)
        corrected = stabilize(v,tri,delta,mask)
    stats = guard(v,tri,delta,layer.get("limit_mm"))
    name = "Form3D."+layer["id"]
    if not data.shape_keys:
        obj.shape_key_add(name="Basis",from_mix=False)
    check(name not in data.shape_keys.key_blocks,"重复形态键 "+name)
    values = basis.copy()
    values += delta@np.linalg.inv(mat[:,:3].T)
    key = obj.shape_key_add(name=name,from_mix=False)
    key.data.foreach_set("co",values.ravel())
    key.value = 1.
    data.update()
    return dict(stats,key=key.name,stabilized=corrected)

def shade(obj, layer, faces=None, v=None):
    # Keep the source material shared by other objects intact.
    changed = []
    if "absorption" in layer:
        from form3d.refine_field import brush_mask
        ink = vector(layer["absorption"]["color"])
        check(np.all((ink>=0)&(ink<=1)),"透光乘数应在 0 到 1 之间")
        density = brush_mask(v,layer)
        check(density.max()>1.e-6,"透光笔触未覆盖网格")
        attr = obj.data.attributes.new("Form3D."+layer["id"],"FLOAT","POINT")
        attr.data.foreach_set("value",density)
    for i in sorted(indices(layer["slots"],len(obj.material_slots))):
        slot = obj.material_slots[i]
        check(slot.material and slot.material.node_tree,"需要节点材质")
        if faces is not None:
            # Keep slot indices stable on the edited faces for later layers.
            check(any(f.material_index==i for f in faces),f"选区没有使用材质槽 {i}")
            keep = {f.index for f in faces}
            other = [f for f in obj.data.polygons if f.material_index==i and f.index not in keep]
            if other:
                n = len(obj.material_slots)
                obj.data.materials.append(slot.material)
                for poly in other:
                    poly.material_index = n
                slot = obj.material_slots[i]
        if slot.material.users>1:
            slot.material = slot.material.copy()
        tree = slot.material.node_tree
        targets = [n for n in tree.nodes if (n.name == layer["node"] if "node" in layer
                                             else n.type=="BSDF_PRINCIPLED")]
        check(targets and ("multiply" in layer or "add" in layer or "color" in layer),"没有对应节点或调整参数")
        for target in targets:
            if layer["op"]=="sheer":
                alpha = target.inputs.get("Alpha")
                check(alpha is not None and target.type=="BSDF_PRINCIPLED","透射色需要原理化 BSDF")
                rgb = vector(layer["color"])
                check(np.all((rgb>=0)&(rgb<=1)),"透射颜色应在 0 到 1 之间")
                transparent = tree.nodes.new("ShaderNodeBsdfTransparent")
                transparent.inputs[0].default_value = (*rgb,1.)
                if "edge_color" in layer:
                    rim = vector(layer["edge_color"])
                    check(np.all((rim>=0)&(rim<=1)),"斜视透射颜色应在 0 到 1 之间")
                    facing = tree.nodes.new("ShaderNodeLayerWeight")
                    facing.location = target.location + Vector((-460,180))
                    dye = tree.nodes.new("ShaderNodeMixRGB")
                    dye.location = target.location + Vector((-230,270))
                    dye.inputs[1].default_value = (*rgb,1.)
                    dye.inputs[2].default_value = (*rim,1.)
                    tree.links.new(facing.outputs["Facing"],dye.inputs[0])
                    tree.links.new(dye.outputs[0],transparent.inputs[0])
                if "absorption" in layer:
                    texture = tree.nodes.new("ShaderNodeAttribute")
                    texture.attribute_name = attr.name
                    texture.location = target.location + Vector((-460,580))
                    tint = tree.nodes.new("ShaderNodeMixRGB")
                    tint.location = target.location + Vector((-200,550))
                    tint.blend_type = "MULTIPLY"
                    tint.inputs[2].default_value = (*ink,1.)
                    tree.links.new(texture.outputs["Fac"],tint.inputs[0])
                    if "edge_color" in layer:
                        tree.links.new(dye.outputs[0],tint.inputs[1])
                    else:
                        tint.inputs[1].default_value = (*rgb,1.)
                    tree.links.new(tint.outputs[0],transparent.inputs[0])
                blend = tree.nodes.new("ShaderNodeMixShader")
                transparent.location = target.location + Vector((20,220))
                blend.location = target.location + Vector((320,70))
                transparent.label = blend.label = layer["id"]
                for link in list(target.outputs[0].links):
                    tree.links.new(blend.outputs[0],link.to_socket)
                tree.links.new(transparent.outputs[0],blend.inputs[1])
                tree.links.new(target.outputs[0],blend.inputs[2])
                if alpha.is_linked:
                    link = alpha.links[0]
                    tree.links.new(link.from_socket,blend.inputs[0])
                    tree.links.remove(link)
                else:
                    blend.inputs[0].default_value = alpha.default_value
                alpha.default_value = 1.
                changed.append([i,target.name,"Alpha"])
                continue
            pin = target.inputs.get(layer["socket"])
            check(pin and pin.type in ("RGBA","VALUE"),"需要颜色或数字输入")
            color = pin.type=="RGBA"
            source = pin.links[0].from_socket if pin.is_linked else None
            for prop,op in (("multiply","MULTIPLY"),("add","ADD")):
                if prop not in layer:
                    continue
                node = tree.nodes.new("ShaderNodeMixRGB" if color else "ShaderNodeMath")
                node.label = layer["id"]
                node.location = target.location + Vector((-240*(2 if prop=="multiply" else 1),-400))
                if color:
                    node.blend_type = op
                    node.inputs[0].default_value = 1.
                    node.inputs[2].default_value = (*vector(layer[prop]),1.)
                else:
                    node.operation = op
                    node.inputs[1].default_value = number(layer[prop])
                entry = node.inputs[int(color)]
                if source is not None:
                    tree.links.new(source,entry)
                else:
                    entry.default_value = pin.default_value
                source = node.outputs[0]
            tree.links.new(source,pin)
            changed.append([i,target.name,pin.name])
    return dict(inputs=changed)


def pick(bm,p,shot):
    fields(shot,"center_mm width_mm size yaw_deg elevation_deg pixels")
    w,h = vector(shot["size"],2)
    width = number(shot["width_mm"])
    check(min(w,h,width)>0,"相机尺寸需要正数")
    camera = Euler((math.radians(90-shot.get("elevation_deg",0)),0,math.radians(shot.get("yaw_deg",0))))
    matrix = np.array(camera.to_matrix())
    tree = BVHTree.FromPolygons(p.tolist(),[[v.index for v in f.verts] for f in bm.faces])
    hits = []
    for pixel in shot["pixels"]:
        x,y = vector(pixel,2)
        origin = vector(shot["center_mm"]) + matrix@np.array([(x+.5-w/2)*width/w,(h/2-y-.5)*width/w,4000])
        co,_,idx,_ = tree.ray_cast(Vector(origin),Vector(-matrix[:,2]))
        if idx is None:
            hits.append(None)
            continue
        f = bm.faces[idx]
        near = min(f.verts,key=lambda v:np.linalg.norm(p[v.index]-co))
        hits.append(dict(at_mm=np.array(co,dtype=float).round(4).tolist(),vertex=near.index,face=idx,
                         edges=[e.index for e in f.edges],material=f.material_index,
                         island=min(island(near))))
    return hits


def inspect(obj,bm,p,row):
    selected = region(obj,bm,p,row)
    edges,faces = elements(bm,selected)
    idx = np.flatnonzero(selected[0])
    limit = row.get("limit",12)
    return dict(part=obj.name,count=[len(idx),len(edges),len(faces)],
                bounds_mm=np.round([p[idx].min(0),p[idx].max(0)],4).tolist() if len(idx) else None,
                vertices=[[int(i),*p[i].round(4).tolist()] for i in idx[:limit]],
                edges=[[e.index,*[v.index for v in e.verts]] for e in edges[:limit]],
                faces=[[f.index,f.material_index,[v.index for v in f.verts]] for f in faces[:limit]],
                picks=[pick(bm,p,shot) for shot in row.get("picks",[])])


def edit(scene,name,layer):
    obj = scene.objects.get(name)
    check(obj and obj.type=="MESH","找不到网格 "+name)
    op = layer.get("op")
    if op:
        check(obj.data.users==1 and obj.mode=="OBJECT","请选独立网格并切换到物体模式")
    if op in ("shade","sheer") and "select" not in layer and "protect" not in layer:
        p = coords(obj,scene.unit_settings.scale_length*1000.)[0] if "absorption" in layer else None
        return shade(obj,layer,v=p)
    v,basis,mat = coords(obj,scene.unit_settings.scale_length*1000.)
    bm = bmesh.new() if op not in ("slide","deform","profile") or layer.get("protect") or layer.get("select") else None
    try:
        if bm is not None:
            bm.from_mesh(obj.data)
            for seq in (bm.verts,bm.edges,bm.faces):
                seq.ensure_lookup_table()
        if not op:
            return inspect(obj,bm,v,layer)
        selection = region(obj,bm,v,layer)
        check(selection[0].any(),"没有选中顶点")
        if op in ("shade","sheer"):
            return shade(obj,layer,elements(bm,selection)[1],v)
        if op in ("slide","deform","profile"):
            return shaped(obj,v,basis,mat,selection[0],layer)
        return topology(obj,bm,selection,mat,layer)
    finally:
        if bm is not None:
            bm.free()


def build(scene,q):
    validate(q)
    results = []
    for layer in q.get("layers",[]):
        parts = {}
        results.append(dict(id=layer["id"],enabled=layer.get("enabled",True),parts=parts))
        if layer.get("enabled",True):
            for name in layer.get("parts",[layer.get("part")]):
                try:
                    parts[name] = edit(scene,name,layer)
                except Exception as exc:
                    raise ValueError(f'{layer["id"]} / {name} / {exc}') from exc
            bpy.context.view_layer.update()
    return dict(layers=results,inspect=[edit(scene,row["part"],row) for row in q.get("inspect",[])])


def main(q,interactive=False):
    if interactive:
        check(Path(q["source"]).resolve()==Path(bpy.data.filepath).resolve(),"请载入指定的原工程")
    scene = bpy.context.scene
    if "frame" in q:
        scene.frame_set(q["frame"])
    if interactive:
        return build(scene,q)
    shots = q.get("shots",[])
    samples,device = q.get("samples",12),q.get("device","SCENE")
    before = []
    if any("before" in s for s in shots):
        review = scene.copy()
        before = render(review,shots,"before",samples,device)
        camera = review.camera
        bpy.data.scenes.remove(review)
        bpy.data.objects.remove(camera,do_unlink=True)
    result = build(scene,q)
    if q.get("out"):
        save_copy(q["out"])
    after = render(scene,shots,"after",samples,device)
    return dict(result,before=before,after=after,out=q.get("out"))


if __name__=="__main__":
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    job = json.loads(Path(args[0]).read_text(encoding="utf-8-sig")) if args else json.load(sys.stdin)
    print("FORM3D "+json.dumps(main(job,bool(args)),allow_nan=False))
