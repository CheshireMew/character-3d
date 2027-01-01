"""Fit repaired hair panels to an unsplit, painted reference in mm.

The topology and the fork closures are kept.  A reference patch supplies
two families of constraints.  First restore its edge from the nearby part
of the same branch.  Then grow a short lip under the adjacent panel at a
shared boundary.  No extrema from different branches are averaged.
"""

import igl
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d
from scipy.spatial import cKDTree


def norm(x):
    return np.linalg.norm(x, axis=-1)


def unit(x):
    return x / np.maximum(norm(x)[..., None], 1.0e-15)


def dot(a, b):
    return np.einsum("ij,ij->i", a, b)


def ease(t):
    p = np.clip(t, 0, 1)
    return p * p * (3 - 2 * p)


def bary(foot, v, f):
    x, y, z = v[f].transpose(1, 0, 2)
    w = igl.barycentric_coordinates(foot, x, y, z)
    w = np.nan_to_num(w, nan=1 / 3).clip(0, 1)
    return w / np.maximum(w.sum(1)[:, None], 1.0e-10)


def scatter(pos, weight, offset, targets, radius):
    # Every point through the thickness samples the same continuous field.
    # Limit the move per pass to a fraction of a cell to prevent foldovers.
    grid = np.vstack([pos, targets]) / radius
    base = np.floor(grid).astype(np.int64)
    stride = np.array([1, 4096, 4096**2], np.int64)
    key = base @ stride
    u = grid - base
    a, b, c = u.T
    powers = np.array([0, 1, 4096, 4097, 4096**2, 4096**2 + 1, 4096**2 + 4096, 4096**2 + 4097])
    corners = np.stack([(1 - a) * (1 - b), a * (1 - b), (1 - a) * b, a * b], 1)
    mix = np.hstack([corners * (1 - c[:, None]), corners * c[:, None]])
    _, ids = np.unique(key[:, None] + powers, return_inverse=True)
    ids = ids.reshape(-1, 8)
    n = len(pos)
    q = ids[:n].ravel()
    w = (mix[:n] * weight[:, None]).ravel()
    nn = ids.max() + 1
    count = np.bincount(q, w, minlength=nn)
    gathered = np.stack([np.bincount(q, w * np.repeat(m, 8), minlength=nn) for m in offset.T], 1)
    gathered /= count[:, None] + 0.038
    gathered /= np.maximum(1.0, norm(gathered) / (0.37 * radius))[:, None]
    return np.einsum("ijk,ij->ik", gathered[ids[n:]], mix[n:])


def neighborhood(g):
    A = igl.adjacency_matrix(g).tocsr().astype(float)
    A.data /= np.repeat(np.asarray(A.sum(1)).ravel(), np.diff(A.indptr))
    return A


def outward(p, g, N, shared):
    # Project the co-normal into the original tangent plane, so the lip
    # lies below the next strip instead of making the silhouette wider.
    e = igl.boundary_facets(g)[0]
    rim = np.zeros_like(p)
    vec = unit(np.cross(p[e[:, 1]] - p[e[:, 0]], N[e].sum(1)))
    for i in (0, 1):
        np.add.at(rim, e[:, i], vec)
    active = np.flatnonzero(norm(rim) > 0)
    A = neighborhood(g)
    rim = unit(rim)
    for _ in range(5):
        rim[active] += 0.87 * (A @ rim)[active]
        rim = unit(rim)
    rim -= dot(rim, N)[:, None] * N
    rim *= shared[:, None]
    return rim


