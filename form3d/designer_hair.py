"""Absolute edits of rooted hair sheets and Form3D's self-contained bob portrait."""

from dataclasses import replace

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.sparse.csgraph import connected_components

from .designer_hair_frame import eye_regions as _eyes
from .geometry import loft
from .validation import require
from .surfaces import strip_faces


# A static shell and its UVs can be warped directly. HairLab guides and generated
# constraint surfaces have their own reconstruction rules and stay with their tools.
def _editable(scene, name):
    part = scene.get(name)
    return (part is not None and not part.locked and part.guide is None
            and (part.origin or {}).get("kind") in (None, "mesh", "base")
            and part.bounds[1, 2] > part.bounds[0, 2])


def controls(scene):
    front = _editable(scene, "hair.front")
    back = _editable(scene, "hair.back")
    sliders = []

    def add(key, section, label, low, high, default=100):
        sliders.append(dict(id="hair." + key, group="hair", section=section, label=label,
                            min=low, max=high, step=1, default=default, unit="%"))

    if front or back:
        add("volume", "轮廓", "蓬松度", 90, 145)
        add("width", "轮廓", "两侧宽度", 92, 128)
    if front:
        add("bangsLength", "刘海", "刘海长度", 80, 115)
        add("bangsSweep", "刘海", "向左 / 向右", -100, 100, 0)
    if back:
        add("backLength", "后发", "后发长度", 82, 130)
        add("tipCurl", "后发", "内扣 / 外翘", -100, 100, 0)
    return sliders


def _smooth(t, lo, hi):
    x = np.clip((t - lo) / (hi - lo), 0., 1.)
    return x * x * (3. - 2. * x)


def _stations(part):
    """Separate the short nape locks from those rooted on the crown."""
    count, island = connected_components(part.graph, directed=False)
    z = part.v[:, 2]
    roots = np.full(count, -np.inf)
    ends = np.full(count, np.inf)
    np.maximum.at(roots, island, z)
    np.minimum.at(ends, island, z)
    span = (roots - ends)[island]
    t = np.divide(roots[island] - z, span, out=np.zeros_like(z), where=span > 1.e-8)
    return t, span, island


def _tip_direction(xy, t, island):
    # Each narrow lock bends as a unit, including both faces and its side edges.
    # A continuous skirt around the nape spans many directions, so it follows
    # the local radial field instead of swinging the whole rear shell sideways.
    unit = xy / np.maximum(1.e-8, np.linalg.norm(xy, axis=1, keepdims=True))
    weight = _smooth(t, .7, .9)
    mean = np.stack([np.bincount(island, weight * axis) for axis in unit.T], axis=1)
    length = np.linalg.norm(mean, axis=1)
    narrow = length > .88 * np.bincount(island, weight)
    mean /= np.maximum(length[:, None], 1.e-8)
    return np.where(narrow[island, None], mean[island], unit)


def _clear_eyes(part, vertices, island, eyes):
    # Limit an entire lock at its first projected contact with an iris. Solving
    # a segment/ellipse intersection avoids per-vertex dents at the eyelids.
    start = part.v[:, [0, 2]]
    shift = vertices[:, [0, 2]] - start
    limit = np.ones(island.max() + 1)
    for center, radius in eyes:
        p = (start - center) / radius
        d = shift / radius
        toward = -(p * d).sum(axis=1)
        outside = np.maximum((p * p).sum(axis=1) - 1., 0.)
        disc = toward**2 - (d * d).sum(axis=1) * outside
        hits = (toward > 0.) & (disc >= 0.)
        first = outside[hits] / (toward[hits] + np.sqrt(disc[hits]))
        np.minimum.at(limit, island[hits], first)
    limited = limit[island] < 1.
    vertices[limited] = (part.v[limited] + (vertices[limited] - part.v[limited])
                         * limit[island[limited], None])


