"""Staggered splits on a single hair_wall. Each fork reuses its parent's last row.

The two edges of a segment are guide samples. An optional middle guide controls
the crease on the still connected sheet. Children omit the inherited row.
Their first coordinates are downstream of the cut, and only leaves end at a tip.
"""

from dataclasses import dataclass

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

from ..validation import fields, positive, require
from .geometry import length, smoother
from .junction import packed, loft_part, unit


@dataclass
class ControlNet:
    vertices: np.ndarray
    quads: np.ndarray
    triangles: np.ndarray
    root: np.ndarray
    forks: list
    tails: list
    splits: list
    uv: np.ndarray | None = None
    skins: list | None = None


def _partition(row, columns, portions, depth=0, single=False):
    fields(
        row,
        "guides_mm depth_mm steps forks split_u groove"
        + ("" if depth else " kind id color locked columns root_fill fair_mm"),
    )
    require("guides_mm" in row and "depth_mm" in row, "每一段都需要边线和厚度")
    kids = row.get("forks", [])
    require(
        depth <= 31 and isinstance(kids, list) and len(kids) in (0, 2),
        "请为每个分叉提供前后两支",
    )
    if not kids:
        require(
            (depth or single)
            and not {"split_u", "groove"} & row.keys()
            and len(portions) < 32,
            "末端不再分叉，整束最多 32 个发尖",
        )
        portions.append(row)
        return np.linspace(0, 1, columns + 1), []
    cut = row.get("split_u", 0.5)
    require(type(cut) in (float, int) and 0 < cut < 1, "split_u 应在发面两侧之间")
    left, right = (_partition(k, columns, portions, depth + 1) for k in kids)
    return np.r_[left[0][:-1] * cut, cut + right[0] * (1 - cut)], [left, right]


