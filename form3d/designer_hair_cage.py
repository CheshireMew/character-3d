"""Quad-dominant control cages, Catmull-Clark and projected layer clearance."""

import igl
import numpy as np
from scipy.spatial import cKDTree

from .geometry import Part, basis
from .validation import Problem, require
from .hair.forked import ControlNet
from .hair.geometry import length, unit
from .hair.surface_constraints import check_faces
from .hair_flow import volume


def faces(net):
    q = net.quads
    return np.vstack((q[:, [0, 1, 2]], q[:, [0, 2, 3]], net.triangles)).astype(np.int64)


def weld_roots(a, b, level):
    """Remove the two end caps, identify corresponding ring vertices and
    reverse the mirrored winding. Preserve each side's tip and face indices."""
    r, s = a.root, b.root
    require(len(r) == len(s) and len(r) > 2, "发根截面不匹配")
    require(
        np.max(abs(a.vertices[r, 0])) <= 3 and np.max(abs(b.vertices[s, 0])) <= 3,
        "拼接的左右发根必须在中线 3 毫米内",
    )
    keep = np.ones(len(b.vertices), bool)
    keep[s] = False
    ix = np.empty(len(keep), int)
    ix[s] = r
    ix[keep] = len(a.vertices) + np.arange(keep.sum())
    v = np.vstack((a.vertices, b.vertices[keep]))
    v[r] = (a.vertices[r] + b.vertices[s]) / 2
    v[r, 0] = 0
    qa = a.quads[~np.isin(a.quads, r).all(axis=1)]
    qb = b.quads[~np.isin(b.quads, s).all(axis=1)]
    require(len(qa) < len(a.quads) and len(qb) < len(b.quads), "未找到可拼接的根面")
    # Keep the original 0-2 diagonal on non-planar mirror quads.
    q = np.vstack((qa, ix[qb[:, [0, 3, 2, 1]]]))
    tri = np.vstack((a.triangles, ix[b.triangles[:, ::-1]]))
    joined = ControlNet(
        v,
        q,
        tri,
        r.copy(),
        a.forks + [ix[k] for k in b.forks],
        a.tails + [(ix[g], ix[p]) for g, p in b.tails],
        a.splits + [[ix[branch] for branch in pair] for pair in b.splits],
        np.vstack((a.uv, b.uv[keep])),
    )
    # faces() emits two blocks of triangles for quads. Subdivision emits
    # four quads per quad, followed by three quads per triangular pole.
    left = np.arange(len(q)) < len(qa)
    caps = np.arange(len(tri)) < len(a.triangles)
    if level:
        mask = np.tile(np.r_[left.repeat(4), caps.repeat(3)], 2)
    else:
        mask = np.r_[left, left, caps]
    return joined, mask


