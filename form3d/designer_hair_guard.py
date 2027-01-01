"""Geometric checks on *built* Designer meshes, including arbitrary fork topology."""

from types import SimpleNamespace

import numpy as np
from igl.copyleft.cgal import remesh_self_intersections

from .contacts import inside
from .designer_hair_frame import head_frame
from .validation import require
from .hair.dressing import fair
from .hair.geometry import arc, length, resample
from .hair_check import reversals
from .hair_overlap import exposed

ANGLES = (0, 45, 90, 135, 180)


def _track(p):
    if not p.origin.get("connected"):
        rings = p.v[:-2].reshape(-1, p.origin["sides"], 3)
        path = rings.mean(1)
        return path, np.r_[np.repeat(arc(path), rings.shape[1]), 0.0, 1.0]
    # A fork has a shared edge and two terminal poles. Its two UV axes remain
    # regular even when the number of columns or the lengths of the tips differ.
    t = p.art[:, 1].astype(float)
    t = (t - t.min()) / np.ptp(t)
    if p.origin.get("sheetTracks"):
        return p.v[p.origin["sheetTracks"][0]].mean(1), t
    levels = np.unique(t)
    path = np.array([p.v[t == u].mean(0) for u in levels])
    return path, t


def _flow(path):
    # A smooth C or S and a terminal hook are permitted. Multiple substantial
    # changes of curvature in the body of a lock are a different failure.
    line = resample(path, 41)
    span = length(np.diff(line, axis=0)).sum()
    line = fair(line, span * 0.035)
    views = {"front": [0, 2], "side": [1, 2]}
    found = {}
    for key, axes in views.items():
        if length(np.diff(line[:, axes], axis=0)).sum() < 0.4 * span:
            continue
        changes = reversals(line, axes, threshold=14.0)
        if len(changes) >= 3:
            found[key] = [round(i / 40, 3) for i in changes]
    return found


def _anchored(parts, roots, paths, scale):
    # An entire cluster of locks hovering in midair cannot anchor itself.
    # On the dome the exterior is intentionally above the scalp. Test the
    # actual underside at the pole (and the underside of each attached layer).
    points = np.array(
        [
            p.v[p.origin["sheetTracks"][0][0][1]]
            if p.origin.get("sheetTracks")
            else line[0]
            for p, line in zip(parts, paths)
        ]
    )
    joined = set()
    support = [set() for _ in parts]
    for parent, shape in enumerate(roots + parts):
        i = parent - len(roots)
        near = np.flatnonzero(
            (
                (points >= shape.bounds[0] - 2.0 * scale)
                & (points <= shape.bounds[1] + 2.0 * scale)
            ).all(1)
        )
        near = near[near != i]
        if not len(near):
            continue
        dist = shape.tree.squared_distance(shape.v, shape.f, points[near])[0]
        valid = dist <= (2.0 * scale) ** 2
        # A deeply seated root is valid inside a closed lock. Do not assume
        # the base cap is a closed volume: its lower hem is intentionally open.
        if i >= 0 and not valid.all():
            other = np.flatnonzero(~valid)
            valid[other[inside(shape, points[near[other]])[0]]] = True
        for j in near[valid]:
            if i < 0:
                joined.add(int(j))
            else:
                support[j].add(i)
    return joined, support


