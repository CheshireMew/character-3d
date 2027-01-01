"""Geometry primitives. Keep the source topology immutable between revisions."""
from dataclasses import dataclass, replace
from functools import cached_property
import re

import igl
import numpy as np

from .validation import Problem as Problem, fields as fields, positive as positive, require, vec as vec


def basis(view):
    """Right, up, toward camera, rows. Orthographic; independent of GPU."""
    if view == "top":
        return np.eye(3)
    elevation = 0
    if isinstance(view,dict):
        fields(view,"yaw_deg elevation_deg")
        elevation = view["elevation_deg"]
        view = view["yaw_deg"]
        require(type(view) in (int,float) and type(elevation) in (int,float) and -90<=elevation<=90,
                "yaw_deg 为水平角，elevation_deg 在 -90 到 90 度之间")
    degrees = {"front": 0, "three": 45, "side": 90, "back": 180, "left": -90}
    a = degrees.get(view, view)
    require(type(a) in (int, float) and np.isfinite(a), "视角需为名称或水平角度")
    c, s = np.cos(np.deg2rad(a)), np.sin(np.deg2rad(a))
    b = np.array([[c, s, 0.], [0., 0., 1.], [s, -c, 0.]])
    if elevation:
        c, s = np.cos(np.deg2rad(elevation)), np.sin(np.deg2rad(elevation))
        b[1:] = np.array([[c,-s],[s,c]]) @ b[1:]
    b[np.abs(b) < 1e-14] = 0
    return b


