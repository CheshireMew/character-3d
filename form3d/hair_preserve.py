"""Rest-preserving split for a painted mesh with a conforming volume partition.

Coordinates are millimetres local to the head. Only interfaces inside the
volume may be faired. Original face IDs, not vertex proximity across a hair
gap, decide which side of the texture atlas a corner belongs to.
"""

from pathlib import Path

import igl
import numpy as np
from scipy.spatial import cKDTree


def norm(v):
    return np.linalg.norm(v, axis=-1)


def face_key(f):
    # Oriented, cyclically invariant. Reverse winding is not a match.
    x = np.take_along_axis(f, (np.argmin(f, axis=1)[:, None] + np.arange(3)) % 3, 1).astype("int64")
    if x.max() >= (1 << 21) or x.min() < 0:
        raise ValueError("Face key out of range")
    return (x[:, 0] << 42) + (x[:, 1] << 21) + x[:, 2]


def lookup(keys, x):
    order = np.argsort(keys)
    idx = order[np.minimum(np.searchsorted(keys[order], x), len(keys) - 1)]
    return np.where(keys[idx] == x, idx, -1)


def correspondence(p, g, v, boundary):
    # Allow only the precision of the mm capture. Never snap a nearby curl.
    ids = np.unique(boundary)
    d, j = cKDTree(p).query(v[ids], workers=4)
    ok = d < 0.000002
    raw = np.full(len(v), -1, "i")
    raw[ids[ok]] = j[ok]
    good = (raw[boundary] >= 0).all(1)
    mapped = np.full(len(boundary), -1, "i")
    mapped[good] = lookup(face_key(g), face_key(raw[boundary[good]]))
    return raw, mapped


def chunks(tri, valid):
    # Groups on the unmatched side only. A disk is exchangeable only if its
    # entire oriented boundary agrees, even when several edges meet nearby.
    ids = np.flatnonzero(valid)
    if not len(ids):
        return {}
    sub = tri[ids].astype("int64")
    _count, cc = igl.facet_components(sub)
    groups = np.argsort(cc, kind="stable")
    sizes = np.bincount(cc)
    out = {}
    for idx in np.split(groups, np.cumsum(sizes)[:-1]):
        t = sub[idx]
        edge = igl.boundary_facets(t)[0]
        if not len(edge):
            continue
        key = tuple(sorted(map(tuple, edge.tolist())))
        out[key] = ids[idx]
    return out


def pristine_islands(p, g, v, boundary, raw, mapped, tag):
    # Tetrahedralization can have simplified flat triangles. Restore the
    # original connectivity wherever the touched patch is wholly on one
    # lock, without moving any cut or trimming any valid face.
    unpaired = np.ones(len(g), bool)
    unpaired[mapped[mapped >= 0]] = False
    original = chunks(g, unpaired)
    proxy = chunks(boundary, mapped < 0)
    rev = np.full(len(p), -1, "i")
    matches = raw >= 0
    rev[raw[matches]] = np.flatnonzero(matches)
    used = np.zeros(len(p), bool)
    used[g[~unpaired]] = True
    sets = []
    for rim, ix in proxy.items():
        k = tag[boundary[ix[0], 0]]
        if np.any(tag[boundary[ix]] != k):
            continue
        pairs = np.asarray(rim)
        if np.any(raw[pairs] < 0):
            continue
        key = tuple(sorted(map(tuple, raw[pairs].tolist())))
        if key not in original:
            continue
        faces = original[key]
        patch = g[faces]
        interior = np.setdiff1d(patch, np.asarray(key))
        if used[interior].any():
            continue
        xyz = p[patch]
        area = norm(np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]))
        if np.min(area / np.maximum(norm(xyz - np.roll(xyz, 1, axis=1)).max(1), 1e-9)) < 0.0003:
            continue
        _, small = np.unique(patch, return_inverse=True)
        small = small.reshape(-1, 3)
        if not igl.is_edge_manifold(small)[0] or not igl.is_vertex_manifold(small).all():
            continue
        sets.append((ix, faces, interior, k))
    return sets, rev


def parent_map(boundary, tag):
    # Mirror the three subdivision cases of hair_solids.partition.
    q = tag[boundary]
    d = (q[:, 0] != q[:, 1]).astype("i") + (q[:, 1] != q[:, 2]) + (q[:, 0] != q[:, 2])
    return np.concatenate([np.tile(np.flatnonzero(d == i), n) for i, n in [(0, 1), (2, 3), (3, 6)]])


