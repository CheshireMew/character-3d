"""Physical XY cuts. A projected span is not a contact distance."""
import numpy as np

from ..validation import require
from ..cross_sections import levels


def cut(part,z):
    # Half open at an exact vertex. Skip isolated points and zero-length edges.
    tri = part.v[part.f]
    high = tri[:,:,2] > z
    tri = tri[high.any(1) & ~high.all(1)]
    nxt = np.roll(tri,-1,axis=1)
    cross = (tri[:,:,2]>z) != (nxt[:,:,2]>z)
    a,b = tri[cross],nxt[cross]
    xy = a[:,:2] + (b-a)[:,:2]*((z-a[:,2])/(b[:,2]-a[:,2]))[:,None]
    s = xy.reshape(-1,2,2)
    return s[np.linalg.norm(s[:,0]-s[:,1],axis=1)>1.e-9]


def intervals(segments,axis):
    spans = []
    for lo,hi in sorted(np.sort(segments[:,:,axis],axis=1).tolist()):
        if spans and spans[-1][1]>=lo-1e-9:
            spans[-1][1]=max(spans[-1][1],hi)
        else:
            spans.append([lo,hi])
    return spans


def overlap(a,b,axis):
    return sum(max(0,min(h,k)-max(l,j)) for l,h in intervals(a,axis)
               for j,k in intervals(b,axis))


def cross(a,b):
    return a[...,0]*b[...,1]-a[...,1]*b[...,0]


def witness(a,b):
    # Check for intersections inside both segments, then test endpoints against
    # segments in both directions. Bound temporary memory for dense snapshots.
    best = (float("inf"),None,None)
    for reverse,(u,v) in enumerate(((a,b),(b,a))):
        start = v[:,0]
        d = v[:,1]-start
        step = max(1,100000//len(v))
        for offset in range(0,len(u),step):
            chunk = u[offset:offset+step]
            p = chunk[:,0,None]
            r = chunk[:,1,None]-p
            if not reverse:
                den = cross(r,d)
                valid = abs(den)>1e-14
                den = np.where(valid,den,1.)
                t = cross(start-p,d)/den
                s = cross(start-p,r)/den
                i,j = np.where(valid & (t>=0)&(t<=1)&(s>=0)&(s<=1))
                if len(i):
                    hit = p[i[0],0]+r[i[0],0]*t[i[0],j[0]]
                    return 0.,hit,hit
            for pt in (p,p+r):
                param = np.clip(((pt-start)*d).sum(-1)/(d*d).sum(-1),0,1)
                q = start+param[...,None]*d
                distances = ((pt-q)**2).sum(-1)
                i,j = np.unravel_index(distances.argmin(),distances.shape)
                if distances[i,j]<best[0]:
                    pair = (pt[i,0],q[i,j])
                    best = (distances[i,j],*(pair[::-1] if reverse else pair))
    return float(np.sqrt(best[0])),best[1],best[2]


def closed(s):
    _,counts=np.unique(s.reshape(-1,2).round(7),axis=0,return_counts=True)
    return bool((counts==2).all())


def inside(p,s):
    a,b=s[:,0],s[:,1]
    k=(a[:,1]>p[1])!=(b[:,1]>p[1])
    a,b=a[k],b[k]
    return bool(np.count_nonzero(a[:,0]+(p[1]-a[:,1])*(b[:,0]-a[:,0])/(b[:,1]-a[:,1])>p[0])%2)


def measure(first,second,z):
    a,b = cut(first,z),cut(second,z)
    row = dict(z_mm=float(z),segments=[len(a),len(b)])
    if not len(a) or not len(b):
        return dict(row,state="miss")
    distance,p,q = witness(a,b)
    loops = [closed(a),closed(b)]
    if distance<1e-7:
        state = "touch_or_cross"
    elif not all(loops):
        state = "open"
    elif any(inside(x,b) for x in a[:,0]) or any(inside(x,a) for x in b[:,0]):
        state = "nested"
    else:
        state = "apart"
    return dict(row,state=state,closed=loops,edge_distance_mm=distance,
                closest_mm=[[float(x),float(y),float(z)] for x,y in (p,q)],
                front_overlap_mm=overlap(a,b,0),side_overlap_mm=overlap(a,b,1))


def contact(db,q):
    rev = q.get("rev",db.head)
    scene = db.scene(rev)
    parts = q["parts"]
    require(isinstance(parts,list) and len(parts)==2 and parts[0]!=parts[1],"指定两束不同的头发")
    a,b = [scene[k] for k in parts]
    return dict(rev=rev,parts=parts,axis="z",rows=[measure(a,b,z) for z in levels(q["z_mm"])])
