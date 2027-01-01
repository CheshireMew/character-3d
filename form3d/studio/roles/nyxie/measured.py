"""Fusion06's own fitted neutral controls. Part IDs and masks apply only to this fit."""

import numpy as np

from ....validation import fields, require, vec

FIELDS = "scale bob_width bob_length_mm fringe_length_mm cowlick_height_mm chin_length_mm cheek_width nose_projection_mm train_flare train_length_mm sleeve_puff pin_offset_mm"


def controls(spec, row):
    require(
        spec.get("source") == "Nyxie Fusion06 / neutral", "需要 Fusion06 的静止拟合数据"
    )
    ctrl = {**spec["controls"], **row.get("controls", {})}
    fields(ctrl, FIELDS)
    for key in FIELDS.split():
        v = ctrl[key]
        if key == "pin_offset_mm":
            vec(v, 3)
        else:
            require(
                type(v) in (float, int)
                and np.isfinite(v)
                and (key.endswith("_mm") or v > 0),
                "角色控制参数无效",
                key=key,
            )
    return ctrl


def material(desc):
    key = desc["finish"]
    gold = key == "gold"
    return {
        "opacity": {"silk": 0.62, "veil": 0.67}.get(key, 1.0),
        "single_sided": key == "outline",
        "_metal": 0.57 if gold else 0.0,
        "_rough": 0.29 if gold else 0.72,
    }


def ease(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def design(p, i, ctrl):
    v = p.copy()
    x, y, z = p.T
    if i == 426:
        # Falloff masks follow the fringe, nape and cowlick rather than view angle.
        v[:, 1] += ctrl["cowlick_height_mm"] * ease(1666, 1702, y)
        front = ease(83, 133, z) * (1 - ease(78, 142, abs(x)))
        v[:, 1] -= ctrl["fringe_length_mm"] * front * (1 - ease(1495, 1601, y))
        v[:, 1] -= ctrl["bob_length_mm"] * (1 - front) * (1 - ease(1411, 1543, y))
        v[:, 0] *= 1 + (ctrl["bob_width"] - 1) * ease(35, 145, abs(x))
    if 396 <= i <= 425:
        v[:, 0] *= 1 + (ctrl["cheek_width"] - 1) * ease(12, 68, np.abs(x)) * ease(
            1404, 1445, y
        ) * (1 - ease(1460, 1485, y)) * ease(18, 80, z)
        v[:, 1] -= ctrl["chin_length_mm"] * ease(56, 100, z) * (1 - ease(1404, 1441, y))
        v[:, 2] += (
            ctrl["nose_projection_mm"]
            * (1 - ease(4, 22, abs(x)))
            * (1 - ease(2, 21, abs(y - 1462)))
        )
    if i in [125, 126]:
        fall = 1 - ease(185, 1010, y)
        v[:, 0] *= 1 + (ctrl["train_flare"] - 1) * fall
        v[:, 1] -= ctrl["train_length_mm"] * fall
    if i in [107, 111]:
        s = np.sign(x)
        w = ease(952, 1025, y) * (1 - ease(1115, 1210, y))
        v[:, 0] += (x - s * (250 - 0.47 * (y - 980))) * (ctrl["sleeve_puff"] - 1) * w
        v[:, 2] += (z - 48) * (ctrl["sleeve_puff"] - 1) * w
    if 71 <= i <= 94:
        v += np.array(ctrl["pin_offset_mm"])
    v *= ctrl["scale"]
    return v
