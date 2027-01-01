"""Read the unclipped surfaces of a revision or an exported GLB, independent of the viewer."""
import mmap
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

import igl
import numpy as np

from .glb_space import from_world
from .studio.playback import runtime, sample_scene, sample_times, tracks
from .validation import fields, require, vec

REVIEW = dict(
    diagnostic="true for pre-approval project clip measurements only. Non-head candidates default to diagnostics.",
    checks="named objects: kind=self|pair|seam part [against] [bounds_mm] [tolerance_mm for seam]. "
           "Bounds are [[minX,minY,minZ],[maxX,maxY,maxZ]] in the bind pose, Z up.",
    source="rev with optional poses, or glb path. Bind geometry is always checked.",
    clips="[{name,times:[seconds,...]}] or [{name,all_keys:true}]. Otherwise sample extrema and ends.",
    skinning="linear (default) or dual for embedded tracks. No culling, stage patches or cloth simulation.")


@contextmanager
def _source(db, q, names):
    if "glb" not in q:
        rev = q.get("rev", db.head)
        diagnostic = q.get("diagnostic", rev != db.head) if q.get("clips") else False
        if q.get("clips") and not diagnostic:
            from .review import require_project
            require_project(db, rev)
        parts, design = db.scene(rev), db.design(rev)
        yield parts, design, None, {"rev": rev, "diagnostic": diagnostic}
        return
    require("rev" not in q and "poses" not in q, "直接检查 GLB 时使用文件内动作，不混用工程姿势")
    from .glb import GLB
    from .glb_container import container
    from .studio.layers import _surface
    path = Path(q["glb"])
    doc, offset = container(path)
    require(len(doc["buffers"]) == 1 and "uri" not in doc["buffers"][0], "需要自包含的 GLB")
    with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as buf, \
            memoryview(buf)[offset:] as data:
        gl = GLB(doc, data)
        parts = {}
        for name in sorted(names):
            mesh, _ = _surface(gl, name)
            parts[name] = replace(mesh, v=from_world(mesh.v),
                                  source_ids=np.arange(len(mesh.v)),
                                  origin=dict(mesh=name, _runtime=True))
        yield parts, {}, gl, {"glb": str(path)}


def _region(p, box, seam):
    if seam:
        # Find true open edges BEFORE cutting a window. UV splits are not cuffs.
        _, keep, inv = np.unique(p.v, axis=0, return_index=True, return_inverse=True)
        welded = inv.ravel()[p.f]
        edges = igl.boundary_facets(welded)[0]
        rows = keep[edges]
    else:
        rows = p.f
    ids = np.arange(len(rows))
    if box is not None:
        low, high = box
        triangles = p.v[rows]
        ids = np.flatnonzero(((triangles.max(1) >= low) & (triangles.min(1) <= high)).all(1))
    require(len(ids), "指定范围内没有可测的开边" if seam else "指定范围内没有可测的面",
            "miss", part=p.name)
    if seam:
        return ids, rows[ids]
    # Keep topology tied to the bind pose. Two previously separate vertices
    # landing at the same point in an animation must not become neighbours.
    vertices, local = np.unique(rows[ids].ravel(), return_inverse=True)
    _, keep, inv = np.unique(p.v[vertices], axis=0, return_index=True, return_inverse=True)
    return ids, vertices, local.reshape(-1, 3), keep, inv.ravel()


def _surface(v, selection):
    face_ids, vertices, tri, keep, groups = selection
    x = v[vertices]
    if len(keep) != len(vertices):
        # Repeated UV points can come apart under mismatched weights.
        if not np.array_equal(x, x[keep[groups]]):
            _, keep, groups = np.unique(np.column_stack((groups, x)), axis=0,
                                        return_index=True, return_inverse=True)
        x, tri = x[keep], groups.ravel()[tri]
    a, b, c = x[tri].transpose(1, 0, 2)
    valid = np.linalg.norm(np.cross(b-a, c-a), axis=1) > 1.e-10
    return x, tri[valid], face_ids[valid], int((~valid).sum())


def _separation(a, edges, b, other):
    ids = np.unique(edges)
    sq, _, closest = igl.point_mesh_squared_distance(a[ids], b, other)
    idx = int(sq.argmax())
    return dict(gap_mm=float(np.sqrt(sq[idx])), vertex=int(ids[idx]),
                point_mm=a[ids[idx]].tolist(), nearest_mm=closest[idx].tolist())


