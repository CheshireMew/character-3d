"""Resolve part, vertex and expression selectors shared by modeling operations."""

import numpy as np

from ..validation import require


def ids(row, n, label="vertices", minimum=1):
    raw = row[label]
    a = np.asarray(raw)
    require(
        a.ndim == 1
        and len(a) >= minimum
        and a.dtype.kind in "iu"
        and a.min() >= 0
        and a.max() < n
        and len(np.unique(a)) == len(a),
        f"{label} 需要不重复的有效索引",
        "mapping",
    )
    return a.astype(np.int64)


def key_of(row):
    name = row["id"]
    require(isinstance(name, str) and 0 < len(name) <= 128, "规则需要非空 id")
    return name


def target_records(d, part):
    return {k: v for k, v in d.get("targets", {}).items() if v["part"] == part}


def expression_records(d, part):
    keys = target_records(d, part).keys()
    return {
        k: dict(row, bind={t: w for t, w in row["bind"].items() if t in keys})
        for k, row in d.get("expressions", {}).items()
        if keys & row["bind"].keys()
    }


def turn(v):
    edge = np.diff(v, axis=0)
    d = np.linalg.norm(edge, axis=1)
    require(np.all(d > 1.0e-10), "特征线发生坍缩", "constraint")
    unit = edge / d[:, None]
    return np.degrees(np.arccos(np.clip((unit[1:] * unit[:-1]).sum(1), -1, 1)))