def _strip(row, layout, base, match_depth, cage=False, ridge=None):
    u, kids = layout
    strokes = np.asarray(row["guides_mm"], float)
    d = np.asarray(row["depth_mm"], float)
    n = row.get("steps", 48)
    minimum = (2 if kids else 3) if cage else 5
    require(type(n) is int and minimum <= n <= 512, f"每段需要 {minimum} 至 512 步")
    require(
        strokes.ndim == 3
        and strokes.shape[0] in ((2, 3) if kids else (2,))
        and strokes.shape[2] == 3
        and 2 <= strokes.shape[1] <= 512
        and np.isfinite(strokes).all(),
        "分叉段需要两条等长的边线，分开前可附加中间引导线",
    )
    require(
        d.shape == (strokes.shape[1],) and np.isfinite(d).all() and (d[:-1] > 0).all(),
        "请给每个截面一项厚度",
    )
    cut = row.get("split_u", 0.5)
    if kids:
        require(d[-1] > 0, "分叉处需要保持厚度")
    else:
        require(
            d[-1] == 0 and np.array_equal(strokes[0, -1], strokes[-1, -1]),
            "每个末梢应收为同一个点",
        )
    if base is not None:
        mid = base.mean(axis=0)
        first = mid[[0, -1]] if len(strokes) == 2 else mid[[0, len(kids[0][0]) - 1, -1]]
        strokes = np.concatenate([first[:, None], strokes], axis=1)
        d = np.r_[length(base[0] - base[1]).max(), d]
    stations = np.r_[0.0, np.cumsum(length(np.diff(strokes[[0, -1]].mean(0), axis=0)))]
    require((np.diff(stations) > 1.0e-6).all(), "相邻分叉截面中心重合")
    t = np.linspace(0, 1, n + 1)
    if not kids:
        t = t[:-1]
    s = t * stations[-1]
    rails = CubicSpline(stations, strokes, axis=1, bc_type="natural")(s)
    grid = rails[0, :, None] * (1 - u[:, None]) + rails[-1, :, None] * u[:, None]
    if len(rails) == 3:
        bow = rails[1] - ((1 - cut) * rails[0] + cut * rails[2])
        grid += bow[:, None] * ((u * (1 - u)) / (cut * (1 - cut)))[:, None]
    across = grid[:, -1] - grid[:, 0]
    tangent = np.gradient((grid[:, 0] + grid[:, -1]) / 2, axis=0)
    normal = unit(np.cross(across, tangent))
    require(
        ((normal[1:] * normal[:-1]).sum(1) > 0).all(),
        "发面发生翻转，请检查分叉两边的走向",
        "surface",
    )

    # Evaluate the thickness rail at the actual resampled stations. The
    # branch receives its own span, and inherits the parent's entire last
    # section below. A displaced crest must never shift the two edges.
    peak = ridge(rails.mean(axis=0))[:, None] if ridge is not None else None

    def profile(u):
        if peak is None:
            return np.sqrt(0.012 + 0.988 * 4 * u * (1 - u))[None, :]
        # Rational reparameterisation has a continuous tangent at the crest.
        x = u * (1 - peak) / (peak + u * (1 - 2 * peak))
        return np.sqrt(0.012 + 0.988 * 4 * x * (1 - x))

    height = profile(u)
    if kids:
        # Round the two shoulders before they separate. The lips meet on
        # one finite vertical edge, with no cap across either child.
        left, right = (profile(layout[0]) for layout in kids)
        if match_depth:
            # Approach the two outgoing thicknesses before the cut. Otherwise
            # even a fine offshoot inherits the full bulk of the parent.
            dl, dr = (child["depth_mm"][0] / d[-1] for child in row["forks"])
            left *= dl
            right *= dr
            right[:, 0] = np.minimum(left[:, -1], right[:, 0])
        separate = np.column_stack((left[:, :-1], right))
        crease = row.get("groove", 0.0)
        require(
            type(crease) in (int, float) and 0 <= crease <= 0.5,
            "槽深应在 0 到 0.5 之间",
        )
        valley = np.exp(-(((u - cut) / (0.18 * min(cut, 1 - cut))) ** 2))
        height = height * (1 - crease * valley * smoother(t[:, None] / 0.26))
        height = height + (separate - height) * smoother((t[:, None] - 0.46) / 0.54)
    half = PchipInterpolator(stations, d)(s) * 0.5
    offset = (normal * half[:, None])[:, None] * height[..., None]
    if base is not None:
        # Carry the actual parent section across the cut. A fresh normal at
        # this station would leave a notch or two crossing lips.
        f = smoother(t[:, None, None] / 0.29)
        offset += (1 - f) * ((base[0] - base[1]) * 0.5 - offset[0])
        grid += (1 - f) * (base.mean(0) - grid[0])
    return np.stack([grid + offset, grid - offset], axis=1), t, float(stations[-1])


def _fair(v, links, station, anchors, radius):
    # Minimize the change of tangent along each skin column. A new fork
    # shares its inlet with the parent, so both children constrain the same
    # vertices. No averaging across a slit. Preserve the root and each pole.
    from scipy.sparse import coo_matrix, diags
    from scipy.sparse.linalg import spsolve

    a, b, c = np.concatenate(links).T
    left = station[b] - station[a]
    right = station[c] - station[b]
    ds = (left + right) * 0.5
    scale = radius**2 / np.sqrt(ds)
    slope = np.stack(
        [scale / left, -scale * (1 / left + 1 / right), scale / right], axis=1
    )
    D = coo_matrix(
        (
            slope.ravel(),
            (np.arange(len(a)).repeat(3), np.stack([a, b, c], axis=1).ravel()),
        ),
        shape=(len(a), len(v)),
    ).tocsr()
    weight = np.bincount(b, ds, minlength=len(v))
    free = np.ones(len(v), bool)
    free[anchors] = False
    f = D[:, free]
    v[free] += spsolve(f.T @ f + diags(weight[free]), -f.T @ (D @ v))
    return v


