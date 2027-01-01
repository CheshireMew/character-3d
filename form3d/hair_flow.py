"""Flow-oriented closures for the original exposed triangles of split hair.

  python -m form3d.hair_flow CAPTURE --settings form3d/examples/nyxie-fusion04-flow.json --study STUDY/patches.npz --output JOB
  blender -b HAIRSPLIT01.blend -P form3d/blender_blades.py -- flow JOB OUTPUT.blend

Work in the unrolled plane of each curl. Reduce the extrema of each open
rim in pairs. A notch splits the skin upstream, a fork splits it downstream.
A bridge on a notch becomes part of the outer skin. The underside of each
fork arm is capped separately before spanning the back of the main lock.
"""

from pathlib import Path
import numpy as np
import igl
from scipy.signal import find_peaks
from scipy.sparse.csgraph import connected_components
from scipy.ndimage import gaussian_filter1d
from .hair_blades import Fan, volume, norm, unit, ease
from .hair_skin import main_patch, fair_border, connect_parts, feather, path_length


class Flow:
    def __init__(self, v, options):
        self.fan = fan = Fan(v, options)
        self.length = fan.span_mm
        self.r = self.length / fan.span
        self.points = fan.coords[:, [1, 0, 2]].copy()
        if fan.circular:
            self.points[:, 2] = norm(self.points[:, 1:])
        self.points[:, 1] = -(fan.t - fan.lo) * self.r

    def world(self, q):
        x, y, z = q.T
        t = self.fan.lo - y / self.r
        v = np.c_[z * np.sin(t), x, z * np.cos(t)] if self.fan.circular else np.c_[t, x, z]
        return v @ self.fan.axes.T + self.fan.origin


def rail_pair(q, a, b, direction, spacing, final, thickness):
    # Match stations by flow distance, with arc length for oblique rims.
    # Equal arc length alone drags a long side spur across the panel.
    left, right = q[a], q[b]
    total = min(abs(left[-1, 1] - left[0, 1]), abs(right[-1, 1] - right[0, 1]))

    def measure(line):
        t = path_length(line)
        t /= max(t[-1], 1e-8)
        h = direction * (line[:, 1] - line[0, 1])
        h = np.maximum.accumulate(h)
        h /= max(h[-1], 1e-8)
        return 0.20 * t + 0.80 * h

    sa, sb = measure(left), measure(right)
    samples = np.linspace(0.0, 1.0, max(4, int(total / max(2.2, spacing * 2.8)) + 2))
    i, j = (np.minimum(np.searchsorted(s, samples), len(s) - 1) for s in (sa, sb))
    last = [0, 0]
    pairs = [[int(a[0]), int(b[0])]]
    for ia, ib in zip(i[1:-1], j[1:-1]):
        if ia <= last[0] or ib <= last[1] or ia >= len(a) - 1 or ib >= len(b) - 1:
            continue
        pairs.append([int(a[ia]), int(b[ib])])
        last = [ia, ib]
    pairs.append([int(a[-1]), int(b[-1])])
    p = q[np.array(pairs)]
    chord = p[:, 1] - p[:, 0]
    length = norm(chord[:, [0, 2]])
    normal = unit(np.c_[-direction * chord[:, 2], np.zeros(len(chord)), direction * chord[:, 0]])
    if direction == 1:
        depth = np.minimum(0.055 * length, 0.52)
    else:
        depth = np.minimum(0.168 * length, 4.2) * thickness
    bend = normal * depth[:, None]
    if not final:
        # Extend the root contour a little above the shorter shoulder.
        lift = min(6.0, length[-1] * 0.28, total * 0.25)
        h = abs(p[:, 0, 1] - p[-1, 0, 1])
        bend[:, 1] = lift * ease(1 - h / max(2, lift * 2.8))
    if len(bend) > 6:
        bend[1:-1] = gaussian_filter1d(bend, 0.95, axis=0, mode="nearest")[1:-1]
    return [row + list(xyz) for row, xyz in zip(pairs, bend)]


def extrema(h, depth):
    n = len(h)

    def peaks(y):
        i = find_peaks(np.tile(y, 3), prominence=depth)[0]
        return i[(i >= n) & (i < n * 2)] - n

    return peaks(h), peaks(-h)


