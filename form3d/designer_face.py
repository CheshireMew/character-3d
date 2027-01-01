"""Absolute character controls. Always evaluate against the same source scene."""

from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
import json
import re

import numpy as np

from .geometry import Part
from .validation import require
from . import designer_shape


# Each direction selects a different authored shape, never a negative weight.
# The last column limits the travel of that pair when several regions interact.
_FACE = (
    ("face.width", "轮廓", "脸宽", "Option_Contour_Narrow", "Option_Contour_Wide", .85),
    ("face.fullness", "轮廓", "脸颊饱满度", "Option_Contour_Small", "Option_Contour_Big", .65),
    ("face.jawWidth", "下颌", "下巴宽度", "Option_Jaw_Narrow", "Option_Jaw_Wide", .85),
    ("face.chinLength", "下颌", "下巴长度", "Option_Jaw_Short", "Option_Jaw_Long", .75),
    ("face.noseHeight", "鼻子", "鼻尖位置", "Option_Nose_Down", "Option_Nose_Up", .55),
    ("face.earPoint", "耳朵", "精灵耳", "", "Option_Ear_Elf", .88),
    ("eyes.size", "眼形", "眼睛大小", "Eye_Size_Small", "Eye_Size_Big", .55),
    ("eyes.width", "眼形", "眼睛宽度", "Eye_Size_Narrow", "Eye_Size_Wide", .5),
    ("eyes.spacing", "眼形", "眼距", "Eye_Position_Near", "Eye_Position_Far", .65),
    ("eyes.height", "眼形", "眼睛高低", "Eye_Position_Down", "Eye_Position_Up", .55),
    ("eyes.tilt", "眼形", "眼睛倾角", "Eye_Tare_*", "Eye_Turi_*", .6),
    ("eyes.outerLift", "眼形", "眼尾上扬", "Eyelid_Tail_Down_*", "Eyelid_Tail_Up_*", .6),
    ("eyes.innerLift", "眼形", "内眼角高低", "Eyelid_Head_Down_*", "Eyelid_Head_Up_*", .38),
    ("eyes.upperLid", "眼形", "上眼睑高低", "Eyelid_Down_*", "Eyelid_Up_*", .38),
    ("eyes.lowerLid", "眼形", "下眼睑高低", "EyeUnder_Down_*", "EyeUnder_Up_*", .34),
    ("eyes.lidArc", "眼形", "眼睑弧度", "Eyelid_Center_Down_*", "Eyelid_Center_Up_*", .30),
    ("eyes.irisSize", "虹膜", "虹膜大小", "Eye_Small_*", "Eye_Big_*", .275),
    ("eyes.irisAspect", "虹膜", "虹膜纵横比", "Eye_Horizontal_*", "Eye_Vertical_*", .19),
    ("eyes.irisSpacing", "虹膜", "虹膜间距", "Eye_Near_*", "Eye_Far_*", .25),
    ("eyes.pupilSize", "瞳孔", "瞳孔大小", "Pupil_Small_*", "Pupil_Big_*", .6),
    ("eyes.catPupil", "瞳孔", "竖瞳", "", "Pupil_Cat", .9),
    ("eyes.starPupil", "瞳孔", "星形瞳孔", "", "Pupil_Star", .95),
    ("eyes.heartPupil", "瞳孔", "心形瞳孔", "", "Pupil_Heart", .95),
    ("eyes.highlightSize", "高光", "主高光大小", "Highlight_A_Small", "Highlight_A_Big", .64),
    ("eyes.highlightHeight", "高光", "主高光高低", "Highlight_A_Down", "Highlight_A_Up", .27),
    ("eyes.highlightSpacing", "高光", "主高光间距", "Highlight_A_Near", "Highlight_A_Far", .24),
    ("eyes.innerHighlight", "高光", "内侧高光", "Highlight_B_Small", "Highlight_B_Big", .54),
    ("eyes.outerHighlight", "高光", "外侧高光", "Highlight_C_Small", "Highlight_C_Big", .54),
    ("eyes.lashLength", "眼睑与睫毛", "外眼线长度", "Eyelid_Tail_Short", "Eyelid_Tail_Long", .65),
    ("eyes.lashSweep", "眼睑与睫毛", "睫毛向外", "Eyelash_Main_In", "Eyelash_Main_Out", .68),
    ("eyes.lashExtension", "眼睑与睫毛", "睫毛长度", "",
     ("Eyelash_Main_A_Long", "Eyelash_Main_B_Long", "Eyelash_Main_C_Long", "Eyelash_Main_D_Long"), .58),
    ("eyes.lowerLash", "眼睑与睫毛", "下眼线粗细", "Eyelash_UnderLine_Thin", "Eyelash_UnderLine_Thick", .85),
    ("eyes.lidLine", "眼睑与睫毛", "双眼皮线粗细", "Eyelid_Double_Thin", "Eyelid_Double_Thick", .85),
    ("eyes.lidFold", "眼睑与睫毛", "眼皮褶线高低", "Eyelid_Lid_Down", "Eyelid_Lid_Up", .38),
    ("eyes.browHeight", "眉毛", "眉毛高低", "Brow_Down_*", "Brow_Up_*", .35),
    ("eyes.browHead", "眉毛", "眉头高低", "Brow_Head_Down_*", "Brow_Head_Up_*", .32),
    ("eyes.browTail", "眉毛", "眉尾高低", "Brow_Tail_Down_*", "Brow_Tail_Up_*", .35),
    ("eyes.browStraight", "眉毛", "一字眉", "", "Brow_Straight_*", .85),
    ("mouth.width", "嘴形", "嘴宽", "Mouth_Narrow_*", "Mouth_Wide_*", .35),
    ("mouth.height", "嘴形", "嘴巴高低", "Mouth_PositionDown", "Mouth_PositionUp", .48),
    ("mouth.depth", "嘴形", "嘴唇前突", "Mouth_PositionBack", "Mouth_PositionFront", .45),
    ("mouth.lipLine", "嘴形", "唇线粗细", "", "Mouth_Thick", .9),
    ("mouth.fangs", "牙齿", "虎牙长度", "", "Tooth_Yaeba(Tooth)", .95),
)

