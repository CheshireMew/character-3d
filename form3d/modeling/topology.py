"""Conforming remeshing, embedded control cages and transfer of authored mesh channels."""

from copy import deepcopy
from dataclasses import replace

import igl
import numpy as np
from scipy.spatial import cKDTree

from ..character import indexed
from ..geometry import Part
from ..validation import fields, require, positive
from ..performance import deltas
from ..rig import pack
from .selectors import ids
from .deform import unit, deform


def closest(p, v, distance=None):
    q, hit, at = igl.point_mesh_squared_distance(np.asarray(v, float), p.v, p.f)
    peak = float(np.sqrt(np.maximum(0, q.max())))
    if distance is not None:
        require(
            peak <= positive(distance, "max_distance_mm") + 1.0e-8,
            "超出源表面的迁移范围",
            "mapping",
            peak_mm=peak,
            vertex=int(q.argmax()),
        )
    hit = hit.ravel()
    faces = p.f[hit]
    w = igl.barycentric_coordinates(at, *p.v[faces].transpose(1, 0, 2))
    require(np.isfinite(w).all(), "源网格存在退化面", "geometry")
    w = np.maximum(w, 0.0)
    return hit, w / w.sum(axis=1)[:, None], at, peak


def interp(x, tri, w):
    return np.einsum("ij,ijk->ik", w, x[tri])


def rig_channels(p, tri, w):
    attrs = {}
    if p.skin is not None:
        data = p.skin[tri]
        influence = (data[:, :, 4:] * w[:, :, None]).reshape(len(tri), -1)
        attrs["skin"] = pack(data[:, :, :4].reshape(len(tri), -1), influence)
    if p.morphs is not None:
        attrs["morphs"] = np.asarray([interp(x, tri, w) for x in p.morphs])
    return attrs


def adapt_expressions(p, design, tri, w):
    from .selectors import target_records

    if not target_records(design, p.name):
        return
    for key, offsets in list(deltas(p, design)):
        if "morph" in design["targets"][key]:
            continue
        x = interp(offsets, tri, w)
        active = np.flatnonzero(np.any(x != 0.0, axis=1))
        design["targets"][key] = dict(
            part=p.name, deltas={str(i): x[i].tolist() for i in active} or {"0": [0, 0, 0]}
        )


def transferable(p):
    o = p.origin or {}
    return dict(
        kind="mesh",
        **{
            k: o[k]
            for k in (
                "_rig",
                "bind",
                "_color_only",
                "alpha",
                "image",
                "_baked",
                "single_sided",
                "region",
                "side",
            )
            if k in o
        },
    )


def transfer(p, target, design, limit, parents=None, build=False):
    hit, w, at, peak = closest(p, target.v, limit)
    tri = p.f[hit]
    attrs = rig_channels(p, tri, w)
    if p.art is not None:
        attrs["art"] = interp(p.art, tri, w)
    if p.shading is not None:
        attrs["shading"] = unit(interp(p.shading, tri, w))
    if p.corners is not None:
        # Choose the UV chart with a probe just inside each target triangle.
        t = target.v[target.f]
        if parents is None:
            sample = 0.99999 * t + 0.00001 * t.mean(axis=1, keepdims=True)
            indices = closest(p, sample.reshape(-1, 3))[0]
        else:
            indices = np.repeat(parents, 3)
        corners = p.v[p.f[indices]]
        uv_w = igl.barycentric_coordinates(t.reshape(-1, 3), *corners.transpose(1, 0, 2))
        require(np.isfinite(uv_w).all(), "无法迁移面角 UV", "mapping")
        uv_w = np.maximum(uv_w, 0.0)
        uv_w /= uv_w.sum(axis=1, keepdims=True)
        attrs["corners"] = np.einsum("ij,ijk->ik", uv_w, p.corners[indices]).reshape(-1, 3, 2)
    pos = target.v if build else at
    part = Part(
        target.name,
        pos,
        target.f,
        color=p.color,
        style=p.style,
        texture=p.texture,
        origin=transferable(p),
        **attrs,
    )
    d = deepcopy(design)
    adapt_expressions(p, d, tri, w)
    return part, d


