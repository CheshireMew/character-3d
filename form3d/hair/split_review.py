"""Re-read the final geometry. Geometry continuity is separate from playback and shader tests."""

import re

import igl
import numpy as np

from ..geometry import Part
from ..validation import fields, require, vec
from ..hair_preserve import Coverage
from . import drawing, rebuild, workbench
from .surface_constraints import _volume


def _peak(a, b):
    return float(np.linalg.norm(a - b, axis=-1).max(initial=0))


def _pairs(rows, xyz):
    ids = np.concatenate(rows)
    if not len(ids):
        return {"pairs": 0, "unpaired": 0, "peak_mm": 0.0}
    order = np.argsort(ids, kind="stable")
    _, start, count = np.unique(ids[order], return_index=True, return_counts=True)
    match = start[count == 2]
    points = np.vstack(xyz)
    gap = _peak(points[order[match]], points[order[match + 1], ::-1])
    return {"pairs": len(match), "unpaired": int((count != 2).sum()), "peak_mm": gap}


def audit(source, panels, old_design, design):
    coverage = Coverage(source.v, source.f)
    rows, walls, pieces = [], [], []
    volume, vertices, triangles = 0.0, 0, 0
    material = old_design.get("materials", {}).get(source.name)
    for name, part in panels.items():
        vertices += len(part.v)
        triangles += len(part.f)
        topo = rebuild.inspect(part, True)
        size = _volume(part)
        volume += size
        valid = (
            not (
                topo["open_edges"]
                or topo["nonmanifold_edges"]
                or topo["flipped_edges"]
                or topo["self_intersections"]
            )
            and size > 0
            and (part.origin["retained"] or topo["islands"] == 1)
            and igl.is_vertex_manifold(part.f).all()
            and (igl.doublearea(part.v, part.f) > 1e-10).all()
        )
        ref = workbench.unpack(part, "parent", "<i4")
        weights = workbench.unpack(part, "weights", "u1").reshape(-1, 3, 3) / 6
        require(len(ref) == len(part.f), "切面与原面索引不匹配", "mapping", part=name)
        outside = ref >= 0
        rows.append(ref[~outside])
        walls.append(part.v[part.f[~outside]])
        parent = ref[outside]
        coverage.add(parent, weights)
        f, g = part.f[outside], source.f[parent]
        drift = _peak(part.v[f], weights @ source.v[g])
        normal = _peak(part.normals[f], weights @ source.normals[g])
        uv = color = 0.0
        look = (
            part.color == source.color
            and part.style == source.style
            and np.array_equal(source.texture, part.texture)
            and material == design.get("materials", {}).get(name)
            and source.has_uv == part.has_uv
            and (part.art is None) == (source.art is None)
        )
        if look and source.art is not None:
            color = _peak(part.art[f, 2:], weights @ source.art[g, 2:])
            if source.has_uv:
                original = source.corners[parent] if source.corners is not None else source.art[g, :2]
                current = part.corners[outside] if part.corners is not None else part.art[f, :2]
                uv = _peak(current, weights @ original)
        ok = valid and look and drift <= 1e-6 and max(normal, uv, color) <= 1e-6
        pieces.append(
            {
                "part": name,
                "regions": part.origin["regions"],
                "retained": part.origin["retained"],
                "passed": bool(ok),
                "closed": bool(valid),
                "volume_mm3": size,
                "islands": topo["islands"],
                "self_intersections": topo["self_intersections"],
                "outer_faces": len(f),
                "wall_faces": len(rows[-1]),
                "peak_mm": drift,
                "normal_delta": normal,
                "uv_delta": uv,
                "color_delta": color,
                "material_matches": look,
            }
        )
    paired = _pairs(rows, walls)
    surface = coverage.report()
    expected = _volume(source)
    passed = (
        all(x["passed"] for x in pieces)
        and surface["complete_faces"] == len(source.f)
        and paired["unpaired"] == 0
        and paired["peak_mm"] <= 1e-6
        and paired["pairs"] > 0
        and np.isclose(volume, expected, rtol=1e-7, atol=1e-7)
    )
    return {
        "passed": bool(passed),
        "pieces": pieces,
        "interfaces": paired,
        "surface": surface,
        "motion_tested": False,
        "geometry": {
            "vertices": vertices,
            "triangles": triangles,
            "original_triangles": len(source.f),
            "triangle_ratio": triangles / len(source.f),
            "volume_delta_mm3": volume - expected,
        },
    }