_BODY = (
    ("body.build", "体型", "整体围度", "All_Slim", "All_L", .4),
    ("body.waist", "体型", "腰围", "Spine_Slim", "Spine_L", .5),
    ("body.hips", "体型", "臀围", "", "Hips_02_L", .38),
    ("body.thigh", "腿部", "大腿围", "", "UpperLeg_L", .45),
    ("body.calf", "腿部", "小腿围", "LowerLeg_Slim", "LowerLeg_L", .48),
)


def _keys(pattern):
    if isinstance(pattern, tuple):
        return pattern
    if pattern.endswith("*"):
        return (pattern[:-1] + "L", pattern[:-1] + "R")
    return (pattern,) if pattern else ()


def sick_source():
    """Load the registered outfit and skeleton, keeping expression channels separate."""
    from .bases import PROFILES

    def mapping(table):
        return {key: key for row in table for pattern in row[3:5] for key in _keys(pattern)}

    body = mapping(_BODY)
    # The jacket has unrelated chest offsets on its thigh/hip keys. Only import
    # keys for the actual garment coverage. The catalog adds All_M by default.
    return dict(
        kind="base", version="sick",
        controls={"face": dict(PROFILES["bases"]["sick"]["controls"]["face"])},
        adjustments={
            "face": mapping(_FACE),
            "body": body,
            "top": {k: k for k in body if k.startswith(("All_", "Spine_"))},
            "skirt": {k: k for k in body if not k.startswith("LowerLeg_")},
            "socks": {k: k for k in body if not k.startswith("Spine_")},
        },
    )