def candidate(q, rim, base, depth):
    h = q[rim, 1]
    upper, lower = extrema(h, depth)
    if min(len(upper), len(lower)) < 2:
        return
    n = len(rim)
    labels = np.sort(np.r_[upper, lower])
    # Cancel the shortest monotone arc first, using a saddle incident to
    # that arc. The opposite side of an arm may already wrap behind it.
    pairs = []
    for j, i in enumerate(labels):
        prev = labels[j - 1]
        nxt = labels[(j + 1) % len(labels)]
        d = 1 if h[prev] > h[i] else -1
        if (d > 0 and i == np.argmin(h)) or (d < 0 and i == np.argmax(h)):
            continue
        rise = min((h[prev] - h[i]) * d, (h[nxt] - h[i]) * d)
        if rise < depth * 0.8:
            continue
        pairs.append((rise, int(i), int(d), int(prev), int(nxt)))
    pairs.sort()
    if not pairs:
        return
    graph = igl.adjacency_matrix(base).tocsr()
    best = None
    for rise, i, d, prev, nxt in pairs:
        if best and rise > pairs[0][0] * 1.45:
            break

        def side(j, sign):
            ids = (i + sign * np.arange(((j - i) * sign) % n + 1)) % n
            y = d * (h[ids] - h[i])
            if y[-1] > rise + depth * 0.7:
                if d > 0:
                    h2 = rise + min(0.89 * (y[-1] - rise), rise * 0.93, 42.0)
                else:
                    h2 = rise + min(0.36 * (y[-1] - rise), rise * 0.23, 8.0)
                cut = np.argmin(abs(y - h2))
                ids = ids[: max(2, cut + 1)]
            return rim[ids]

        a, b = side(nxt, 1), side(prev, -1)
        above = (q[: graph.shape[0], 1] - h[i]) * d > min(1.75, 0.09 * rise)
        e = rim[[prev, nxt]]
        split = False
        if np.all(e < len(above)) and np.all(above[e]):
            cc = connected_components(graph[above, :][:, above], directed=False)[1]
            c = cc[np.cumsum(above)[e] - 1]
            split = c[0] != c[1]
        dist = norm(q[a[-1]] - q[b[-1]])
        cost = (rise + 0.38 * dist) * (1 if split else 1.56)
        if best is None or cost < best[0]:
            best = (cost, a, b, d)
    if best:
        return best[1:]


def cover(q, rings, base, cfg):
    pieces = [base]
    kind = [np.zeros(len(base), np.uint8)]
    depth = cfg.get("depth", 3.6)
    spacing = cfg.get("spacing", 1.02)
    thickness = cfg.get("thickness", 1.0)
    for indices in rings:
        loop = np.asarray(indices)
        if len(loop) < 13 or np.max(np.ptp(q[loop], axis=0)) < 2.3:
            add = np.c_[np.roll(loop, -1), loop, np.full(len(loop), len(q))]
            q = np.vstack((q, q[loop].mean(0)))
            pieces.append(add)
            kind.append(np.full(len(add), 3, np.uint8))
            continue
        for step in range(30):
            case = candidate(q, loop, np.vstack(pieces), depth) if step < 18 else None
            if case is None:
                h = q[loop, 1]
                # Short secondary holes can run across the flow.
                if np.ptp(h) < 0.28 * max(np.ptp(q[loop], axis=0)):
                    h = q[loop] @ np.linalg.svd(q[loop] - q[loop].mean(0), full_matrices=False)[2][0]
                i, j = np.argmax(h), np.argmin(h)
                a, b = [loop[(i + s * np.arange(((j - i) * s) % len(loop) + 1)) % len(loop)] for s in (1, -1)]
                d = -1
            else:
                a, b, d = case
            pairs = rail_pair(q, a, b, d, spacing, case is None, thickness)
            q, add, loop = connect_parts(
                q,
                loop,
                np.arange(len(q)),
                pairs,
                spacing=spacing if d < 0 else 0.78 * spacing,
                shape="lip" if d < 0 else "soft",
            )
            pieces.append(add)
            kind.append(np.full(len(add), 1 if d > 0 else 2, np.uint8))
            if not len(loop):
                break
        if len(loop):
            raise ValueError("Unfinished rim")
    return q, np.vstack(pieces).astype(np.int64), np.concatenate(kind)