def fit_skin(v, f, kind, p, g, N, shared, overlap=0.86):
    outer = np.zeros(len(v), bool)
    outer[f[kind == 0].ravel()] = True
    rim = outward(p, g, N, shared)
    arm = norm(rim)
    w = v.copy()
    tree = igl.AABB()
    tree.init(p, g)
    for radius in (4.0, 3.0, 2.2, 1.65, 1.28, 1.05):
        # Closest surface on this particular lock, with a normal test to
        # avoid dragging a returning tip up to the face of the lock.
        d2, j, x = tree.squared_distance(p, g, w)
        q = bary(x, p, g[j])
        D = unit(np.einsum("ijk,ij->ik", N[g[j]], q))
        d = np.sqrt(d2)
        outward_dist = dot(w - x, D)
        current = np.nan_to_num(igl.per_vertex_normals(w, f))
        agree = dot(current, D)
        strength = (0.12 + 0.88 * ease((agree + 0.42) * 1.46)) * outer * ease((6.0 - d) / 3.5)
        # Recess the underside. The front, edges and all true tips are pinned.
        wall = (~outer) * ease((d - 1.0) / 3.0) * ease((-agree + 0.2) * 1.6) * ease((11.0 - d) / 5.0)
        inside = (~outer) * ease((outward_dist - 0.04) / 1.3) * ease((6.0 - d) / 3.0)
        adjustment = (x - w) * strength[:, None] + (D * (0.024 * d)[:, None]) * wall[:, None]
        adjustment -= (outward_dist + 0.13)[:, None] * D * inside[:, None]
        amount = strength + wall + inside
        # Inverse coverage samples also catch a rounded edge that has
        # shrunk back from the master. Slide under a common seam only.
        ds, face, y = igl.point_mesh_squared_distance(p, w, f)
        dist = np.sqrt(ds)
        area_vec = unit(current[f[face]].sum(1))
        ok = dot(area_vec, N)
        weight = (0.48 + 0.88 * arm) * ease((8.0 - dist) / 4.0) * (0.18 + 0.82 * ease((ok + 0.55) * 1.6))
        wing = overlap * (1 - 0.57 * ease((1.9 - radius) / 1.15))
        shift = (p - y) + wing * rim - (0.12 * arm)[:, None] * N
        disp = np.vstack((adjustment / np.maximum(amount, 1.0e-9)[:, None], shift))
        w += scatter(np.vstack((w, y)), np.r_[amount, weight], disp, w, radius)
    return w


def guard(v, f, move, w):
    """Revert just the displacement where a thin folded strip would cross itself."""
    from igl.copyleft.cgal import remesh_self_intersections as hits

    shift = w - v

    # Test both end poses in the same precision as the Blender keys.
    def detect(u):
        return hits(u.astype("f").astype("d"), f, True, False)[2]

    for step in range(13):
        pairs = detect(w)
        if not len(pairs):
            pairs = detect(w + move)
        if not len(pairs):
            return w
        ids = np.unique(f[pairs])
        snaps = cKDTree(v[ids])
        dist, index = snaps.query(v)
        if step < 2:
            # Transport the affected neighbourhood as one, keeping its curvature.
            amount = ease(1.0 - np.maximum(dist - 1.1, 0.0) / (3.0 + step))
            cells = np.floor(v[ids] / 3.2).astype(int)
            _, components = np.unique(cells, axis=0, return_inverse=True)
            components = components.ravel()
            means = (
                np.stack([np.bincount(components, j) for j in shift[ids].T], 1)
                / np.bincount(components)[:, None]
            )
            target = means[components[index]]
            shift += amount[:, None] * (target - shift)
        else:
            r = 2.1 + step * 1.4
            shift *= ease((dist - 0.27 * r) / r)[:, None]
        w = v + shift
    raise ValueError("Unresolved local overlap")


def sample_reference(v, f, tree, points, faces, normals):
    d2, face, foot = tree.squared_distance(points, faces, v)
    b = bary(foot, points, faces[face])
    n = unit(np.einsum("ijk,ij->ik", normals[faces[face]], b))
    mesh = unit(np.nan_to_num(igl.per_vertex_normals(v, f)))
    distance = np.sqrt(d2)
    facing = dot(n, mesh)
    fade = ease((3.7 - distance) / 3.5) * ease((facing + 0.22) / 0.88)
    # Blend the original normal across the point where a face turns under.
    # Use the true underside normal on the new back, avoiding inverted normals.
    mix = unit(n * fade[:, None] + mesh * (1.0 - fade[:, None]))
    return {
        "near": face.astype("i"),
        "weight": b.astype("f"),
        "normal": mix.astype("f"),
        "fade": fade.astype("f"),
    }


