"""Construction and skin transfer shared by garment patterns and accessories."""

import numpy as np
import igl

from .geometry import Part, loft
from .validation import require
from .performance import skeleton
from .surfaces import strip_faces


def smooth(t, lo, hi):
    x = np.clip((t - lo) / (hi - lo), 0.0, 1.0)
    return x * x * (3.0 - 2.0 * x)


def phase(n):
    return np.arange(n) * (2 * np.pi / n)


def sheet(rows, closed=True):
    rows = np.asarray(rows)
    m, n, _ = rows.shape
    return rows.reshape(-1, 3), strip_faces(np.arange(m * n).reshape(m, n), closed)


def combine(*meshes):
    v, f = [], []
    count = 0
    for points, indices in meshes:
        v.append(points)
        f.append(indices + count)
        count += len(points)
    return np.vstack(v), np.vstack(f)


def ellipse(center, radius, sides=24):
    a = phase(sides)
    return np.asarray(center) + np.c_[np.sin(a) * radius[0], -np.cos(a) * radius[1], a * 0]


def oval(center, radius, segments=24, rings=12):
    z = np.linspace(-1.50, 1.50, rings)
    rows = [ellipse([0.0, 0.0, np.sin(t)], [np.cos(t)] * 2, segments) for t in z]
    v, f = loft(rows)
    return v * np.asarray(radius) + center, f


def tube(path, radius, sides=12):
    """Parallel-transport a round section along a curve, retaining consistent winding."""
    path = np.asarray(path)
    tangents = np.gradient(path, axis=0)
    tangents /= np.maximum(np.linalg.norm(tangents, axis=1, keepdims=True), 1.0e-9)
    axis = np.eye(3)[np.argmin(np.abs(tangents[0]))]
    rows, a = [], phase(sides)[:, None]
    for p, d, r in zip(path, tangents, np.broadcast_to(radius, len(path))):
        axis = axis - d * (d @ axis)
        axis /= max(1.0e-9, np.linalg.norm(axis))
        rows.append(p + r * (axis * np.cos(a) + np.cross(d, axis) * np.sin(a)))
    return loft(rows)


def _influences(joints, values):
    # Bound the working array by local influences, even on a large imported rig.
    keys, remap = np.unique(joints, return_inverse=True)
    totals = np.zeros((len(values), max(4, len(keys))))
    np.add.at(totals, (np.arange(len(values))[:, None], remap.reshape(joints.shape)), values)
    return keys, totals


def _rank(keys, totals):
    best = np.argsort(-totals, axis=1, kind="stable")[:, :4]
    sums = np.take_along_axis(totals, best, axis=1)
    return np.c_[keys[np.minimum(best, len(keys) - 1)], sums / sums.sum(axis=1, keepdims=True)]


def _blend(skin, indices, weights):
    """Accumulate matching joints before selecting and normalising four influences."""
    source = skin[indices]
    joints = source[:, :, :4].reshape(len(indices), -1).astype(int)
    values = (source[:, :, 4:] * weights[:, :, None]).reshape(len(indices), -1)
    return _rank(*_influences(joints, values))


def skirt_weights(parent, vertices, sides, open_seam=False):
    """Blend across both thighs at the centreline, retaining the fitted waist."""
    from scipy.ndimage import gaussian_filter1d

    skin = transfer(parent, vertices)
    if skin is None:
        return None
    keys, totals = _influences(skin[:, :4].astype(int), skin[:, 4:])
    rows = totals.reshape(-1, sides, totals.shape[1])
    blend = smooth(np.linspace(0.0, 1.0, len(rows)), 0.15, 0.51)[:, None, None]
    around = gaussian_filter1d(rows, sides / 21.0, axis=1, mode="nearest" if open_seam else "wrap")
    rows += (around - rows) * blend
    return _rank(keys, totals)


