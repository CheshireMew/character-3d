"""Project subpixel rays and identify occluders for orthographic cameras."""

import numpy as np


def pitch(cam):
    return 2 * cam.half[0] / cam.size[0]


def ray_directions(axis, count):
    # Zero direction components at a BVH slab boundary can produce 0 * inf
    # and miss both incident faces. The bias is <1e-9 mm over a 1 m ray.
    direction = np.where(axis == 0, 1e-13, axis)
    return np.tile(direction, (count, 1))


def _ray_frame(cam, xy):
    """Cast subpixel rays in the same orthographic frame as Camera.probe."""
    uv = (xy - (np.array(cam.size) - 1) / 2) * [1, -1] * pitch(cam)
    origin = cam.center + uv @ cam.axes[:2] + cam.half[2] * cam.axes[2]
    direction = ray_directions(-cam.axes[2], len(xy))
    return origin, direction


def rays(cam, part, xy):
    return part.tree.intersect_ray(part.v, part.f, *_ray_frame(cam, xy))


def first_depth(part, origins, directions):
    face, depth, _ = part.tree.intersect_ray_first(part.v, part.f, origins, directions)
    return np.where(face >= 0, depth, np.inf)


def foreground(parts, origins, directions):
    """Nearest visible solid per ray. Equal-depth parts have no unique owner."""
    best = np.full(len(origins), np.inf)
    second = best.copy()
    owner = np.full(len(origins), None, object)
    for name, part in parts.items():
        d = first_depth(part, origins, directions)
        closer = d < best
        owner[closer] = name
        second = np.minimum(second, np.maximum(d, best))
        best = np.minimum(best, d)
    tied = np.isfinite(best) & (second <= best + 1e-5)
    owner[tied] = None
    return owner, tied
