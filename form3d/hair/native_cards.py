"""Native card format, coordinate conversion and geometry construction."""
import json
from pathlib import Path

import numpy as np

from ..geometry import Part
from ..glb_space import from_world
from ..validation import fields, require, vec
from .geometry import length

RELEASE = "2f954d5cc13185709af45dfa0940d4b9310b838c"


SOURCE = "id path cards space center_mm locks scalp samples material gravity spacing_mm stage color locked"


LOCK = "id group shape edges_mm edge_fit depth_mm tip_mm protect_through max_error_px"


STAGES = ("natural", "combed", "curled")


SPACES = ("y-up-m", "z-up-m")


def backend():
    try:
        from .._vendor.hairdeck.cards import mesh
    except ImportError as exc:
        raise ValueError(
            f"HairDeck 原生模块加载失败，检查本地快照和 trimesh。{exc}"
        ) from exc
    return mesh


def read_cards(path):
    items = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(items, list) and items, "需要非空的 HairDeck JSON 发片数组")
    return items


def sequence(item):
    fields(item, "shape seq colors")
    require(
        item["shape"] in ("triangle", "square"),
        "HairDeck 截面必须是 triangle 或 square",
    )
    seq = np.asarray(item["seq"], float)
    require(
        seq.ndim == 2
        and seq.shape[1] == 8
        and len(seq) >= 3
        and np.isfinite(seq).all(),
        "HairDeck 每片至少三行，每行八列。五列 CHARM 数据不能用此入口",
    )
    require(
        np.all(seq[:, 3:5] >= 0) and np.any(seq[:, 3] > 0), "宽厚不能为负，发片需要宽度"
    )
    require(
        np.all(length(np.diff(seq[:, :3], axis=0)) > 1e-10), "发片有重合的相邻控制点"
    )
    return seq


def world(xyz, space, center):
    require(space in SPACES, "space 需要 y-up-m 或 z-up-m")
    if space == "y-up-m":
        xyz = from_world(xyz)
    return xyz * 1000.0 + center


def mesh_card(item, space, center):
    seq = sequence(item)
    hd = backend()
    t = hd.tangents(seq[:, :3])
    require(
        np.all(length(t) > 0.99) and length(np.cross(seq[0, 5:8], t[0])) > 1e-9,
        "HairDeck 根部宽轴和切线不能重合，检查根部和折返点",
    )
    v, f = hd.card_mesh_vf(seq, hd.SHAPE_NAMES.index(item["shape"]))
    return world(v, space, center), f, hd.card_uv(seq)


def scalp_spec(spec):
    fields(spec, "center_mm radii_mm")
    r = vec(spec["radii_mm"])
    require(np.all(r > 0), "头皮椭球的三个半径必须为正")
    return {"center": vec(spec["center_mm"]), "radii": r}


def surface_margin(v, f, scalp):
    """Min normalized radius over whole triangles. Return signed, scaled margin, not SDF."""
    import igl

    head = scalp_spec(scalp)
    p = (v - head["center"]) / head["radii"]
    tri = p[f]
    active = length(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])) > 1e-16
    require(active.any(), "发片没有有效三角面")
    d2 = igl.point_mesh_squared_distance(np.zeros((1, 3)), p, f[active])[0]
    return float((np.sqrt(d2[0]) - 1) * min(head["radii"]))


def make(name, item, space, center, color, geometry=None, locked=True, **meta):
    v, f, uv = mesh_card(item, space, center) if geometry is None else geometry
    rgb = np.ones((len(v), 3))
    if "colors" in item:
        colors = np.asarray(item["colors"], float)
        require(
            colors.ndim == 2
            and colors.shape[1] == 3
            and len(colors)
            and np.all((0 <= colors) & (colors <= 1)),
            "colors 需要 0 到 1 的 RGB 数组",
        )
        rgb = backend().card_vertex_colors(item["seq"], colors)
        rgb = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    origin = dict(
        kind="hairdeck",
        shape=item["shape"],
        mesher=RELEASE,
        space=space,
        center_mm=center.tolist(),
        _card=item,
        **meta,
    )
    return Part(
        name,
        v,
        f,
        color or ("#ffffff" if "colors" in item else "#393148"),
        locked,
        origin,
        art=np.c_[uv, rgb, np.ones(len(v))],
    )


def geometry_result(vertices, faces, actual, indices, tolerance=1e-6):
    same_size = actual.shape == vertices.shape
    error = float(length(actual - vertices).max()) if same_size else None
    exact = np.array_equal(indices, faces)
    # An upstream GLB may omit flat triangles at a zero width or thickness.
    # Never silently accept this as identical face indexing.
    flat_only = False
    if not exact and len(indices) < len(faces):
        a, b, c = vertices[faces].transpose(1, 0, 2)
        keep = length(np.cross(b - a, c - a)) > 1e-12
        flat_only = np.array_equal(indices, faces[keep])
    return {
        "vertices": len(actual),
        "triangles": len(indices),
        "max_error_mm": error,
        "indices_equal": exact,
        "omitted_flat_faces": len(faces) - len(indices) if flat_only else 0,
        "passed": bool(same_size and error <= tolerance and exact),
    }