def full_sources():
    """Place the native portrait on the articulated body's matching neck loop."""
    from .designer_hair import native_sources

    portrait = native_sources()
    center = [0., 0., 1470.]
    head = dict(portrait[0], center_mm=center, neck_mm=68, bind="body_head")
    sources = [dict(kind="body", id="body", color=head["color"], portrait_outfit=True), head]
    for layer in portrait[1:]:
        if layer["id"] in {"scalp", "hair.back", "hair.front"}:
            points = np.asarray(layer["vertices"]) + center
            sources.append(dict(layer, vertices=points.tolist(), bind="body_head"))
    return sources


def _peers(scene, owner, alias):
    """Follow clothes only across the same source and identical adjustment binding."""
    info = owner.origin
    if info.get("region") != "body" or not info.get("file"):
        return
    for p in scene.values():
        o = p.origin or {}
        if (o.get("kind") == "base" and o.get("region") == "clothing"
                and o.get("file") == info["file"] and alias in o.get("adjustments", ())
                and o["controls"][alias] == info["controls"][alias]):
            yield p


def _imported(p):
    o = p.origin
    aliases = {o["controls"][k]: k for k in o["adjustments"]}
    current = o.get("values", {})
    used = set()
    for key, section, label, low, high, gain in _FACE + _BODY:
        def resolve(pattern):
            raw = _keys(pattern)
            return tuple(aliases[n] for n in raw) if all(n in aliases for n in raw) else ()

        neg, pos = resolve(low), resolve(high)
        if not (neg or pos):
            continue
        a = {current.get(k, 0) for k in neg} or {0}
        b = {current.get(k, 0) for k in pos} or {0}
        # An asymmetric or previously mixed pair cannot be represented losslessly
        # by one slider. Expose its original independent inputs below instead.
        if len(a) > 1 or len(b) > 1 or (0 not in a and 0 not in b):
            continue
        value = b.pop() - a.pop()
        gain = max(gain, abs(value))
        used.update(neg + pos)
        yield key, section, label, neg, pos, gain, round(value * 100 / gain, 8)
    for index, alias in enumerate(o["adjustments"], 1):
        raw = o["controls"][alias]
        if alias in used or (raw == "All_M" and "All_L" in aliases and not current.get(alias)):
            continue
        group = {"body": "body", "eye": "eyes", "mouth": "mouth"}.get(o.get("region"), "face")
        words = re.findall("[A-Za-z0-9]+", alias)
        suffix = "".join(w[:1].upper() + w[1:] for w in words) or str(index)
        yield (group + ".custom" + suffix, "导入参数", "调形 · " + alias,
               (), (alias,), 1., round(current.get(alias, 0) * 100, 8))


def _native(scene, p):
    o = p.origin
    if o.get("kind") == "body" and "_body" in o and "_bones" in o:
        if not any("_rig" in (q.origin or {}) for q in scene.values()):
            return
        if any(q.locked and (q.origin or {}).get("_default_outfit") for q in scene.values()):
            return
        if any(s["part"] not in scene or scene[s["part"]].locked for s in o.get("_shared", ())):
            return
        yield "body.shoulders", "体型", "肩宽"
        yield "body.waist", "体型", "腰围"
        yield "body.hips", "体型", "胯宽"
        yield "body.armLength", "手臂", "手臂长度"
    if o.get("kind") != "head" or "_anatomy" not in o:
        return
    if any(q.locked and (q.origin or {}).get("parent") == p.name
           and q.origin.get("kind") in ("eye", "mouth") for q in scene.values()):
        return
    source = o["_anatomy"]
    yield "face.width", "轮廓", "脸宽"
    yield "face.jawWidth", "下颌", "下颌宽度"
    if "_portrait" in o:
        yield "face.chinLength", "下颌", "下巴长度"
    yield "face.chinDepth", "下颌", "下巴前突"
    yield "face.noseDepth", "鼻子", "鼻尖前突"
    if source.get("eyes") is not False:
        yield "eyes.size", "眼形", "眼睛大小"
        yield "eyes.width", "眼形", "眼睛宽度"
        yield "eyes.spacing", "眼形", "眼距"
        yield "eyes.tilt", "眼形", "眼睛倾角"
        yield "eyes.outerLift", "眼形", "眼尾上扬"
        yield "eyes.opening", "眼形", "眼睛开合"
        yield "eyes.irisSize", "虹膜", "虹膜大小"
        yield "eyes.pupilSize", "瞳孔", "瞳孔大小"
        yield "eyes.pupilAspect", "瞳孔", "瞳孔纵横比"
        yield "eyes.highlightSize", "高光", "高光大小"
        yield "eyes.highlightHeight", "高光", "高光高低"
        yield "eyes.highlightSpacing", "高光", "高光间距"
        yield "eyes.lashThickness", "眼睑与睫毛", "睫毛粗细"
        yield "eyes.lashSweep", "眼睑与睫毛", "睫毛外翘"
    if source.get("mouth") is not False:
        yield "mouth.width", "嘴形", "嘴宽"
        yield "mouth.gap", "嘴形", "唇间距"
        yield "mouth.curve", "嘴形", "嘴角上扬"
        yield "mouth.depth", "嘴形", "嘴唇前突"