def transfer(parent, vertices):
    if parent.skin is None:
        return None
    _, hit, near = parent.tree.squared_distance(parent.v, parent.f, np.ascontiguousarray(vertices))
    tri = parent.f[hit.ravel()]
    weights = igl.barycentric_coordinates(near, *parent.v[tri].transpose(1, 0, 2))
    weights = np.clip(np.nan_to_num(weights), 0.0, 1.0)
    weights[weights.sum(1) < 1.0e-9] = [1.0, 0.0, 0.0]
    return _blend(parent.skin, tri, weights)


def cut(parent, field):
    """Clip the worn copy, inserting a single shared vertex on each crossing edge."""
    field = np.asarray(field)
    keep = field >= 0
    f = parent.f
    counts = keep[f].sum(1)
    inside = f[counts == 3]
    border = f[(counts == 1) | (counts == 2)]
    require(len(inside) and len(border), "版型与角色尺寸不匹配", "fit")
    points = list(parent.v)
    made, edges, result = {}, [], []
    for a, b, c in border:
        loop = []
        for i, j in ((a, b), (b, c), (c, a)):
            if keep[i]:
                loop.append(i)
            if keep[i] == keep[j]:
                continue
            key = min(i, j), max(i, j)
            if key not in made:
                t = field[i] / (field[i] - field[j])
                if t < 1.0e-7 or t > 1.0 - 1.0e-7:
                    made[key] = i if t < 0.5 else j
                else:
                    made[key] = len(points)
                    edges.append((i, j, t))
                    points.append(parent.v[i] * (1 - t) + parent.v[j] * t)
            loop.append(made[key])
        loop = list(dict.fromkeys(loop))
        for k in range(2, len(loop)):
            result.append([loop[0], loop[k - 1], loop[k]])
    ids, indices = np.unique(np.vstack((inside, result)), return_inverse=True)
    skin = parent.skin
    if skin is not None:
        if edges:
            e = np.asarray(edges)
            split = _blend(skin, e[:, :2].astype(int), np.c_[1 - e[:, 2], e[:, 2]])
            skin = np.vstack((skin, split))
        skin = skin[ids]
    normals = parent.normals
    if edges:
        e = np.asarray(edges)
        normals = np.vstack(
            (normals, normals[e[:, 0].astype(int)] * (1 - e[:, 2:]) + normals[e[:, 1].astype(int)] * e[:, 2:])
        )
    return np.asarray(points)[ids], indices.reshape(-1, 3), skin, normals[ids]


def ray_surface(parts, x, z, fallback, *, back=False):
    """Get the visible support at one garment or jewellery anchor."""
    sign = -1 if back else 1
    hits = []
    for part in parts:
        lo, hi = part.bounds
        if lo[0] <= x <= hi[0] and lo[2] <= z <= hi[2]:
            start = np.array([x, lo[1] - 1 if not back else hi[1] + 1, z])
            for hit in part.hits(start, np.array([0.0, float(sign), 0.0])):
                hits.append(hit["point_mm"][1])
    return (max if back else min)(hits, default=fallback)