def meet(w, f, goals, normals):
    """Extend the underlap only at breaks in the original coverage.

    Fit a small inward-facing target band. A source rim already covered
    from either side does not need to be rebuilt or marked as a fork.
    """
    q = w.copy()
    active = np.zeros(len(q), bool)
    sample = goals - 0.18 * normals
    for radius in [4.6, 3.9, 3.6, 3.2, 2.6, 2.2, 1.9, 1.6, 1.35, 1.2, 1.1]:
        d2, j, foot = igl.point_mesh_squared_distance(sample, q, f)
        x, y, z = q[f[j]].transpose(1, 0, 2)
        N = unit(np.cross(y - x, z - x))
        vec = sample - foot
        sd = dot(vec, N)
        length = np.sqrt(d2)
        past = ease((sd + 0.09) / 0.29)
        if not np.any(past):
            break
        toward = dot(vec, normals)
        # Excess width is tucked beneath the neighbour; the target is
        # never raised above the old normal plane.
        tangent = vec - toward[:, None] * normals
        shift = vec + 0.35 * tangent / (norm(tangent) + 0.48)[:, None]
        shift = np.where((sd < 0)[:, None], 0.0, shift)
        conf = (0.12 + 0.88 * past) * ease((10.0 - length) / 4.0)
        keep = np.full(len(q), 0.023)
        delta = scatter(
            np.vstack((foot, q)), np.r_[conf, keep], np.vstack((shift, np.zeros_like(q))), q, radius
        )
        proj = cKDTree(goals).query(q)[0]
        delta *= ease((12.0 - proj) / 4.0)[:, None]
        q += delta
        active |= norm(delta) > 1.0e-4
    return q


def ease_displacement(v, f, t, w, steps=96, offset=0.0):
    # Smooth the correction on the old sheet, not the vertex positions.
    A = neighborhood(f)
    orig = np.zeros(len(v), bool)
    orig[f[t == 0].ravel()] = True
    join = np.zeros(len(v), bool)
    join[f[t > 0].ravel()] = True
    rim = join & orig
    band = join.astype(float)
    for p in (0.97, 0.89, 0.8, 0.66, 0.48, 0.26, 0.14, 0.07):
        band = np.maximum(band, p * (A @ band > 0))
    # Keep small details on unmodified parts of the original surface.
    push = w - v
    size = norm(push)
    peak = ease((size - 0.35) / 2.2)
    factor = np.maximum(0.80 + 0.20 * peak, 0.58 + 0.42 * band)
    weights = (0.3 + 0.7 * orig + 0.7 * rim) * ((0.5 + np.minimum(size, 7.0)) ** 1.5)
    u = np.c_[push * weights[:, None], weights]
    for j in range(steps):
        u += 0.75 * (A @ u - u)
    delta = u[:, :3] / u[:, 3:4]
    # Expand outward only where the *smoothed* field would undershoot.
    delta = delta * (1.0 + offset * ease(norm(delta) / 2.2))[:, None]
    result = v + delta * factor[:, None] + push * (1.0 - factor[:, None])
    return result


def correct(v, f, t, w, k):
    smooth = ease_displacement(v, f, t, w, 98, 0.20)
    # Both branches on the left edge of the fringe are visible.
    # keep the recovered surface on their cheek-facing sections.
    if k == 23:
        freeze = ease((25.0 - norm((w - [-77, -101, -31]) * [1.2, 1.0, 0.89])) / 9.5)
        smooth += freeze[:, None] * (w - smooth)
    return smooth


def seam(v, f, x, n):
    # Pull neighbouring banks across the actual opening, from underneath.
    # Diffuse the extension over the two faces of that same bank.
    points = x - 0.32 * n
    q = v.copy()
    for r in (6.2, 5.1, 4.4, 3.8, 3.4, 3.1, 2.8, 2.7):
        d2, j, foot = igl.point_mesh_squared_distance(points, q, f)
        u, b, c = q[f[j]].transpose(1, 0, 2)
        vec = points - foot
        nn = unit(np.cross(b - u, c - u))
        tangent = vec - n * dot(n, vec)[:, None]
        reach = dot(vec, nn)
        ok = ease((reach + 0.04) / 0.18) * ease((4.9 - np.sqrt(d2)) / 1.1)
        if ok.sum() < 0.03:
            break
        w = vec + (0.73 / (norm(tangent) + 0.27))[:, None] * tangent
        step = scatter(
            np.vstack((foot, q)), np.r_[ok, np.full(len(q), 0.012)], np.vstack((w, np.zeros_like(q))), q, r
        )
        q += step
    delta = q - v
    A = neighborhood(f)
    w = 0.24 + norm(delta)
    data = np.c_[delta * w[:, None], w]
    for _ in range(20):
        data += 0.64 * (A @ data - data)
    q = v + 1.16 * data[:, :3] / data[:, 3:4]
    return q


