"""Inter-lock contacts. Broad phase on loft cells, narrow phase on the actual triangles."""


import numpy as np


from .contact_scan import EPS as EPS, Scan as Scan, cells as cells, candidates as candidates, vertices as vertices, edges as edges, inside as inside, scan as scan, summarize as summarize, changes as changes


def line_contacts(locks, points, gap_mm, stiffness=.0015):
    """Closest segments for centre lines without lofts. Respect Form3D's
    root-merge and parallel-fit policies and reuse the common contact penalty.
    """
    from types import SimpleNamespace
    from scipy.spatial import cKDTree
    from .relations import Relations, MERGE, FIT
    from .packing import penalty
    from .hair.geometry import unit, length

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
