"""Editable cross-sections and linked cloth. Profile maths adapted from
Anime Pilot models/head.ts (Andrew DiZenzo, MIT, see LICENSE-anime-pilot.txt).
Z up. From the front, u increases toward +X. Surface rows run bottom to top.
"""
from dataclasses import replace

import numpy as np
from scipy.interpolate import PchipInterpolator

from .geometry import fields, loft, positive, require, vec

COLUMNS = ("z", "half", "front", "back", "cy", "power", "cx")
RIDGE = ("z", "lift", "half")


def count(value, minimum, maximum):
    require(type(value) is int and minimum <= value <= maximum,
            f"采样数需要在 {minimum} 到 {maximum} 之间")
    return value


def table(rows, shape):
    a = np.array([vec(row, shape) for row in rows])
    require(len(a) >= 2 and (np.diff(a[:, 0]) > 0).all(), "至少两层截面，按高度递增")
    return a


def profile(spec):
    fields(spec, "kind id sections ridge steps sides color locked source bind _rig")
    steps = count(spec.get("steps", 4), 1, 128)
    sides = count(spec.get("sides", 64), 8, 2048)
    require(sides % 4 == 0, "截面点数需为 4 的倍数，以保留正侧面端点")
    rows = table([list(r)+[0] if len(r) == 6 else r for r in spec["sections"]], 7)
    require((rows[:, 1:4] > 0).all() and ((rows[:, 5] >= 1) & (rows[:, 5] <= 16)).all(),
            "宽度和深度需为正，前半截面指数范围 1 至 16")
    n = (len(rows)-1)*steps+1
    require(n*sides <= 2_000_000, "截面采样过密")
    z = np.interp(np.arange(n)/steps, np.arange(len(rows)), rows[:, 0])
    w, front, back, cy, power, cx = PchipInterpolator(rows[:, 0], rows[:, 1:])(z).T[:, :, None]
    theta = np.arange(sides)*2*np.pi/sides
    a, b = np.sin(theta), -np.cos(theta)
    a[abs(a) < 1e-13] = 0
    b[abs(b) < 1e-13] = 0
    p = np.where(b < 0, power, 2.)
    norm = (abs(a)**p+abs(b)**p)**(1/p)
    x, y = w*a/norm, np.where(b < 0, front, back)*b/norm
    if spec.get("ridge") is not None:
        ridge = table(spec["ridge"], 3)
        require((ridge[:, 2] > 0).all() and z[0] <= ridge[0, 0] < ridge[-1, 0] <= z[-1],
                "局部轮廓的半宽必须为正，高度不能超出截面")
        inside = (z >= ridge[0, 0]) & (z <= ridge[-1, 0])
        lift, radius = PchipInterpolator(ridge[:, 0], ridge[:, 1:])(z[inside]).T[:, :, None]
        # A quartic falloff leaves the tangent continuous where the nose meets the cheek.
        require((radius <= w[inside]).all() and (front[inside]+lift > 0).all(),
                "局部轮廓越过侧缘或中心面")
        y[inside] -= lift*np.maximum(0, 1-(x[inside]/radius)**2)**2*(b < 0)
    return loft(np.stack([x+cx, y+cy, np.broadcast_to(z[:, None], x.shape)], axis=-1))


def layout(spec):
    kind = spec["kind"]
    if kind == "profile":
        return (len(spec["sections"])-1)*spec.get("steps", 4)+1, spec.get("sides", 64), True
    if kind == "loft":
        return len(spec["sections"]), spec.get("sides", 32), True
    require(kind == "wrap", "贴片需要 profile、loft 或另一层 wrap 作为底面")
    nu, nv = spec["samples"]
    closed = spec.get("closed", False)
    return nv+1, nu+int(not closed), closed