def _flat_ratio(part):
    """Median normal thickness / breadth through the body in the final mesh."""
    if part.origin.get("strand_kind") == "ahoge":
        return None
    if part.origin.get("sheetSections"):
        # Each section belongs to one terminal region on the shared surface.
        a, b, c, d = np.asarray(part.origin["sheetSections"]).T
        width, depth = part.v[b] - part.v[a], part.v[c] - part.v[d]
    elif part.origin.get("connected"):
        u, v = part.art[:, :2].T
        rings = []
        # The parent of a bifurcation has two lips for each UV column.
        # Use those pairs, never the distance between the two child tips.
        for s in np.unique(v):
            use = v == s
            r = part.v[use]
            if len(r) < 12:
                continue
            cols = u[use]
            ends = [r[cols == k] for k in (cols.min(), cols.max())]
            if not all(len(e) == 2 for e in ends):
                continue
            pairs = [r[cols == k] for k in np.unique(cols)]
            spans = [e[1] - e[0] for e in pairs if len(e) == 2]
            rings.append(
                (ends[1].mean(0) - ends[0].mean(0), max(spans, key=np.linalg.norm))
            )
        if not rings:
            return None
        width, depth = np.asarray(rings).transpose(1, 0, 2)
    else:
        n = part.origin["sides"]
        rings = part.v[:-2].reshape(-1, n, 3)
        width = rings[:, 0] - rings[:, n // 2]
        depth = rings[:, n // 4] - rings[:, 3 * n // 4]
    w = length(width)
    core = w >= 0.66 * w.max()
    return float(
        np.median(
            length(np.cross(width, depth))[core] / np.maximum(w[core] ** 2, 1.0e-9)
        )
    )


def _coverage(cap, v, f, center, scale):
    """Inspect the whole dome from outside, including the temples and nape.

    A hairline seam is intentional. Report broad connected patches of
    uncovered underhair, in physical units, regardless of accessories.
    """
    import igl
    from scipy.ndimage import binary_erosion, label

    height = np.arange(64.0, 123.0, 1.0)
    angle = np.deg2rad(np.arange(-180.0, 180.0, 1.0))
    z, a = np.meshgrid(height, angle, indexing="ij")
    axis = np.c_[np.sin(a.ravel()), -np.cos(a.ravel()), np.zeros(a.size)]
    eye = axis * 240.0
    eye[:, 2] = z.ravel()
    x, y = np.meshgrid(np.arange(-29.0, 30.0), np.arange(-29.0, 30.0))
    pole = np.c_[x.ravel(), y.ravel(), np.full(x.size, 240.0)]
    eye = np.vstack((eye, pole))
    axis = np.vstack((axis, np.tile([0.0, 0.0, 1.0], (x.size, 1))))

    def depth(vertices, faces):
        tree = igl.AABB()
        tree.init(vertices, faces)
        hit, d, _ = tree.intersect_ray_first(vertices, faces, eye, -axis)
        d = np.where(hit < 0, np.inf, d)
        return d[: z.size].reshape(z.shape), d[z.size :].reshape(x.shape)

    base, top = depth((cap.v - center) / scale, cap.f)
    surface, cover = depth(v, f)
    exposed = (base < 240.0) & (surface >= base - 0.025)
    # A large gap can run all the way around the cap. Localise the report
    # to the affected quadrant rather than returning an arbitrary bearing.
    patches = []
    pole_gaps, count = label(
        binary_erosion((top < 240.0) & (cover > top + 0.005), np.ones((3, 3), bool))
    )
    for i in range(1, count + 1):
        gap = pole_gaps == i
        if gap.sum() >= 4:
            patches.append(
                {
                    "zone": "crown",
                    "angle": 0,
                    "z": round(240.0 - float(np.min(top[gap])), 1),
                    "width": float(np.ptp(x[gap]) + 3),
                    "height": float(np.ptp(y[gap]) + 3),
                }
            )
    inside = binary_erosion(
        np.pad(exposed, ((0, 0), (1, 1)), mode="wrap"), np.ones((3, 3), bool)
    )[:, 1:-1]
    labels = np.zeros_like(inside, dtype=int)
    n = 0
    for center_angle in (0, 90, 180, 270):
        indices = (np.arange(-45, 45) + center_angle + 180) % 360
        ids, size = label(inside[:, indices])
        labels[:, indices] = np.where(ids > 0, ids + n, 0)
        n += size
    for i in range(1, n + 1):
        rows, cols = np.where(labels == i)
        if not len(rows):
            continue
        radius = 240.0 - base[rows, cols]
        widest = rows[np.argmax(np.bincount(rows)[rows])]
        line = cols[rows == widest]
        span = (
            (len(line) + 2) * np.pi / 180.0 * float(np.median(radius[rows == widest]))
        )
        if span < 3.0 or len(rows) * np.pi / 180.0 * float(np.mean(radius)) < 3.0:
            continue
        direction = np.angle(np.exp(1j * angle[line]).mean())
        patches.append(
            {
                "angle": round(float(np.rad2deg(direction)), 1),
                "z": round(float(height[widest]), 1),
                "width": round(span, 1),
                "height": int(np.ptp(rows) + 3),
            }
        )
    return sorted(patches, key=lambda x: -x["width"] * x["height"])


def inspect(scene, *, details=16):
    center, scale = head_frame(scene)
    scale = scale or 1.0
    parts = [
        p
        for n, p in sorted(scene.items())
        if n.startswith("hair.strand.")
        and (p.origin or {}).get("kind") == "designer_strand"
    ]
    out = {
        "locks": len(parts),
        "detached": [],
        "waves": [],
        "fine": [],
        "flat": [],
        "gaps": [],
        "coverageChecked": False,
        "crossings": [],
        "folds": [],
        "joinedPairs": 0,
        "hiddenPairs": 0,
        "exposedPairs": 0,
        "foldedLocks": 0,
        "passed": True,
    }
    if not parts:
        return out
    roots = [
        scene[k]
        for k in ("hair.foundation", "hair.front", "hair.back", "scalp", "head", "face")
        if k in scene
    ]
    names = [p.name.removeprefix("hair.strand.") for p in parts]
    automatic = any(p.origin.get("parametric") for p in parts)
    paths, stations = zip(*(_track(p) for p in parts))
    for k, p, path in zip(names, parts, paths):
        if p.origin.get("edgeFit"):
            out.setdefault("edgeFit", {})[k] = p.origin["edgeFit"]
        if p.origin.get("parametric"):
            ratio = _flat_ratio(p)
            if ratio is not None and ratio < 0.095:
                out["flat"].append({"id": k, "ratio": round(ratio, 3)})
        if p.origin.get("strand_kind") == "wisp" or p.origin.get("width", 99) < 7.0:
            out["fine"].append(k)
        routes = p.origin.get("sheetTracks")
        for i, route in enumerate(
            (p.v[r].mean(1) for r in routes) if routes else [path]
        ):
            bad = _flow(route)
            if bad:
                out["waves"].append(
                    dict(id=k, **({"tip": i + 1} if routes else {}), **bad)
                )
    joined, support = _anchored(parts, roots, paths, scale)
    v = (np.vstack([p.v for p in parts]) - center) / scale
    f = np.vstack(
        [p.f + i for p, i in zip(parts, np.cumsum([0] + [len(p.v) for p in parts]))]
    )
    owner = np.repeat(np.arange(len(parts)), [len(p.f) for p in parts])
    if automatic and "hair.foundation" in scene:
        out["coverageChecked"] = True
        out["gaps"] = _coverage(scene["hair.foundation"], v, f, center, scale)
    progress = np.concatenate(stations)[f].mean(1)
    # Includes edge-through-face crossings that vertex distance alone misses.
    pairs = remesh_self_intersections(v, f, True, False)[2]
    if len(pairs):
        # A common seated root may overlap locally; it grants no exemption to
        # a second crossing between the same two locks further down.
        own = owner[pairs]
        at = progress[pairs]
        for col in (0, 1):
            related = own[(at[:, col] <= 0.12) & (own[:, 0] != own[:, 1])]
            for a, b in np.unique(related, axis=0):
                support[(a, b)[col]].add((b, a)[col])
        # Legacy brushes can deliberately start on a single common cap.
        # Generated locks have individual seats, so check their roots too.
        separate = np.array([bool(p.origin.get("parametric")) for p in parts])
        merge = (at.max(1) <= 0.125) & (own[:, 0] != own[:, 1]) & ~separate[own].any(1)
        out["joinedPairs"] = len(np.unique(np.sort(own[merge], axis=1), axis=0))
        pairs = pairs[~merge]
        info = SimpleNamespace(
            overlap="internal",
            ordered=np.zeros((len(parts), len(parts)), bool),
            cameras={i: (a,) for i, a in enumerate(ANGLES)},
        )
        cap = scene.get("hair.foundation")
        # Only *actual* hair can occlude a contact. No screen-space face or
        # accessory exemptions, even for the rear 3/4 and top views.
        if cap is not None:
            f = np.vstack([f, cap.f + len(v)])
            v = np.vstack([v, (cap.v - center) / scale])
        visible = exposed(v, f, pairs, None, info, owners=owner)
        keys = np.sort(owner[pairs], axis=1)
        touched = {tuple(k) for k in keys}
        hits = {}
        for index in np.flatnonzero(visible):
            key = tuple(keys[index])
            if (
                key not in hits
                or progress[pairs[index]].max() > progress[hits[key]].max()
            ):
                hits[key] = pairs[index]
        out["hiddenPairs"] = len(touched - hits.keys())
        for (a, b), ij in sorted(hits.items()):
            if a == b:
                out["folds"].append(names[a])
                continue
            out["exposedPairs"] += 1
            if len(out["crossings"]) < details:
                if owner[ij[0]] != a:
                    ij = ij[::-1]
                out["crossings"].append(
                    {"a": names[a], "b": names[b], "at": progress[ij].round(3).tolist()}
                )
    while True:
        new = {i for i, parents in enumerate(support) if parents & joined} - joined
        if not new:
            break
        joined.update(new)
    out["detached"] = [n for i, n in enumerate(names) if i not in joined]
    out["foldedLocks"] = len(out["folds"])
    out["passed"] = not any(
        out[k] for k in ("detached", "waves", "folds", "exposedPairs")
    )
    if automatic and (out["hiddenPairs"] or out["flat"] or out["gaps"]):
        out["passed"] = False
    return out


def enforce(scene, *, strict=False):
    report = inspect(scene)
    if not any(
        (p.origin or {}).get("volumeHair")
        for name, p in scene.items()
        if name.startswith("hair.strand.")
    ):
        # Saved v1 recipes remain editable. Their audit still shows the
        # shortcomings and a v2 cut must pass every geometric check.
        report["passed"] = not any(
            report[k] for k in ("detached", "waves", "folds", "exposedPairs")
        )
    if strict and report["hiddenPairs"]:
        report["passed"] = False
    if not report["passed"]:
        what = []
        if report["gaps"]:
            g = report["gaps"][0]
            what.append(
                f"发根缺口，方向 {g['angle']}°，约 {g['width']} × {g['height']} mm"
            )
        if report["flat"]:
            what.append("截面过薄 " + "、".join(p["id"] for p in report["flat"][:3]))
        if report["detached"]:
            what.append("发根悬空 " + "、".join(report["detached"][:3]))
        if report["waves"]:
            what.append("反复弯折 " + "、".join(x["id"] for x in report["waves"][:3]))
        if report["folds"]:
            what.append("发面自交 " + "、".join(report["folds"][:3]))
        if report["exposedPairs"]:
            what.append(
                "发束穿插 "
                + "、".join(x["a"] + " / " + x["b"] for x in report["crossings"][:3])
            )
        if strict and report["hiddenPairs"]:
            what.append(f"内层相交 {report['hiddenPairs']} 对")
        require(False, "，".join(what), "hair_guard", hair=report)
    return report
