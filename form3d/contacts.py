"""Inter-lock contacts. Broad phase on loft cells, narrow phase on the actual triangles."""
from dataclasses import dataclass

import numpy as np

from scripts.hairlab.geometry import clearance

EPS = 1e-5


@dataclass
class Scan:
    inside: dict   # (source, obstacle) -> vertex indices, depths to closest triangle
    edges: dict    # extra pairs seen only by an open edge crossing a face
    scalp: dict    # radial depths on HairLab's measured head

    def peaks(self):
        peaks = {pair: 0. for pair in self.edges}
        for keys, (_, depth) in self.inside.items():
            pair = tuple(sorted(keys))
            peaks[pair] = max(peaks.get(pair, 0.), float(depth.max()))
        return peaks

    def location(self, parts, pair):
        if pair in self.edges:
            return self.edges[pair]
        hits = []
        for key in (pair, pair[::-1]):
            if key in self.inside:
                ids, depth = self.inside[key]
                i = depth.argmax()
                hits.append((depth[i], parts[key[0]].v[ids[i]]))
        return max(hits, key=lambda row: row[0])[1]


def cells(part):
    s = part.origin["sides"]
    rings = part.v[:-2].reshape(-1, s, 3)
    lo, hi = rings.min(1), rings.max(1)
    # The last cap can be a pointed tip away from the plane of the last ring.
    lo = np.vstack([part.v[-2], lo, part.v[-1]])
    hi = np.vstack([part.v[-2], hi, part.v[-1]])
    return np.minimum(lo[:-1], lo[1:]), np.maximum(hi[:-1], hi[1:])


def candidates(parts, affected):
    """Yield overlapping source cell IDs for each destination. Includes both cap fans."""
    boxes = [cells(p) for p in parts]
    owner = np.repeat(np.arange(len(parts)), [len(b[0]) for b in boxes])
    local = np.concatenate([np.arange(len(b[0])) for b in boxes])
    moving = np.array([p.name in affected for p in parts])
    low, high = (np.vstack(row) for row in zip(*boxes))
    for j, target in enumerate(parts):
        a, b = target.bounds
        possible = (owner != j) & (moving[j] | moving[owner])
        for d in (2, 0, 1):
            possible &= (high[:, d] >= a[d]) & (low[:, d] <= b[d])
        ids = np.flatnonzero(possible)
        if not ids.size:
            continue
        # Use the sparsest dimension first, then cull in the other two.
        lo, hi = boxes[j]
        d, e, f = np.argsort(b-a)[::-1]
        x, y = np.nonzero((low[ids, d, None] <= hi[:, d]) & (high[ids, d, None] >= lo[:, d]))
        x = ids[x]
        for axis in (e, f):
            keep = (low[x, axis] <= hi[y, axis]) & (high[x, axis] >= lo[y, axis])
            x, y = x[keep], y[keep]
        if not x.size:
            continue
        hits = np.unique(x)
        for group in np.split(hits, 1+np.flatnonzero(np.diff(owner[hits]))):
            yield parts[owner[group[0]]], target, local[group]


