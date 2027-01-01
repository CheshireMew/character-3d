"""Dye masks for the Sick 1.1 UV atlas, independent of pose and vertex positions."""

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from .validation import require


# Islands are indexed by the first UV coordinate in lexicographic order, not
# by Blender's object/vertex indices. Refitting the mesh leaves these intact.
# A face has 80 islands, including expression-only eyes inside the head.
_REGIONS = {
    "face": {
        "iris": ("虹膜", "#ab686e", (2, 57)),
        "irisLeft": ("画面左虹膜", "#ab686e", (2,)),
        "irisRight": ("画面右虹膜", "#ab686e", (57,)),
        "pupil": ("瞳孔", "#76404a", (18, 62)),
        "glint": ("眼睛高光", "#ffffff", (19, 26, 28, 29, 55, 58, 59, 61)),
        "sclera": ("眼白", "#fffafa", (0, 70)),
        "brows": ("眉毛", "#756768", (20, 63)),
        "lashes": (
            "眼线与睫毛",
            "#47414a",
            (3, 4, 6, 7, 8, 9, 10, 12, 13, 14, 15, 17, 65, 66, 67, 68, 69, 71, 73, 74, 75, 76, 78, 79),
        ),
        "skin": ("脸和耳朵", "#fcf2eb", (5, 21, 23, 24, 54, 60, 77)),
        "blush": ("腮红", "#ef9291", (21,)),
        "lips": ("唇色", "#ce737e", (21, 41)),
        "tongue": ("舌头", "#b36568", (39, 42)),
    },
    "body": {
        "skin": ("身体肤色", "#fcf2eb", ()),
        "nails": ("指甲", "#df5253", (13, 17, 20, 23, 26, 28, 31, 34, 38, 43)),
        "toenails": ("脚趾甲", "#df6060", (14, 16, 19, 22, 25, 30, 33, 35, 39, 44)),
    },
    "top": {
        "fabric": ("衣身", "#4b494f", (7, 9, 10)),
        "sleeves": ("衣袖", "#49474d", (0, 13)),
        "collar": ("衣领", "#5b5a5d", (3, 5, 6, 14)),
        "tie": ("领结与缎带", "#de6265", (1, 2, 4, 8, 11, 12, 15, 16)),
        "trim": ("袖子花纹", "#ab5052", (0, 13)),
    },
    "skirt": {
        "fabric": ("裙身", "#4a484e", (0,)),
        "trim": ("裙摆花纹", "#ae5455", (0,)),
    },
    "socks": {
        "left": ("画面左袜", "#4f4e52", (0, 1, 2)),
        "right": ("画面右袜", "#4f4e52", (3, 4, 5)),
    },
}

_ISLAND_COUNTS = {"face": 80, "body": 53, "top": 17, "skirt": 1, "socks": 6}


@lru_cache(maxsize=8)
def _islands(key, corners):
    uv = np.frombuffer(corners, dtype="<f4").reshape(-1, 3, 2)
    points, indices = np.unique(uv.reshape(-1, 2), axis=0, return_inverse=True)
    triangles = indices.reshape(-1, 3)
    # Corners at seams can have different UVs even when they share a vertex.
    edges = np.vstack((triangles[:, :2], triangles[:, 1:]))
    graph = coo_matrix((np.ones(len(edges), dtype=np.uint8), edges.T), shape=(len(points),) * 2)
    count, labels = connected_components(graph, directed=False)
    if count != _ISLAND_COUNTS[key]:
        return None
    return uv, labels[triangles[:, 0]]


def _atlas(p):
    origin = p.origin or {}
    key = origin.get("region")
    if key == "clothing":
        key = {"Cloth": "top", "Skirt": "skirt", "Socks": "socks"}.get(origin.get("object"))
    if origin.get("version") not in ("sick", "sick-head") or key not in _REGIONS or not p.has_uv:
        return None
    uv = p.corners if p.corners is not None else p.art[p.f, :2]
    corners = np.asarray(uv, dtype="<f4").tobytes()
    if _islands(key, corners) is None:
        return None
    return key, corners


def _textile(p):
    path = Path((p.origin or {}).get("image") or "")
    return path if path.is_file() else None