def _warp(part, center, volume, width, length, sweep, curl, eyes):
    t, span, island = _stations(part)
    # The free length grows linearly below the temples. Ease in over the first
    # 24% after the root band, so the end of the root never forms a hinge.
    travel = np.maximum(0., t - .22)
    u = np.minimum(travel / .24, 1.)
    free = (.24 * u**3 * (1. - .5 * u) + np.maximum(0., travel - .24)) / .66
    vertices = part.v.copy()
    vertices[:, 2] -= length * span * free
    xy = part.v[:, :2] - center
    # Side locks curve under the jaw. Shortening them must first bring those
    # tips out around the cheek, especially on the fitted Sick bob.
    temple = 0.
    if part.name == "hair.back":
        temple = 1. - _smooth(xy[:, 1] / max(1.e-8, span.max()), -.15, .03)
    # Finish the width and sweep before the long, narrow tip triangles. They
    # need a common tangent even on very coarse imported meshes.
    # A close haircut has less inward travel over the skull than at the ends.
    puff = (.32 if volume > 0 else .12 * (1. - temple)) * volume * _smooth(t, .12, .52)
    puff *= 1. - .45 * _smooth(t, .55, .81)
    if part.name == "hair.back" and length < 0.:
        puff += -.28 * length * _smooth(t, .26, .8)
        puff = np.maximum(puff, -.93 * length * temple * _smooth(t, .52, .85))
    elif part.name == "hair.back" and length > 0.:
        puff = np.maximum(puff, .15 * length * temple * _smooth(t, .22, .58))
    xy *= 1. + puff[:, None]
    xy[:, 0] *= 1. + width * _smooth(t, .24, .81) * (1. if width > 0. else .4 * (1. - temple))
    if sweep:
        # Follow the forehead in plan view; sliding horizontally cuts through it.
        theta = np.deg2rad(12.) * sweep * _smooth(t, .15, .81)
        c, s = np.cos(theta), np.sin(theta)
        x, y = xy.T
        xy = np.column_stack((x * c - y * s, x * s + y * c))
    if curl:
        # One tangent-continuous circular bend followed by a straight tip.
        u = np.clip((t - .61) / .20, 0., 1.)
        angle = np.deg2rad(15.) * curl * u
        if curl < 0:
            angle *= 1. - temple * (1. - _smooth(length, 0., .25))
        scale = span * (1. + length / .66)
        run, tip = scale * .20 * u, scale * np.maximum(t - .81, 0.)
        radial = .5 * run * angle * np.sinc(.5 * angle / np.pi)**2 + tip * np.sin(angle)
        vertices[:, 2] += run * (1. - np.sinc(angle / np.pi)) + tip * (1. - np.cos(angle))
        xy += radial[:, None] * _tip_direction(xy, t, island)
    # Assign only the mobile rows, preserving the original root coordinates exactly.
    mobile = t > .12
    vertices[mobile, :2] = xy[mobile] + center
    if part.name == "hair.front":
        _clear_eyes(part, vertices, island, eyes)
    return part.updated(vertices) if not np.array_equal(vertices, part.v) else part


def deform(scene, values):
    """Evaluate from the supplied rest scene; never feed a preview into the next edit."""
    result = dict(scene)
    delta = {}
    for row in controls(scene):
        value = values.get(row["id"], row["default"])
        require(type(value) in (int, float) and row["min"] <= value <= row["max"],
                f"{row['label']} 超出范围", "range", control=row["id"])
        delta[row["id"]] = (value - row["default"]) / 100.
    if not any(delta.values()):
        return result
    anchor = scene.get("scalp") or scene.get("head") or scene.get("face")
    for name, size, bend in (("hair.front", "hair.bangsLength", "hair.bangsSweep"),
                             ("hair.back", "hair.backLength", "hair.tipCurl")):
        if size not in delta:
            continue
        amounts = (delta["hair.volume"], delta["hair.width"], delta[size])
        if any(amounts) or delta[bend]:
            part = scene[name]
            center = (anchor or part).bounds[:, :2].mean(axis=0)
            result[name] = _warp(part, center, *amounts,
                                 sweep=delta[bend] if name == "hair.front" else 0.,
                                 curl=delta[bend] if name == "hair.back" else 0., eyes=_eyes(scene))
    return result


# Cross sections in mm, arranged from the inside turn of the bob to its crown.
# Each row is height, half width, front depth and back depth. Every lock and
# the underlying cap follow this same envelope, including at the side seams.
_PROFILE = PchipInterpolator(
    [-145, -120, -95, -60, -15, 24, 59, 84, 103, 115, 122, 124],
    [[76, 80, 82], [86, 87, 96], [95, 95, 107], [100, 101, 113],
     [101, 104, 115], [98, 102, 113], [91, 94, 104], [79, 79, 91],
     [61, 61, 70], [43, 42, 47], [20, 20, 22], [0, 0, 0]],
)


def _shell(theta, z, lift):
    w, front, back = np.moveaxis(_PROFILE(z), -1, 0)
    x, y = np.sin(theta), -np.cos(theta)
    return np.stack((x * (w + lift), y * (np.where(y < 0, front, back) + lift),
                     np.broadcast_to(z, x.shape)), axis=-1)


