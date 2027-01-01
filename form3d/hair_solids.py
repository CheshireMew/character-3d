"""Turn surface regions into closed locks on a tetrahedral hair volume (mm).

Input is a *conforming*, watertight tetrahedralization. Repair or cap the
original scalp opening before this step. Map hair_regions labels back onto
its boundary triangles first, leaving new scalp faces at zero.

    tags = propagate(v, tets, boundary, boundary_labels)
    points, faces, part, peer, n = partition(v, tets, boundary, tags)
    for label, triangles, source in each(faces, part, peer, n):
        ids, local = np.unique(triangles, return_inverse=True)
        yield label, points[ids], local.reshape(-1, 3), source < n

Each exterior triangle is preserved geometrically, inserting edge midpoints
and junctions only where labels change. Each separating face is stored once
in the shared space, then emitted in both orientations by each(). This lets
the caller fair the internal walls in unison before detaching the locks.
"""

from itertools import combinations

import numpy as np
from scipy.sparse import coo_matrix, csr_matrix, triu
from scipy.sparse.csgraph import connected_components, dijkstra


def _norm(a):
    return np.linalg.norm(a, axis=1)


def propagate(v, tets, boundary, labels, *, keep_separate=None):
    """Extend positive per-face labels through the solid, respecting the
    original boundary. Broad locks get priority over wisps in the interior.
    """
    v = np.asarray(v, float)
    labels = np.asarray(labels)
    if (
        labels.shape != (len(boundary),)
        or labels.dtype.kind not in "iu"
        or not len(labels)
        or labels.min() < 0
        or not labels.max()
        or labels.max() > len(boundary)
    ):
        raise ValueError("每个边界三角形需要一个区域编号，未分配的面设为 0")
    labels = labels.astype("i")
    a, b, c = v[boundary].transpose(1, 0, 2)
    mass = _norm(np.cross(b - a, c - a)) ** 0.36
    mass[labels == 0] = 0
    A = coo_matrix(
        (np.repeat(mass, 3), (boundary.ravel(), np.repeat(labels, 3))),
        shape=(len(v), int(labels.max()) + 1),
    ).tocsr()
    tag = np.asarray(A.argmax(axis=1)).ravel().astype("i")
    if np.any(np.setdiff1d(labels, tag) > 0):
        raise ValueError("有发束在边界上没有可用的种子顶点，请加密网格或合并过小区域")
    return _grow(v, tets, boundary, tag, keep_separate=keep_separate)


def _largest(tag, a, b, keep_separate=None):
    sel = (tag[a] == tag[b]) & (tag[a] > 0)
    n, cc = connected_components(
        coo_matrix((np.ones(sel.sum(), "B"), (a[sel], b[sel])), shape=(len(tag), len(tag))), directed=False
    )
    size = np.bincount(cc)
    winner = np.zeros(tag.max() + 1, "int64")
    code = size[cc] * (n + 1) + cc
    np.maximum.at(winner, tag, code)
    keep = code == winner[tag]
    if keep_separate is not None:
        # A selective cut can leave more than one island of the same original object.
        keep |= tag == keep_separate
    return np.where(keep, tag, 0)


def _grow(V, E, F, initial, *, keep_separate=None):
    # A region needs just one connected exterior core. A detached speck is
    # relabelled by the surrounding volume rather than forming a floating object.
    tag = np.zeros(len(V), "i")
    tag[: len(initial)] = initial
    a, b = F.ravel(), np.roll(F, -1, axis=1).ravel()
    solid = _largest(tag, a, b, keep_separate)

    surf = csr_matrix((_norm(V[a] - V[b]), (a, b)), shape=(len(V),) * 2)
    border = np.unique(a[(solid[a] != solid[b]) & (solid[a] != 0)])
    dist = (
        dijkstra(surf, indices=border, min_only=True, limit=26.0) if len(border) else np.full(len(V), 26.0)
    )
    depth = np.clip(dist, 0, 26)
    # Penalize long, diagonal jumps. Favour thick cores over thin wisps deep inside.
    bias = 6.0 * np.exp(-depth / 5)
    current = solid.copy()
    adj = csr_matrix((len(V), len(V)), dtype=bool)
    for u, y in combinations(range(4), 2):
        adj += coo_matrix((np.ones(len(E), bool), (E[:, u], E[:, y])), shape=adj.shape).tocsr()
    adj = triu(adj + adj.T, k=1, format="coo")
    a, b = adj.row, adj.col

    length = _norm(V[a] - V[b])
    unit = length * (1 + np.maximum(0, length - 4.5) * 0.18)
    for j in range(4):
        grow = (current[a] == 0) | (current[b] == 0)
        seeds = np.unique(np.r_[a[grow], b[grow]])
        seeds = seeds[current[seeds] > 0]
        A = np.r_[a[grow], b[grow]]
        B = np.r_[b[grow], a[grow]]
        allow = current[B] == 0
        N = len(V)
        cost = np.r_[unit[grow], unit[grow]]
        G = coo_matrix(
            (
                np.r_[cost[allow], bias[seeds]],
                (np.r_[A[allow], np.full(len(seeds), N)], np.r_[B[allow], seeds]),
            ),
            shape=(N + 1, N + 1),
        ).tocsr()
        d, pred = dijkstra(G, indices=N, return_predecessors=True)
        if not np.isfinite(d[:-1][current == 0]).all():
            raise ValueError("有独立的体网格没有连接到任何发束")
        owner = pred.copy()
        owner[N] = N
        owner[:N][current != 0] = np.flatnonzero(current != 0)
        for _ in range(N.bit_length()):
            parent = owner[owner]
            if np.array_equal(owner, parent):
                break
            owner = parent
        current = current[owner[:N]]
        if j == 3:
            break
        # Mild majority relaxation on the initially unmarked interior only.
        z = np.flatnonzero(solid == 0)
        wt = np.clip(1.0 / np.maximum(0.3, length), 0.10, 2.0)
        g = csr_matrix((wt, (a, b)), shape=(N, N))
        g = (g + g.T).tocsr()[z]
        H = csr_matrix((np.ones(N), (np.arange(N), current)), shape=(N, current.max() + 1))
        vote = g @ H + H[z].multiply(np.asarray(g.sum(1)) * 0.16)
        voted = np.asarray(vote.argmax(1)).ravel()

        current[z] = voted
        updated = _largest(current, a, b, keep_separate)

        current = updated
    if (
        current.min() <= 0
        or not np.array_equal(_largest(current, a, b, keep_separate), current)
        or np.any(np.setdiff1d(initial, current) > 0)
    ):
        raise ValueError("发束编号不完整或存在分离的体积")
    return current


