"""Geometry and projection checks on the exact static asset delivered to glTF."""

import igl
import numpy as np
from igl.copyleft import cgal

from .geometry import Part, basis
from .glb_space import millimeters
from .hair_overlap import exposed
from .hair_solid import collision
from .strand_cards import resample
from .validation import require


def merged(meshes):
    v = np.concatenate([m.v for m in meshes])
    f = np.concatenate(
        [
            m.f + i
            for m, i in zip(meshes, np.cumsum([0] + [len(m.v) for m in meshes[:-1]]))
        ]
    )
    return v, f


def measure_order(cameras, owner, contacts, scene, center, *, reach=410.0):
    """Keep the original pair test separate from foreground evidence at the mark."""
    from .hair.rays import first_depth, foreground, ray_directions

    tests = []
    uv = np.mgrid[-14:15, -14:15].reshape(2, -1).T
    d = np.linalg.norm(uv, axis=1)
    uv = uv[np.argsort(d)[np.sort(d) <= 14]]
    probes, origins, directions = [], [], []
    for item in contacts:
        over, under = item["over"], item["under"]
        a, b = owner.get(over), owner.get(under)
        vid = item.get("view",over[0])
        require("view" in item or under[0] == vid, "遮挡标记不在同一机位")
        result = {
            "over": over,
            "under": under,
            "at": item["at"],
            "mapped": [a, b],
            "status": "unresolved",
            "at_mark": "unresolved",
        }
        tests.append(result)
        angle, cx, cy, scale = cameras[vid]
        axes = basis(angle)
        xy = (np.array(item["at"]) - [cx, cy]) * [1, -1] / scale
        src = center + (xy + uv) @ axes[:2] + axes[2] * reach
        ray = ray_directions(-axes[2], len(uv))
        ids = np.empty(0, dtype=int)
        if a and b and a != b:
            front = first_depth(scene[a], src, ray)
            back = first_depth(scene[b], src, ray)
            common = np.isfinite(front) & np.isfinite(back)
            ids = np.flatnonzero(common)[:9]
            if not common[0]:
                result["at_mark"] = "no_overlap"
                result["missing_at_mark"] = [
                    k for k, z in ((a, front[0]), (b, back[0])) if not np.isfinite(z)
                ]
            if len(ids):
                gaps = back[ids] - front[ids]
                gap = float(np.median(gaps))
                result.update(
                    status="matched" if gap > 0 else "reversed", gap_mm=round(gap, 3)
                )
                px = np.asarray(item["at"]) + uv[ids] * [scale, -scale]
                probes.append((len(tests) - 1, gaps, px, ids[0] == 0))
            else:
                result["status"] = "no_overlap"
        # Always query the marked pixel, even if a pair is absent or not assigned.
        samples = np.union1d([0], ids)
        origins.append(src[samples])
        directions.append(ray[samples])

    if not tests:
        return tests
    names, tied = foreground(scene, np.vstack(origins), np.vstack(directions))
    starts = np.cumsum([0] + [len(x) for x in origins])
    for i, row in enumerate(tests):
        row["foremost"] = names[starts[i]]
        row["tied_at_mark"] = bool(tied[starts[i]])
    for i, gaps, px, exact in probes:
        row = tests[i]
        stop = starts[i + 1]
        winner = names[stop - len(gaps) : stop]
        over = row["mapped"][0]
        seen = np.flatnonzero((winner == over) & (gaps > 1e-5))
        row.update(shared_samples=len(gaps), visible_samples=len(seen))
        if len(seen):
            row["nearest_visible_px"] = px[seen[0]].round(3).tolist()
        row["nearest_shared_px"] = px[0].round(3).tolist()
        row["nearest_foremost"] = winner[0]
        if exact:
            if row["tied_at_mark"] or abs(gaps[0]) <= 1e-5:
                row["at_mark"] = "ambiguous"
            elif gaps[0] < 0:
                row["at_mark"] = "reversed"
            else:
                row["at_mark"] = "visible" if winner[0] == over else "hidden"
    return tests


def previous_rings(directory, keys):
    """Read the actual old GLB to avoid reusing measurements made on a mutable input."""
    from pathlib import Path

    from .glb_accessors import BufferData
    from .hair_solid import SIDES, N

    rings = {}
    with (Path(directory) / "Nyxie.glb").open("rb") as source:
        reader = BufferData.from_stream(source)
        glb = reader.d
        for m in glb["meshes"]:
            k = m["name"]
            if k not in keys:
                continue
            attr = m["primitives"][0]["attributes"]["POSITION"]
            spec = glb["accessors"][attr]
            view = glb["bufferViews"][spec["bufferView"]]
            require(
                spec["componentType"] == 5126
                and spec["count"] == ((N - 2) * SIDES + 2)
                and "byteStride" not in view,
                "对照模型没有同样的截面布局",
            )
            v = reader.array(attr)
            rings[k] = recover(millimeters(v))
    require(keys == rings.keys(), "对照模型发束不匹配")
    return rings