def _plan(scene):
    ids = set()
    for p in scene.values():
        o = p.origin or {}
        if p.locked or not o:
            continue
        if o.get("kind") == "base":
            if not o.get("adjustments") or p.morphs is None or o.get("region") == "clothing":
                continue
            rows = _imported(p)
        else:
            rows = ((*r, (), (), 1., 0) for r in _native(scene, p))
        for key, section, label, neg, pos, gain, default in rows:
            if any(q.locked for alias in neg + pos for q in _peers(scene, p, alias)):
                continue
            name = key
            index = 1
            while name in ids:
                index += 1
                name = key + str(index)
            ids.add(name)
            spec = dict(id=name, group=key.split(".")[0], section=section,
                        label=label if index == 1 else f"{label} · {p.name}",
                        min=0 if pos and not neg else -100, max=0 if neg and not pos else 100,
                        step=1, default=default, unit="%")
            yield spec, p, key, neg, pos, gain


def controls(scene):
    direct = [row[0] for row in _plan(scene)]
    return direct + designer_shape.controls(scene, {c["id"] for c in direct})


def presets(scene):
    from .designer_shape_presets import library

    return library(controls(scene))


def _guard(old, new, limit=None):
    """Reject new folds on changed triangles, ignoring pre-existing zero-area slivers."""
    touched = np.any(old.v != new.v, axis=1)
    if limit is not None:
        require(np.linalg.norm(new.v - old.v, axis=1).max() <= limit,
                f"{old.name} 调整幅度过大", "limit", part=old.name)
    f = old.f[touched[old.f].any(axis=1)]
    if not len(f):
        return

    def normal(v):
        a, b, c = v[f].transpose(1, 0, 2)
        return np.cross(b - a, c - a)

    before, after = normal(old.v), normal(new.v)
    area = np.linalg.norm(before, axis=1)
    valid = area > np.ptp(old.v, axis=0).max() ** 2 * 1.e-8
    folded = valid & (((before * after).sum(axis=1) <= 0)
                      | (np.linalg.norm(after, axis=1) < area * .02))
    require(not folded.any(), f"{old.name} 局部挤压过大，请减小该区域的调整幅度",
            "fold", part=old.name, count=int(folded.sum()))


