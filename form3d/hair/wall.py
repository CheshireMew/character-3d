"""Guide lofts and transported sweeps with one shared shell up to the fork."""

import itertools
from copy import deepcopy
from dataclasses import replace

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

from ..validation import fields, positive, require, vec
from .geometry import arc, ease, interp, length, smoother
from .junction import loft_part, unit
from .parameters import array

COMMON = "id steps columns depth_mm tilt_deg profiles groove split tips color locked finish support"
SOURCES = {
    "hair_wall": COMMON + " guides_mm edges_mm edge_fit layers forks split_u root_fill fair_mm relief",
    "hair_sweep": COMMON + " path_mm width_mm across",
    "hair_arch": "id opposite origin_mm height_mm arch stations steps columns split profiles tips groove color locked finish support",
}


def channel(value, count, name, signed=False):
    a = np.asarray(value, float)
    require(
        a.shape in ((), (count,)) and np.isfinite(a).all() and (signed or np.all(a > 0)),
        f"{name} 请给一个数或每站一个数，尺寸必须为正",
    )
    return np.broadcast_to(a, (count,))


def transport(tangent, across):
    """Parallel transport without the flips of a Frenet frame at inflections."""
    out = np.empty_like(tangent)
    out[0] = unit(across - tangent[0] * (tangent[0] @ across))
    for i in range(1, len(out)):
        a, b = tangent[i - 1 : i + 1]
        require(a @ b > -0.99, "相邻发流方向反转，请检查路径")
        out[i] = out[i - 1] - (a + b) * ((out[i - 1] @ b) / (1 + a @ b))
    return out


def lattice(row, t, u):
    sweep = row["kind"] == "hair_sweep"
    if sweep:
        guides = np.asarray(row["path_mm"], float)[None]
    else:
        guides = np.asarray(row["guides_mm"], float)
    require(
        guides.ndim == 3
        and guides.shape[2] == 3
        and np.isfinite(guides).all()
        and 3 <= guides.shape[1] <= 512
        and (sweep or 2 <= len(guides) <= 96),
        "请按从根到梢的顺序填写至少三站 XYZ，发面需要 2 至 96 条等站数引导线",
    )
    # Stations correspond across the entire bundle. Parameterizing each rail
    # independently would move the outer edge ahead of the inner edge in a curl.
    ds = length(np.diff(guides.mean(0), axis=0))
    require(np.all(ds > 1e-6), "相邻发流站中心重合")
    s = np.r_[0.0, ds.cumsum()] / ds.sum()

    def at(key, signed=False):
        values = channel(row.get(key, 0.0), len(s), key, signed)
        return PchipInterpolator(s, values)(t)

    line = CubicSpline(s, guides.swapaxes(0, 1), bc_type="natural")
    centers = line(t)
    along = unit(line(t, 1).mean(1))
    pivot = centers.mean(1, keepdims=True)
    if sweep:
        axis = transport(along, vec(row["across"]))
        net = (u[None, :, None] - 0.5) * (axis * at("width_mm")[:, None])[:, None]
    else:
        rail = CubicSpline(np.linspace(0, 1, len(guides)), centers, axis=1, bc_type="natural")
        net = rail(u) - pivot
    axis = along[:, None]
    angle = np.radians(at("tilt_deg", True))[:, None, None]
    along_axis = axis * (axis * net).sum(2, keepdims=True)
    net = pivot + along_axis + (net - along_axis) * np.cos(angle) + np.cross(axis, net) * np.sin(angle)
    transverse = np.gradient(net, u, axis=1)
    normal = unit(np.cross(transverse, np.gradient(net, t, axis=0)))
    require(
        np.all((normal[1:] * normal[:-1]).sum(2) > 0)
        and np.all((normal[:, 1:] * normal[:, :-1]).sum(2) > 0),
        f"{row['id']} 引导线交叉或截面翻转，请检查走向",
        "surface",
    )
    return net, normal, at("depth_mm") * 0.5


