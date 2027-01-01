"""Fair a hair crown against a shared reference surface. Locks retain their own meshes."""
from dataclasses import replace

import igl
import numpy as np
from scipy.ndimage import gaussian_filter, map_coordinates

from .hair.geometry import unit, length, ease
from .validation import require, positive, Problem
from .canopy import Canopy
from .hair.quality import check_volume


class Dome:
    """Fit a radial height field to the broad locks on an azimuthal disk.
    The surface is a fitting target only. It is never drawn or added to the hair.
    """
    def __init__(self, head, parts, radius, n=180):
        self.center = np.array(head["center"])
        self.height = head["radii"][2]
        self.scale = np.mean(head["radii"])*1.28
        self.n = n
        self.pitch = self.scale*1.63/n
        self.broad = [k for k,p in parts.items()
                      if not p.origin["parent"] and p.origin["group"] not in ("tuft","loop","lace","thread")
                      and p.guide[:,3:5].sum(1).max()>.085*self.scale]
        require(len(self.broad)>1,"需要相邻的主发束才能平滑头顶")
        self.canopy = Canopy(head,n)
        ref = self.depth(parts)
        self.reference = ref
        c = self.canopy
        use = (ref>0.) & (c.directions[:,2]>-.05)
        ij = np.rint(self.chart(c.directions[use])).astype(int)
        w = c.solid[use]
        mass = np.zeros((2*n+1,2*n+1))
        total = np.zeros_like(mass)
        np.add.at(mass,tuple(ij.T),w)
        np.add.at(total,tuple(ij.T),w*ref[use])
        sigma = radius/self.pitch
        weight = gaussian_filter(mass,sigma)
        r = gaussian_filter(total,sigma)/np.maximum(weight,1.e-14)
        self.radius = r
        xy = (np.arange(2*n+1)-n)*self.pitch
        u,v = np.meshgrid(xy,xy,indexing="ij")
        theta = np.hypot(u,v)/self.scale
        t = np.sinc(theta/np.pi)/self.scale
        self.rays = np.stack((t*u,t*v,np.cos(theta)),axis=2)
        p = r[:,:,None]*self.rays
        self.normals = unit(np.cross(*np.gradient(p,axis=(0,1))))
        self.weight = ease(weight/(self.pitch/self.scale)**2*1.3)

    def depth(self,parts):
        return self.canopy.sample({k:parts[k] for k in self.broad})["outer"]

    def chart(self, direction):
        xy = direction[:,:2]
        theta = np.arctan2(length(xy),direction[:,2])
        return self.n + unit(xy)*(theta*(self.scale/self.pitch))[:,None]

    def sample(self, pts):
        ray = unit(pts-self.center)
        uv = self.chart(ray).T
        def interp(a):
            return map_coordinates(a,uv,order=1,mode="nearest")
        r = interp(self.radius)
        nn = unit(np.column_stack([interp(a) for a in self.normals.transpose(2,0,1)]))
        return r,nn,interp(self.weight)

    def visible(self,points,depth):
        rays = points-self.center
        k = abs(rays).argmax(1)
        i = np.arange(len(k))
        z = rays[i,k]
        def cell(d):
            r = rays[i,(k+d)%3]/np.maximum(abs(z),1.e-9)
            return np.clip(((r+1.)*(.5*self.n)).astype(int),0,self.n-1)
        idx = ((k*2+(z>0))*self.n+cell(2))*self.n+cell(1)
        return depth[idx]-length(rays)


