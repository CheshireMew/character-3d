"""Joint fitting on the two supported full-body templates, in the rest T pose."""

from collections import defaultdict
import math

import numpy as np
from scipy.optimize import least_squares

from . import designer_face, designer_shape
from .validation import require
from .performance import skeleton


# A target enables only its own control. Simultaneous targets still see all
# cross-effects, e.g. making the legs longer also raises both knees.
_METRICS = {
    "height": ("净身高", "height"),
    "headRatio": ("头身比", "headSize"),
    "shoulderWidth": ("肩关节间距", "shoulders"),
    "armSpan": ("指尖臂展", "armLength"),
    "inseam": ("内腿长", "legLength"),
    "kneeHeight": ("膝高", "knee"),
    "forearm": ("肘腕距", "elbow"),
    "handLength": ("手长", "handSize"),
    "footLength": ("脚长", "footSize"),
}


def _sample(scene):
    body = scene.get("body")
    if not body or not body.origin:
        return None
    o = body.origin
    native = "_body" in o
    if not native and o.get("version") != "sick":
        return None
    owner = scene.get("head" if native else "face")
    marks = designer_shape._anchors(scene)
    if owner is None or marks is None:
        return None
    if native and not {"body_Left", "body_Right"} <= scene.keys():
        return None
    rig = {b["name"]: b["head_mm"] for b in skeleton(scene)}
    aliases = o["_bones" if native else "_original_bones"]
    joints = []
    for key in ("UpperArm", "LowerArm", "Hand", "LowerLeg"):
        for side in ("Left", "Right"):
            alias = aliases.get(side + key if native else key + "_" + side[0])
            if alias not in rig:
                return None
            joints.append(rig[alias])
    # Do not measure hair, ear accessories, shoes or any garment. Both
    # templates have a line of shared vertices on the sagittal crotch seam.
    v, h = body.v, owner.v
    scale = o["_body"].get("scale", 1.) if native else o.get("scale", 1.)
    mid = marks["head"]
    crotch = v[(np.abs(v[:, 0] - mid[0]) < .08 * scale)
               & (v[:, 2] > marks["knee"][2]) & (v[:, 2] < marks["chest"][2])]
    foot = v[v[:, 2] <= marks["foot"][2]]
    chin = h[h[:, 1] < mid[1] - .18 * np.ptp(h[:, 2])]
    if not len(crotch) or not len(foot) or not len(chin):
        return None
    left = scene["body_Left"].v if native else v
    right = scene["body_Right"].v if native else v
    points = np.array([
        *joints, left[left[:, 0].argmax()], right[right[:, 0].argmin()],
        v[v[:, 2].argmin()], crotch[crotch[:, 2].argmin()],
        foot[foot[:, 1].argmin()], foot[foot[:, 1].argmax()],
    ], dtype=float)
    head = np.array([h[h[:, 2].argmax()], chin[chin[:, 2].argmin()]], dtype=float)
    if head[0, 2] - head[1, 2] <= 0 or points[8, 0] <= points[4, 0]:
        return None
    return points, head, marks, scale if native else None


def _read(points, head):
    shoulder, elbow, wrist, knee, tips = points[:10].reshape(5, 2, 3)
    floor, crotch, toe, heel = points[10:]
    height = head[0, 2] - floor[2]

    def width(pair):
        return pair[0, 0] - pair[1, 0]

    return dict(
        height=height / 10,
        headRatio=height / (head[0, 2] - head[1, 2]),
        shoulderWidth=width(shoulder) / 10,
        armSpan=width(tips) / 10,
        inseam=(crotch[2] - floor[2]) / 10,
        kneeHeight=(knee[:, 2].mean() - floor[2]) / 10,
        forearm=np.linalg.norm(wrist - elbow, axis=1).mean() / 10,
        handLength=(width(tips) - width(wrist)) / 20,
        footLength=(heel[1] - toe[1]) / 10,
    )


def _rows(readings):
    return [dict(id=key, label=label, unit="头身" if key == "headRatio" else "cm",
                 value=round(float(readings[key]), 2))
            for key, (label, _) in _METRICS.items()]


def catalog(scene):
    sampled = _sample(scene)
    return _rows(_read(*sampled[:2])) if sampled else []


def _project(sampled, values):
    """Evaluate only measured landmarks, without rebuilding outfits or expressions."""
    points, head, marks, native_scale = sampled
    a = defaultdict(float, {k: v / 100. for k, v in values.items()})
    if native_scale is not None:
        # body.generate changes shoulder width and arm length before applying
        # the shared map. The elbow is 52.6% of the way from shoulder to hand.
        shoulder = 13. * native_scale * a.pop("body.shoulders", 0)
        arm = 38. * native_scale * a.pop("body.armLength", 0)
        points = points.copy()
        offsets = np.array([shoulder, shoulder + .526 * arm, shoulder + arm, 0., shoulder + arm])
        points[:10, 0] += np.column_stack([offsets, -offsets]).ravel()
        marks = dict(marks, shoulder=points[0], elbow=points[2], wrist=points[4])
    transform = designer_shape._body_map(marks, a)
    raw = _read(transform(points), transform(head, True))
    ratio = a.get("body.scale", 1.)
    return {key: value if key == "headRatio" else value * ratio for key, value in raw.items()}