def _blink(p, delta):
    """Carry the skin's displacement onto the *closed* lids as well as the open lids."""
    from scipy.spatial import cKDTree

    frames = p.morphs
    tree = None
    scale = p.origin.get("scale", 1)
    for i, raw in enumerate(p.origin["controls"].values()):
        if raw not in ("vrc_blink", "eyeBlinkLeft", "eyeBlinkRight"):
            continue
        motion = p.morphs[i]
        distance = np.linalg.norm(motion, axis=1)
        moving = distance > .01 * scale
        if not np.any(delta[moving]):
            continue
        if tree is None:
            tree = cKDTree(p.v)
            frames = p.morphs.copy()
        # Nearby points coincide at closure even when their open positions are
        # far apart. Interpolating in the closed pose avoids a gap after resizing.
        dist, near = tree.query(p.v[moving] + motion[moving], k=min(12, len(p.v)))
        weights = 1. / (dist ** 2 + (.3 * scale) ** 2)
        local = np.einsum("ij,ijk->ik", weights, delta[near]) / weights.sum(1)[:, None]
        blend = np.clip(distance[moving, None] / (3 * scale), 0, 1)
        frames[i, moving] += (local - delta[moving]) * blend
    return frames


def _iris_details(p, delta, details):
    """Compose pupil and sparkle edits inside each resized iris.

    Simply adding the contractions of the eye, iris and pupil can turn the
    pupil inside out. Use the original eye key's support and carry the details
    through its measured local scale. Shape variants share one blend weight.
    """
    controls = {raw: i for i, raw in enumerate(p.origin["controls"].values())}
    detail = np.zeros_like(delta)
    pattern = np.zeros_like(delta)
    total = 0.
    for raw, vec, amount in details:
        if raw in ("Pupil_Cat", "Pupil_Heart", "Pupil_Star"):
            total += abs(amount)
            pattern += vec * amount
        else:
            detail += vec * amount
    pattern /= max(1., total)

    def extent(mask, diff):
        base = p.v[mask]
        span = np.ptp(base, axis=0)
        ratio = np.ptp(base + diff[mask], axis=0) / np.maximum(span, .001)
        return np.clip(ratio, .35, 1.65)

    for side in ("L", "R"):
        if "Eye_Big_" + side in controls:
            points = p.morphs[controls["Eye_Big_" + side]]
            mask = np.linalg.norm(points, axis=1) > 1.e-6
            if mask.any():
                adjust = extent(mask, delta)
                if "Pupil_Star" in controls:
                    pupil = mask & np.any(p.morphs[controls["Pupil_Star"]] != 0, axis=1)
                    if pupil.any():
                        # Include the centre vertex, which is stationary in a
                        # pure size key but moves with a star or heart outline.
                        # A decorative pupil needs room for its inner corners.
                        # Fade the minimum outline size in with its shape mix.
                        shrink = 1. - extent(pupil, detail).min()
                        limit = 1. - .78 * min(total, 1.)
                        if shrink > limit:
                            detail[pupil] *= limit / shrink
                        detail[pupil] = (detail[pupil] + pattern[pupil] * extent(pupil, detail)) * extent(pupil, delta)
                        pattern[pupil] = 0
                        mask[pupil] = False
                detail[mask] *= adjust
                pattern[mask] *= adjust
    return detail + pattern


def _fit(p, values):
    o = p.origin
    current = o.get("values", {})
    delta = np.zeros_like(p.v)
    sick = o.get("version") in ("sick", "sick-head") and o.get("region") == "face"
    details = []
    for i, (alias, raw) in enumerate(o["controls"].items()):
        if alias in values:
            amount = values[alias] - current.get(alias, 0)
            if not amount:
                continue
            if sick and raw.startswith(("Pupil_", "Highlight_")):
                details.append((raw, p.morphs[i], amount))
            else:
                delta += p.morphs[i] * amount
    frames = p.morphs
    if sick:
        if details:
            delta += _iris_details(p, delta, details)
        # Sick v1.1 parks four folded expression layers inside the skull. Keep
        # those at rest. Their original animation keys must remain available.
        x, y, z = ((p.v - o.get("offset_mm", 0)) / o.get("scale", 1)).T
        hidden = (abs(x) < 14) & (y > -17) & (y < 0) & (z > 1161) & (z < 1198)
        delta[hidden] = 0
        frames = _blink(p, delta)
    new = replace(p, v=p.v + delta, origin=dict(o, values={**current, **values}), morphs=frames)
    _guard(p, new)
    return new