def _seat(v, uv, row):
    """Shape the back of the common root without adding a second hair object."""
    from ..validation import vec

    spec = row["root_fill"]
    fields(spec, "part_normal fold_axis offset_mm")
    require(len(spec) == 3, "请提供分缝法线、向内弯折的方向和各站偏移")
    g = np.asarray(row["guides_mm"], float)
    center = g[[0, -1]].mean(0)
    s = np.r_[0.0, np.cumsum(length(np.diff(center, axis=0)))]
    offset = np.asarray(spec["offset_mm"], float)
    require(
        offset.shape == center.shape
        and np.isfinite(offset).all()
        and np.all(offset[-1] == 0),
        "发根背面的偏移应逐站给出，分叉处归零",
    )
    inward = unit(vec(spec["fold_axis"]))
    n = unit(vec(spec["part_normal"]))
    require(
        np.max(np.abs((g[:, 0] - center[0]) @ n)) < 1e-5,
        "发缝控制点需要处于同一分缝平面",
    )
    delta = PchipInterpolator(s, offset)(s[-1] * np.linspace(0.0, 1.0, len(v)))
    # The front lip first turns under the visible guide, then lands on the
    # scalp. Moving the whole lock would discard the drawn forehead arch.
    u = uv[0, 0, :, 0]
    w = 0.033 + 0.967 * np.maximum(0, np.sin(np.pi * u)) ** 0.8
    fold = smoother((u - 0.085) / 0.23)
    axial = (delta @ inward)[:, None] * inward
    direction = (v[:, 0] - v[:, 1]).mean(axis=1)
    side = 0 if np.sum(direction * delta) > 0 else 1
    v[:, side] += w[:, None] * (
        axial[:, None] + (delta - axial)[:, None] * fold[:, None]
    )
    v[0] -= ((v[0] - center[0]) @ n)[..., None] * n


def _cap(v, ring):
    # A root wrapping under the part has a concave cross section.
    from igl import triangle

    pts = v[ring]
    _, _, axes = np.linalg.svd(pts - pts.mean(axis=0), full_matrices=False)
    xy = (pts - pts.mean(axis=0)) @ axes[:2].T
    ix = np.arange(len(xy))
    edges = np.c_[ix, np.roll(ix, -1)]
    p, f, *_ = triangle.triangulate(xy, edges, flags="pQY")
    require(
        len(f) == len(xy) - 2 and len(p) == len(xy),
        "发根截面自交，请检查背面轮廓",
        "surface",
    )
    x, y = xy.T
    return ring[f if x @ np.roll(y, -1) > y @ np.roll(x, -1) else f[:, ::-1]]