def archive(source, spec, checks=None, scene=None):
    """Read historical panel archives without editing them or calling a character's builder."""
    fields(spec, "path offset_mm")
    offset = vec(spec["offset_mm"])
    coverage = Coverage(source.v, source.f)
    vertices = triangles = projected = interior = 0
    peak = 0.0
    panels = []
    if checks is not None:
        require(isinstance(checks, list) and 1 <= len(checks) <= 128, "旧存档需要 1 至 128 条合拢复查线")
        for row in checks:
            require(
                row["kind"] == "rest" and row["part"] == source.name and "joined" not in row,
                "旧存档只支持对原部件与整组发片做 rest 检查",
            )
    with np.load(spec["path"], allow_pickle=False) as data:
        ids = sorted(int(k[1:]) for k in data.files if re.fullmatch(r"v[0-9]+", k))
        require(ids, "未找到发片存档")
        for i in ids:
            v = (data[f"v{i}"].astype(float) + data[f"c{i}"]) * 1000 + offset
            f, ref, case = (data[f"{k}{i}"] for k in ("f", "src", "case"))
            if checks:
                panels.append(Part(f"{source.name}.split.{i}", v, f, origin={"_archive_case": case}))
            require(
                len(ref) == len(f) == len(case)
                and np.isin(case, [-1, 0, 1]).all()
                and np.array_equal(ref < 0, case < 0),
                "发片存档来源记录不一致",
                panel=i,
            )
            direct = case == 1
            w = data[f"b{i}"][direct].astype(float)
            coverage.add(ref[direct], w)
            drift = _peak(v[f[direct]], w @ source.v[source.f[ref[direct]]])
            require(
                drift <= 0.001,
                "直接继承的外表面偏离原件，请检查基准、单位和原点",
                "mapping",
                panel=i,
                peak_mm=drift,
            )
            peak = max(peak, drift)
            projected += int((case == 0).sum())
            interior += int((case < 0).sum())
            vertices += len(v)
            triangles += len(f)
    result = {
        "scope": "archive_direct_surface_only",
        "pieces": len(ids),
        "peak_mm": peak,
        "surface": coverage.report(),
        "projected_faces": projected,
        "interior_faces": interior,
        "geometry": {
            "vertices": vertices,
            "triangles": triangles,
            "original_triangles": len(source.f),
            "triangle_ratio": triangles / len(source.f),
        },
        "motion_tested": False,
    }
    if checks:
        results = {}
        for row in checks:
            key = row["name"]
            require(isinstance(key, str) and key.strip() and key not in results, "检查名称为空或重复")
            results[key] = drawing.rest_profile(source, panels, row, scene, scene)
        result.update(
            scope="archive_direct_surface_and_paths",
            checks=results,
            passed=all(r["passed"] for r in results.values()),
        )
    return result


def review(db, q):
    base, name = q["base"], q["part"]
    before = db.scene(base)
    if "archive" in q:
        require("rev" not in q, "旧存档与工程修订 rev 请分开核对")
        result = archive(before[name], q["archive"], q.get("checks"), before)
        return dict(
            base=base, part=name, state="fail" if result.get("passed") is False else "measured", **result
        )
    rev = q["rev"]
    scene = db.scene(rev)
    panels = {
        n: p
        for n, p in scene.items()
        if (p.origin or {}).get("kind") == "hair_split"
        and p.origin["original"] == name
        and p.origin["baseline"] == base
    }
    require(panels, "指定候选和基准之间没有对应的分片记录", "mapping")
    result = audit(before[name], panels, db.design(base), db.design(rev))
    if "checks" in q:
        result["checks"] = drawing.review(scene, q["checks"], before)
        result["passed"] &= all(c["passed"] for c in result["checks"].values())
    return dict(base=base, part=name, rev=rev, state="measured" if result["passed"] else "fail", **result)
