"""Inequalities for scalp, weave order and material attachments."""
import numpy as np
from scripts.hairlab.geometry import clearance, unit, length
from .relations import MERGE


def coeff(frame,cs,ids,corner,axis):
    u,v = np.einsum("ikj,ij->ki",frame[ids],axis)
    x,y = cs[corner].T
    return np.column_stack((u,v,u*x.clip(max=0),u*x.clip(min=0),v*y*.5))


def barriers(f, fit, rings):
    """Linearize only active inequalities. Use the same profile and box definitions as HairLab."""
    spec = f.spec
    target = max(0.,spec.get("limits",{}).get("min_scalp_mm",0.))+.40
    rows = []
    for cs,mesh in ((f.cs,rings),(f.cs12,f.mesh(fit,f.cs12))):
        head = spec["head"]
        gap = clearance(head,mesh)[0]
        i,u = np.nonzero(gap<target+1.)
        if len(i):
            p = mesh[i,u]
            derivative = np.column_stack([(clearance(head,p+e)[0]-clearance(head,p-e)[0])/.02
                                          for e in .01*np.eye(3)])
            vec = coeff(f.frame,cs,i,u,-derivative)
            rows.append((np.c_[i,i],np.c_[vec,vec*0],target-gap[i,u],32.))
    lo,hi = rings.min(1),rings.max(1)
    lo,hi = np.minimum(lo[1:],lo[:-1]),np.maximum(hi[1:],hi[:-1])
    for (a,b),rules in f.relations.crossings.items():
        if a not in f.parts:
            continue
        sa,sb = f.ranges[f.index[a]],f.ranges[f.index[b]]
        for rule in rules:
            over = sa.start+np.flatnonzero(f.relations.arc[a][1:]>=rule.get("start",.6))
            under = np.arange(sb.start,sb.stop-1)
            gap = rule.get("gap_mm",.65)+.12
            sign = 1 if rule["view"]=="front" else -1
            x,y = np.nonzero((lo[over,0,None]<=hi[under,0]+.12)&(hi[over,0,None]>=lo[under,0]-.12)&
                             (lo[over,2,None]<=hi[under,2]+.12)&(hi[over,2,None]>=lo[under,2]-.12))
            a1,b1 = over[x],under[y]
            g = (lo[b1,1]-hi[a1,1]) if sign>0 else (lo[a1,1]-hi[b1,1])
            mask = g < gap+.65
            if not mask.any():
                continue
            def support(ids, direction):
                q = ids[mask]
                vals = np.hstack([rings[q,:,1],rings[q+1,:,1]])*direction
                k = np.argmax(vals,axis=1)
                axis = np.zeros((len(k),3))
                axis[:,1] = direction
                i = q + k//len(f.cs)
                return i,coeff(f.frame,f.cs,i,k%len(f.cs),axis)
            i,left = support(a1,sign)
            j,right = support(b1,-sign)
            rows.append((np.c_[i,j], np.c_[left,right],gap-g[mask],22.))
    if not rows:
        return None
    return (np.vstack([r[0] for r in rows]),np.vstack([r[1] for r in rows]),
            np.concatenate([r[2] for r in rows]),np.concatenate([np.full(len(r[2]),r[3]) for r in rows]))


def anchors(f):
    """Bond each split to its original material point inside the parent section."""
    rows = []
    for key, parent in f.relations.parent.items():
        if parent not in f.parts:
            continue
        c = f.start[f.index[key]]
        sl = f.ranges[f.index[parent]]
        p = sl.start+length(f.p[sl]-f.p[c]).argmin()
        x,y = f.frame[p]@(f.p[c]-f.p[p])
        left,right,deep = f.rest[p]
        horizontal = np.clip(x/max(.01,left if x<0 else right),-1,1)
        vertical = np.clip(y/max(.01,deep),-.5,.5)
        for dim in range(2):
            u,v = f.frame[p]@f.frame[c,dim]
            row = np.zeros(10)
            row[dim] = 1.
            row[5:] = [-u,-v,-u*min(0,horizontal),-u*max(0,horizontal),-v*vertical]
            rows.append((c,p,row))
    return rows