def vertices(part, ids):
    s, end = part.origin["sides"], len(part.v)-2
    rings = np.unique(np.r_[ids-1, ids])
    actual = rings[(rings >= 0) & (rings < end//s)]
    indices = (actual[:, None]*s+np.arange(s)).ravel()
    if rings[0] < 0:
        indices = np.append(indices, end)
    if rings[-1] == end//s:
        indices = np.append(indices, end+1)
    return indices


def edges(part, ids, with_indices=False):
    """All three edge families, including the diagonals used in loft()."""
    s, end = part.origin["sides"], len(part.v)-2
    count = end//s
    middle = ids[(ids > 0) & (ids < count)]
    a = ((middle-1)[:, None]*s+np.arange(s)).ravel()
    b = np.where(a%s == s-1, a+1-s, a+1)
    starts, ends = [a, a, a, a+s], [a+s, b+s, b, b+s]
    for cell, start, pole in ((0, 0, end), (count, end-s, end+1)):
        if cell in ids:
            ring = start+np.arange(s)
            starts.extend([ring, ring])
            ends.extend([np.roll(ring, -1), np.full(s, pole)])
    start,end = np.concatenate(starts),np.concatenate(ends)
    if with_indices:
        return start,end
    return part.v[start], part.v[end]


def inside(target, q):
    # Odd parity is independent of the triangle winding. The ray is intentionally
    # skew to avoid the repeated principal directions on a loft.
    direction = np.broadcast_to([.379181, -.751317, .540398], q.shape).copy()
    hits = target.tree.intersect_ray(target.v, target.f, q, direction)
    odd = np.fromiter((len(row)%2 for row in hits), np.bool_, len(hits))
    keep = np.flatnonzero(odd)
    if not len(keep):
        return keep, np.empty(0)
    dist = np.sqrt(target.tree.squared_distance(target.v, target.f, q[keep])[0])
    return keep[dist > EPS], dist[dist > EPS]


def scan(parts, head, affected=None):
    result = Scan({}, {}, {})
    affected = set(parts) if affected is None else set(affected)
    possible = {}
    for source, target, cells_ in candidates(list(parts.values()), affected):
        a, b = source.name, target.name
        possible[a, b] = cells_
        ids = vertices(source, cells_)
        low, high = target.bounds
        q = source.v[ids]
        ids = ids[((q >= low) & (q <= high)).all(1)]
        if len(ids):
            keep, depth = inside(target, source.v[ids])
            if len(keep):
                result.inside[a, b] = ids[keep], depth
    # Two thin pieces can cross even if *none* of their vertices is enclosed.
    # Test both edge directions against the opposite faces in these cases.
    seen = set(result.peaks())
    for (a, b), cell_ids in possible.items():
        pair = tuple(sorted((a, b)))
        if pair in seen:
            continue
        start, end = edges(parts[a], cell_ids)
        target = parts[b]
        delta = end-start
        face, t, _ = target.tree.intersect_ray_first(target.v, target.f, start, delta)
        crossing = np.flatnonzero((face >= 0) & (t > EPS) & (t < 1-EPS))
        if len(crossing):
            i = crossing[0]
            result.edges[pair] = start[i]+t[i]*delta[i]
            seen.add(pair)
    for name in affected:
        gap, _ = clearance(head, parts[name].v)
        ids = np.flatnonzero(gap < -EPS)
        if len(ids):
            result.scalp[name] = ids, -gap[ids]
    return result


def summarize(data, threshold):
    peaks = data.peaks()
    return dict(pairs=len(peaks), edge_only=len(data.edges),
                pairs_over_threshold=sum(v > threshold for v in peaks.values()),
                samples=sum(len(x) for x, _ in data.inside.values()),
                peak_mm=round(max(peaks.values(), default=0.), 5),
                scalp_locks=len(data.scalp),
                scalp_peak_mm=round(max((float(v.max()) for _, v in data.scalp.values()), default=0.), 5))


def changes(before, after, threshold):
    x, y = before.peaks(), after.peaks()
    common = set(x) & set(y)
    def rows(pairs):
        return [dict(parts=list(pair), before_mm=round(x.get(pair, 0.), 5),
                     after_mm=round(y.get(pair, 0.), 5)) for pair in
                sorted(pairs, key=lambda p: (-abs(y.get(p, 0.)-x.get(p, 0.)), p))]
    return dict(threshold_mm=threshold, before=summarize(before, threshold), after=summarize(after, threshold),
                new=rows(y.keys()-x.keys()), removed=rows(x.keys()-y.keys()),
                deeper=rows(p for p in common if y[p]-x[p] > threshold),
                shallower=rows(p for p in common if x[p]-y[p] > threshold),
                scalp_new=sorted(after.scalp.keys()-before.scalp.keys()))


def line_contacts(locks, points, gap_mm, stiffness=.0015):
    """Closest segments for centre lines without lofts. Respect Form3D's
    root-merge and parallel-fit policies and reuse the common contact penalty.
    """
    from types import SimpleNamespace
    from scipy.spatial import cKDTree
    from .relations import Relations, MERGE, FIT
    from .packing import penalty
    from scripts.hairlab.geometry import unit, length

    n = points.shape[1]
    keys = [x.key for x in locks]
    parts = {k: SimpleNamespace(guide=p, origin=dict(parent='',group=x.group))
             for k,x,p in zip(keys,locks,points)}
    policy = Relations(parts, {'recipe':{}})
    a = points[:,:-1].reshape(-1,3)
    v = np.diff(points,axis=1).reshape(-1,3)
    mid = a+.5*v
    i,j = cKDTree(mid).query_pairs(length(v).max()+gap_mm+1., output_type='ndarray').T
    use = i//(n-1) != j//(n-1)
    i,j = i[use],j[use]
    def dot(x,y):
        return np.einsum('ij,ij->i',x,y)
    u,w,r = v[i],v[j],a[i]-a[j]
    aa,bb,cc,dd,ee = dot(u,u),dot(u,w),dot(w,w),dot(u,r),dot(w,r)
    # Closest points for finite segments, including parallel and end cases.
    s = np.clip((bb*ee-cc*dd)/np.maximum(1e-10,aa*cc-bb*bb),0,1)
    t = np.clip((ee+bb*s)/cc,0,1)
    s = np.clip((bb*t-dd)/aa,0,1)
    diff = r + u*s[:,None]-w*t[:,None]
    near = np.flatnonzero(length(diff)<gap_mm+.75)
    kinds = np.zeros(len(near),int)
    pairs = np.column_stack((i[near]//(n-1),j[near]//(n-1)))
    for pair in np.unique(pairs,axis=0):
        m = np.flatnonzero((pairs==pair).all(1))
        z = near[m]
        kinds[m] = policy.classify(keys[pair[0]],i[z]%(n-1),keys[pair[1]],j[z]%(n-1))
    live = kinds!=MERGE
    ids = near[live]
    required = gap_mm*np.where(kinds[live]==FIT,.52,1.)
    direction = unit(diff[ids])
    degenerate = length(diff[ids]) < 1.e-7
    direction[degenerate] = unit(np.cross(u[ids[degenerate]],w[ids[degenerate]]))
    ij = np.column_stack((i[ids],j[ids]))
    ij += ij//(n-1)
    frac = np.stack([s[ids],t[ids]],axis=1)[...,None]
    coeffs = np.zeros((len(ids),10))
    coeffs[:,:3],coeffs[:,5:8] = -direction,direction
    weights = np.full(len(ids),stiffness)
    both = np.arange(2*len(ids)).reshape(-1,2)
    samples = np.zeros((len(ids)*2,5))
    def forces(p):
        q = p.reshape(-1,3)
        samples[:,:3] = ((1-frac)*q[ij] + frac*q[ij+1]).reshape(-1,3)
        value,grad = penalty(samples,both,coeffs,required,weights)
        grad = grad[:,:3].reshape(-1,2,3)
        reaction = np.zeros_like(q)
        np.add.at(reaction, ij, grad*(1-frac))
        np.add.at(reaction, ij+1, grad*frac)
        # packing.penalty returns squared work and the force of half that work.
        return .5*value, reaction.reshape(p.shape)
    distances = length(diff[ids])
    return forces, dict(active=int((distances<required-.01).sum()),
                        closest_mm=float(distances.min(initial=gap_mm)),
                        shortfall_mm=float((required-distances).max(initial=0.)))

