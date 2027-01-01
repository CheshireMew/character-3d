"""Repair open hair skins in place. Keep intact source triangles, ridges and tips.

The input is the exposed material of one HairSplit region, in head-local mm.
Use a cylindrical chart (width, meridian length, radius) to author the rim
of a missing panel without flattening an overhanging curl. All coordinates
in a repair recipe refer to the original chart, never to the previous fit.
Each patch starts at a boundary landmark, walks forward and backward
along the same loop and pairs its stations. The last three values in a
station give the displacement of the new cross-section at its centre.
When root_gaps is enabled, first join upstream openings in the exterior.
The underside uses the resulting continuous edge. Only downstream splits
have independent backs. The chart and station hints must be calibrated
for each distinct segmentation.

  python -m form3d.hair_blades CAPTURE --settings form3d/examples/nyxie-fusion04-skin.json --output JOB
  blender -b --factory-startup -P form3d/blender_blades.py -- study JOB Trio.blend
"""

import igl
import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d


def norm(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    return x / np.maximum(1e-12, norm(x)[..., None])


class Chart:
    def __init__(self, view=0, center=(0, -18, 0), scale=136):
        a = np.radians(view)
        self.frame = np.array([[np.cos(a), np.sin(a), 0.0], [0.0, 0.0, 1.0], [np.sin(a), -np.cos(a), 0.0]])
        self.center = np.asarray(center)
        self.scale = scale

    def project(self, v):
        x, h, r = ((v - self.center) @ self.frame.T).T
        return np.c_[x, self.scale * np.arctan2(h, r), np.hypot(h, r)]

    def world(self, points):
        x, t, r = points.T
        return np.c_[x, r * np.sin(t / self.scale), r * np.cos(t / self.scale)] @ self.frame + self.center


def main_patch(f):
    # Remove disconnected chips and resolve single-vertex connections
    # confined to a trimmed edge. Interior faces never enter the cleanup.
    for _ in range(24):
        count, label = igl.facet_components(f)
        if count > 1:
            f = f[label == np.argmax(np.bincount(label))]
        b = igl.boundary_facets(f)[0]
        bad = np.flatnonzero(np.bincount(b.ravel()) > 2)
        if not len(bad):
            return f
        f = f[~np.any(np.isin(f, bad), axis=1)]
    raise ValueError("Ambiguous rim after local trim")


def trim(q, f, cuts):
    keep = np.ones(len(f), bool)
    center = q[f].mean(1)
    for halfspaces in cuts:
        test = np.asarray(halfspaces, float)
        keep &= ~np.all(center @ test[:, :3].T < test[:, 3], axis=1)
    return main_patch(f[keep]) if cuts else f.copy()


def path_length(path):
    return np.r_[0.0, np.cumsum(norm(np.diff(path, axis=0)))]


def curve_samples(x, p, t):
    return np.stack([np.interp(t, x, col) for col in p.T], axis=-1)


def connect_parts(q, loop, reference, anchor_pairs, spacing=0.92, shape="soft"):
    """Join opposing arcs of the same hole. Optional vectors bend the new
    inner surface in chart coordinates. The two rails may meet at one end
    (a notch) or both ends (the last open panel).
    """
    from scipy.spatial import Delaunay

    pair = np.array([row[:2] for row in anchor_pairs], dtype=int)
    if pair[0, 0] != pair[0, 1]:
        raise ValueError("Start at one point of the rim")
    targets = reference[pair]
    if not np.isin(targets, loop).all():
        raise ValueError("A rim anchor was consumed by a previous patch. Check the root and inside rails.")
    start = np.flatnonzero(loop == targets[0, 0])[0]
    b = np.roll(loop, -start)
    lookup = {int(j): i for i, j in enumerate(b)}
    left = np.array([lookup[j] for j in targets[:, 0]])
    right = np.array([(-lookup[j]) % len(b) for j in targets[:, 1]])
    if np.any(np.diff(left) <= 0) or np.any(np.diff(right) <= 0) or left[-1] + right[-1] > len(b):
        raise ValueError("Rim anchors must be in order")
    A = b[: left[-1] + 1]
    B = b[-np.arange(right[-1] + 1)]
    lengths = [path_length(q[rail]) for rail in (A, B)]
    marks = [lengths[0][left], lengths[1][right]]
    stations = np.r_[0, np.cumsum(np.maximum(np.diff(marks[0]), np.diff(marks[1])))]
    ts = [np.interp(x, y, stations) for x, y in zip(lengths, marks)]
    total = stations[-1]
    weights = np.array([row[2:] if len(row) > 2 else [0, 0, 0] for row in anchor_pairs])
    bulge = PchipInterpolator(stations, weights)
    samples = np.linspace(0.0, total, max(5, int(np.ceil(total / spacing)) + 1))
    l, r = [curve_samples(t, q[rail], samples) for t, rail in zip(ts, (A, B))]
    span = norm(l - r)
    width = max(3.0, np.percentile(span, 72))
    # A small regular inset keeps the side bevel from depending on the noisy
    # density of the source edge. Neither rail is resampled in the output.
    pts = []
    param = []
    last = []
    closed = A[-1] == B[-1]
    for j in range(1, len(samples) - int(closed)):
        n = max(3, int(np.ceil(span[j] / spacing)))
        u = np.arange(1, n, dtype="d") / n
        weight = np.sin(np.pi * u)
        if shape == "lip":
            weight = weight**0.57
        elif shape == "wrap":
            weight = weight**0.84
        section = (1.0 - u[:, None]) * l[j] + u[:, None] * r[j] + weight[:, None] * bulge(samples[j])
        if j == len(samples) - 1:
            last = np.arange(len(pts), len(pts) + len(u)) + len(q)
        pts.extend(section)
        param.extend(np.c_[u * width, np.full(len(u), samples[j])])
    xy = np.vstack((np.c_[np.zeros(len(A)), ts[0]], np.c_[np.full(len(B), width), ts[1]], param))
    ids = np.r_[A, B, np.arange(len(pts)) + len(q)]
    face = ids[Delaunay(xy).simplices]
    face = face[(face[:, 0] != face[:, 1]) & (face[:, 0] != face[:, 2]) & (face[:, 1] != face[:, 2])]
    # Triangle winding on both old rails is opposite to the exposed surface.
    b = (
        np.r_[b[left[-1] : len(b) - right[-1] + 1], np.array(last, dtype=int)[::-1]]
        if not closed
        else np.empty(0, int)
    )
    return np.vstack((q, pts)), face.astype(np.int64), b


def fair_border(q, b, guides, sigma):
    # Limit edge repair to the original open contour. Fair it in arc length
    # before spanning the hole, so cut noise cannot propagate all the way across.
    curve = q[b]
    cyc = np.vstack((curve, curve[0]))
    d = path_length(cyc)
    times = np.linspace(0.0, d[-1], max(6, int(d[-1] / 0.18)), endpoint=False)
    filtered = gaussian_filter1d(
        curve_samples(d, cyc, times), sigma / (times[1] - times[0]), axis=0, mode="wrap"
    )
    q[b] = curve_samples(np.r_[times, d[-1]], np.vstack([filtered, filtered[0]]), d[:-1])
    for strokes in guides:
        pins = np.array([key[0] for key in strokes])
        path = np.arange(pins[0], pins[-1] + 1) % len(b)
        old = q[b[path]]
        rows = np.array([key[1:] if len(key) > 1 else q[b[key[0] % len(b)]] for key in strokes])
        knots = path_length(rows)
        t = path_length(old)
        dist = np.interp(t, t[pins - pins[0]], knots)
        q[b[path]] = CubicSpline(knots, rows, bc_type="natural")(dist)
    return q


def feather(v, f, original, rim, *, iterations=7, reach=2, step=0.5, weight=26.0, surface=9.0):
    """Damped harmonic fairing with original samples fixed outside the join."""
    from scipy.sparse import diags
    from scipy.sparse.linalg import spsolve

    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    degree = np.asarray(graph.sum(axis=1)).ravel()
    lap = diags(degree) - graph
    free = np.arange(len(v)) >= original
    alpha = np.full(len(v), surface, dtype=float)
    alpha[:original] = 0.0
    free[rim] = True
    alpha[rim] = weight
    for j in range(reach):
        add = (graph @ free.astype(float) > 0) & ~free
        alpha[add] = weight * (0.15 ** (j + 1))
        free |= add
    take = np.flatnonzero(free)
    matrix = lap[take, :][:, take].tocsc()
    lock = degree[take] / alpha[take]
    L = matrix + diags(lock)
    delta = spsolve(L.tocsc(), -(lap @ v)[take])
    w = v.copy()
    w[take] += delta
    a = graph[take].tocsr()
    a.data /= np.repeat(degree[take], np.diff(a.indptr))
    for _ in range(iterations):
        w[take] += (a @ w - w[take]) * step * np.clip(alpha[take, None] / 2.0, 0, 1)
    return w


def heal_spots(v, f):
    from igl.copyleft.cgal import remesh_self_intersections
    from scipy.sparse import diags
    from scipy.sparse.linalg import spsolve

    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    degree = np.asarray(graph.sum(axis=1)).ravel()
    lap = diags(degree) - graph
    for rings in (2, 4, 6, 8, 10, 12):
        hits = remesh_self_intersections(v, f, True, False)[2]
        if not len(hits):
            return v
        active = np.zeros(len(v), bool)
        active[f[hits].ravel()] = True
        for j in range(rings):
            active |= graph @ active.astype(float) > 0
        take = np.flatnonzero(active)
        sub = lap[take, :][:, take].tocsc()
        L = sub + diags(degree[take] * 0.0001)
        v[take] += spsolve(L.tocsc(), -(lap @ v)[take])
    if len(remesh_self_intersections(v, f, True, True)[2]):
        raise ValueError("Unresolved overlap at a repair joint")
    return v


def ease(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def straighten(v, f, chart, strokes):
    """Fair an interrupted silhouette, using the section extrema of the actual
    mesh. The influence fades to zero before reaching the adjacent ridge.
    A fence can restrict this pass to either branch of a divided tip.
    """
    if not strokes:
        return v
    e = igl.edges(f)
    v = heal_spots(v, f)
    p = chart.project(v)
    y = p[:, 1]
    e = np.where((y[e[:, 0]] < y[e[:, 1]])[:, None], e, e[:, ::-1])
    for spec in strokes:
        side, lo, hi, band, scale = spec["edge"]
        a = np.deg2rad(spec.get("angle", 0))
        direction = side * np.array([np.cos(a), 0.0, np.sin(a)])
        station = np.arange(lo, hi + 0.02, 0.14)
        lower = np.searchsorted(station, y[e[:, 0]], side="right")
        length = np.searchsorted(station, y[e[:, 1]], side="right") - lower
        ids = np.repeat(np.arange(len(e)), length)
        idx = np.arange(len(ids)) - np.repeat(np.cumsum(length) - length - lower, length)
        l, r = e[ids].T
        x = p @ direction
        val = x[l] + (station[idx] - y[l]) * (x[r] - x[l]) / (y[r] - y[l])
        use = np.ones(len(v), bool)
        if "fence" in spec:
            knots = np.array(spec["fence"])
            limit = CubicSpline(knots[:, 0], knots[:, 1], bc_type="natural")
            valid = val < limit(station[idx]) * side
            val = val[valid]
            idx = idx[valid]
            use = x < side * limit(np.clip(y, lo, hi))
        outer = np.full(len(station), -np.inf)
        np.maximum.at(outer, idx, val)
        valid = np.isfinite(outer)
        outer = np.interp(station, station[valid], outer[valid])
        smooth = gaussian_filter1d(outer, scale / 0.14, mode="nearest")
        if "path" in spec:
            controls = np.array(spec["path"])
            smooth = side * CubicSpline(controls[:, 0], controls[:, 1], bc_type="natural")(station)
        u = (y - lo) / (hi - lo)
        active = (u > 0) & (u < 1) & use
        depth = np.maximum(0.0, np.interp(y, station, outer) - x)
        delta = np.interp(y, station, gaussian_filter1d(smooth - outer, spec.get("soften", 0.81) / 0.14))
        fade = spec.get("fade", min(scale * 1.3, (hi - lo) * 0.25))
        shift = delta * ease((y - lo) / fade) * ease((hi - y) / fade)
        decay = band + np.maximum(-shift * 1.8, 0)
        influence = ease(1.0 - depth / decay)
        p[active] += direction * (shift[active] * influence[active])[:, None]
    moved = chart.world(p)
    moved[norm(v - moved) < 1e-8] = v[norm(v - moved) < 1e-8]
    return moved


def blend_join(v, f, chart, regions):
    """Even out the underside where it meets the closed ends. No filtering
    outside the ellipsoidal repair regions."""
    if not regions:
        return v
    p = chart.project(v)
    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    degree = np.asarray(graph.sum(axis=1)).ravel()
    graph.data /= np.repeat(np.maximum(degree, 1.0), np.diff(graph.indptr))
    for center, radii, n in regions:
        t = norm((p - center) / radii)
        indices = np.flatnonzero(t < 1)
        w = ease((1.0 - t[indices]) * 1.8) * 0.49
        sub = graph[indices]
        for _ in range(n):
            v[indices] += w[:, None] * (sub @ v - v[indices])
    return v


def root_bridges(
    q, base, rim, *, toward_root=(0, 1, 0), depth=5.0, spacing=0.55, crown=(0, 0, 0), camber=0.0
):
    """Bridge slots that open against the hair flow before building the back.

    The meridian of the unrolled skin increases towards the scalp by default.
    At an upstream slot, the two banks are disconnected on the root side
    of the crotch. A downstream fork is still joined there, even if the two
    openings overlap in height. Test the skin itself, not just the outline.
    """
    from scipy.signal import find_peaks
    from scipy.sparse.csgraph import connected_components

    direction = np.asarray(toward_root, dtype=float)
    if not norm(direction) or depth <= 0 or spacing <= 0:
        raise ValueError("Expected a root direction and positive distances")
    height = q @ unit(direction)
    y = height[rim]
    n = len(rim)
    maxima = find_peaks(np.tile(y, 3), prominence=depth)[0]
    peaks = maxima[(maxima >= n) & (maxima < 2 * n)] - n
    if len(peaks) < 2:
        return
    graph = igl.adjacency_matrix(base).tocsr()
    for start, stop in zip(peaks, np.roll(peaks, -1)):
        arc = np.arange(start, stop + 1 + n * (stop < start)) % n
        floor = np.argmin(y[arc])
        low = y[arc[floor]]
        rise = min(y[start], y[stop]) - low
        if rise < depth:
            continue
        above = height[: graph.shape[0]] > low + min(0.1 * rise, 2.0)
        labels = connected_components(graph[above, :][:, above], directed=False, return_labels=True)[1]
        left, right = np.cumsum(above)[rim[[start, stop]]] - 1
        if labels[left] == labels[right]:
            continue

        # Match normalized distance along the flow. This is independent of
        # triangle density and preserves both original banks as shared edges.
        rails = arc[floor:], arc[floor::-1]
        profiles = [(y[r] - low) / (y[r[-1]] - low) for r in rails]
        last = [0, 0]
        pairs = [[int(arc[floor])] * 2]
        for d in np.arange(2.0, rise - 1.0, 2.0):
            t = d / rise
            pick = [int(np.argmin(abs(p - t))) for p in profiles]
            if any(j <= k or j + 1 >= len(r) for j, k, r in zip(pick, last, rails)):
                continue
            a, b = (int(r[j]) for j, r in zip(pick, rails))
            bend = np.array([0.0, 0.0, camber * np.sin(np.pi * t)])
            bend += np.asarray(crown) * ease(1.0 - (rise - d) / 8.0)
            pairs.append([a, b, *bend])
            last = pick
        pairs.append([int(stop), int(start), *crown])
        yield {"anchor_pairs": pairs, "spacing": spacing}


def repair(v, f, settings):
    chart = Chart(**settings.get("chart", {}))
    q = chart.project(v)
    base = trim(q, f, settings.get("cuts", []))
    rings = sorted(igl.boundary_loop_all(base), key=len, reverse=True)
    loop = np.asarray(rings[0])
    roll = settings.get("start", None)
    if roll is not None:
        j = int(np.argmin(norm(q[loop] - roll)))
        loop = np.roll(loop, -j)
    if len(loop) != settings.get("count", len(loop)):
        raise ValueError("Recipe is for a different exposed edge")
    q = fair_border(q, loop, settings.get("guides", []), settings.get("sigma", 2.1))
    reference = loop.copy()
    pieces = [base]
    # The underside must meet the new continuous root, never seal each
    # bank independently. Downstream branches keep their individual backs.
    root_count = 0
    if "root_gaps" in settings:
        for patch in root_bridges(q, base, reference, **settings["root_gaps"]):
            q, add, loop = connect_parts(q, loop, reference, **patch)
            root_count += len(add)
            pieces.append(add)
    for patch in settings["patches"]:
        q, add, loop = connect_parts(q, loop, reference, **patch)
        pieces.append(add)
    if len(loop):
        raise ValueError("Open panel")
    for ring in rings[1:]:
        ring = np.array(ring)
        i = len(q)
        q = np.vstack([q, q[ring].mean(0)])
        pieces.append(np.c_[np.roll(ring, -1), ring, np.full(len(ring), i)])
    faces = np.vstack(pieces).astype(np.int64)
    pts = chart.world(q)
    pts[: len(v)] = v
    pts[reference] = chart.world(q[reference])
    pts = feather(pts, faces, len(v), np.hstack(rings), **settings.get("fair", {}))
    pts = blend_join(pts, faces, chart, settings.get("joins", []))
    pts = straighten(pts, faces, chart, settings.get("rails", []))
    pts = heal_spots(pts, faces)
    used, idx = np.unique(faces, return_inverse=True)
    origin = np.where(used < len(v), used, -1)
    return {
        "v": pts[used],
        "f": idx.reshape(-1, 3),
        "original": origin,
        "border": np.isin(used, np.hstack(rings)),
        "source_count": len(base),
        "root_count": root_count,
    }


def solve(capture, output, settings):
    """Write only the explicitly selected study panels. Never fit other IDs."""
    from pathlib import Path

    import cv2

    from .blade_projection import reproject, volume

    src = np.load(capture / "exterior.npz")
    uvs = np.load(capture / "source_uv.npz")
    origin = np.asarray(settings["origin_mm"], float)
    center = np.asarray(settings["center_mm"], float)
    numbers = settings["selection"]
    if set(map(str, numbers)) != set(settings["locks"]):
        raise ValueError("Missing or unused rim settings")
    data = {"source": src["source"], "origin": origin, "numbers": np.asarray(numbers, dtype="i")}
    images = {}
    for name, rel in settings.get("textures", {}).items():
        path = (Path(str(src["source"])).parent / rel).resolve()
        images[name] = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if images[name] is None:
            raise FileNotFoundError(path)
    for k in numbers:
        options = settings["locks"][str(k)]
        v = src[f"v{k}"].astype(float) - origin
        f = src[f"f{k}"].astype(np.int64)
        result = repair(v, f, options)
        pos, faces = result["v"], result["f"]
        if (
            not np.isfinite(pos).all()
            or volume(pos, faces) <= 0
            or len(igl.boundary_facets(faces)[0])
            or not igl.is_edge_manifold(faces)[0]
            or igl.facet_components(faces)[0] != 1
        ):
            raise ValueError(f"Open or invalid hair surface {k}")
        # Original face corners stay on their original UV islands. Nearest
        # surface projection is only needed for the new underside and edges.
        blade = {"v": pos, "quad": np.empty((0, 4), dtype="i"), "tri": faces}
        layers = uvs[f"u{k}"]
        attrs = reproject(v, f, blade, layers, images, center)
        count = result["source_count"]
        kept = result["original"][faces[:count]]
        source_rows = {tuple(face): j for j, face in enumerate(f)}
        row = np.array([source_rows[tuple(edge)] for edge in kept])
        for i, name in enumerate(("UVMap", "UV_Paint")):
            attrs[name][: 3 * count] = layers[row, i].reshape(-1, 2)
        original = result["original"]
        fixed = (original >= 0) & (norm(v[original] - pos) < 1e-8)
        attrs["fixed"] = fixed
        attrs["volume"] = volume(pos, faces)
        attrs["view"] = np.asarray(options["view"])
        attrs["color"] = np.asarray(options["color"])
        attrs["source_area"] = float(igl.doublearea(v, f[row]).sum() / igl.doublearea(v, f).sum())
        attrs["fixed_area"] = float(
            igl.doublearea(v, f[row[fixed[faces[:count]].all(1)]]).sum() / igl.doublearea(v, f).sum()
        )
        print(
            f"{k:03d} retained faces by area {attrs['source_area']:.1%}, unchanged {attrs['fixed_area']:.1%}, volume {attrs['volume']:.2f} mm3",
            flush=True,
        )
        for name, value in {**result, **attrs}.items():
            data[f"b{k}_{name}"] = value
    output.mkdir(exist_ok=True, parents=True)
    np.savez(output / "patches.npz", **data)
