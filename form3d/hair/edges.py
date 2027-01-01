"""Closed hair locks lofted between two authored, clamped cubic B-splines."""

import numpy as np
from scipy.interpolate import BSpline

from ..validation import fields, require
from .edge_fit import fit, knots
from .junction import loft_part, unit


def _prior(row):
    if "edges_mm" not in row:
        return None
    pts = np.asarray(row["edges_mm"], float)
    require(
        pts.ndim == 3
        and pts.shape[0] == 2
        and pts.shape[2] == 3
        and 4 <= pts.shape[1] <= 128
        and np.isfinite(pts).all(),
        "两条边各需要相同数量的 XYZ 控制点，至少四点",
    )
    require(np.array_equal(pts[0, -1], pts[1, -1]), "两条边应收于同一发尖")
    return pts


def surface(row, t, u):
    """Same fitted envelope for a shared-edge loft, a fork or a set of ribbons."""
    pts = _prior(row)
    report = {}
    if "edge_fit" in row:
        pts, report["edge_fit"] = fit(row["edge_fit"], pts)
    m = pts.shape[1]
    depth = np.asarray(row["depth_mm"], float)
    require(
        depth.shape in ((), (m,))
        and np.isfinite(depth).all()
        and (
            depth > 0 if depth.ndim == 0 else np.all(depth[:-1] > 0) and depth[-1] == 0
        ),
        "厚度应为正数，或每对控制点一个正数且发尖为零",
    )
    if depth.ndim == 0:
        depth = np.r_[np.full(m - 1, depth), 0.0]
    curve = BSpline(knots(m), pts.transpose(1, 0, 2), 3)
    a, b = curve(t).transpose(1, 0, 2)
    cross = b[:-1] - a[:-1]
    tangents = curve(t[:-1], 1)
    normals = unit(np.cross(cross, tangents.mean(axis=1)))
    require(
        np.all((normals[:-1] * normals[1:]).sum(1) > 0)
        and np.all((np.cross(cross[:, None], tangents) * normals[:, None]).sum(2) > 0),
        f"{row['id']} 边线相交或反折，请调整两边对应的控制点",
        "surface",
    )
    center = (1 - u[:, None]) * a[:, None] + u[:, None] * b[:, None]
    thick = BSpline(knots(m), depth, 3)(t)
    return center, np.vstack([normals, normals[-1]]), thick, report


def loft(row):
    """The skins share vertices on both edges. Only the interior acquires thickness."""
    fields(row, "kind id steps columns edges_mm edge_fit depth_mm color locked finish")
    n, cols = row.get("steps", 96), row.get("columns", 16)
    require(
        type(n) is int and 12 <= n <= 512 and type(cols) is int and 4 <= cols <= 256,
        "纵向 12 到 512 段，横向 4 到 256 段",
    )
    # Give the faster end spans more samples without crowding the pole.
    s = np.linspace(0.0, 1.0, n + 1)
    t = s - 0.54 * np.sin(2 * np.pi * s) / (2 * np.pi)
    t[-1] = 1.0
    u = 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, cols + 1))
    center, normals, thick, report = surface(row, t, u)
    thick, normals = thick[:-1], normals[:-1]
    lift = (thick[:, None] * normals)[:, None] * np.sqrt(u * (1 - u))[None, :, None]
    face = center[:-1] + lift
    back = center[:-1] - lift
    ring = np.concatenate([face, back[:, -2:0:-1]], axis=1)
    v = np.vstack([ring.reshape(-1, 3), center[-1, 0]])
    # Each ring starts at edge A, passes B, then returns along the underside.
    ids = np.arange(len(v) - 1).reshape(n, 2 * cols)
    nxt = np.roll(ids, -1, axis=1)
    sides = np.stack([ids[:-1], nxt[:-1], nxt[1:], ids[1:]], axis=2).reshape(-1, 4)
    end = np.stack([ids[-1], nxt[-1], np.full(2 * cols, len(v) - 1)], axis=1)
    j = np.arange(1, cols - 1)
    root = np.stack([j + 1, j, 2 * cols - j, 2 * cols - j - 1], axis=1)
    caps = np.array([[1, 0, 2 * cols - 1], [cols, cols - 1, cols + 1]])
    indices = np.concatenate([f.ravel() for f in (sides, root, end, caps)])
    sizes = np.repeat([4, 3], [len(sides) + len(root), len(end) + 2])
    uv = np.vstack(
        [
            np.c_[np.tile(np.r_[u, u[-2:0:-1]], n), np.repeat(t[:-1], 2 * cols)],
            [0.5, 1.0],
        ]
    )
    origin = {
        "kind": "hair_wall",
        "recipe": row,
        "tips": 1,
        "rails": 2,
        "columns": cols,
        **report,
    }
    return loft_part(row, v, indices, sizes, origin, uv,
                     finish_grid=(t, u, center, np.array([0.0, 1.0])))
