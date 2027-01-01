"""Measure selected geometry in model space. No camera deformation or auto-fitting."""

import numpy as np

from .character import vertex
from .geometry import basis
from .validation import fields, require
from .topology import same_topology

SCHEMA = {
    "front": "part vertices [max_shift_mm] against base revision, XZ orthographic",
    "root": "part vertices against [faces max_gap_mm] ordered root samples to triangles",
    "curve": "part vertices [views max_turn_deg] ordered 3D and camera projections",
    "plumb": "pivot tip [max_tilt_deg] each endpoint {part, vertices}, global -Z",
}


def samples(scene, spec, minimum=1):
    name = spec["part"]
    require(name in scene, "检查对象不存在", part=name)
    p, ids = scene[name], spec["vertices"]
    require(
        isinstance(ids, list)
        and len(ids) >= minimum
        and all(type(i) is int for i in ids)
        and len(ids) == len(set(ids)),
        "请按顺序给出不重复的采样顶点",
        part=name,
    )
    return p, np.array([vertex(p, i) for i in ids])


def limit(row, spec, key, value):
    if key in spec:
        threshold = spec[key]
        require(
            type(threshold) in (float, int)
            and np.isfinite(threshold)
            and 0 <= threshold
            and (not key.endswith("_deg") or threshold <= 180),
            "检查限值无效",
            field=key,
        )
        row["limit"] = threshold
        if value is None or value > threshold + 1.0e-9:
            row["state"] = "fail"


def bend(x, ids):
    edges = np.diff(x, axis=0)
    lengths = np.linalg.norm(edges, axis=1)
    bad = np.flatnonzero(lengths < 1.0e-8)
    if len(bad):
        return {
            "turn_deg": None,
            "collapsed_edges": [[int(ids[i]), int(ids[i + 1])] for i in bad],
        }
    unit = edges / lengths[:, None]
    angles = np.degrees(np.arccos(np.clip((unit[1:] * unit[:-1]).sum(1), -1, 1)))
    i = int(angles.argmax())
    return {"turn_deg": float(angles[i]), "vertex": int(ids[i + 1])}


def check(scene, base, spec):
    kind = spec["kind"]
    require(kind in SCHEMA, "未知的检查类型")
    row = {"kind": kind, "state": "measured"}
    if kind == "plumb":
        fields(spec, "kind pivot tip max_tilt_deg")

        def center(endpoint):
            fields(endpoint, "part vertices")
            p, ids = samples(scene, endpoint)
            return p.v[ids].mean(0)

        delta = center(spec["tip"]) - center(spec["pivot"])
        require(np.linalg.norm(delta) > 1.0e-8, "吊点与下端重合")
        offset = float(np.linalg.norm(delta[:2]))
        row.update(
            side_mm=offset,
            drop_mm=float(-delta[2]),
            tilt_deg=float(np.degrees(np.arctan2(offset, -delta[2]))),
        )
        limit(row, spec, "max_tilt_deg", row["tilt_deg"])
        return row
    p, ids = samples(scene, spec, 3 if kind == "curve" else 1)
    x = p.v[ids]
    row.update(part=p.name, samples=len(ids))
    if kind == "front":
        fields(spec, "kind part vertices max_shift_mm")
        require(
            p.name in base
            and same_topology(p, base[p.name])
            and np.array_equal(p.source_ids, base[p.name].source_ids),
            "保护正面需要同一拓扑和顶点对应，换网格后请改用图像标记",
            "mapping",
        )
        delta = x - base[p.name].v[ids]
        shift = np.linalg.norm(delta[:, [0, 2]], axis=1)
        row.update(
            shift_mm=float(shift.max()),
            vertex=int(ids[shift.argmax()]),
            depth_mm=float(abs(delta[:, 1]).max()),
        )
        limit(row, spec, "max_shift_mm", row["shift_mm"])
    elif kind == "root":
        import igl

        fields(spec, "kind part vertices against faces max_gap_mm")
        target = spec["against"]
        require(
            target in scene and (target != p.name or "faces" in spec),
            "须指定支撑面，同一网格内请限定支撑三角面",
        )
        support = scene[target]
        faces = support.f
        if "faces" in spec:
            keep = spec["faces"]
            require(
                isinstance(keep, list)
                and keep
                and all(type(i) is int and 0 <= i < len(faces) for i in keep),
                "支撑三角面索引无效",
            )
            faces = faces[keep]
        ds, tri, closest = igl.point_mesh_squared_distance(x, support.v, faces)
        i = int(np.argmax(ds))
        j = int(tri[i])
        row.update(
            against=target,
            gap_mm=float(np.sqrt(max(ds[i], 0))),
            vertex=int(ids[i]),
            triangle=spec["faces"][j] if "faces" in spec else j,
            nearest_mm=closest[i].tolist(),
        )
        limit(row, spec, "max_gap_mm", row["gap_mm"])
    else:
        fields(spec, "kind part vertices views max_turn_deg")
        views = spec.get("views", [])
        require(isinstance(views, list), "views 需要视角列表")
        rows = [dict(view="3d", **bend(x, ids))]
        for view in views:
            rows.append(dict(view=view, **bend(x @ basis(view)[:2].T, ids)))
        row["views"] = rows
        turns = [r["turn_deg"] for r in rows if r["turn_deg"] is not None]
        row["turn_deg"] = max(turns) if turns else None
        if len(turns) != len(rows):
            row["state"] = "review"
        limit(row, spec, "max_turn_deg", row["turn_deg"])
    return row


def run(db, q):
    checks = q["checks"]
    require(isinstance(checks, dict) and checks, "请按检查名称给出非空规则")
    rev = q.get("rev", db.head)
    scene = db.scene(rev)
    base = {}
    if any(s.get("kind") == "front" for s in checks.values()):
        require("base" in q, "正面保护需要指定基准修订")
        base = db.scene(q["base"])
    rows = {name: check(scene, base, rule) for name, rule in checks.items()}
    failed = [k for k, r in rows.items() if r["state"] == "fail"]
    review = [k for k, r in rows.items() if r["state"] == "review"]
    return {
        "rev": rev,
        "base": q.get("base"),
        "scope": "static_model_mm",
        "checks": rows,
        "failed": failed,
        "review": review,
        "state": "fail" if failed else "review" if review else "measured",
    }