def sample(parent, u, v, *, paired=False):
    """Interpolate on the actual outer lattice, including any previous local edits."""
    rows, cols, closed = layout(parent.origin)
    grid = parent.v[:rows*cols].reshape(rows, cols, 3)
    if parent.origin["kind"] == "loft":
        u = u-.25
    if not closed:
        require(u.min() >= 0 and u.max() <= 1, "已越过开放衣片边界")
    x = u*(cols if closed else cols-1)
    y = v*(rows-1)
    j = np.minimum(np.floor(y).astype(int), rows-2)
    i = np.floor(x).astype(int)
    if not closed:
        i = np.minimum(i, cols-2)
    s, t = (x-i)[:, None], (y-j)[:, None]
    if not paired:
        j, s, t = j[:, None], s[None, :, :], t[:, None, :]
    i, k = i % cols, (i+1) % cols
    a, b, c, d = grid[j, i], grid[j, k], grid[j+1, i], grid[j+1, k]
    return ((1-s)*a+s*b)*(1-t)+((1-s)*c+s*d)*t


def drape(spec, parent):
    """Lay a flat design on the outward surface, retaining its relief in millimetres."""
    u0, u1, v0, v1 = vec(spec["span"], 4)
    require(0 <= v0 < v1 <= 1 and 0 < u1-u0 <= 1, "请检查平面饰件范围")
    gap = vec([spec.get("gap_mm", 0.)], 1)[0]
    x, y, height = np.asarray(spec["_uvh"]).T
    u, v = u0+x*(u1-u0), v0+y*(v1-v0)
    def at(a, b):
        return sample(parent, a, np.clip(b, 0, 1), paired=True)
    closed = layout(parent.origin)[2]
    if not closed:
        require(0 <= u0 and u1 <= 1, "饰件超出底面")
        u = np.clip(u, 0, 1)
    du, dv = 1.e-4, 1.e-4
    across = at(u+du if closed else np.minimum(1,u+du), v)-at(u-du if closed else np.maximum(0,u-du), v)
    normal = np.cross(across, at(u, v+dv)-at(u, v-dv))
    length = np.linalg.norm(normal, axis=1)
    require(length.min() > 1e-12, "贴合位置法线退化")
    return at(u, v)+normal*((height+gap)/length)[:, None]


def linked_vertices(spec, parent):
    if spec["kind"] == "sewing":
        from .tailoring import sewing
        return sewing(spec, parent)[0]
    return drape(spec, parent) if spec["kind"] == "drape" else wrap(spec, parent)[0]


def strip_faces(grid, closed):
    a, b = grid[:-1], grid[1:]
    if not closed:
        return np.vstack((np.c_[a[:, :-1].ravel(), a[:, 1:].ravel(), b[:, 1:].ravel()],
                          np.c_[a[:, :-1].ravel(), b[:, 1:].ravel(), b[:, :-1].ravel()]))
    return strip_faces(np.c_[grid, grid[:, :1]], False)