def fair_inside(points, faces, exterior, steps, stats):
    """Smooth the shared interface once, with a Dirichlet boundary at the original skin."""
    stats.update(steps=steps, movable=0, limited=0, reverted=0)
    if not steps:
        return points
    a = faces[exterior:].ravel()
    b = np.roll(faces[exterior:], 1, axis=1).ravel()
    movable = np.setdiff1d(a, faces[:exterior])
    if not len(movable):
        return points
    stats["movable"] = len(movable)
    adj = csr_matrix((np.ones(len(a)), (a, b)), shape=(len(points),) * 2)
    adj = (adj + adj.T).tocsr()[movable]
    i, j = adj.nonzero()
    adj.data[:] = np.maximum(.1, _norm(points[movable[i]] - points[j])) ** (-.35)
    adj.data /= np.asarray(adj.sum(1)).ravel()[i]
    result = points.copy()
    for _ in range(steps):
        result[movable] += .55 * (.997 * (adj @ result) + .003 * points[movable] - result[movable])
    # Test the common interface once, before duplicating its faces. A wall may
    # cross a distant piece even when neither individual piece intersects itself.
    from igl.copyleft.cgal import remesh_self_intersections

    tri = faces.astype("int64")
    factor = np.zeros(len(points))
    factor[movable] = 1.
    for _ in range(10):
        hits = remesh_self_intersections(result, tri, True, False)[2]
        if not len(hits):
            break
        ids = np.unique(tri[hits.ravel()])
        ids = ids[factor[ids] > 0]
        if not len(ids):
            break
        factor[ids] *= .5
        result[ids] = (result[ids] + points[ids]) * .5
        pinned = ids[factor[ids] < 1./16]
        factor[pinned] = 0.
        result[pinned] = points[pinned]
    if len(hits):
        # The original partition is conforming by construction. Do not keep
        # an unchecked last relaxation, or move the skin to make room for it.
        factor[movable] = 0.
        result = points
    stats.update(limited=int((factor[movable] < 1).sum()), reverted=int((factor[movable] == 0).sum()))
    return result


def _keys(a, n):
    codes = np.zeros(len(a), np.int64)
    for col in np.sort(a, axis=1).T:
        codes = codes * n + col
    return codes


def _bank(tets, tags, points, dim):
    n = len(points[0])
    if len(tets) and n**dim >= 2**63:
        raise ValueError("体网格顶点过多，请降低内部采样密度")
    keys = []
    for idx in combinations(range(4), dim):
        corners = tets[:, idx]
        labels = tags[corners]
        mixed = np.all(np.diff(np.sort(labels, axis=1), axis=1) != 0, axis=1)
        keys.append(_keys(corners[mixed], n))
    codes = np.unique(np.concatenate(keys))
    origin = sum(len(p) for p in points)
    accum = np.zeros((len(codes), 3))
    rest = codes
    for _ in range(dim):
        accum += points[0][rest % n]
        rest = rest // n
    points.append(accum / dim)

    def lookup(*corners):
        sought = _keys(np.column_stack(corners), n)
        loc = np.searchsorted(codes, sought)
        if np.any(loc == len(codes)) or not np.array_equal(codes[loc], sought):
            raise ValueError("无法匹配体网格切边")
        return (origin + loc).astype(np.int32)

    return lookup


