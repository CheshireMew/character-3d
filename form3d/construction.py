"""Parametric ears, implicit solids and topology edits, in millimetres."""
from collections import defaultdict

import igl
import numpy as np

from .validation import fields, positive, require, vec


def field(spec):
    """Smooth unions of capsules and ellipsoids. Negative samples are inside."""
    fields(spec, "kind id color locked shapes cell_mm bounds_mm")
    spacing = positive(spec["cell_mm"], "cell_mm")
    lo, hi = (vec(p) for p in spec["bounds_mm"])
    size = np.ceil((hi-lo)/spacing)+1
    require((size >= 3).all() and np.prod(size) <= 3_000_000, "请调整采样框或增大 cell_mm")
    dims = tuple(map(int, size))
    shapes = []
    for row in spec["shapes"]:
        smooth = positive(row["smooth_mm"], "smooth_mm") if "smooth_mm" in row else 0.
        if "center" in row:
            fields(row, "center radii smooth_mm")
            r = vec(row["radii"])
            require((r > 0).all(), "椭球半径需为正")
            shapes.append((vec(row["center"]), None, r, smooth))
        else:
            fields(row, "start end radius_mm smooth_mm")
            a, b = vec(row["start"]), vec(row["end"])
            require(np.linalg.norm(b-a) > 1e-7, "胶囊两端不能重合")
            shapes.append((a, b-a, positive(row["radius_mm"], "radius_mm"), smooth))
    require(shapes, "至少需要一个实体")

    def distance(points):
        d = None
        for origin, axis, r, k in shapes:
            q = points-origin
            if axis is None:
                x = (np.linalg.norm(q/r, axis=1)-1)*r.min()
            else:
                u = np.clip(q @ axis/np.dot(axis, axis), 0., 1.)
                x = np.linalg.norm(q-u[:, None]*axis, axis=1)-r
            if d is None:
                d = x
            elif k:
                d = -np.logaddexp(-d*4/k, -x*4/k)*(k/4)
            else:
                d = np.minimum(d, x)
        return d

    return extract(distance, lo, hi, spacing)


def ear(spec):
    """Sweep a closed ear from the concha to the helix and around its back."""
    from .surfaces import strip_faces
    fields(spec,"kind id center_mm side tall_mm deep_mm rim_mm lean flare tilt cell_mm locked color")
    side = spec["side"]
    require(side in (-1,1), "side 需要 -1 或 1")
    tall = positive(spec.get("tall_mm",25),"tall_mm")
    deep = positive(spec.get("deep_mm",14),"deep_mm")
    rim = positive(spec.get("rim_mm",4),"rim_mm")
    require(rim < min(deep,tall), "耳缘过厚")
    pitch = positive(spec.get("cell_mm",1.8),"cell_mm")
    lean,flare,tilt = vec([spec.get("lean",.14),spec.get("flare",.34),spec.get("tilt",.07)])
    count = int(np.clip(np.ceil(np.pi*(tall+deep)/pitch),32,512))
    angle = np.arange(count)*(2*np.pi/count)
    rings = []
    for radius, out in ((.18,.18),(.45,.28),(.63,.84),(.74,.55),(.86,1.08),
                        (.96,.92),(1.,.35),(.96,-.5),(.74,-.93),(.35,-1.)):
        height = radius*np.sin(angle)
        z = height*tall
        y = deep*radius*np.cos(angle)*(1+.22*height)+lean*z
        x = side*(rim*out+tilt*z+flare*y)
        rings.append(np.column_stack([x,y,z]))
    idx = np.arange(len(rings)*count).reshape(-1,count)
    n = idx.size
    v = np.vstack((*rings,[side*.14*rim,0,0],[-side*rim,0,0])) + vec(spec["center_mm"])
    f = np.vstack((strip_faces(idx,True),np.c_[idx[0],np.full(count,n),np.roll(idx[0],-1)],
                   np.c_[idx[-1],np.roll(idx[-1],-1),np.full(count,n+1)]))
    return v, f[:,::-1] if side==1 else f


def extract(distance,lo,hi,spacing):
    size=np.ceil((hi-lo)/spacing)+1
    require((size>=3).all() and np.prod(size)<=3_000_000,"调整采样范围或间隔")
    dims=tuple(map(int,size))
    grid = np.indices(dims[::-1], dtype=float).reshape(3, -1)[::-1].T
    grid = np.ascontiguousarray(lo+grid*((hi-lo)/(size-1)))
    samples = distance(grid)
    volume = samples.reshape(dims[::-1])
    require(all((np.take(volume, (0, -1), axis=i) > 0).all() for i in range(3)),
            "实体碰到采样框，请扩大 bounds_mm")
    require(samples.min() < 0, "实体过小或未进入采样框")
    samples[abs(samples) < spacing*1e-6] = spacing*1e-6
    vertices, faces, _ = igl.marching_cubes(samples, grid, *dims, 0.)
    # Orient via the sampled field, without moving any extracted zero crossing.
    from scipy.ndimage import map_coordinates
    slopes = np.gradient(volume, *((hi-lo)/(size-1))[::-1])
    def gradient(v):
        at = ((v-lo)/(hi-lo)*(size-1))[:,::-1].T
        return np.column_stack([map_coordinates(d,at,order=1,mode="nearest") for d in slopes[::-1]])
    # Collapse identical corners when the zero set went exactly through a grid point.
    _, representatives, inverse = np.unique(np.round(vertices/spacing, 7), axis=0,
                                            return_index=True, return_inverse=True)
    vertices = vertices[representatives]
    faces = inverse.reshape(-1)[faces]
    faces = faces[(faces != np.roll(faces, 1, axis=1)).all(axis=1)]
    a, b, c = vertices[faces].transpose(1, 0, 2)
    normals = np.cross(b-a, c-a)
    if np.sum(normals*gradient((a+b+c)/3)) < 0:
        faces = faces[:, ::-1]
    return vertices, faces