def recover(v):
    from .hair_solid import SIDES

    r = v[:-2].reshape(-1, SIDES, 3)
    return np.concatenate(
        (
            np.repeat(v[-2:-1, None, :], SIDES, axis=1),
            r,
            np.repeat(v[-1:, None, :], SIDES, axis=1),
        )
    )


def turns(points):
    """Heading changes in signed degrees on 16 equal arc intervals."""
    d = np.diff(resample(points, 17), axis=0)
    return np.rad2deg(np.diff(np.unwrap(np.arctan2(d[:, 1], d[:, 0]))))


def compare(model, hair, center):
    import json
    from pathlib import Path

    prev = model.job["previous"]
    ref = json.loads((Path(prev) / "Nyxie-3D.json").read_text(encoding="utf8"))
    previous = previous_rings(prev, model.locks.keys())
    current = {m.key: recover(m.v) for m in hair}
    centers = (np.array(ref["head_center_mm"]), center)
    curves = [
        {k: r - c for k, r in items.items()}
        for c, items in zip(centers, (previous, current))
    ]
    views = {}
    for vid in model.views:
        P = model.projection(vid).T
        scale = model.cameras[vid][3]
        err = []
        for obs, k in model.owner.items():
            if obs[0] != vid:
                continue
            goal = resample(model.uv[obs], 41)
            pair = []
            for rings in curves:
                projected = resample(rings[k].mean(1) @ P, 41)
                pair.append(
                    np.median(
                        np.linalg.norm(projected[:, None] - goal[None], axis=2).min(0)
                    )
                    * scale
                )
            err.append(pair)
        views[vid] = {
            "count": len(err),
            "median_px": np.median(err, axis=0).round(1).tolist(),
        }
    angles = {}
    for k, a in model.locks.items():
        if a.mirror:
            continue
        P = model.projection(a.source[0]).T
        ref_turn = turns(model.uv[a.source])
        arr = [
            turns((r[k][:, 0] + r[k][:, r[k].shape[1] // 2]) * 0.5 @ P) for r in curves
        ]
        errors = np.array(arr) - ref_turn
        angles[k] = {
            "max_turn_deg": np.abs([ref_turn, *arr]).max(1).round(2).tolist(),
            "turn_error_deg": np.mean(np.abs(errors), axis=1).round(3).tolist(),
        }
    measured = np.array([a["turn_error_deg"] for a in angles.values()])
    maxima = np.array([a["max_turn_deg"] for a in angles.values()])
    return {
        "views": views,
        "primary_count": len(measured),
        "mean_absolute_turn_error_deg": measured.mean(0).round(2).tolist(),
        "improved": int((measured[:, 1] < measured[:, 0]).sum()),
        "extra_turns_over_15_deg": ((maxima[:, 1:] - maxima[:, :1]) > 15)
        .sum(0)
        .tolist(),
        "per_lock": angles,
    }


def audit(model, hair, parts, center):
    v, f = merged(hair)
    require(np.isfinite(v).all(), "出现无效顶点")
    pairs = collision(hair)
    blocked = exposed(v, f, pairs, len(hair[0].f), model)
    lock_pairs = np.sort(pairs // len(hair[0].f), axis=1)
    hidden = np.unique(lock_pairs[~blocked], axis=0)
    other, idx = merged(parts)
    hit = cgal.intersect_other(v, f, other, idx, detect_only=True)[0]
    offsets = np.cumsum([len(m.f) for m in parts])
    obstacles = sorted(
        {parts[np.searchsorted(offsets, j, side="right")].key for j in hit[:, 1]}
    )
    family = [a for a in model.locks.values() if a.parent]
    scene = {m.key: Part(m.key, m.v.view(), m.f.view()) for m in [*parts, *hair]}
    check = measure_order(model.cameras, model.owner, model.contacts, scene, center)
    # Cast outward through the upper hemisphere, including the part.
    angle, height = np.meshgrid(
        np.arange(0, 360, 4) * np.pi / 180, np.linspace(0.44, 1.0, 18)
    )
    r = np.sqrt(1 - height**2)
    direction = np.stack(
        [r * np.sin(angle), -1.17 * r * np.cos(angle), 1.225 * height], axis=-1
    ).reshape(-1, 3)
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
    axes = {m.key: recover(m.v).mean(1) - center for m in hair}
    for vid in model.views:
        projected = {k: curve @ model.projection(vid).T for k, curve in axes.items()}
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
            "joint_fit": model.clearance,
            "locks": len(hair),
            "triangles": len(f),
            "branches": len(family),
            "max_branch_gap_mm": round(max((a.gap for a in family), default=0.0), 4),
            "assigned": len(model.owner),
            "observations": len(model.info),
            "hair_triangle_intersections": len(pairs),
            "overlap_policy": model.overlap,
            "blocked_intersections": int(blocked.sum()),
            "internal_lock_pairs": [[hair[i].key, hair[j].key] for i, j in hidden],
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