def profile(row, t, u):
    """Heights are relative to half depth. Interpolate across, then root/mid/tip."""
    if "profiles" not in row:
        return np.broadcast_to(np.sqrt(1 - 0.986 * (2 * u - 1) ** 2), (len(t), len(u)))
    shapes = np.asarray(row["profiles"], float)
    require(
        shapes.ndim == 2
        and shapes.shape[0] == 3
        and 3 <= shapes.shape[1] <= 128
        and np.isfinite(shapes).all()
        and shapes.min() > 0,
        "根、中、梢需要三组等长的正截面高度",
    )
    samples = PchipInterpolator(np.linspace(0, 1, shapes.shape[1]), shapes, axis=1)(u)
    return PchipInterpolator([0.0, 0.5, 1.0], samples)(t)


def shell(trunk, tails):
    # Faces at a fork share the same vertical edge. There are no caps inside
    # the lock, and every terminal fans into one vertex, including both lips.
    vertices, quads, fans = [], [], []

    def add(grid):
        start = sum(len(v) for v in vertices)
        vertices.append(grid.reshape(-1, 3))
        return np.arange(start, start + len(vertices[-1])).reshape(grid.shape[:-1])

    def rings(g):
        return np.concatenate([g[:, 0], g[:, 1, ::-1]], axis=1)

    def bridge(r):
        next_col = np.roll(r, -1, axis=1)
        faces = np.stack([r[:-1], next_col[:-1], next_col[1:], r[1:]], axis=2)
        # Opposite lips have reversed winding. Give them matching diagonals
        # so triangulation of the twisting, near-coincident quads cannot cross.
        faces[:, -1] = np.roll(faces[:, -1], 1, axis=1)
        quads.append(faces.reshape(-1, 4))

    g = add(trunk)
    bridge(rings(g))
    a, b = g[0]
    quads.append(np.stack([a[1:], a[:-1], b[:-1], b[1:]], axis=1))
    for lo, hi, skin, end in tails:
        branch = np.concatenate([g[-1:, :, lo:hi], add(skin)])
        r = rings(branch)
        bridge(r)
        pole = add(end[None])[0]
        fans.append(np.stack([r[-1], np.roll(r[-1], -1), np.full(r.shape[1], pole)], axis=1))
    faces = np.vstack(quads), np.vstack(fans)
    return (
        np.vstack(vertices),
        np.concatenate([a.ravel() for a in faces]),
        np.concatenate([np.full(len(a), a.shape[1]) for a in faces]),
    )


def support(points, flow, layer, spec, arc_mm):
    """Project along the stated layer order, then lift the whole cross section.

    A smooth majorant of the required clearance prevents an individual sample
    near the boundary of a pin or ear from denting the surface.
    """
    direction = unit(vec(spec["direction"]))
    gap = positive(spec.get("gap_mm", 0.5), "gap_mm")
    blend = positive(spec.get("blend_mm", 22.0), "blend_mm")
    limit = positive(spec.get("limit_mm", 12.0), "limit_mm")
    front = np.max(layer.v @ direction) + 1
    starts = points + (front - points @ direction)[:, None] * direction
    ids, dist, _ = layer.tree.intersect_ray_first(
        layer.v, layer.f, starts, np.tile(-direction, (len(starts), 1))
    )
    hit = ids.ravel() >= 0
    stations, inverse = np.unique(flow, return_inverse=True)
    push = np.zeros(len(stations))
    need = front - dist.ravel()[hit] + gap - points[hit] @ direction
    np.maximum.at(push, inverse[hit], need)
    peak = float(push.max())
    require(peak <= limit, f"贴合 {layer.name} 超过移动上限，请检查层次与方向", "surface", peak_mm=peak)
    if peak > 0:
        delta = (stations[:, None] - stations[None, :]) * arc_mm / blend
        envelope = np.max(push[None, :] * np.exp(-0.5 * delta**2), axis=1)
        points += envelope[inverse, None] * direction
    return {"part": layer.name, "samples": int(hit.sum()), "peak_mm": peak}