class Coverage:
    """Area inherited per source triangle. A child does not cover its whole parent."""

    def __init__(self, points, triangles):
        self.area = igl.doublearea(points, triangles).ravel() * 0.5
        self.fraction = np.zeros(len(triangles))
        if not self.area.sum() > 0:
            raise ValueError("原表面没有有效面积")

    def add(self, parent, weights):
        if not len(parent):
            return
        if parent.min() < 0 or parent.max() >= len(self.area) or weights.shape != (len(parent), 3, 3):
            raise ValueError("外表面来源编号或面角权重无效")
        w = weights.astype(float, copy=False)
        # Signed area ratio in the parent triangle's own barycentric frame.
        u, v = (w[:, 1:, :2] - w[:, :1, :2]).transpose(1, 0, 2)
        ratio = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        if (not np.allclose(w.sum(2), 1, atol=1e-6, rtol=0) or w.min() < -1e-6 or (ratio <= 0).any()):
            raise ValueError("面角越界、退化或反向，无法核对外表面")
        np.add.at(self.fraction, parent, ratio)

    def report(self):
        filled = np.isclose(self.fraction, 1, atol=1e-6, rtol=0)
        over = self.fraction > 1 + 1e-6
        return {
            "direct_area_ratio": min(1., float(self.area @ self.fraction.clip(max=1) / self.area.sum())),
            "complete_faces": int(filled.sum()),
            "partial_faces": int(((self.fraction > 0) & ~filled & ~over).sum()),
            "missing_faces": int((self.fraction == 0).sum()),
            "excess_faces": int(over.sum()),
        }


def load_inputs(base):
    job = base.parent / "nyxie-fusion04-locks"
    original = np.load(job / "hair.npz")
    p = original["v0"].astype(float) - [0, 0, 1550]
    g = original["f0"].astype("int64")
    mesh = np.load(base / "raw.npz")
    v = np.load(base / "fair.npy")
    f, owner, peer, n = mesh["f"], mesh["part"], mesh["peer"], int(mesh["n"])
    boundary = np.load(base / "interior.npz")["f"][:, ::-1].copy()
    tag = np.load(base / "tag.npy")
    return p, g, v, f, owner, peer, n, boundary, tag


def direct_corners(v, tri, parent, reference, raw, source):
    """Corner weights are exact by construction: endpoint, half edge or junction.
    The same point may have distinct texture coordinates on the two faces.
    """
    x = v[tri]
    t = v[parent]
    w = np.zeros((len(tri), 3, 3), "d")
    for i in range(3):
        same = (x == t[:, i, None, :]).all(-1)
        opposite = abs(x - (t[:, (i + 1) % 3, None, :] + t[:, (i + 2) % 3, None, :]) * 0.5).max(2) < 1e-9
        j = np.argmax(source == raw[parent[:, i, None]], axis=1)
        w[np.arange(len(w)), :, j] = np.where(same, 1.0, np.where(opposite, -1.0, 0.0))
    mid = (w < 0).any(2)
    w[mid] = 0.5 * (w[mid] + 1.0)
    w[w.sum(2) == 0] = 1.0 / 3
    if not np.allclose(w @ reference[source], x, atol=0.000004, rtol=0):
        raise ValueError(
            f"Outer cut escaped its parent triangle by {np.max(abs(w @ reference[source] - x))} mm"
        )
    return w


def direct_map(base, p, g, v, f, n, boundary, raw, mapped, parent):
    previous = np.load(base / "surface.npz")
    b = previous["bary"]
    ids = previous["face"]
    outside = previous["outside"]
    match = mapped[parent]
    good = match >= 0
    outside[good] = True
    ids[good] = match[good]
    for i in range(0, n, 85000):
        rows = np.flatnonzero(good[i : i + 85000]) + i
        b[rows] = direct_corners(v, f[rows], boundary[parent[rows]], p, raw, g[ids[rows]])
    ids[~outside] = -1
    return ids, b, good


def collisions(v, f):
    from igl.copyleft.cgal import remesh_self_intersections

    return remesh_self_intersections(v.astype("d"), f.astype("int64"), True, False)[2]


def defects(v, opened, f):
    bad = []
    for x in (v, opened):
        hits = collisions(x, f)
        if len(hits):
            bad.extend(hits.ravel())
    return np.asarray(bad, "i")


def quantized_local(points, center):
    # Pairs of cut faces use identical float positions on both objects.
    return (np.rint(points * (2**25 / 1000)) / 2**25).astype("f") - center