def shape(v, f, options):
    cfg = dict(options)
    flow = Flow(v, cfg)
    q = flow.points
    base = main_patch(f)
    rings = sorted(igl.boundary_loop_all(base), key=len, reverse=True)
    if not len(rings):
        return v, base, np.zeros(len(base), np.uint8), np.array([], int)
    rim = np.hstack(rings)
    cfg.setdefault("spacing", np.clip(0.58 + 0.002 * flow.length, 0.69, 1.22))
    cfg.setdefault("depth", np.clip(0.023 * flow.length, 1.8, 4.2))
    for ring in rings:
        if len(ring) > 9:
            sigma = cfg.get("sigma", np.clip(0.010 * flow.length, 1.05, 2.25))
            q = fair_border(q, np.asarray(ring), [], min(sigma, 0.072 * path_length(q[ring])[-1]))
    q, faces, kind = cover(q, rings, base, cfg)
    w = flow.world(q)
    orig = np.ones(len(v), bool)
    orig[rim] = False
    w[: len(v)][orig] = v[orig]
    w = feather(w, faces, len(v), rim, iterations=15, weight=10, surface=13, reach=2)
    return contour(w, faces, flow, rim, len(v), cfg), faces, kind, rim


def contour(w, faces, flow, rim, original, cfg):
    """Fair the exposed rail in flow space. The displacement is constant
    through the thickness and vanishes before reaching the next ridge."""
    fan = flow.fan
    q = (w - fan.origin) @ fan.axes
    if fan.circular:
        t = np.arctan2(q[:, 0], q[:, 2])
        q[:, 2] = norm(q[:, [0, 2]])
    else:
        t = q[:, 0].copy()
    q = q[:, [1, 0, 2]]
    y = q[:, 1] = (t - fan.lo) * flow.r
    # The width axis follows the view from outside the head, including
    # when a curl changes direction. Don't move a free end of a split.
    center = w[:original].mean(0) - [0.0, -12.0, -22.0]
    across = unit(np.cross([0, 0, 1.0], center))
    length = flow.length
    rate = 0.26
    xx = np.arange(0, length + rate, rate)
    ss = fan.lo + xx / flow.r
    vec = fan.axes.T @ across
    width = np.full(len(xx), vec[1])
    radial = vec[0] * np.sin(ss) + vec[2] * np.cos(ss) if fan.circular else np.full(len(xx), vec[2])
    if np.hypot(width, radial).min() < 0.25:
        width[:] = 1.0
        radial[:] = 0.0
    axis = unit(np.stack([width, radial], axis=1))
    edge = igl.edges(faces)
    i, j = edge.T
    i, j = np.where(y[i] < y[j], i, j), np.where(y[i] < y[j], j, i)
    lo = np.searchsorted(xx, y[i], side="right")
    size = np.searchsorted(xx, y[j], side="right") - lo
    rep = np.repeat(np.arange(len(edge)), size)
    ids = np.arange(len(rep)) - np.repeat(np.cumsum(size) - size - lo, size)
    a, b = i[rep], j[rep]
    delta = (xx[ids] - y[a]) / (y[b] - y[a])
    xz = q[:, [0, 2]]
    coord = xz[a] + delta[:, None] * (xz[b] - xz[a])
    # Smooth the actual cut rim and only the neighbouring contour.
    g = igl.adjacency_matrix(faces).astype(float).tocsr()
    band = np.zeros(len(w))
    band[rim] = 1.0
    band[original:] = 1.0
    for weight in (0.9, 0.67, 0.32, 0.1):
        band = np.maximum(band, weight * (g @ band > 0))
    band *= ease(y / max(1.8, 0.026 * length)) * ease((length - y) / max(3, 0.05 * length))
    for turn in [False, True]:
        d = axis if not turn else np.c_[-axis[:, 1], axis[:, 0]]
        vx = unit(np.stack([np.interp(y, xx, c) for c in d.T], 1))
        x = (vx * xz).sum(1)
        val = (d[ids] * coord).sum(1)
        total = np.zeros(len(w))
        cap = cfg.get("rail", 1.0) * (0.4 if turn else 1.0)
        window = np.clip(length * 0.053, 2.2, 9.5)
        for sign in (1, -1):
            ext = np.full(len(xx), -np.inf)
            np.maximum.at(ext, ids, sign * val)
            mask = np.isfinite(ext)
            if not mask.any():
                continue
            ext = np.interp(xx, xx[mask], ext[mask])
            curve = gaussian_filter1d(ext, window / rate, mode="nearest")
            change = gaussian_filter1d(curve - ext, 0.65 / rate)
            move = cap * np.interp(y, xx, np.clip(change, -4.0, 5.5))
            distance = np.maximum(0, np.interp(y, xx, ext) - sign * x)
            spread = np.clip(0.017 * length, 1.6, 3.25) + 2.1 * abs(move)
            total += sign * move * ease(1 - distance / spread)
        xz += vx * (band * total)[:, None]
    q[:, [0, 2]] = xz
    q[:, 1] = -y
    out = flow.world(q)
    out[band == 0] = w[band == 0]
    return out


