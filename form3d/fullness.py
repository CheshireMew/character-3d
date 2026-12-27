"""Recover the occupied volume of a style under the existing contact constraints."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.sparse import diags, block_diag
from scipy.optimize import minimize

from scripts.hairlab.geometry import length, unit, ease
from .supports import coeff, attach
from .groom import basis
from .packing import penalty
from .canopy import Canopy
from .geometry import require, fields, Problem


def turn_barrier(points, target):
    """Existing turn limit for both fitted sections and bare guide lines.

    Set the bound above two at the junction between disconnected paths.
    """
    v = np.diff(points,axis=0)
    h = np.maximum(length(v),1.e-9)
    t = v/h[:,None]
    delta = np.diff(t,axis=0)
    bend = length(delta)
    i = np.flatnonzero(bend>target)
    diff = bend[i]-target[i]
    impulse = delta[i]*(diff/bend[i])[:,None]
    grad = np.zeros_like(points)
    for j,sign in ((i,-1.),(i+1,1.)):
        u = t[j]
        force = sign*(impulse-u*(impulse*u).sum(1)[:,None])/h[j,None]
        grad[j+1] += force
        grad[j] -= force
    return diff@diff,grad


def gap_rows(f, canopy, state, fit, margin, top=False, shoulder=None):
    """Translate uncovered directions into constraints on the nearest projected ribbon edge.
    A supporting edge can join either two stations or two vertices of a single section.
    """
    if shoulder is not None:
        rays,eligible = shoulder
        normals = target = canopy.directions[rays]
    elif top:
        row,col = np.nonzero(canopy.roof_target & ~state["roof"])
        target = np.c_[canopy.roof_grid[col],canopy.roof_grid[row]]
        normals = np.zeros((len(row),3))
        normals[:,2] = 1.
    else:
        rays = np.flatnonzero(canopy.target & (state["outer"]==0.))
        normals = target = canopy.directions[rays]
    if not len(target):
        return None
    # Keep memory bounded for a sparse style with a large number of openings.
    if len(target)>2048:
        keep = np.linspace(0,len(target)-1,2048,dtype=int)
        target,normals = target[keep],normals[keep]
        if not top:
            rays = rays[keep]
    sides = len(f.cs)
    mesh = f.mesh(fit)-canopy.center
    p = mesh.reshape(-1,3)
    movable = np.array([not f.parts[k].locked and not l.parent for k,l in zip(f.keys,f.locks)])
    broad = movable[f.owner] & (f.rest[:,:2].sum(1)>1.2)
    ids = np.flatnonzero(np.repeat(broad,sides))
    if shoulder is not None:
        ids = ids[eligible[ids]]
    if top:
        ids = ids[(p[ids,2]>0.) & (p[ids,2]<canopy.max_height)]
    if not len(ids):
        return None
    # Candidate edges around the closest radial projections, irrespective of occlusion order.
    tree = cKDTree(p[ids,:2] if top else unit(p[ids]))
    _,local = tree.query(target,k=min(len(ids),40))
    v = ids[local.reshape(len(target),-1)]
    i = v//sides
    a = np.tile(v,(1,4))
    b = np.hstack([i*sides+(v+1)%sides,i*sides+(v-1)%sides,
                   np.minimum(v+sides,len(p)-1),np.maximum(v-sides,0)])
    valid = f.owner[a//sides]==f.owner[b//sides]
    n = normals[:,None]
    x = p[a]-(p[a]*n).sum(2)[:,:,None]*n
    y = p[b]-(p[b]*n).sum(2)[:,:,None]*n
    if top:
        x[:,:,:2] -= target[:,None,:]
        y[:,:,:2] -= target[:,None,:]
    e = y-x
    u = np.clip(-(x*e).sum(2)/np.maximum(1.e-12,(e*e).sum(2)),0.,1.)
    residual = x+e*u[:,:,None]
    axis = unit(residual)
    dist = length(residual)
    # Avoid a hair whose tangent points at the gap: it cannot widen along that direction.
    def ability(v):
        return length(np.einsum("ijkm,ijm->ijk",f.frame[v//sides],axis))
    response = (1.-u)*ability(a)+u*ability(b)
    valid &= (response>.38) & (dist<4.5) & (dist>1.e-6)
    if not top:
        valid &= length(p[a]) < (canopy.radius[rays]+canopy.lift)[:,None]
    score = np.where(valid,(dist+margin)/(.15+response),np.inf)
    idx = np.flatnonzero(np.any(valid,axis=1))
    if not len(idx):
        return None
    pick = (idx,np.argmin(score[idx],axis=1))
    a,b,u,axis = a[pick],b[pick],u[pick],axis[pick]
    i,j = a//sides,b//sides
    left = coeff(f.frame,f.cs,i,a%sides,axis)*(1.-u[:,None])
    right = coeff(f.frame,f.cs,j,b%sides,axis)*u[:,None]
    limit = dist[pick]+margin-(left*fit[i]).sum(1)-(right*fit[j]).sum(1)
    return np.c_[i,j],np.c_[left,right],limit


def layers(parts):
    return np.vstack([p.guide[:,7:12] if p.guide.shape[1]>=12 else np.zeros((len(p.guide),5))
                      for p in parts.values()])


def section_area(parts):
    """Sum actual polygon areas, including nonelliptical perimeter heights."""
    total = 0.
    for p in parts.values():
        ring = p.v[:-2].reshape(-1,p.origin["sides"],3)
        v = ring-ring[:,:1]
        total += .5*length(np.cross(v,np.roll(v,-1,axis=1)).sum(1)).sum()
    return float(total)


class Recovery:
    def __init__(self, f, reference, close_mm=2.5, resolution=288):
        self.f = f
        self.ref = layers(reference)
        self.reference = reference
        self.cover = Canopy(f.spec["head"],resolution)
        prior = self.cover.sample(reference)
        require(prior["volume_mm3"]>0., "参考发型没有可测量的实体体积")
        self.cover.protect(prior,close_mm)
        self.prior = prior
        self.rows = []
        self.ds = np.concatenate([length(np.gradient(x.points,axis=0)) for x in f.locks])
        self.visible = self.exposure()
        self.D = self.bending()
        self.pressure = 0.

    def exposure(self):
        """Track the reference outer surface, not just the centre line of a ribbon."""
        c,f = self.cover,self.f
        rings = f.mesh(self.ref)-c.center
        # Project each reference vertex onto the dominant cube face.
        k = np.abs(rings).argmax(2)
        i,j = np.indices(k.shape)
        z = rings[i,j,k]
        x,y = (rings[i,j,(k+d)%3]/np.maximum(abs(z),1.e-9) for d in (1,2))
        def cell(x):
            return np.clip(((x+1.)*(.5*c.n)).astype(int),0,c.n-1)
        idx = ((k*2+(z>0))*c.n+cell(y))*c.n+cell(x)
        distance = length(rings)
        error = c.reference["outer"][idx]-distance
        visible = (abs(error)<1.8).astype(float)
        axes = unit(rings)
        grad = coeff(f.frame,f.cs,i.ravel(),j.ravel(),axes.reshape(-1,3)).reshape(*k.shape,5)
        return np.einsum("ijk,ijl,ij->ikl",grad,grad,visible)/len(f.cs)

    def bending(self):
        n = len(self.f.p)
        valid = self.f.owner[:-2]==self.f.owner[2:]
        ds = np.maximum(.01,length(np.diff(self.f.p,axis=0)))
        G = diags([-1./ds,1./ds],[0,1],shape=(n-1,n))
        H = diags([-1.,1.],[0,1],shape=(n-2,n-1))@G
        return (H.T@diags(valid.astype(float))@H).tocsr()

    def turn_limit(self, fit, target):
        """Hinge on the excess turning of unit tangents, measured on the fitted centres."""
        f = self.f
        points = f.p+np.einsum("ij,ijk->ik",fit[:,:2],f.frame)
        if target is not None:
            return turn_barrier(points, target)
        v = np.diff(points,axis=0)
        h = np.maximum(length(v),1.e-9)
        t = v/h[:,None]
        delta = np.diff(t,axis=0)
        bend = length(delta)
        angle = np.arcsin(np.minimum(1.,bend*.5))
        return np.where(f.owner[:-2]==f.owner[2:],2.*np.sin(angle+np.radians(1.)),3.)

    def polish(self, seed, steps=6, snug=None, shoulders=()):
        f = self.f
        self.prepare(seed,4.2)
        self.rows = []
        x = np.zeros(f.B.shape[1]*5)
        fit = seed
        target = self.turn_limit(self.ref,None)
        for it in range(steps):
            if it%3==0:
                state = self.cover.sample(f.scene(fit))
                for top in (False,True):
                    more = gap_rows(f,self.cover,state,fit,.52,top)
                    if more is not None:
                        self.rows.append(more)
            ij,vec,bound,_,base = f.constraints(fit,0.,snug)
            weights = base*2400.
            for ids,edges,limit in shoulders:
                ij,vec = np.vstack((ij,ids)),np.vstack((vec,edges))
                bound,weights = np.r_[bound,limit],np.r_[weights,np.full(len(ids),35.)]
            for ids,edges,limit in self.rows:
                ij,vec = np.vstack((ij,ids)),np.vstack((vec,edges))
                bound,weights = np.r_[bound,limit],np.r_[weights,np.full(len(ids),160.)]
            def loss(z):
                value = f.values(z)
                energy,g = penalty(value,ij,vec,bound,weights)
                delta = value-self.ref
                offset = np.einsum("ij,ijk->ik",delta[:,:2],f.frame)
                cost,grad = self.turn_limit(value,target)
                bend = self.D@offset
                width = self.D@delta[:,2:]
                energy += 4800.*(bend*offset).sum()+700.*(width*delta[:,2:]).sum()+500000.*cost
                g[:,:2] += np.einsum("ik,ijk->ij",4800.*bend+500000.*grad,f.frame)
                g[:,2:] += 700.*width
                clip = value-np.clip(value,f.lo,f.hi)
                step = value-seed
                energy += 7000.*(clip*clip).sum()+45.*(step*step).sum()
                g += 7000.*clip+45.*step
                g = z+(f.B.T@(g*f.mobility)).ravel()
                return .5*(energy+(z*z).sum()),g
            sol = minimize(loss,x,method="L-BFGS-B",jac=True,options=dict(maxiter=48,ftol=1.e-8))
            x = sol.x
            fit = np.clip(f.values(x),f.lo,f.hi)
        return attach(f,fit)[0]

    def prepare(self, seed, smooth):
        f = self.f
        f.original = seed
        f.B = block_diag([basis(x.points,smooth) for x in f.locks], format="csr")
        f.routes,f.bonds = [],[]
        f.mobility[:] = [.78,.86,1.,1.,.9]
        f.mobility[:,2:] *= np.minimum(1.,f.rest/3.)
        f.lo[:,:2] = np.minimum(-12.,seed[:,:2])
        f.hi[:,:2] = np.maximum(12.,seed[:,:2])
        f.lo[:,2:] = np.minimum(-.64*f.rest,seed[:,2:])
        f.hi[:,2:] = np.maximum(.18*f.rest,seed[:,2:])
        for k,sl in zip(f.keys,f.ranges):
            u = f.relations.arc[k]
            root = (1.-ease(u/.12))[:,None]
            if f.relations.parent[k]:
                f.mobility[sl,:2] *= 1.-root
            else:
                f.mobility[sl,:2] *= 1.-.64*root
                f.hi[sl,2:] += root*np.minimum(f.rest[sl]*.45,1.6)
            f.mobility[sl] *= 1.-.78*ease((u-.78)/.22)[:,None]
            if f.parts[k].locked:
                f.mobility[sl] = 0.
                f.lo[sl] = f.hi[sl] = seed[sl]

    def measure(self, parts):
        from .hair_check import turns
        f = self.f
        value = layers(parts)
        same = all(parts[k] is p or np.array_equal(p.v,parts[k].v) for k,p in self.reference.items())
        result = self.cover.report(self.prior if same
                                  else self.cover.sample(parts))
        def centers(layer):
            return f.p+np.einsum("ij,ijk->ik",layer[:,:2],f.frame)
        def area(layer):
            w = f.rest+layer[:,2:]
            return (w[:,:2].sum(1)*w[:,2]).sum()
        a,b = centers(self.ref),centers(value)
        added = np.concatenate([turns(b[sl])-turns(a[sl]) for sl in f.ranges])
        result.update(max_added_turn_deg=round(float(added.max()),4),
                      added_turns_over_3=int((added>3.).sum()),
                      section_area_ratio=round(float(area(value)/area(self.ref)),6),
                      max_center_mm=round(float(length(a-b).max()),4))
        if any(p.guide.shape[1]>12 for group in (parts,self.reference) for p in group.values()):
            result["section_area_ratio"] = round(section_area(parts)/section_area(self.reference),6)
        return result

    def trace_step(self, fit, margin):
        f = self.f
        state = self.cover.sample(f.scene(fit))
        info = self.cover.report(state)
        # Occupied volume is the union of solids. Its local derivative is approximated
        # by a trapezoidal integral of the section areas between the contact planes.
        deficit = 1.-info["volume_ratio"]
        self.pressure = np.clip(self.pressure+1.1*deficit,-.25,.95)
        more = gap_rows(f,self.cover,state,fit,margin)
        if more is not None:
            self.rows.append(more)
        return info

    def relax(self, seed, steps, smooth, gain=1., feedback=4, progress=None):
        f = self.f
        self.prepare(seed,smooth)
        x = np.zeros(f.B.shape[1]*5)
        fit = seed
        for it in range(steps):
            if not it%feedback:
                info = self.trace_step(fit,.48)
                if progress:
                    progress(it,info)
            ij,vec,bound,_,base = f.constraints(fit,0.)
            force = min(550.,100.*(1.5**it))
            weights = base*force
            for ids,edges,limit in self.rows:
                ij,vec = np.vstack((ij,ids)),np.vstack((vec,edges))
                bound,weights = np.r_[bound,limit],np.r_[weights,np.full(len(ids),75.)]
            previous = fit
            d = f.rest+fit[:,2:]
            push = np.c_[d[:,2],d[:,2],d[:,0]+d[:,1]]*(.785398*self.ds*self.pressure)[:,None]
            def loss(z):
                value = f.values(z)
                energy,g = penalty(value,ij,vec,bound,weights)
                delta = value-self.ref
                offset = np.einsum("ij,ijk->ik",delta[:,:2],f.frame)
                bend = self.D@offset
                grad = np.empty_like(delta)
                grad[:,:2] = np.einsum("ik,ijk->ij",bend,f.frame)*(16500.*gain)+delta[:,:2]*.44
                grad[:,2:] = delta[:,2:]*2.8+(self.D@delta[:,2:])*(1600.*gain)
                grad += 9.*np.einsum("ijk,ik->ij",self.visible,delta)
                energy += (delta*grad).sum()-2.*(delta[:,2:]*push).sum()
                g += grad
                g[:,2:] -= push
                clip = value-np.clip(value,f.lo,f.hi)
                step = value-previous
                energy += force*9.*(clip*clip).sum()+6.*(step*step).sum()
                g += force*9.*clip+6.*step
                g = z+(f.B.T@(g*f.mobility)).ravel()
                return .5*(energy+(z*z).sum()),g
            sol = minimize(loss,x,method="L-BFGS-B",jac=True,options=dict(maxiter=48,ftol=1.e-8))
            x = sol.x
            fit = np.clip(f.values(x),f.lo,f.hi)
        return attach(f,fit)[0]

    def recover(self, seed, initial, limit):
        """Restore thickness, re-seat the splits, resolve their contacts and fair the curves.
        The proposal remains atomic even if the restored shape cannot be certified.
        """
        from .groom import check
        f = self.f
        baseline = self.measure(f.scene(seed))
        results = dict(reference=self.cover.report(self.prior), separated=baseline)
        if (abs(baseline["volume_ratio"]-1.)<.001 and baseline["missed_rays"]==0 and
                baseline["crown_gap_mm2"]==0. and not baseline["added_turns_over_3"]):
            return None,dict(results,final=baseline)
        full = self.relax(seed,20,6.5)
        self.prepare(full,4.5)
        settled = f.refine(full,4.5,8,"settle")
        settled,_ = attach(f,settled)
        final = self.polish(settled,9)
        errors = []
        for fit in (final,settled):
            try:
                proposal = check(f,fit,initial,limit)
                info = self.measure(proposal[0])
                require(info["missed_rays"]<=baseline["missed_rays"] and
                        info["crown_gap_mm2"]<=baseline["crown_gap_mm2"] and
                        info["newly_bare_rays"]<=baseline["newly_bare_rays"] and
                        info["new_crown_gap_mm2"]<=baseline["new_crown_gap_mm2"],
                        "恢复体积会减少头皮覆盖，未保存", "coverage", candidate=info)
                require(abs(info["volume_ratio"]-1.)<=max(.01,abs(baseline["volume_ratio"]-1.)),
                        "新体积离目标更远，未保存", "volume", candidate=info)
                require(info["added_turns_over_3"]<=baseline["added_turns_over_3"] and
                        info["max_added_turn_deg"]<=max(3.,baseline["max_added_turn_deg"]),
                        "恢复体积会增加局部急折，未保存", "bend", candidate=info)
                return proposal,dict(results,final=info)
            except Problem as error:
                errors.append(error)
        raise errors[0]


def setup(db, f, base, settings):
    """Re-use section offsets only between versions of the same material curves."""
    from .hair import collection
    fields(settings,"reference close_mm")
    reach = settings.get("close_mm",2.5)
    require(type(reach) in (int,float) and np.isfinite(reach) and reach>=0.,
            "close_mm 需要非负毫米值")
    rev = settings.get("reference",base)
    name = next(iter(f.parts.values())).origin["collection"]
    reference,_ = collection(db.scene(rev),name)
    require(reference.keys()==f.parts.keys() and all(
            np.array_equal(reference[k].guide[:,:7],p.guide[:,:7]) for k,p in f.parts.items()),
            "请使用相同发型、导向线和截面底稿的参考版", "reference")
    return Recovery(f,{k:reference[k] for k in f.keys},reach)


def inspect(db,rev,q):
    from .hair import collection
    from .groom import Fitter
    from threadpoolctl import threadpool_limits
    with threadpool_limits(limits=1,user_api="blas"):
        parts,spec = collection(db.scene(rev),q.get("collection"))
        settings = {k:q[k] for k in ("reference","close_mm") if k in q}
        job = setup(db,Fitter(parts,spec),rev,settings)
        return dict(rev=rev,reference=settings.get("reference",rev),locks=len(parts),
                    **job.measure(parts))
