"""Opt-in subdivision of a static imported solid. A plan never changes the project."""

import importlib.util
import json
import os
import sys
import zlib
from copy import deepcopy
from pathlib import Path

import igl
import numpy as np

from .. import hair_regions, hair_solids
from ..camera import Camera
from ..character import indexed
from ..character_regions import identify
from ..geometry import Part
from ..hair_preserve import direct_corners, parent_map
from ..serialization import b64
from ..validation import fields, require
from . import drawing, rebuild
from .surface_constraints import _volume, check_faces

OPS = {
    "hair_split_plan": "rev part goal regions labels preview view highlight picks",
    "hair_split": "base part regions labels select fair_steps checks label",
    "hair_split_check": "base part rev checks archive",
}

SCHEMA = {
    "plan": "Read-only: part [rev] [goal=inspect|speech|turn|contact|separate]. "
    "Request regions:{} or supply labels for a region inventory. Optional preview PNG, view, highlight, picks:[{camera,pixel}].",
    "labels": "Positive integer array in original triangle order, or a form3d.hair_regions NPZ with matching source. "
    "Or regions:{threshold,min_area_ratio} for automatic candidates.",
    "cut": "Static closed source only. base part select (positive region IDs or 'all') [labels | regions] [fair_steps] [checks]. "
    "Candidate only. Unselected regions remain one object. Use hair_compare for the spread preview.",
    "check": "base part rev [checks] to remeasure all pieces. Alternatively archive:{path,offset_mm} audits a saved panels.npz against the source.",
}


def _meshcore():
    default = Path(sys.executable).resolve().parent.parent / "form3d" / "meshcore"
    return Path(os.environ.get("FORM3D_MESHCORE", default))


def _tetgen():
    # This dependency is optional. Keep it out of the general renderer's import path.
    if importlib.util.find_spec("tetgen"):
        import tetgen
    else:
        location = _meshcore()
        require(
            (location / "tetgen").is_dir(),
            "实际分片需要 tetgen，可用 FORM3D_MESHCORE 指向包目录",
            "dependency",
        )
        sys.path.append(str(location))
        try:
            import tetgen
        finally:
            sys.path.pop()
    return tetgen


def _inventory(p, design):
    roles = [design["roles"][key] for key in identify(design, p.name)]
    targets = [n for n, item in design.get("targets", {}).items() if item["part"] == p.name]
    drivers = sorted({r["driver"] for r in roles if "driver" in r})
    controls = {
        "skin": p.skin is not None,
        "morphs": 0 if p.morphs is None else len(p.morphs),
        "targets": targets,
        "drivers": drivers,
        "scope": "project_only",
    }
    topology = rebuild.inspect(p)
    blockers = []
    if p.locked or any(r.get("protect") for r in roles):
        blockers.append("protected")
    if controls["skin"] or controls["morphs"] or targets or drivers or p.guide is not None:
        blockers.append("bound")
    if list(indexed(design, p.name)):
        blockers.append("indexed")
    origin = p.origin or {}
    if origin.get("kind") not in ("mesh", "file", "processed", None) or p.source_ids is not None:
        blockers.append("linked_source")
    if not topology["closed_single"]:
        blockers.append("not_one_closed_shell")
    elif not igl.is_vertex_manifold(p.f).all():
        blockers.append("nonmanifold_vertices")
    elif _volume(p) <= 0:
        blockers.append("inward")
    if (igl.doublearea(p.v, p.f) <= 1e-10).any():
        blockers.append("degenerate")
    if len(np.unique(p.f)) != len(p.v):
        blockers.append("unused_vertices")
    channels = {
        "uv": "corner" if p.corners is not None else "vertex" if p.has_uv else "none",
        "normals": "custom" if p.shading is not None else "computed",
        "embedded_texture": p.texture is not None,
        "material": p.name in design.get("materials", {}),
    }
    return {
        "vertices": len(p.v),
        "triangles": len(p.f),
        "controls": controls,
        "channels": channels,
        "topology": topology,
        "blockers": blockers,
        "tetgen_available": bool(importlib.util.find_spec("tetgen") or (_meshcore() / "tetgen").is_dir()),
    }


