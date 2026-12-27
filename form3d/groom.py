"""Automatic material-section fitting. All geometry lives in the original lock frames."""
from dataclasses import replace

import numpy as np
from scipy.interpolate import BSpline
from scipy.linalg import solve_triangular
from scipy.sparse import block_diag
from scipy.sparse import diags
from scipy.optimize import minimize
from threadpoolctl import threadpool_limits

from .hair import as_lock, rebuild
from .packing import planes, penalty
from .relations import Relations, FIT, MERGE
from .geometry import require
from .supports import anchors, barriers, preferences, exit_rows
from scripts.hairlab.geometry import length, ease


def basis(p, smooth):
    """Bending energy for a displacement spline in original millimetres, whitened for L-BFGS."""
    ds = length(np.diff(p,axis=0))
    distance = np.r_[0.,ds.cumsum()]
    intervals = max(3, int(np.ceil(distance[-1]/7.)))
    knots = np.r_[np.zeros(3),np.linspace(0.,distance[-1],intervals+1),np.full(3,distance[-1])]
    B = BSpline.design_matrix(distance, knots, 3).toarray()
    G = np.diff(B,axis=0)/ds[:,None]
    H = np.diff(G,axis=0)/(.5*(ds[:-1]+ds[1:]))[:,None]
    stiff = B.T@B + (smooth*.65)**2*(G.T@G) + smooth**4*(H.T@H)
    return solve_triangular(np.linalg.cholesky(stiff),B.T,lower=True).T


