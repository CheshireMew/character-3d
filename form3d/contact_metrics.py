"""Local section and sampled contact measurements in the input's millimetre space."""
import igl
import numpy as np
from .validation import fields, require, vec


def _window(points, bounds):
    if bounds is None:
        return np.ones(len(points), dtype=bool)
    require(isinstance(bounds, list) and len(bounds) == 2, "范围需要两个三维坐标")
    lo, hi = map(vec, bounds)
    require((lo < hi).all(), "检查范围上界应大于下界")
    return ((points >= lo) & (points <= hi)).all(axis=1)


def section(part, rule):
    """Cut the actual triangles. Weld coincident segment endpoints for measuring turns only."""
    fields(rule, "part axis at_mm bounds_mm")
    axis, height = rule.get("axis"), rule.get("at_mm")
    require(axis in ("x", "y", "z") and type(height) in (int, float) and np.isfinite(height),
            "截面需要轴 x、y 或 z 和位置 at_mm")
    i = "xyz".index(axis)
    side = part.v[:, i][part.f] > height
    hit = side.any(1) & ~side.all(1)
    tri = part.v[part.f[hit]]
    edges = side[hit] != np.roll(side[hit], -1, axis=1)
    p, q = tri[edges], np.roll(tri, -1, axis=1)[edges]
    t = (height-p[:, i]) / (q[:, i]-p[:, i])
    lines = (p+t[:, None]*(q-p)).reshape(-1, 2, 3)
    lines = lines[_window(lines.mean(1), rule.get("bounds_mm"))]
    pts, inv = np.unique(lines.reshape(-1, 3).round(6), axis=0, return_inverse=True)
    pairs = np.unique(np.sort(inv.reshape(-1, 2), axis=1), axis=0)
    a, b = pairs[pairs[:, 0] != pairs[:, 1]].T
    require(len(a), "检查范围内没有截线", "miss", part=rule["part"])
    length = np.linalg.norm(pts[a]-pts[b], axis=1)
    used, count = np.unique(np.r_[a, b], return_counts=True)
    row = dict(axis=axis, at_mm=height, segments=len(a), span_mm=np.ptp(pts[used], axis=0).tolist(),
               longest_mm=float(length.max()), open_ends=int((count == 1).sum()),
               branches=int((count > 2).sum()), max_turn_deg=None, turn_at_mm=None)
    middle = used[count == 2]
    if len(middle):
        # At a regular point the two outgoing tangents face in opposite directions.
        tangent = (pts[a]-pts[b])/length[:, None]
        total = np.zeros_like(pts)
        np.add.at(total, a, tangent)
        np.add.at(total, b, -tangent)
        half = np.linalg.norm(total[middle], axis=1)*.5
        k = int(half.argmax())
        row.update(max_turn_deg=float(2*np.degrees(np.arcsin(min(1., half[k])))),
                   turn_at_mm=pts[middle[k]].tolist())
    return row


LIMITS = "min_gap_mm max_gap_mm anchor_mm"


def limits(spec):
    fields(spec, LIMITS)
    require(not {"anchor_mm", "max_gap_mm"} <= spec.keys(), "整片贴合和扣件接点需分别检查")
    require(all(type(x) in (float, int) and 0 <= x < np.inf for x in spec.values()), "间隙应为非负毫米数")
    require(spec.get("min_gap_mm", 0) <= spec.get("max_gap_mm", spec.get("anchor_mm", np.inf)),
            "间隙下限不能大于上限")
    return spec


def gap(v, f, target, mesh, intersections, spec, *, outside=False):
    """Unsigned distances from a soft span or a local mounting patch to a support."""
    require(len(f) and len(mesh) and intersections is not None, "贴合检查需要双方都有完整三角面")
    edges = np.unique(np.sort(f[:, [[0, 1], [1, 2], [2, 0]]].reshape(-1, 2), axis=1), axis=0)
    query = np.vstack([v[np.unique(f)], v[edges].mean(1), v[f].mean(1)])
    sq, tri, foot = igl.point_mesh_squared_distance(query, target, mesh)
    require(np.isfinite(sq).all(), "无法计算表面间隙")
    d = np.sqrt(sq)
    i, j = int(d.argmin()), int(d.argmax())
    issues = ["intersection"] if intersections else []
    if outside:
        a, b, c = target[mesh[tri.ravel()]].transpose(1, 0, 2)
        normal = np.cross(b-a, c-a)
        size = np.linalg.norm(normal, axis=1)
        if (size < 1.e-10).any():
            issues.append("degenerate_support")
        if (np.einsum("ij,ij->i", query-foot, normal) < -.002*size).any():
            issues.append("behind")
    if d[i] < spec.get("min_gap_mm", 0)-1.e-6:
        issues.append("min_gap_mm")
    if d[i] > spec.get("anchor_mm", np.inf)+1.e-6:
        issues.append("anchor_mm")
    if d[j] > spec.get("max_gap_mm", np.inf)+1.e-6:
        issues.append("max_gap_mm")
    return dict(samples=len(query), pairs=intersections, min_mm=float(d[i]), max_mm=float(d[j]),
                median_mm=float(np.median(d)), p95_mm=float(np.percentile(d, 95)),
                nearest_mm=query[i].tolist(), farthest_mm=query[j].tolist(),
                support_near_mm=foot[i].tolist(), support_far_mm=foot[j].tolist(),
                issues=issues, passed=not issues if spec else None)


def contact(scene, rule):
    from igl.copyleft.cgal import intersect_other
    fields(rule, "part against bounds_mm against_bounds_mm outside "+LIMITS)
    require(type(rule.get("outside", False)) is bool, "outside 需要布尔值")
    require(rule["part"] != rule["against"], "接触检查需要两个不同部件")
    spec = limits({k: rule[k] for k in LIMITS.split() if k in rule})
    def select(name, box):
        part = scene[name]
        f = part.f[_window(part.v[part.f].mean(1), rule.get(box))]
        require(len(f), "检查范围内没有三角面中心", "miss", part=name)
        return part.v, f
    v, f = select(rule["part"], "bounds_mm")
    target, mesh = select(rule["against"], "against_bounds_mm")
    count = len(intersect_other(v, f, target, mesh, detect_only=True)[0])
    return dict(against=rule["against"], faces=len(f), target_faces=len(mesh),
                **gap(v, f, target, mesh, count, spec, outside=rule.get("outside", False)))
