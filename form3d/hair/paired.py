"""Paired rear sweeps and measurements on the current (possibly sculpted) solids."""


import numpy as np

from ..validation import fields, positive, require
from .geometry import arc, length
from .parameters import finite
from .wall import sweeps as sweeps


def stations(part, through):
    """Center measured cross sections on the evaluated mesh, not the input rail."""
    from .workbench import flow

    meta = part.origin or {}
    t = flow(part)
    require(t is not None and meta.get("kind") != "hair_ribbon",
            f"{part.name} 缺少实体发流，不能核对成对走向")
    if meta.get("tips", 1) > 1:
        require("split" in meta and through <= meta["split"],
                f"{part.name} 有多个发尾，请用 through 限定到共同上段")
    u, ids = np.unique(t, return_inverse=True)
    ids = ids.ravel()
    count = np.bincount(ids)
    # Boundary caps and pole vertices are included in their own section.
    xyz = np.stack([np.bincount(ids, weights=v) / count for v in part.v.T], axis=1)
    keep = u <= through + 1.e-7
    require(keep.sum() >= 4 and u[0] < 1.e-6 and u[-1] + 1.e-6 >= through,
            f"{part.name} 缺少从根部开始的连续截面")
    points = xyz[keep]
    if u[keep][-1] < through - 1.e-7:
        points = np.vstack((points, [np.interp(through, u, v) for v in xyz.T]))
    return points


def check(scene, spec):
    """Only for explicitly declared opposite, non-crossing arcs in a head-local frame."""
    fields(spec, "name kind part opposite axis_x_mm opening min_return_mm mirror_mm max_root_mm through")
    keys = [spec["part"], spec["opposite"]]
    require(keys[0] != keys[1] and all(k in scene for k in keys), "请指定正、负 X 侧的两束实体")
    center = finite(spec["axis_x_mm"], "axis_x_mm")
    through = finite(spec.get("through", 1), "through", .01, 1.)
    limit = finite(spec["mirror_mm"], "mirror_mm", 0)
    root = finite(spec["max_root_mm"], "max_root_mm", 0)
    tuck = positive(spec["min_return_mm"], "min_return_mm")
    marks = np.asarray(spec["opening"], float)
    require(marks.ndim == 2 and marks.shape[1] == 2 and 1 <= len(marks) <= 32
            and np.isfinite(marks).all() and np.all(marks > 0)
            and np.all(np.diff(marks[:, 0]) > 0) and marks[-1, 0] < 1,
            "opening 需要依次给出 [弧长比例, 最少展开毫米数]")
    sides, failures, lines = {}, [], []
    for k, sign in zip(keys, (1, -1)):
        p = stations(scene[k], through)
        p[:, 0] = sign * (p[:, 0] - center)
        s = arc(p)
        x = p[:, 0]
        turn = int(np.argmax(x))
        spread = np.interp(marks[:, 0], s, x) - x[0]
        inward = float(x[turn] - x[-1])
        sides[k] = dict(root_mm=float(x[0]), opening_mm=spread.tolist(),
                        turn_at=float(s[turn]), span_mm=float(x[turn]),
                        return_mm=inward, min_side_mm=float(x.min()))
        lines.append((s, p))
        if abs(x[0]) > root + 1.e-6:
            failures.append(dict(part=k, reason="root", at=0.))
        if x.min() < -1.e-6:
            failures.append(dict(part=k, reason="crossed", at=float(s[x.argmin()])))
        for at, minimum in marks[spread + 1.e-6 < marks[:, 1]]:
            failures.append(dict(part=k, reason="opening", at=float(at), min_mm=float(minimum)))
        if inward + 1.e-6 < tuck:
            failures.append(dict(part=k, reason="return", at=1.))
    # On each linear interval the largest mirror error is at one endpoint.
    # Include both sets of knots so a brief kink cannot fall between samples.
    grid = np.union1d(lines[0][0], lines[1][0])
    a, b = [np.stack([np.interp(grid, s, v) for v in p.T], axis=1) for s, p in lines]
    gap = length(a - b)
    if gap.max() > limit + 1.e-6:
        failures.append(dict(reason="mirror", at=float(grid[gap.argmax()])))
    return dict(passed=not failures, failures=failures, sides=sides, through=through,
                mirror_error_mm=float(gap.max()), opening=marks.tolist(), axis_x_mm=center)