def sections(v, f, axes):
    # A contour is made of edges with a front face on only one side.
    x = v @ axes
    u, b, c = x[f].transpose(1, 0, 2)
    fronts = np.cross(b - u, c - u)[:, 1] < 0
    if not fronts.any():
        return np.empty((0, 3))
    e = igl.boundary_facets(f[fronts])[0]
    p, q = x[e[:, 0]], x[e[:, 1]]
    dz = q[:, 2] - p[:, 2]
    flip = dz < 0.0
    lo = np.where(flip, q[:, 2], p[:, 2])
    hi = lo + abs(dz)
    a = np.ceil(lo * 2).astype("i")
    count = np.ceil(hi * 2).astype("i") - a
    j = np.repeat(np.arange(len(e)), count)
    level = (np.arange(len(j)) - np.repeat(np.cumsum(count) - count - a, count)) * 0.5
    return p[j] + (q[j] - p[j]) * ((level - p[j, 2]) / dz[j])[:, None]


def arcs(p, w, A, k):
    if len(p) < 6 or len(w) < 6:
        return []
    scale = np.array([1.0, 0.40, 20.0])
    tree = cKDTree(p * scale)
    own = cKDTree(w * scale)
    d, i = tree.query(w * scale)
    choose = (d < 5.5) & (abs(w[:, 0] - p[i, 0]) > 0.65)
    w0 = w[choose]
    p0 = p[i[choose]]
    if len(w0) < 3:
        return []
    delta = w0[:, 0] - p0[:, 0]
    ok = np.ones(len(w0), bool)

    def chord(pts, links, head):
        v = []
        for sgn in [-1, 1]:
            x = head.copy()
            for j in range(1, 10):
                ds, near = links.query((x + [0.0, 0.0, 0.5 * sgn]) * scale)
                ok[:] &= ds < 1.33
                x = pts[near]
            v.append(x)
        return (v[0] + v[1]) * 0.5 - head

    new = chord(w, own, w0)
    old = chord(p, tree, p0)
    jump = old[:, 0] - new[:, 0]
    flag = (
        ok
        & (abs(old[:, 0]) < 0.50)
        & (abs(old[:, 1]) < 1.8)
        & (abs(new[:, 0]) > 0.84)
        & (abs(jump) > 0.9)
        & (jump * delta > 0)
    )
    ids = np.where(flag)[0]
    score = np.minimum(abs(jump), abs(delta))
    if len(ids) < 2:
        return []
    n = cKDTree(w0[ids]).query_ball_point(w0[ids], 2.4, return_length=True)
    ids = ids[n >= 2]
    if not len(ids):
        return []
    pick = ids[np.argmax(score[ids])]
    return [
        (
            round(float(score[pick]), 2),
            k,
            *(w0[pick] @ A.T).round(2).tolist(),
            *A[:, 0].round(3).tolist(),
            round(float(jump[pick]), 2),
        )
    ]


def edge_step(w, f, issue):
    _score, _k, x, y, z, dx, dy, dz, change = issue
    center = np.array([x, y, z])
    direction = np.array([dx, dy, dz])
    # Restrict the adjustment to the same connected branch before diffusing
    # it, so the opposite side of an open fork cannot bias its neighbour.
    dist = norm(w - center)
    ids = np.where(dist < 9.0)[0]
    if not len(ids):
        return w
    from scipy.sparse.csgraph import connected_components

    A = neighborhood(f)
    _count, lab = connected_components(A[ids, :][:, ids], directed=False)
    take = ids[lab == lab[np.argmin(dist[ids])]]
    reach = np.zeros(len(w))
    reach[take] = ease((8.8 - dist[take]) / 5.5) * np.exp(-0.5 * ((w[take, 2] - z) / 2.6) ** 2)
    move = reach[:, None] * (-np.clip(change, -2.2, 2.2) * 0.84 * direction)
    for _ in range(4):
        move += 0.45 * (A @ move - move)
    return w + move


