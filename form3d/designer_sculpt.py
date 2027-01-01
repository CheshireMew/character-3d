"""Independent sculpt targets in source vertex order. No destructive edits to the master."""

from dataclasses import replace
from collections import defaultdict

import numpy as np
from scipy.sparse.csgraph import dijkstra

from .designer_face import _guard, _blink
from .validation import fields, require, vec

_MODES = ("move", "smooth", "inflate", "flatten", "pinch", "relax")


def _seams(scene):
    """Protect coincident boundaries shared by separately skinned parts."""
    seams = defaultdict(set)
    for name, p in scene.items():
        o = p.origin or {}
        for link in o.get("_shared", []):
            if link["part"] in scene:
                for here, there in link["pairs"]:
                    seams[name].add(here)
                    seams[link["part"]].add(there)
    if "head" in scene and "body" in scene:
        for name in ("head", "body"):
            o = scene[name].origin or {}
            seams[name].update(o.get("rings", {}).get("neck", ()))
    return seams


def catalog(scene):
    seams = _seams(scene)
    return dict(
        parts=[
            dict(name=n, vertices=len(p.v), triangles=len(p.f), seams=sorted(seams[n]),
                 wardrobe="_wardrobe" in (p.origin or {}))
            for n, p in scene.items()
            if not p.locked and p.guide is None
        ],
        modes=list(_MODES),
        limits=dict(weight=[-100, 100], radius=[0.25, 180], distance=25),
    )


def brush(p, stroke, adjacent, prior=None):
    fields(stroke, "vertex radius delta mirror mode strength")
    index, radius = stroke.get("vertex"), stroke.get("radius")
    mode = stroke.get("mode", "move")
    strength = stroke.get("strength", 1)
    require(
        mode in _MODES and type(index) is int and 0 <= index < len(p.v),
        "控制点或笔刷无效",
    )
    require(type(radius) in (float, int) and 0.25 <= radius <= 180, "笔刷半径应为 0.25 到 180 mm")
    require(type(strength) in (float, int) and -1 <= strength <= 1, "笔刷力度超出范围")
    require(type(stroke.get("mirror", False)) is bool, "镜像开关需要布尔值")
    movement = vec(stroke.get("delta", [0.0, 0.0, 0.0])).copy()
    require(np.linalg.norm(movement) <= 25, "单次拖动最多 25 mm")
    centers = [(index, movement)]
    if stroke.get("mirror"):
        opposite = p.v[index].copy()
        origin = p.origin or {}
        center = origin.get("_designer_head", {}).get("origin")
        if center is None:
            center = origin.get("_anatomy", {}).get("center_mm")
        if center is None and origin.get("region") in ("face", "body"):
            center = origin.get("offset_mm")
        opposite[0] = (2 * center[0] if center is not None else sum(p.bounds[:, 0])) - opposite[0]
        target = int(np.argmin(np.linalg.norm(p.v - opposite, axis=1)))
        if target != index:
            centers.append((target, movement * [-1, 1, 1]))
        else:
            movement[0] = 0
    # Distance on the connected surface avoids dragging a nearby eye or the other lip.
    result = np.zeros_like(p.v)
    total = np.zeros((len(p.v), 1))
    # Smooth the actual shape reached within this layer, not the same
    # unmodified mean on every pass. Radius and centers stay in rest space.
    local_points = p.v + prior if prior is not None and mode in ("smooth", "flatten", "relax") else p.v
    for vertex, shift in centers:
        dist = dijkstra(p.graph, directed=False, indices=vertex, limit=radius)
        ids = np.flatnonzero(dist < radius)
        mask = (1.0 - (dist[ids, None] / radius) ** 2) ** 3
        total[ids] += mask
        if mode == "move":
            delta = shift
        elif mode == "inflate":
            delta = p.normals[ids] * min(5.0, radius * 0.22)
        elif mode == "flatten":
            normal = p.normals[vertex]
            delta = -np.outer((local_points[ids] - local_points[vertex]) @ normal, normal)
        elif mode == "pinch":
            d = p.v[vertex] - p.v[ids]
            delta = .45 * (d - p.normals[ids] * np.sum(p.normals[ids] * d, axis=1, keepdims=True))
        else:
            local = adjacent[ids]
            average = (local @ local_points) / np.maximum(local.sum(axis=1).A, 1.0)
            delta = average - local_points[ids]
            if mode == "relax":
                delta -= p.normals[ids] * np.sum(p.normals[ids] * delta, axis=1, keepdims=True)
        result[ids] += strength * mask * delta
    return result / np.maximum(total, 1)


