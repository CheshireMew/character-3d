"""Request validation shared by commands and domain modules."""
import numpy as np


class Problem(ValueError):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code, self.details = code, details


def require(test, message, code="invalid", **details):
    if not test:
        raise Problem(code, message, **details)


def fields(data, allowed):
    require(isinstance(data, dict), "需要 JSON 对象")
    unknown = data.keys() - set(allowed.split())
    require(not unknown, f"未知字段 {sorted(unknown)}")


def positive(x, label):
    require(type(x) in (float, int) and np.isfinite(x) and x > 0, f"{label} 必须是有限正数")
    return float(x)


def vec(x, n=3):
    a = np.asarray(x, dtype=float)
    require(a.shape == (n,) and np.isfinite(a).all(), f"需要 {n} 个有限数值")
    return a
