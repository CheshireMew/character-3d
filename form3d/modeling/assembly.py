"""Assembly constraints evaluated in topological order, from the actual previous pose."""

from dataclasses import replace
from graphlib import CycleError, TopologicalSorter

import numpy as np

from ..validation import require, fields, positive
from ..topology import same_topology
from .selectors import key_of, ids
from .topology import closest, interp
from .deform import unit, polar


def order(links):
    graph = {}
    for row in links.values():
        graph.setdefault(row["part"], set()).add(row["parent"])
    try:
        keys = list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        raise ValueError("装配关系出现循环 " + str(exc.args[-1])) from exc
    return sorted(links, key=lambda key: keys.index(links[key]["part"]))


def frame(p, tri):
    a, b, c = p.v[tri].transpose(1, 0, 2)
    axis = unit(b - a)
    normal = unit(np.cross(axis, c - a))
    require(np.all(np.linalg.norm(normal, axis=1) > 0.99), "连接面坍缩", "geometry", part=p.name)
    return np.stack((axis, np.cross(normal, axis), normal), axis=1)


def register(ctx, r):
    fields(
        r, "kind id part parent mode vertices parent_vertices gap_mm strength max_distance_mm limit_mm"
    )
    key = key_of(r)
    p, parent = ctx.part(r["part"]), ctx.part(r["parent"])
    require(not p.locked and p.guide is None, "从动件需要可编辑网格", "locked")
    require(p.name != parent.name, "部件不能依附自身")
    links = ctx.state["links"]
    require(key not in links, "装配编号已存在", "conflict")
    mode = r["mode"]
    require(mode in ("fixed", "fit", "sew", "slide", "suspend", "embed", "spring"), "未知装配方式")
    require(0 < r.get("strength", 1) <= 1, "连接强度应在 0 到 1 之间")
    selected = ids(r, len(p.v)) if "vertices" in r else np.arange(len(p.v))
    for link in links.values():
        if link["part"] == p.name:
            require(
                mode not in ("fixed", "suspend")
                and link["mode"] not in ("fixed", "suspend")
                and not np.intersect1d(selected, link["vertices"]).size,
                "同一顶点不能重复跟随",
                "conflict",
            )
    if "parent_vertices" in r:
        parent_ids = ids(r, len(parent.v), "parent_vertices")
        require(len(parent_ids) == len(selected), "接缝控制点数不同")
    if "limit_mm" in r:
        positive(r["limit_mm"], "limit_mm")
    links[key] = dict(r, vertices=selected.tolist())
    order(links)
    return dict(link=key, vertices=len(selected), mode=mode)


def follow(a, b, p, rule, initial=False):
    selection = ids(rule, len(p.v))
    v = p.v[selection]
    mode = rule["mode"]
    rigid = mode in ("fixed", "suspend")
    if "parent_vertices" in rule:
        verts = ids(rule, len(a.v), "parent_vertices")
        source, target = a.v[verts], b.v[verts]
        normal = b.geometric_normals[verts]
        if "max_distance_mm" in rule and initial:
            require(
                np.linalg.norm(source - v, axis=1).max()
                <= positive(rule["max_distance_mm"], "max_distance_mm"),
                "接缝目标超出范围",
                "gap",
            )
        move = target + v - source
    else:
        hit, w, source, _ = closest(a, v, rule.get("max_distance_mm") if initial else None)
        tri = a.f[hit]
        target = interp(b.v, tri, w)
        start, end = frame(a, tri), frame(b, tri)
        normal = end[:, 2]
        move = target + np.einsum("ij,ijk->ik", np.einsum("ijk,ik->ij", start, v - source), end)
    if mode == "slide":
        hit, _, target, _ = closest(b, v)
        normal = frame(b, b.f[hit])[:, 2]
    if mode in ("fit", "embed", "sew", "slide") or "gap_mm" in rule:
        gap = float(rule.get("gap_mm", 0.0))
        if mode == "embed":
            gap = -abs(gap)
        move = target + gap * normal
    new = p.v.copy()
    shading = p.shading
    if rigid:
        # A pendant translates from its pivot but retains its gravity direction.
        x, y = v.mean(0), move.mean(0)
        rotation = np.eye(3)
        if mode == "fixed":
            if len(v) >= 3 and np.linalg.matrix_rank(v - x) >= 2:
                rotation = polar(((move - y).T @ (v - x))[None])[0]
            elif "parent_vertices" not in rule:
                rotation = end[0].T @ start[0]
        new = (p.v - x) @ rotation.T + y
        if shading is not None:
            shading = shading @ rotation.T
    else:
        mix = rule.get("strength", 0.5 if mode == "spring" else 1.0)
        new[selection] = v + (move - v) * mix
    peak = float(np.linalg.norm(new - p.v, axis=1).max())
    require(
        peak <= rule.get("limit_mm", np.inf) + 1.0e-7,
        "联动位移超限",
        "constraint",
        link=rule["id"],
        peak_mm=peak,
    )
    if peak <= 1.0e-10:
        return p
    require(not p.locked, "从动件已锁定", "locked", part=p.name)
    return replace(p, v=new, shading=shading)


def propagate(before, after, links, prior, *, posed=False, local=None):
    if not links:
        return after
    scene = dict(after)
    for key in order(links):
        rule = links[key]
        parent, name = rule["parent"], rule["part"]
        require(parent in scene and name in scene, "装配缺少部件", "mapping", link=key)
        initial = key not in prior or rule != prior[key]
        if not initial:
            require(
                all(k in before and same_topology(before[k], scene[k]) for k in (parent, name)),
                "装配涉及拓扑更改，需要重新绑定",
                "mapping",
                link=key,
            )
        old = scene[parent] if initial else before[parent]
        if not initial and scene[parent] is old and scene[name] is before[name]:
            continue
        # A moved child has already inherited its ordinary skeletal transform.
        # Compute absolute targets from its rest anchors to avoid double application.
        rest = scene[name] if initial else (local or before)[name]
        if local and local[name] is not before[name] and local[parent] is not before[parent]:
            old = local[parent]
        if (
            not initial
            and not posed
            and scene[parent] is old
            and rule["mode"] not in ("sew", "fit", "slide", "embed")
        ):
            continue
        bound = follow(old, scene[parent], rest, rule, initial)
        if initial:
            scene[name] = bound
            continue
        current = scene[name]
        v = current.v.copy()
        if rule["mode"] in ("fixed", "suspend"):
            v = bound.v if posed else bound.v + (current.v - rest.v)
        else:
            sel = rule["vertices"]
            if not posed and not np.allclose(current.v[sel], rest.v[sel], atol=1.0e-8, rtol=0):
                require(
                    np.allclose(current.v[sel], bound.v[sel], atol=1.0e-7, rtol=0),
                    "直接编辑与装配目标不同，请先解除或调整装配",
                    "conflict",
                    link=key,
                )
            v[sel] = bound.v[sel]
        if np.array_equal(v, current.v):
            continue
        require(not current.locked, "联动部件已锁定", "locked", part=name)
        scene[name] = replace(
            current, v=v, shading=bound.shading if rule["mode"] == "fixed" else current.shading
        )
    return scene