def _regions(p, q):
    if "labels" not in q:
        config = q.get("regions", {})
        fields(config, "threshold min_area_ratio weld flip")
        require(all(type(config.get(k, False)) is bool for k in ("weld", "flip")), "weld 和 flip 应为布尔值")
        return hair_regions.analyze(p, **config)
    require("regions" not in q, "请在自动分区与逐面编号之间选一种")
    if isinstance(q["labels"], str):
        with np.load(q["labels"], allow_pickle=False) as saved:
            meta = json.loads(str(saved["meta"]))
            require(
                meta["format"] == "form3d.hair-regions.1" and meta["triangles"] == len(p.f),
                "分区文件格式或原面数不匹配",
                "mapping",
            )
            source = hair_regions.read_part(Path(meta["source"]), meta["part"], meta["scale_mm"])
            require(
                np.array_equal(source.f, p.f) and np.array_equal(source.v, p.v),
                "原网格或面序已变，请在当前修订重新辨认分区",
                "mapping",
            )
            labels = saved["labels"]
    else:
        labels = np.asarray(q["labels"])
    require(
        labels.shape == (len(p.f),)
        and labels.dtype.kind in "iu"
        and labels.min() >= 0
        and labels.max() <= len(p.f),
        "每个原面需要一个 0 至面数范围内的整数编号",
    )
    labels = labels.astype("i")
    a, b, _, _ = hair_regions._neighbors(p.f)
    boundary = labels[a] != labels[b]
    return {
        "labels": labels,
        "seam_faces": np.c_[a[boundary], b[boundary]],
        "area_mm2": np.bincount(labels, weights=igl.doublearea(p.v, p.f).ravel() / 2),
    }


def plan(db, q):
    rev = q.get("rev", db.head)
    p = db.scene(rev)[q["part"]]
    goal = q.get("goal", "inspect")
    strategy = {
        "inspect": "inspect_only",
        "speech": "regional_motion",
        "turn": "regional_motion",
        "contact": "selective_trial",
        "separate": "selective_trial",
    }
    require(goal in strategy, "goal 应为 inspect、speech、turn、contact 或 separate")
    result = dict(
        rev=rev,
        part=p.name,
        goal=goal,
        recommendation=strategy[goal],
        motion_tested=False,
        **_inventory(p, db.design(rev)),
    )
    require("preview" in q or not {"view", "highlight"} & q.keys(), "view 和 highlight 需要指定 preview")
    if not {"regions", "labels", "preview", "picks"} & q.keys():
        return result
    data = _regions(p, q)
    labels = data["labels"]
    ids, count = np.unique(labels, return_counts=True)
    result.update(
        unassigned=int((labels == 0).sum()),
        seam_edges=len(data["seam_faces"]),
        regions=[
            {"id": int(i), "triangles": int(n), "area_mm2": float(data["area_mm2"][i])}
            for i, n in zip(ids, count)
            if i
        ],
    )
    if "picks" in q:
        require(isinstance(q["picks"], list) and q["picks"], "请指定相机和点选位置")
        result["picks"] = []
        scene = db.scene(rev)
        for pick in q["picks"]:
            fields(pick, "camera pixel")
            ray = Camera(pick["camera"], scene).probe(scene, pick["pixel"])
            hit = next((h for h in ray["layers"] if h["part"] == p.name), None)
            result["picks"].append(
                {
                    "pixel": pick["pixel"],
                    "first": ray["first"] and ray["first"]["part"],
                    "region": None if hit is None else int(labels[hit["triangle"]]),
                    "triangle": hit and hit["triangle"],
                }
            )
    if "preview" in q:
        dst = Path(q["preview"])
        require(dst.suffix.lower() == ".png" and not dst.exists(), "请指定新的 PNG 路径")
        highlight = q.get("highlight", [])
        require(
            isinstance(highlight, list) and all(type(x) is int and x > 0 and x in ids for x in highlight),
            "高亮区域不存在",
        )
        hair_regions.compare(p, data, dst, q.get("view", "front"), highlight)
        result["preview"] = str(dst.resolve())
    return result


