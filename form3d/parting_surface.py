"""Shape the cap and shade reconstructed locks."""

import numpy as np

from .hair_reconstruction import chart, surface
from .hair_solid import X, foundation, normals
from .strand_cards import ease, unit


def radius_at(q):
    # One depth field for the entire haircut. All layers share the same
    # taper at the parting and the same flared silhouette at the nape.
    z = q[..., 2]
    phi = np.abs(np.arctan2(q[..., 0], -q[..., 1]))
    sides = ease((phi - 0.84) / 0.67)
    rear = ease((phi - 1.75) / 0.87)
    drop = ease((65 - z) / 125)
    tuck = ease((-z - 60) / 82)
    front = -9 * ease((-z - 7) / 64) - 17 * ease((-z - 62) / 42)
    front *= 1 - ease((phi - 0.45) / 0.72)
    radius = 105.7 + front + drop * (23 * sides - 10 * rear) - tuck * (43 * sides - 10 * rear)
    return radius + 5 * ease((z - 57) / 41)


def crown(points, rotation):
    """Turn the part and both sides back along the dome, preserving radius.
    Apply the same field to the cap and the strands. Fade out above the
    forehead to keep the fringe and cheek silhouettes independent.
    """
    central, extra = rotation
    x, y, z = np.moveaxis(points, -1, 0)
    w = ease((z - 5.0) / 95.0) * ease((y + 119.0) / 69.0) * (1.0 - 0.83 * ease((y - 35.0) / 85.0))
    angle = (
        (central + extra * (1.0 - np.exp(-abs(x) / 14.0)) * (1 - 0.76 * ease((y - 5) / 60.0)))
        * ease((145.0 - abs(x)) / 123.0)
        * w
    )
    sn, cs = np.sin(angle), np.cos(angle)
    y[:], z[:] = cs * y + sn * z, cs * z - sn * y


def tint(m, center, level):
    shade = 0.94 + 0.03 * np.sin(m.phase) + 0.05 * level / 9
    low = ease((10 - (m.v - center)[:, 2]) / 121)[:, None] ** 2
    m.color = shade * ((1 - low) * [0.165, 0.134, 0.226] + low * [0.137, 0.176, 0.367])
    m.kind = 6


def style_lock(m, center, a):
    """Round the shading across each section without inflating its mesh."""
    from .hair_solid import close

    u, t = m.uv.T
    ridge = (1.0 - X**2)[None, :]
    n = unit(a.points)
    width = np.linalg.norm(a.points[:, 0] - a.points[:, 8], axis=1) * 0.5
    height = a.relief * 0.16 * width
    proxy = a.points + (height[:, None] * ridge)[..., None] * n
    m.normal = normals(close(proxy), m.f)
    shade = 0.73 + 0.26 * (a.level / 9) + 0.084 * np.sin(m.phase * 1.7)
    shape = 1.12 - 0.51 * u**4 + 0.09 * np.cos(5 * u + m.phase)
    tone = shade * shape * (1 + 0.26 * ease(((m.v - center)[:, 2] - 56) / 56))
    f = t + 0.016 * np.cos(u * 6 + m.phase)
    detail = 0.52 + 0.48 * np.cos(18 * u + 4 * t + m.phase)
    edge = ease((0.97 - np.abs(u)) / 0.34)
    tone *= 0.92 + 0.12 * detail + 0.13 * edge
    tone += 0.38 * edge * detail**2 * np.exp(-(((f - 0.41) / 0.036) ** 2))
    m.color *= tone[:, None]
    m.color += (
        np.array([0.055, 0.057, 0.102]) * ease((t[:, None] - 0.53) / 0.47) * (1 - 0.72 * u[:, None] ** 4)
    )


def cap(center, rotation=None):
    base = foundation(center)
    q, old = chart(base.v - center)
    radius = old + ease((q[:, 2] - 46) / 23) * (radius_at(q) - 0.16 - old)
    base.v = surface(q, radius) + center
    if rotation is not None:
        p = base.v - center
        crown(p, rotation)
        base.v = p + center
    base.normal = normals(base.v, base.f)
    base.color *= [0.48, 0.43, 0.51]
    return base
