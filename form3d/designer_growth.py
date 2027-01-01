"""Form3D's standalone layered hair preview, shared by the viewer and MCP."""

from functools import lru_cache
from pathlib import Path

import igl
import numpy as np

from .designer_hair_review import coverage, scene, upper_openings
from .hair.bob import CONTROLS, Bob
from .serialization import b64
from .validation import require


@lru_cache(maxsize=1)
def reference():
    from .designer_axis_panels import head_scene
    from .session import Session

    with Session() as s:
        s.project.create([{"kind": "base", "version": "sick-head"}])
        return head_scene(s.project)


def _validated(model, head, stage="model"):
    from igl.copyleft.cgal import intersect_other, remesh_self_intersections

    hair, hair_ends = scene(model)
    support, head_ends = scene(head)
    require(
        not len(igl.boundary_facets(hair.f)[0])
        and igl.is_edge_manifold(hair.f)[0]
        and igl.is_vertex_manifold(hair.f).all()
        and igl.facet_components(hair.f)[0] == len(model),
        "发束表面未闭合或分叉脱节",
        "surface",
    )
    pairs = remesh_self_intersections(hair.v, hair.f, True, True)[2]
    if len(pairs):
        names = [list(model)[i] for i in hair_ends.searchsorted(pairs[0], side="right")]
        require(
            False, "发组之间存在相交，未生成成品", "surface", stage=stage, parts=names
        )
    pairs = intersect_other(hair.v, hair.f, support.v, support.f, True, True)[0]
    if len(pairs):
        i, j = pairs[0]
        names = [
            list(model)[hair_ends.searchsorted(i, side="right")],
            list(head)[head_ends.searchsorted(j, side="right")],
        ]
        require(
            False, "发型与标准头模相交，未生成成品", "surface", stage=stage, parts=names
        )
    return hair


def grow_bob(seed, **options):
    head = reference()
    builder = Bob(seed, **options)
    model, guides, limits = builder.make()
    hair = _validated(model, head)
    report = {
        "seed": seed,
        "parameters": builder.p,
        "head": "sick-head",
        "heightMm": round(float(np.ptp(hair.v[:, 2])), 1),
        "centerZ": float(0.5 * (hair.v[:, 2].min() + hair.v[:, 2].max())),
        "locks": len(guides),
        "branches": sum(len(a) - 1 for a in guides.values()),
        "triangles": len(hair.f),
        "hairIntersections": 0,
        "headIntersections": 0,
        "maxAxisStepDegrees": max(v["maxAxisStepDegrees"] for v in limits.values()),
        "maxRailStepDegrees": max(v["maxRailStepDegrees"] for v in limits.values()),
        "coverage": coverage(hair, head, 850, 16),
    }
    return model, guides, report


def _guide_report(cut, plan):
    params = (
        {
            "length": cut.length,
            "volume": cut.volume,
            "curl": cut.curl,
            "part": cut.part / 70,
        }
        if cut.sheets is None
        else {"sheets": cut.sheets}
    )
    if cut.edits:
        params["edits"] = cut.edits
    turns = np.vstack([g.turns for g in plan])
    groups = []
    for g in plan:
        cut_points = (
            np.asarray(g.points)[np.asarray(g.forks, dtype=int)].mean(1)
            if g.forks
            else np.empty((0, 3))
        )
        groups.append(
            {
                "id": g.name,
                "level": g.level,
                "tips": len(g.paths),
                "cutsMm": cut_points.round(3).tolist(),
                "limitedTips": [
                    i for i, (_, _, kept) in enumerate(g.turns) if kept < 1.0
                ],
            }
        )
    return {
        "seed": cut.seed,
        "parameters": params,
        "source": "sheets" if cut.sheets is not None else "layered",
        "groups": groups,
        "panels": len(plan),
        "tips": len(turns),
        "guideStepMm": 2,
        "maxAxisTurnDeg": round(turns[:, 0].max(), 2),
        "maxEdgeTurnDeg": round(turns[:, 1].max(), 2),
    }


def grow_panels(seed, **options):
    from .hair.guide_panels import LayeredCut

    cut = LayeredCut(seed, **options)
    plan = cut.plan()
    report = _guide_report(cut, plan)
    return _surfaces(cut, plan, report)