class Outfit:
    def __init__(self, scene, choices, template):
        self.source, self.config = scene, choices
        self.parts = dict(scene)
        self.full = template == "full"
        self.with_body = self.full or template == "sick"
        self.head = scene.get("face") or scene.get("head") or scene["body"]
        rig = skeleton(scene)
        self.bones = {b["name"]: i for i, b in enumerate(rig)}
        self.waist, self.shoulder, self.hand, self.neck = 855.0, 1015.0, 464.0, 1069.0
        self.arm_start, self.knee, self.hip = 144.0, 415.0, 658.0
        if template == "sick":
            from .designer_shape import _anchors

            marks = _anchors(scene)
            if marks:
                self.shoulder = marks["shoulder"][2] - 3.0
                self.arm_start, self.hand = marks["shoulder"][0] + 59.0, marks["wrist"][0]
                self.knee, self.hip = marks["knee"][2], marks["hip"][2] - 38.0
                self.neck = marks["neck"][2] + 0.30 * (marks["head"][2] - marks["neck"][2])
                self.waist = scene["skirt"].bounds[1, 2] + 2.0
        if self.full:
            body = scene["body"]
            names = body.origin.get("_bones", {})
            for role in ("Head", "Hips", "Chest", "Neck"):
                if names.get(role.lower()) in self.bones:
                    self.bones[role] = self.bones[names[role.lower()]]

            def joint(key, fallback):
                index = self.bones.get(names.get(key))
                return rig[index]["head_mm"] if index is not None else fallback

            shoulder = joint("LeftUpperArm", [157.0, 0.0, 1232.0])
            self.shoulder = shoulder[2]
            self.arm_start = shoulder[0] + 47.0
            self.hand = joint("LeftHand", [629.0, 0.0, 1232.0])[0]
            self.neck = joint("head", [0.0, 0.0, 1352.0])[2] - 30.0
            self.knee = joint("LeftLowerLeg", [0.0, 0.0, 425.0])[2]
            self.hip = joint("LeftUpperLeg", [0.0, 0.0, 748.0])[2] + 2.0
            self.waist = 0.5 * (joint("spine", [0.0, 0.0, 893.0])[2] + joint("chest", [0.0, 0.0, 1090.0])[2])
        self.skirt_scale = (self.waist - self.knee) / 440.0
        self.layer = 0
        self.slot = None
        self.row = {}
        self.offset = 0.0

    def select(self, slot=None, row=None, offset=0.0):
        self.slot, self.row, self.offset = slot, row or {}, offset

    def support(self, slot):
        return [
            p
            for name, p in self.parts.items()
            if name == slot
            or name.startswith("wear." + slot)
            or (p.origin or {}).get("_wardrobe", {}).get("slot") == slot
        ]

    def add(
        self,
        name,
        color,
        mesh,
        parent=None,
        *,
        skin=None,
        bone=None,
        tint=None,
        metal=False,
        trim=False,
        anchors=None,
        finish=None,
    ):
        v, f = mesh
        v = np.asarray(v, dtype=float)
        if skin is None and bone in self.bones:
            skin = np.zeros((len(v), 8))
            skin[:, 0] = self.bones[bone]
            skin[:, 4] = 1.0
        if skin is None and parent is not None:
            skin = transfer(parent, v)
        art = None
        if tint is not None:
            art = np.ones((len(v), 6), dtype="f")
            art[:, :2] = 0.0
            art[:, 2:5] = np.clip(np.asarray(tint).reshape(-1, 1), 0.0, 1.0)
        region = "clothing" if self.layer < 5 else "accessory"
        meta = dict(
            kind="designer_wear",
            region=region,
            layer=self.layer,
            _color_only=True,
            _rough=0.32 if metal else 0.78,
            _metal=0.42 if metal else 0.0,
        )
        if self.slot:
            key = self.row.get("id")
            info = dict(slot=self.slot, id=key)
            if anchors:
                info.update(anchors=anchors)
            meta["_wardrobe"] = info
            trim = (
                trim or metal or name.endswith((".trim", ".edge", ".buttons", ".ruffle", ".motif", ".cuffs"))
            )
            if key:
                suffix = name.removeprefix("wear.").removeprefix(self.slot)
                name = "wear.layer." + key + suffix
            opacity = self.row.get("trimOpacity" if trim else "opacity", 100)
            if opacity < 100:
                meta.update(opacity=opacity * 0.01, alpha="BLEND")
            fabric = self.row.get("fabric", "plain")
            if not metal:
                meta["_rough"] = {"plain": 0.78, "velvet": 0.88, "tulle": 0.47, "satin": 0.32}[fabric]
                if fabric == "satin":
                    meta["_metal"] = 0.16
        if finish:
            meta["_metal"], meta["_rough"] = finish
        if parent is not None:
            meta["support"] = parent.name
        p = Part(name, v, f, color, origin=meta, skin=skin, art=art)
        self.parts[name] = p
        return p