def _compile(parts, item):
    fields(item, "kind part against bounds_mm tolerance_mm")
    kind, name = item["kind"], item["part"]
    require(kind in ("self", "pair", "seam"), "检查类型应为 self、pair 或 seam")
    require(("against" in item) == (kind != "self") and item.get("against") != name,
            "自交只需一个部件，接缝或相交需两个不同部件")
    require(kind == "seam" or "tolerance_mm" not in item, "只有接缝检查使用 tolerance_mm")
    tol = item.get("tolerance_mm", 0.)
    require(type(tol) in (int, float) and 0 <= tol < np.inf, "接缝容差须为非负毫米数")
    box = None
    if "bounds_mm" in item:
        lo, hi = item["bounds_mm"]
        box = vec(lo), vec(hi)
        require(np.all(box[0] < box[1]), "测量范围上界需大于下界")
    names = [name] if kind == "self" else [name, item["against"]]
    selected = [_region(parts[n], box, kind == "seam") for n in names]

    def inspect(scene):
        coords = [scene[n].v for n in names]
        if kind == "seam":
            a, b = coords
            e, f = [r[1] for r in selected]
            results = [_separation(a, e, b, f), _separation(b, f, a, e)]
            k = int(results[1]["gap_mm"] > results[0]["gap_mm"])
            peak = results[k]["gap_mm"]
            return dict(state="fail" if peak > tol+1.e-7 else "measured",
                        edges=[len(e), len(f)], side=names[k], **results[k])
        from igl.copyleft import cgal
        x, f, src, degenerate = _surface(coords[0], selected[0])
        if kind == "self":
            other = src
            hits = cgal.remesh_self_intersections(x, f, detect_only=True)[2] if len(f) else []
        else:
            y, g, other, invalid = _surface(coords[1], selected[1])
            degenerate += invalid
            hits = cgal.intersect_other(x, f, y, g, detect_only=True)[0] if len(f) and len(g) else []
        result = dict(state="fail" if degenerate or (kind == "self" and len(hits)) else
                      "review" if len(hits) else "measured", triangle_pairs=len(hits), degenerate=degenerate)
        if len(hits):
            i, j = hits[0]
            result["example_faces"] = [int(src[i]), int(other[j])]
        return result
    return inspect


def _schedule(gl, spec):
    if isinstance(spec, str):
        spec = dict(name=spec)
    fields(spec, "name times all_keys")
    keys = spec.get("all_keys", False)
    require(type(keys) is bool and not (keys and "times" in spec), "all_keys 与 times 不能并用")
    if "times" in spec:
        require(isinstance(spec["times"], list) and spec["times"]
                and all(type(t) in (int, float) and np.isfinite(t) for t in spec["times"]),
                "times 需要非空的秒数列表")
    channels = tracks(gl, spec["name"])
    if keys:
        times = np.unique(np.concatenate([s[0] for s in channels.values()])).tolist()
        coverage = "all_key_times"
    else:
        times = sample_times(channels, spec.get("times"))
        coverage = "explicit_times" if "times" in spec else "sampled"
    return spec["name"], channels, times, coverage


def review(db, q):
    require(type(q.get("diagnostic", False)) is bool and
            ("diagnostic" not in q or ("glb" not in q and q.get("clips"))),
            "diagnostic 仅用于工程动作采样，不能作为放行证据")
    checks = q["checks"]
    require(isinstance(checks, dict) and checks and all(isinstance(c, dict) for c in checks.values()),
            "checks 需要至少一个具名检查")
    names = {c[k] for c in checks.values() for k in ("part", "against") if k in c}
    skinning = q.get("skinning", "linear")
    clips, poses = q.get("clips", []), q.get("poses", [])
    require(isinstance(clips, list) and isinstance(poses, list), "clips 和 poses 需要数组")
    require(skinning in ("linear", "dual") and ("skinning" not in q or clips),
            "skinning 仅用于动作轨道，支持 linear 或 dual")
    with _source(db, q, names) as (parts, design, gl, version):
        tests = {k: _compile(parts, spec) for k, spec in checks.items()}
        selected = {k: parts[k] for k in names}
        rank = {"measured": 0, "review": 1, "fail": 2}
        records = {}
        coverage = []
        for label, fn in tests.items():
            rest = fn(selected)
            records[label] = dict(check=checks[label], bind=rest, state=rest["state"], affected=0)

        def record(scene, where):
            for label, fn in tests.items():
                result = fn(scene)
                row = records[label]
                if rank[result["state"]] > rank[row["state"]]:
                    row["state"] = result["state"]
                if result["state"] != "measured":
                    row["affected"] += 1
                    row.setdefault("first", dict(**where, **result))
                def score(r):
                    return rank[r["state"]], r.get("gap_mm", r.get("triangle_pairs", 0)), r.get("degenerate", 0)
                if "worst" not in row or score(result) > score(row["worst"]):
                    row["worst"] = dict(**where, **result)

        if poses:
            from .performance import pose_scene
            require(not any((p.origin or {}).get("_runtime") for p in selected.values()),
                    "保留播放版使用 clips 检查动作")
            for pose in poses:
                record(pose_scene(parts, design, design["poses"][pose]), dict(pose=pose))

        def check_clips(source):
            for spec in clips:
                name, channels, times, mode = _schedule(source, spec)
                coverage.append(dict(clip=name, mode=mode, samples=len(times), skinning=skinning,
                                     first_s=times[0], last_s=times[-1]))
                for t in times:
                    frame = sample_scene(source, selected, channels, t, skinning=skinning)
                    record(frame, dict(clip=name, seconds=t))

        if clips:
            if gl is None:
                with runtime(parts, design) as source:
                    check_clips(source)
            else:
                check_clips(gl)
    return dict(**version, state=max((v["state"] for v in records.values()), key=rank.get),
                checks=records, poses=poses, coverage=coverage,
                scope="bind geometry and requested samples, before viewer masks, stage repairs, shaders or simulation")