def _parting(points, theta, z):
    """Spread crown roots along a short part, easing back into the scalp."""
    crown = _smooth(z, 96., 124.)
    x, y, height = np.moveaxis(points, -1, 0)
    # Keep the local crown slope when moving the roots fore and aft. The
    # smooth transition leaves the free lengths and the forehead untouched.
    across = x * (1. - .17 * crown)
    along = y + crown * (3.5 - 14. * np.cos(theta))
    drop = (across**2 + along**2 - x**2 - y**2) / 225.
    return np.stack((across, along, height - drop), -1)


def _mesh(name, color, v, f):
    return dict(kind="mesh", id=name, color=color, vertices=v.tolist(), triangles=f.tolist())


def paint_portrait(part):
    """Opt-in vertex colours for a native head. These follow the expression mesh."""
    origin = part.origin or {}
    region = origin.get("region")
    shading = part.shading
    if origin.get("kind") == "head":
        row = origin["_anatomy"]
        x, y, z = (part.v - row["center_mm"]).T
        x = np.abs(x) / row.get("width_mm", 164)
        z = z / row.get("height_mm", 218)
        front = _smooth(-y / row.get("depth_mm", 178), .15, .34)

        def spot(cx, cz, rx, rz):
            return np.exp(-((x - cx) / rx)**2 - ((z - cz) / rz)**2) * front

        cheeks = spot(.265, -.202, .132, .062)
        warm = cheeks + .34 * spot(0., -.22, .052, .036) + .38 * spot(0., -.35, .10, .039)
        eyelid = spot(.225, -.044, .165, .054)
        tint = (1. - warm[:, None] * [.0, .27, .19] - eyelid[:, None] * [.09, .29, .20])
        # The head ends in a capped ring. Match the vertical neck normals there
        # and blend into the jaw, leaving all expression normals geometric.
        if "_portrait" in origin:
            # An undercut puts the chin and upper neck at similar heights.
            # Follow the actual rings to keep the jaw normals independent.
            ring = np.arange(len(z)) // origin["sides"]
            mix = 1. - _smooth(ring, 0., 2.)
            shadow = _smooth(ring, 0., 2.5) * (1. - _smooth(ring, 7., 9.5))
            tint *= 1. - shadow[:, None] * [.095, .18, .16]
        else:
            mix = 1. - _smooth(z, -.54, -.455)
        radial = part.v - row["center_mm"]
        radial[:, 1] -= row.get("depth_mm", 178) * .075
        radial[:, 2] = 0.
        radial /= np.maximum(np.linalg.norm(radial, axis=1, keepdims=True), 1.e-8)
        shading = np.zeros_like(part.v)
        near = mix > 0
        normals = (1. - mix[near, None]) * part.normals[near] + mix[near, None] * radial[near]
        shading[near] = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1.e-8)
    elif region == "iris":
        from .eye_detail import iris_color

        tones = ["#192139", "#193753", part.color, "#6ed9be", "#235b6a"]
        tinted = iris_color(part, tones)
        # Keep a coloured material in the flat inspection modes as well.
        art = tinted.art.copy()
        base = np.asarray([list(bytes.fromhex(t[1:])) for t in tones], dtype="u1").max(axis=0)
        art[:, 2:5] /= (base / 255.)**2.2
        return replace(tinted, color="#" + base.tobytes().hex(), art=art,
                       origin=dict(tinted.origin, _eye_detail={"tones": tones}))
    elif region == "sclera":
        y = np.repeat(np.linspace(0., 1., origin["rows"]), origin["columns"])
        tint = 1. - _smooth(y, .52, .96)[:, None] * [.29, .32, .17]
    else:
        return part
    art = np.ones((len(part.v), 6), dtype="f")
    art[:, :2] = 0.
    art[:, 2:5] = tint
    return replace(part, art=art, shading=shading, origin=dict(origin, _color_only=True))


def _scalp():
    theta = np.linspace(-np.pi, np.pi, 120, endpoint=False)[None, :]
    hairline = 61. - 91. * _smooth(np.abs(theta), .28, 1.42)
    z = hairline + (123.6 - hairline) * np.sin(np.linspace(0., .5 * np.pi, 28)[:, None])
    theta = np.broadcast_to(theta, z.shape)
    points = _shell(theta, z, -8. * (1. - _smooth(z, 103., 124.)))
    points[..., 2] -= 6. * _smooth(z, 84., 124.)
    v = points.reshape(-1, 3)
    grid = np.arange(len(v)).reshape(z.shape)
    pole = np.column_stack((grid[-1], np.roll(grid[-1], -1), np.full(grid.shape[1], len(v))))
    return _mesh("scalp", "#453a65", np.vstack((v, [0., 0., 118.])),
                 np.vstack((strip_faces(grid, True), pole)))


