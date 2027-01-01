"""Validate numeric controls and tables in hair recipes."""
import numpy as np


def finite(x, tag, low=-100000, high=100000, integer=False):
    if (type(x) not in ((int,) if integer else (int, float))
            or not np.isfinite(x) or not low <= x <= high):
        raise ValueError(f"{tag} 应在 {low} 和 {high} 之间")
    return x


def array(value, cols, tag, *, knots=False):
    x = np.asarray(value, float)
    if x.ndim != 2 or x.shape[1] != cols or len(x) < 2 or not np.isfinite(x).all():
        raise ValueError(f"{tag} 需要至少两行 {cols} 列的数值")
    if knots and (x[0, 0] != 0 or x[-1, 0] != 1 or np.any(np.diff(x[:, 0]) <= 0)):
        raise ValueError(f"{tag} 首列要从 0 严格递增到 1")
    return x


def vector(x, tag, size=3):
    a = np.asarray(x, float)
    if a.shape != (size,) or not np.isfinite(a).all():
        raise ValueError(f"{tag} 需要 {size} 个有限值")
    return a


def keys(obj, allowed, tag):
    if not isinstance(obj, dict):
        raise ValueError(f"{tag} 需要 JSON 对象")
    extra = set(obj)-set(allowed)
    if extra:
        raise ValueError(f"{tag} 未知参数 {sorted(extra)}")