def all_arcs(k, v, f, p, g):
    mid = p.mean(0) - [0, -12, -22]
    angle = np.arctan2(mid[0], -mid[1])
    result = []
    for rot in (0.0, np.pi * 0.5, angle):
        X = np.array([[np.cos(rot), -np.sin(rot), 0.0], [np.sin(rot), np.cos(rot), 0], [0, 0, 1.0]])
        sect = sections(p, g, X)
        result += arcs(sect, sections(v, f, X), X, k)
    return max(result, default=None)


def lighten(v, f, t, reference, normal):
    """Withdraw the concealed wall, using a local ray to limit the move.
    Keep the outside, silhouette, narrow tips and the tucked overlap fixed.
    """
    N = unit(np.nan_to_num(igl.per_vertex_normals(v, f)))
    delta = reference - v
    distance = norm(delta)
    aligned = dot(N, normal)
    keep = (1 - ease((distance - 0.35) / 1.5)) * ease((aligned + 0.21) / 0.48)
    source = np.zeros(len(v))
    source[f[t == 0].ravel()] = 1.0
    keep = np.maximum(keep, source * 0.98)
    tree = igl.AABB()
    tree.init(v, f)
    ray = -N
    hit, d, _ = tree.intersect_ray_first(v, f, v + 0.004 * ray, ray, 32.0)
    d = np.nan_to_num(d, nan=0.0)
    depth = np.clip(d - 0.99, 0.0, 13.0)
    # Only compress the wall opposite an actual surface. A tangent hit
    # on the other edge of the panel is not a thickness measurement.
    m = N[f[hit.clip(0)]].mean(1)
    aim = ease((dot(ray, m) + 0.1) / 0.68)
    dist = 0.31 * depth * aim * (1.0 - keep)
    A = neighborhood(f)
    push = ray * dist[:, None]
    for _ in range(14):
        push = 0.87 * (A @ push) + 0.13 * dist[:, None] * ray
    length = norm(push)
    limit = np.minimum(0.40 * depth, 3.1)
    push *= np.minimum(1.0, limit / np.maximum(length, 1.0e-10))[:, None]
    push *= 1.0 - keep[:, None]
    return v + push


def brow(w):
    """Fusion04 lock 023. Match the notch between the short and long tips."""
    # Slide the shallow web up in local coordinates following the fringe.
    x, y, z = w.T
    # Width and depth offsets with respect to the centre of the notch.
    u = x + 67.7
    r = y + 110.0 + 0.38 * z
    q = w.copy()
    t = ease((16.0 - abs(u)) / 11.0) * ease((17.0 - abs(r)) / 11.0)
    d = ease((z + 31.0) / 16.0) * ease((25.0 - z) / 39.0) * t * 12.3
    q[:, 2] += d
    q[:, 1] -= 0.4 * d
    q[:, 0] += 0.024 * d
    # The gap has two edges now. Follow each reference arc independently.
    from scipy.interpolate import PchipInterpolator

    off = PchipInterpolator(
        [-32, -26, -22, -18, -14, -11, -8, -6, -4, -2, 0],
        [0, 0.28, 1.07, 2.03, 2.97, 3.63, 3.86, 2.63, 1.08, 0, 0],
    )
    x, y, z = q.T
    q[:, 0] += ease((x + 84.0) / 11.0) * ease((-x - 65.98) / 2.1) * off(z.clip(-32, 0))
    q[:, 0] -= (
        0.40
        * ease((x + 66.95) / 0.9)
        * ease((-x - 61.0) / 3.3)
        * ease((-z - 2.0) / 4.0)
        * ease((z + 33.0) / 9.0)
    )
    return q