def _surfaces(cut, plan, report):
    from .designer_hair_cage import part_of

    head = reference()
    nets, model, guides = cut.build(plan)
    low = {k: part_of(n, k.removeprefix("hair.")) for k, n in nets.items()}
    coarse = _validated(low, head, "cage")
    hair = _validated(model, head)
    report.update(
        stage="model",
        head="sick-head",
        baseQuads=sum(len(n.quads) for n in nets.values()),
        baseTriangles=len(coarse.f),
        triangles=len(hair.f),
        subdivisions=1,
        upperOpenings=upper_openings(model,head),
        hairIntersections=0,
        headIntersections=0,
        heightMm=round(float(np.ptp(hair.v[:, 2])), 1),
        centerZ=float(0.5 * (hair.v[:, 2].min() + hair.v[:, 2].max())),
        coverage=coverage(
            hair, head, 850, 16, views=("front", "three", "side", "left", "back", "top")
        ),
    )
    return model, guides, report, nets, low


def _frame(plan, head):
    points = np.vstack(
        [p.bounds for p in head.values()] + [np.asarray(group.points) for group in plan]
    )
    center = (points.min(0) + points.max(0)) * 0.5
    return center, max(1.0, float(np.ptp(points, axis=0).max()) * 1.21)


def _draw_guides(plan, q, report, framing):

    import skia

    from .camera import Camera
    from .geometry import basis
    from .view import Renderer

    size = q.get("size", 540)
    views = q.get("views", ["front", "three", "side", "back"])
    require(1 <= len(views) <= 5, "请指定 1 到 5 个机位")
    head = reference() if q.get("head", True) else {}
    center, width = framing
    colors = (0xFF008580, 0xFF4366AD, 0xFF954C9C, 0xFFDA640F)
    result = skia.Surface((size + 2) * len(views) - 2, size)
    canvas = result.getCanvas()
    canvas.clear(skia.ColorWHITE)
    renderer = Renderer() if head else None
    support = scene(head)[0] if head else None
    try:
        for i, view in enumerate(views):
            camera = {"yaw_deg": 0, "elevation_deg": 42} if view == "crown" else view
            right, up, n = basis(camera)
            if head:
                cam = Camera(
                    {
                        "view": camera,
                        "center_mm": center,
                        "size": [size, size],
                        "width_mm": width,
                    },
                    head,
                )
                face = renderer.image(head, cam, "clay").convert("RGBA")
                canvas.drawImage(
                    skia.Image.fromarray(
                        np.asarray(face), colorType=skia.ColorType.kRGBA_8888_ColorType
                    ),
                    0,
                    0,
                )
            for group in sorted(plan, key=lambda g: g.level):
                ink = skia.Paint(
                    Color=colors[group.level],
                    AntiAlias=True,
                    StrokeWidth=max(1.2, size / 300),
                    Style=skia.Paint.kStroke_Style,
                )
                axes = group.paths
                cuts = (
                    np.asarray(group.points)[np.asarray(group.forks, int)].mean(1)
                    if group.forks
                    else np.empty((0, 3))
                )
                xyz = np.vstack([*axes, cuts])
                xy = (xyz - center) @ np.stack((right, -up)).T * (
                    size / width
                ) + size / 2
                seen = np.ones(len(xyz), bool)
                if support:
                    hit, _, _ = support.tree.intersect_ray_first(
                        support.v, support.f, xyz, np.tile(n, (len(xyz), 1))
                    )
                    seen = hit < 0
                path = skia.Path()
                start = 0
                for line in axes:
                    active = False
                    for j in range(start, start + len(line)):
                        if seen[j]:
                            (path.lineTo if active else path.moveTo)(*xy[j])
                        active = seen[j]
                    start += len(line)
                canvas.drawPath(path, ink)
                for (x, y), ok in zip(xy[start:], seen[start:]):
                    if ok:
                        canvas.drawCircle(
                            x,
                            y,
                            max(2.2, size / 160),
                            skia.Paint(Color=0xFFFBFCFF, AntiAlias=True),
                        )
                        canvas.drawCircle(x, y, max(2.2, size / 160), ink)
            canvas.translate(size + 2, 0)
    finally:
        if renderer:
            renderer.close()
    data = bytes(result.makeImageSnapshot().encodeToData())
    meta = {"views": views, "size": size, "mode": "guides"}
    if "out" in q:
        path = Path(q["out"])
        with path.open("xb") as file:
            file.write(data)
        report["preview"] = dict(meta, path=str(path.resolve()))
    else:
        report["image"] = dict(meta, data=b64(data))
    return report