class Fitter:
    def __init__(self, parts, spec, rules=(), gap=.38, smooth=20., limit=12.):
        self.parts, self.spec = parts, spec
        self.relations = Relations(parts, spec, rules)
        self.gap = gap
        self.keys = list(parts)
        self.index = {name:j for j,name in enumerate(self.keys)}
        self.locks = [as_lock(p) for p in parts.values()]
        self.start = np.r_[0,np.cumsum([len(x.points) for x in self.locks])]
        self.ranges = [slice(a,b) for a,b in zip(self.start,self.start[1:])]
        self.owner = np.repeat(np.arange(len(self.keys)),np.diff(self.start))
        order = {"nape":0, "lining":.5, "under":1, "cheek":1.6, "veil":2, "temple":2.5,
                 "fringe":3, "loop":3, "lace":3.5, "thread":4, "tuft":4}
        self.order = np.array([order.get(x.group,1.)+.55*bool(x.parent) for x in self.locks])
        self.p = np.vstack([x.points for x in self.locks])
        self.frame = np.concatenate([np.stack(x.frames(),axis=1) for x in self.locks])
        self.rest = np.vstack([x.profile[:,:3] for x in self.locks])
        self.original = np.vstack([x.fit_layer if x.fit_layer is not None else np.zeros((len(x.points),5))
                                   for x in self.locks])
        self.rest_fit = self.original
        self.routes = []
        sides = {x.origin["sides"] for x in parts.values()}
        require(len(sides) == 1, "整理需要同一发型的截面采样数一致")
        count = sides.pop()
        angle = np.arange(count)*2*np.pi/count
        self.cs = np.column_stack((np.cos(angle),np.sin(angle)))
        angle = np.arange(12)*np.pi/6
        self.cs12 = np.column_stack((np.cos(angle),np.sin(angle)))
        self.contours = [(sl,l) for sl,l in zip(self.ranges,self.locks) if l.contour is not None]
        self.tables = {}
        self.B = block_diag([basis(x.points,smooth) for x in self.locks], format="csr")
        self.mobility = np.ones_like(self.original)
        self.lo = np.column_stack((np.full((len(self.p),2),-limit),-.48*self.rest))
        self.hi = np.column_stack((np.full((len(self.p),2),limit),np.zeros_like(self.rest)))
        for k,sl in zip(self.keys,self.ranges):
            t = self.relations.arc[k]
            child = self.relations.parent[k] in parts
            weight = 1. if child else ease(t/.22)
            weight *= 1.-.68*ease((t-.78)/.22)
            if self.relations.group[k] in ("nape","lining"):
                weight *= 1.55
            self.mobility[sl,:2] = weight[:,None]*[.34,.67]
            self.mobility[sl,2:] = np.minimum(self.rest[sl]/11.,1.)*[1.1,1.1,.97]
            if parts[k].locked:
                self.mobility[sl] = 0
                self.lo[sl] = self.hi[sl] = self.rest_fit[sl]
            if not child:
                self.mobility[sl.start,:] = 0
        self.bonds = anchors(self)
        self.x = np.zeros((self.B.shape[1],5))

    def mesh(self, fit, cs=None):
        d = self.rest+fit[:,2:]
        center = self.p+np.einsum("ik,ikj->ij",fit[:,:2],self.frame)
        c,t = (self.cs if cs is None else cs).T
        u = np.where(c<0,d[:,0,None],d[:,1,None])*c
        v = t*d[:,2,None]*.5
        for sl,lock in self.contours:
            v[sl] += lock.contour if cs is None else lock.offsets(np.arctan2(t,c))
        return center[:,None]+u[:,:,None]*self.frame[:,None,0]+v[:,:,None]*self.frame[:,None,1]

    def scene(self, fit):
        out = dict(self.parts)
        for k,sl,l in zip(self.keys,self.ranges,self.locks):
            if np.max(abs(fit[sl]-self.rest_fit[sl])) > 1e-6:
                out[k] = rebuild(out[k], replace(l, fit_layer=fit[sl].copy()))
        return out

    def nearby(self, rings, *, existing=None):
        """Sweep segment boxes and keep a band of imminent contacts as well as actual hits."""
        lo,hi = rings.min(1),rings.max(1)
        low = np.minimum(lo[:-1],lo[1:])-self.gap-.45
        high = np.maximum(hi[:-1],hi[1:])+self.gap+.45
        low0,high0 = np.minimum(lo[:-1],lo[1:]),np.maximum(hi[:-1],hi[1:])
        owner = np.repeat(np.arange(len(self.keys)),np.diff(self.start))
        valid = np.ones(len(low),bool)
        valid[self.start[1:-1]-1] = False
        ids, modes = [], []
        for j,key in enumerate(self.keys):
            a,b = self.start[j:j+2]
            left,right = low0[a:b-1],high0[a:b-1]
            mask = valid & (owner[:-1] < j)
            for dim in range(3):
                mask &= (high[:,dim] >= left[:,dim].min()) & (low[:,dim] <= right[:,dim].max())
            possible = np.flatnonzero(mask)
            if not len(possible):
                continue
            d,e,f = np.argsort(np.ptp(left,axis=0))[::-1]
            x,y = np.nonzero((low[possible,d,None]<=right[:,d]) & (high[possible,d,None]>=left[:,d]))
            x = possible[x]
            for dim in (e,f):
                ok = (low[x,dim]<=right[y,dim]) & (high[x,dim]>=left[y,dim])
                x,y = x[ok],y[ok]
            if not len(x):
                continue
            for g in np.split(np.arange(len(x)),np.flatnonzero(np.diff(owner[x]))+1):
                i = owner[x[g[0]]]
                if (i,j) not in self.tables:
                    table = self.relations.table(self.keys[i],key).astype(np.int8)
                    self.tables[i,j] = np.maximum.reduce([table[:-1,:-1],table[1:,:-1],table[:-1,1:],table[1:,1:]])
                kind = self.tables[i,j][x[g]-self.start[i],y[g]]
                ids.append(np.column_stack((x[g],a+y[g])))
                modes.append(kind)
        if not ids:
            return np.empty((0,2), np.int64),np.empty(0)
        ids, modes = np.vstack(ids), np.concatenate(modes)
        usable = modes != MERGE
        if existing is not None:
            # Keep authored joins but do not form new overlapping root pairs.
            root = np.flatnonzero(~usable)
            usable[root] |= ~existing[owner[ids[root,0]],owner[ids[root,1]]]
        return ids[usable],np.where(modes[usable]<=FIT, .16, self.gap)

    def constraints(self, fit, bias=1., snug=None):
        rings = self.mesh(fit)
        pairs,gaps = self.nearby(rings)
        if snug is not None:
            gaps *= 1.-np.minimum(snug[pairs[:,0]],snug[pairs[:,1]])
        ij,rows = planes(pairs,gaps,rings,self.frame,self.cs,preferences(self,pairs)*bias)
        ids = np.flatnonzero(rows[:,12])
        ij,rows = ij[ids],rows[ids]
        vec = rows[:,:10].copy()
        bound = rows[:,10]-np.einsum("ij,ij->i",vec[:,:5],fit[ij[:,0]])-np.einsum("ij,ij->i",vec[:,5:],fit[ij[:,1]])
        weights = np.ones(len(ij))
        extra = barriers(self,fit,rings)
        if extra is not None:
            k,v,r,w = extra
            r -= np.einsum("ij,ij->i",v[:,:5],fit[k[:,0]])+np.einsum("ij,ij->i",v[:,5:],fit[k[:,1]])
            ij,vec,bound,weights = np.vstack([ij,k]),np.vstack([vec,v]),np.r_[bound,r],np.r_[weights,w]
        if self.bonds:
            k = np.array([(a,b) for a,b,_ in self.bonds])
            v = np.array([v for _,_,v in self.bonds])
            ij,vec = np.vstack([ij,k,k]),np.vstack([vec,v,-v])
            bound,weights = np.r_[bound,np.zeros(len(k)*2)],np.r_[weights,np.full(len(k)*2,17.)]
        if self.routes:
            k,v,r = exit_rows(self,fit,rings,self.routes)
            ij,vec,bound,weights = np.vstack([ij,k]),np.vstack([vec,v]),np.r_[bound,r],np.r_[weights,np.full(len(r),.6)]
        return ij,vec,bound,rows[:,11],weights

    def values(self, x):
        return self.original+(self.B@x.reshape(-1,5))*self.mobility

    def solve(self, steps=10, callback=None, rank=True, polish=False, snug=None):
        with threadpool_limits(limits=1, user_api="blas"):
            return self._solve(steps,callback,rank,polish,snug)

    def _solve(self, steps, callback, rank, polish, snug):
        fit = self.original.copy()
        x = self.x.ravel()
        rounding = polish == "round"
        if polish:
            n = len(fit)
            ds = length(np.diff(self.p,axis=0))
            D = diags([-1./ds,1./ds],[0,1],shape=(n-1,n))
            H = diags([-1.,1.],[0,1],shape=(n-2,n-1))@D
            mask = self.owner[2:]==self.owner[:-2]
            energy_matrix = (H.T@diags(mask.astype(float))@H).tocsr()
            # Remove the kinks introduced by contact pressure and restore width
            # wherever a neighbouring surface leaves room.
            def fair(value):
                offset = np.einsum("ij,ijk->ik", value[:,:2], self.frame)
                bend = energy_matrix@offset
                grad = np.empty_like(value)
                grad[:,:2] = np.einsum("ik,ijk->ij",bend, self.frame)*(24000. if rounding else 1450.)
                grad[:,2:] = value[:,2:]*(.9 if rounding else .64)+(950. if rounding else 160.)*(energy_matrix@value[:,2:])
                return (value*grad).sum(),grad
        for it in range(steps):
            ij,vec,bound,gaps,base = self.constraints(fit,max(0.,1.-it/5) if rank else 0.,snug)
            if callback:
                callback(it,fit,gaps)
            if not len(ij):
                break
            weight = min(1000.,65.*1.6**it) if polish else min(250., 2.*1.8**it)
            if rounding:
                weight = min(1700.,220.*1.6**it)
            weights = base*weight
            seed = fit.copy()
            def loss(z):
                value = self.values(z)
                energy, gradient = penalty(value,ij,vec,bound,weights)
                if polish:
                    e,g = fair(value)
                    energy += e
                    gradient += g
                clip = value - np.clip(value,self.lo,self.hi)
                step = value-seed
                damping = .036 if polish else .35
                cost = energy + (z*z).sum() + weight*(11.*(clip*clip).sum()+damping*(step*step).sum())
                gradient += weight*(11.*clip+damping*step)
                g = z+(self.B.T@(gradient*self.mobility)).ravel()
                return .5*cost,g
            sol = minimize(loss,x,method="L-BFGS-B",jac=True,options=dict(maxiter=64 if rounding else 38,ftol=1.e-7))
            x = sol.x
            fit = np.clip(self.values(x),self.lo,self.hi)
        return fit

    def refine(self, fit, smooth, steps, kind, routes=(), snug=None):
        self.B = block_diag([basis(x.points,smooth) for x in self.locks],format="csr")
        self.original = fit
        self.x = np.zeros((self.B.shape[1],5))
        self.routes = routes
        self.bonds = []
        polish = kind if kind in ("fair","round") else False
        protect = kind in ("fair","round","settle")
        self.mobility[:] = {"narrow":[.40,.40,1.,1.,1.], "route":[.63,.62,.8,.8,.8],
                            "fair":[.78,.78,.87,.87,.78], "round":[.78,.78,.87,.87,.78],
                            "settle":[.56,.56,.90,.90,.78]}[kind]
        for k,sl in zip(self.keys,self.ranges):
            t = self.relations.arc[k]
            self.mobility[sl,2:] *= np.minimum(self.rest[sl]/(4. if protect else 3.),1.)
            if protect or not self.relations.parent[k]:
                self.mobility[sl,:2] *= ease(t/(.12 if protect else .09))[:,None]
            else:
                self.mobility[sl,:2] *= (.12+.88*ease(t/.12))[:,None]
            if self.parts[k].locked:
                self.mobility[sl] = 0.
        self.lo[:,2:] = -.64*self.rest
        for k,sl in zip(self.keys,self.ranges):
            if self.parts[k].locked:
                self.lo[sl] = self.hi[sl] = self.rest_fit[sl]
        return self.solve(steps,rank=False,polish=polish,snug=snug)

    def audit(self, fit, full=True, scene=None):
        from .contacts import scan
        if scene is None:
            scene = self.scene(fit)
        data = scan(scene,self.spec["head"])
        report, conflicts = self.relations.stats(data,scene,True,verify_edges=full)
        if not full and not conflicts:
            report,conflicts = self.relations.stats(data,scene,True)
        return report, data

    def arrange(self, progress=None):
        from .supports import exits, attach
        fit = self.solve(16)
        fit = self.refine(fit,12.,22,"narrow")
        # Resolve deep transverse crossings first, then nearly tangent contacts
        # and edge-only intersections. Each pass uses a fresh triangle scan.
        stages = [(16.,12,.18),(13.,11,.02),(13.,14,-1.),(15.,11,-1.)]
        best, score = fit, None
        for step in range(7):
            report,_ = self.audit(fit,False)
            value = (report["conflicts"], report["forbidden_samples"])
            if progress:
                progress(step,value)
            if score is None or value < score:
                score,best = value,fit
            if not value[0]:
                break
            smooth,steps,threshold = stages[min(step,len(stages)-1)]
            contacts = [r for label in ("fit","separate") for r in report["groups"][label]["locations"]]
            obstacles = [r for r in contacts if r["peak_mm"] > threshold]
            routes = exits(self,fit,obstacles,step>=2)
            if not routes and step>=2:
                break
            fit = self.refine(fit,smooth,steps,"route",routes)
        seated,_ = attach(self,best)
        fair = self.refine(seated,7.,9,"fair")
        fair,_ = attach(self,fair)
        fair = self.refine(fair,5.,5,"settle")
        fair,_ = attach(self,fair)
        rounded = self.refine(fair,4.5,8,"round")
        rounded,_ = attach(self,rounded)
        rounded = self.refine(rounded,5.,5,"settle")
        rounded,_ = attach(self,rounded)
        return rounded,fair,seated