def subdivide(net, *, joined=False):
    """One closed Catmull-Clark step, including extraordinary fork vertices."""
    v, q, tr = net.vertices, net.quads, net.triangles
    n = len(v)
    face = np.vstack((v[q].mean(1), v[tr].mean(1)))

    def edges(ids):
        return np.stack((ids, np.roll(ids, -1, axis=1)), axis=2).reshape(-1, 2)

    raw = np.vstack((edges(q), edges(tr)))
    owner = np.repeat(np.arange(len(face)), np.repeat([4, 3], [len(q), len(tr)]))
    links, ix, counts = np.unique(
        np.sort(raw, axis=1), axis=0, return_inverse=True, return_counts=True
    )
    ix = ix.ravel()
    require((counts == 2).all(), "控制网格存在开边或重复边")
    mid = v[links].mean(1)
    edge = 2 * mid
    np.add.at(edge, ix, face[owner])
    edge *= 0.25
    degree = np.bincount(raw[:, 0], minlength=n)[:, None]
    moved = np.zeros_like(v)
    np.add.at(moved, raw[:, 0], face[owner] + 2 * mid[ix])
    moved = (moved / degree + (degree - 3) * v) / degree
    pins = np.r_[net.root, [p for _, p in net.tails]].astype(int)
    if joined:
        # This ring is interior after welding. Fair both sides of it like
        # the adjacent rings instead of pinning alternating points.
        pins = pins[len(net.root) :]
    moved[pins] = v[pins]
    uv = None
    if net.uv is not None:
        uv = np.vstack(
            (net.uv, net.uv[links].mean(1), net.uv[q].mean(1), net.uv[tr].mean(1))
        )
    ids = n + ix
    prev = np.r_[
        np.roll(ids[: q.size].reshape(q.shape), 1, axis=1).ravel(),
        np.roll(ids[q.size :].reshape(tr.shape), 1, axis=1).ravel(),
    ]
    quads = np.c_[raw[:, 0], ids, owner + n + len(edge), prev]
    # Keep the full subdivision of the terminal strips, not just the two rails.
    edge_id = {tuple(e): n + i for i, e in enumerate(links)}
    face_id = {tuple(sorted(poly)): n + len(edge) + i for i, poly in enumerate(q)}

    def between(a, b):
        return edge_id[min(a, b), max(a, b)]

    def row_strip(grid):
        r, w = grid.shape
        out = np.empty((2 * r - 1, 2 * w - 1), int)
        out[::2, ::2] = grid
        for i in range(r):
            for j in range(w):
                if j + 1 < w:
                    out[2 * i, 2 * j + 1] = between(grid[i, j], grid[i, j + 1])
                if i + 1 < r:
                    out[2 * i + 1, 2 * j] = between(grid[i, j], grid[i + 1, j])
                    if j + 1 < w:
                        out[2 * i + 1, 2 * j + 1] = face_id[
                            tuple(sorted(grid[i : i + 2, j : j + 2].ravel()))
                        ]
        return out

    tails = [
        (np.stack([row_strip(x) for x in g.transpose(1, 0, 2)], axis=1), p)
        for g, p in net.tails
    ]
    return ControlNet(
        np.vstack((moved, edge, face)),
        quads,
        np.empty((0, 3), int),
        net.root,
        net.forks,
        tails,
        net.splits,
        uv,
    )


def taper(net, minimum, smooth=False):
    """Pin each pole. Redistribute tight bends and take width only from its parent."""
    v = net.vertices
    stats = []
    for grid, pole in net.tails:
        # A lock without a split may still broaden from root to belly.
        section = v[grid].mean(1)
        diam = length(section[:, -1] - section[:, 0])
        start = 0 if net.forks else int(np.argmax(diam))
        require(
            diam[start] >= minimum,
            f"开叉处只有 {diam[start]:.2f} mm，请提前开叉或加宽截面",
        )
        idx = grid[start:]
        width = diam[start:]
        c = section[start:][:, [0, -1]].mean(1)
        path = np.vstack((c, v[pole]))
        if smooth and len(path) > 3:
            # Discrete bending energy, with fixed cut and tip. This also
            # distributes a last-row hook upstream along the same strand.
            d = np.diff(np.eye(len(path)), n=2, axis=0)
            k = d.T @ d
            weight = np.clip(len(path) * 0.085, 0.25, 2.5) ** 4
            change = np.linalg.solve(
                np.eye(len(c) - 1) + weight * k[1:-1, 1:-1], -weight * (k @ path)[1:-1]
            )
            v[idx[1:]] += change[:, None, None]
            path[1:-1] += change
        # Limit by both the preceding section and a smooth cone envelope.
        u = np.arange(len(width)) / len(width)
        bounded = np.minimum.accumulate(np.minimum(width, width[0] * (1 - u**2)))
        ratio = bounded / np.maximum(width, 1e-10)
        centers = path[:-1, None, None]
        v[idx] = centers + (v[idx] - centers) * ratio[:, None, None, None]
        direction = unit(np.diff(path, axis=0))
        angle = np.degrees(
            np.arccos(np.clip((direction[1:] * direction[:-1]).sum(1), -1, 1))
        )
        stats.append(
            {
                "splitWidth": round(float(width[0]), 3),
                "maxTurn": round(float(angle.max(initial=0)), 2),
            }
        )
    return stats