def _effective_weights(items, weights):
    active, result = set(), {}

    def evaluate(key):
        require(key not in active, "组合修正不能互相循环依赖", "cycle", target=key)
        if key in result:
            return result[key]
        active.add(key)
        value = weights[key]
        parents = items[key].get("drivers", [])
        require(isinstance(parents, list) and all(isinstance(k, str) and k in items for k in parents)
                and len(set(parents)) == len(parents), "修正图层依赖无效")
        for parent in parents:
            value *= max(0, evaluate(parent))
        result[key] = value
        active.remove(key)
        return value

    for key in items:
        evaluate(key)
    return result


def _protection(p, item, seams):
    protected = item.get("protected", [])
    require(isinstance(protected, list)
            and all(type(i) is int and 0 <= i < len(p.v) for i in protected),
            "保护区顶点无效", "topology", part=p.name)
    guard = item.get("protectSeams", True)
    radius = item.get("feather", 3.)
    require(type(guard) is bool and type(radius) in (int, float) and 0 <= radius <= 30,
            "接缝保护开关或羽化距离无效")
    if not protected and not (seams and guard):
        return None
    mask = np.ones(len(p.v))
    if protected:
        mask[protected] = 0
        if radius:
            distance = dijkstra(p.graph, directed=False, indices=protected, limit=radius, min_only=True)
            t = np.minimum(1., distance / radius)
            mask = t * t * (3 - 2 * t)
    if guard:
        mask[list(seams)] = 0
    return mask[:, None]


def _condition(p, offset, movable):
    """Keep thin triangles from folding under a nonuniform brush field.

    A triangle translated as a unit keeps its normal. Where a brush starts
    reversing one, relax *only* the differences between its three offsets.
    Never displace an untouched or protected vertex. The final mesh still
    passes through the same strict fold check as any imported target.
    """
    f = p.f[movable[p.f].any(axis=1)]
    if not len(f):
        return
    a, b, c = p.v[f].transpose(1, 0, 2)
    u, v = b-a, c-a
    normal = np.cross(u, v)
    area2 = np.einsum("ij,ij->i", normal, normal)
    valid = area2 > (np.ptp(p.v, axis=0).max() ** 2 * 1.e-8)**2
    for _ in range(16):
        x, y, z = offset[f].transpose(1, 0, 2)
        new = np.cross(u + y - x, v + z - x)
        bad = valid & (np.einsum("ij,ij->i", normal, new) < .12 * area2)
        if not bad.any():
            return
        faces = f[bad]
        # A fixed endpoint has priority at a brush edge or a protected seam.
        rigid = ~movable[faces]
        t = np.where(rigid.any(1, keepdims=True), rigid, True).astype(float)
        mean = np.einsum("ij,ijk->ik", t, offset[faces]) / t.sum(1, keepdims=True)
        ids, inverse = np.unique(faces.ravel(), return_inverse=True)
        target = np.zeros((len(ids), 3))
        np.add.at(target, inverse, np.repeat(mean, 3, axis=0))
        target /= np.bincount(inverse)[:, None]
        live = movable[ids]
        offset[ids[live]] += .84 * (target[live] - offset[ids[live]])