def combine(base, target):
    from .hair_solids import each

    p, g, v, f, owner, peer, n, boundary, tag = load_inputs(base)
    raw, mapped = correspondence(p, g, v, boundary)
    sets, rev = pristine_islands(p, g, v, boundary, raw, mapped, tag)
    parent = parent_map(boundary, tag)
    assert len(parent) == n
    src, bary, good = direct_map(base, p, g, v, f, n, boundary, raw, mapped, parent)
    print("Provenance", sum(good), "direct cut faces,", len(sets), "recoverable islands", flush=True)
    # Pin all healthy external triangles. The partition already has the
    # inward-facing walls of the two regions in opposite winding.
    old = np.load(base / "deform.npz")
    power = old["power"]
    centers = (np.round(old["centers"] * 0.001 * 128) / 128).astype("f")
    move = old["delta"]
    assignment = np.full(len(boundary), -1, "i")
    pieces = {}
    extra = [np.empty(0, "i")]
    count = len(v)
    for j, (ix, faces, interior, k) in enumerate(sets):
        assignment[ix] = j
        pieces.setdefault(k, []).append((j, faces))
        rev[interior] = count + np.arange(len(interior))
        extra.append(interior)
        count += len(interior)
    extra = np.concatenate(extra)
    # Newly recovered points inherit only the *spread* displacement.
    # At rest their exact coordinates come directly from the original.
    dist, near = cKDTree(v).query(p[extra], k=4)
    w = 1.0 / np.maximum(dist, 1e-7) ** 2
    power = np.r_[power, (w * power[near]).sum(1) / w.sum(1)]
    v = np.vstack((v, p[extra]))
    raw = np.r_[raw, extra].astype("i")
    marker = np.r_[assignment[parent], np.full(len(f) - n, -1, "i")]
    src = np.r_[src, np.full(len(f) - n, -1, "i")]
    cls = np.r_[good.astype("i"), np.zeros(len(f) - n, "i")]
    cls[src < 0] = -1
    coverage = Coverage(p, g)
    result = {}
    defects_count = 0
    copied = 0
    for k, tris, rows in each(f, owner, peer, n):
        chosen = pieces.get(k, [])
        for trial in range(5):
            keep = ~np.isin(marker[rows], np.array([x[0] for x in chosen], int))
            ids = rows[keep]
            replacement = np.concatenate([np.empty(0, "i")] + [x[1] for x in chosen])
            fix = np.concatenate([np.full(len(ids), -1, "i")] + [np.full(len(y), x, "i") for x, y in chosen])
            face = np.vstack((tris[keep], rev[g[replacement]]))
            if face.min() < 0:
                raise ValueError("Invalid rim in lock " + str(k))
            # Coordinates of a recovered interior vertex are private to its patch.
            pts, local = np.unique(face, return_inverse=True)
            local = local.reshape(-1, 3).astype("int64")
            points = v[pts]
            stretch = (points - [0, -15, -30]) * [0.097, 0.105, 0.075]
            spread = points + stretch + power[pts, None] * (move[k] - stretch)
            rest = quantized_local(points, centers[k])
            opened = quantized_local(spread, centers[k])
            wrong = defects(rest, opened, local)
            if not len(wrong):
                break
            drop = np.unique(fix[wrong])
            drop = drop[drop >= 0]
            if not len(drop):
                raise ValueError(f"Overlapping internal cuts in panel {k} at {wrong[:8]}")
            chosen = [it for it in chosen if it[0] not in drop]
            defects_count += len(drop)
        else:
            raise ValueError(f"Unresolved cuts in {k}")
        if (
            len(igl.boundary_facets(local)[0])
            or not igl.is_edge_manifold(local)[0]
            or not igl.is_vertex_manifold(local).all()
            or igl.facet_components(local)[0] != 1
        ):
            raise ValueError(f"Invalid topology for panel {k}")
        a, b, c = rest.astype("d")[local].transpose(1, 0, 2)
        volume = np.sum(a * np.cross(b, c)) / 6 * 1.0e9
        if volume <= 0:
            raise ValueError("Reversed panel")
        ref = np.r_[src[ids], replacement]
        status = np.r_[cls[ids], np.ones(len(replacement), "i")]
        direct = status == 1
        weight = np.zeros((len(local), 3, 3), "f")
        j = np.flatnonzero(ids < n)
        weight[j] = bary[ids[j]]
        weight[len(ids) :] = np.eye(3)
        coverage.add(ref[direct], weight[direct])
        copied += len(replacement)
        lock = {
            "v": rest,
            "o": opened,
            "f": local.astype("i"),
            "c": centers[k],
            "src": ref,
            "b": weight,
            "case": status.astype("b"),
            "idx": raw[pts],
            "vol": np.array(volume),
        }
        for field, value in lock.items():
            result[f"{field}{k}"] = value
        if k % 25 == 0:
            print("passed", k, flush=True)
    print(
        "restored",
        copied,
        "excluded",
        defects_count,
        "original surface",
        coverage.report(),
        flush=True,
    )
    np.savez_compressed(target, **result)


if __name__ == "__main__":
    import sys

    combine(Path(sys.argv[1]), Path(sys.argv[2]))