def parts(row, scene=None):
    """One editable source owns the closed lock and its optional open layers."""
    if row["kind"] == "hair_arch":
        return sweeps(row, scene)
    detail = []
    core = generate(row, scene, detail=detail)
    return [core, *detail]


def generate(row, scene=None, *, detail=None):
    fields(row, "kind " + SOURCES[row["kind"]])
    if "relief" in row:
        from .relief import loft as relief_loft

        return relief_loft(row)
    if {"forks", "split_u", "root_fill", "fair_mm"} & row.keys():
        from .forked import loft as forked_loft

        return forked_loft(row)
    paired = "edges_mm" in row or "edge_fit" in row
    if paired and "tips" not in row and "layers" not in row:
        from .edges import loft

        return loft(row)
    if paired:
        fields(row, "kind id steps columns edges_mm edge_fit depth_mm color locked finish layers tips split groove")
    layers = "layers" in row
    if layers:
        require(detail is not None, "带发片时请用 wall.parts 或 Form3D 的 sources 读取全部层")
    # Dressing a lock must not invent a cut. Only explicit tips split the shell.
    tips = row.get("tips", [{}])
    require(isinstance(tips, list) and 1 <= len(tips) <= 32, "每束需要 1 至 32 股发尾")
    for tip in tips:
        fields(tip, "share length bend_mm offset_mm path_mm")
    shares = np.array([positive(tip.get("share", 1), "share") for tip in tips])
    borders = np.r_[0.0, shares.cumsum() / shares.sum()]
    split = positive(row.get("split", 0.79 if layers else 0.72), "split")
    groove = row.get("groove", 0.15)
    require(split < 1 and 0 <= groove <= 0.5, "分叉位置需在 0 和 1 之间，沟深在 0 到 0.5 之间")
    n, cols = row.get("steps", 96 if paired else 72), row.get("columns", 16)
    require(
        type(n) is int and 12 <= n <= 512 and type(cols) is int and 4 <= cols <= 256,
        "纵向 12 到 512 段，横向 4 到 256 段",
    )
    widths = np.maximum(4, np.rint(cols * np.diff(borders)).astype(int))
    bounds = np.r_[0, widths.cumsum()]
    u = np.interp(np.arange(bounds[-1] + 1), bounds, borders)
    cut = int(np.clip(round(n * split), 3, n - 4))
    t = np.r_[np.linspace(0.0, split, cut + 1), np.linspace(split, 1.0, n - cut + 1)[1:]]
    report = {}
    if paired:
        from .edges import surface

        center, axis, full, report = surface(row, t, u)
        normal, depth = axis[:, None], full * 0.5
    else:
        center, normal, depth = lattice(row, t, u)
    shape = profile(row, t, u)
    ridge = np.zeros_like(u)
    local = np.zeros_like(u)
    for i, (left, right) in enumerate(itertools.pairwise(bounds)):
        x = np.linspace(-1, 1, right - left + 1)
        local[left : right + 1] = np.sqrt(1 - 0.984 * x * x)
        if i:
            spread = min(borders[i] - borders[i - 1], borders[i + 1] - borders[i]) * 0.17
            ridge += np.exp(-(((u - borders[i]) / spread) ** 2))
    # Release the individual crests before the tips separate. The shared
    # lips remain finite, so no triangles collapse along a dark parting line.
    if len(tips) > 1:
        relief = shape if "profiles" in row else 1.0
        shape = shape * (1 - groove * ease(t[:, None] / split) * ridge)
        blend = smoother((t[:, None] / split - 0.77) / 0.33)
        shape += (local[None] * (0.56 + 0.2 * relief) - shape) * blend
    side = np.array([1.0, -1.0])[None, :, None, None]
    net = center[:, None] + side * (normal * (depth[:, None] * shape)[..., None])[:, None]

    def coords(row_t, cols):
        a, b = np.meshgrid(row_t, [0, 1], cols, indexing="ij")[::2]
        return np.c_[b.ravel(), a.ravel()]

    uv = [coords(t[: cut + 1], u)]
    tails = []
    after = (t[cut + 1 :] - split) / (1 - split)
    falloff = (1 - after**2) ** 1.46
    main = int(shares.argmax())
    for i, tip in enumerate(tips):
        lo, hi = bounds[i], bounds[i + 1] + 1
        # Every paired rail terminates at one point. Other unmarked tips
        # must stop earlier or the split closes again at a coincident pole.
        auto = paired and i != main and not {"offset_mm", "path_mm"} & tip.keys()
        fraction = positive(tip.get("length", 0.69 + 0.15 * i / len(tips) if auto else 1.0), "length")
        require(fraction <= 1.0, "发尾长度比例不可超过 1")
        # The entire branch starts with the shaft velocity. Shorter blades
        # decelerate continuously rather than introducing a kink at the seam.
        q = after * fraction / (fraction + (1 - fraction) * after ** (1 + fraction))
        grid = net[cut + 1 :, :, lo:hi]
        if fraction < 1:
            grid = CubicSpline(t, net[:, :, lo:hi], bc_type="natural")(split + (1 - split) * q)
        spine = grid.mean(axis=(1, 2))
        offset = vec(tip.get("offset_mm", [0] * 3))
        bend = vec(tip.get("bend_mm", [0] * 3))
        shift = after[:, None] ** 2 * (offset + 4 * (1 - after[:, None]) * bend)
        if "path_mm" in tip:
            path = np.asarray(tip["path_mm"], float)
            require(
                path.ndim == 2 and path.shape[1] == 3 and 2 <= len(path) <= 128 and np.isfinite(path).all(),
                "独立发尾需要至少两站 XYZ，首站接在分叉之后",
            )
            root = net[cut, :, lo:hi].mean(axis=(0, 1))
            free = CubicSpline(
                np.linspace(0, 1, len(path) + 1), np.vstack([root, path]), bc_type="natural"
            )(after)
            shift += (free - spine) * smoother(after[:, None] / 0.46)
        offsets = grid - spine[:, None, None]
        if np.any(shift):
            # Carry the whole cross section through the hook. Translating it
            # alone leaves it edge-on when a cheek curl turns back upward.
            root = net[cut, :, lo:hi].mean(axis=(0, 1))
            a = unit(np.gradient(np.vstack([root, spine]), axis=0)[1:])
            target = unit(np.gradient(np.vstack([root, spine + shift]), axis=0)[1:])
            b = unit(a + (target - a) * smoother((after[:, None] - 0.24) / 0.45))
            cross = np.cross(a, b)[:, None, None]
            dot = (a * b).sum(1)[:, None, None, None]
            require(np.all(dot > -0.999), "独立尾线与引导线方向相反，请提前转弯", "surface")
            offsets = (
                offsets + np.cross(cross, offsets) + np.cross(cross, np.cross(cross, offsets)) / (1 + dot)
            )
        # The full-length edge pair already converges. Keep a finite ratio
        # of its width through the hook instead of tapering it to zero twice.
        taper = falloff
        if paired and fraction == 1:
            taper = 1 - (0.48 if len(tips) > 1 else 0) * ease(after)
        points = (spine + shift)[:, None, None] + offsets * taper[:, None, None, None]
        tails.append((lo, hi, points[:-1], spine[-1] + shift[-1]))
        uv.extend([coords(t[cut + 1 : -1], u[lo:hi]), [[(u[lo] + u[hi - 1]) * 0.5, 1.0]]])
    trunk = net[: cut + 1]
    if layers:
        from .ribbons import dress

        trunk, tails, ribbons = dress(row, trunk, tails, t, u, center, borders)
        detail.extend(ribbons)
        report["layers"] = [r.name for r in ribbons]
    vertices, indices, sizes = shell(trunk, tails)
    uv = np.vstack(uv)
    origin = {
        "kind": row["kind"],
        "recipe": row,
        "split": split,
        "tips": len(tips),
        "rails": 2 if paired else len(row.get("guides_mm", [0])),
        "columns": int(bounds[-1]),
        **report,
    }
    if "support" in row:
        spec = row["support"]
        fields(spec, "part direction gap_mm blend_mm limit_mm")
        name = spec["part"]
        require(scene is not None and name in scene and name != row["id"], "请先创建独立的支撑面")
        arc_mm = length(np.diff(center.mean(1), axis=0)).sum()
        if layers:
            from .workbench import flow

            combined = np.vstack([vertices, *(p.v for p in detail)])
            stations = np.concatenate([uv[:, 1], *(flow(p) for p in detail)]).astype("f4")
            origin["support"] = support(combined, stations, scene[name], spec, arc_mm)
            vertices, *sheets = np.split(combined, np.cumsum([len(vertices), *(len(p.v) for p in detail[:-1])]))
            detail[:] = [replace(p, v=v) for p, v in zip(detail, sheets)]
        else:
            origin["support"] = support(vertices, uv[:, 1], scene[name], spec, arc_mm)
    return loft_part(row, vertices, indices, sizes, origin, uv,
                     finish_grid=(t, u, center, borders))


