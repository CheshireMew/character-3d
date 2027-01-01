"""Physical cross sections of a named surface and local, single-axis corrections."""
from dataclasses import replace

import numpy as np
from scipy.interpolate import PchipInterpolator

from .character_regions import group
from .validation import fields, positive, require, vec


def levels(values):
    require(isinstance(values, list) and 1 <= len(values) <= 256 and
            all(type(v) in (float, int) for v in values), "请按高度递增给出 1 至 256 个 Z 坐标")
    z = vec(values, len(values))
    require((np.diff(z) > 0).all(), "截面高度必须严格递增")
    return z


def window(q):
    if "window_mm" not in q:
        return None
    require(q.get("axis") in ("x","y"), "截面限宽需要指定测量轴 x 或 y")
    lo, hi = vec(q["window_mm"], 2)
    require(lo < hi, "window_mm 从小到大指定与测量轴垂直的范围")
    return (1 if q["axis"]=="x" else 0), lo, hi


def clipped(points, segments, band):
    # Clipping a sloping cut creates new endpoints inside triangles. Coplanar
    # triangles also contribute all three edges to the clipped envelope.
    axis, lo, hi = band
    seg = segments.reshape(-1,2,2)
    a = seg[:,0]
    b = seg[:,1]
    hits = [points[(points[:,axis]>=lo)&(points[:,axis]<=hi)]]
    for bound in (lo,hi):
        cross = (a[:,axis]<bound) != (b[:,axis]<bound)
        delta = b[cross]-a[cross]
        t = (bound-a[cross,axis])/delta[:,axis]
        hits.append(a[cross]+t[:,None]*delta)
    return np.vstack(hits)


def extents(part, heights, subset=None, band=None):
    """Intersect edges with z=height, including coplanar triangles and extrema.

    Sweep only faces spanning the requested plane. Extrema of a line segment
    lie at its ends, so no assumption about rings or vertex spacing is needed.
    """
    faces = part.f if subset is None else part.f[subset]
    z = part.v[faces, 2]
    low, high = z.min(1), z.max(1)
    for height in heights:
        tri = part.v[faces[(low <= height) & (height <= high)]]
        if not len(tri):
            yield None
            continue
        other = tri[:, [1, 2, 0]]
        cross = (tri[..., 2] < height) != (other[..., 2] < height)
        a, b = tri[cross], other[cross]
        t = (height - a[:, 2]) / (b[:, 2] - a[:, 2])
        segments = a[:, :2] + t[:, None]*(b-a)[:, :2]
        on = tri[..., 2] == height
        points = np.vstack((segments, tri[on, :2]))
        if band:
            # Include horizontal edges where the third vertex is above the plane.
            edges = on & on[:,[1,2,0]]
            horizontal = np.stack((tri[edges,:2],other[edges,:2]),axis=1)
            points = clipped(points, np.vstack((segments,horizontal.reshape(-1,2))), band)
        yield np.stack((points.min(0), points.max(0))) if len(points) else None


def profile(scene, design, role, heights, band=None):
    selected = group(scene, design, role)
    cuts = [extents(scene[k], heights, ids, band) for k, ids in selected.items()]
    rows = []
    for z, bounds in zip(heights, zip(*cuts)):
        hits = [v for v in bounds if v is not None]
        if not hits:
            rows.append(dict(z_mm=float(z), state="empty"))
            continue
        (left, front), (right, back) = np.min(hits, axis=0)[0], np.max(hits, axis=0)[1]
        rows.append(dict(z_mm=float(z), state="measured", left_mm=float(left), right_mm=float(right),
                         front_mm=float(front), back_mm=float(back), width_mm=float(right-left),
                         depth_mm=float(back-front)))
    # Edge direction is measured against vertical, using actual, possibly uneven spacing.
    for a, b, c in zip(rows, rows[1:], rows[2:]):
        if any(row["state"] == "empty" for row in (a, b, c)):
            continue
        turn = b["turn_deg"] = {}
        for side in ("left", "right", "front", "back"):
            key = side + "_mm"
            angles = np.arctan2(np.diff([a[key], b[key], c[key]]),
                                np.diff([a["z_mm"], b["z_mm"], c["z_mm"]]))
            turn[side] = float(np.degrees(angles[1]-angles[0]))
    return rows


def review(db, q):
    z = levels(q["z_mm"])
    rev = q.get("rev", db.head)
    base = q.get("base", rev)
    key = q["role"]
    band = window(q)
    require(band or "axis" not in q, "axis 与 window_mm 配套使用，不限范围时直接返回两个轴")
    require(isinstance(key, str) and key, "需要部件或角色分区标识")
    def at(r):
        return profile(db.scene(r), db.design(r), key, z, band)
    data = dict(role=key, base=base, rev=rev, candidate=at(rev))
    if band:
        data.update(axis=q["axis"], window_mm=q["window_mm"])
    if rev != base:
        data["before"] = at(base)
        data["changes"] = [
            {k: b[k]-a[k] for k in ("width_mm", "depth_mm", "left_mm", "right_mm", "front_mm", "back_mm")}
            if "width_mm" in a and "width_mm" in b else None
            for a, b in zip(data["before"], data["candidate"])]
    return data