def normals(parts, dome, strength=.77):
    shaded = dict(parts)
    for key,p in parts.items():
        parent = parts.get("hair."+p.origin["parent"])
        if (p.locked or p.origin["group"]=="tuft" or
                (parent is not None and parent.origin["group"]=="tuft")):
            continue
        high = (p.v[:,2]-dome.center[2])/dome.height
        i = np.flatnonzero(high[:-2]>.38)
        if not len(i):
            continue
        r,axis,weight = dome.sample(p.v[i])
        geo = unit(igl.per_vertex_normals(p.v,p.f)[i])
        facing = (axis*geo).sum(1)
        span = length(p.v[i]-dome.center)-r
        gain = strength*ease((high[i]-.38)/.53)*weight
        gain *= ease((facing+.48)/.65)*ease((13.-abs(span))/7.)
        if key not in dome.broad:
            gain *= .74*ease((5.5-span)/4.)
        blend = unit(geo*(1.-gain[:,None])+axis*gain[:,None])
        ids = gain>.002
        if not ids.any():
            continue
        field = np.zeros_like(p.v,dtype=np.float32)
        field[i[ids]] = blend[ids]
        shaded[key] = replace(p,shading=field)
    return shaded


def assess(parts,dome,fit=None,f=None):
    """Compare the exposed junctions of different broad locks, without looking at rendered pixels."""
    items = [parts[k] for k in dome.broad]
    v = np.vstack([p.v for p in items])
    offsets = np.cumsum([0]+[len(p.v) for p in items])
    faces = np.vstack([p.f+i for i,p in zip(offsets,items)])
    owner = np.repeat(np.arange(len(items)),[len(p.f) for p in items])
    tree = igl.AABB()
    tree.init(v,faces)
    rays = dome.rays
    mask = (rays[:,:,2]>.58)&(dome.weight>.9)
    directions = rays[mask]
    out = np.max(length(v-dome.center))+5.
    for stagger in (False,True):
        # A narrow straight parting may fall exactly on the centre column of
        # the grid. Only when no junction was found, try a half-cell offset.
        if stagger:
            sample = unit(rays[1:,1:]+rays[:-1,:-1])
            mask = mask[1:,1:] & mask[:-1,:-1]
            directions = sample[mask]
        if not len(directions):
            raise Problem("seam","参考发型的头顶覆盖不足")
        ids,t,uv = tree.intersect_ray_first(v,faces,dome.center+out*directions,-directions)
        ids,t,uv = ids.ravel(),t.ravel(),np.asarray(uv)
        chart = np.full(mask.shape,-1)
        chart[mask] = np.where(ids>=0,np.arange(len(ids)), -1)
        a,b = np.r_[chart[:-1].ravel(),chart[:,:-1].ravel()],np.r_[chart[1:].ravel(),chart[:,1:].ravel()]
        keep = (a>=0)&(b>=0)&(owner[ids[a]]!=owner[ids[b]])
        a,b = a[keep],b[keep]
        if len(a):
            break
    require(len(a)>0,"检测不到相邻发束的可见交界")
    weights = np.c_[1.-uv.sum(1),uv]
    if fit is not None:
        # Track an actual pair of exposed points at each junction. Keep their
        # tangential positions free while penalising excessive radial steps.
        from .supports import coeff
        start = np.array([f.start[f.index[k]] for k in dome.broad])
        def contact(x):
            face = ids[x]
            group = owner[face]
            local = faces[face]-offsets[group,None]
            rows = start[group,None]+local//len(f.cs)
            corner = local%len(f.cs)
            inner = np.array([len(p.v)-2 for p in items])[group]
            valid = (local<inner[:,None]).all(1)
            rows[~valid] = 0
            d = np.repeat(directions[x],3,axis=0)
            gradient = coeff(f.frame,f.cs,rows.ravel(),corner.ravel(),d).reshape(len(x),3,5)
            return rows,gradient*weights[x,:,None],valid
        front,back = np.where(t[a]<t[b],a,b),np.where(t[a]<t[b],b,a)
        i,u,k = contact(front)
        j,v,l = contact(back)
        delta = t[back]-t[front]
        keep = k & l & (delta>1.5)
        # A ray intersects a triangle spanning at most two adjacent stations.
        # A sparse matrix preserves all barycentrics instead of snapping to a ring.
        from scipy.sparse import coo_matrix
        rows = np.column_stack((i,j))[keep]
        grad = np.concatenate((u,-v),axis=1)[keep]
        row,col = np.broadcast_arrays(np.arange(len(rows))[:,None,None],rows[:,:,None]*5+np.arange(5))
        mat = coo_matrix((grad.ravel(),(row.ravel(),col.ravel())),shape=(len(rows),fit.size)).tocsr()
        return mat, np.clip(delta[keep]-1.3,0,5.) - mat@fit.reshape(-1)
    normals = np.vstack([p.normals for p in items])
    surface = unit(np.einsum("nk,nkj->nj",weights,normals[faces[ids]]))
    delta = abs(t[a]-t[b])
    angle = np.degrees(np.arccos(np.clip((surface[a]*surface[b]).sum(1),-1.,1.)))
    return dict(seams=len(a),pitch_mm=round(float(dome.pitch),4),mean_step_mm=round(float(delta.mean()),4),
                p90_step_mm=round(float(np.quantile(delta,.9)),4),
                steps_over_3=int((delta>3.).sum()),mean_normal_deg=round(float(angle.mean()),3))