def preferences(f, pairs):
    """Rank the layers only where two convex cells actually compete for space."""
    a,b = pairs.T
    owner = f.owner
    delta = f.p[b]-f.p[a]
    # Bias toward the outer layer. Favour lateral contact for parallel ribbons from one band.
    rank = f.order[owner[b]]-f.order[owner[a]]
    radial = unit(f.p[a]+f.p[b]-2*np.asarray(f.spec["head"]["center"]))
    bias = np.sign(rank)[:,None]*radial*np.minimum(9.,abs(rank)*8.)[:,None]
    side = (f.frame[a,0]*delta).sum(1)
    tiled = (rank==0)&(abs(side)>3.)
    bias[tiled] = 4.*np.sign(side[tiled,None])*f.frame[a[tiled],0]
    return bias


def exits(f, fit, conflicts, alternate=False):
    """A thin lock can cross right through a ribbon. Pointwise closest normals
    then push its two halves in opposite directions. Route around the common
    tangent instead, moving the thin lock to one side of the ribbon's edge.
    """
    center = f.p+np.einsum("ij,ijk->ik",fit[:,:2],f.frame)
    rings = f.mesh(fit)
    routes = []
    for item in conflicts:
        a,b = item["part"], item["against"]
        sa,sb = f.ranges[f.index[a]],f.ranges[f.index[b]]
        i = sa.start+item["station"]
        j = sb.start+item["other_station"]
        def direction(idx,sl):
            return unit(center[min(sl.stop-1,idx+2)]-center[max(sl.start,idx-2)])
        u,v = direction(i,sa),direction(j,sb)
        axis = np.cross(u,v)
        if length(axis) < .12:
            axis = center[j]-center[i]
            axis -= (axis@u)*u
        if length(axis)<1e-5:
            continue
        axis = unit(axis)
        if (center[j]-center[i])@axis < 0:
            axis = -axis
        # A local, shared plane covers several consecutive sections on both rods.
        if alternate:
            def travel(d):
                return (rings[i]@d).max()-(rings[j]@d).min()
            axis = min((axis,-axis), key=travel)
        if not alternate and (rings[i]@axis).max()-(rings[j]@axis).min() > 14.:
            continue
        for u in range(max(i-2,sa.start),min(i+3,sa.stop)):
            for v in range(max(j-2,sb.start),min(j+3,sb.stop)):
                routes.append((u,v,axis))
    return routes


def exit_rows(f, fit, rings, routes):
    i = np.array([x[0] for x in routes])
    j = np.array([x[1] for x in routes])
    d = np.array([x[2] for x in routes])
    p = np.einsum("ijk,ik->ij",rings[i],d)
    q = np.einsum("ijk,ik->ij",rings[j],-d)
    v = np.c_[coeff(f.frame,f.cs,i,p.argmax(1),d), coeff(f.frame,f.cs,j,q.argmax(1),-d)]
    r = p.max(1)+q.max(1)+.24
    r -= np.einsum("ij,ij->i",v[:,:5],fit[i])+np.einsum("ij,ij->i",v[:,5:],fit[j])
    return np.c_[i,j],v,r


def attach(f, fit):
    """Re-seat a displaced branch at the parent surface, with a C2 falloff along its stem."""
    from .contacts import inside
    fitted = fit.copy()
    scene = f.scene(fitted)
    changed = []
    for name,parent in f.relations.parent.items():
        if parent not in scene or scene[name].locked:
            continue
        source = int(np.argmin(abs(f.relations.arc[parent]-scene[name].origin["at"])))
        if f.relations.classify(name,0,parent,source) != MERGE:
            continue
        sl = f.ranges[f.index[name]]
        c = sl.start
        root = scene[name].v[-2]
        if inside(scene[parent],root[None].copy())[0].size:
            continue
        ref = f.ranges[f.index[parent]]
        q = f.p[ref]+np.einsum("ij,ijk->ik",fitted[ref,:2],f.frame[ref])
        tangent = np.cross(*f.frame[c])
        plane = (q-root)@tangent
        spans = np.flatnonzero(plane[:-1]*plane[1:]<=0)
        if not spans.size:
            continue
        t = plane[spans]/(plane[spans]-plane[spans+1]+1.e-14)
        candidates = q[spans]+t[:,None]*(q[spans+1]-q[spans])
        delta = candidates[length(candidates-root).argmin()]-root
        samples = np.linspace(0.,1.,41)
        hits,_ = inside(scene[parent],root+samples[:,None]*delta)
        if not hits.size:
            continue
        pull = (f.frame[c]@delta)*min(1.,samples[hits[0]]+.17)
        u = np.minimum(1.,f.relations.arc[name]/.24)
        fitted[sl,:2] += (1.-u**3*(10.+u*(-15.+6.*u)))[:,None]*pull
        changed.append(name)
    return fitted,changed
