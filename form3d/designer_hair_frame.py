"""Designer head coordinates and iris clearance shared by all hair generators."""

import numpy as np


def head_frame(scene):
    head = scene.get("head")
    face = scene.get("face")
    owner = head or face
    fit = (owner.origin or {}).get("_designer_head") if owner else None
    if fit:
        return np.asarray(fit["origin"], float), float(fit["scale"])
    if head and "_anatomy" in (head.origin or {}):
        row = head.origin["_anatomy"]
        return np.asarray(row["center_mm"], float), row.get("height_mm", 218.) / 218.
    if face and (face.origin or {}).get("version") in ("sick", "sick-head"):
        o = face.origin
        scale = o["scale"]
        return np.asarray(o["offset_mm"]) + np.array([0., -12., 1185.]) * scale, .985 * scale
    anchor = face or head or scene.get("scalp")
    if anchor:
        return anchor.bounds.mean(0), float(np.ptp(anchor.bounds[:, 2])) / 218.
    return np.zeros(3), 0.


def eye_regions(scene):
    """Frontal iris ellipses in millimetres, including a small eyelid margin."""
    face = scene.get("face")
    info = (face.origin or {}) if face else {}
    for side, sign in (("L", 1), ("R", -1)):
        iris = scene.get("head.iris." + side)
        if iris is not None:
            box = iris.bounds[:, [0, 2]]
            yield box.mean(0), .5 * np.ptp(box, axis=0) + 2.
        elif info.get("version") == "sick":
            # The original eye is a material region of Face. When the editable
            # pupil key is present, track the displaced pupil vertices instead.
            frame = info.get("_designer_head")
            if frame:
                scale = frame["scale"] / .985
                center = np.asarray(frame["origin"])[[0, 2]] + np.array([sign * 35., -29.5]) * scale
            else:
                scale = info.get("scale", 1.)
                offset = np.asarray(info.get("offset_mm", [0., 0., 0.]))
                center = np.array([sign * 35., 1155.5]) * scale + offset[[0, 2]]
            keys = list(info.get("controls", {}).values())
            key = "Pupil_Small_" + side
            if key in keys and face.morphs is not None:
                mask = np.linalg.norm(face.morphs[keys.index(key)], axis=1) > .1 * scale
                if mask.any():
                    center = face.v[mask].mean(0)[[0, 2]]
            yield center, np.array([11.5, 11.]) * scale


def iris_contact(rings, center, scale, eyes):
    """First ring or longitudinal edge reaching either projected iris."""
    hit = np.zeros(len(rings), dtype=bool)
    pos = rings[:, :, [0, 2]] * scale + center[[0, 2]]
    lo, hi = pos.min((0, 1)), pos.max((0, 1))
    for eye, radius in eyes:
        if np.any(eye + radius < lo) or np.any(eye - radius > hi):
            continue
        p = (pos - eye) / radius
        for axis in (0, 1):
            edge = np.roll(p, 1, axis=axis) - p
            if axis == 0:
                edge[0] = 0.
            s = np.clip(-(p * edge).sum(2) / np.maximum(1.e-9, (edge * edge).sum(2)), 0., 1.)
            distance = ((p + s[:, :, None] * edge)**2).sum(2)
            hit |= ((distance < 1.) & (rings[:, :, 1] < -45.)).any(1)
    return int(np.argmax(hit)) if hit.any() else None