class Fair:
    def __init__(self, f, dome, recovery):
        self.f,self.dome,self.recovery = f,dome,recovery
        self.seed = f.rest_fit
        self.big = np.isin(f.owner,[f.index[k] for k in dome.broad])
        self.ramp = ease(((f.p[:,2]-dome.center[2])/dome.height-.37)/.46)
        self.ramp *= np.array([l.group!="tuft" and f.relations.group.get(f.relations.parent[k])!="tuft"
                               for l,k in zip(f.locks,f.keys)])[f.owner]
        self.flow = np.concatenate([f.relations.arc[k] for k in f.keys])
        self.turn = recovery.turn_limit(recovery.ref,None)
        self.mass = self.recovery.ds*.785398
        self.snug = self.ramp*np.where(self.big,.69,.08)
        c = dome.canopy
        self.probe = np.flatnonzero((c.directions[:,2]>.51)&(dome.reference>0))
        self.surface = dome.sample(c.directions[self.probe]+dome.center)[0]

    def goals(self, fit):
        """Point-to-plane offsets across exposed shoulders. Keep deep supporting locks free."""
        from .supports import coeff
        f,dome = self.f,self.dome
        rings = f.mesh(fit)
        depth = dome.depth(f.scene(fit))
        i,j = np.nonzero(np.broadcast_to(self.ramp[:,None]>.001,rings.shape[:2]))
        pts = rings[i,j]
        r,n,q = dome.sample(pts)
        height = length(pts-dome.center)
        gap = dome.visible(pts,depth)
        exposed = ease((4.8-gap)/4.8)
        broad = self.big[i]
        # Fine overlaid ribbons may settle toward their original bed, never drive it.
        exposed[~broad] = .075*ease((3.-gap[~broad])/3.)
        side = unit(pts-(f.p[i]+np.einsum("ij,ijk->ik",fit[i,:2],f.frame[i])))
        right = np.einsum("ij,ij->i",side,n)
        weight = exposed*q*self.ramp[i]*(.62+.38*ease((right+.35)/.42))
        weight *= ease((19.-abs(height-r))/9.)
        target = (r+.12-height)*(unit(pts-dome.center)*n).sum(1)
        target[~broad] -= .75
        v = coeff(f.frame,f.cs,i,j,n)
        goal = np.clip(target,-5.,5.)+(v*fit[i]).sum(1)
        A = np.zeros((len(f.p),5,5))
        b = np.zeros((len(f.p),5))
        np.add.at(A,i,np.einsum("ik,il,i->ikl",v,v,weight))
        np.add.at(b,i,(goal*weight)[:,None]*v)
        # When an inner lock shows through a notch, extend neighbouring *outer*
        # shoulders laterally across the affected directions, not into each other.
        from .fullness import gap_rows
        rays = self.probe[depth[self.probe]<np.minimum(self.surface-4.,dome.reference[self.probe]-1.5)]
        eligible = np.zeros(rings.shape[:2],bool)
        eligible[i,j] = broad & (height>=r-3.6) & (right>-.58)
        edges = gap_rows(f,dome.canopy,None,fit,1.35,shoulder=(rays,eligible.ravel()))
        outer = np.zeros(len(f.p))
        np.maximum.at(outer,i,exposed*broad)
        return A,b,outer,edges

    def fit(self, steps=24, pressure=0., progress=None):
        from scipy.optimize import minimize
        from .packing import penalty
        from .supports import attach
        from .fullness import gap_rows
        f,rec = self.f,self.recovery
        seed = self.seed
        rec.prepare(seed,6.)
        f.mobility *= self.ramp[:,None]
        f.mobility *= ease(self.flow/.12)[:,None]
        current = seed
        z = np.zeros(f.B.shape[1]*5)
        supports = []
        flanks = self.flanks = []
        for it in range(steps):
            if it%4==0:
                A,b,outer,rows = self.goals(current)
                if rows is not None:
                    flanks.append(rows)
                state = rec.cover.sample(f.scene(current))
                info = rec.cover.report(state)
                if progress:
                    progress(it,info)
                pressure += 3.65*(1.003-info["volume_ratio"])
                for top in (True,False):
                    row = gap_rows(f,rec.cover,state,current,.34,top=top)
                    if row is not None:
                        supports.append(row)
            ij,v,bound,_,base = f.constraints(current,0.,self.snug)
            force = min(1500.,120.*1.6**it)
            w = base*force
            for ids,edges,limit in flanks:
                ij,v = np.vstack((ij,ids)),np.vstack((v,edges))
                bound,w = np.r_[bound,limit],np.r_[w,np.full(len(ids),64.)]
            for ids,edges,limit in supports:
                ij,v = np.vstack((ij,ids)),np.vstack((v,edges))
                bound,w = np.r_[bound,limit],np.r_[w,np.full(len(ids),450.)]
            dims = f.rest+current[:,2:]
            push = np.c_[dims[:,2],dims[:,2],dims[:,:2].sum(1)]*(self.mass*self.ramp*pressure*(1.-.89*outer))[:,None]
            push[:,2] -= self.ramp*outer*13.
            retention = np.where(self.big,1.6,4.5)[:,None]
            def loss(x):
                val = f.values(x)
                energy,g = penalty(val,ij,v,bound,w)
                delta = val-seed
                offset = np.einsum("ij,ijk->ik",delta[:,:2],f.frame)
                bend = rec.D@offset
                cost,grad = rec.turn_limit(val,self.turn)
                width = rec.D@delta[:,2:]
                energy += 4800.*(bend*offset).sum()+680.*(width*delta[:,2:]).sum()+300000.*cost
                g[:,:2] += np.einsum("ik,ijk->ij",4800.*bend+300000.*grad,f.frame)
                g[:,2:] += 680.*width-push
                value = np.einsum("ijk,ik->ij",A,val)
                energy += 5.4*(val*(value-2.*b)).sum()-2.*(delta[:,2:]*push).sum()
                g += 5.4*(value-b)
                step = val-current
                clip = val-np.clip(val,f.lo,f.hi)
                energy += 7.*force*(clip*clip).sum()+6.*(step*step).sum()+(retention*delta*delta).sum()
                g += 7.*force*clip+6.*step+retention*delta
                return .5*(energy+x@x),x+(f.B.T@(g*f.mobility)).ravel()
            z = minimize(loss,z,method="L-BFGS-B",jac=True,options=dict(maxiter=45,ftol=1.e-9)).x
            current = np.clip(f.values(z),f.lo,f.hi)
        return attach(f,current)[0]

    def blend(self, seed, steps=9, strength=7.):
        from scipy.optimize import minimize
        from .packing import penalty
        from .supports import attach
        from .fullness import gap_rows
        f,rec = self.f,self.recovery
        rec.prepare(seed,5.5)
        f.mobility *= self.ramp[:,None]*ease(self.flow/.085)[:,None]
        z = np.zeros(f.B.shape[1]*5)
        pressure = .0
        current = seed
        supports = []
        for it in range(steps):
            if it%3==0:
                scene = f.scene(current)
                mat,offsets = assess(scene,self.dome,current,f)
                state = rec.cover.sample(scene)
                pressure += 14.*(1.-rec.cover.report(state)["volume_ratio"])
                for top in (True,False):
                    row = gap_rows(f,rec.cover,state,current,.45,top=top)
                    if row is not None:
                        supports.append(row)
            ij,v,bound,_,base = f.constraints(current,0.,self.snug)
            force = 2500.
            w = base*force
            for ids,edges,limit in supports:
                ij,v = np.vstack((ij,ids)),np.vstack((v,edges))
                bound,w = np.r_[bound,limit],np.r_[w,np.full(len(ids),620.)]
            dims = f.rest+current[:,2:]
            push = np.c_[dims[:,2],dims[:,2],dims[:,:2].sum(1)]*(self.mass*self.ramp*pressure)[:,None]
            def loss(x):
                val = f.values(x)
                energy,g = penalty(val,ij,v,bound,w)
                diff = mat@val.ravel()+offsets
                energy += strength*(diff@diff)
                g += strength*(mat.T@diff).reshape(val.shape)
                delta = val-seed
                offset = np.einsum("ij,ijk->ik",delta[:,:2],f.frame)
                bend = rec.D@offset
                cost,grad = rec.turn_limit(val,self.turn)
                width = rec.D@delta[:,2:]
                energy += 6400.*(bend*offset).sum()+1240.*(width*delta[:,2:]).sum()+500000.*cost
                g[:,:2] += np.einsum("ik,ijk->ij",6400.*bend+500000.*grad,f.frame)
                g[:,2:] += 1240.*width-push
                step = val-current
                clip = val-np.clip(val,f.lo,f.hi)
                energy += 6.*force*(clip*clip).sum()+10.*(step*step).sum()+12.*(delta*delta).sum()-2.*(delta[:,2:]*push).sum()
                g += 6.*force*clip+10.*step+12.*delta
                return .5*(energy+x@x),x+(f.B.T@(g*f.mobility)).ravel()
            z = minimize(loss,z,method="L-BFGS-B",jac=True,options=dict(maxiter=42,ftol=1.e-9)).x
            current = np.clip(f.values(z),f.lo,f.hi)
        return attach(f,current)[0]

    def solve(self):
        """Fit the dome, release the shoulder targets, then minimise visible steps."""
        from .supports import attach,exits
        f,rec = self.f,self.recovery
        def settle(layer,smooth,steps,snug):
            rec.prepare(layer,smooth)
            updated = f.refine(layer,smooth,steps,"settle",snug=snug)
            return attach(f,updated)[0]

        layer = settle(self.fit(),4.5,8,self.snug)
        layer = rec.polish(layer,9,snug=self.snug,shoulders=self.flanks)
        layer = settle(layer,5.4,8,self.snug*.71)
        layer = rec.polish(layer,9,snug=self.snug*.59)
        report,_ = f.audit(layer)
        contacts = [row for kind in ("fit","separate") for row in report["groups"][kind]["locations"]]
        routes = exits(f,layer,contacts)
        if routes:
            rec.prepare(layer,5.)
            layer = f.refine(layer,11.,10,"route",routes,snug=self.snug*.58)
            layer,_ = attach(f,layer)
        coarse = rec.polish(layer,9,snug=self.snug*.58)
        fine = settle(self.blend(coarse),5.,6,self.snug*.73)
        return rec.polish(fine,6,snug=self.snug*.73),coarse


