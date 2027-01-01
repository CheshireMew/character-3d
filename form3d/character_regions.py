"""Map character roles and landmarks to mesh regions and controls."""

from dataclasses import replace

import numpy as np

from .validation import require


def selections(role):
    for item in role["parts"]:
        yield (item, None) if isinstance(item, str) else (item["part"], item["faces"])


def identify(design, name, face=None):
    return [
        key
        for key, rule in design.get("roles", {}).items()
        for n, ranges in selections(rule)
        if name == n and (face is None or ranges is None or any(a <= face < b for a, b in ranges))
    ]


def indices(p, ranges):
    return np.arange(len(p.f)) if ranges is None else np.concatenate([np.arange(a, b) for a, b in ranges])


def group(parts, design, key):
    if key in design.get("roles", {}):
        return {n: indices(parts[n], r) for n, r in selections(design["roles"][key])}
    require(key in parts, f"未知部件或区域 {key}", "mapping")
    return {key: np.arange(len(parts[key].f))}


def subset(parts, design, key):
    return {n: replace(parts[n], f=parts[n].f[ids]) for n, ids in group(parts, design, key).items()}


def nearby_controls(p, verts):
    o = p.origin or {}
    if o.get("kind") == "parted" and "_guide" in o:
        guide = np.asarray(o["_guide"]) + o["center_mm"]
    elif p.guide is not None:
        guide = p.guide[:, :3]
    else:
        return {}
    d = np.linalg.norm(guide - p.v[verts].mean(0), axis=1)
    i = int(d.argmin())
    return dict(
        guide=dict(
            station=i,
            point_mm=guide[i].tolist(),
            distance_mm=float(d[i]),
            lock=o.get("lock"),
            collection=o.get("collection"),
        )
    )