def compact(report):
    return dict(report,groups={k:dict(v,locations=v['locations'][:3]) for k,v in report["groups"].items()})


def check(f, fit, initial, limit, *, shaped=None, existing=None):
    from .hair import verify, styled
    from .editing import check_update
    from .contacts import inside
    from .hair_check import turns
    scene = f.scene(fit) if shaped is None else shaped
    peak, attached = 0.,0
    for name,part in scene.items():
        if part is not f.parts[name]:
            peak = max(peak,check_update(f.parts[name],part,limit)["peak_mm"])
        parent = f.relations.parent[name]
        if parent in scene:
            allowed = f.relations.classify(name,0,parent,
                int(np.argmin(abs(f.relations.arc[parent]-part.origin["at"]))))==MERGE
            if allowed:
                original = f.parts[name]
                connected = len(inside(scene[parent],part.v[-2:-1].copy())[0])
                require(connected or not len(inside(f.parts[parent],original.v[-2:-1].copy())[0]),
                        f"{name} 的分叉离开了主束", "detached")
                attached += connected
    checks = verify(styled(scene,initial,f.spec))
    checks["connected_roots"] = attached
    report,data = f.audit(fit,scene=scene)
    require(not data.scalp, "仍有发束侵入头皮", "scalp", locks=sorted(data.scalp))
    require(not report["conflicts"], "存在未解决的穿插，未修改工程", "collision", result=compact(report))
    if existing is not None:
        added = [pair for pair in data.peaks() if not existing[f.index[pair[0]],f.index[pair[1]]]]
        require(not added,"重建产生了新的搭接，未修改工程","collision",pairs=added)
    # Conservative second check. Every retained hull plane separates all the
    # vertices of both loft cells, hence also all the triangles they contain.
    rings = f.mesh(fit) if shaped is None else np.concatenate(
        [as_lock(shaped[k]).rings(len(f.cs)) for k in f.keys])
    pairs,gaps = f.nearby(rings)
    _,rows = planes(pairs,gaps,rings,f.frame,f.cs,np.zeros((len(pairs),3)))
    pending = (rows[:,12]>0)&(rows[:,11]<0)
    uncertain = int(pending.sum())
    if shaped is not None and uncertain:
        # A bent side may have lost the original separating direction. Test
        # that direction against *every vertex of the new cells* as well.
        from .packing import _directions
        from scipy.spatial import ConvexHull, QhullError
        directions = _directions(f.mesh(f.rest_fit),f.frame)
        for i,j in pairs[pending]:
            axes = np.vstack((directions[i],-directions[j])).T
            a = rings[i:i+2].reshape(-1,3)
            b = rings[j:j+2].reshape(-1,3)
            if ((b@axes).min(0)-(a@axes).max(0)).max()>1.e-6:
                uncertain -= 1
                continue
            # A skew edge pair can require an axis absent from both sets of
            # face normals. A supporting face of A-B provides that axis.
            try:
                hull = ConvexHull((a[:,None]-b[None]).reshape(-1,3))
            except QhullError:
                continue
            axis = hull.equations[hull.equations[:,-1].argmax(),:3]
            if (b@axis).min()-(a@axis).max()>1.e-6:
                uncertain -= 1
    def center(layer):
        return f.p+np.einsum("ij,ijk->ik",layer[:,:2],f.frame)
    def area(layer):
        widths = f.rest+layer[:,2:]
        return (widths[:,:2].sum(axis=1)*widths[:,2]).sum()
    a,b = center(f.rest_fit),center(fit)
    drift = length(b-a)
    bend = np.concatenate([turns(b[sl])-turns(a[sl]) for sl in f.ranges])
    style = dict(max_surface_mm=round(peak,5), max_center_mm=round(float(drift.max()),5),
                 median_center_mm=round(float(np.median(drift)),5),
                 max_tip_mm=round(float(drift[f.start[1:]-1].max()),5),
                 section_area_ratio=round(float(area(fit)/area(f.rest_fit)),6),
                 max_added_turn_deg=round(float(bend.max()),5), added_turns_over_3=int((bend>3).sum()),
                 unresolved_cell_bounds=uncertain)
    if shaped is not None or f.contours:
        from .fullness import section_area
        style["section_area_ratio"] = round(section_area(scene)/section_area(f.parts),6)
    return scene, compact(report), checks, style