def apply(scene, config):
    fields(config, "targets enabled")
    targets = config.get("targets", [])
    require(isinstance(targets, list) and len(targets) <= 128, "需要至多 128 个修形图层")
    output = dict(scene)
    graphs, weights = {}, {}
    seams = _seams(scene)
    pending = defaultdict(list)
    for item in targets:
        fields(item, "id label part count weight enabled strokes deltas drivers protected feather protectSeams")
        key, owner, weight = item.get("id"), item.get("part"), item.get("weight", 100)
        require(isinstance(key, str) and key and key not in weights, "修形图层名称重复或无效")
        require(
            isinstance(owner, str) and owner in scene and not scene[owner].locked and scene[owner].guide is None,
            "修形部件不存在、已锁定或必须通过发束修改",
            "mapping",
            part=owner,
        )
        require(type(weight) in (float, int) and -100 <= weight <= 100, "图层强度超出范围")
        weights[key] = weight / 100 if item.get("enabled", True) and config.get("enabled", True) else 0.0
        p = scene[owner]
        require(
            item.get("count", len(p.v)) == len(p.v),
            "导入形态与当前部件顶点数量不同",
            "topology",
            part=owner,
        )
        pending[owner].append(item)
    weights = _effective_weights({item["id"]: item for item in targets}, weights)
    for name, entries in pending.items():
        p = scene[name]
        combined = np.zeros_like(p.v)
        for item in entries:
            weight = weights[item["id"]]
            mask = _protection(p, item, seams[name])
            if not weight:
                continue
            offset = np.zeros_like(p.v)
            raw = item.get("deltas", [])
            if raw:
                require(isinstance(raw, list) and all(isinstance(v, list) and len(v) == 4 and
                        all(type(x) in (float, int) for x in v) for v in raw), "形态目标应使用四列数值")
                delta = np.asarray(raw, dtype=float)
                require(
                    delta.ndim == 2 and delta.shape[1] == 4 and np.isfinite(delta).all(),
                    "形态目标应为 [顶点编号, X, Y, Z] 毫米增量",
                )
                ids = delta[:, 0].astype(int)
                require(
                    np.array_equal(ids, delta[:, 0])
                    and ids.min() >= 0
                    and ids.max() < len(p.v)
                    and len(np.unique(ids)) == len(ids),
                    "形态目标顶点重复或越界",
                )
                offset[ids] = delta[:, 1:]
            strokes = item.get("strokes", [])
            require(isinstance(strokes, list) and len(strokes) <= 1024, "单层笔触不能超过 1024 条")
            if strokes and name not in graphs:
                graph = p.graph + p.graph.T
                graph.data.fill(1.0)
                graphs[name] = graph
            for stroke in strokes:
                offset += brush(p, stroke, graphs[name], offset)
            if mask is not None:
                offset *= mask
            if strokes:
                movable = np.any(offset != 0, axis=1)
                if raw:
                    movable[ids] = False
                _condition(p, offset, movable)
            combined += weight * offset
        if np.any(combined):
            frames = p.morphs
            if frames is not None and (p.origin or {}).get("region") == "face":
                frames = _blink(p, combined)
            out = replace(p, v=p.v + combined, shading=None, morphs=frames)
            _guard(p, out, limit=max(25.0, float(np.ptp(p.v, axis=0).max()) * 0.12))
            output[name] = out
    return output


def sparse(baseline, values, recipe, target):
    """Bake a single layer at full strength in Form3D's original vertex ordering."""
    from . import designer_face, designer_hair

    local = {k: v for k, v in values.items() if k != "body.scale"}
    scene = designer_hair.deform(designer_face.deform(baseline, local), local)
    item = next((t for t in recipe.get("sculpt", {}).get("targets", []) if t["id"] == target), None)
    require(item, "修形图层不存在")
    owner = item["part"]
    result = apply(scene, {"targets": [dict(item, enabled=True, drivers=[], weight=100)]})
    delta = result[owner].v - scene[owner].v
    return dict(
        part=owner,
        count=len(delta),
        deltas=[[int(i), *delta[i].tolist()] for i in np.flatnonzero(np.linalg.norm(delta, axis=1) > 1e-6)],
    )