def _portrait(part, chin=0., jaw=0.):
    """Turn the grid back under the chin before joining the neck.

    Each row below is one existing ring on the 164 x 178 x 218 mm native head,
    from the neck (0) to just below the eyes (19). The lower lip is ring 15.
    Keep the neck ring and lip seam fixed, including in a speaking pose.
    """
    o = part.origin
    row = o["_anatomy"]
    sides = o["sides"]
    require(o["steps"] == 5 and o["rings"]["jaw"][0] == 15 * sides,
            "头像下颌与原生截面不一致", "mapping")
    v = part.v.copy()
    rings = v[:20 * sides].reshape(20, sides, 3)
    # Half-width, front setback, elevation at front / side / back,
    # then the two smooth envelopes for chin length and jaw width.
    radial, depth, tip, side, nape, length, width = np.array([
        [ 0,     0,    0,     0,     0,   0,   0],
        [-.2,    5.2,  2.5,   2,     2.5, 0,   0],
        [-1,    11,    8,     6,     7.5, 0,   0],
        [-1.8,  15,   13,    10,    12.8, 0,   0],
        [-1.8,  16,   16,    13.5,  16.6, 0,   0],
        [-.6,   12,   15.25, 14.8,  18.8, .06, .10],
        [ 1.2,   5,   11.1,  15,    20.2, .23, .20],
        [ 2.6,  -1,    5.5,  14.35, 21,   .45, .35],
        [ 3.8,  -4,     .2,  13.25, 21,   .77, .48],
        [ 4.4,  -3.4, -2.75, 11.9,  20,   1,   .61],
        [ 4.7,  -1.2, -2,    10.6,  18.3, .90, .73],
        [ 4.35,  -.4, -1,     8.4,  16,   .64, .85],
        [ 3.6,   0,    -.4,   6.1,  13.5, .35, .94],
        [ 2.5,   0,    0,     4,    10.9, .17, 1],
        [ 1.25,  0,    0,     2,     8.3, .04, .97],
        [ 0,     0,    0,     0,     5.8, 0,   .86],
        [ 0,     0,    0,     0,     3.8, 0,   .67],
        [ 0,     0,    0,     0,     2.2, 0,   .45],
        [ 0,     0,    0,     0,     1,   0,   .25],
        [ 0,     0,    0,     0,      .3, 0,   .10],
    ]).T[:, :, None]
    angle = np.arange(sides) * (2 * np.pi / sides)
    x, forward = np.sin(angle), np.cos(angle)
    lateral = np.abs(x) ** 1.2
    # The central 13 columns contain the lip, teeth and tongue attachments.
    t = np.clip((np.abs(x) - np.sin(6 * 2 * np.pi / sides)) / .55, 0, 1)
    flare = 5.5 * jaw * width * t * t * (3 - 2 * t)
    center = np.where(forward >= 0, tip - 3.85 * chin * length, nape)
    rings[:, :, 0] += x * (radial + flare) * row.get("width_mm", 164) / 164
    rings[:, :, 1] += np.maximum(0, forward) ** 1.7 * depth * row.get("depth_mm", 178) / 178
    rings[:, :, 2] += (center * (1 - lateral) + side * lateral) * row.get("height_mm", 218) / 218
    return replace(part, v=v, origin=dict(o, _portrait=dict(chin=chin, jaw=jaw)))


def portrait_shape(part) -> Part:
    o = part.origin or {}
    return _portrait(part) if o.get("kind") == "head" and "_portrait" not in o else part


@lru_cache(maxsize=2)
def _head_basis(recipe):
    """Reuse the original triangulation while dragging, never the last preview."""
    from . import anatomy

    source, legacy, prior = json.loads(recipe)
    return tuple(anatomy.head(source, legacy=legacy, details=prior))


