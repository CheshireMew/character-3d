"""Fit the two projected edges of an editable sheet to a registered front drawing."""

import numpy as np
from scipy.interpolate import CubicSpline

from .designer_hair_rails import envelope, measure as measure, refine as refine, validate as validate
from .validation import fields, require, vec


def _strokes(gray, y, scale):
    row = gray[y]
    edges = np.flatnonzero(np.diff(np.r_[False, row < 155, False])).reshape(-1, 2)
    result = []
    for a, b in edges:
        if b - a > max(4, scale * 1.9):
            continue
        lo, hi = max(0, a - 1), min(len(row), b + 1)
        result.append(
            np.average(np.arange(lo, hi), weights=np.clip(238.0 - row[lo:hi], 0, 224))
        )
    return np.array(result)


def _fit(z, offsets, search):
    # Penalise changes in slope across the missing parts of a stroke.
    knots = np.linspace(z.min(), z.max(), 8)
    b = CubicSpline(knots, np.eye(len(knots)), bc_type="natural")(z)
    penalty = np.diff(np.eye(len(knots)), n=2, axis=0)
    observed = np.isfinite(offsets)
    w = observed.astype(float)
    v = np.nan_to_num(offsets)
    for _ in range(5):
        a = b * w[:, None]
        coef = np.linalg.solve(
            b.T @ a + 8.0 * penalty.T @ penalty + 0.16 * np.eye(len(knots)), a.T @ v
        )
        residual = abs(v - b @ coef)
        w = observed / (1 + (residual / max(0.6, search * 0.19)) ** 2)
    valid = observed & (residual < max(0.8, 0.31 * search))
    return knots, coef, valid


def fit(cfg, settings):
    from PIL import Image

    from .designer_hair_sheets import Shape

    fields(settings, "image origin pixelsPerMm locks search strength span")
    keys = settings.get("locks")
    require(
        isinstance(keys, list)
        and 1 <= len(keys) <= 32
        and all(isinstance(k, str) for k in keys)
        and len(set(keys)) == len(keys),
        "描线需要提供不重复的发束编号",
    )
    require(isinstance(settings.get("image"), str), "需要线稿路径")
    cx, cy = vec(settings.get("origin"), 2)
    scale = settings.get("pixelsPerMm")
    require(
        type(scale) in (int, float) and 0.2 <= scale <= 40, "需要标准头部每毫米的像素数"
    )
    lo, hi = vec(settings.get("span", [9, 94]), 2) * 0.01
    search = settings.get("search", 5.0)
    strength = settings.get("strength", 90)
    require(
        0 <= lo < hi <= 1
        and hi - lo >= 0.15
        and type(search) in (int, float)
        and 0.5 <= search <= 12
        and type(strength) in (int, float)
        and 0 < strength <= 100,
        "请检查描线范围、搜索距离和强度",
    )
    with Image.open(settings["image"]) as im:
        require(max(im.size) <= 8192, "线稿长边最多 8192 像素")
        rgba = im.convert("RGBA")
        paper = Image.new("L", im.size, 255)
        paper.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        gray = np.asarray(paper)
    rows = {r["id"]: r for r in cfg["strands"]}
    shape = Shape(cfg["parametric"], 0, rows["back"]["turn"])
    cache = {}
    for key in keys:
        require(
            key in rows
            and key not in ("fringe", "back")
            and rows[key]["group"] != "crown"
            and rows[key]["visible"],
            f"请选择可见的独立发束 {key}",
        )
        row = rows[key]
        web = shape.lock(dict(row, rails=None), 0.0)
        v, f = np.vstack(web.vertices), np.vstack(web.faces)
        top, bottom = v[:, 2].max(), v[:, 2].min()
        lines = np.unique(
            np.round(
                cy - (top - (top - bottom) * np.linspace(lo, hi, 128)) * scale
            ).astype(int)
        )
        lines = lines[(lines >= 0) & (lines < len(gray))]
        require(len(lines) > 12, "有效线稿范围太小，请检查头部原点和比例")
        z = (cy - lines) / scale
        old = envelope(v, f, z)
        measured = np.full_like(old, np.nan)
        for i, y in enumerate(lines):
            if y not in cache:
                cache[y] = (_strokes(gray, y, scale) - cx) / scale
            x = cache[y]
            if not len(x):
                continue
            for j, start in enumerate(old[i]):
                dist = abs(x - start)
                best = np.argmin(dist)
                if dist[best] > search or (
                    len(x) > 1 and np.partition(dist, 1)[1] - dist[best] < 0.28
                ):
                    continue
                measured[i, j] = x[best]
            if measured[i, 0] >= measured[i, 1]:
                measured[i] = np.nan
        curves = []
        marks = []
        for j in range(2):
            knots, coef, valid = _fit(z, measured[:, j] - old[:, j], search)
            require(
                valid.sum() >= max(9, 0.15 * len(lines)),
                f"{key} 的第 {j + 1} 条边缺少可靠墨线",
                "fit",
            )
            curves.append(np.clip(coef, -search, search))
            marks.extend(
                [
                    [
                        round(float(z[i]), 4),
                        j,
                        round(float(measured[i, j]), 4),
                        round(float(old[i, j]), 4),
                    ]
                    for i in np.flatnonzero(valid)
                ]
            )
        row["rails"] = {
            "edges": np.column_stack([knots, *curves]).round(5).tolist(),
            "marks": marks,
        }
        row["fitStrength"] = strength
        row["frontLock"] = True
