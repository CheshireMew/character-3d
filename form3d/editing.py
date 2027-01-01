"""Local editing operators and postconditions. All edits operate on a draft."""
import igl
import numpy as np

from .geometry import basis
from .validation import fields, positive, require, vec


def distances(part, surface, toward):
    """Gap to the first visible surface along a viewing ray, not Euclidean distance."""
    require(part.name != surface.name, "接触面和移动部件必须不同")
    edges = np.unique(np.sort(part.f[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0)
    probes = np.vstack((part.v, part.v[edges].mean(1), part.v[part.f].mean(1)))
    near = max((surface.v @ toward).max(), (probes @ toward).max()) + 1.
    starts = probes + (near-probes @ toward)[:, None]*toward
    directions = np.broadcast_to(-toward, starts.shape).copy()
    index, _, uv = surface.tree.intersect_ray_first(surface.v, surface.f, starts, directions)
    missing = int(np.sum(index < 0))
    require(not missing, f"{part.name} 有采样点没有投到 {surface.name}，请更换视角或缩小部件",
            "miss", missing=missing, samples=len(index))
    triangles = surface.v[surface.f[index]]
    hit = np.einsum("ij,ijk->ik", np.c_[1.-uv.sum(1), uv], triangles)
    gap = (probes-hit) @ toward
    require(np.isfinite(gap).all(), "投影距离不可用")
    i = int(gap.argmin())
    result = dict(part=part.name, against=surface.name, samples=len(index),
                  behind=int(np.sum(gap < -1.e-5)), min_mm=float(gap[i]), max_mm=float(gap.max()),
                  median_mm=float(np.median(gap)), worst_point_mm=probes[i].tolist())
    return gap, edges, result


def conform(part, surface, edit):
    fields(edit, "op part against view gap_mm limit_mm")
    target = positive(edit["gap_mm"], "gap_mm")
    normal = basis(edit.get("view", "front"))[2]
    gap, edges, before = distances(part, surface, normal)
    missing = np.maximum(0., target-gap)
    # Every interior sample is a convex combination of its supporting vertices.
    # Moving all of them by at least its shortfall suffices under orthographic projection.
    n = len(part.v)
    push = missing[:n].copy()
    for incidence in (edges, part.f):
        np.maximum.at(push, incidence, missing[n:n+len(incidence), None])
        n += len(incidence)
    updated = part.updated(part.v + push[:, None]*normal)
    _, _, after = distances(updated, surface, normal)
    require(after["min_mm"] >= target-1.e-5, "贴合未达到指定间距", "gap", measured=after)
    return updated, dict(before=before, after=after, projection=edit.get("view", "front"))


def deform(part, edit):
    """Select along edges so the stroke cannot jump to a nearby disconnected sheet."""
    from scipy.sparse.csgraph import dijkstra

    fields(edit, "op part vertex point_mm radius_mm core_mm delta_mm limit_mm preserve")
    require(("vertex" in edit) != ("point_mm" in edit), "提供 vertex 或 point_mm 中的一个")
    radius = positive(edit["radius_mm"], "radius_mm")
    core = edit.get("core_mm", 0)
    require(type(core) in (int, float) and 0 <= core < radius, "core_mm 应小于影响半径")
    if "vertex" in edit:
        seed = edit["vertex"]
        require(type(seed) is int and 0 <= seed < len(part.v), "顶点越界")
    else:
        point = vec(edit["point_mm"])
        dist = np.linalg.norm(part.v-point, axis=1)
        seed = int(dist.argmin())
        require(dist[seed] < radius, "控制点距离网格过远", "miss", distance_mm=float(dist[seed]))
    delta = vec(edit["delta_mm"])
    if "preserve" in edit:
        normal = basis(edit["preserve"])[2]
        require(np.linalg.norm(delta-normal*np.dot(normal, delta)) < 1e-9,
                "位移与锁定的投影冲突", "constraint")
    dist = dijkstra(part.graph, directed=False, indices=seed, limit=radius)
    moving, handle = dist < radius, dist <= core
    t = np.clip((radius-dist)/(radius-core), 0, 1)
    out = part.v + (t*t*(3-2*t))[:, None]*delta
    if edit["op"] == "arap":
        # Solve the selected patch with a single fixed ring, not the whole asset.
        faces = part.f[moving[part.f].any(1)]
        ids, indices = np.unique(faces.ravel(), return_inverse=True)
        tri = indices.reshape(-1, 3).astype(np.int64)
        p = np.ascontiguousarray(part.v[ids])
        fixed = ~moving[ids] | handle[ids]
        require(np.sum(~moving[ids]) >= 3 and (~fixed).any(),
                "ARAP 需要可变形区域和至少三个固定边界点，请调整半径", "constraint")
        cross = np.cross(p[tri[:, 1]]-p[tri[:, 0]], p[tri[:, 2]]-p[tri[:, 0]])
        require((np.linalg.norm(cross, axis=1) > 1e-12).all(), "变形区存在退化三角面", "degenerate")
        data = igl.ARAPData()
        data.max_iter = 12
        igl.arap_precomputation(p, tri, 3, np.flatnonzero(fixed).astype(np.int32), data)
        posed = igl.arap_solve(out[ids[fixed]], data, out[ids])
        step = posed-p
        if "preserve" in edit:
            step = (step @ normal)[:, None]*normal
        out[ids[~fixed]] = (p+step)[~fixed]
    return part.updated(out), dict(vertex=seed, handle_vertices=int(handle.sum()))


def compare(a, b):
    diff = b.v-a.v
    change = np.linalg.norm(diff, axis=1)
    return dict(part=a.name, moved=int(np.count_nonzero(change)), peak_mm=float(change.max()),
                axis_peak_mm=np.abs(diff).max(0).tolist())


def check_update(part, new, limit):
    result = compare(part, new)
    require(result["peak_mm"] <= limit+1.e-8, "超出单次最大位移", "limit", limit_mm=limit, **result)
    touched = (part.v != new.v).any(1)
    faces = part.f[touched[part.f].any(1)]
    if len(faces):
        def area(v):
            a, b, c = v[faces].transpose(1, 0, 2)
            return np.cross(b-a, c-a)
        before, after = area(part.v), area(new.v)
        invalid = (np.linalg.norm(after, axis=1) < 1.e-12) | ((before*after).sum(1) <= 0)
        require(not invalid.any(), "存在塌陷或法向翻转超过 90 度的面", "fold",
                part=part.name, count=int(invalid.sum()))
    return result


def dependencies(base, edits):
    reads = {e["against"] for e in edits if "against" in e}
    for edit in edits:
        spec = base[edit["part"]].origin
        if edit["op"]=="eye_detail":
            reads.add(spec["parent"])
            if spec.get("region")=="lashes":
                reads.update(k for k,part in base.items() if (part.origin or {}).get("parent")==spec["parent"]
                             and part.origin.get("region")=="sclera" and part.origin.get("side")==spec["side"])
        if edit["op"]=="section_fit" and spec.get("kind")=="head":
            reads.update(k for k,p in base.items() if p.origin.get("parent")==edit["part"]
                         and p.origin.get("kind") in ("eye","mouth"))
        if isinstance(spec.get("bind"),dict) and "from" in spec["bind"]:
            reads.add(spec["bind"]["from"])
        if "_pair" in spec and edit["op"]=="reshape":
            reads.update(spec["_pair"]+suffix for suffix in (".upper",".lower"))
        if spec.get("kind") == "locks":
            reads.add(spec["collection"])
            if "against" in spec:
                reads.add(spec["against"])
        if spec.get("kind")=="parted" and edit["op"]=="retrace":
            reads.update(k for k,p in base.items() if p.origin.get("collection")==spec["collection"])
        while spec.get("kind") in ("wrap", "drape", "sewing"):
            reads.add(spec["parent"])
            spec = base[spec["parent"]].origin
    return sorted(reads)


def edit_scene(base, edits, design=None):
    require(isinstance(edits, list) and edits, "至少指定一项修改")
    scene, results, contacts = dict(base), [], {}
    for edit in edits:
        name, op = edit["part"], edit["op"]
        part = scene[name]
        require(not part.locked, f"{name} 已锁定", "locked", part=name)
        if op == "stabilize":
            from .stabilize import stabilize
            results.append(stabilize(scene,edit,design or {},check_update))
            continue
        if op == "base_fit":
            from .bases import fit
            results.append(fit(scene,edit,check_update))
            continue
        if op == "eye_detail":
            from .eye_detail import edit as edit_eye
            results.append(edit_eye(scene,edit,check_update,design or {}))
            continue
        if op == "anatomy":
            if part.origin.get("kind")=="body":
                from .body import adjust
            else:
                from .anatomy import adjust
            results.append(adjust(scene,edit,check_update))
            continue
        if op=="retrace" and part.origin.get("kind")=="parted":
            from .parting import retrace
            results.append(retrace(scene,edit,check_update,design or {}))
            continue
        if op == "retrace":
            from .patterns import retrace
            results.append(retrace(scene,edit,check_update))
            continue
        if op == "style":
            from .anime import styled
            fields(edit, "op part set")
            scene[name] = styled(part, edit["set"])
            results.append(dict(op=op, part=name, style=scene[name].style))
            continue
        require(part.guide is None, "含导向线的发束请用 hair_edit，避免网格与导向线脱节", "guide")
        limit = positive(edit["limit_mm"], "limit_mm")
        if op == "conform":
            new, details = conform(part, scene[edit["against"]], edit)
            contacts[name, edit["against"], tuple(basis(edit.get("view","front"))[2])] = edit["gap_mm"]
        elif op in ("brush", "arap"):
            new, details = deform(part, edit)
        elif op=="canvas_sculpt":
            from .screen_brush import apply_brush
            fields(edit,"op part layer limit_mm")
            vertices,_,details=apply_brush(part.v,part.f,None,edit["layer"])
            details.pop("peak_mm")
            new=part.updated(vertices)
        elif op=="profile_sculpt":
            from .shape_field import sculpt
            require("parts" not in edit,"工程步骤请按 part 分别指定")
            vertices,_,iterations=sculpt(part.v,part.f,[edit])
            new,details=part.updated(vertices),dict(relaxations=iterations)
        elif op == "section_fit":
            from .cross_sections import adjust
            new, details = adjust(scene, design or {}, part, edit)
        elif op == "reshape":
            from .surfaces import reshape
            new, details = reshape(part, edit, scene)
        else:
            raise ValueError(f"未知编辑操作 {op}")
        results.append(dict(op=op, **check_update(part, new, limit), **details))
        previous = dict(scene)
        scene[name] = new
        if op=="reshape" and "_pair" in part.origin:
            from .trims import paired_edits, validate_pair
            for linked in paired_edits(scene,edit):
                other = scene[linked["part"]]
                require(not other.locked, "另一层褶边已锁定", "locked", part=other.name)
                updated,_=reshape(other,linked,scene)
                results[-1]["linked"]=[check_update(other,updated,limit)]
                scene[other.name]=updated
            validate_pair(scene,part.origin["_pair"])
        if part.origin.get("kind") in ("profile", "loft", "wrap", "panel"):
            from .surfaces import propagate
            results[-1]["linked"] = propagate(scene, part, limit, check_update)
        for owner in scene.values():
            row = owner.origin.get("_pattern", {})
            target = row.get("against")
            if row.get("kind")=="locks" and target and previous[target] is not scene[target]:
                from .patterns import regenerate
                changes = regenerate(scene, previous, owner, row, limit, check_update)
                results[-1].setdefault("linked", []).extend(changes)
    # Material-space attachments must retain the appropriate weights after a reshape.
    if any(e["op"] in ("reshape","anatomy") for e in edits) or any(isinstance((p.origin or {}).get("bind"),dict)
            and "from" in p.origin["bind"] for p in scene.values()):
        from .rig import rebind_layers
        rebind_layers(scene,base)
    # A later edit may invalidate a contact that originally passed.
    for (name, target, normal), gap in contacts.items():
        _, _, measured = distances(scene[name], scene[target], np.asarray(normal))
        require(measured["min_mm"] >= gap-1.e-5, "后续编辑破坏了前一项贴合", "gap", measured=measured)
    return scene, results
