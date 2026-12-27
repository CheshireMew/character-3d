"""Cut a common crown surface into individual, continuously varying lock sections."""
from dataclasses import replace

import igl
import numpy as np
from numba import njit
from scipy.optimize import minimize
from scipy.sparse import coo_matrix, diags
from threadpoolctl import threadpool_limits

from scripts.hairlab.geometry import ease, length, unit
from .crown import Dome, assess, normals
from .geometry import Problem, positive, require
from .hair import collection, rebuild, finite
from .packing import _directions, _support, _dot, CACHE


@njit(cache=CACHE)
def _cuts(pairs, gap, baseline, trial, initial, frame, travel, settle=False, widths=False):
    """Cutting planes between convex loft cells. No contact is exempted by lock ID.
    Select the most violated vertex pair on the trial geometry. Keep a separating
    plane feasible for the starting geometry so the full set admits a solution.
    """
    sides = trial.shape[1]
    directions = _directions(trial,frame)
    rows = np.zeros((len(pairs),7 if widths else 5))
    count = 0
    for z in range(len(pairs)):
        a,b = pairs[z]
        margin = gap[z]
        best, before = -1.e30,-1.e30
        aim = np.zeros(3)
        for dirs in (directions,initial):
            for j in range(2*(sides+2)):
                d = dirs[a,j] if j<sides+2 else -dirs[b,j-sides-2]
                if _dot(d,d)<.9:
                    continue
                clearance = -_support(trial,a,d,1)[0]-_support(trial,b,d,-1)[0]
                if clearance>margin:
                    best = clearance
                    break
                if clearance>best:
                    start = -_support(baseline,a,d,1)[0]-_support(baseline,b,d,-1)[0]
                    if settle or start>1.e-6:
                        aim,best,before = d,clearance,start
            if best>margin or (settle and not widths):
                break
        target = margin if settle else min(margin,.83*before)
        if best>target or (not settle and before<=0):
            continue
        _,i,u = _support(trial,a,aim,1)
        _,j,v = _support(trial,b,aim,-1)
        ci,cj = _dot(frame[i,1],aim),-_dot(frame[j,1],aim)
        bound = _dot(baseline[j,v]-baseline[i,u],aim)-target
        if widths or ci*travel[i,u]+cj*travel[j,v] > bound-.001:
            rows[count,0] = i*sides+u
            rows[count,1] = j*sides+v
            rows[count,2] = ci
            rows[count,3] = cj
            rows[count,4] = bound
            if widths:
                rows[count,5] = _dot(frame[i,0],aim)
                rows[count,6] = -_dot(frame[j,0],aim)
            count += 1
    return rows[:count]


@njit(cache=CACHE)
def _project_pairs(x,limit,rows):
    """Resolve the active inequalities, transferring the load off pinned points."""
    for _ in range(12):
        error = 0.
        for k in range(len(rows)):
            i,j = int(rows[k,0]),int(rows[k,1])
            a,b = rows[k,2],rows[k,3]
            d = a*x[i]+b*x[j]-rows[k,4]
            if d<1.e-6:
                continue
            error = max(d,error)
            ai,bj = x[i],x[j]
            step = d/max(.0001,a*a+b*b)
            x[i] = max(-limit[i],min(limit[i],ai-a*step))
            x[j] = max(-limit[j],min(limit[j],bj-b*step))
            if abs(a)>.06 and abs(x[j])>=limit[j]:
                x[i] = max(-limit[i],min(limit[i],(rows[k,4]-b*x[j])/a))
            if abs(b)>.06 and abs(x[i])>=limit[i]:
                x[j] = max(-limit[j],min(limit[j],(rows[k,4]-a*x[i])/b))
        if error<1.e-5:
            break


@njit(cache=CACHE)
def _barrier(x, grad, rows):
    cost = 0.
    for k in range(len(rows)):
        i,j = int(rows[k,0]),int(rows[k,1])
        a,b = rows[k,2],rows[k,3]
        d = a*x[i]+b*x[j]-rows[k,4]
        if d>0.:
            cost += d*d
            grad[i] += a*d
            grad[j] += b*d
    return cost


