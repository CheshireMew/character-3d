"""Sample loft coordinates and construct closed grids for clothing and trims."""

import numpy as np

from .validation import require


def count(value, minimum, maximum):
    require(type(value) is int and minimum <= value <= maximum, f"采样数需要在 {minimum} 到 {maximum} 之间")
    return value


def layout(spec):
    kind = spec["kind"]
    if kind == "profile":
        return (len(spec["sections"]) - 1) * spec.get("steps", 4) + 1, spec.get("sides", 64), True
    if kind == "loft":
        return len(spec["sections"]), spec.get("sides", 32), True
    if kind == "panel":
        nu, nv = spec.get("samples", [6, 24])
        closed = spec.get("closed", False)
        spans = len(spec["rails"]) - 1
        spans = 2 * spans if spec.get("mirror") else spans + int(closed)
        return nv + 1, nu * spans + int(not closed), closed
    require(kind == "wrap", "贴片需要 profile、loft、panel 或另一层 wrap 作为底面")
    nu, nv = spec["samples"]
    closed = spec.get("closed", False)
    return nv + 1, nu + int(not closed), closed


def sample(parent, u, v, *, paired=False, inner=False):
    """Interpolate on the requested face of the edited material lattice."""
    rows, cols, closed = layout(parent.origin)
    start = rows * cols if inner else 0
    require(not inner or parent.origin["kind"] in ("panel", "wrap"), "内层缝制需要双层裁片")
    grid = parent.v[start : start + rows * cols].reshape(rows, cols, 3)
    if parent.origin["kind"] == "loft":
        u = u - 0.25
    if not closed:
        require(u.min() >= 0 and u.max() <= 1, "已越过开放衣片边界")
    x = u * (cols if closed else cols - 1)
    y = v * (rows - 1)
    j = np.minimum(np.floor(y).astype(int), rows - 2)
    i = np.floor(x).astype(int)
    if not closed:
        i = np.minimum(i, cols - 2)
    s, t = (x - i)[:, None], (y - j)[:, None]
    if not paired:
        j, s, t = j[:, None], s[None, :, :], t[:, None, :]
    i, k = i % cols, (i + 1) % cols
    a, b, c, d = grid[j, i], grid[j, k], grid[j + 1, i], grid[j + 1, k]
    return ((1 - s) * a + s * b) * (1 - t) + ((1 - s) * c + s * d) * t


def strip_faces(grid, closed):
    a, b = grid[:-1], grid[1:]
    if not closed:
        return np.vstack(
            (
                np.c_[a[:, :-1].ravel(), a[:, 1:].ravel(), b[:, 1:].ravel()],
                np.c_[a[:, :-1].ravel(), b[:, 1:].ravel(), b[:, :-1].ravel()],
            )
        )
    return strip_faces(np.c_[grid, grid[:, :1]], False)


def solid_sheet(xyz, normal, closed, gap, thick):
    grid = np.arange(xyz.size // 3).reshape(xyz.shape[:2])
    n = grid.size
    outer = strip_faces(grid, closed)
    faces = [outer, outer[:, ::-1] + n]
    # Each exposed edge has the opposite winding to its outer neighbour.
    for border in (grid[0], grid[-1, ::-1]):
        faces.append(strip_faces(np.stack([border + n, border]), closed))
    if not closed:
        for border in (grid[::-1, 0], grid[:, -1]):
            faces.append(strip_faces(np.stack([border + n, border]), False))
    vertices = np.vstack([xyz + normal * (gap + thick), xyz + normal * gap]).reshape(-1, 3)
    return vertices, np.vstack(faces)