def refine(v, f, settings):
    """Mark shared edges once. Split each incident triangle using the same midpoint."""
    fields(settings, "edge_mm center_mm radius_mm")
    edge = positive(settings["edge_mm"], "edge_mm")
    require(("center_mm" in settings) == ("radius_mm" in settings), "局部加密需要中心和半径")
    local = "center_mm" in settings
    if local:
        center = vec(settings["center_mm"])
        radius = positive(settings["radius_mm"], "radius_mm")
    for _ in range(16):
        require(len(f) <= 600000, "加密过多，请增大 edge_mm 或缩小区域")
        edges, owner = np.unique(np.sort(f[:, [[0, 1], [1, 2], [2, 0]]], axis=2).reshape(-1, 2),
                                 axis=0, return_inverse=True)
        a, b = v[edges].transpose(1, 0, 2)
        mid = (a+b)*.5
        split = np.linalg.norm(a-b, axis=1) > edge*(1+1e-9)
        if local:
            split &= np.linalg.norm(mid-center, axis=1) <= radius
        if not split.any():
            return v, f
        index = np.full(len(edges), -1)
        index[split] = np.arange(split.sum())+len(v)
        v = np.vstack((v, mid[split]))
        mids = index[owner.reshape(-1, 3)]
        marked = (mids >= 0) @ np.array([1, 2, 4])
        result = [f[marked == 0]]
        for flag in range(1, 8):
            mask = marked == flag
            if not mask.any():
                continue
            # Rotate the triangle until the cut edges are AB, AB+BC, or all three.
            shift = {1:0, 2:1, 4:2, 3:0, 6:1, 5:2, 7:0}[flag]
            a, b, c = np.roll(f[mask], -shift, axis=1).T
            x, y, z = np.roll(mids[mask], -shift, axis=1).T
            if flag in (1, 2, 4):
                result.extend((np.c_[a, x, c], np.c_[x, b, c]))
            elif flag == 7:
                result.extend((np.c_[a, x, z], np.c_[x, b, y], np.c_[z, y, c], np.c_[x, y, z]))
            else:
                result.extend((np.c_[a, x, c], np.c_[x, b, y], np.c_[x, y, c]))
        f = np.vstack(result)
    raise ValueError("加密未收敛，请调整采样间距")


def trim(v, f, settings):
    """Keep the positive half of a plane. Return ordered border chains, including open ends."""
    fields(settings, "point_mm normal")
    normal = vec(settings["normal"])
    require(np.linalg.norm(normal) > 1e-9, "裁切法向不能为零")
    signed = (v-vec(settings["point_mm"])) @ (normal/np.linalg.norm(normal))
    signed[abs(signed) < 1e-9] = 0
    kept = signed >= 0
    whole = kept[f].all(axis=1)
    mixed = kept[f].any(axis=1) & ~whole
    require(mixed.any(), "裁切面没有穿过模型")
    cuts, new_points, new_faces = {}, [], []
    for tri in f[mixed]:
        polygon = []
        for a, b in zip(tri, np.roll(tri, -1)):
            if kept[a]:
                polygon.append(a)
            if signed[a]*signed[b] < 0:
                key = (min(a, b), max(a, b))
                if key not in cuts:
                    cuts[key] = len(v)+len(new_points)
                    new_points.append(v[a]+(v[b]-v[a])*signed[a]/(signed[a]-signed[b]))
                polygon.append(cuts[key])
        for j in range(2, len(polygon)):
            new_faces.append((polygon[0], polygon[j-1], polygon[j]))
    all_v = np.vstack((v, np.asarray(new_points).reshape(-1, 3)))
    faces = np.vstack((f[whole], np.asarray(new_faces, dtype=int).reshape(-1, 3)))
    require(len(faces), "裁切后没有剩余面")
    ids, inverse = np.unique(faces.reshape(-1), return_inverse=True)
    faces = inverse.reshape(-1, 3)
    plane = np.r_[signed == 0, np.ones(len(new_points), dtype=bool)][ids]
    edges = faces[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2)
    on = edges[plane[edges].all(axis=1)]
    edge, counts = np.unique(np.sort(on, axis=1), axis=0, return_counts=True)
    graph = defaultdict(set)
    for a, b in edge[counts == 1].tolist():
        graph[a].add(b)
        graph[b].add(a)
    require(graph and max(map(len, graph.values())) <= 2, "截面退化或分支，无法识别连续边界")
    loops = []
    while graph:
        start = next((n for n, neighbours in graph.items() if len(neighbours) == 1), min(graph))
        path = [start]
        while path[-1] in graph:
            a = path[-1]
            b = min(graph[a])
            for p, q in ((a, b), (b, a)):
                graph[p].remove(q)
                if not graph[p]:
                    del graph[p]
            path.append(b)
        loops.append(path)
    return all_v[ids], faces, loops