def relax_contacts(v, f, steps=(1, 2, 3), seam=None):
    from scipy.sparse import diags
    from scipy.sparse.linalg import spsolve
    from igl.copyleft.cgal import remesh_self_intersections

    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    degree = np.asarray(graph.sum(axis=1)).ravel()
    lap = diags(degree) - graph
    for rings in (*steps, 0):
        hits = remesh_self_intersections(v, f, True, False)[2]
        if not rings:
            return v, len(hits)
        if not len(hits) and seam is None:
            return v, 0
        active = np.zeros(len(v), bool)
        active[f[hits].ravel()] = True
        if seam is not None:
            active |= seam
            seam = None
        for _ in range(rings):
            active |= graph @ active.astype(float) > 0
        take = np.flatnonzero(active)
        sub = lap[take, :][:, take].tocsc()
        L = sub + diags(degree[take] * 0.0003)
        v[take] += spsolve(L.tocsc(), -(lap @ v)[take])
    return v, 0


def compact(v, f, kind):
    count, lab = igl.facet_components(f)
    if count != 1:
        valid = lab == np.argmax(np.bincount(lab, weights=igl.doublearea(v, f)))
        f, kind = f[valid], kind[valid]
    ids, new = np.unique(f, return_inverse=True)
    return v[ids], new.reshape(-1, 3), kind


def clean(v, f, kind):
    from igl.copyleft.cgal import mesh_boolean
    from scipy.spatial import cKDTree

    v, f, kind = compact(v, f, kind)
    v, hits = relax_contacts(v, f)
    for _ in range(3):
        if not hits:
            break
        tree = cKDTree(v)
        v, f, j = mesh_boolean(v, f, np.empty((0, 3), "d"), np.empty((0, 3), "int64"), "union")
        v, f, kind = compact(v, f, kind[j])
        if not igl.is_vertex_manifold(f).all() or not igl.is_edge_manifold(f)[0]:
            v, f, _ = igl.split_nonmanifold(v, f)
            v, f, kind = compact(v, f, kind)
        seam = tree.query(v)[0] > 1e-7
        v, hits = relax_contacts(v, f, (1, 2, 3, 4), seam)
    if hits:
        raise ValueError(f"{hits} remaining contacts")
    if (
        not np.isfinite(v).all()
        or volume(v, f) <= 0
        or not igl.is_edge_manifold(f)[0]
        or len(igl.boundary_facets(f)[0])
        or not igl.is_vertex_manifold(f).all()
        or igl.facet_components(f)[0] != 1
    ):
        raise ValueError("Invalid hair closure")
    return v, f, kind