def loft(row, *, match_depth=False, cage=False, ridge=None):
    columns = row.get("columns", 8)
    minimum = 2 if cage else 4
    require(
        type(columns) is int and minimum <= columns <= 64,
        f"每个发尖需要 {minimum} 至 64 列",
    )
    leaves = []
    layout = _partition(row, columns, leaves, single=cage)
    tails, joints, splits = [], [], []
    skins = []
    vertices, quads, caps, uv, terminal = [], [], [], [], []
    root_caps = []
    divisions = []
    tip_spans = []
    links, anchors = [], []
    count = 0

    def append(points, coords, label):
        nonlocal count
        begin = count
        v = points.reshape(-1, 3)
        count += len(v)
        vertices.append(v)
        uv.append(coords.reshape(-1, 2))
        terminal.append(np.full(len(v), label))
        return np.arange(begin, count).reshape(points.shape[:-1])

    def grow(node, layout, base=None, ids=None, start=0.0, span=(0.0, 1.0)):
        u, kids = layout
        grid, t, dist = _strip(node, layout, base, match_depth, cage, ridge)
        width = span[0] + u * (span[1] - span[0])
        x, y = np.meshgrid(width, start + t * dist)
        coords = np.stack([x, y], axis=-1)[:, None].repeat(2, axis=1)
        if ids is None:
            rows = append(grid, coords, 0)
            anchors.extend(rows[0].ravel())
            a, b = rows[0]
            if "root_fill" in row:
                root_caps.append((rows, np.r_[a[::-1], b]))
            else:
                quads.append(np.stack([a[1:], a[:-1], b[:-1], b[1:]], axis=1))
        else:
            rows = np.concatenate(
                [ids[-1:], append(grid[1:], coords[1:], 0 if kids else 2)]
            )
            links.append(np.stack([ids[-2], ids[-1], rows[1]], axis=-1).reshape(-1, 3))
        links.append(
            np.stack([rows[:-2], rows[1:-1], rows[2:]], axis=-1).reshape(-1, 3)
        )
        if cage:
            skins.append(rows)
        rings = np.concatenate([rows[:, 0], rows[:, 1, ::-1]], axis=1)
        nxt = np.roll(rings, -1, axis=1)
        bridge = np.stack([rings[:-1], nxt[:-1], nxt[1:], rings[1:]], axis=2)
        if cage and ridge is not None:
            # The second skin traverses the section in reverse. Align the
            # two triangulation diagonals in material coordinates, or a
            # saddle-shaped quad can poke through the opposite thin skin.
            lower = bridge[:, len(u):-1]
            lower[:] = np.roll(lower, 1, axis=2)
        bridge[:, -1] = np.roll(bridge[:, -1], 1, axis=1)
        quads.append(bridge.reshape(-1, 4))
        if kids:
            ix = len(kids[0][0]) - 1
            if cage:
                joints.append(rows[-1, :, ix])
            divisions.append((start + dist, rows[-1, 0, ix].item()))
            branches = []
            if cage:
                splits.append(branches)
            for child, sub, sl in zip(
                node["forks"], kids, (slice(None, ix + 1), slice(ix, None))
            ):
                us = width[sl]
                child_strip = grow(
                    child,
                    sub,
                    grid[-1, :, sl],
                    rows[-2:, :, sl],
                    start + dist,
                    (us[0], us[-1]),
                )
                if cage:
                    branches.append(child_strip)
        else:
            tip = np.asarray(node["guides_mm"][0][-1], float)
            pole = append(tip[None], np.array([[np.mean(span), start + dist]]), 2)[0]
            anchors.append(pole)
            if cage:
                tails.append((rows, pole))
            tip_spans.append((rows[1, 0, 0], pole, start, dist))
            links.append(
                np.stack([rings[-2], rings[-1], np.full(rings.shape[1], pole)], axis=1)
            )
            caps.append(
                np.stack([rings[-1], nxt[-1], np.full(rings.shape[1], pole)], axis=1)
            )
        if cage:
            # Keep the shared-edge stations even when a child splits again
            # after its sibling has already ended. The cage IDs survive subdivision.
            rails = rows[:, :, [0, -1]].reshape(len(rows), 4)
            return rails if kids else np.vstack((rails, np.full(4, pole)))

    grow(row, layout)
    v, polys, tris, uv = (
        np.vstack(vertices),
        np.vstack(quads),
        np.vstack(caps),
        np.vstack(uv),
    )
    if "fair_mm" in row:
        v = _fair(v, links, uv[:, 1], anchors, positive(row["fair_mm"], "fair_mm"))
    for root, ring in root_caps:
        base = v[root]
        _seat(base, uv[root], row)
        v[root] = base
        tris = np.vstack([tris, _cap(v, ring)])
    if cage:
        return ControlNet(
            v, polys, tris, np.asarray(anchors[: 2 * len(layout[0])]), joints, tails, splits,
            skins=skins
        )
    longest = uv[:, 1].max()
    # Each terminal reaches full flow independently, including shorter tips.
    for begin, end, start, dist in tip_spans:
        t = uv[begin : end + 1, 1]
        t[:] = start + (t - start) * ((longest - start) / dist)
    uv[:, 1] = np.clip(uv[:, 1] / longest, 0, 1)
    meta = {
        "kind": "hair_wall",
        "recipe": row,
        "tips": len(leaves),
        "columns": len(layout[0]) - 1,
        "split": divisions[0][0] / longest,
        "fork_vertices": [index for _, index in divisions],
        "_terminal": packed(np.concatenate(terminal), "u1"),
    }
    return loft_part(
        row,
        v,
        np.r_[polys.ravel(), tris.ravel()],
        np.repeat([4, 3], [len(polys), len(tris)]),
        meta,
        uv,
        color="#acb2c6",
    )