def sweeps(row, scene):
    """Lay out one open arc in XZ. Y, the section and roll follow that same arc."""
    from .atlas_flow import arch_spine

    fields(row, "kind " + SOURCES["hair_arch"])
    keys = row["id"], row["opposite"]
    require(all(isinstance(k, str) and k.strip() for k in keys) and keys[0] != keys[1],
            "成对主束需要两个不同的部件名")
    origin = vec(row["origin_mm"])
    curve = arch_spine(row["arch"]) * positive(row["height_mm"], "height_mm")
    table = array(row["stations"], 5, "stations", knots=True)
    require(np.all(table[:, 2:4] > 0), "截面宽度和厚度必须为正，末端由发束自动收尖")
    y, width, depth, tilt = interp(arc(curve), table).T
    dx, down = curve[1] - curve[0]
    shared = {k: v for k, v in row.items() if k not in (
        "kind", "id", "opposite", "origin_mm", "height_mm", "arch", "stations")}
    result = []
    for side, key, opposite in ((1, *keys), (-1, *keys[::-1])):
        path = origin + np.c_[side * curve[:, 0], y, -curve[:, 1]]
        # Reflection reverses handedness. The transported roll and the bends
        # change sign, but a branch keeps its position across the parent.
        opts = deepcopy(shared)
        if side < 0:
            for tip in opts.get("tips", []):
                for field in ("offset_mm", "bend_mm"):
                    if field in tip:
                        tip[field] = (vec(tip[field]) * [-1, 1, 1]).tolist()
                if "path_mm" in tip:
                    p = array(tip["path_mm"], 3, "path_mm").copy()
                    p[:, 0] = 2 * origin[0] - p[:, 0]
                    tip["path_mm"] = p.tolist()
        sweep = dict(opts, kind="hair_sweep", id=key, path_mm=path.tolist(),
                     across=[float(side * down), 0, float(dx)], width_mm=width.tolist(),
                     depth_mm=depth.tolist(), tilt_deg=(side * tilt).tolist())
        part = generate(sweep, scene)
        # Keep the editable common pattern, not a pair of unrelated baked paths.
        part.origin.update(recipe=deepcopy(row), pair=dict(
            opposite=opposite, side=side, axis_x_mm=float(origin[0])))
        result.append(part)
    return result