def _groups(labels, select, name, *, keep_unassigned=False):
    available = set(map(int, np.unique(labels)))
    require(keep_unassigned or 0 not in available, "存在未归属面，请先核对这些面的来源，不能自动封住原有留白", "unassigned")
    if select == "all":
        select = sorted(available - {0})
    require(
        isinstance(select, list)
        and select
        and all(type(k) is int and k > 0 and k in available for k in select)
        and len(set(select)) == len(select),
        "select 必须是非空且不重复的可用区域编号或 all",
    )
    remainder = sorted(available - set(select))
    groups = ([remainder] if remainder else []) + [[k] for k in sorted(select)]
    require(len(groups) > 1, "只有一个区域，无法分片")
    mapping = np.empty(int(labels.max()) + 1, "i")
    names = {}
    for k, ids in enumerate(groups, 1):
        mapping[ids] = k
        names[k] = name if k == 1 else f"{name}.split.{ids[0]}"
    return mapping[labels], groups, names, bool(remainder)


def _partition(p, labels, retained, steps, stats):
    check_faces(p)
    # No surface simplification, welding, extrapolation or nearest-surface projection.
    tet = _tetgen().TetGen(p.v.copy(), p.f.astype("i"))
    v, tets = tet.tetrahedralize(
        quality=False,
        nobisect=True,
        nomergefacet=True,
        nomergevertex=True,
        quiet=True,
        zeroindex=True,
        epsilon=1e-11,
    )[:2]
    require(np.array_equal(v[: len(p.v)], p.v), "体网格更改了源顶点，已取消分片", "surface")
    boundary = igl.boundary_facets(tets.astype("int64"))[0]

    def ordered(f):
        a = np.sort(f, axis=1)
        return a[np.lexsort(a.T)]

    require(
        np.array_equal(ordered(boundary), ordered(p.f)), "体网格边界与源面不一致，已取消分片", "surface"
    )
    tags = hair_solids.propagate(v, tets, p.f, labels, keep_separate=1 if retained else None)
    x, f, owner, peer, n = hair_solids.partition(v, tets, p.f, tags)
    x = hair_solids.fair_inside(x, f, n, steps, stats)
    parents = parent_map(p.f, tags)
    require(len(parents) == n, "外表面编号与分区不符", "surface")
    identity = np.arange(len(p.v))
    for k, tri, rows in hair_solids.each(f, owner, peer, n):
        point_ids, local = np.unique(tri, return_inverse=True)
        outer = rows < n
        src = parents[rows[outer]]
        w = direct_corners(x, tri[outer], p.f[src], p.v, identity, p.f[src])
        # Negative IDs are paired cut faces, in exact reverse order on the other side.
        ref = (n - rows - 1).astype("<i4")
        ref[outer] = src
        yield k, x[point_ids], local.reshape(-1, 3), ref, w


def _packed(a):
    return b64(zlib.compress(a.tobytes()))


def _panel(p, name, base, regions, retained, v, f, ref, w):
    outer = ref >= 0
    old, new = p.f[ref[outer]], f[outer]
    shading = np.zeros_like(v)
    shading[new] = w @ p.normals[old]
    art = corners = None
    if p.art is not None:
        art = np.ones((len(v), 6), "f")
        art[new] = w @ p.art[old]
        if p.has_uv:
            # Never average UVs at a shared point between two atlas charts.
            corners = np.empty((*f.shape, 2), "f")
            corners[outer] = w @ (p.corners[ref[outer]] if p.corners is not None else p.art[old, :2])
            back = v[f[~outer]]
            axis = np.argmax(abs(np.cross(back[:, 1] - back[:, 0], back[:, 2] - back[:, 0])), axis=1)
            corners[~outer] = np.take_along_axis(
                (back - p.bounds[0]) / np.ptp(p.v, axis=0).max(),
                ((axis[:, None] + [1, 2]) % 3)[:, None, :],
                axis=2,
            )
    # Sixths represent a source corner, a half edge and a three-way junction exactly.
    coeff = np.rint(6 * w).astype("u1")
    require(np.allclose(coeff / 6, w, rtol=0, atol=1e-9), "三角形面角无法精确回溯")
    origin = {
        k: val for k, val in (p.origin or {}).items() if k in ("_color_only", "_baked", "alpha", "image")
    }
    origin.update(
        kind="hair_split",
        original=p.name,
        baseline=base,
        regions=regions,
        retained=retained,
        outer_faces=len(old),
        wall_faces=int((~outer).sum()),
        _parent=_packed(ref),
        _weights=_packed(coeff),
    )
    return Part(
        name,
        v,
        f,
        p.color,
        origin=origin,
        art=art,
        shading=shading,
        corners=corners,
        texture=p.texture,
        style=p.style,
    )


