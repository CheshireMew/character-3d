"""Restore an annotated occlusion at its original ray without relabelling geometry."""

from collections import Counter
from dataclasses import replace

import numpy as np
from igl.copyleft import cgal

from ..geometry import basis
from ..hair.rays import first_depth, foreground, ray_directions
from ..reconstruction_check import measure_order
from ..reconstruction_data import counts
from ..validation import fields, positive, require, vec
from .deform import unit
from .hair_intersections import exact

OPTIONS = "source | parts cameras center_mm marks [limit_mm radius_mm max_stretch passes details]"
SETTINGS = "limit_mm radius_mm max_stretch passes details"


def projection_gap(p, xy, axes):
    """Minimum displacement to reach a ray, ignoring depth, strain and other surfaces."""
    uvw = (p.v @ axes[:2].T - xy)[p.f]
    diff = np.roll(uvw, -1, axis=1) - uvw
    cross = uvw[:, :, 0] * diff[:, :, 1] - uvw[:, :, 1] * diff[:, :, 0]
    if np.any((cross.min(axis=1) > 0) | (cross.max(axis=1) < 0)):
        return 0.0
    norm = (diff**2).sum(axis=2)
    t = np.clip(-(diff * uvw).sum(axis=2) / np.maximum(norm, 1e-30), 0, 1)
    return float(np.sqrt(((uvw + diff * t[:, :, None]) ** 2).sum(axis=2).min()))


def lower_bounds(scene, rows, marks, cameras, center, limit):
    # A displaced point on a triangle is a convex combination of its displaced
    # corners. If none of the triangles can reach a ray, no local solve can help.
    result = {}
    for i, (row, mark) in enumerate(zip(rows, marks)):
        if row["at_mark"] != "no_overlap":
            continue
        angle, cx, cy, scale = cameras[mark.get("view", row["over"][0])]
        axes = basis(angle)
        xy = (np.asarray(mark["at"]) - [cx, cy]) * [1, -1] / scale + axes[:2] @ center
        gaps = {k: projection_gap(scene[k], xy, axes) for k in row["missing_at_mark"]}
        if max(gaps.values()) > limit + 1.0e-7:
            result[i] = gaps
    return result