def _lining():
    """A continuous inner fall moves with the bob and covers the nape between locks."""
    a = np.linspace(0., 1., 109)[None, :]
    t = np.linspace(0., 1., 25)[:, None]
    theta = np.deg2rad(54. + 252. * a + 8. * (1. - _smooth(t, 0., .69)))
    hem = -104. + 3. * np.cos(17. * theta) + 6. * np.cos(theta)
    z = 123.6 + (hem - 123.6) * t
    points = _shell(theta, z, -6. * (1. - _smooth(z, 99., 124.)))
    points[..., 2] -= 3.4 * _smooth(z, 82., 124.)
    v = points.reshape(-1, 3)
    f = strip_faces(np.arange(len(v)).reshape(z.shape)[::-1], False)
    uv = np.stack(np.broadcast_arrays(a, 1. - t), axis=-1).reshape(-1, 2)
    tone = .12 + .055 * np.cos(theta * 14.)**2 + .1 * t**3
    return v, f, uv, np.column_stack((tone.ravel()[:, None] * [1., .9, 1.], np.ones(len(v))))


def _locks(name, cuts):
    """Make closed, cambered wedges on the shell, with a tapered cut and painted rim."""
    parts, faces, uv, rgba = [], [], [], []
    t = np.linspace(0., 1., 41)[:, None]
    phase = .5 * (1. - np.cos(np.pi * t))
    angle = np.linspace(0., np.pi * 2., 20, endpoint=False)[None, :]
    across, out = np.cos(angle), np.sin(angle)
    out = np.sign(out) * np.abs(out)**.72
    count = 0
    if name == "hair.back":
        v, f, coords, tint = _lining()
        parts.append(v)
        faces.append(f)
        uv.append(coords)
        rgba.append(tint)
        count += len(v)
    for index, (left, right, tip, height, taper, layer) in enumerate(cuts):
        mid = .5 * (left + right)
        z = 123.88 + (height - 123.88) * phase
        front = name == "hair.front"
        lean = (11. if front else 8.) * (1. - _smooth(phase, 0., .76))
        end = np.maximum(0., (phase - taper) / (1. - taper))
        # A broad fall flows into a biased, oblique cut instead of a symmetric
        # triangular spike. The tips of the finer overlying locks trail farther.
        terminal = (.095 if front else .065) if layer < 2. else .036
        breadth = terminal + (1. - terminal) * (1. - end**1.8)**(.76 if layer < 2. else 1.1)
        shift = (tip - mid) * (.44 * _smooth(phase, .35, 1.) + .56 * end**2)
        swirl = 17. * _smooth(z, 75., 124.)
        theta = np.deg2rad(mid + lean + swirl + shift + .535 * (right - left) * breadth * across)
        depth = (1. - .91 * _smooth(z, 96., 125.)) * (1. - .80 * end**2)
        lift = depth * ((2.3 if front else 2.8) * out + layer)
        if not front and layer > 2.:
            lift += 12. * _smooth(phase, .65, 1.)
        rings = _parting(_shell(theta, z, lift), theta, z)
        v, f = loft(rings)
        parts.append(v)
        faces.append(f + count)
        count += len(v)

        # Thin dark seams, a broken band of light and a cooler tint at the ends.
        ridge = np.maximum(0., out)
        gloss = np.exp(-((z - 51. - 4. * across - 3. * (index % 3)) / 8.5)**2)
        streak = np.exp(-((across - (.32 if index % 2 else -.60)) / .12)**2)
        tone = (.095 + .42 * ridge**.7 + .13 * phase + .42 * gloss * ridge) * (1. + .035 * layer)
        tone *= 1. - .22 * streak * _smooth(phase, .06, .7)
        rgb = tone[..., None] * np.stack((1. - .12 * phase, .87 + .04 * phase, np.ones_like(phase)), -1)
        tint = np.concatenate((rgb.clip(0., 1.), np.ones_like(rgb[..., :1])), axis=-1)
        rgba.append(np.vstack((tint.reshape(-1, 4), tint[0].mean(0), tint[-1].mean(0))))
        coords = np.stack(np.broadcast_arrays((across + 1.) / 2., 1. - t), axis=-1)
        uv.append(np.vstack((coords.reshape(-1, 2), [.5, 1.], [.5, 0.])))
    mesh = _mesh(name, "#9082bd", np.vstack(parts), np.vstack(faces))
    mesh["paint"] = dict(uv=np.vstack(uv).tolist(), rgba=np.vstack(rgba).tolist())
    return mesh