def smooth_folds(net, minimum):
    """Only relax a folded neighbourhood. Keep the outline poles fixed."""
    from igl.copyleft.cgal import remesh_self_intersections

    v = net.vertices
    f = faces(net)
    rest = v.copy()
    pins = np.r_[net.root, [p for _, p in net.tails]].astype(int)
    graph = None
    for _ in range(9):
        hits = remesh_self_intersections(v, f, True, False)[2]
        if not len(hits):
            break
        if graph is None:
            graph = igl.adjacency_matrix(f).astype(float).tocsr()
            degree = np.asarray(graph.sum(axis=1)).ravel()
        active = np.zeros(len(v), bool)
        active[f[hits].ravel()] = True
        weight = 0.09 * ((graph @ active.astype(float)) > 0) + 0.25 * active
        weight[pins] = 0
        shift = (graph @ v) / degree[:, None] - v
        delta = v - rest + weight[:, None] * shift
        v[:] = rest + delta / np.maximum(1, length(delta)[:, None] / 1.65)
        taper(net, minimum)
    return float(length(v - rest).max())


def part_of(net, name):
    v = net.vertices
    f = faces(net)
    if volume(v, f) < 0:
        f = f[:, ::-1].copy()
    require(
        igl.is_edge_manifold(f)[0]
        and igl.is_vertex_manifold(f).all()
        and not len(igl.boundary_facets(f)[0])
        and igl.facet_components(f)[0] == 1
        and volume(v, f) > 0,
        f"{name} 发面未闭合",
    )
    # Part owns an immutable snapshot. Keep the control cage editable for
    # another contact projection when the subdivided surfaces still overlap.
    part = Part("hair." + name, v.copy(), f)
    try:
        check_faces(part)
    except Problem as exc:
        if "faces" in exc.details:
            pair = f[np.asarray(exc.details["faces"]).ravel()]
            at = v[pair].mean((0, 1)).round(2).tolist()
            raise Problem("surface", f"{exc}，交叉位于 {at} mm", location=at) from exc
        raise
    return part


def root_gap(net, others, normal, *, local=False):
    """Smallest signed distance along the view ray to the scalp or underlying panel."""
    if not others:
        return None
    v = net.vertices[net.root]
    start = max((p.v @ normal).max() for p in others) + 1
    at = v @ normal
    origins = np.ascontiguousarray(v + (start - at[:, None]) * normal)
    if local:
        # All surface roots share a horizontal cap. A ray exactly in that
        # plane can miss the previous layer and seat on the scalp behind it.
        origins[:, 2] -= 1e-5
    rays = np.tile(-normal, (len(v), 1))
    gap = np.inf
    for p in others:
        hit, dist, _ = p.tree.intersect_ray_first(p.v, p.f, origins, rays)
        gap = min(gap, np.min(np.where(hit >= 0, at - (start - dist), np.inf)))
    return float(gap) if np.isfinite(gap) else None


def seat_root(net, others, normal, target, *, local=False):
    """Blend the inlet toward its support without changing projected X and Y."""
    gap = root_gap(net, others, normal, local=local)
    require(gap is not None, "发根没有投影到支撑面上，请调整起点或视角")
    shift = target - gap
    v = net.vertices
    distance = length(v - v[net.root].mean(0))
    radius = max(24.0, min(60.0, abs(shift) * 3.5))
    if local:
        # Adjacent locks can part immediately. Do not drag the second
        # shoulder through its neighbour when seating the common inlet.
        radius = 11.0
    t = np.clip(distance / radius, 0, 1)
    weight = 1 - t * t * (3 - 2 * t)
    weight[net.root] = 1
    v += weight[:, None] * shift * normal