def _project(parts,dome,f,travel,grid):
    """Sample the visible material footprint. One row maps a hit on the common
    surface to up to three perimeter heights on one independent lock."""
    items = [parts[k] for k in dome.broad]
    offsets = np.cumsum([0]+[len(p.v) for p in items])
    vertices = np.vstack([p.v for p in items])
    faces = np.vstack([p.f+i for p,i in zip(items,offsets)])
    owner = np.repeat(np.arange(len(items)),[len(p.f) for p in items])
    tree = igl.AABB()
    tree.init(vertices,faces)
    chart = dome.rays
    # Shift each solve grid independently of the reporting grid.
    dx,dy = grid
    dirs = unit((1-dx)*((1-dy)*chart[:-1,:-1]+dy*chart[:-1,1:])+
                 dx*((1-dy)*chart[1:,:-1]+dy*chart[1:,1:]))
    good = (dirs[:,:,2]>.39)&(dome.weight[:-1,:-1]>.9)
    ray = dirs[good]
    outset = length(vertices-dome.center).max()+2.
    hit,t,uv = tree.intersect_ray_first(vertices,faces,dome.center+outset*ray,-ray)
    hit,t = hit.ravel(),t.ravel()
    group = owner[hit]
    local = faces[hit]-offsets[group,None]
    valid = (hit>=0)&(local<np.array([len(p.v)-2 for p in items])[group,None]).all(1)
    lookup = np.full(good.shape,-1,dtype=np.int64)
    lookup[good] = np.where(valid,np.arange(len(hit)),-1)
    a = np.r_[lookup[:-1].ravel(),lookup[:,:-1].ravel()]
    b = np.r_[lookup[1:].ravel(),lookup[:,1:].ravel()]
    use = (a>=0)&(b>=0)&(group[a]!=group[b])
    edge = np.zeros(len(ray))
    edge[a[use]] = edge[b[use]] = 1.
    start = np.array([f.start[f.index[k]] for k in dome.broad])
    ids = local[valid]+len(f.cs)*start[group[valid],None]
    ray,uv = ray[valid],uv[valid]
    radial = outset-t[valid]
    target,normal,mass = dome.sample(dome.center+ray)
    bary = np.c_[1.-uv.sum(1),uv]
    proj = np.einsum("ijk,ik->ij",f.frame[ids//len(f.cs),1],normal)
    coeff = bary*proj
    offset = (target-radial)*(ray*normal).sum(1)
    residual = np.clip(offset,-7.,7.)+np.sum(coeff*travel.ravel()[ids],1)
    w = mass*ease((ray[:,2]-.39)/.28)*ease((19.-abs(offset))/9.)*(1.+9.*edge[valid])
    return ids,coeff,residual,w


class Sections:
    """Move the top and underside independently along each section's depth axis.
    Width coordinates remain ordered. Paired samples bound the local thickness.
    """
    def __init__(self,f,dome,volume,limit):
        self.f,self.dome,self.volume = f,dome,volume
        self.rings = r = f.mesh(f.rest_fit)
        self.axes = _directions(r,f.frame)
        self.size = size = len(f.cs)
        self.dims = dims = f.rest+f.rest_fit[:,2:]
        self.travel = np.zeros(r.shape[:2])
        self.all = np.arange(self.travel.size).reshape(self.travel.shape)
        self.broad = np.isin(f.owner,[f.index[k] for k in dome.broad])
        high = (r.mean(1)[:,2]-dome.center[2])/dome.height
        axis = f.frame[:,1]
        alignment = abs((unit(r.mean(1)-dome.center)*axis).sum(1))
        arc = np.concatenate([f.relations.arc[k] for k in f.keys])
        open_ = np.array([not p.locked and p.origin["group"]!="tuft" and
                          f.relations.group.get(f.relations.parent[k])!="tuft"
                          for k,p in f.parts.items()])[f.owner]
        self.ramp = (open_*ease((high-.32)/.48)*ease(arc/.062)*ease((.86-arc)/.17)*
                     ease((alignment-.27)/.48)*ease(dims[:,2]/.8))
        active = self.ramp>.003
        require(active.any(),"没有可供重建的头顶截面")
        self.ramp[~active] = 0.
        self.live = self.all[active].ravel()
        self.index = np.full(self.travel.size,len(self.live),np.int64)
        self.index[self.live] = np.arange(len(self.live))
        self.limit = np.minimum(limit*.99, np.where(self.broad,8.,3.3))*self.ramp
        self.moving = active
        from .contacts import scan
        contact = scan(f.parts,f.spec["head"])
        self.existing = np.zeros((len(f.parts),len(f.parts)),bool)
        for a,b in contact.peaks():
            i,j = f.index[a],f.index[b]
            self.existing[i,j] = self.existing[j,i] = True
        self.regularize()

    def shape(self,travel,width=None):
        parts = dict(self.f.parts)
        for k,sl,lock in zip(self.f.keys,self.f.ranges,self.f.locks):
            if np.any(travel[sl]) or (width is not None and np.any(width[sl])):
                delta = travel[sl] if lock.contour is None else travel[sl]+lock.contour
                fit = self.f.rest_fit[sl].copy()
                if width is not None:
                    fit[:,2:4] += width[sl]
                parts[k] = rebuild(parts[k],replace(lock,contour=delta,fit_layer=fit))
        return parts

    def matrix(self,ids,coefs):
        cols = self.index[ids]
        rows = np.broadcast_to(np.arange(len(ids))[:,None],cols.shape)
        vals = np.broadcast_to(coefs,cols.shape)
        used = cols<len(self.live)
        return coo_matrix((vals[used],(rows[used],cols[used])),shape=(len(ids),len(self.live))).tocsr()

    def regularize(self):
        f = self.f
        active = self.moving
        # Smooth the displacement down the guide as well as across each arc.
        # The two sides may taper independently while retaining a real wall.
        ring = self.all[active]
        s = self.size
        x = np.where(f.cs[:,0]<0,self.dims[:,0,None],self.dims[:,1,None])*f.cs[:,0]
        span = (np.roll(x,1,1)-np.roll(x,-1,1))*.5
        self.mass = (span*self.volume.ds[:,None]).ravel()[self.live]
        keep = (.065+1.35*(1.-self.ramp)**2+np.where(self.broad,0.,.45))[active]
        H = diags(np.repeat(keep,s),format="csr")
        def smooth(ids,coeff,weight):
            nonlocal H
            mat = self.matrix(ids,coeff)
            H += weight*(mat.T@mat)
        k = np.flatnonzero((f.owner[:-2]==f.owner[2:]) & (active[:-2]|active[1:-1]|active[2:]))
        t = self.all[k].ravel()
        smooth(np.c_[t,t+s,t+2*s],[1.,-2.,1.],8.)
        smooth(np.c_[t,t+s],[1.,-1.],.45)
        j = np.arange(1,(s+1)//2)
        a,b = ring[:,j].ravel(),ring[:,-j].ravel()
        smooth(np.c_[a,b],[1.,-1.],.75)
        p,q = np.roll(ring,1,1).ravel(),np.roll(ring,-1,1).ravel()
        smooth(np.c_[p,ring.ravel(),q],[1.,-2.,1.],1.35)
        smooth(np.c_[p,ring.ravel()],[1.,-1.],.52)
        self.H = H.tocsr()
        n = f.frame[:,1]
        width = ((self.rings[active][:,j]-self.rings[active][:,-j])*n[active,None]).sum(2).ravel()
        require(np.all(width>1.e-7),"原有截面上下表面交叉")
        self.walls = np.c_[b,a,np.ones(len(a)),-np.ones(len(a)),.68*width]
        # Bound the shear of a narrow lip. Thin filaments otherwise turn
        # inside out at their end columns before violating the wall thickness.
        dist = length(self.rings.reshape(-1,3)[p]-self.rings[active].reshape(-1,3))
        lip = dist<2.4
        edge = np.c_[p[lip],ring.ravel()[lip],np.ones(lip.sum()),-np.ones(lip.sum()),.61*dist[lip]]
        self.walls = np.vstack((self.walls,edge,edge*[1,1,-1,-1,1]))
        self.bounds = np.repeat(self.limit[active],s)
        # Anchor the patch that surrounds each embedded child cap. Keeping
        # the original rod alone would not keep the root inside a bent parent.
        from .contacts import inside
        for key,parent in f.relations.parent.items():
            if parent not in f.parts:
                continue
            obj = f.parts[parent]
            root = f.parts[key].v[-2:-1].copy()
            _,depth = inside(obj,root)
            if not len(depth):
                continue
            _,face,_ = obj.tree.squared_distance(obj.v,obj.f,root)
            local = obj.f[face].ravel()
            sl = f.ranges[f.index[parent]]
            i = local[local<len(obj.v)-2]//s
            if not i.size:
                continue
            ids = self.all[sl][max(0,i.min()-1):i.max()+2].ravel()
            selection = self.index[ids]
            use = selection[selection<len(self.bounds)]
            self.bounds[use] = np.minimum(self.bounds[use],depth[0]*.59)

    def contacts(self,trial):
        ij,margin = self.f.nearby(trial,existing=self.existing)
        m = self.moving
        update = m[ij] | m[ij+1]
        valid = update.any(1)
        self.pairs = ij[valid]
        # Fit neighbours can approach one another more closely than crossovers.
        self.gaps = np.minimum(margin[valid]*.32,.12)

    def settle(self,travel):
        """Rebuild planes on the final contours, including the narrow side lips."""
        travel = travel.copy()
        f = self.f
        axis = f.frame[:,None,1]
        bounds = np.zeros_like(travel)
        bounds.ravel()[self.live] = self.bounds
        self.contacts(self.rings+axis*travel[:,:,None])
        for it in range(24):
            trial = self.rings+axis*travel[:,:,None]
            cuts = _cuts(self.pairs,np.minimum(self.gaps,.015),self.rings,trial,
                         self.axes,f.frame,travel,True)
            if not len(cuts):
                break
            cuts[:,4] -= .003
            _project_pairs(travel.ravel(),bounds.ravel(),np.vstack([cuts,self.walls]))
        return travel

    def objective(self,travel,grid):
        f,d = self.f,self.dome
        parts = self.shape(travel)
        ids,coeff,goal,w = _project(parts,d,f,travel,grid)
        mat = self.matrix(ids,coeff*np.sqrt(w[:,None]))
        Q = self.H+mat.T@mat
        target = mat.T@(np.sqrt(w)*goal)
        # Extend the shared surface to section rims between sampled rays.
        i,j = np.divmod(self.live,self.size)
        points = self.rings[i,j]+travel[i,j,None]*f.frame[i,1]
        radii,n,confidence = d.sample(points)
        depth = d.depth(parts)
        delta = radii-length(points-d.center)
        vis = d.visible(points,depth)
        proj = (n*f.frame[i,1]).sum(1)
        outer = ease((f.cs[j,1]*np.sign(proj)+.3)/.38)
        wt = self.ramp[i]*confidence*outer*ease((3.9-vis)/3.9)*ease((15.-abs(delta))/8.)
        wt *= np.where(self.broad[i],1.7,.24)
        dest = np.clip(delta,-6.,6.)*(unit(points-d.center)*n).sum(1)+proj*travel[i,j]
        Q += diags(wt*proj**2)
        target += wt*proj*dest
        return Q.tocsr(),target

    def match(self,travel):
        """Pair facing rims on the reference dome, then share a missing arc
        between the two sections. The available space may be asymmetric."""
        from scipy.spatial import cKDTree
        f,d = self.f,self.dome
        rim = self.rings+travel[:,:,None]*f.frame[:,None,1]
        points = rim[:,[self.size//2,0]].reshape(-1,3)
        side = np.repeat(f.frame[:,0],2,axis=0)
        side[::2] *= -1.
        ids = np.flatnonzero(np.repeat(self.moving & self.broad,2))
        radius,normal,weight = d.sample(points[ids])
        rel = points[ids]-d.center
        height = radius-length(rel)
        # Work on the target surface, independently of the depths of the rims.
        footprint = unit(rel)*radius[:,None]
        direction = unit(side[ids]-(side[ids]*normal).sum(1)[:,None]*normal)
        near = cKDTree(footprint).query_pairs(10.,output_type="ndarray")
        i,j = near.T
        vector = footprint[j]-footprint[i]
        along = unit(direction[i]-direction[j])
        dist = np.sum(vector*along,axis=1)
        transverse = length(vector-along*dist[:,None])
        eligible = ((f.owner[ids[i]//2]!=f.owner[ids[j]//2])&
                    ((direction[i]*direction[j]).sum(1)<-.67)&
                    (dist>.15)&(dist<8.5)&(transverse<2.5)&
                    (np.maximum(abs(height[i]),abs(height[j]))<7.)&
                    (np.minimum(weight[i],weight[j])>.8))
        i,j,dist,transverse = i[eligible],j[eligible],dist[eligible],transverse[eligible]
        if not len(i):
            return np.empty((0,2),int),np.empty(0),np.empty(0)
        midpoint = .5*(footprint[i]+footprint[j])+d.center
        deficit = d.visible(midpoint,d.depth(self.shape(travel)))
        strength = ease((-deficit-2.)/3.)*ease((2.5-transverse)/2.)
        # Facing edges on the same layer take precedence over a more distant
        # second neighbour or an exposed piece of the lining behind them.
        layer = np.repeat([lock.group for lock in f.locks],np.diff(f.start))
        strength *= np.where(layer[ids[i]//2]==layer[ids[j]//2],1.,.13)
        best = np.full(len(ids),np.inf)
        score = dist+transverse*.75+1.5*(1.-strength)
        np.minimum.at(best,i,score)
        np.minimum.at(best,j,score)
        strength *= ease(1.-(score-np.maximum(best[i],best[j]))/2.3)
        # Ignore nonadjacent pairs when a third lock already fills the arc.
        use = strength>.05
        return np.c_[ids[i],ids[j]][use],dist[use],strength[use]

    def expand(self,travel):
        """Move each rim towards its mate on the dome. Solve thickness and
        width together so a crossing detail can keep its own route."""
        from scipy.sparse import csr_matrix, block_diag
        f = self.f
        pairs,dist,weight = self.match(travel)
        width = np.zeros_like(self.dims[:,:2])
        if not len(pairs):
            return travel,width
        ramp = self.ramp*self.broad
        limits = np.minimum(6.,self.dims[:,:2]*.65)*ramp[:,None]
        lo = -np.minimum(.55,self.dims[:,:2]*.08)*ramp[:,None]
        live = np.flatnonzero(limits.ravel()>1.e-6)
        where = np.arange(width.size).reshape(width.shape)
        def matrix(ids,coef):
            a = np.broadcast_to(np.arange(len(ids))[:,None],ids.shape)
            return csr_matrix((np.broadcast_to(coef,ids.shape).ravel(),(a.ravel(),ids.ravel())),
                              shape=(len(a),width.size))[:,live]
        mat = matrix(pairs,np.sqrt(weight[:,None]))
        strength = 32.
        target = strength*(mat.T@((dist+.22)*np.sqrt(weight)))
        k = np.flatnonzero((f.owner[:-2]==f.owner[2:])&((ramp[2:]+ramp[1:-1]+ramp[:-2])>0))
        t = where[k].ravel()
        diff = matrix(np.c_[t,t+2,t+4],[1.,-2.,1.])
        smooth = matrix(np.c_[t,t+2],[1.,-1.])
        shape = strength*(mat.T@mat)+52.*(diff.T@diff)+3.*(smooth.T@smooth)
        count = len(self.live)
        Q = block_diag((1.4*self.H,shape),format="csr")
        diagonal = np.r_[np.full(count,3.),np.full(len(live),1.5)]
        Q += diags(diagonal)
        seed = travel.ravel()[self.live]
        b = np.r_[np.zeros(count),target]
        low = np.r_[-self.bounds-seed,lo.ravel()[live]]
        high = np.r_[self.bounds-seed,limits.ravel()[live]]
        now = np.zeros(len(b))
        upper = self.index.copy()
        upper[upper==count] = len(b)
        col = np.full(width.size,len(b))
        col[live] = count+np.arange(len(live))
        rim = self.rings+travel[:,:,None]*f.frame[:,None,1]
        adjusted = travel.copy()
        wall = self.walls.copy()
        wi = wall[:,:2].astype(int)
        wall[:,4] -= (travel.ravel()[wi]*wall[:,2:4]).sum(1)
        wall[:,:2] = upper[wi]
        cuts = None
        for it in range(15):
            trial = self.rings+adjusted[:,:,None]*f.frame[:,None,1]+self.dx(width)
            if it in (0,3,6,9,12):
                self.contacts(trial)
            more = _cuts(self.pairs,np.minimum(self.gaps,.038),rim,trial,self.axes,
                         f.frame,adjusted,True,True)
            cuts = np.unique(more if cuts is None else np.vstack((cuts,more)),axis=0)
            ids = cuts[:,:2].astype(int)
            u = self.f.cs[ids%self.size,0]
            indices = np.c_[upper[ids],col[2*(ids//self.size)+(u>0.)]]
            rows = np.broadcast_to(np.arange(len(ids))[:,None],indices.shape)
            coeff = np.c_[cuts[:,2:4],cuts[:,5:7]*u]
            A = csr_matrix((coeff.ravel(),(rows.ravel(),indices.ravel())),
                           shape=(len(ids),len(b)+1))[:,:-1]
            force = min(5200.,18.*2.**it)
            def loss(x):
                y = Q@x
                err = np.maximum(0.,A@x-cuts[:,4])
                clip = x-np.clip(x,low,high)
                change = x-now
                g = np.zeros(len(x)+1)
                wall_loss = _barrier(np.append(x,0.),g,wall)
                cost = (x@(y-2.*b)+force*(err@err+clip@clip+wall_loss)+6.*(change@change))
                return .5*cost,y-b+force*(A.T@err+clip+g[:-1])+6.*change
            now = minimize(loss,now,method="L-BFGS-B",jac=True,
                           options=dict(maxiter=62,ftol=1.e-10,maxcor=6)).x
            now = np.clip(now,low,high)
            width.ravel()[live] = now[count:]
            adjusted.ravel()[self.live] = seed+now[:count]
        bounds = np.zeros_like(adjusted)
        bounds.ravel()[self.live] = self.bounds
        _project_pairs(adjusted.ravel(),bounds.ravel(),self.walls)
        return adjusted,width

    def dx(self,width):
        c = self.f.cs[:,0]
        advance = np.where(c<0,width[:,:1],width[:,1:])*c
        return advance[:,:,None]*self.f.frame[:,None,0]

    def optimize(self,steps=18,progress=None):
        f = self.f
        travel = self.travel.copy()
        x = np.zeros(len(self.live))
        seed = self.volume.cover.sample(f.parts)["volume_mm3"]
        desired = np.clip(self.volume.prior["volume_mm3"]-seed,-.011*seed,.011*seed)
        mass = self.mass/np.linalg.norm(self.mass)
        pressure = desired/np.linalg.norm(self.mass)
        rows = self.walls
        for it in range(steps):
            trial = self.rings+travel[:,:,None]*f.frame[:,None,1]
            if it in (0,3,6,9,12) or it>=steps-2:
                self.contacts(trial)
            if it in (0,4,8):
                Q,b = self.objective(travel,[(.4,.4),(.12,.8),(.74,.27)][it//4])
            cuts = _cuts(self.pairs,self.gaps,self.rings,trial,self.axes,f.frame,travel)
            if len(cuts):
                rows = np.unique(np.vstack((rows,cuts)),axis=0)
            terms = rows.copy()
            terms[:,:2] = self.index[terms[:,:2].astype(int)]
            strength = min(4200.,5.*2.**it)
            last = x.copy()
            def loss(z):
                value = Q@z
                g = np.zeros(len(z)+1)
                e = _barrier(np.append(z,0.),g,terms)
                dif = z-last
                err = mass@z-pressure
                over = z-np.clip(z,-self.bounds,self.bounds)
                cost = z@(value-2.*b)+strength*(e+over@over)+2.4*(dif@dif)+32.*err**2
                return .5*cost,value-b+strength*(g[:-1]+over)+2.4*dif+32.*err*mass
            x = minimize(loss,x,method="L-BFGS-B",jac=True,
                         options=dict(maxiter=75,ftol=1.e-10,maxcor=7)).x
            x = np.clip(x,-self.bounds,self.bounds)
            travel.ravel()[self.live] = x
            if progress:
                progress(it,travel,len(cuts),len(rows))
        return travel


def propose(db,q):
    """A revision consists exclusively of the existing locks and their local sections."""
    from .groom import Fitter
    from .fullness import setup
    base = q["base"]
    scene = db.scene(base)
    parts,spec = collection(scene,q.get("collection"))
    prior = db.version(base)[1]
    source = q.get("reference",prior.get("preserve",{}).get("reference",base))
    radius = positive(q.get("radius_mm",10.),"radius_mm")
    limit = positive(q.get("limit_mm",9.),"limit_mm")
    strength = finite(q.get("normal_strength",prior.get("normal_strength",.77)),"normal_strength")
    require(0.<=strength<=1., "normal_strength 应在 0 到 1 之间")
    gap,rules = prior.get("gap_mm",.38),prior.get("rules",[])
    settings = dict(reference=source,close_mm=prior.get("preserve",{}).get("close_mm",2.5))
    with threadpool_limits(limits=1,user_api="blas"):
        f = Fitter(parts,spec,rules=rules,gap=gap)
        rec = setup(db,f,base,settings)
        dome = Dome(spec["head"],rec.reference,radius)
        before = assess(parts,dome)
        baseline = rec.measure(parts)
        cutter = Sections(f,dome,rec,limit)
        relief = cutter.settle(cutter.optimize())
        heights,widths = cutter.expand(relief)
        result = finish(db,cutter,heights,widths,limit,strength,baseline,before)
    final,contacts,checks,style,after,volume = result
    seams = dict(reference=assess(rec.reference,dome),before=before,after=after)
    volumes = dict(reference=rec.cover.report(rec.prior),before=baseline,final=volume)
    details = dict(contoured_locks=sum(bool(np.any(abs(heights[sl])>1.e-5)) for sl in f.ranges),
                   adjusted_sections=int(np.count_nonzero(np.max(abs(heights),axis=1)>1.e-5)),
                   sides=len(f.cs),broad_locks=len(dome.broad),
                   max_width_change_mm=round(float(abs(widths).max()),5),
                   starting_pairs=int(cutter.existing.sum()//2),remaining_pairs=contacts["total_pairs"])
    info = dict(op="hair_contour",label=q.get("label",""),reads=sorted(parts),
                reference=source,radius_mm=radius,normal_strength=strength,limit_mm=limit,
                preserve=settings,gap_mm=gap,rules=rules,seams=seams,volume=volumes,
                style=style,checks=checks,conflicts_after=contacts["conflicts"],contours=details)
    saved = db.save(base,{**scene,**final},info)
    return dict(**saved,reference=source,seams=seams,volume=volumes,contacts=contacts,
                shape=style,hairlab=checks,contours=details)


def finish(db,cutter,travel,width,limit,strength,baseline,before):
    from .groom import check
    f,dome = cutter.f,cutter.dome
    changed = cutter.shape(travel,width)
    shapes,contacts,checks,style = check(f,f.rest_fit,db.scene(0),limit,
                                        shaped=changed,existing=cutter.existing)
    require(not style["unresolved_cell_bounds"],"部分截面之间没有找到分隔面，未保存",
            "collision",cells=style["unresolved_cell_bounds"])
    volume = cutter.volume.measure(shapes)
    require(all(volume[k]<=baseline[k] for k in ("missed_rays","newly_bare_rays",
                "crown_gap_mm2","new_crown_gap_mm2")), "重建使头皮覆盖变差，未保存",
            "coverage",candidate=volume)
    require(abs(volume["volume_ratio"]-1.)<=max(.01,abs(baseline["volume_ratio"]-1.)),
            "重建后发量偏离参考版，未保存","volume",candidate=volume)
    final = normals(shapes,dome,strength)
    after = assess(final,dome)
    require(after["mean_step_mm"]<before["mean_step_mm"] and
            after["p90_step_mm"]<=before["p90_step_mm"],
            "截面重建没有改善交界，未保存","seam",before=before,after=after)
    return final,contacts,checks,style,after,volume