def smooth(t):
    x = np.clip(t, 0., 1.)
    return x**3 * (10. + x * (6.*x - 15.))


def range_weight(part, bounds, fade, axis=2):
    """Pin entire triangles crossing a protected plane, not just exterior vertices."""
    lo, hi = vec(bounds, 2)
    require(2*fade <= hi-lo, "高度范围需为升序，过渡距离不能超过一半")
    z = part.v[:, axis]
    active = (z > lo) & (z < hi)
    crossing = ((z[part.f] < lo).any(1) | (z[part.f] > hi).any(1))
    active[part.f[crossing]] = False
    weight = active.astype(float)
    if fade:
        weight *= smooth(np.minimum(z-lo, hi-z)/fade)
    return weight


def adjust(scene, design, part, edit):
    """Interpolate *offsets*, not absolute curves. Keep the center and other axes still."""
    fields(edit, "op part axis bounds_mm core_mm fade_mm targets_mm limit_mm window_mm")
    require(part.origin.get("kind") not in ("locks", "parted", "sewing"), "请从原参数修改发束或缝制细节")
    axis = edit["axis"]
    require(axis in ("x", "y"), "axis 使用 x（左右）或 y（前后）")
    j = ("x", "y").index(axis)
    lo, hi = vec(edit["bounds_mm"], 2)
    a, b = vec(edit["core_mm"], 2)
    require(a <= b, "core_mm 需要从小到大指定不动的中间区域")
    fade = positive(edit["fade_mm"], "fade_mm")
    table = edit["targets_mm"]
    require(isinstance(table, list) and all(isinstance(t, list) and len(t)==3 for t in table),
            "targets_mm 每行需要高度、负侧目标坐标、正侧目标坐标")
    z = levels([t[0] for t in table])
    require(lo < z[0] and z[-1] < hi, "目标高度必须在允许的高度范围内部")
    band = window(edit)
    bounds = list(extents(part, z, band=band))
    require(all(c is not None for c in bounds), "目标高度未切中部件")
    original = np.array(bounds)[:, :, j]
    target = original.copy()
    for i, row in enumerate(table):
        for side, x in enumerate(row[1:]):
            if x is not None:
                require(type(x) in (int,float) and np.isfinite(x), "目标坐标需为有限数或 null")
                target[i,side] = x
                require(max(x, original[i,0]) < a if side==0 else min(x, original[i,1]) > b,
                        "指定的边界必须在保护区以外")
    pos = part.v[:, j]
    weight = np.column_stack([smooth((a-pos)/fade), smooth((pos-b)/fade)])
    weight *= range_weight(part, [lo, hi], 0)[:, None]
    if band:
        weight *= range_weight(part, band[1:], fade, axis=band[0])[:, None]
    for role, rule in design.get("roles", {}).items():
        if rule.get("protect"):
            ids = group(scene, design, role).get(part.name)
            if ids is not None:
                weight[part.f[ids]] = 0
    for seam in design.get("seams", {}).values():
        for k, side in enumerate(("a","b")):
            if seam[side] == part.name:
                weight[np.asarray(seam["pairs"])[:, k]] = 0
    if part.origin.get("kind") == "head":
        from .reference_metrics import attachments
        weight[part.origin["rings"]["neck"]] = 0
        for _, tri, _ in attachments(scene, part):
            weight[tri] = 0
    # Flat exterior knots give zero derivative at both joins, without overshoot.
    field = PchipInterpolator(np.r_[lo-(hi-lo), lo, z, hi, hi+(hi-lo)],
                              np.vstack((np.zeros((2,2)), target-original, np.zeros((2,2)))), axis=0)
    delta = (weight * field(np.clip(part.v[:,2], lo, hi))).sum(1)
    require(np.any(abs(delta)>1.e-10), "没有可移动的有效截面，请检查范围、保护区和网格密度")
    xyz = part.v.copy()
    xyz[:,j] += delta
    require(not np.any(((pos<a)&(xyz[:,j]>=a)) | ((pos>b)&(xyz[:,j]<=b))), "边缘越过了保护区")
    new = replace(part, v=xyz)
    if part.shading is not None:
        normals = part.shading.copy()
        normals[part.f[(delta[part.f]!=0).any(1)]] = 0
        new = replace(new, shading=normals)
    actual = np.array(list(extents(new, z, band=band)))[:, :, j]
    return new, dict(axis=axis, z_mm=z.tolist(), before_mm=original.tolist(),
                     requested_mm=target.tolist(), actual_mm=actual.tolist(),
                     residual_mm=(actual-target).tolist())
