"""Shared tessellation, fork topology and painted parts for parametric hair."""

from functools import lru_cache

import numpy as np

from . import designer_hair_paint as paint
from .designer_hair import _PROFILE, _shell
from .geometry import Part, loft
from .hair.geometry import arc, basis, ease
from .validation import require

STEPS = 49
SIDES = 24


def heights(z):
    return _PROFILE(np.clip(z, -112.0, 124.0))


@lru_cache(maxsize=64)
def branch(split, division, stagger, splay, stations=None):
    from .hair.forked import loft as bifurcate

    start = split * 0.01
    cut = division * 0.02 - 1.0
    root = np.array([[[u, 0.0, 0.0], [u, 0.0, -start * 10.0]] for u in (-1.0, 1.0)])
    spec = {
        "kind": "hair_wall",
        "id": "branch",
        "guides_mm": root,
        "depth_mm": [1.0, 1.0],
        "steps": stations or round((STEPS - 1) * start),
        "columns": 8,
        "split_u": 0.01 * division,
        "forks": [],
    }
    for side, left, right in ((-1, -1.0, cut), (1, cut, 1.0)):
        end = 1.0 - max(0.0, -side * stagger * 0.01) * (1.0 - start)
        u = np.linspace(0.0, 1.0, 13)[1:]
        c = 0.5 * (left + right) + side * splay * 0.01 * u
        w = 0.5 * (right - left) * (1.0 - u**2)
        z = -(start + u * (end - start)) * 10.0
        edges = np.array([np.c_[c + i * w, 0.0 * u, z] for i in (-1, 1)])
        # Both lips get denser toward a curved tip. A coarse triangle can
        # otherwise pass through the opposite face as the thickness vanishes.
        spec["forks"].append(
            {
                "guides_mm": edges,
                "depth_mm": 1.0 - u**2,
                "steps": max(24, round((STEPS - 1) * 2 * (1.0 - start))),
            }
        )
    branch = bifurcate(spec)
    return branch.v, branch.f, (branch.art[:, :2] - 0.006) / 0.988


def tuft(row, cfg):
    require(not row["split"], "头顶翘发只支持单尖，分叉请选刘海、鬓发或后发")
    shaped = cfg["parametric"].get("version") == 2
    head = 123.997 if shaped else 123.5
    root = _shell(np.deg2rad(cfg["parametric"]["part"]), np.array(head), 0.0)
    root[2] -= cfg["cap"]["drop"]
    t = np.linspace(0.0, 1.0, STEPS)
    sweep = t * np.deg2rad(260.0 + 0.65 * row["curl"])
    radius = row["length"] * 0.5
    a = np.deg2rad(row["angle"])
    bend = row["bend"]
    span = -np.sin(sweep) * np.copysign(max(3.0, abs(bend)), bend)
    rise = radius * (1.0 - np.cos(sweep))
    if shaped:
        rise += 0.62 * row["width"] * np.sin(np.pi * t) ** 0.75 * (1.0 - ease(t / 0.44))
    path = root + np.c_[np.cos(a) * span, np.sin(a) * span, rise]
    q = np.arange(SIDES) * 2.0 * np.pi / SIDES
    angle = (
        np.deg2rad(row["twist"]) * ease(t)
        if cfg["parametric"].get("version") == 2
        else np.zeros_like(t)
    )
    w, n = basis(path, [0.0, 0.0, 1.0], angle)
    pulse = (0.005 if shaped else 0.016) + np.sin(np.pi * t) ** 0.75 * (1.3 - 0.88 * t)
    ring = path[:, None] + 0.5 * pulse[:, None, None] * (
        w[:, None] * np.cos(q)[None, :, None] * row["width"]
        + n[:, None] * np.sin(q)[None, :, None] * row["thickness"]
    )
    v, f = loft(ring)
    uv = np.vstack(
        (
            np.c_[np.tile(0.5 + 0.5 * np.cos(q), len(t)), np.repeat(arc(path), SIDES)],
            [0.5, 0.0],
            [0.5, 1.0],
        )
    )
    return v, f, uv, ring, path


def piece(row, g, data, center, scale):
    v, f, uv, rings, path = data
    key = row["id"]
    info = {
        "kind": "designer_strand",
        "region": "hair",
        "group": g["id"],
        "lock": key,
        "sides": SIDES,
        "mirror": False,
        "width": row["width"],
        "label": row.get("name", key),
        "strand_kind": "ahoge" if g["region"] == "crown" else "lock",
        "connected": bool(row["split"]),
        "parametric": True,
        "volumeHair": bool(row.get("_volume")),
    }
    part = Part("hair.strand." + key, v * scale + center, f, origin=info)
    appearance = dict(
        row, kind=info["strand_kind"], highlightColor=g["sheenColor"], highlight=0
    )
    part = paint.paint(part, uv, appearance, g, path, rings)
    path = path * scale + center
    part = paint.lighting(part, center, scale, g, path, uv[:, 1])
    return part, path, g