def preview_panels(q):
    from .designer_axis_panels import wire_view
    from .designer_panel_export import obj
    from .hair.guide_panels import LayeredCut

    paths = {}
    for key, ext in (
        ("out", ".png"),
        ("wire", ".png"),
        ("glb", ".glb"),
        ("cage", ".obj"),
        ("html", ".html"),
    ):
        if key in q:
            file = Path(q[key]).resolve()
            require(
                file.suffix.lower() == ext
                and not file.exists()
                and file.parent.is_dir()
                and file not in paths.values(),
                f"{key} 需要单独的新 {ext} 文件路径",
            )
            paths[key] = file
    guides_only = q.get("stage") == "guides"
    require(
        not guides_only or not (set(paths) - {"out"} or "mode" in q),
        "中轴阶段只支持预览，不生成实体、网页或线框",
    )
    opts = {
        k: q[k]
        for k in ("length", "volume", "part", "curl", "edits", "sheets")
        if k in q
    }
    require(
        "sheets" not in opts or not (set(opts) - {"sheets", "edits"}),
        "自定义发面使用实际毫米坐标，不能混用预设比例",
    )
    cut = LayeredCut(q["seed"], **opts)
    plan = cut.plan()
    level = q.get("level", 3)
    names = {g.name for g in plan if g.level <= level}
    selected = set(q.get("isolate", names))
    require(
        selected and selected <= names,
        "指定发面不存在或不在当前层级中",
        available=sorted(names),
    )
    report = _guide_report(cut, plan)
    report.update(
        stage="guides",
        level=level,
        visibleParts=len(selected),
        visibleGroups=sorted(selected),
    )
    shown = [g for g in plan if g.name in selected]
    framing = _frame(shown, reference() if q.get("head", True) else {})
    report["frame"] = {"centerMm": framing[0].tolist(), "widthMm": framing[1]}
    if guides_only:
        return _draw_guides(shown, q, report, framing)
    model, guides, report, nets, low = _surfaces(cut, plan, report)
    exports = {}
    if "html" in paths:
        from .bob_preview import panel_page

        exports["html"] = panel_page(
            model, guides, report, nets, low, q.get("head", True), reference=reference
        )
    if "wire" in paths:
        exports["wire"] = wire_view(nets, "three", q.get("size", 540))
    _preview(q, model, report, framing=framing)
    if "cage" in paths:
        exports["cage"] = obj(nets)
    for key, data in exports.items():
        with paths[key].open("xb") as f:
            f.write(data)
        report[key] = str(paths[key])
    return report


def preview(q):

    opts = {k: q[k] for k in (*CONTROLS, "fringe", "cut") if k in q}
    model, _, report = grow_bob(q["seed"], **opts)
    return _preview(q, model, report)


def _preview(q, model, report, *, framing=None):
    from .designer_panel_export import glb
    from .designer_preview import review
    from .view import Renderer

    layer = q.get("level", 3)
    visible = {k: p for k, p in model.items() if p.origin["level"] <= layer}
    if "visibleGroups" in report:
        visible = {
            k: p
            for k, p in visible.items()
            if k.removeprefix("hair.") in report["visibleGroups"]
        }
    report.update(level=layer, visibleParts=len(visible))
    if q.get("head", True):
        visible.update(reference())
    if "glb" in q:
        path = Path(q["glb"])
        require(
            path.suffix.lower() == ".glb" and not path.exists(), "请使用新的 GLB 路径"
        )
    params = {
        "views": q.get("views", ["front", "three", "side", "back"]),
        "focus": "body",
        "size": q.get("size", 540),
        "mode": q.get("mode", "contour"),
        "inline": "out" not in q,
    }
    if "out" in q:
        params["out"] = q["out"]
    renderer = Renderer()
    try:
        result = review(renderer, visible, {}, params, framing=framing)
    finally:
        renderer.close()
    report["preview" if "out" in q else "image"] = result
    if "glb" in q:
        binary = glb(model)
        with path.open("xb") as f:
            f.write(binary)
        report["glb"] = str(path.resolve())
    return report