def inspect(db,rev,q):
    from .hair.collections import collection
    parts,spec = collection(db.scene(rev),q.get("collection"))
    source = q.get("reference",rev)
    ref,_ = collection(db.scene(source),next(iter(parts.values())).origin["collection"])
    radius = positive(q.get("radius_mm",10.),"radius_mm")
    dome = Dome(spec["head"],ref,radius)
    return dict(rev=rev,reference=source,broad_locks=len(dome.broad),**assess(parts,dome))


class CrownRevision:
    """Share the reference, fit parameters and revision metadata across two solvers."""

    def __init__(self, db, q, operation):
        from .hair.scene import finite
        from .hair.collections import collection
        from .groom_fit import Fitter
        from .fullness import setup

        self.db = db
        self.base = q["base"]
        self.scene = db.scene(self.base)
        parts, spec = collection(self.scene, q.get("collection"))
        prior = db.version(self.base)[1]
        preserve = prior.get("preserve", {})
        self.source = q.get("reference", preserve.get("reference", self.base))
        radius = positive(q.get("radius_mm", 10.), "radius_mm")
        contour = operation == "hair_contour"
        self.limit = positive(q.get("limit_mm", 9. if contour else 12.), "limit_mm")
        default = prior.get("normal_strength", .77) if contour else .77
        self.strength = finite(q.get("normal_strength", default), "normal_strength")
        require(0. <= self.strength <= 1., "normal_strength 应在 0 到 1 之间")
        settings = dict(reference=self.source, close_mm=preserve.get("close_mm", 2.5))
        gap, rules = prior.get("gap_mm", .38), prior.get("rules", [])
        self.info = dict(op=operation, label=q.get("label", ""), reads=sorted(parts),
                         reference=self.source, radius_mm=radius, normal_strength=self.strength,
                         limit_mm=self.limit, preserve=settings, gap_mm=gap, rules=rules)
        self.fitter = Fitter(parts, spec, rules=rules, gap=gap)
        self.recovery = setup(db, self.fitter, self.base, settings)
        self.dome = Dome(spec["head"], self.recovery.reference, radius)
        self.baseline = self.recovery.measure(parts)
        self.before = assess(parts, self.dome)

    def save(self, final, contacts, checks, style, after, volume, **details):
        rec = self.recovery
        seams = dict(reference=assess(rec.reference, self.dome), before=self.before, after=after)
        volumes = dict(reference=rec.cover.report(rec.prior), before=self.baseline, final=volume)
        info = dict(self.info, seams=seams, volume=volumes, style=style, checks=checks,
                    conflicts_after=contacts["conflicts"], **details)
        saved = self.db.save(self.base, {**self.scene, **final}, info)
        return dict(**saved, reference=self.source, seams=seams, volume=volumes,
                    contacts=contacts, shape=style, hairlab=checks, **details)


def propose(db,q):
    from threadpoolctl import threadpool_limits
    from .groom_fit import check
    with threadpool_limits(limits=1,user_api="blas"):
        job = CrownRevision(db, q, "hair_crown")
        f, dome, rec = job.fitter, job.dome, job.recovery
        before = job.before
        fit = Fair(f,dome,rec)
        errors = []
        for stage,layer in zip(("junctions","dome"),fit.solve()):
            try:
                shapes,contacts,checks,style = check(f,layer,db.scene(0),job.limit)
                volume = rec.measure(shapes)
                check_volume(volume, job.baseline, coverage="头顶出现新空隙，未保存",
                             volume="头顶平滑使发型体积偏离参考版，未保存", bend="发束新增局部急折，未保存")
                final = normals(shapes,dome,job.strength)
                after = assess(final,dome)
                require(after["mean_step_mm"]<before["mean_step_mm"],
                        "发束交界落差未改善，未保存","seam",before=before,after=after)
                break
            except Problem as error:
                errors.append(error)
        else:
            raise errors[0]
    result = job.save(final, contacts, checks, style, after, volume, stage=stage)
    return dict(result, broad_locks=len(dome.broad),
                shaded_locks=sum(p.shading is not None for p in final.values()))