def finish_temple(w, f):
    """Fusion04 lock 023 only. Anchors are in head-local millimetres."""
    A = neighborhood(f)
    r = w.copy()
    # A small fold where the two bangs meet and a rolled temple edge.
    for center, size, steps in [
        ([-71, -116, -6], [9, 11, 11], 24),
        ([-80, -99, -33], [9, 16, 18], 10),
        ([-83, -86, -52], [10, 15, 20], 22),
    ]:
        weight = ease((1.0 - norm((w - center) / size)) * 1.5) * 0.52
        ids = np.flatnonzero(weight > 0)
        for _ in range(steps):
            r[ids] += weight[ids, None] * ((A[ids] @ r) - r[ids])
    # Fit only the cheek-side bank, in the range where the other fork
    # is detached. Ease toward the temple behind the outer lash line.
    z = np.array([-78, -70, -64, -60, -56, -52, -48, -44, -40, -36, -32, -28, -24, -20, -16, -12, -8])
    u = np.array(
        [
            -77,
            -81.5,
            -82.65,
            -82.67,
            -82.20,
            -81.93,
            -81.65,
            -81.05,
            -79.99,
            -78.75,
            -77.49,
            -76.27,
            -74.88,
            -73.33,
            -71.65,
            -69.96,
            -68.36,
        ]
    )
    target = CubicSpline(z, u)
    x, _y, h = r.T
    sel = (np.max(x[f], 1) < -69.0) & (np.min(h[f], 1) < -12.0)
    i, j = igl.edges(f[sel]).T
    i, j = np.where(h[i] < h[j], i, j), np.where(h[i] < h[j], j, i)
    s = np.arange(-76.0, -14.0, 0.08)
    v1 = np.searchsorted(s, h[i])
    count = np.searchsorted(s, h[j]) - v1
    rep = np.repeat(np.arange(len(i)), count)
    idx = np.arange(len(rep)) - np.repeat(np.cumsum(count) - count - v1, count)
    i, j = i[rep], j[rep]
    xx = x[i] + (x[j] - x[i]) * ((s[idx] - h[i]) / (h[j] - h[i]))
    xmax = np.full(len(s), -999.0)
    np.maximum.at(xmax, idx, xx)
    assert np.min(xmax) > -110
    d = np.interp(h, s, gaussian_filter1d(target(s) - xmax, 1.75))
    band = ease((h + 73.0) / 11.0) * ease((-h - 15.0) / 6.0)
    r[:, 0] += (
        d
        * band
        * ease((np.minimum(x, -69.0) - np.interp(h, s, xmax) + 11.0) / 10.0)
        * ease((-x - 67.0) / 2.4)
    )
    return r


def restore_edge(v, f, move, k, original, faces):
    """Correct only an edge whose curvature diverges from the unsplit mesh."""
    issue = all_arcs(k, v, f, original, faces)
    for _ in range(5):
        if issue is None:
            break
        q = guard(v, f, move, edge_step(v, f, issue))
        nxt = all_arcs(k, q, f, original, faces)
        if nxt and nxt[0] >= issue[0] - 0.05:
            break
        v, issue = q, nxt
    return v


def refine_panel(k, v, f, kind, move, patch, surface, gaps=None, banks=None):
    """Refine one closed Fusion04 panel. Supply coordinates in mm about the head.

    patch is (source positions, local faces, original normals, shared rim mask).
    surface is (reference AABB tree, positions, faces, vertex normals).
    gaps and banks are optional pairs of points and normals attributed to
    this panel by the coverage and multi-view passes respectively.
    Return positions and the sampling information for Blender.
    """
    p, g, n, shared = patch
    _tree, points, faces, normals = surface
    w = guard(v, f, move, fit_skin(v, f, kind, p, g, n, shared))
    if gaps is not None and len(gaps[0]) >= 3:
        w = guard(w, f, move, meet(w, f, *gaps))
    w = guard(v, f, move, correct(v, f, kind, w, k))
    if banks is not None and len(banks[0]) >= 3:
        w = guard(w, f, move, seam(w, f, *banks))
    data = sample_reference(w, f, *surface)
    tri = faces[data["near"]]
    b = data["weight"]
    target = np.einsum("ijk,ij->ik", points[tri], b)
    normal = unit(np.einsum("ijk,ij->ik", normals[tri], b))
    w = guard(w, f, move, lighten(w, f, kind, target, normal))
    w = restore_edge(w, f, move, k, p, g)
    if k == 23:
        w = guard(w, f, move, brow(w))
        w = guard(w, f, move, finish_temple(w, f))
    return w, sample_reference(w, f, *surface)