def partition(v, tets, boundary, tags):
    """Input boundary faces must point outward. Output positions use shared
    indices until the two sides of every internal interface are separated.
    """
    tags = np.asarray(tags)
    if tags.dtype.kind not in "iu" or tags.shape != (len(v),) or np.min(tags) <= 0 or np.max(tags) > len(v):
        raise ValueError("体网格每个顶点都需要一个正数编号")
    tags = tags.astype(np.int32, copy=False)
    points = [v]
    labels = tags[tets]
    mixed = tets[np.any(labels != labels[:, :1], axis=1)]
    lab = tags[mixed]
    order = np.argsort(lab, axis=1, kind="stable")
    sorted_tets = np.take_along_axis(mixed, order, axis=1)
    sorted_lab = tags[sorted_tets]
    bits = (np.diff(sorted_lab, axis=1) != 0) @ np.array([1, 2, 4], dtype="B")
    edge = _bank(mixed, tags, points, 2)
    joint = _bank(sorted_tets[~np.isin(bits, [1, 2, 4])], tags, points, 3)
    four = sorted_tets[bits == 7]
    middle = sum(len(p) for p in points) + np.arange(len(four), dtype="i")
    points.append(v[four].mean(1))
    verts = np.vstack(points)
    triangles, owners = [], []

    def surface(a, b, c, from_node):
        triangles.append(np.column_stack([a, b, c]))
        owners.append(tags[from_node])

    # Split the exterior without moving the geometric surface.
    l = tags[boundary]
    num = (l[:, 0] != l[:, 1]).astype("B") + (l[:, 0] != l[:, 2]) + (l[:, 1] != l[:, 2])
    a, b, c = boundary[num == 0].T
    surface(a, b, c, a)
    two = boundary[num == 2]
    k = tags[two]
    j = np.argmax((k != np.roll(k, 1, axis=1)) & (k != np.roll(k, -1, axis=1)), axis=1)
    rows = np.arange(len(j))
    a, b, c = two[rows, (j + 1) % 3], two[rows, (j + 2) % 3], two[rows, j]
    ac, bc = edge(a, c), edge(b, c)
    surface(a, b, bc, a)
    surface(a, bc, ac, a)
    surface(ac, bc, c, c)
    three = boundary[num == 3]
    junction = joint(*three.T)
    for j in range(3):
        a, b, c = np.roll(three, j, axis=1).T
        surface(a, edge(a, b), junction, a)
        surface(a, junction, edge(a, c), a)
    exterior = sum(len(tri) for tri in triangles)

    def pair(x, y, a, b, c):
        normal = np.cross(verts[b] - verts[a], verts[c] - verts[a])
        wrong = np.einsum("ij,ij->i", normal, v[y] - v[x]) < 0
        triangles.append(np.column_stack([a, np.where(wrong, c, b), np.where(wrong, b, c)]))
        owners.append(tags[x])
        opposite.append(tags[y])

    def quad(x, y, a, b, c, d):
        pair(x, y, a, b, c)
        pair(x, y, a, c, d)

    opposite = []
    # 1 + 3 and 2 + 2.
    a, b, c, d = np.vstack([sorted_tets[bits == 1], sorted_tets[bits == 4, ::-1]]).T
    pair(a, b, edge(a, b), edge(a, c), edge(a, d))
    a, b, c, d = sorted_tets[bits == 2].T
    quad(a, c, edge(a, c), edge(a, d), edge(b, d), edge(b, c))

    # 2 + 1 + 1. The junction of the three cells runs between face centroids.
    a, b, c, d = np.vstack(
        [sorted_tets[bits == 6], sorted_tets[bits == 3, ::-1], sorted_tets[bits == 5][:, [1, 2, 0, 3]]]
    ).T
    first, last = joint(a, c, d), joint(b, c, d)
    pair(c, d, edge(c, d), first, last)
    for q in (c, d):
        quad(a, q, edge(a, q), edge(b, q), last, first)
    # Four cells meet at the barycentre.
    for i, j in combinations(range(4), 2):
        k, r = sorted({0, 1, 2, 3} - {i, j})
        a, b, c, d = four[:, [i, j, k, r]].T
        quad(a, b, edge(a, b), joint(a, b, c), middle, joint(a, b, d))
    f = np.vstack(triangles).astype(np.int32)
    regions = np.concatenate(owners)
    return verts, f, regions, np.concatenate(opposite), exterior


def each(f, part, peer, n):
    """Yield region id, oriented faces, and their shared face indices."""
    bins = np.r_[part, peer]
    groups = np.argsort(bins, kind="stable")
    steps = np.cumsum(np.bincount(bins))
    for k in range(1, bins.max() + 1):
        ss = groups[steps[k - 1] : steps[k]]
        if not len(ss):
            continue
        ori = np.where(ss < len(f), ss, ss - len(f) + n)
        faces = f[ori].copy()
        faces[ss >= len(f)] = faces[ss >= len(f), ::-1]
        yield k, faces, ori
