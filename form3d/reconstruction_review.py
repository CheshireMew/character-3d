"""Read visible crossings from a static five-view asset, without running a generator."""

import json
from pathlib import Path

import numpy as np

from .geometry import Part
from .glb_space import from_world, millimeters
from .reconstruction_check import measure_order, recover
from .reconstruction_data import asset_path, counts, manifest
from .validation import require, vec


def read_scene(directory, info, *, painted=False):
    """Only the untransformed, indexed scene written by reconstruction_glb.asset."""
    from .glb_accessors import attribute, read_glb
    from .hair_solid import SIDES, N

    glb = read_glb(asset_path(directory,"*.glb"))
    doc = glb[0]
    transforms = {"matrix", "rotation", "scale", "translation", "skin"}
    require(
        doc["asset"].get("generator") == "Form3D / Hair reconstruction"
        and not any(transforms.intersection(n) for n in doc["nodes"]),
        "只支持本工具原样导出的静态重建模型",
    )
    scene = {}
    for mesh in doc["meshes"]:
        key = mesh["name"]
        require(
            key not in scene and len(mesh["primitives"]) == 1, "重建模型部件布局有变化"
        )
        prim = mesh["primitives"][0]
        v = millimeters(attribute(glb, prim['attributes']['POSITION']))
        f = attribute(glb, prim["indices"]).reshape(-1, 3)
        attributes = {}
        if painted:
            attrs=prim["attributes"]
            material=doc["materials"][prim["material"]]
            origin=dict(kind="mesh",region="hair" if key in info["locks"] else "reference",
                        single_sided=not material.get("doubleSided",False))
            art=np.ones((len(v),6),np.float32)
            if "TEXCOORD_0" in attrs:
                art[:,:2]=attribute(glb,attrs["TEXCOORD_0"])
            else:
                origin["_color_only"]=True
            if "COLOR_0" in attrs:
                rgb=attribute(glb,attrs["COLOR_0"])
                art[:,2:2+rgb.shape[1]]=rgb
            if "NORMAL" in attrs:
                attributes["shading"]=from_world(attribute(glb, attrs['NORMAL']))
            tex=material["pbrMetallicRoughness"].get("baseColorTexture")
            if tex:
                origin["_baked"]=True
                image=doc["images"][doc["textures"][tex["index"]]["source"]]
                span=doc["bufferViews"][image["bufferView"]]
                start=span.get("byteOffset",0)
                attributes["texture"]=np.frombuffer(glb[1][start:start+span["byteLength"]],dtype=np.uint8).copy()
            attributes.update(origin=origin,art=art,color="#ffffff")
        scene[key] = Part(key, v, f, **attributes)
    for k, row in info["locks"].items():
        require(
            k in scene and len(scene[k].v) == (N - 2) * SIDES + 2,
            f"发束 {k} 的截面布局与记录不符",
        )
        rings = recover(scene[k].v)
        mid = (rings[:, 0] + rings[:, SIDES // 2]) * 0.5
        # JSON is rounded to 0.0001 mm. GLB positions use float32 metres.
        require(
            np.allclose(mid, row["guide_mm"], rtol=0, atol=0.001),
            f"发束 {k} 与记录不符，请核对 GLB 和 JSON 是否来自同一版",
        )
    return scene


def observations(directory, info):
    scene=read_scene(directory,info)
    return measure_order(
        info["cameras"],
        info["observations"],
        info["projected_contacts"],
        scene,
        vec(info["head_center_mm"]),
    )


def crown(summary):
    return {
        "rays": summary["crown_rays"],
        "by_locks": summary["covered_by_locks"],
        "base_only": summary["covered"] - summary["covered_by_locks"],
        "uncovered": summary["crown_rays"] - summary["covered"],
    }


def summarize(info, rows, previous=None):
    """Only measured evidence can be reported. Never grant artistic approval."""
    coverage = crown(info["summary"])
    total = counts(rows)
    issues = []
    if info["unassigned"]:
        issues.append("unassigned")
    if not rows or total["at_mark"]["visible"] != len(rows):
        issues.append("crossings")
    if coverage["uncovered"]:
        issues.append("uncovered")
    report = {
        "crossings": total,
        "crown": coverage,
        "unassigned": info["unassigned"],
        "views": {},
    }
    comparison = info.get("comparison", {})
    for view in info["cameras"]:
        group = [c for c in rows if c["over"][0] == view]
        data = counts(group)
        if view in comparison.get("views", {}):
            delta = comparison["views"][view]["median_px"]
            data["guide_median_px"] = delta
            if delta[1] > delta[0]:
                issues.append("guide_regression:" + view)
        if group:
            problem = next(
                (
                    c
                    for kind in (
                        "hidden",
                        "ambiguous",
                        "reversed",
                        "no_overlap",
                        "unresolved",
                    )
                    for c in group
                    if c["at_mark"] == kind
                ),
                None,
            )
            if problem:
                data["example"] = problem
        report["views"][view] = data
    if comparison:
        turns = {}
        for name, entry in comparison["per_lock"].items():
            target, old, new = entry["max_turn_deg"]
            if new > target + 15 and new > old:
                turns[name] = entry["max_turn_deg"]
        report["worse_peaks_deg"] = turns
        if turns:
            issues.append("sharper_turns")
    if previous is not None:
        ref = manifest(previous)

        def marks(items):
            return [(r["over"], r["under"], r["at"]) for r in items]

        require(
            info["cameras"] == ref["cameras"]
            and info["observations"] == ref["observations"]
            and marks(rows) == marks(ref["projected_contacts"]),
            "两版的机位、发束对应或遮挡标注不同，不能逐点比较",
        )
        before = observations(previous, ref)
        old = crown(ref["summary"])
        require(old["rays"] == coverage["rays"], "两版头顶采样不同")
        lost, gained = [], []
        for a, b in zip(before, rows):
            was, now = a["at_mark"] == "visible", b["at_mark"] == "visible"
            if was != now:
                (lost if was else gained).append(
                    {k: b[k] for k in ("over", "under", "at")}
                )
        report["previous"] = {
            "crown": old,
            "crossings": counts(before),
            "lost": lost,
            "gained": gained,
        }
        if lost:
            issues.append("lost_crossings")
        if old["base_only"] < coverage["base_only"]:
            issues.append("more_base_only")
    elif info.get("previous"):
        issues.append("previous_unavailable")
    return dict(state="review" if issues else "measured", issues=issues, **report)


def gallery(info, rows, report, prefix=""):
    """One renderer for new reconstructions and non-destructive reviews of old ones."""
    names = {"F": "正面", "Q": "斜前", "S": "侧面", "H": "斜后", "B": "背面"}
    first = (
        max(names, key=lambda v: report["views"][v]["at_mark"]["hidden"])
        if prefix
        else "F"
    )
    data = {}
    lost = report.get("previous", {}).get("lost", [])
    for row in rows:
        vid = row["over"][0]
        mark = {k: row[k] for k in ("over", "under", "at")}
        if mark in lost:
            mark["lost"] = True
        for key in (
            "at_mark",
            "mapped",
            "foremost",
            "tied_at_mark",
            "missing_at_mark",
            "nearest_visible_px",
        ):
            if key in row:
                mark[key] = row[key]
        data.setdefault(vid, []).append(mark)
    template = (
        Path(__file__).with_name("reconstruction.html").read_text(encoding="utf8")
    )
    return (
        template.replace("@@TABS@@", json.dumps(names, ensure_ascii=False))
        .replace("@@SOURCE@@", "原画" if info.get("artwork") else "原始线稿")
        .replace("@@N@@", str(info["summary"]["locks"]))
        .replace("@@COLUMNS@@", "3" if info.get("previous") else "2")
        .replace("@@B@@", str(info["summary"]["branches"]))
        .replace("@@DEFAULT@@", first)
        .replace("@@PREFIX@@", prefix)
        .replace(
            "@@MARKS@@",
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
                "<", r"\u003c"
            ),
        )
    )


def preview(path, source, info, rows, report):
    import os
    from urllib.parse import quote

    from PIL import Image

    require(
        path.suffix.lower() == ".html" and path.parent.is_dir() and not path.exists(),
        "preview 需要已存在目录下的新 HTML 文件名",
    )
    for vid in "FQSHB":
        with Image.open(source / (vid + "-compare.png")) as image:
            require(
                image.size == (3770 if info.get("previous") else 2512, 1254),
                f"{vid} 的对比图与重建记录不符",
            )
    try:
        prefix = quote(
            Path(os.path.relpath(source.resolve(), path.resolve().parent)).as_posix()
        )
    except ValueError:  # different drive
        prefix = source.resolve().as_uri()
    html = gallery(info, rows, report, prefix + "/")
    with path.open("x", encoding="utf8") as output:
        output.write(html)
    return str(path.resolve())


def run(q):
    details = q.get("details", False)
    require(type(details) is bool, "details 需要布尔值")
    info = manifest(q["source"])
    scene=read_scene(q["source"],info)
    rows=measure_order(info["cameras"],info["observations"],info["projected_contacts"],scene,
                       vec(info["head_center_mm"]))
    previous = info.get("previous")
    if previous and not all(
        len(list(Path(previous).glob(p)))==1 for p in ("*-3D.json", "*.glb")
    ):
        previous = None
    report = summarize(info, rows, previous)
    if "flow" in q:
        from .modeling.hair_fit import fit, measure
        params = dict(q["flow"], source=q["source"])
        fitted, recipe, metrics = fit(scene, params)
        report["flow"] = measure(scene, fitted, recipe, metrics, params)
    if "fit" in q:
        from .modeling.crossings import solve
        _,report["fit"]=solve(scene,list(info["locks"]),info["cameras"],info["head_center_mm"],
                              info["projected_contacts"],q["fit"],info["observations"])
    if "preview" in q:
        report["preview"] = preview(
            Path(q["preview"]), Path(q["source"]), info, rows, report
        )
    if details:
        report["projected_contacts"] = rows
    return report
