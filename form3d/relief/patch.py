"""Local coordinates and editable guides derived from the selected triangles, in mm."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.interpolate import CubicSpline
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from ..validation import require, fields, positive, vec


def unit(v):
    d = np.linalg.norm(v, axis=-1, keepdims=True)
    require(np.all(d > 1e-10), "方向不能退化或平行")
    return v / d


def smooth(t):
    t = np.clip(t, 0., 1.)
    return t*t*(3-2*t)


def indices(a, n):
    a = np.asarray(a)
    require(a.ndim == 1 and len(a) and a.dtype.kind in "iu" and a.min() >= 0 and a.max() < n,
            "选区索引无效")
    return a


def graph(v, f):
    e = np.unique(np.sort(np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
    i, j = e.T
    m = csr_matrix((np.linalg.norm(v[i]-v[j], axis=1), (i, j)), shape=(len(v),)*2)
    return m + m.T


def bezier(p, samples):
    """A cubic chain stores each shared end only once."""
    p = np.asarray(p, float)
    require(p.ndim == 2 and 4 <= len(p) <= 1537 and len(p) % 3 == 1 and np.isfinite(p).all(),
            "贝塞尔线需要 3n+1 个点，依次为端点、出柄、入柄、端点")
    t = np.linspace(0., (len(p)-1)//3, samples)
    i = np.minimum(t.astype(int), (len(p)-4)//3)
    u = (t-i)[:, None]
    a, b, c, d = (p[3*i+k] for k in range(4))
    return (1-u)**3*a + 3*(1-u)**2*u*b + 3*(1-u)*u*u*c + u**3*d


def controls(points, t):
    d = CubicSpline(t, points, bc_type="natural")(t, 1)
    h = np.diff(t)[:, None]/3
    return np.vstack([np.stack([points[:-1], points[:-1]+d[:-1]*h,
                                points[1:]-d[1:]*h], axis=1).reshape(-1, 3), points[-1]])


def resample(p, count, closed):
    p = np.asarray(p, float)
    require(p.ndim == 2 and len(p) >= 2+int(closed) and np.isfinite(p).all(), "截面控制点不足")
    if closed and np.linalg.norm(p[-1]-p[0]) > 1e-9:
        p = np.vstack([p, p[0]])
    d = np.r_[0., np.linalg.norm(np.diff(p, axis=0), axis=1).cumsum()]
    require(d[-1] > 1e-8, "截面退化")
    return np.column_stack([np.interp(np.linspace(0, d[-1], count), d, y) for y in p.T])


class Patch:
    def __init__(self, part, spec):
        self.part = part
        fields(spec, "vertices faces box_mm seed_mm radius_mm axis across range_mm border_mm")
        f = part.f
        if "faces" in spec:
            f = f[indices(spec["faces"], len(f))]
        mask = np.ones(len(part.v), bool)
        if "vertices" in spec:
            mask[:] = False
            mask[indices(spec["vertices"], len(mask))] = True
        if "box_mm" in spec:
            a, b = map(vec, spec["box_mm"])
            mask &= ((part.v >= a) & (part.v <= b)).all(1)
        f = f[mask[f].all(1)]
        require(len(f), "没有选到完整三角面")
        ids, ix = np.unique(f, return_inverse=True)
        faces = ix.reshape(-1, 3)
        if "seed_mm" in spec:
            seed = cKDTree(part.v[ids]).query(vec(spec["seed_mm"]))[1]
            radius = positive(spec["radius_mm"], "radius_mm") if "radius_mm" in spec else np.inf
            dist = dijkstra(graph(part.v[ids], faces), indices=seed, limit=radius)
            f = f[(dist[faces] <= radius).all(1) & np.isfinite(dist[faces]).all(1)]
            require(len(f), "种子点周围没有完整三角面")
            ids, ix = np.unique(f, return_inverse=True)
            faces = ix.reshape(-1, 3)
        else:
            require("radius_mm" not in spec, "请提供选区种子点")
        self.ids, self.v, self.f = ids, part.v[ids], faces
        self.graph = graph(self.v, self.f)
        self.region = spec
        self.weight = np.ones(len(ids))
        if len(f) < len(part.f):
            # Shared vertices must stay put, or editing one patch would pull the surrounding mesh.
            selected = np.zeros(len(part.v), int)
            np.add.at(selected, f.ravel(), 1)
            border = np.flatnonzero((selected < np.bincount(part.f.ravel(), minlength=len(mask)))[ids])
            if len(border):
                self.weight[border] = 0.
                if "border_mm" in spec:
                    dist = dijkstra(self.graph, indices=border, min_only=True)
                    self.weight *= smooth(dist/positive(spec["border_mm"], "border_mm"))

    def frame(self):
        spec = self.region
        if "axis" in spec and "across" in spec:
            axis, across = unit(vec(spec["axis"])), vec(spec["across"])
        else:
            eig = np.linalg.eigh(np.cov(self.v.T))[1].T[::-1]
            for e in eig:
                if e[np.argmax(abs(e))] < 0:
                    e *= -1
            axis = unit(vec(spec.get("axis", eig[0])))
            across = vec(spec.get("across", next(e for e in eig if abs(e@axis) < .95)))
        up = unit(np.cross(axis, across))
        self.axes = np.array([np.cross(up, axis), up, axis])
        self.local = self.v @ self.axes.T
        z = self.local[:, 2]
        lo, hi = vec(spec.get("range_mm", [z.min(), z.max()]), 2)
        require(z.min()-1e-6 <= lo < hi <= z.max()+1e-6, "截面范围超出选区")
        self.lo, self.hi = lo, hi
        self.t = (z-lo)/(hi-lo)
        self.weight[(self.t < 0) | (self.t > 1)] = 0
        return self

    def cut(self, t):
        # Stitch intersection segments by their source edges. Do not splice separate loops.
        z = self.local[:, 2]
        # End caps imported from float32 files are often a few ULPs out of plane.
        inset = min(.001, max(1.e-6, 4*np.spacing(np.float32(abs(z).max()))/(self.hi-self.lo)))
        level = self.lo + (self.hi-self.lo)*np.clip(t, inset, 1-inset)
        if np.any(z == level):
            level = np.nextafter(level, self.hi)
        above = z[self.f] >= level
        cross = above != np.roll(above, -1, axis=1)
        a, b = self.f[cross], np.roll(self.f, -1, axis=1)[cross]
        require(len(a) >= 2, "截面未穿过网格", "section", t=float(t))
        edges, inv = np.unique(np.sort(np.c_[a, b], axis=1), axis=0, return_inverse=True)
        a, b = edges.T
        p = self.local[a]+((level-z[a])/(z[b]-z[a]))[:, None]*(self.local[b]-self.local[a])
        adj = [set() for _ in p]
        for i, j in inv.reshape(-1, 2):
            adj[i].add(j)
            adj[j].add(i)
        tips = [i for i, s in enumerate(adj) if len(s)==1]
        require(len(tips) in (0, 2) and max(map(len, adj)) <= 2,
                "截面有多条边或分叉，请缩小选区", "section", t=float(t))
        start = min(tips, key=lambda i:p[i, 0]) if tips else int(np.argmin(p[:, 0]))
        path, visited = [start], {start}
        while adj[path[-1]] - visited:
            j = max(adj[path[-1]]-visited, key=lambda i:p[i, 1])
            path.append(j)
            visited.add(j)
        require(len(path)==len(p), "截面包含不相连的轮廓，请指定局部范围", "section", t=float(t))
        return p[path], not tips

    def sample(self, steps, count=49):
        require(type(steps) is int and 3 <= steps <= 193, "截面数应在 3 到 193 之间")
        require(type(count) is int and 3<=count<=513, "每站采样数应在 3 到 513 之间")
        self.steps = ts = np.linspace(0, 1, steps)
        paths, rings = zip(*(self.cut(t) for t in ts))
        require(len(set(rings))==1, "选区的截面同时有开口和闭环，请调整 range_mm", "section")
        self.closed = rings[0]
        self.contours = np.stack([resample(p, count, self.closed) for p in paths])
        self.lower = np.stack([p[np.argmin(p[:, 0])] for p in paths])
        self.upper = np.stack([p[np.argmax(p[:, 0])] for p in paths])
        self.ridge = np.stack([p[np.argmax(p[:, 1])] for p in paths])
        self.valley = np.stack([p[np.argmin(p[:, 1])] for p in paths])
        # Horizontal extent and vertical mid-depth, independent of triangle density.
        self.center = (self.lower + self.upper)*.5
        self.center[:, 1] = (self.ridge[:, 1]+self.valley[:, 1])*.5
        return self

    def guide(self, name):
        require(name in ("lower","upper","ridge","valley","center"), "未知引导线")
        return getattr(self, name) @ self.axes

    def describe(self):
        curves = {k: controls(self.guide(k), self.steps).tolist()
                  for k in ("lower","upper","center","ridge","valley")}
        return dict(vertices=len(self.v), triangles=len(self.f), closed=self.closed,
                    axis=self.axes[2].tolist(), across=self.axes[0].tolist(),
                    range_mm=[self.lo, self.hi], bezier_mm=curves,
                    sections=[dict(t=float(t), center_mm=(c @ self.axes).tolist(),
                                   profile_mm=(p[:, :2]-c[:2]).tolist())
                              for t, c, p in zip(self.steps,self.center,self.contours)])
