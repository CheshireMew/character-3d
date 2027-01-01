"""A sculpted hair_wall with one unbroken face and a scalloped outer rim.

The crown is an interpolated strip. Its last section feeds one planar chart
covering the entire lower face. Strokes constrain edges inside that chart,
never holes. The visible skin and the smooth backing share their perimeter.
"""

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator, RBFInterpolator
from scipy.spatial import cKDTree

from ..validation import fields, positive, require
from .geometry import length, smoother
from .junction import loft_part, unit


def _path(p):
    p = np.asarray(p, float)
    require(
        p.ndim == 2 and p.shape[1] == 3 and 2 <= len(p) <= 512 and np.isfinite(p).all(),
        "需要至少两站 XYZ",
    )
    s = np.r_[0.0, np.cumsum(length(np.diff(p, axis=0)))]
    require(np.min(np.diff(s)) > 1.0e-5, "轮廓线相邻点重合")
    return s, CubicSpline(s, p, bc_type="natural")


def _samples(p, pitch):
    s, fn = _path(p)
    t = np.linspace(0, s[-1], max(2, int(np.ceil(s[-1] / pitch)) + 1))
    return fn(t)


def _strip(spec, n, m):
    p = np.asarray(spec["face_mm"], float)
    delta = np.asarray(spec["back_mm"], float)
    require(
        p.ndim == 3
        and 3 <= len(p) <= 512
        and 3 <= p.shape[1] <= 32
        and p.shape[2] == 3
        and delta.shape == (len(p), 3)
        and np.isfinite(p).all()
        and np.isfinite(delta).all(),
        "发面需要逐站的横截面和背面偏移",
    )
    s = np.r_[0.0, np.cumsum(length(np.diff(p, axis=0)).mean(axis=1))]
    require((np.diff(s) > 1.0e-5).all(), "相邻截面重合")
    t = np.linspace(0, s[-1], n + 1)
    u = np.linspace(0, 1, m + 1)
    ribs = CubicSpline(s, p, bc_type="natural")(t)
    front = CubicSpline(np.linspace(0, 1, p.shape[1]), ribs, axis=1, bc_type="natural")(
        u
    )
    retreat = PchipInterpolator(s, delta)(t)
    unit(retreat)
    # The two skins meet exactly at the outer edges, including the eave
    # above the forehead. The underside can reach the head from the part.
    depth = (4 * u * (1.0 - u)) ** 0.56
    # Support the crown without letting the offset skin fold past the
    # rear rail. The body blends back to its terminal extrusion axis.
    chord = unit(front[:, -1] - front[:, 0])
    forward = (retreat * chord).sum(1)[:, None] * chord
    drift = (1.0 - smoother(t / t[-1]))[:, None] * smoother((u - 0.45) / 0.48)
    back = (
        front
        + (retreat[:, None, :] - forward[:, None, :] * drift[..., None])
        * depth[None, :, None]
    )
    return front, back, retreat, t, u


def _round_rim(uv, tri, n):
    # Both skins share the rim, so a chord across a narrow point needs a
    # distinct interior sample on each skin. Otherwise the two skins would
    # share a diagonal and give that edge four incident triangles.
    a, b, c = tri.T
    rim = (a < n).astype(int) + (b < n) + (c < n)
    extra = []
    mid = {}
    pieces = []
    for face in tri[rim >= 2]:
        loop = []
        for i, j in zip(face, np.roll(face, -1)):
            loop.append(i)
            if max(i, j) < n and abs(i - j) not in (1, n - 1):
                key = (min(i, j), max(i, j))
                if key not in mid:
                    mid[key] = len(uv) + len(extra)
                    extra.append(0.5 * (uv[i] + uv[j]))
                loop.append(mid[key])
        if len(loop) == 3:
            pieces.append(face)
        else:
            center = len(uv) + len(extra)
            extra.append(uv[face].mean(0))
            pieces.extend((i, j, center) for i, j in zip(loop, np.roll(loop, -1)))
    if not extra:
        return uv, tri
    return np.vstack([uv, extra]), np.vstack([tri[rim < 2], pieces])


