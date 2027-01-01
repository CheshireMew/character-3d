"""Sample animation tracks and compute joint transforms."""

import numpy as np
from scipy.spatial.transform import Rotation


def sample(track, t, rotate):
    ts, v, interp = track
    k = max(0, int(np.searchsorted(ts, t, "right")) - 1)
    if k + 1 == len(ts) or t <= ts[0] or interp == "STEP":
        return np.split(v[k], 3)[1] if interp == "CUBICSPLINE" else v[k]
    dt = ts[k + 1] - ts[k]
    u = (t - ts[k]) / dt
    a, b = v[k], v[k + 1]
    if interp == "CUBICSPLINE":
        _, a, da = np.split(a, 3)
        db, b, _ = np.split(b, 3)
        return (1 - u) ** 2 * ((1 + 2 * u) * a + u * dt * da) + u * u * ((3 - 2 * u) * b - (1 - u) * dt * db)
    if rotate:
        dot = np.clip(a @ b, -1, 1)
        if dot < 0:
            dot, b = -dot, -b
        if dot < 0.9995:
            theta = np.arccos(dot)
            return (np.sin((1 - u) * theta) * a + np.sin(u * theta) * b) / np.sin(theta)
    return a * (1 - u) + b * u


def transforms_at(nodes, channels, t, parents):
    cache = {}

    def value(i, k, default):
        return sample(channels[i, k], t, k == "rotation") if (i, k) in channels else nodes[i].get(k, default)

    def matrix(i):
        if i not in cache:
            if "matrix" in nodes[i]:
                local = np.asarray(nodes[i]["matrix"]).reshape(4, 4).T
            else:
                local = np.eye(4)
                local[:3, :3] = Rotation.from_quat(value(i, "rotation", [0, 0, 0, 1])).as_matrix() * value(
                    i, "scale", [1, 1, 1]
                )
                local[:3, 3] = value(i, "translation", [0] * 3)
            cache[i] = matrix(parents[i]) @ local if i in parents else local
        return cache[i]

    return matrix, value