def loft(flow, guides):
    """Sweep a thin curved web along two buried rails of a multi-rim gap.
    Each row = distance from the root, two (lateral, radial) points, full
    thickness, camber. It overlaps both banks for a single solid union.
    """
    from scipy.interpolate import PchipInterpolator

    p = np.asarray(guides, float)
    s = np.linspace(p[0, 0], p[-1, 0], max(16, int((p[-1, 0] - p[0, 0]) / 0.71)))
    trace = PchipInterpolator(p[:, 0], p[:, 1:])(s)
    a, b = trace[:, :2], trace[:, 2:4]
    w = norm(b - a)
    n = unit((b - a)[:, ::-1] * [-1, 1])
    count = max(16, int(max(w) * 1.8))
    theta = np.arange(count) * 2 * np.pi / count
    u = 0.5 + 0.5 * np.cos(theta)
    sides = np.sign(np.sin(theta)) * np.abs(np.sin(theta)) ** 0.62
    xz = a[:, None, :] + u[None, :, None] * (b - a)[:, None, :]
    c = trace[:, 4, None] * sides * 0.5 + trace[:, 5, None] * np.sin(u * np.pi)
    xz += c[:, :, None] * n[:, None, :]
    points = np.stack((xz[:, :, 0], np.broadcast_to(-s[:, None], xz.shape[:2]), xz[:, :, 1]), axis=2)
    ids = np.arange(points.size // 3).reshape(-1, count)
    i, j = ids[:-1].ravel(), np.roll(ids[:-1], -1, axis=1).ravel()
    v = np.vstack([points.reshape(-1, 3), points[0].mean(0), points[-1].mean(0)])
    f = np.vstack(
        (
            np.c_[i, j, j + count],
            np.c_[i, j + count, i + count],
            np.c_[np.roll(ids[0], -1), ids[0], np.full(count, len(v) - 2)],
            np.c_[ids[-1], np.roll(ids[-1], -1), np.full(count, len(v) - 1)],
        )
    ).astype(np.int64)
    v = flow.world(v)
    if volume(v, f) < 0:
        f = f[:, ::-1].copy()
    return v, f


def stitch(v, f, kind, flow, webs):
    from igl.copyleft.cgal import mesh_boolean
    from scipy.spatial import cKDTree

    for guides in webs:
        a, b = loft(flow, guides)
        tree = cKDTree(np.vstack([v, a]))
        w, g, j = mesh_boolean(v, f, a, b, "union")
        if not len(g):
            raise ValueError("No union")
        kind = np.r_[kind, np.ones(len(b), np.uint8)][j]
        v, f, kind = compact(w, g, kind)
        hit = tree.query(v)[0] > 1e-7
        if not igl.is_vertex_manifold(f).all() or not igl.is_edge_manifold(f)[0]:
            v, f, indx = igl.split_nonmanifold(v, f)
            hit = hit[indx]
        v, errors = relax_contacts(v, f, (1, 2), hit)
        v, f, kind = clean(v, f, kind)
    return v, f, kind


def forks(v, f, t):
    """Length of each component that grows separately on the root side of a cut."""
    e = igl.edges(f)
    h = np.min(t[e], axis=1)
    idx = np.argsort(-h)
    p = list(range(len(v)))
    size = [1] * len(v)

    def find(i):
        while i != p[i]:
            p[i] = p[p[i]]
            i = p[i]
        return i

    out = []
    y = t.tolist()
    for i, j in e[idx].tolist():
        x, z = find(i), find(j)
        if x == z:
            continue
        if y[z] > y[x]:
            x, z = z, x
        d = y[z] - min(y[i], y[j])
        if d > 1.4 and size[z] >= 5:
            out.append((d, size[z], z, x, i))
        p[z] = x
        size[x] += size[z]
    return sorted(out, reverse=True)


def heights(v, flow):
    fan = flow.fan
    p = (v - fan.origin) @ fan.axes
    t = np.arctan2(p[:, 0], p[:, 2]) if fan.circular else p[:, 0]
    return -(t - fan.lo) * flow.r


def finish(v, f, kind, flow, config):
    """Polish new joints. Keep the source away from the rim pinned."""
    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    graph.data /= np.repeat(np.asarray(graph.sum(1)).ravel(), np.diff(graph.indptr))
    source = np.zeros(len(v), bool)
    source[f[kind == 0].ravel()] = True
    seam = np.zeros(len(v), bool)
    seam[f[kind != 0].ravel()] = True
    seam &= source
    y = -heights(v, flow)
    band = seam.astype(float)
    for val in (0.88, 0.6, 0.3, 0.14, 0.06):
        band = np.maximum(band, val * (graph @ band > 0))
    root = ease(1 - (y - 0.028 * flow.length) / min(14.0, flow.length * 0.11))
    band = np.maximum(band, root)
    lift = config.get("soft", 1.0)
    # Stronger damping is confined to junctions between different banks.
    weight = (band * 0.55 + root * 0.33).clip(0, 1)
    weight = np.maximum(weight, config.get("web_ease", 0.56) * band)
    for a, b, n in config.get("smooth", []):
        taper = min(7.0, (b - a) / 3)
        weight = np.maximum(weight, ease((y - a) / taper) * ease((b - y) / taper) * n)
    weight *= ease((flow.length - y) / min(4.0, flow.length * 0.07))
    take = np.flatnonzero(weight > 0)
    if not len(take):
        return v
    step = (weight[take] * 0.49)[:, None]
    sub = graph[take]
    w = v.copy()
    for _ in range(int(22 * lift)):
        w[take] += step * (sub @ w - w[take])
    return w


def sweep_edge(v, f, side, *, along, across, limits, width, cap, amount=1.0):
    # The section extrema come from edge-plane intersections. Translate
    # front and back together, fading the correction into the nearby ridge.
    u = v @ along
    x = (v @ across) * side
    step = 0.13
    keys = np.arange(u.min(), u.max() + step, step)
    i, j = igl.edges(f).T
    i, j = np.where(u[i] < u[j], i, j), np.where(u[i] < u[j], j, i)
    start = np.searchsorted(keys, u[i], side="right")
    count = np.searchsorted(keys, u[j], side="right") - start
    edges = np.repeat(np.arange(len(i)), count)
    at = np.arange(len(edges)) - np.repeat(np.cumsum(count) - count - start, count)
    i, j = i[edges], j[edges]
    val = x[i] + (x[j] - x[i]) * (keys[at] - u[i]) / (u[j] - u[i])
    bound = np.full(len(keys), -np.inf)
    np.maximum.at(bound, at, val)
    use = np.isfinite(bound)
    bound = np.interp(keys, keys[use], bound[use])
    smooth = gaussian_filter1d(bound, width / step, mode="nearest")
    delta = gaussian_filter1d(smooth - bound, 0.29 / step, mode="nearest")
    top = np.interp(u, keys, bound)
    shift = np.clip(amount * np.interp(u, keys, delta), -cap, cap)
    reach = np.maximum(1.8, width * 0.74) + abs(shift) * 2.25
    influence = ease(1.0 - np.maximum(top - x, 0.0) / reach)
    if limits:
        low, high = limits
        fade = min(width * 1.5, (high - low) / 4)
        influence *= ease((u - low) / fade) * ease((high - u) / fade)
    v += across * (shift * influence * side)[:, None]


def edge_guides(w, f, config):
    if "hem" not in config:
        return w
    orig = w.copy()
    direction = unit(np.cross([0.0, 0.0, 1.0], w.mean(0) - [0, -12.0, -22.0]))
    z = np.array([0.0, 0.0, 1.0])
    for side, bottom, top, sigma, cap in config.get("hem", []):
        sweep_edge(w, f, side, along=z, across=direction, limits=(bottom, top), width=sigma, cap=cap)
    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    graph.data /= np.repeat(np.asarray(graph.sum(1)).ravel(), np.diff(graph.indptr))
    change = w - orig
    for _ in range(9):
        change += 0.57 * (graph @ change - change)
    return orig + change


class Vertical:
    """Transverse chart for a damaged saddle in a steep, overlapping root."""

    def __init__(self, v):
        z = np.array([0.0, 0.0, 1.0])
        x = unit(np.cross(z, v.mean(0) - [0.0, -12.0, -22.0]))
        self.frame = np.vstack([x, z, np.cross(z, x) * -1.0])

    def world(self, q):
        return q @ self.frame


def fit_seams(v, f, config):
    if not config.get("joins"):
        return v
    axis = Vertical(v).frame
    p = v @ axis.T
    graph = igl.adjacency_matrix(f).astype(float).tocsr()
    graph.data /= np.repeat(np.asarray(graph.sum(1)).ravel(), np.diff(graph.indptr))
    for row in config["joins"]:
        r = norm((p - row[:3]) / row[3:6])
        ids = np.flatnonzero(r < 1.0)
        if not len(ids):
            continue
        sub = graph[ids]
        weights = 0.48 * ease(1.36 * (1 - r[ids]))[:, None]
        for _ in range(row[6]):
            v[ids] += weights * (sub @ v - v[ids])
    return v


def resolve_saddles(w, f, flow):
    """Relax small recessed seams that survive the bridges. The last bend
    of a returning tip is excluded from root detection."""
    from scipy.sparse import diags
    from scipy.sparse.linalg import spsolve

    h = heights(w, flow)
    peaks = forks(w, f, h)
    for depth, size, z, top, i in peaks:
        if depth < 1.9 or size < 7 or -h[z] > 0.82 * flow.length:
            continue
        if depth > 15 or size > 0.112 * len(w):
            continue
        graph = igl.adjacency_matrix(f).astype(float).tocsr()
        degree = np.asarray(graph.sum(1)).ravel()
        above = h > h[z] - depth + 1e-7
        labels = connected_components(graph[above, :][:, above], directed=False)[1]
        active = np.zeros(len(w), bool)
        active[above] = labels == labels[np.sum(above[:z])]
        if active.sum() > size * 1.25:
            continue
        for _ in range(3):
            active |= graph @ active.astype(float) > 0
        idx = np.flatnonzero(active)
        lap = diags(degree) - graph
        M = lap[idx, :][:, idx] + diags(0.0006 * degree[idx])
        w[idx] += spsolve(M.tocsc(), -(lap @ w)[idx])
    return w


def build_skin(v, f, config):
    flow = Flow(v, config)
    w, g, kind, _ = shape(v, f, config)
    w, g, kind = clean(w, g, kind)
    if "webs" in config:
        w, g, kind = stitch(w, g, kind, flow, config["webs"])
    if "vertical" in config:
        w, g, kind = stitch(w, g, kind, Vertical(w), config["vertical"])
    return w, g, kind


def slivers(v, f, eps=0.00036):
    """Faces narrower than a few Blender coordinate steps, in millimetres."""
    x, y, z = v[f].transpose(1, 0, 2)
    longest = np.maximum.reduce((norm(x - y), norm(y - z), norm(z - x)))
    return norm(np.cross(y - x, z - x)) <= eps * longest


def rework(v, f, kind, mask):
    """Rebuild only the one-ring around a seam that would collapse on export."""
    bad = np.zeros(len(v), bool)
    bad[f[mask].ravel()] = True
    base = main_patch(f[~bad[f].any(1)])
    live = np.zeros(len(v), bool)
    live[base.ravel()] = True
    keep = live[f].all(1)
    if not np.array_equal(f[keep], base):
        raise ValueError("Unexpected trim across a second seam")
    pts = [v]
    faces = [base]
    kinds = [kind[keep]]
    for k, ring in enumerate(igl.boundary_loop_all(base)):
        b = np.asarray(ring, dtype=np.int64)
        faces.append(np.column_stack((np.roll(b, -1), b, np.full(len(b), len(v) + k))))
        kinds.append(np.full(len(b), 3, kind.dtype))
        pts.append(v[b].mean(0, keepdims=True))
    return clean(np.vstack(pts), np.vstack(faces), np.concatenate(kinds))


def exportable(v, f, kind, precision=0.00036):
    for _ in range(6):
        mask = slivers(v, f, precision)
        if not mask.any():
            return v, f, kind
        v, f, kind = rework(v, f, kind, mask)
    if slivers(v, f, precision).any():
        raise ValueError("Unstable seam at export precision")
    return v, f, kind


def finalize(v, f, kind, flow, config):
    w = finish(v, f, kind, flow, config)
    w = edge_guides(w, f, config)
    w = fit_seams(w, f, config)
    w = resolve_saddles(w, f, flow)
    skin = exportable(*clean(w, f, kind))
    if "seam_clearance" in config:
        skin = exportable(*skin, config["seam_clearance"])
    return skin


def color_data(original, faces, v, f, layers, images, center):
    from scipy.spatial import cKDTree
    from .hair_blades import reproject

    fields = reproject(
        original, faces, {"v": v, "quad": np.empty((0, 4), "i"), "tri": f}, layers, images, center
    )
    # Restore the exact corner UVs on surviving exterior triangles. Use
    # nearest-island sampling only where the old corners no longer exist.
    dist, index = cKDTree(original).query(v)
    keys = np.flatnonzero((dist[f] < 1e-6).all(1))
    if len(keys):
        original_id = {tuple(g): j for j, g in enumerate(faces)}
        old = np.array([original_id.get(tuple(g), -1) for g in index[f[keys]]])
        for i, name in enumerate(("UVMap", "UV_Paint")):
            fields[name].reshape(-1, 3, 2)[keys[old >= 0]] = layers[old[old >= 0], i]
    return fields


def displacement(v, center):
    from .hair_blades import spread_delta

    return spread_delta(v, center, {}).astype("f")


def save_finish(output, k, data, source):
    v, f, kind = data
    from scipy.spatial import cKDTree

    points, faces = source
    dist = cKDTree(v).query(points)[0]
    area = igl.doublearea(points, faces)
    move = dist[faces].max(1)
    portions = [area.sum(), area[move < 1e-6].sum(), area[move <= 1].sum()]
    np.savez_compressed(output / f"lock{k:03d}.npz", v=v, f=f.astype("i"), kind=kind, area=portions)


def images_for(settings, model):
    import cv2

    images = {}
    for name, rel in settings.get("textures", {}).items():
        path = (Path(model).parent / rel).resolve()
        images[name] = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if images[name] is None:
            raise FileNotFoundError(path)
    return images


def materials(output, k, points, faces, tex, images, settings):
    data = np.load(output / f"lock{k:03d}.npz")
    v = data["v"]
    f = data["f"].astype(np.int64)
    center = np.asarray(settings["center_mm"], float)
    fields = color_data(points, faces, v, f, tex, images, center)
    np.savez(output / f"paint{k:03d}.npz", **fields, change=displacement(v, center), volume=volume(v, f))


def main():
    """Read a complete capture made with blender_blades.py capture on
    HairSplit01. Pass the three reference panels via --study patches.npz.
    Blender's flow command consumes the resulting per-lock files.
    """
    import argparse
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--settings", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--study", type=Path)
    args = parser.parse_args()
    cfg = json.loads(args.settings.read_text(encoding="utf8"))
    src = np.load(args.capture / "exterior.npz")
    uv = np.load(args.capture / "source_uv.npz")
    retain = cfg.get("retain", [])
    if retain and not args.study:
        parser.error("Pass patches.npz for the retained panels")
    if args.study:
        prior = np.load(args.study)
    images = images_for(cfg, str(src["source"]))
    out = args.output
    out.mkdir(exist_ok=True, parents=True)
    for k in cfg["selection"]:
        v = src[f"v{k}"].astype(float) - cfg["origin_mm"]
        f = src[f"f{k}"].astype(np.int64)
        if k in retain:
            p = f"b{k}_"
            w, g = prior[p + "v"], prior[p + "f"]
            n = int(prior[p + "source_count"])
            labels = np.zeros(len(g), np.uint8)
            labels[n:] = 2
            labels[n : n + int(prior[p + "root_count"])] = 1
            data = w, g, labels
        else:
            opt = cfg["locks"].get(str(k), {})
            data = finalize(*build_skin(v, f, opt), Flow(v, opt), opt)
        save_finish(out, k, data, (v, f))
        materials(out, k, v, f, uv[f"u{k}"], images, cfg)
        print(f"{k:03d}  {len(data[0])} vertices", flush=True)
    np.savez(
        out / "flow.npz",
        source=src["source"],
        origin=cfg["origin_mm"],
        numbers=cfg["selection"],
        underlay=cfg["underlay"],
        parting=cfg.get("parting", []),
    )


if __name__ == "__main__":
    main()