def _head(scene, p, amounts):
    from . import anatomy, eye_detail

    source = p.origin["_anatomy"]
    portrait = p.origin.get("_portrait")
    row = dict(source)
    w, h = row.get("width_mm", 164), row.get("height_mm", 218)
    def get(k):
        return amounts.get(k, 0)

    for key, field, base, span in (
        ("face.width", "width_mm", w, min(6., w * .035)),
        ("face.jawWidth", "jaw", .7, .11),
        ("face.chinDepth", "chin_mm", 1.5, 2.5),
        ("face.noseDepth", "nose_mm", 6, 4.),
        ("mouth.depth", "lip_mm", 2, 1.5),
    ):
        if key in amounts and not (portrait and key == "face.jawWidth"):
            row[field] = source.get(field, base) + span * get(key)
    prior = eye_detail.recipes(scene, p.name)
    details = dict(prior)
    if any(k.startswith("eyes.") for k in amounts):
        eye = row["eyes"] = dict(source.get("eyes", {}))
        size = 1 + .12 * get("eyes.size")
        old_h = eye.get("height_mm", h * .102)
        old_iris = eye.get("iris_mm", old_h * .84)
        eye.update(
            width_mm=eye.get("width_mm", w * .255) * size * (1 + .1 * get("eyes.width")),
            height_mm=old_h * size * (1 + .12 * get("eyes.opening")),
            distance_mm=eye.get("distance_mm", w * .41) * (1 + .07 * get("eyes.spacing")),
            tilt_deg=eye.get("tilt_deg", 5) + 9 * get("eyes.tilt"),
            iris_mm=old_iris * size * (1 + .11 * get("eyes.irisSize")),
            eyelash_mm=eye.get("eyelash_mm", 2.3) * (1 + .42 * get("eyes.lashThickness")),
        )
        for side, sign in (("L", 1), ("R", -1)):
            if "eyes.outerLift" in amounts:
                name = f"{p.name}.sclera.{side}"
                detail = details[name] = dict(prior.get(name, {}))
                detail["outer_lift_mm"] = detail.get("outer_lift_mm", 0) + old_h * .15 * get("eyes.outerLift")
            if "eyes.pupilSize" in amounts or "eyes.pupilAspect" in amounts or eye["iris_mm"] != old_iris:
                name = f"{p.name}.pupil.{side}"
                detail = details[name] = dict(prior.get(name, {}))
                scale = eye["iris_mm"] / old_iris * (1 + .3 * get("eyes.pupilSize"))
                detail["width_mm"] = detail.get("width_mm", old_iris * .46) * scale * (1 - .48 * get("eyes.pupilAspect"))
                detail["height_mm"] = detail.get("height_mm", old_iris * .46) * scale * (1 + .18 * get("eyes.pupilAspect"))
            if "eyes.lashSweep" in amounts:
                name = f"{p.name}.lashes.{side}"
                detail = details[name] = dict(prior.get(name, {}))
                base = np.asarray(detail.get("profile", [1.] * 7))
                detail["profile"] = (base * (1 + np.linspace(-.2, .6, len(base)) * get("eyes.lashSweep"))).tolist()
            if any(k.startswith("eyes.highlight") for k in amounts):
                name = f"{p.name}.glint.{side}"
                detail = details[name] = dict(prior.get(name, {}))
                radius = eye["iris_mm"] / 2
                for field in ("width_mm", "height_mm"):
                    detail[field] = detail.get(field, .34 * radius) * (1 + .38 * get("eyes.highlightSize"))
                dx, dz = detail.get("offset_mm", [-.31 * radius, .43 * radius])
                detail["offset_mm"] = [dx + sign * radius * .16 * get("eyes.highlightSpacing"),
                                       dz + radius * .105 * get("eyes.highlightHeight")]
    if any(k.startswith("mouth.") for k in amounts):
        oral = row["mouth"] = dict(source.get("mouth", {}))
        gap = .004 if "mouthLower" in p.origin["rings"] else .006
        oral.update(width_mm=oral.get("width_mm", w * .195) * (1 + .16 * get("mouth.width")),
                    height_mm=oral.get("height_mm", h * gap) * (1 + .6 * get("mouth.gap")),
                    smile_mm=oral.get("smile_mm", h * .011) + h * .014 * get("mouth.curve"))

    legacy = "mouthLower" not in p.origin["rings"] and source.get("mouth") is not False
    before = _head_basis(json.dumps([source, legacy, prior]))
    after = anatomy.head(row, legacy=legacy, details=details)
    for a, b in zip(before, after, strict=True):
        old = scene.get(a.name)
        require(old is not None and not old.locked and np.array_equal(old.f, b.f),
                f"{a.name} 已锁定或拓扑与来源不一致", "mapping", part=a.name)
        if portrait and a.name == p.name:
            a = _portrait(a, **portrait)
            b = _portrait(b, portrait["chin"] + get("face.chinLength"),
                          portrait["jaw"] + get("face.jawWidth"))
        if b.origin == a.origin and np.array_equal(a.v, b.v):
            continue
        # Preserve pre-existing sculpt deltas, skin, paint, texture and parent rig.
        new = replace(old, v=old.v + (b.v - a.v), origin={**old.origin, **b.origin})
        _guard(old, new)
        scene[old.name] = new


