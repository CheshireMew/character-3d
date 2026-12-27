"""Geometry and projection checks on the exact static asset delivered to glTF."""

import igl
import numpy as np
from igl.copyleft import cgal

from .geometry import basis, require
from .hair_solid import collision
from .strand_cards import resample


def merged(meshes):
    v = np.concatenate([m.v for m in meshes])
    f = np.concatenate([m.f + i for m, i in zip(meshes, np.cumsum([0] + [len(m.v) for m in meshes[:-1]]))])
    return v, f


def rays(m):
    tree = igl.AABB()
    tree.init(m.v, m.f)
    return tree


def measure_order(model, hair, center):
    # Look for an actual shared footprint near the annotated crossing.
    # Don't report a match when the lobes never overlap in this projection.
    meshes = {m.key: m for m in hair}
    bvh = {k: rays(m) for k, m in meshes.items()}
    tests = []
    uv = np.mgrid[-14:15, -14:15].reshape(2, -1).T
    d = np.linalg.norm(uv, axis=1)
    uv = uv[np.argsort(d)[np.sort(d) <= 14]]
    for item in model.contacts:
        vid = item["over"][0]
        angle, cx, cy, scale = model.cameras[vid]
        a, b = [model.owner.get(item[tag]) for tag in ("over", "under")]
        result = {**item, "mapped": [a, b], "status": "unresolved"}
        if a and b and a != b:
            axes = basis(angle)
            xy = (np.array(item["at"]) - [cx, cy]) * [1, -1] / scale
            origins = center + (xy + uv) @ axes[:2] + axes[2] * 350.0
            dirs = np.tile(-axes[2], (len(uv), 1))

            def sample(name, origins=origins, dirs=dirs):
                m = meshes[name]
                return bvh[name].intersect_ray_first(m.v, m.f, origins, dirs)[:2]

            f, t = sample(a)
            g, s = sample(b)
            valid = np.flatnonzero((f >= 0) & (g >= 0))
            if len(valid):
                gap = float(np.median((s - t)[valid[:9]]))
                result.update(status="matched" if gap > 0 else "reversed", gap_mm=round(gap, 3))
            else:
                result["status"] = "no_overlap"
        tests.append(result)
    return tests


def audit(model, hair, parts, center):
    v, f = merged(hair)
    require(np.isfinite(v).all(), "出现无效顶点")
    pairs = collision(hair)
    other, idx = merged(parts)
    hit = cgal.intersect_other(v, f, other, idx, detect_only=True)[0]
    offsets = np.cumsum([len(m.f) for m in parts])
    obstacles = sorted({parts[np.searchsorted(offsets, j, side="right")].key for j in hit[:, 1]})
    family = [a for a in model.locks.values() if a.parent]
    check = measure_order(model, hair, center)
    # Cast outward through the upper hemisphere, including the part.
    angle, height = np.meshgrid(np.arange(0, 360, 4) * np.pi / 180, np.linspace(0.44, 1.0, 18))
    r = np.sqrt(1 - height**2)
    direction = np.stack([r * np.sin(angle), -1.17 * r * np.cos(angle), 1.225 * height], axis=-1).reshape(
        -1, 3
    )
    origins = np.tile(center, (len(direction), 1))

    def coverage(V, F):
        bvh = igl.AABB()
        bvh.init(V, F)
        hits = bvh.intersect_ray_first(V, F, origins, direction)[0]
        return hits >= 0

    base = next(m for m in parts if m.key == "Scalp")
    visible = coverage(v, f)
    covered = visible | coverage(base.v, base.f)
    errors = {}
    by_view = {}
    for vid in model.views:
        projected = {m.key: (model.locks[m.key].points.mean(1) @ model.projection(vid).T) for m in hair}
        values = []
        for obs, k in model.owner.items():
            if obs[0] != vid:
                continue
            curve = resample(projected[k], 41)
            goal = resample(model.uv[obs], 41)
            distances = np.linalg.norm(curve[:, None] - goal[None, :], axis=-1).min(0)
            value = float(np.median(distances) * model.cameras[vid][3])
            errors[obs] = round(value, 1)
            values.append(value)
        by_view[vid] = {
            "assigned": len(values),
            "median_guide_error_px": round(float(np.median(values)), 1),
        }
    return (
        {
            "locks": len(hair),
            "triangles": len(f),
            "branches": len(family),
            "max_branch_gap_mm": round(max(a.gap for a in family), 4),
            "assigned": len(model.owner),
            "observations": len(model.info),
            "hair_triangle_intersections": len(pairs),
            "obstacle_triangle_intersections": len(hit),
            "obstacles_hit": obstacles,
            "crown_rays": len(visible),
            "covered": int(covered.sum()),
            "covered_by_locks": int(visible.sum()),
            "constraints_used": len(model.honored),
            "projected_contacts": {
                tag: sum(c["status"] == tag for c in check)
                for tag in ("matched", "reversed", "no_overlap", "unresolved")
            },
            "by_view": by_view,
        },
        check,
        errors,
    )