def propose(db, q):
    from .hair import collection
    from .geometry import positive, Problem
    base = q["base"]
    scene = db.scene(base)
    parts,spec = collection(scene,q.get("collection"))
    preserve = "preserve" in q
    prior = db.version(base)[1] if preserve else {}
    rules = q.get("rules",prior.get("rules",[]))
    gap = positive(q.get("gap_mm",prior.get("gap_mm",.38)),"gap_mm")
    limit = positive(q.get("limit_mm",22.),"limit_mm")
    extra = {}
    with threadpool_limits(limits=1,user_api="blas"):
        f = Fitter(parts,spec,rules=rules,gap=gap,limit=min(limit,12.))
        if preserve:
            from .fullness import layers,setup
            recovery = setup(db,f,base,q["preserve"])
        before,_ = f.audit(f.original)
        trace = []
        fitted = parts
        if before["conflicts"]:
            candidates = f.arrange(lambda i,r: trace.append(dict(step=i, pairs=r[0], samples=r[1])))
            errors = []
            for fit in candidates:
                try:
                    fitted,after,checks,style = check(f,fit,db.scene(0),limit)
                    break
                except Problem as error:
                    errors.append(error)
            else:
                raise errors[0]
        if preserve:
            proposal,volume = recovery.recover(layers(fitted),db.scene(0),limit)
            extra.update(volume=volume,preserve=q["preserve"])
            if proposal is not None:
                fitted,after,checks,style = proposal
        if fitted is parts:
            return dict(rev=base,base=base,head=db.head,parts=[],unchanged=True,
                        before=compact(before),after=compact(before),**extra)
    info = dict(op="hair_groom",label=q.get("label",""),reads=sorted(parts),gap_mm=gap,
                limit_mm=limit,rules=rules,style=style,checks=checks,
                conflicts_before=before["conflicts"],conflicts_after=after["conflicts"],**extra)
    saved = db.save(base,{**scene,**fitted},info)
    return dict(**saved,before=compact(before),after=after,hairlab=checks,shape=style,passes=trace,**extra)