@dataclass(frozen=True, eq=False)
class Part:
    name: str
    v: np.ndarray
    f: np.ndarray
    color: str = "#adc6d0"
    locked: bool = False
    origin: dict = None
    source_ids: np.ndarray = None
    guide: np.ndarray = None  # HairLab XYZ, asymmetric widths, depth, roll
    shading: np.ndarray = None  # optional per-vertex normals, zero selects the geometric normal
    style: dict = None  # Optional cel palette and face drawing. Never changes picking.
    art: np.ndarray = None  # Per-vertex UV and RGBA
    skin: np.ndarray = None  # Four joint indices, then four normalized weights
    morphs: np.ndarray = None  # Immutable source offsets, indexed by design targets
    corners: np.ndarray = None  # Per-triangle UVs at seams, before render-only splits
    texture: np.ndarray = None  # PNG for embedded Blender material layers

    @property
    def has_uv(self):
        return self.art is not None and not (self.origin or {}).get("_color_only",False)

    def __post_init__(self):
        require(isinstance(self.name, str) and re.fullmatch(r"[\w.:-]+", self.name),
                "部件 ID 请使用文字、数字、下划线、短横线、冒号或点")
        require(type(self.locked) is bool and re.fullmatch(r"#[0-9a-fA-F]{6}", self.color),
                "locked 必须是布尔值，color 需形如 #abcdef")
        v = np.ascontiguousarray(self.v, dtype=np.float64)
        f = np.asarray(self.f)
        require(v.ndim == 2 and v.shape[1] == 3 and len(v) and np.isfinite(v).all(),
                f"{self.name} 顶点无效")
        require(f.ndim == 2 and f.shape[1] == 3 and len(f) and f.dtype.kind in "iu"
                and f.min() >= 0 and f.max() < len(v), f"{self.name} 三角面索引无效")
        f = np.ascontiguousarray(f, dtype=np.int64)
        for key, cols in (("art", 6), ("skin", 8)):
            raw = getattr(self, key)
            if raw is None:
                continue
            a = np.ascontiguousarray(raw, dtype=np.float32)
            require(a.shape == (len(v), cols) and np.isfinite(a).all(), f"{self.name} {key} 数据无效")
            if key == "skin":
                require(a.min() >= 0 and np.all(a[:, :4] == np.floor(a[:, :4])) and
                        np.allclose(a[:, 4:].sum(1), 1., atol=2e-5), "关节编号或蒙皮权重异常")
            a.setflags(write=False)
            object.__setattr__(self, key, a)
        if self.shading is not None:
            a = np.ascontiguousarray(self.shading,dtype=np.float32)
            require(a.shape==v.shape and np.isfinite(a).all(), "顶点法线与几何不匹配")
            a.setflags(write=False)
            object.__setattr__(self,"shading",a)
        for key in ("morphs", "corners", "texture"):
            a = getattr(self, key)
            if a is not None:
                a.setflags(write=False)
        for key, a in (("v", v), ("f", f), ("source_ids", self.source_ids), ("guide", self.guide)):
            if a is not None:
                if key == "guide":
                    sides = (self.origin or {}).get("sides", 0)
                    require(a.ndim == 2 and a.shape[1] in (7, 12, 12+sides) and np.isfinite(a).all(), "发束导向数据无效")
                if key == "source_ids":
                    require(a.shape == (len(v),) and a.dtype.kind in "iu", "源顶点映射无效")
                a.setflags(write=False)
                object.__setattr__(self, key, a)

    @cached_property
    def eye_rim(self):
        """Sick's eye sockets roll back into the face at a sharp UV seam."""
        o = self.origin or {}
        if (self.corners is None or o.get("kind") != "base" or o.get("region") != "face"
                or o.get("version") not in ("sick", "sick-head")):
            return None
        # Only the two socket islands meet the facial island in these UV bands.
        # Work in UV space so the seam stays fixed even during a blink or a pose.
        u, v = self.corners.transpose(2, 0, 1)
        socket = (np.abs(u - .5) > .39) & (v > .31) & (v < .42)
        face = (np.abs(u - .5) < .13) & (v > .29) & (v < .32)
        rim = np.intersect1d(self.f[socket], self.f[face])
        if not len(rim):
            return None
        return rim, self.f[(np.isin(self.f, rim) & face).any(axis=1)]

    @cached_property
    def geometric_normals(self):
        n = np.nan_to_num(igl.per_vertex_normals(self.v,self.f))
        if self.eye_rim is not None:
            # The hidden socket triangles are much larger than the moving lids.
            # Their opposite normals must not cancel the exterior skin normals.
            rim, outer = self.eye_rim
            a, b, c = self.v[outer].transpose(1, 0, 2)
            summed = np.zeros_like(self.v)
            np.add.at(summed, outer, np.cross(b - a, c - a)[:, None, :])
            length = np.linalg.norm(summed[rim], axis=1)
            ok = length > 1.e-12
            n[rim[ok]] = summed[rim[ok]] / length[ok, None]
        return n

    @cached_property
    def normals(self):
        if self.shading is None:
            return self.geometric_normals
        n=self.geometric_normals.copy()
        ids = np.any(self.shading!=0.,axis=1)
        n[ids] = self.shading[ids]
        return n

    @cached_property
    def tree(self):
        aabb = igl.AABB()
        aabb.init(self.v, self.f)
        return aabb

    @cached_property
    def bounds(self):
        return np.stack((self.v.min(0), self.v.max(0)))

    def summary(self):
        return dict(id=self.name, vertices=len(self.v), triangles=len(self.f), locked=self.locked,
                    custom_normals=self.shading is not None, bound=self.skin is not None,
                    paint_data=self.art is not None,
                    bounds_mm=self.bounds.tolist(), style=self.style,
                    origin={k: v for k, v in (self.origin or {}).items() if not k.startswith("_")})

    def updated(self, v):
        return replace(self, v=v)

    def hits(self, origin, direction):
        hits = self.tree.intersect_ray(self.v, self.f, origin[None], direction[None])[0]
        for index, distance, u, v in hits:
            face = self.f[index]
            weights = np.array([1-u-v, u, v])
            point = weights @ self.v[face]
            guide = {}
            if self.guide is not None:
                stations = face//self.origin["sides"]
                stations[face == len(self.v)-2] = 0
                stations[face == len(self.v)-1] = len(self.guide)-1
                mm = np.r_[0., np.cumsum(np.linalg.norm(np.diff(self.guide[:, :3], axis=0), axis=1))]
                at = float(weights @ mm[stations])
                guide = dict(lock=self.origin["lock"], station=int(np.argmin(abs(mm-at))),
                             at=float(np.clip(at/mm[-1], 0., 1.)))
            yield dict(part=self.name, triangle=index, vertices=face.tolist(),
                       source_vertices=self.source_ids[face].tolist() if self.source_ids is not None else None,
                       barycentric=weights.tolist(), point_mm=point.tolist(), distance_mm=float(distance), **guide)

    @cached_property
    def graph(self):
        from scipy.sparse import csr_matrix
        e = np.unique(np.sort(self.f[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0)
        weights = np.linalg.norm(self.v[e[:, 0]]-self.v[e[:, 1]], axis=1)
        return csr_matrix((weights, (e[:, 0], e[:, 1])), shape=(len(self.v), len(self.v)))


def loft(rings, tip=None):
    """Connect perimeter samples with an optional final pole. Cap ends with fans."""
    p = np.asarray(rings, dtype=float)
    require(p.ndim == 3 and p.shape[0] >= 2 and p.shape[1] >= 3 and p.shape[2] == 3,
            "至少需要两圈截面，每圈至少三个三维点")
    n, sides, _ = p.shape
    a = np.arange((n-1)*sides)
    b = np.where(a % sides == sides-1, a+1-sides, a+1)
    s = np.arange(sides)
    t = (s+1) % sides
    bottom, top = n*sides, n*sides+1
    triangles = np.vstack((np.c_[a, b, b+sides], np.c_[a, b+sides, a+sides],
                           np.c_[t, s, np.full(sides, bottom)],
                           np.c_[s+bottom-sides, t+bottom-sides, np.full(sides, top)]))
    return np.vstack((p.reshape(-1, 3), p[0].mean(0), p[-1].mean(0) if tip is None else tip)), triangles


def primitive(row):
    """z, center x, center y, x radius, y radius and optional angle in degrees."""
    fields(row, "kind id sections sides color locked")
    sections = row["sections"]
    sides = row.get("sides", 32)
    require(type(sides) is int and 3 <= sides <= 2048, "sides 范围 3 至 2048")
    rings = []
    theta = np.arange(sides) * (2*np.pi/sides)
    for section in sections:
        z, x, y, rx, ry, angle = vec([*section, 0] if len(section) == 5 else section, 6)
        require(rx > 0 and ry > 0 and (not rings or z > rings[-1][0, 2]), "截面半径应为正，Z 递增")
        c, s = np.cos(np.deg2rad(angle)), np.sin(np.deg2rad(angle))
        dx, dy = np.cos(theta)*rx, np.sin(theta)*ry
        rings.append(np.c_[x+c*dx-s*dy, y+s*dx+c*dy, np.full(sides, z)])
    return loft(rings)