def solve(baseline, values, locks, targets, allow_scale=False):
    require(type(allow_scale) is bool, "允许整体缩放需要布尔值")
    require(isinstance(targets, dict) and targets and targets.keys() <= _METRICS.keys(),
            "请输入至少一项可测尺寸", "mapping")
    for name, target in targets.items():
        require(type(target) in (float, int) and 0 < target <= 1.e5 and math.isfinite(target),
                f"{_METRICS[name][0]}需要有限正数", "range", measurement=name)
    specs = {c["id"]: c for c in designer_face.controls(baseline) if c["group"] == "body"}
    controls = ["body." + _METRICS[key][1] for key in targets]
    locked = set(locks)
    if allow_scale and any(k != "headRatio" for k in targets):
        controls.append("body.scale")
    active = [key for key in controls if key in specs and key not in locked and "body" not in locked]
    # Keep all existing facial or body shape keys in the reference, excluding
    # only the spatial maps that will be evaluated on the samples themselves.
    direct = {s["id"] for s, *_ in designer_face._plan(baseline)}
    dynamic = specs.keys() - direct
    body = baseline.get("body")
    if body and "_body" in (body.origin or {}):
        dynamic |= {"body.armLength", "body.shoulders"} & specs.keys()
    params = {k: values.get(k, specs[k]["default"]) for k in dynamic}
    for k, v in params.items():
        require(type(v) in (float, int) and specs[k]["min"] <= v <= specs[k]["max"],
                f'{specs[k]["label"]}超出范围', "range", control=k)
    static = {key: v for key, v in values.items() if key not in dynamic}
    # No landmark comes from the native wardrobe. Build it only on the final
    # shape, retaining any locked parts so their constraints still apply.
    foundation = {k: p for k, p in baseline.items() if p.locked or not (p.origin or {}).get("_default_outfit")}
    sampled = _sample(designer_face.deform(foundation, static))
    require(sampled, "此功能需要完整的原生全身或 Sick 模板", "mapping")
    before = _rows(_project(sampled, params))
    patch = {}
    if active:
        start = np.array([params[k] for k in active], dtype=float)
        lower, upper = ([specs[k][prop] for k in active] for prop in ("min", "max"))
        regularity = np.full(len(active), .0001)
        if "body.scale" in active:
            # Fit a requested height uniformly first. Retain the independent
            # height control for cases where another proportion hits a limit.
            # Without a height request avoid using global scale unless needed.
            if "height" in targets:
                regularity[active.index("body.scale")] = .00001
                if "body.height" in active:
                    regularity[active.index("body.height")] = .001
            else:
                regularity[active.index("body.scale")] = .005

        def error(x):
            candidate = _project(sampled, {**params, **dict(zip(active, x))})
            # Balance cm against the dimensionless head ratio. The small
            # proximity term favors minimal movement in underdetermined fits.
            delta = [(candidate[k] - goal) * (10 if k == "headRatio" else 1)
                     for k, goal in targets.items()]
            return np.r_[delta, (x - start) * regularity]

        fitted = least_squares(error, start, bounds=(lower, upper), max_nfev=35, x_scale=100.)
        for key, x, old in zip(active, fitted.x, start):
            step = specs[key]["step"]
            result = max(specs[key]["min"], min(specs[key]["max"], round(float(x) / step) * step))
            if step < 1:
                result = round(result, 2)
            if abs(result - old) > 1.e-7:
                patch[key] = result
        if "body.scale" in active and "height" in targets:
            # One final analytic correction removes the height drift from
            # quantizing the independent limb and head controls above.
            uniform = {**params, **patch, "body.scale": 100}
            desired = targets["height"] * 100 / _project(sampled, uniform)["height"]
            spec = specs["body.scale"]
            pct = max(spec["min"], min(spec["max"], round(float(desired), 2)))
            if pct != params["body.scale"]:
                patch["body.scale"] = pct
            else:
                patch.pop("body.scale", None)
    # Rebuild once to confirm the actual result, including anatomical limits,
    # garment refitting and triangle fold checks. Never report the ideal fit.
    after = catalog(designer_face.deform(baseline, {**values, **patch}))
    require(after, "形变后无法重新定位量体标记", "mapping")
    residual = {r["id"]: round(r["value"] - targets[r["id"]], 3) for r in after if r["id"] in targets}
    return dict(values=patch, before=before, after=after, residual=residual)