def wrap(spec, parent):
    """Two-sided offset sheet. Each hem, loop or trim can use this sheet as its parent."""
    fields(spec, "kind id parent span gap_mm thick_mm closed samples color locked source folds bind _rig")
    nu, nv = spec["samples"]
    count(nu, 2, 2048)
    count(nv, 1, 1024)
    closed = spec.get("closed", False)
    require(type(closed) is bool and nu*nv <= 500000, "检查 closed 和贴片采样数")
    u0, u1, v0, v1 = vec(spec["span"], 4)
    require(0 <= v0 < v1 <= 1 and 0 < u1-u0 <= 1+1e-12, "贴片纵向超界或区间不递增")
    require(not closed or (layout(parent.origin)[2] and abs(u1-u0-1) < 1e-10 and nu >= 4),
            "闭合贴片应绕闭合底面完整一圈")
    gap = vec([spec.get("gap_mm", 0)], 1)[0]
    thick = positive(spec["thick_mm"], "thick_mm")
    u = np.linspace(u0, u1, nu+int(not closed), endpoint=not closed)
    xyz = sample(parent, u, np.linspace(v0, v1, nv+1))
    across = np.roll(xyz, -1, 1)-np.roll(xyz, 1, 1) if closed else np.gradient(xyz, axis=1)
    normal = np.cross(across, np.gradient(xyz, axis=0))
    norm = np.linalg.norm(normal, axis=2, keepdims=True)
    require(norm.min() > 1e-10, "底面切线退化")
    normal /= norm
    if spec.get("folds"):
        from .tailoring import folds
        xyz += normal*folds(spec["folds"],nu,nv,closed)
        across = np.roll(xyz,-1,1)-np.roll(xyz,1,1) if closed else np.gradient(xyz,axis=1)
        normal = np.cross(across,np.gradient(xyz,axis=0))
        length = np.linalg.norm(normal,axis=2,keepdims=True)
        require(length.min()>1e-10,"褶皱切线退化")
        normal /= length
    grid = np.arange(xyz.size//3).reshape(xyz.shape[:2])
    n = grid.size
    outer = strip_faces(grid, closed)
    faces = [outer, outer[:, ::-1]+n]
    # Each exposed edge has the opposite winding to its outer neighbour.
    for border in (grid[0], grid[-1, ::-1]):
        faces.append(strip_faces(np.stack([border+n, border]), closed))
    if not closed:
        for border in (grid[::-1, 0], grid[:, -1]):
            faces.append(strip_faces(np.stack([border+n, border]), False))
    vertices = np.vstack([xyz+normal*(gap+thick), xyz+normal*gap]).reshape(-1, 3)
    return vertices, np.vstack(faces)


def changed(part, delta, spec=None):
    vertices = part.v + delta
    return replace(part, v=vertices, origin=spec or part.origin)


def reshape(part, edit, scene):
    fields(edit, "op part row ridge set limit_mm")
    spec = dict(part.origin)
    values = edit["set"]
    require(isinstance(values, dict) and values, "set 需要指明新参数")
    if spec.get("kind") == "profile":
        require(("row" in edit) != ("ridge" in edit), "请选择一行截面 row 或侧面轮廓 ridge")
        i, key, columns = ((edit["row"], "sections", COLUMNS) if "row" in edit
                           else (edit["ridge"], "ridge", RIDGE))
        rows = list(spec[key])
        require(type(i) is int and 0 <= i < len(rows), "截面下标越界")
        fields(values, " ".join(columns))
        row = list(rows[i])
        if len(row) == 6 and "cx" in values:
            row.append(0)
        for k, val in values.items():
            row[columns.index(k)] = val
        rows[i] = row
        spec[key] = rows
        before, after = profile(part.origin)[0], profile(spec)[0]
    else:
        require(spec.get("kind") in ("wrap", "drape","sewing") and "row" not in edit and "ridge" not in edit,
                "reshape 需要截面、衣片、饰件或缝制细节")
        fields(values, {"wrap":"span gap_mm thick_mm folds", "drape":"span gap_mm",
                        "sewing":"line width_mm height_mm gap_mm slider"}[spec["kind"]])
        if spec["kind"] == "sewing" and set(values).intersection(("line","slider","width_mm")):
            spec.pop("_on",None)
        spec.update(values)
        parent = scene[spec["parent"]]
        before, after = linked_vertices(part.origin, parent), linked_vertices(spec, parent)
    # Preserve independent strokes on top of the underlying parametric model.
    return changed(part, after-before, spec), dict(parameters=values)


def propagate(scene, old, limit, check):
    """Parents precede children in sources. Walk all downstream layers once."""
    affected, results = {old.name: old}, []
    for child in scene.values():
        spec = child.origin
        if spec.get("kind") not in ("wrap", "drape","sewing") or spec["parent"] not in affected:
            continue
        parent = spec["parent"]
        delta = linked_vertices(spec, scene[parent])-linked_vertices(spec, affected[parent])
        if not np.any(delta):
            continue
        require(not child.locked, "修改会带动锁定的附属部件", "locked", part=child.name)
        revised = changed(child, delta)
        results.append(dict(parent=parent, **check(child, revised, limit)))
        scene[child.name] = revised
        affected[child.name] = child
    return results