def _body(scene, p, amounts):
    from . import body

    spec = p.origin["_body"]
    values = {}
    for key, field, base, span in (
        ("body.shoulders", "shoulders_mm", 314, 26),
        ("body.waist", "waist_mm", 202, 30),
        ("body.hips", "hips_mm", 296, 24),
        ("body.armLength", "arm_mm", 472, 38),
    ):
        if key in amounts:
            values[field] = spec.get(field, base) + span * amounts[key]
    original = dict(scene)
    body.adjust(scene, dict(part=p.name, set=values, limit_mm=100 * spec.get("scale", 1)), _guard)
    # Width-only changes may regenerate identical hands and an unchanged rig.
    for name, old in original.items():
        new = scene[name]
        if new is not old and new.origin == old.origin and np.allclose(new.v, old.v, rtol=0, atol=1.e-10):
            scene[name] = old


def deform(scene, values) -> dict[str, Part]:
    """Evaluate absolute slider values without mutating the source or applying prior previews."""
    output = dict(scene)
    fits = defaultdict(dict)
    native = defaultdict(dict)
    existing = set()
    for spec, p, key, neg, pos, gain in _plan(scene):
        existing.add(spec["id"])
        value = values.get(spec["id"], spec["default"])
        require(type(value) in (int, float) and spec["min"] <= value <= spec["max"],
                f"{spec['label']} 超出范围", "limit", control=spec["id"])
        if value == spec["default"]:
            continue
        if not (neg or pos):
            native[p.name][key] = value / 100
            continue
        for keys, amount in ((neg, -value), (pos, value)):
            for k in keys:
                for target in (p, *_peers(scene, p, k)):
                    fits[target.name][k] = max(0., amount * gain / 100)
    for name, weights in fits.items():
        output[name] = _fit(scene[name], weights)
    for name, adjustments in native.items():
        p = output[name]
        (_head if p.origin["kind"] == "head" else _body)(output, p, adjustments)
    output = designer_shape.deform(scene, output, values, existing, _guard)
    if "body" in scene and output["body"].v is not scene["body"].v:
        clothes = {n for n, p in scene.items() if (p.origin or {}).get("_default_outfit")}
        if clothes:
            from .designer_wardrobe import default_outfit

            require(not any(scene[n].locked for n in clothes), "默认服饰已锁定，无法随体型更新", "locked")
            fitted = default_outfit(output)
            require(fitted.keys() == clothes, "默认服饰部件发生变化，请检查衣物来源", "mapping")
            output.update(fitted)
    # Standalone callers can request the final scale directly. The full recipe
    # defers this to after accessory creation so every part scales identically.
    return designer_shape.scale_scene(output, None, values.get("body.scale", 100))[0]