def refine(p, r):
    """Cut requested edges in *every* incident face. Preserve original vertex indices."""
    sel = ids(r, len(p.f), "faces") if "faces" in r else np.arange(len(p.f))
    e = np.unique(np.sort(p.f[sel][:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0)
    if "edge_mm" in r:
        e = e[np.linalg.norm(p.v[e[:, 0]] - p.v[e[:, 1]], axis=1) > positive(r["edge_mm"], "edge_mm")]
    require(len(e), "没有需要分割的长边", "unchanged")
    mid = {tuple(pair): i + len(p.v) for i, pair in enumerate(e)}
    v = np.vstack([p.v, p.v[e].mean(axis=1)])
    faces = []
    parent = []
    for index, (a, b, c) in enumerate(p.f):
        cut = [(a, b, c)]
        for u, w in ((a, b), (b, c), (c, a)):
            m = mid.get((min(u, w), max(u, w)))
            if m is None:
                continue
            k = next(j for j, t in enumerate(cut) if u in t and w in t)
            t = cut.pop(k)
            z = t[(t.index(u) + 2) % 3]
            cut.extend([(u, m, z), (m, w, z)])
        if len(cut) == 4:
            x, y, z = [mid[tuple(sorted(edge))] for edge in ((a, b), (b, c), (c, a))]
            cut = [(a, x, z), (b, y, x), (c, z, y), (x, y, z)]
        faces.extend(cut)
        parent.extend([index] * len(cut))
    return np.asarray(v), np.asarray(faces), np.asarray(parent)


def ranges(f):
    return [
        [int(x[0]), int(x[-1]) + 1] for x in np.split(f, np.flatnonzero(np.diff(f) > 1) + 1) if len(x)
    ]


def rebind(ctx, p, new, parents, limit):
    name = p.name
    d = ctx.design
    dist, mapping = cKDTree(new.v).query(p.v)

    def mapped(index):
        require(
            dist[index] <= limit + 1.0e-8,
            "控制点无法迁移",
            "mapping",
            vertex=int(index),
            error_mm=float(dist[index]),
        )
        return int(mapping[index])

    for section, key in indexed(d, name):
        row = d[section][key]
        if section == "references":
            for location in row.get("landmarks", {}).values():
                if location["part"] == name:
                    location["vertex"] = mapped(location["vertex"])
        if section == "seams":
            row["pairs"] = [
                [mapped(a) if row["a"] == name else a, mapped(b) if row["b"] == name else b]
                for a, b in row["pairs"]
            ]
        if section == "roles":
            for ref in row["parts"]:
                if isinstance(ref, dict) and ref["part"] == name:
                    mask = np.zeros(len(p.f), bool)
                    for a, b in ref["faces"]:
                        mask[a:b] = True
                    ref["faces"] = ranges(np.flatnonzero(mask[parents]))
                    require(ref["faces"], "重建导致面区消失", "mapping", role=key)
        ctx.rebound.append([section, key])
    for key, rule in ctx.state["traces"].items():
        if rule["part"] == name:
            rule["vertices"] = [mapped(i) for i in rule["vertices"]]
            require(
                len(set(rule["vertices"])) == len(rule["vertices"]), "特征线被合并", "mapping", trace=key
            )
            rule["remapped_from"] = ctx.base
    for key, rule in list(ctx.state["links"].items()):
        if name not in (rule["part"], rule["parent"]):
            continue
        update = dict(rule, rebound=ctx.base)
        label = "vertices" if name == rule["part"] else "parent_vertices"
        if label in rule:
            if len(rule[label]) == len(p.v) and "parent_vertices" not in rule:
                update[label] = list(range(len(new.v)))
            else:
                update[label] = [mapped(i) for i in rule[label]]
                require(
                    len(set(update[label])) == len(update[label]), "接缝顶点发生合并", "mapping", link=key
                )
        ctx.state["links"][key] = update
    pattern = ctx.state["recipes"].get("pattern." + name)
    if pattern:
        hit, w, _, _ = closest(p, new.v, limit)
        pattern["flat_mm"] = interp(np.asarray(pattern["flat_mm"]), p.f[hit], w).tolist()
        for key, edge in pattern["edges"].items():
            idx = [mapped(i) for i in edge]
            require(len(set(idx)) == len(idx), "裁片边缘发生合并", "mapping", edge=key)
            pattern["edges"][key] = idx
    for config in ctx.state["recipes"].values():
        if config.get("kind") != "drape":
            continue
        for row in config["panels"]:
            if row["part"] == name and isinstance(row.get("pins"), list):
                row["pins"] = [mapped(i) for i in row["pins"]]
        for seam in config.get("seams", []):
            for field in ("a", "b"):
                part, edge = seam[field]
                if part == name and isinstance(edge, list):
                    seam[field][1] = [mapped(i) for i in edge]
    return float(dist.max())


def control(p, count):
    require(type(count) is int and 3 <= count < len(p.f), "目标三角面数需要小于原网格且至少为 3")
    require(igl.is_edge_manifold(p.f)[0], "减面需要流形网格", "geometry")
    v, f, src, _ = igl.decimate(p.v, p.f.astype(np.int32), count, True)
    require(0 < len(f) < len(p.f), "无法安全减面", "geometry")
    return Part(p.name, v, f), src.ravel()


def remesh(ctx, r):
    fields(r, "kind part faces edge_mm target_faces vertices_mm triangles max_distance_mm flip_edges")
    p = ctx.part(r["part"])
    check_source(p)
    limit = positive(r.get("max_distance_mm", 1), "max_distance_mm")
    require(
        sum(k in r for k in ("target_faces", "vertices_mm", "faces", "flip_edges")) <= 1, "重建方式互斥"
    )
    if "flip_edges" in r:
        f = p.f.copy()
        for a, b in r["flip_edges"]:
            inside = np.flatnonzero(np.any(f == a, axis=1) & np.any(f == b, axis=1))
            require(a != b and len(inside) == 2, "重排需要流形内边", "mapping", edge=[a, b])
            i, j = inside
            k = list(f[i]).index(a)
            if f[i, (k + 1) % 3] != b:
                a, b = b, a
            c, d = [int(next(x for x in f[t] if x not in (a, b))) for t in inside]
            require(
                c != d and not (np.any(f == c, axis=1) & np.any(f == d, axis=1)).any(),
                "新边已存在",
                "geometry",
            )
            next_faces = np.array([[c, a, d], [d, b, c]])

            def norm(faces):
                u, v, w = p.v[faces].transpose(1, 0, 2)
                return np.cross(v - u, w - u)

            require(np.all(norm(next_faces) @ norm(f[inside]).sum(0) > 0), "重排会导致翻面", "geometry")
            f[[i, j]] = next_faces
        new = Part(p.name, p.v, f)
        parents = closest(p, new.v[new.f].mean(axis=1), limit)[0]
    elif "target_faces" in r:
        new, parents = control(p, r["target_faces"])
    elif "vertices_mm" in r:
        new = Part(p.name, r["vertices_mm"], r["triangles"])
        parents = closest(p, new.v[new.f].mean(axis=1))[0]
    else:
        v, f, parents = refine(p, r)
        new = Part(p.name, v, f)
    require(np.all(igl.doublearea(new.v, new.f) > 1.0e-10), "重建包含退化面", "geometry")
    new, ctx.design = transfer(
        p,
        new,
        ctx.design,
        limit,
        parents if not {"vertices_mm", "target_faces", "flip_edges"} & r.keys() else None,
        True,
    )
    reverse = closest(new, p.v, limit)[3]
    maximum = rebind(ctx, p, new, parents, limit)
    ctx.scene[p.name] = new
    return dict(
        part=p.name,
        triangles=[len(p.f), len(new.f)],
        vertices=[len(p.v), len(new.v)],
        surface_mm=reverse,
        nearest_vertex_mm=maximum,
        bindings=ctx.rebound,
        skin=new.skin is not None,
        morphs=0 if new.morphs is None else len(new.morphs),
    )


def check_source(p):
    require(not p.locked, "部件已锁定", "locked")
    require(
        not (p.origin or {}).get("_runtime") and p.source_ids is None,
        "原始文件的点序映射不可更改，请先转为独立网格",
        "mapping",
    )


def cage(ctx, r):
    fields(r, "kind part target_faces handles pins preserve_view max_distance_mm iterations limit_mm")
    p = ctx.part(r["part"])
    require(not p.locked and p.guide is None, "不能直接编辑锁定或生成器控制的物体", "locked")
    low, _ = control(p, r["target_faces"])
    face, w, at, peak = closest(low, p.v, r.get("max_distance_mm"))
    if "handles" not in r:
        return dict(part=p.name, vertices_mm=low.v.tolist(), triangles=low.f.tolist(), peak_mm=peak)
    from .deform import targets

    after, stats, _ = deform(low, r, targets(low, r))
    tri = low.f[face]

    # Local tangent frames transport high-frequency relief, including normal offset.
    def frame(v):
        a, b, c = v[tri].transpose(1, 0, 2)
        x = unit(b - a)
        z = unit(np.cross(x, c - a))
        return np.stack([x, np.cross(z, x), z], axis=1)

    old = frame(low.v)
    new = frame(after.v)
    local = np.einsum("ijk,ik->ij", old, p.v - at)
    out = interp(after.v, tri, w) + np.einsum("ijk,ij->ik", new, local)
    if "preserve_view" in r:
        from ..geometry import basis

        axis = basis(r["preserve_view"])[2]
        out = p.v + ((out - p.v) @ axis)[:, None] * axis
    shift = float(np.linalg.norm(out - p.v, axis=1).max())
    require(shift <= r.get("limit_mm", np.inf) + 1.0e-7, "高模位移超限", "constraint", peak_mm=shift)
    ctx.scene[p.name] = replace(p, v=out)
    return dict(part=p.name, control=stats, triangles=len(low.f), mapping_peak_mm=peak, peak_mm=shift)


def regions(ctx, r):
    from ..hair.split import _regions

    fields(r, "kind part regions labels")
    p = ctx.part(r["part"])
    stats = _regions(p, r)
    labels = stats["labels"]
    return dict(
        part=p.name,
        groups=[
            dict(
                id=int(i), faces=ranges(np.flatnonzero(labels == i)), area_mm2=float(stats["area_mm2"][i])
            )
            for i in np.unique(labels)
        ],
        seam_faces=stats["seam_faces"].tolist(),
        score=stats.get("seam_strength", np.empty(0)).tolist(),
    )


def surface_pieces(p, labels):
    # Copy original corners by index so a UV seam stays split even if analysis welded it.
    for k in np.unique(labels):
        ref = np.flatnonzero(labels == k).astype("<i4")
        ids, local = np.unique(p.f[ref], return_inverse=True)
        yield int(k), p.v[ids], local.reshape(-1, 3), ref, np.broadcast_to(np.eye(3), (len(ref), 3, 3))


def separate(ctx, r):
    from ..hair.split import _partition, _groups, _regions, _panel, _extend_design

    fields(r, "kind part regions labels select fair_steps mode")
    mode = r.get("mode", "solid")
    require(mode in ("solid", "surface"), "mode 应为 solid 或 surface")
    require(mode == "solid" or "fair_steps" not in r, "只有实体分片才有内壁平滑步数")
    p = ctx.part(r["part"])
    check_source(p)
    require(p.guide is None, "请先把生成器控制的部件转为独立网格", "mapping")
    require(
        not [e for e in indexed(ctx.design, p.name) if e[0] != "targets"],
        "拆分前请明确解除跨面区、地标或接缝映射",
        "mapping",
    )
    labels, groups, names, rest = _groups(
        _regions(p, r)["labels"], r["select"], p.name, keep_unassigned=mode == "surface"
    )
    added = list(names.values())[1:]
    require(not set(added) & ctx.scene.keys(), "拆分后重名", "conflict")
    steps = r.get("fair_steps", 8)
    require(type(steps) is int and 0 <= steps <= 100, "fair_steps 应在 0 到 100 之间")
    _extend_design(ctx.design, p.name, added)
    old = deepcopy(ctx.design)
    report = {}
    source_keys = [k for k, spec in old.get("targets", {}).items() if spec["part"] == p.name]
    pieces = surface_pieces(p, labels) if mode == "surface" else _partition(p, labels, rest, steps, {})
    for k, v, f, ref, coeff in pieces:
        name = names[k]
        shell = _panel(p, name, ctx.base, groups[k - 1], rest and k == 1, v, f, ref, coeff)
        if mode == "surface":
            tri = np.empty((len(v), 3), dtype=np.int64)
            w = np.empty((len(v), 3))
        else:
            hit, w, _, _ = closest(p, shell.v)
            tri = p.f[hit]
        # Outer samples have exact source triangles. Never interpolate across a nearby layer.
        outer = ref >= 0
        tri[shell.f[outer]] = p.f[ref[outer]][:, None, :]
        w[shell.f[outer]] = coeff
        origin = dict(shell.origin, **{k: v for k, v in transferable(p).items() if k != "kind"})
        ctx.scene[name] = replace(shell, origin=origin, **rig_channels(p, tri, w))
        data = deepcopy(old)
        adapt_expressions(p, data, tri, w)
        for key in source_keys:
            target = key if name == p.name else key + "." + name
            require(target == key or target not in ctx.design["targets"], "形态键重名", "conflict")
            ctx.design["targets"][target] = dict(data["targets"][key], part=name)
            if target != key:
                for expr in ctx.design.get("expressions", {}).values():
                    if key in expr["bind"]:
                        expr["bind"][target] = expr["bind"][key]
            else:
                ctx.rebound.append(["targets", key])
        report[name] = dict(outer=int(outer.sum()), inside=int((~outer).sum()))
    require(set(report) == set(names.values()), "部分分区缺失", "geometry")
    return dict(mode=mode, pieces=report, expressions=source_keys)


def detach(ctx, r):
    fields(r, "kind part")
    p = ctx.part(r["part"])
    require(not p.locked, "部件已锁定", "locked")
    origin = p.origin or {}
    require(
        "_surface_owner" not in origin,
        "请从镜像源部件转成独立网格",
        "mapping",
        owner=origin.get("_surface_owner"),
    )
    mirror = (origin.get("_surface_stack") or {}).get("mirror") or {}
    if mirror.get("part", p.name) != p.name:
        paired = ctx.part(mirror["part"])
        require(
            not paired.locked and (paired.origin or {}).get("_surface_owner") == p.name,
            "镜像部件未关联或已锁定",
            "mapping",
        )
        ctx.scene[paired.name] = replace(paired, origin=transferable(paired), guide=None, source_ids=None)
    for key, offset in list(deltas(p, ctx.design)):
        if "shape" in ctx.design["targets"][key]:
            active = np.flatnonzero(np.any(offset != 0.0, axis=1))
            ctx.design["targets"][key] = dict(
                part=p.name, deltas={str(i): offset[i].tolist() for i in active} or {"0": [0, 0, 0]}
            )
    ctx.scene[p.name] = replace(p, origin=transferable(p), guide=None, source_ids=None)
    return dict(part=p.name, standalone=True, source=ctx.base)