def _extend_design(design, name, added):
    roles = design.get("roles", {})
    materials = design.get("materials", {})
    files = design.get("_files", {})
    for key in identify(design, name):
        if key != name:
            roles[key]["parts"].extend(added)
    for new in added:
        require(new not in roles, f"与角色分区 {new} 重名")
        if name in roles:
            roles[new] = dict(roles[name], parts=[new])
        if name in materials:
            materials[new] = deepcopy(materials[name])
            prefix = f"materials/{name}/"
            for key, value in list(files.items()):
                if key.startswith(prefix):
                    files[f"materials/{new}/{key[len(prefix) :]}"] = value


def split(db, q):
    from .split_review import audit

    base = q["base"]
    before, design = db.scene(base), db.design(base)
    p = before[q["part"]]
    require("select" in q, "请指定需要独立的候选编号，或明确选择 all")
    state = _inventory(p, design)
    require(
        not state["blockers"],
        "此网格不能直接换拓扑，请先处理绑定、来源或几何问题",
        "split_source",
        blockers=state["blockers"],
    )
    labels, groups, names, retained = _groups(_regions(p, q)["labels"], q["select"], p.name)
    added = list(names.values())[1:]
    require(not before.keys() & set(added), "拆分编号与已有部件冲突")
    steps = q.get("fair_steps", 8)
    require(type(steps) is int and 0 <= steps <= 100, "fair_steps 应为 0 到 100 的整数")
    _extend_design(design, p.name, added)
    panels, fairing = {}, {}
    for k, *data in _partition(p, labels, retained, steps, fairing):
        panels[names[k]] = _panel(p, names[k], base, groups[k - 1], retained and k == 1, *data)
    require(set(panels) == set(names.values()), "部分分区没有形成实体，已取消分片", "surface")
    scene = {**before, **panels}
    report = audit(p, panels, db.design(base), design)
    require(report["passed"], "合拢后未通过原面与内壁检查，未保存候选", "surface", report=report)
    info = {
        "op": "hair_split",
        "rebuild_from": base,
        "label": q.get("label", ""),
        "design": design,
        "fairing": fairing,
    }
    if "checks" in q:
        report["checks"] = drawing.review(scene, q["checks"], before, True)
        info.update(checks=q["checks"], reads=sorted(drawing.reads(q["checks"], scene) - panels.keys()))
    return dict(db.save(base, scene, info), baseline=base, fairing=fairing, **report)


def trace(parts, hits):
    """Identify an exposed cut wall or the exact original triangle in a probe."""
    from .workbench import unpack

    indices = {}
    for hit in hits:
        part = parts[hit["part"]]
        meta = part.origin or {}
        if meta.get("kind") != "hair_split":
            continue
        if part.name not in indices:
            indices[part.name] = unpack(part, "parent", "<i4")
        ref = int(indices[part.name][hit["triangle"]])
        hit["split"] = {
            "original": meta["original"],
            "baseline": meta["baseline"],
            "surface": "outer" if ref >= 0 else "wall",
            "triangle": ref if ref >= 0 else None,
            "interface": -ref - 1 if ref < 0 else None,
        }


def run(db, q):
    if q["op"] == "hair_split_plan":
        return plan(db, q)
    if q["op"] == "hair_split":
        return split(db, q)
    from .split_review import review

    return review(db, q)