def _tail(spec, front, back, retreat, pitch, strokes):
    from igl import triangle

    # A local chart, not a camera. Even the inside of a curl has a unique,
    # continuous surface height above this plane.
    ref = front[-1]
    axis = -unit(retreat[-1])
    delta = ref[-1] - ref[0]
    x = unit(delta - (delta @ axis) * axis)
    down = np.cross(x, axis)
    if (ref - front[-2]).mean(0) @ down < 0:
        down = -down
    chart = np.array([x, down])

    def planar(p):
        return (p - ref[0]) @ chart.T

    cross = planar(ref)
    require(
        (np.diff(cross[:, 0]) > 1e-7).all() and np.max(np.abs(cross[:, 1])) < 1e-4,
        "最后一排应沿发尾的局部横轴铺开",
    )
    rim = spec["rim_mm"]
    require(isinstance(rim, list) and 1 <= len(rim) <= 64, "发尾需要连续的外边线")
    pts = [ref[::-1]]
    ends = []
    controls = [ref[:: max(1, len(ref) // 8)], front[-3, :: max(1, len(ref) // 8)]]
    count = len(ref)
    start = ref[0]
    for i, part in enumerate(rim):
        knots = np.asarray(part, float)
        require(
            knots.ndim == 2 and knots.shape[1] == 3 and len(knots) >= 1,
            "请沿外轮廓依次给出 XYZ",
        )
        p = np.vstack([start, knots])
        curve = _samples(p, pitch)
        controls.append(p[1:])
        pts.append(curve[1:-1] if i == len(rim) - 1 else curve[1:])
        count += len(pts[-1])
        ends.append(count - 1 if i < len(rim) - 1 else 0)
        start = p[-1]
    require(np.linalg.norm(start - ref[-1]) < 1e-5, "发尾轮廓应回到最后一个截面的对侧")
    ix = np.arange(count)
    edges = [np.c_[ix, np.roll(ix, -1)]]
    lines = []
    for score in strokes:
        fields(score, "start_mm end_mm depth_mm width_mm rail path_mm stop")
        require({"width_mm", "depth_mm"} <= score.keys(), "压纹需要指定宽度和深度")
        if "stop" not in score:
            a = score.get("rail")
            require(
                type(a) is int and 0 < a < len(ref) - 1 and "path_mm" not in score,
                "头顶压纹需要指定一条内部纵线",
            )
            lines.append([])
            continue
        a, b = score.get("rail"), score["stop"]
        require(type(b) is int and 0 <= b < len(ends), "压纹终点需要对应轮廓上的一站")
        p = np.asarray(score.get("path_mm"), float)
        require(
            p.ndim == 2 and p.shape[1] == 3 and 1 <= len(p) <= 510,
            "请给出压纹弧线的 XYZ 位置",
        )
        if a is not None:
            require(type(a) is int and 0 < a < len(ref) - 1, "压纹所在列应在两边之间")
            p = np.vstack([ref[a], p])
        p = np.vstack([p, pts[1 + b][-1] if b < len(ends) - 1 else ref[-1]])
        controls.append(p[1:-1] if a is not None else p[:-1])
        line = _samples(p, pitch * 0.81)
        pts.append(line[int(a is not None) : -1])
        ids = np.arange(count, count + len(pts[-1]))
        if a is not None:
            ids = np.r_[len(ref) - 1 - a, ids]
        count += len(pts[-1])
        ids = np.r_[ids, ends[b]]
        lines.append(ids)
        edges.append(np.c_[ids[:-1], ids[1:]])
    seed = planar(np.vstack(pts))
    # Regular spacing next to the hem keeps the light from scalloping
    # along otherwise smooth tips. Skip points too close to another lip.
    loop = seed[np.r_[np.arange(len(ref) - 1, len(ix)), 0]]
    a, b = loop[:-1], loop[1:]
    dx, dy = unit(b - a).T
    inset = (a + b) / 2 + np.c_[dy, -dx] * (0.78 * pitch)
    mid = (a + b) / 2
    clear = cKDTree(mid).query(inset, k=2)[0][:, 1] > pitch * 0.98
    clear &= cKDTree(seed).query(inset)[0] > pitch * 0.68
    seed = np.vstack([seed, inset[clear]])
    for line in lines:
        if len(line) < 4:
            continue
        q = seed[line]
        dx, dy = unit(np.diff(q, axis=0)).T
        mid = (q[1:] + q[:-1]) / 2
        span = np.c_[dy, -dx] * (0.73 * pitch)
        strip = np.vstack([mid + span, mid - span])
        seed = np.vstack([seed, strip[cKDTree(seed).query(strip)[0] > pitch * 0.70]])
    # Constrained edges place a real vertex row at every crease. No vertex
    # duplication on the two sides of an interior stroke.
    uv, tri, *_ = triangle.triangulate(
        seed, np.vstack(edges), flags=f"pQYq25a{pitch * pitch * 0.57:.6f}"
    )
    require(
        len(uv) >= len(seed)
        and np.allclose(uv[: len(seed)], seed)
        and len(tri) == 2 * len(uv) - len(ix) - 2,
        "发尾轮廓应为一张无内孔的曲面，压纹不可穿出边缘",
        "surface",
    )
    uv, tri = _round_rim(uv, tri, len(ix))
    controls = np.vstack(controls)
    h = RBFInterpolator(planar(controls), (controls - ref[0]) @ axis, smoothing=0.72)(
        uv
    )
    face = ref[0] + uv @ chart + h[:, None] * axis
    face[: len(pts[0])] = ref[::-1]
    face[len(ref) : len(ix)] = np.vstack(pts[1 : len(rim) + 1])
    lengthwise = uv[:, 1]
    require(min(lengthwise) > -1.0e-4, "发尾越过上方截面，请检查发面方向")
    # Taper toward the one exterior outline. Interior strokes do not enter
    # this distance field and can never thin the whole lock into a slot.
    contour = uv[np.r_[np.arange(len(ref) - 1, len(ix)), 0]]
    a, b = contour[:-1], contour[1:]
    ids = cKDTree((a + b) / 2).query(uv, k=min(5, len(a)))[1]
    vec = b[ids] - a[ids]
    local = uv[:, None] - a[ids]
    t = np.clip((local * vec).sum(-1) / (vec * vec).sum(-1), 0.0, 1.0)
    d = length(local - t[..., None] * vec).min(1)
    thick = length(retreat[-1])
    span = uv[0, 0]
    depth = thick * np.sqrt(np.clip(d / (0.46 * span), 0, 1))
    depth *= 1 - 0.36 * smoother(lengthwise / lengthwise.max())
    near = 1 - smoother(lengthwise / (0.38 * span))
    depth += (
        np.interp(uv[:, 0], uv[: len(ref), 0][::-1], length(back[-1] - ref)) - depth
    ) * near
    depth[len(ref) : len(ix)] = 0
    depth[: len(ref)] = length(back[-1] - ref)[::-1]
    # Roll the highlight down onto the actual rim instead of joining a flat
    # face to a sharp vertical side. Both skins still meet at the same XYZ.
    rise = (
        smoother(lengthwise / (0.91 * span))
        * (0.215 * thick)
        * (1.0 - np.exp(-np.sqrt(d / 4.7)))
    )
    rise = np.minimum(rise, 0.43 * depth)
    face += rise[:, None] * axis
    inner = face - depth[:, None] * axis
    return face, inner, tri[:, ::-1], uv, len(ix), lines, ends


def _sculpt(front, back, ids, strokes, curves, tools, tail_mm):
    # The broad back does not follow the cut. Scooping just the outer
    # surface leaves a rounded lip on the upper layer, fading into the root.
    shift = back - front
    delta = np.zeros(len(front))
    for score, stroke, path_ids in zip(strokes, curves, tools):
        depth = positive(score["depth_mm"], "depth_mm")
        width = positive(score["width_mm"], "width_mm")
        points = front[path_ids]
        s, fn = _path(points)
        start = float(score.get("start_mm", 0))
        finish = float(score.get("end_mm", s[-1]))
        require(0 <= start < finish <= s[-1], "压纹范围超出引导线")
        t = np.linspace(0, s[-1], max(10, int(s[-1] / 0.22)))
        p = fn(t)
        d, j = cKDTree(p).query(front)
        dist = d / width
        along = t[j]
        fade = smoother(
            (along - start)
            / min(0.45 * (finish - start), 11.0 if "rail" in score else 28.0)
        )
        # A curled lip can lie close to the crown in world space. A mark
        # without a rail belongs only to the lower chart, even on a fold.
        if "rail" not in score:
            fade[:ids.size] = 0
            fade[ids.size:] *= smoother(tail_mm / width)
        if "end_mm" in score:
            end = smoother((finish - along) / min(0.48 * (finish - start), 57.0))
        else:
            # Taper the ridge across its width as it reaches the boundary.
            # Cutting it off across the flow leaves a transverse notch.
            end = 1 - np.exp(-(((finish - along) / (2.3 + 0.85 * d)) ** 2))
        side = np.cross(shift[path_ids], fn(s, 1))
        mid = len(stroke) // 2
        if side[mid] @ (front[ids[-1, 0]] - front[ids[-1, -1]]) < 0:
            side = -side
        side[len(stroke) - 1 :] = side[len(stroke) - 2]
        across = (front - p[j]) * side[
            np.clip(np.searchsorted(s, along), 0, len(s) - 1)
        ]
        left = across.sum(1) >= 0
        # Broad leading bevel, narrow return. Lines which die inside the
        # surface fade out gradually; lines reaching the rim keep a lip.
        cut = np.exp(-dist * np.where(left, 2.05, 1.45))
        bead = np.exp(-(((dist - 1.0) / 1.05) ** 2)) * np.where(left, 0.48, 0.12)
        bead *= 1 - np.exp(-dist * 2.0)
        free = along - s[len(stroke) - 1]
        if len(path_ids) > len(stroke):
            cut *= 1.0 - 0.98 * smoother((free + 5.0) / 14.0)
            bead *= 1.0 - 0.65 * smoother(free / 16.0)
        delta += depth * fade * end * (cut - bead)
    safe = np.maximum(length(shift), 1e-7)
    fraction = 0.76 * np.tanh(delta / (0.76 * safe))
    return front + shift * fraction[:, None]


def loft(row):
    fields(row, "kind id color locked steps columns relief")
    spec = row["relief"]
    fields(spec, "face_mm back_mm rim_mm strokes pitch_mm")
    require(
        {"face_mm", "back_mm", "rim_mm"} <= spec.keys(),
        "浮雕发面需要截面、背面偏移和外轮廓",
    )
    n, m = row.get("steps", 128), row.get("columns", 48)
    require(
        type(n) is int and type(m) is int and 8 <= n <= 512 and 6 <= m <= 192,
        "请使用 8 至 512 段、6 至 192 列的发面",
    )
    pitch = positive(spec.get("pitch_mm", 1.25), "pitch_mm")
    require(pitch >= 0.25, "发尾采样距离不能小于 0.25 毫米")
    strokes = spec.get("strokes", [])
    require(isinstance(strokes, list) and len(strokes) <= 32, "请使用不超过 32 条压纹")
    body, inside, shift, t, u = _strip(spec, n, m)
    face, inner, tr, uv, nrim, lines, ends = _tail(
        spec, body, inside, shift, pitch, strokes
    )
    ids = np.arange((n + 1) * (m + 1)).reshape(n + 1, m + 1)
    remap = np.r_[ids[-1, ::-1], np.arange(ids.size, ids.size + len(face) - m - 1)]
    front = np.vstack([body.reshape(-1, 3), face[m + 1 :]])
    back = np.vstack([inside.reshape(-1, 3), inner[m + 1 :]])
    curves = []
    for score, line in zip(strokes, lines):
        if not len(line):
            curves.append(ids[:, score["rail"]])
            continue
        indices = remap[line]
        if "rail" in score:
            indices = np.r_[ids[:-1, score["rail"]], indices]
        curves.append(indices)
    tools = []
    for line, score in zip(curves, strokes):
        stop = score.get("stop")
        if stop is not None and 0 < stop < len(ends) - 1:
            # Continue around the free lip so the height field has no
            # artificial transverse end wall at the notch.
            line = np.r_[line, remap[np.arange(ends[stop] - 1, ends[stop - 1] - 1, -1)]]
        tools.append(line)
    front = _sculpt(front, back, ids, strokes, curves, tools, uv[m + 1 :, 1])
    quad = np.stack(
        [ids[:-1, :-1], ids[1:, :-1], ids[1:, 1:], ids[:-1, 1:]], axis=-1
    ).reshape(-1, 4)
    tri = remap[tr]
    separate = np.ones(len(front), bool)
    separate[np.r_[ids[:, 0], ids[:, -1], remap[m + 1 : nrim]]] = False
    rev = np.arange(len(front))
    rev[separate] = np.arange(len(front), len(front) + separate.sum())
    v = np.vstack([front, back[separate]])
    polys = np.vstack([quad, rev[quad[:, ::-1]]])
    triangles = np.vstack([tri, rev[tri[:, ::-1]]])
    root = ids[0]
    from .forked import _cap

    triangles = np.vstack([triangles, _cap(v, np.r_[root, rev[root[-2:0:-1]]])])
    x, y = np.meshgrid(u, t)
    attr = np.vstack(
        [
            np.c_[x.ravel(), y.ravel()],
            np.c_[uv[m + 1 :, 0] / uv[0, 0], uv[m + 1 :, 1] + t[-1]],
        ]
    )
    attr[:, 1] /= attr[:, 1].max()
    attr = np.vstack([attr, attr[separate]])
    meta = {
        "kind": "hair_wall",
        "recipe": row,
        "sculpted": True,
        "rim_vertices": remap[ends].tolist(),
        "surface": {
            "mode": "relief",
            "strokes": len(curves),
            "rim_segments": len(ends),
        },
        "_strokes": [line.tolist() for line in curves],
    }
    return loft_part(
        row,
        v,
        np.r_[polys.ravel(), triangles.ravel()],
        np.repeat([4, 3], [len(polys), len(triangles)]),
        meta,
        np.clip(attr, 0, 1),
        color="#acb2c6",
        orient=True,
    )
