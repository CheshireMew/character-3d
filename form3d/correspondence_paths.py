"""Geometry and view ordering for hair correspondence diagrams."""

import numpy as np

TITLES = {
    "curl": "弯月呆毛",
    "fan": "发顶",
    "fringe": "刘海",
    "cheek": "脸侧",
    "outer": "外披",
    "back": "后脑",
    "nape": "内卷",
}


ORDER = "FQSHB"


def unit(v):
    return v / max(1e-9, np.linalg.norm(v))


def sample_path(p, n=21):
    t = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    return np.array([np.interp(np.linspace(0, t[-1], n), t, col) for col in p.T]).T


def bezier(p, q, u, v, hint=None):
    """Minimise the integral of squared acceleration with fixed end tangents.

    In normalised chord units the only unknowns are the lengths of the two
    handles. A matching, uninterrupted stroke supplies a soft shape prior.
    """
    length = max(1e-8, np.linalg.norm(q - p))
    d = (q - p) / length
    A = np.array([[2.0, u @ v], [u @ v, 2.0]])
    b = np.array([d @ u, d @ v])
    if hint is not None:
        t = np.linspace(0, 1, len(hint))[1:-1, None]
        shape = hint[1:-1] - ((1 - t) * hint[0] + t * hint[-1])
        reference = (p + t * (q - p) + shape) - (p + (t * t * (3 - 2 * t)) * (q - p))
        design = np.stack((3 * (1 - t) ** 2 * t * u, -3 * (1 - t) * t**2 * v), axis=-1).reshape(-1, 2)
        weight = 4 / len(t)
        A += weight * design.T @ design
        b += weight * design.T @ reference.reshape(-1) / length
    x, y = np.clip(np.linalg.solve(A, b), 0.16, 0.58)
    return [p, p + x * length * u, q - y * length * v, q]


def path(curves):
    def fmt(values):
        return " ".join(str(round(float(x), 2)) for x in values)

    return "M" + fmt(curves[0][0]) + "C" + " ".join(fmt(np.ravel(c[1:])) for c in curves)