def candidate(scene, row, axes, scale, center, cx, cy, limit, reach, *, joint=False):
    """Locate the nearest ray that sees both surfaces in the right order."""
    xy = (np.asarray(row["at"]) - [cx, cy]) * [1, -1] / scale
    step = max(0.25, limit / 38) if joint else max(0.35, limit / 25)
    size = int(np.floor(limit / step))
    uv = np.mgrid[-size : size + 1, -size : size + 1].reshape(2, -1).T * step
    d = np.linalg.norm(uv, axis=1)
    uv = uv[np.argsort(d)[np.sort(d) <= limit]]
    origin = center + (uv + xy) @ axes[:2] + axes[2] * reach
    ray = ray_directions(-axes[2], len(uv))
    a, b = row["mapped"]
    f = first_depth(scene[a], origin, ray)
    g = first_depth(scene[b], origin, ray)
    ids = np.flatnonzero(np.isfinite(g) & (f < g - 1.0e-5))
    if len(ids) and not joint:
        owners, tied = foreground(scene, origin[ids], ray[ids])
        hits = ids[(owners == a) & ~tied]
        if len(hits):
            i = hits[0]
            if i:
                return [
                    (
                        None,
                        origin[i] + f[i] * ray[i],
                        origin[i] + g[i] * ray[i],
                        -uv[i] @ axes[:2],
                    )
                ]
    # No existing common ray. Try bringing independent silhouettes to the
    # same ray only when the two sampled depths already have the correct order.
    front = np.flatnonzero(np.isfinite(f))
    back = np.flatnonzero(np.isfinite(g))
    if len(front) and len(back):
        owners, tied = foreground(scene, origin[front], ray[front])
        visible = front[(owners == a) & ~tied]
        if not len(visible):
            return None
        i, j = visible[0], back[0]
        if joint:
            # Select a feasible depth pair, not necessarily the two closest
            # silhouettes. Prefer motions that translate both layers together.
            best = np.inf
            deepest = np.maximum.accumulate(g[back])
            for u in visible[:: max(1, len(visible) // 100)]:
                start = np.searchsorted(deepest, f[u] + 1.0e-5)
                if start >= len(back):
                    continue
                choices = back[start:]
                choices = choices[g[choices] > f[u] + 1.0e-5]
                if not len(choices):
                    continue
                score = (
                    np.linalg.norm(uv[choices], axis=1)
                    + np.linalg.norm(uv[u])
                    + np.linalg.norm(uv[choices] - uv[u], axis=1)
                    * (0.55 + 5 / (1 + g[choices] - f[u]))
                )
                index = score.argmin()
                if score[index] < best:
                    best = score[index]
                    i, j = u, choices[index]
            if not np.isfinite(best):
                return None
        if f[i] >= g[j] - 1.0e-5:
            return None
        return [
            (name, origin[k] + z * ray[k], origin[k] + z * ray[k], -uv[k] @ axes[:2])
            for name, k, z in ((a, i, f[i]), (b, j, g[j]))
            if k or joint
        ]
    return None


def anchor_hits(scene, marks, rows, cameras, center, reach):
    anchors = []
    for m, r in zip(marks, rows):
        if not exact(r):
            continue
        angle, cx, cy, scale = cameras[m.get("view", r["over"][0])]
        axes = basis(angle)
        xy = (np.asarray(m["at"]) - [cx, cy]) * [1, -1] / scale
        origin = (center + xy @ axes[:2] + axes[2] * reach)[None]
        ray = ray_directions(-axes[2], 1)
        for name in r["mapped"]:
            anchors.append(
                origin[0] + first_depth(scene[name], origin, ray)[0] * ray[0]
            )
    return np.asarray(anchors).reshape(-1, 3)


def linked_trial(scene, initial, probe, fixed, radius, limit, stretch, cache, softness):
    """Interpolate both target displacements in 3-D, pinning earlier visible crossings."""
    from scipy.spatial.distance import cdist

    from .hair_field import move

    pins = np.array([m[1] for m in probe])
    shifts = np.array([m[3] for m in probe])
    active = fixed[cdist(fixed, pins).min(1) < radius]
    nodes = np.vstack([pins, active])

    def weights(x):
        t = np.clip(cdist(x, nodes) / radius, 0.0, 1.0)
        return (1.0 - t) ** 3 * (1.0 + 3.0 * t)

    rhs = np.zeros_like(nodes)
    rhs[: len(pins)] = shifts
    diagonal = np.full(len(nodes), 1.0e-6)
    diagonal[len(pins) :] += softness
    coeff = np.linalg.solve(weights(nodes) + np.diag(diagonal), rhs)
    lo, hi = nodes.min(0) - radius, nodes.max(0) + radius
    updated = {}
    for k, (i, j, rest) in cache.items():
        p = scene[k]
        if (p.bounds[1] < lo).any() or (p.bounds[0] > hi).any():
            continue
        delta = weights(p.v) @ coeff
        if np.max(abs(delta)) < 1.0e-10:
            continue
        xyz = p.v + delta
        if np.linalg.norm(xyz - initial[k].v, axis=1).max() > limit + 1.0e-8:
            return None, "limit"
        if (
            abs(np.linalg.norm(xyz[i] - xyz[j], axis=1) - rest)
            > stretch * rest + 1.0e-8
        ).any():
            return None, "stretch"
        updated[k] = move(p, xyz)
    if not updated:
        return None, "locked"
    return {**scene, **updated}, None


def trial(scene, initial, names, first, last, move, radius, limit, stretch, cache):
    direction = unit(last - first)
    depth = float(np.linalg.norm(last - first))
    updates = {}
    # Equal translations across the entry and exit surfaces preserve their order.
    # A compact falloff moves neighbouring geometry instead of slicing through it.
    lo = np.minimum(first, last) - radius
    hi = np.maximum(first, last) + radius
    for name in names:
        p = scene[name]
        if (p.bounds[1] < lo).any() or (p.bounds[0] > hi).any():
            continue
        d = p.v - first
        closest = d - np.clip(d @ direction, 0, depth)[:, None] * direction
        dist = np.linalg.norm(closest, axis=1)
        t = np.clip(
            (dist - min(3.0, radius * 0.16)) / (radius - min(3.0, radius * 0.16)), 0, 1
        )
        gain = (1 - t) ** 2 * (1 + 2 * t)
        if not np.any(gain > 0):
            continue
        v = p.v + gain[:, None] * move
        base = initial[name]
        if np.linalg.norm(v - base.v, axis=1).max() > limit + 1.0e-8:
            return None, "limit"
        i, j, rest = cache[name]
        strain = np.abs(np.linalg.norm(v[i] - v[j], axis=1) - rest)
        if np.any(strain > stretch * rest + 1.0e-8):
            return None, "stretch"
        shading = p.shading
        if shading is not None:
            # Covectors follow the inverse transpose of the displacement Jacobian.
            slope = -6 * t * (1 - t) / (radius - min(3.0, radius * 0.16))
            grad = unit(closest) * slope[:, None]
            shading = unit(
                shading - grad * ((shading @ move) / (1 + grad @ move))[:, None]
            )
        updates[name] = replace(p, v=v, shading=shading)
    if not updates:
        return None, "locked"
    return {**scene, **updates}, None


def clear(before, after):
    """Run one exact check over affected faces and their possible contacts."""
    changes = {
        k: np.any(p.v != before[k].v, axis=1)[p.f].any(1)
        for k, p in after.items()
        if p is not before[k]
    }
    block = np.vstack(
        [after[k].v[after[k].f[mask].ravel()] for k, mask in changes.items()]
    )
    if not len(block):
        return False
    lo, hi = block.min(0), block.max(0)
    vertices, faces, active = [], [], []
    n = 0
    for k, p in after.items():
        if (p.bounds[1] < lo).any() or (p.bounds[0] > hi).any():
            continue
        xyz = p.v[p.f]
        mask = ((xyz.max(1) >= lo) & (xyz.min(1) <= hi)).all(1)
        if not mask.any():
            continue
        keep, index = np.unique(p.f[mask], return_inverse=True)
        vertices.append(p.v[keep])
        faces.append(index.reshape(-1, 3) + n)
        n += len(keep)
        active.append(changes[k][mask] if k in changes else np.zeros(mask.sum(), bool))
    hits = cgal.remesh_self_intersections(
        np.vstack(vertices), np.vstack(faces), True, False
    )[2]
    return not (len(hits) and np.concatenate(active)[hits].any())


def solve(scene, parts, cameras, center, marks, params, owners=None, *, reference=None):
    fields(params, SETTINGS)
    require(
        marks and parts and set(parts) <= scene.keys(), "需要标记及有效的可编辑部件"
    )
    names = sorted(set(parts))
    limit = positive(params.get("limit_mm", 8.0), "limit_mm")
    radius = positive(params.get("radius_mm", 32.0), "radius_mm")
    stretch = positive(params.get("max_stretch", 0.32), "max_stretch")
    passes = params.get("passes", 1)
    require(type(passes) is int and 0 <= passes <= 12, "passes 应在 0 到 12 之间")
    require(radius > 2 * limit, "影响半径须大于位移上限的两倍")
    center = vec(center)
    reach = max(
        410.0,
        max(
            float(np.max(np.linalg.norm(p.bounds - center, axis=1)))
            for p in scene.values()
        )
        * 2
        + limit,
    )
    mapping = owners if owners is not None else {k: k for k in scene}
    for m in marks:
        view = m.get("view", m["over"][0])
        require(
            view in cameras and len(cameras[view]) == 4 and cameras[view][3] > 0,
            "缺少有效机位",
        )
        vec(m["at"], 2)
        if owners is None:
            fields(m, "over under at view")
            require(
                m["over"] in scene and m["under"] in scene and m["over"] != m["under"],
                "遮挡标记需要两个不同部件",
            )

    def evaluate(s):
        return measure_order(cameras, mapping, marks, s, center, reach=reach)

    before = rows = evaluate(scene)
    coupled = reference is not None
    reference = scene if reference is None else reference
    beyond = lower_bounds(reference, before, marks, cameras, center, limit)
    current = scene
    cache = {}
    for k in names:
        p = scene[k]
        require(
            not passes
            or (
                not p.locked
                and p.guide is None
                and not (p.origin or {}).get("_surface_owner")
                and not (p.origin or {}).get("_surface_stack")
            ),
            "只能移动未锁定的独立网格",
            "locked",
            part=k,
        )
        if not passes:
            continue
        base = reference[k]
        i, j = base.graph.nonzero()
        cache[k] = i, j, np.linalg.norm(base.v[i] - base.v[j], axis=1)
    actions = []
    rejected = Counter()
    for attempt in range(passes):
        queue = []
        joint = coupled and attempt >= 2
        fixed = (
            anchor_hits(current, marks, rows, cameras, center, reach) if joint else None
        )
        for i, row in enumerate(rows):
            if i in beyond or exact(row) or row["at_mark"] == "unresolved":
                continue
            kind = marks[i].get("view", row["over"][0])
            angle, cx, cy, scale = cameras[kind]
            axes = basis(angle)
            config = (axes, scale, center, cx, cy, limit, reach)
            probe = candidate(current, row, *config, joint=joint)
            if not probe:
                rejected["no_local_overlap"] += 1
                continue
            queue.append(
                (max(np.linalg.norm(item[3]) for item in probe), i, config, probe)
            )
        start = len(actions)
        for distance, i, config, original_probe in sorted(queue):
            if exact(rows[i]):
                continue
            probe = (
                original_probe
                if start == len(actions)
                else candidate(current, rows[i], *config, joint=joint)
            )
            if not probe:
                continue
            updated = current
            radii = []
            if joint:
                # A landmark may move within its original visible patch. Soften
                # positional pins on subsequent passes but always retest visibility.
                softness = (0.0, 0.18, 1.0, 0.03)[(attempt - 2) % 4]
                span = (
                    radius
                    if attempt != 5
                    else min(radius, max(radius * 0.4, distance * 2.0 / stretch))
                )
                radii = [span] * len(probe)
                updated, issue = linked_trial(
                    current,
                    reference,
                    probe,
                    fixed,
                    span,
                    limit,
                    stretch,
                    cache,
                    softness,
                )
            for name, first, last, move in [] if joint else probe:
                if name is not None and name not in cache:
                    issue = "locked"
                    break
                local_radius = radius
                if attempt:
                    # A narrower field preserves more neighbouring landmarks.
                    # Carry adjacent surfaces too, to avoid slicing through them.
                    distance = np.linalg.norm(move)
                    local_radius = min(
                        radius,
                        max(0.2 * radius, 2.2 * distance, 1.85 * distance / stretch),
                    )
                    name = None
                radii.append(float(local_radius))
                updated, issue = trial(
                    updated,
                    reference,
                    [name] if name is not None else names,
                    first,
                    last,
                    move,
                    local_radius,
                    limit,
                    stretch,
                    cache,
                )
                if issue:
                    break
            if issue:
                rejected[issue] += 1
                continue
            local = measure_order(
                cameras, mapping, [marks[i]], updated, center, reach=reach
            )[0]
            if not exact(local):
                rejected["still_obscured"] += 1
                continue
            test = evaluate(updated)
            if not exact(test[i]) or any(
                (a["at_mark"] == "visible" and b["at_mark"] != "visible")
                or (a["status"] == "matched" and b["status"] != "matched")
                for a, b in zip(rows, test)
            ):
                rejected["lost_evidence"] += 1
                continue
            if coupled:
                from .fabric_finish import inversions

                if any(
                    len(inversions(reference[k], updated[k].v))
                    for k in names
                    if updated[k] is not current[k]
                ):
                    rejected["inversion"] += 1
                    continue
            if not clear(current, updated):
                rejected["contact"] += 1
                continue
            current, rows = updated, test
            if joint:
                fixed = anchor_hits(current, marks, rows, cameras, center, reach)
            actions.append(
                dict(
                    mark=i,
                    fields=[
                        dict(
                            part=None if attempt else n,
                            from_mm=a.tolist(),
                            to_mm=b.tolist(),
                            delta_mm=d.tolist(),
                            radius_mm=r,
                        )
                        for (n, a, b, d), r in zip(probe, radii)
                    ],
                )
            )
        if (
            len(actions) == start
            and (attempt or not queue)
            and not (coupled and attempt < 5)
        ):
            break
    changes = {
        k: float(np.linalg.norm(current[k].v - scene[k].v, axis=1).max())
        for k in names
        if current[k] is not scene[k]
    }
    report = dict(
        before=counts(before),
        after=counts(rows),
        gained=[
            i for i, (a, b) in enumerate(zip(before, rows)) if exact(b) and not exact(a)
        ],
        lost=[
            i for i, (a, b) in enumerate(zip(before, rows)) if exact(a) and not exact(b)
        ],
        moved_mm=changes,
        beyond_limit=[dict(mark=i, minimum_mm=d) for i, d in beyond.items()],
        actions=actions,
        rejected=dict(rejected),
    )
    if params.get("details"):
        report["marks"] = rows
    return current, report


def apply(ctx, row):
    fields(row, "kind source parts cameras center_mm marks " + SETTINGS)
    ctx.reads.update(ctx.scene)
    if "source" in row:
        from ..reconstruction_data import manifest

        info = manifest(row["source"])
        require(
            not {"marks", "center_mm", "cameras"} & row.keys(),
            "使用来源时请沿用同一套机位和标记",
        )
        require(
            set(info["locks"]) <= ctx.scene.keys(), "当前场景没有对应发束", "mapping"
        )
        ctx.scene, report = solve(
            ctx.scene,
            row.get("parts", list(info["locks"])),
            info["cameras"],
            info["head_center_mm"],
            info["projected_contacts"],
            {k: v for k, v in row.items() if k in SETTINGS.split()},
            info["observations"],
        )
        return report
    ctx.scene, report = solve(
        ctx.scene,
        row["parts"],
        row["cameras"],
        row["center_mm"],
        row["marks"],
        {k: v for k, v in row.items() if k in SETTINGS.split()},
    )
    return report