def _clasp(name, color, size, depth):
    # A bevelled diamond follows the sloping front of the standing collar.
    plane = np.array([[1., 0., 0.], [0., .6, .8], [0., -.8, .6]])
    corners = np.array([[1., 0.], [0., 1.4], [-1., 0.], [0., -1.4]])
    rings = []
    for factor, rise in ((.94, -2.), (1., 0.), (.75, 1.6)):
        xyz = np.column_stack((corners * size * factor, np.full(4, depth + rise)))
        rings.append(xyz @ plane + [0., -41., -167.])
    return _mesh(name, color, *loft(rings))


def native_sources():
    """A complete procedural portrait, independent of Blender and the model library."""
    skin = "#ffdfd1"
    head = dict(kind="head", id="head", center_mm=[0, 0, 0], color=skin, portrait_shape=True, portrait_tint=True,
                width_mm=164, height_mm=218, depth_mm=178, neck_mm=62,
                jaw=.68, nose_mm=4.5, lip_mm=1.7, sockets_mm=2.3,
                eyes=dict(distance_mm=68, width_mm=42, height_mm=21, iris_mm=22,
                          tilt_deg=6., eyelash_mm=3., iris="#299597", pupil="#19293d", brow="#624560",
                          gaze=[0, .075]),
                mouth=dict(width_mm=26, height_mm=1.6, smile_mm=2.1, color="#80374c"))
    # Angular boundaries, tip angle, cut height, start of taper and layer offset.
    bangs = [
        (-56, -40, -41, -70, .57, .0), (-44, -19, -42, -27, .57, 1.),
        (-27, -9, -32, 0, .49, -.8), (-17, 5, 5, -26, .47, 1.1),
        (0, 21, 8, -11, .51, -.9), (15, 42, 41, -20, .54, .4),
        (35, 55, 43, -62, .60, .6), (-35, -29, -44, -45, .53, 2.5),
        (-16, -10, -13, -9, .53, 2.2), (-10, -4, 7.5, -28, .49, 2.9),
        (19, 26, 37, -25, .49, 2.4), (46, 52, 41, -78, .69, 2.2),
    ]
    side = [
        (49, 61, 48, -106, .64, -.5), (59, 74, 62, -123, .67, 1.2),
        (73, 85, 80, -113, .87, -.9), (83, 103, 92, -128, .84, .8),
        (102, 115, 112, -119, .87, -.5), (114, 135, 127, -121, .86, 1.1),
        (134, 153, 149, -126, .84, .2), (152, 171, 165, -119, .87, -.6),
        (65, 72, 74, -91, .66, 2.8), (94, 101, 98, -103, .72, 2.5),
    ]
    bob = side + [(170, 190, 182, -127, .80, .9)] + [
        (-r, -l, -a, h, t, layer) for l, r, a, h, t, layer in side
    ]
    neck = dict(kind="profile", id="body", color=skin, sections=[
        [-171, 47, 47, 43, 12, 2], [-143, 32, 34, 36, 12, 2],
        [-117.72, 31, 28.48, 32.04, 13.35, 2.25], [-116, 31, 28.48, 32.04, 13.35, 2.25]], sides=96)
    top = dict(kind="profile", id="top", color="#30354f", sections=[
        [-228, 170, 90, 82, 9, 2.35], [-208, 163, 81, 74, 10, 2.3],
        [-185, 138, 64, 62, 11, 2.2], [-170, 66, 48, 50, 12, 2.1],
        [-163, 46, 42, 44, 12, 2], [-145, 36, 38, 39, 12, 2]])
    collar = dict(kind="profile", id="top.collar", color="#f4eee6", sections=[
        [-166, 57, 49, 51, 12, 2], [-157, 48, 45, 47, 12, 2],
        [-144, 38, 40, 41, 12, 2], [-137, 36, 38, 40, 12, 2]])
    piping = dict(kind="profile", id="top.piping", color="#d6a66d", sections=[
        [-166.8, 59, 50, 52, 12, 2], [-164.5, 57, 49.5, 51.5, 12, 2]])
    return [head, neck, top, collar, piping, _clasp("top.clasp", "#efbd79", 9., 0.),
            _clasp("top.gem", "#3d9796", 6., 2.), _scalp(),
            _locks("hair.back", bob), _locks("hair.front", bangs)]