def catalog(scene):
    """Omit procedural replacements and unrelated imported UV layouts."""
    result = {}
    for name, p in scene.items():
        atlas = _atlas(p)
        if atlas is not None:
            result[name] = [
                dict(id=k, label=label, color=tone)
                for k, (label, tone, _) in _REGIONS[atlas[0]].items()
                if k != "trim" or _textile(p)
            ]
    return result


def _painted_detail(region, size):
    # Coordinates calibrated by intersecting the rest mesh at the mouth line
    # and the cheekbones. Both share the large face UV island with the skin.
    width, height = size
    scale = 740.0
    y, x = np.ogrid[:height, :width]
    x = np.abs((x.astype("f") + 0.5) * scale / width - scale * 0.5)
    y = (y.astype("f") + 0.5) * scale / height
    if region == "blush":
        distance = ((x - 57.0) / 32.0) ** 2 + ((y - 244.0 - 0.095 * (x - 57.0)) / 15.0) ** 2
        weight = np.maximum(0.0, 1.0 - distance) ** 2
    else:
        # A tapered lip with two upper lobes around the narrow mouth seam.
        axis = 283.6 + 0.18 * x
        radius = np.where(y < axis, 3.4 + 1.4 * np.exp(-(((x - 4.0) / 3.0) ** 2)), 5.2)
        distance = (x / 16.0) ** 2 + ((y - axis) / radius) ** 2
        weight = np.clip((1.0 - distance) * 1.5, 0.0, 1.0)
        weight *= weight * (3.0 - 2.0 * weight)
    return Image.fromarray(np.round(weight * 255.0).astype("uint8"))


@lru_cache(maxsize=3)
def _embroidery(path, stamp, size):
    # Original sleeve and skirt embroidery is painted on the same island.
    # Subtract neutral grey by measuring the red chroma of the base atlas.
    with Image.open(path) as src:
        src.thumbnail(size, Image.Resampling.LANCZOS)
        r, g, b = src.convert("RGB").resize(size).split()
    chroma = ImageChops.subtract(r, ImageChops.lighter(g, b))
    return chroma.point(lambda x: min(255, max(0, (x - 3) * 4)))


@lru_cache(maxsize=14)
def _mask(key, corners, region, size, textile):
    uv, labels = _islands(key, corners)
    table = _REGIONS[key]
    wanted = table[region][2]
    if key == "body" and region == "skin":
        wanted = tuple(set(range(53)).difference(table["nails"][2], table["toenails"][2]))
    selected = np.isin(labels, wanted)
    image = Image.new("L", size)
    draw = ImageDraw.Draw(image)
    polygons = np.floor(uv[selected] * size).astype(int).reshape(-1, 6)
    for tri in polygons.tolist():
        draw.polygon(tri, fill=255)
    # Provide a narrow sampling margin for bilinear filtering across UV seams.
    image = image.filter(ImageFilter.MaxFilter(3))
    if region in ("lips", "blush"):
        image = ImageChops.multiply(image, _painted_detail(region, size))
        if region == "lips":
            seam = ImageDraw.Draw(image)
            for tri in np.floor(uv[labels == 41] * size).astype(int).reshape(-1, 6).tolist():
                seam.polygon(tri, fill=255)
    if textile:
        trim = _embroidery(*textile, size)
        image = ImageChops.multiply(image, trim if region == "trim" else ImageChops.invert(trim))
    return image


def mask(p, region, size):
    """Return a writable, 8-bit coverage image in the part's texture coordinates."""
    atlas = _atlas(p)
    require(
        atlas is not None and isinstance(region, str) and region in _REGIONS[atlas[0]],
        "该部件不支持此染色区域",
        "mapping",
        part=p.name,
        region=region,
    )
    key, corners = atlas
    textile = None
    if (key == "top" and region in ("trim", "sleeves")) or key == "skirt":
        path = _textile(p)
        if path:
            textile = (path, path.stat().st_mtime_ns)
        else:
            require(region != "trim", "没有可识别花纹的原版面料贴图", part=p.name)
    return _mask(key, corners, region, tuple(size), textile).copy()
