"""Uncoloured single-tree volume preview. The project mesh is never loaded or written."""

from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from .designer_axis_loft import sample_section, skin
from .designer_axis_types import number
from .geometry import Part
from .glb_space import meters
from .hair.surface_constraints import check_faces, closed_lock
from .validation import fields, require


def section(c, options):
    fields(options, "width thickness taper twist")
    width = options.get("width", min(24, 0.16 * c["length"]))
    depth = options.get("thickness", min(width * 0.38, 6))
    taper = options.get("taper", 0.49)
    twist = options.get("twist", 0)
    require(
        all(number(v) for v in (width, depth, taper, twist))
        and 0 < width <= 120
        and 0 < depth <= width
        and 0.20 <= taper <= 0.85
        and abs(twist) <= 120,
        f"{c['id']} 截面参数无效",
    )
    return width, depth, taper, twist


def sweep(c, spec):
    width, depth = spec[:2]
    n = int(np.clip(np.ceil(c["length"] / 1.45), 24, 180))
    p, w, h, shape = sample_section(c, spec, n)
    k = 28
    a = np.arange(k) * 2 * np.pi / k
    x = np.cos(a)
    y = np.sin(a) * (0.80 + 0.20 * np.sin(a) ** 2)
    section = (
        width * w[:, None, :] * x[None, :, None]
        + depth * h[:, None, :] * y[None, :, None]
    )
    rings = p[:, None, :] + 0.5 * shape[:, None, None] * section
    verts = np.vstack([rings[1:-1].reshape(-1, 3), p[[0, -1]]])
    ids = np.arange((n - 1) * k).reshape(-1, k)
    i, j = ids[:-1].ravel(), np.roll(ids[:-1], -1, axis=1).ravel()
    faces = np.vstack(
        [
            np.c_[i, j, j + k],
            np.c_[i, j + k, i + k],
            np.c_[np.roll(ids[0], -1), ids[0], np.full(k, len(verts) - 2)],
            np.c_[ids[-1], np.roll(ids[-1], -1), np.full(k, len(verts) - 1)],
        ]
    ).astype(np.int64)
    return verts, faces


def build(curves, root, sections):
    rows = [c for c in curves if c["root"] == root]
    require(rows and rows[0]["id"] == root, "请指定主轴编号")
    require(
        isinstance(sections, dict) and sections.keys() <= {r["id"] for r in rows},
        "截面编号不属于这棵树",
    )
    specs = {r["id"]: section(r, sections.get(r["id"], {})) for r in rows}
    if len(rows) > 1:
        part = skin(rows, specs)
        vertices, faces = part.v, part.f
        forks = part.origin["fork_vertices"]
    else:
        forks = []
        vertices, faces = sweep(rows[0], specs[root])
        check_faces(Part("hair.axis", vertices, faces))
    part = closed_lock(vertices, faces, {"lock": root, "kind": "axis_preview", "fork_vertices": forks})
    tree = cKDTree(vertices)
    for row in rows:
        require(
            tree.query(row["samples"][-1])[0] < 0.05,
            f"{row['id']} 的发尖被覆盖，请减小宽度或拉开发梢",
        )
    return part, rows


def preview(curves, q):
    root = q.get("root")
    sections = {r["id"]: r["section"] for r in curves if r["root"] == root}
    for key, overrides in q.get("sections", {}).items():
        fields(overrides, "width thickness taper twist")
        sections[key] = {**sections.get(key, {}), **overrides}
    part, rows = build(curves, root, sections)
    report = {
        "root": root,
        "axes": [r["id"] for r in rows],
        "sections": sections,
        "triangles": len(part.f),
        "sharedForks": len(part.origin["fork_vertices"]),
        "connected": True,
        "closed": True,
        "selfIntersections": 0,
    }
    return present(part, q, report)


def grow_preview(q):
    from .hair.growth import LIMITS, grow

    result = grow(q["seed"], **{k: q[k] for k in LIMITS if k in q})
    return present(result.part, q, dict(result.report))


def present(part, q, report):
    from .designer_preview import review
    from .view import Renderer

    params = {
        "views": q.get("views", ["front", "three", "side"]),
        "size": q.get("size", 680),
        "mode": q.get("mode", "contour"),
        "focus": "body",
        "inline": "out" not in q,
    }
    require(params["mode"] in ("contour", "geometry"), "仅支持无色预览")
    if "out" in q:
        params["out"] = q["out"]
    model = None
    if "glb" in q:
        import trimesh

        target = Path(q["glb"])
        require(
            target.suffix.lower() == ".glb" and not target.exists(),
            "请使用新的 .glb 路径",
        )
        # glTF uses metres and Y up.
        v = meters(part.v)
        model = trimesh.Trimesh(vertices=v, faces=part.f, process=False).export(
            file_type="glb", include_normals=True
        )
    renderer = Renderer()
    try:
        image = review(renderer, {part.name: part}, {}, params)
    finally:
        renderer.close()
    if "out" in q:
        report["preview"] = image
    else:
        report["image"] = image
    if model:
        with target.open("xb") as f:
            f.write(model)
        report["glb"] = str(target.resolve())
    return report
