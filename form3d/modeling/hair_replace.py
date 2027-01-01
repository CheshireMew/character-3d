"""Try triangulated guides against the assembled model without changing vertex correspondence."""

from collections import Counter

import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d
from igl.copyleft.cgal import intersect_other, remesh_self_intersections

from ..validation import Problem, positive
from ..reconstruction_check import recover
from ..strand_cards import resample
from .triangulate import Reconstruction
from .hair_field import compatible, move
from .hair_tracks import spine
from .fabric_finish import inversions
from .hair_intersections import exact
from .deform import unit


def transport(p, spec, path):
    """Transport each ring with a rotation, keeping the root mounted and tips free."""
    if spec.get("rings"):
        rings = recover(p.v)
        n, cols = rings.shape[:2]
        old = (rings[:, 0] + rings[:, cols // 2]) * 0.5
        index = np.r_[np.repeat(np.arange(1, n - 1), cols), 0, n - 1]
    else:
        old = spine(p, spec)
        index = None
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(old, axis=0), axis=1))]
    s = s / s[-1]
    new = CubicSpline(np.linspace(0, 1, len(path)), path)(s)
    weight = np.clip(s / 0.22, 0, 1)
    new = (
        old
        + gaussian_filter1d(new - old, 1.35, axis=0)
        * ((3 - 2 * weight) * weight**2)[:, None]
    )
    a = unit(np.gradient(old, axis=0))
    b = unit(np.gradient(new, axis=0))
    b[0] = a[0]
    normal = np.cross(a, b)
    denom = np.maximum(1 + (a * b).sum(axis=1, keepdims=True), 1.0e-6)
    if index is None:
        # Blend adjacent sections on imported meshes without a regular ring layout.
        from scipy.spatial import cKDTree

        dist, index = cKDTree(old).query(p.v, k=3)
        w = 1 / (dist**2 + 1.0e-6)
        w /= w.sum(axis=1, keepdims=True)
        rel = p.v[:, None] - old[index]
    else:
        rel = p.v - old[index]
    cross = np.cross(normal[index], rel)
    shift = (
        new[index] - old[index] + cross + np.cross(normal[index], cross) / denom[index]
    )
    return (w[:, :, None] * shift).sum(1) if shift.ndim == 3 else shift


def contact(p, scene):
    if len(remesh_self_intersections(p.v, p.f, True, True)[2]):
        return "self"
    for k, q in sorted(scene.items(), key=lambda item: len(item[1].f)):
        if (
            k == p.name
            or (q.bounds[1] < p.bounds[0]).any()
            or (q.bounds[0] > p.bounds[1]).any()
        ):
            continue
        if len(
            intersect_other(p.v, p.f, q.v, q.f, detect_only=True, first_only=True)[0]
        ):
            return k
    return None


def rebuild(d, scene, reference, mapping, row):
    measured = d.evaluate(scene, mapping)
    needed = set(n for m in measured if not exact(m) for n in m["mapped"] if n)
    if not measured:
        needed = set(mapping.values())
    limit = positive(row.get("limit_mm", 12.0), "limit_mm")
    strain = positive(row.get("max_stretch", 0.34), "max_stretch")
    results = {}
    for name in sorted(needed):
        curves = {k: d.curves[k] for k, n in mapping.items() if n == name}
        spec = d.data["parts"][name]
        info = results[name] = {"views": len(curves)}
        try:
            estimator = Reconstruction(
                None, dict(cameras=d.cams, center_mm=d.center.tolist(), curves=curves)
            )
        except Problem as err:
            if err.code != "mapping":
                raise
            info.update(status="depth")
            continue
        target = estimator.path()
        p = scene[name]
        before = spine(p, spec)
        error = lambda line: float(np.mean(list(estimator.measure(line).values())))
        start = error(before)
        delta = transport(p, spec, resample(target, 81))
        raw = move(p, p.v + delta)
        obstacle = contact(raw, scene)
        info.update(
            unconstrained_contact=obstacle, before_px=start, target_px=error(target)
        )
        base = reference[name]
        i, j = base.graph.nonzero()
        length = np.linalg.norm(base.v[i] - base.v[j], axis=1)
        scale = min(1.0, limit / max(1.0e-6, np.linalg.norm(delta, axis=1).max()))
        reason = "no_gain"
        for factor in (1.0, 0.70, 0.48, 0.30, 0.16, 0.08):
            trial = move(p, p.v + delta * scale * factor)
            if np.linalg.norm(trial.v - base.v, axis=1).max() > limit + 1.0e-7:
                reason = "limit"
                continue
            if (
                abs(np.linalg.norm(trial.v[i] - trial.v[j], axis=1) - length)
                > strain * length + 1.0e-8
            ).any() or len(inversions(base, trial.v)):
                reason = "strain"
                continue
            err = error(spine(trial, spec))
            if err >= start - 1.0e-5:
                reason = "no_gain"
                continue
            conflict = contact(trial, scene)
            if conflict:
                info["blocker"] = conflict
                reason = "contact"
                continue
            proposed = {**scene, name: trial}
            checked = d.evaluate(proposed, mapping)
            if any(not compatible(a, b) for a, b in zip(measured, checked)):
                reason = "evidence"
                continue
            info.pop("blocker", None)
            info.update(after_px=err, fraction=float(scale * factor))
            measured, scene = checked, proposed
            reason = "accepted"
            break
        info["status"] = reason
    summary = dict(
        attempted=len(results),
        outcomes=dict(Counter(x["status"] for x in results.values())),
        full_contacts=sum(
            bool(x.get("unconstrained_contact")) for x in results.values()
        ),
    )
    if row.get("details"):
        summary["parts"] = results
    return scene, summary