def layer(net, others, view, clearance, *, spread=13):
    """Lift a smooth region towards the camera, leaving its drawing fixed."""
    if not others:
        return 0.0
    right, up, normal = basis(view)
    v = net.vertices
    f = faces(net)
    samples = np.vstack((v, v[f].mean(1)))
    start = max((p.v @ normal).max() for p in others) + 1
    at = samples @ normal
    origins = np.ascontiguousarray(samples + (start - at[:, None]) * normal)
    rays = np.tile(-normal, (len(samples), 1))
    delta = np.zeros(len(at))
    for p in others:
        hit, dist, _ = p.tree.intersect_ray_first(p.v, p.f, origins, rays)
        delta = np.maximum(delta, np.where(hit >= 0, start - dist + clearance - at, 0))
    hot = delta > 0.0001
    if not hot.any():
        return 0.0
    plane = samples @ np.array([right, up]).T
    # A smooth upper envelope of clearance requirements handles depth
    # discontinuities at the boundary of an overlapping lock.
    xy = plane[hot]
    amount = delta[hot]
    tree = cKDTree(xy)
    lift = np.zeros(len(v))
    for i, near in enumerate(tree.query_ball_point(plane[: len(v)], 42)):
        if near:
            lift[i] = np.max(
                amount[near]
                * np.exp(-np.sum((xy[near] - plane[i]) ** 2, axis=1) / (2 * spread**2))
            )
    v += lift[:, None] * normal
    return float(lift.max())


class ContactIndex:
    """Conservative broad phase for one solve. A cell hit still requires CGAL."""

    def __init__(self):
        self.entries = {}

    def cells(self, part):
        key = part.name
        if key in self.entries and self.entries[key][0] is part:
            return self.entries[key][1]
        # Insert the whole triangle box, including both sides of grid boundaries.
        # Arbitrarily long artist guides fall back to the original exact query.
        box = np.floor(part.v / 6).astype(np.int64)[part.f]
        lo = box.min(axis=1)
        spans = box.max(axis=1) - lo + 1
        data = None
        if spans.max() <= 64 and (n := spans.prod(axis=1)).sum() <= 500000:
            ids = np.repeat(np.arange(len(n)), n)
            i = np.arange(len(ids)) - (n.cumsum() - n)[ids]
            x, y, z = lo[ids].T
            dx, dy, _ = spans[ids].T
            codes = (
                x + i % dx + ((y + i // dx % dy) << 20) + ((z + i // (dx * dy)) << 40)
            )
            unique, inverse = np.unique(codes, return_inverse=True)
            data = unique, inverse.ravel(), ids
        self.entries[key] = part, data
        return data

    def __call__(self, a, b):
        if np.any(a.bounds[1] < b.bounds[0]) or np.any(b.bounds[1] < a.bounds[0]):
            return np.empty((0, 3))
        p, q = self.cells(a), self.cells(b)
        if p is None or q is None:
            return contact_points(a, b)
        _, ia, ib = np.intersect1d(p[0], q[0], assume_unique=True, return_indices=True)
        if not len(ia):
            return np.empty((0, 3))

        def subset(part, grid, common):
            keys, inverse, faces_in_cells = grid
            shared = np.zeros(len(keys), bool)
            shared[common] = True
            return part.f[np.unique(faces_in_cells[shared[inverse]])]

        return contact_points(a, b, subset(a, p, ia), subset(b, q, ib))


def contact_points(a, b, af=None, bf=None):
    from igl.copyleft.cgal import intersect_other

    if np.any(a.bounds[1] < b.bounds[0]) or np.any(b.bounds[1] < a.bounds[0]):
        return np.empty((0, 3))
    af = a.f if af is None else af
    bf = b.f if bf is None else bf
    pairs = intersect_other(a.v, af, b.v, bf, True, False)[0]
    if not len(pairs):
        return np.empty((0, 3))
    return a.v[af[np.unique(pairs[:, 0])]].mean(1)


def clear_contacts(net, contacts, normal, seated, *, local=False):
    """Spread corrections around the actual contacts, with a soft root pin."""
    v = net.vertices
    distance = cKDTree(contacts).query(v)[0]
    w = np.exp(-0.5 * (distance / 22) ** 2)
    if seated:
        d = cKDTree(v[net.root]).query(v)[0]
        if local:
            # Soften the pin only if the contact itself reaches the inlet.
            near = distance[net.root].min()
            strength = 0.92 - 0.62 * np.exp(-0.5 * (near / 4) ** 2)
            w *= 1 - strength * np.exp(-0.5 * (d / 5) ** 2)
        else:
            w *= 1 - 0.68 * np.exp(-0.5 * (d / 11) ** 2)
    offset = 0.85 * w
    v += offset[:, None] * normal
    return float(offset.max())
