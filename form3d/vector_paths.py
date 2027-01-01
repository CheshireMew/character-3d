"""Read vector hair sheets and construct smooth path data."""

import json
import re

import numpy as np
from scipy.ndimage import gaussian_filter1d

from .validation import require

FORMAT = "form3d.hair-drawing.1"


def cubic_fit(points, tol=0.46):
    # Fit a parametric cubic on chord length and split at the worst residual.
    p = points
    if len(p) < 4:
        return [[*p[0], *p[-1], *p[-1]]]
    u = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    u /= max(u[-1], 1e-8)
    B = np.stack([(1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u**3], 1)
    ctrl = np.linalg.lstsq(B[:, 1:3], p - B[:, [0, 3]] @ p[[0, -1]], rcond=None)[0]
    error = np.linalg.norm(B @ np.vstack([p[0], ctrl, p[-1]]) - p, axis=1)
    if error.max() < tol or len(p) < 6:
        return [[*ctrl.ravel(), *p[-1]]]
    k = np.clip(np.argmax(error), max(2, len(p) // 10), min(len(p) - 3, len(p) * 9 // 10))
    return cubic_fit(p[: k + 1], tol) + cubic_fit(p[k:], tol)


def fair(p, sigma=1.35):
    if len(p) < 5:
        return p
    if np.array_equal(p[0], p[-1]):
        a = gaussian_filter1d(p[:-1], sigma, axis=0, mode="wrap")
        return np.vstack([a, a[0]])
    n = len(p)
    x = np.vstack([2 * p[0] - p[:0:-1], p, 2 * p[-1] - p[-2::-1]])
    return gaussian_filter1d(x, sigma, axis=0)[n - 1 : 2 * n - 1]


def drawpath(p, tol=0.46):
    return "M" + fmt(p[0]) + "C" + " ".join(fmt(seg) for seg in cubic_fit(p, tol))


def fmt(x):
    return " ".join(str(round(float(xx), 2)) for xx in x)


def read_sheet(path, kind):
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    require(data["format"] == kind and data["views"], f"需要非空的 {kind} 文件")
    ids = [v["id"] for v in data["views"]]
    require(
        len(set(ids)) == len(ids) and all(re.fullmatch("[A-Za-z0-9_-]+", s) for s in ids),
        "视角编号无效或重复",
    )
    return data
