"""Model step for joint assignment, whole-head fitting and exact visibility review."""

import numpy as np
from ..validation import require, fields
from ..reconstruction_data import counts
from . import crossings, hair_field
from .hair_tracks import Evidence, prepare, OPTIONS as OPTIONS
from .selectors import key_of

PARAMS = "kind id source drawings parts cameras center_mm curves marks mapping tracks fixed match_mm match rounds limit_mm max_stretch spacing_mm layers passes radius_mm rebuild details"
SCHEMA = dict(
    input="source: reconstruction directory, drawings: vector root (default from manifest) OR parts, cameras, center_mm, curves, optional marks",
    parts="part names or {part: {vertices?: ordered centreline indices, axis?: root-to-tip direction, zone?, parent?}}",
    curves="{observation: {view, points_px: root-to-tip polyline, zone?, weight?}}",
    cameras="{id:[yaw or view,cx,cy,pixels_per_mm]}. marks:[{view, over, under, at:[x,y]}] use observation IDs",
    assignment="mapping: prior observation -> part, fixed: required correspondence, tracks: groups of IDs observed across cameras, match_mm: maximum proposed curve cost",
    geometry="rounds: whole-field solves; spacing_mm: field smoothing distance; layers: {part: outward offset_mm}; passes: exact visibility passes",
    rebuild="true triangulates unresolved bundles after fitting. Tests the original sections against the whole scene; applies only admissible improvements.",
    report="before, assigned, flow, after, original_mapping_after. Review near ties before accepting. Use rounds=0, passes=0 to inspect without moving.",
    resume="Repeat id without source or parts to reuse embedded observations and current correspondence. match:true reruns assignment.",
)


def fit(scene, row, data=None):
    fields(row, PARAMS)
    supplied = data is None
    if supplied:
        data = prepare(row)
    d = Evidence(data, scene)
    before = d.evaluate(scene, d.prior)
    match = row.get("match", supplied)
    require(type(match) is bool, "match 应为布尔值")
    if match:
        mapping, proposals, fixed = d.assign(scene, row, before)
    else:
        require(not row.get("fixed"), "给出 fixed 时需要启用 match")
        mapping, proposals, fixed = d.prior, {}, {}
    assigned = d.evaluate(scene, mapping)
    require(
        all(hair_field.compatible(a, b) for a, b in zip(before, assigned)),
        "新对应会丢失已经确认的遮挡",
        "constraint",
    )
    passes = row.get("passes", 3 if d.marks and row.get("rounds", 2) else 0)
    require(type(passes) is int and 0 <= passes <= 12, "passes 应在 0 到 12 之间")
    require(type(row.get("rebuild", False)) is bool, "rebuild 应为布尔值")
    if row.get("rounds", 2) or passes or row.get("rebuild"):
        for name in d.parts:
            p = scene[name]
            require(
                not p.locked
                and p.guide is None
                and not (p.origin or {}).get("_surface_owner"),
                "请选择未锁定的独立网格或镜像源件",
                "locked",
                part=name,
            )
    current, flow, history = hair_field.solve(d, scene, mapping, row, scene, assigned)
    local = {}
    if passes and d.marks:
        limit = row.get("limit_mm", 12.0)
        options = dict(
            passes=passes,
            limit_mm=limit,
            max_stretch=row.get("max_stretch", 0.34),
            radius_mm=row.get("radius_mm", max(32.0, limit * 2.4)),
        )
        current, local = crossings.solve(
            current,
            d.parts,
            d.cams,
            d.center,
            d.marks,
            options,
            mapping,
            reference=scene,
        )
    rebuilt = {}
    if row.get("rebuild"):
        from .hair_replace import rebuild

        current, rebuilt = rebuild(d, current, scene, mapping, row)
    report = dict(
        rebuild=rebuilt,
        before=counts(before),
        assigned=counts(assigned),
        flow=counts(flow),
        rounds=history,
        observations=len(d.curves),
        mapped=len(mapping),
        changed=len(proposals),
        fixed=len(fixed),
        missing=sorted(set(d.curves) - set(mapping)),
        before_px=d.errors(d.initial, d.prior),
        assigned_px=d.errors(d.initial, mapping),
        uncertain=[
            k
            for k, v in proposals.items()
            if v["margin_mm"] is None or v["margin_mm"] < 2
        ],
        visibility={k: local[k] for k in ("rejected", "beyond_limit") if k in local},
    )
    if row.get("details"):
        report.update(proposals=proposals, mapping=mapping)
    recipe = dict(
        kind="hair_fit",
        data=dict(data, mapping=mapping),
        prior=data.get("mapping", {}),
        uncertain=report["uncertain"],
        proposals=proposals,
    )
    return current, recipe, report


def measure(old, scene, recipe, report, row):
    data = recipe["data"]
    d = Evidence(data, scene)
    final = d.evaluate(scene, d.prior)
    original = d.evaluate(scene, recipe["prior"])
    first = d.evaluate(old, recipe["prior"])
    lost = [
        i
        for i, (a, b) in enumerate(zip(first, original))
        if not hair_field.compatible(a, b)
    ]
    require(not lost, "修改会破坏已确认的遮挡", "constraint", marks=lost)
    moves = {
        k: float(np.linalg.norm(scene[k].v - old[k].v, axis=1).max()) for k in d.parts
    }
    peak = max(moves.values())
    require(
        peak <= row.get("limit_mm", 12.0) + 1.0e-7, "联动后的发束位移超限", "constraint"
    )
    report.update(
        after=counts(final),
        original_mapping_after=counts(original),
        lost=lost,
        after_px=d.errors(d.initial, d.prior),
        peak_mm=peak,
        moved=sum(x > 1.0e-8 for x in moves.values()),
    )
    report.update(quality(final, recipe))
    if row.get("details"):
        report.update(marks=final, moved_mm=moves)
    if report["moved"]:
        from .fabric_finish import inversions

        flipped = sum(len(inversions(old[k], scene[k].v)) for k in d.parts)
        require(not flipped, "发流调整后出现翻面", "geometry", triangles=flipped)
        report["flipped"] = flipped
        if any((old[k].origin or {}).get("_surface_stack") for k in d.parts):
            both = [
                k
                for k, p in scene.items()
                if old[k] is not p
                and (k in d.parts or (p.origin or {}).get("_surface_owner") in d.parts)
            ]
            require(
                not len(hair_field.hits(scene, both, old)),
                "叠入雕刻保护层后仍有相交",
                "geometry",
            )
    return report


def quality(rows, recipe):
    uncertain = set(recipe["uncertain"])
    review = [
        i
        for i, r in enumerate(rows)
        if crossings.exact(r) and (r["over"] in uncertain or r["under"] in uncertain)
    ]
    failed = [i for i, r in enumerate(rows) if not crossings.exact(r)]
    return dict(
        uncertain=sorted(uncertain),
        uncertain_hits=review,
        failed_marks=failed,
        state="review"
        if uncertain
        or failed
        or set(recipe["data"]["curves"]) - set(recipe["data"]["mapping"])
        else "measured",
    )


def audit(scene, recipe):
    d = Evidence(recipe["data"], scene)
    rows = d.evaluate(scene, d.prior)
    return dict(
        after=counts(rows),
        after_px=d.errors(d.initial, d.prior),
        **quality(rows, recipe),
    )


def apply(ctx, row):
    name = "hair_fit." + key_of(row)
    data = None
    if not ("source" in row or "parts" in row):
        require(name in ctx.state["recipes"], "请指定发束数据或已保存的拟合编号")
        require(
            not set(row)
            & set("drawings cameras center_mm curves marks mapping tracks".split()),
            "替换描线时请重新指定 parts 或 source",
        )
        data = ctx.state["recipes"][name]["data"]
    ctx.reads.update(ctx.scene)
    ctx.scene, recipe, report = fit(ctx.scene, row, data)
    if data is not None:
        previous = ctx.state["recipes"][name]
        keep = (
            set(previous["uncertain"])
            - set(row.get("fixed", {}))
            - set(recipe["proposals"])
        )
        recipe["uncertain"] = sorted(set(recipe["uncertain"]) | keep)
        recipe["proposals"] = {**previous["proposals"], **recipe["proposals"]}
        if row.get("details"):
            report["proposals"] = recipe["proposals"]
    ctx.state["recipes"][name] = recipe
    return report
