"""Millimetre-space static drape and guide solves on editable rest geometry."""
import numpy as np
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter1d
from ..validation import require


def _step(x,inv,edges,rest,alpha,contacts,normal,margin,dt,steps,iters,gravity):
    v=np.zeros_like(x)
    lagrange=np.zeros(len(edges))
    for _ in range(steps):
        last=x.copy()
        x+=v*dt
        x[:,2]-=gravity*dt*dt*inv
        lagrange[:]=0.
        for sweep in range(iters):
            for k in range(len(edges)):
                j=k if sweep%2==0 else len(edges)-1-k
                a,b=edges[j,0],edges[j,1]
                dx,dy,dz=x[a,0]-x[b,0],x[a,1]-x[b,1],x[a,2]-x[b,2]
                d=(dx*dx+dy*dy+dz*dz)**.5
                w=inv[a]+inv[b]
                if d<1e-9 or not w:
                    continue
                compliance=alpha[j]/(dt*dt)
                dl=(rest[j]-d-compliance*lagrange[j])/(w+compliance)
                lagrange[j]+=dl
                for l in range(3):
                    shift=dl*(x[a,l]-x[b,l])/d
                    x[a,l]+=shift*inv[a]
                    x[b,l]-=shift*inv[b]
            # A unilateral local half-space for each pair of separate fabric plies.
            for j in range(len(contacts)):
                a,b=contacts[j,0],contacts[j,1]
                w=inv[a]+inv[b]
                dist=0.
                for l in range(3):
                    dist+=normal[j,l]*(x[a,l]-x[b,l])
                if dist<margin[j] and w:
                    for l in range(3):
                        dx=(margin[j]-dist)/w*normal[j,l]
                        x[a,l]+=inv[a]*dx
                        x[b,l]-=inv[b]*dx
        v=.82*(x-last)/dt
    return x


def advance(x,pins,stretch,bend,contacts,q):
    from numba import njit
    if not hasattr(advance,"step"):
        advance.step=njit(cache=False)(_step)
    steps=q.get("steps",28)
    iterations=q.get("iterations",5)
    require(type(steps) is int and 1<=steps<=240 and type(iterations) is int and 1<=iterations<=20,"求解步数越界")
    edges=np.vstack((stretch,bend)).astype(np.int64)
    lengths=np.linalg.norm(x[edges[:,0]]-x[edges[:,1]],axis=1)
    alpha=np.r_[np.full(len(stretch),q.get("stretch",.0000004)),np.full(len(bend),q.get("bend",.00004))]
    require(np.isfinite(alpha).all() and (alpha>=0).all(),"柔度必须为有限非负值")
    delta=x[contacts[:,0]]-x[contacts[:,1]]
    dist=np.linalg.norm(delta,axis=1)
    normal=delta/np.maximum(dist[:,None],1e-9)
    margin=np.minimum(dist*.96,q.get("clearance_mm",2.))
    inv=(~pins).astype(float)
    dt=1/180.
    dest=advance.step(x.copy(),inv,edges,lengths,alpha,contacts,normal,margin,dt,steps,iterations,9810.)
    require(np.isfinite(dest).all(),"静态求解发散")
    return dest,dict(stretch=len(stretch),bend=len(bend),pins=int(pins.sum()),contacts=len(contacts),
                     steps=steps,seconds=steps*dt,gravity_mm_s2=9810.)


def links(f):
    a=np.vstack((f,f[:,[1,2,0]],f[:,[2,0,1]]))
    a[:,:2]=np.sort(a[:,:2],axis=1)
    a=a[np.lexsort((a[:,1],a[:,0]))]
    same=np.all(a[1:,:2]==a[:-1,:2],axis=1)
    j=np.flatnonzero(same)
    other=np.column_stack((a[j,2],a[j+1,2]))
    return a[np.r_[True,~same],:2],other[other[:,0]!=other[:,1]]


def strain(x,d,e):
    a,b=e.T
    base=np.linalg.norm(x[a]-x[b],axis=1)
    y=x+d
    err=np.abs(np.linalg.norm(y[a]-y[b],axis=1)-base)/np.maximum(base,.25)
    return float(np.quantile(err,.99))


def cloth(parts,q):
    # Use a single solve index at duplicated UVs AND real coincident seams across parts.
    sizes=np.cumsum([0]+[len(p.v) for p in parts])
    vertices=np.vstack([p.v for p in parts])
    _,ix,inv=np.unique(vertices.round(5),axis=0,return_index=True,return_inverse=True)
    inv=inv.ravel()
    x=vertices[ix].copy()
    maps=[inv[a:b] for a,b in zip(sizes,sizes[1:])]
    faces=np.vstack([idx[p.f] for idx,p in zip(maps,parts)])
    edges,bend=links(faces)
    layers=np.zeros((len(x),len(parts)),bool)
    pin=np.zeros(len(x),bool)
    for k,(p,idx) in enumerate(zip(parts,maps)):
        layers[idx,k]=True
        pin[idx[p.v[:,2]>=q["pin_z"][p.name]]]=True
    shared=layers.sum(axis=1)>1
    # Optional anchors for a suspended lining only. Its facing follows the shell.
    for k,(p,idx) in enumerate(zip(parts,maps)):
        if p.name in q.get("attach_z",{}):
            j=idx[p.v[:,2]>=q["attach_z"][p.name]]
            pin[j[~shared[j]]]=True
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    n,label=connected_components(coo_matrix((np.ones(len(edges)),edges.T),shape=(len(x),len(x))),directed=False)
    orphan=~np.isin(label,np.unique(label[pin]))
    # Preserve unsewn hardware or ornaments, never let them fall off unattended.
    pin|=orphan
    require((~pin).any() and pin.any(),"没有锚定的可动布片")
    pairs=[np.empty((0,2),np.int64)]
    for i in range(len(parts)):
        a=np.flatnonzero(layers[:,i]&~shared)
        if not len(a):
            continue
        for j in range(i):
            b=np.flatnonzero(layers[:,j]&~shared)
            if not len(b):
                continue
            d,k=cKDTree(x[b]).query(x[a],distance_upper_bound=10.)
            ok=(d>.005)&(d<10.)
            pairs.append(np.column_stack((a[ok],b[k[ok]])))
    pairs=np.vstack(pairs)
    # Long range attachments propagate waist tension to the lower hem even
    # when the tessellation density varies sharply. Follow the mesh graph.
    from scipy.sparse.csgraph import dijkstra
    span=np.linalg.norm(x[edges[:,0]]-x[edges[:,1]],axis=1)
    graph=coo_matrix((span,edges.T),shape=(len(x),len(x))).tocsr()
    _,_,anchor=dijkstra(graph,directed=False,indices=np.flatnonzero(pin&~orphan),
                        min_only=True,return_predecessors=True)
    mobile=np.flatnonzero(~pin)
    ties=np.c_[mobile,anchor[mobile]]
    require((ties>=0).all(),"无法找到腰线或接缝")
    # Grade the hanging gores by front and back depth at material stations
    # before gravity. Each station preserves the ordering of all its plies.
    rest=x.copy()
    if "grain" in q:
        from scipy.interpolate import PchipInterpolator
        g=q["grain"]
        rails=np.array(g["stations"],float)
        require(rails.ndim==2 and rails.shape[1]==5 and np.all(np.diff(rails[:,0])>0)
                and np.all(rails[:,2]>rails[:,1]) and np.all(rails[:,4]>rails[:,3]),"裁片站位或前后次序错误")
        at=PchipInterpolator(rails[:,0],rails[:,1:],axis=0)(np.clip(x[:,2],rails[0,0],rails[-1,0]))
        front,back,newfront,newback=at.T
        require(np.all(back>front) and np.all(newback>newfront),"层间方向反转")
        shift=(newfront-front)+(x[:,1]-front)*((newback-newfront)/(back-front)-1.)
        selected=layers[:,[p.name in g["parts"] for p in parts]].any(1)
        shift[~selected]=0.
        shift*=smooth((g["waist_z"]-x[:,2])/g["blend_mm"])
        if "opening_mm" in g:
            inner,outer=g["opening_mm"]
            require(outer>inner>=0,"请按从衬层到外裙的顺序给出展开范围")
            # Preserve the hanging centre of the underdress. Use one continuous
            # weight for all layers including the turned-back facing.
            shift*=smooth((abs(x[:,0])-inner)/(outer-inner))
        if "back" in g:
            # A centre-back allowance must not pull the waist or the underdress forward.
            backline=np.asarray(g["back"],float)
            allowance=PchipInterpolator(backline[:,0],backline[:,1])(np.clip(x[:,2],*backline[[0,-1],0]))
            shift+=selected*allowance*smooth((x[:,1]+55.)/140.)*smooth((g["waist_z"]-x[:,2])/110.)
        x[:,1]+=shift
    moved,r=advance(x,pin,edges,np.vstack((bend,ties)),pairs,q)
    r["tethers"]=len(ties)
    # Smooth displacements on the fabric, never smooth out the authored pleats.
    d=moved-x
    a,b=edges.T
    count=np.maximum(1,np.bincount(edges.ravel(),minlength=len(x)))
    for _ in range(4):
        sums=np.array([np.bincount(a,c[b],minlength=len(x))+np.bincount(b,c[a],minlength=len(x)) for c in d.T]).T
        d=.42*d+.58*sums/count[:,None]
        d[pin]=0.
    # Limit displacement gradients even across tiny triangles in a bevel.
    for _ in range(10):
        delta=d[a]-d[b]
        cap=np.linalg.norm(x[a]-x[b],axis=1)*.17
        over=1.-np.minimum(1.,cap/np.maximum(np.linalg.norm(delta,axis=1),1e-10))
        if not over.any():
            break
        delta*=over[:,None]
        for i,c in enumerate(delta.T):
            d[:,i]-=(np.bincount(a,c,minlength=len(x))-np.bincount(b,c,minlength=len(x)))/count*.65
        d[pin]=0.
    # A continuous transfer across a trim and its fabric avoids flipping
    # slivers that share a vertex but differ by three orders of magnitude.
    from scipy.ndimage import gaussian_filter, map_coordinates
    h=9.
    coords=(x-x.min(0))/h+2
    index=np.rint(coords).astype(int)
    shape=tuple(index.max(0)+3)
    flat=np.ravel_multi_index(index.T,shape)
    def blurred(c):
        a=np.bincount(flat,c,minlength=np.prod(shape)).reshape(shape)
        return map_coordinates(gaussian_filter(a,1.),coords.T,order=1)
    count=blurred(np.ones(len(x)))
    d=np.array([blurred(c)/count for c in d.T]).T
    d*=smooth(cKDTree(x[pin]).query(x)[0]/16.)[:,None]
    motion={p.name:(x-rest+d)[idx] for p,idx in zip(parts,maps)}
    if "suspension" in q:
        # In a lined train, the facing and its lining may be tessellated very
        # differently. Transfer the simulated fall as one low-frequency field
        # across both plies instead of moving their trim vertices separately.
        h=q["suspension"]
        names=h["parts"]
        require(names and set(names)<=set(motion) and "grain" not in q,
                "请指定同组悬垂裁片，避免同时使用另一套裁片深度")
        start,run,ease=h["start_z"],h["length_mm"],h["ease_mm"]
        require(ease>0 and run>0 and 0<=h["take_up"]<1,"悬垂长度、过渡和收量无效")
        t=np.logaddexp(0.,(start-rest[:,2])/ease)*ease/run
        t*=smooth((start+6*ease-rest[:,2])/(2*ease))
        selected=layers[:,[p.name in names for p in parts]].any(1)
        require(np.max(t[selected])*h["take_up"]<1,"褶面次序将反转")
        # Fit the vertical displacement from the pinned relaxation, keeping
        # the upper attachment at rest and all coincident seam points shared.
        free=selected&~pin
        denom=np.dot(t[free],t[free])
        require(denom>0,"需要腰线下方的悬垂区域")
        fall=min(0.,float(np.dot(t[free],d[free,2])/denom))
        transfer=np.column_stack((np.zeros(len(t)),t*(h["allowance_mm"]-rest[:,1]*h["take_up"]),fall*t))
        transfer[pin]=0.
        if "yoke" in h:
            low,up,down,high,front,back,depth=h["yoke"]
            require(low<up and down<high and low<high and front<back,"后腰过渡范围无效")
            z=rest[:,2]
            weight=smooth((z-low)/(up-low))*smooth((high-z)/(high-down))
            # Grade the rear support together with the attached trim. The
            # support sits below the fixed waist, above the free drape.
            require(high<=min(q["pin_z"][n] for n in names),"后腰调整不能超出固定腰线")
            transfer[:,1]+=depth*weight*smooth((rest[:,1]-front)/(back-front))
        for p,idx in zip(parts,maps):
            if p.name in names:
                motion[p.name]=transfer[idx]
            elif p.name in h.get("support",{}):
                factor=h["support"][p.name]
                require(0<=factor<=1,"支撑层松弛倍率超出范围")
                motion[p.name]*=factor
        r["suspension_drop_mm"]=-fall
        r["suspension_gain"]=float(t[selected].max())
        r["pattern_depth_mm"]=float(abs(transfer[selected,1]).max())
    else:
        r["pattern_depth_mm"]=float(abs(x[:,1]-rest[:,1]).max())
    r.update(common_seam_points=int(shared.sum()),unattached_points=int(orphan.sum()),components=int(n),
             strain_p99=strain(x,d,edges),max_drop_mm=float(-d[:,2].min()),
             layers={p.name:dict(mobile=int((~pin[idx]).sum()),drop_mm=float(-d[idx,2].min())) for p,idx in zip(parts,maps)})
    return motion,r


def smooth(t):
    t=np.clip(t,0,1)
    return t*t*(3-2*t)


def hair(part,q):
    """Solve centre lines, then transfer the displacement field to both sides of each lock."""
    curves=np.array(q["guides_mm"],float)
    require(curves.ndim==3 and curves.shape[2]==3 and curves.shape[1]>=5 and
            np.all(np.diff(curves[:,:,2],axis=1)<0),"侧发导线须由根至梢下降")
    if q.get("mirror"):
        curves=np.vstack((curves,curves*[-1,1,1]))
    ids=np.arange(curves.size//3).reshape(curves.shape[:2])
    def pairs(n):
        return np.c_[ids[:,n:].ravel(),ids[:,:-n].ravel()]
    roots=np.zeros(ids.shape,bool)
    roots[:,:2]=True
    x=curves.reshape(-1,3)
    y,r=advance(x,roots.ravel(),pairs(1),pairs(2),np.zeros((0,2),np.int64),q)
    dest=y.reshape(curves.shape)
    radius=q.get("radius_mm",30.)
    require(radius>0,"影响半径需为正数")
    v=part.v
    delta=np.zeros_like(v)
    weights=np.zeros(len(v))
    def lean(g):
        t=np.diff(g[:,2])
        return float(np.mean(np.linalg.norm(np.diff(g[:,:2],axis=0),axis=1)/abs(t)))
    for a,b in zip(curves,dest):
        z=a[::-1,2]
        wz=smooth((z[-2]-v[:,2])/(z[-2]-z[-3]))*smooth((v[:,2]-z[0]+radius)/radius)
        xy=np.array([np.interp(v[:,2],z,c) for c in a[::-1,:2].T]).T
        w=wz*smooth(1.-np.linalg.norm(v[:,:2]-xy,axis=1)/radius)
        shift=gaussian_filter1d((b-a)[::-1],.52,axis=0)
        delta+=w[:,None]*np.array([np.interp(v[:,2],z,c) for c in shift.T]).T
        weights+=w
    delta/=np.maximum(1,weights)[:,None]
    r.update(guide_lean_before=[lean(g) for g in curves],guide_lean_after=[lean(g) for g in dest],
             vertices=int((weights>0).sum()),root_motion_mm=float(np.max(abs(y[roots.ravel()]-x[roots.ravel()]))))
    return {part.name:delta},r


def eyes(parts,q):
    # One smooth coordinate transform on sclera, both irises and lash roots.
    # x and z stay invariant, allowing a strict orthographic frontal check.
    cx,cy,cz=q["center_mm"]
    ex,ey,ez=q["radius_mm"]
    require(min(ex,ey,ez)>0,"眼区半径必须为正")
    shift={}
    for p in parts:
        x,y,z=p.v.T
        u=(abs(x)-cx)/ex
        v=(z-cz)/ez
        w=smooth(2.-np.abs(u)*2.)*smooth(2.-abs(v)*2.)*smooth(2.-np.abs(y-cy)/ey*2.)
        d=np.zeros_like(p.v)
        d[:,1]=w*(q["tilt"]*u*ex+q.get("sag_mm",0.)*(1.-u*u-v*v))
        # Blend into the temporal canthus beyond the iris. Include the face
        # rim in the same field so the iris and the lid cannot move apart.
        if q.get("corner"):
            a=abs(x)-cx
            edge=np.logaddexp(0.,a-.37*ex)
            falloff=((a-.61*ex)/(.47*ex))**4+((y-cy-5)/ey)**4+((z-cz)/(.8*ez))**4
            d[:,1]+=q["corner"]*edge*np.exp(-falloff)
        shift[p.name]=d
    return shift,dict(max_depth_mm=max(float(abs(d[:,1]).max()) for d in shift.values()),frontal_xz_mm=0.)


def solve(scene,q):
    names=q["parts"]
    require(names and len(set(names))==len(names) and set(names)<=scene.keys(),"选择不完整")
    parts=[scene[n] for n in names]
    require(all(not p.locked and p.guide is None for p in parts),"部件已锁定或由参数导线控制，请在源导线上编辑")
    kind=q["type"]
    if kind=="drape":
        return cloth(parts,q)
    if kind=="locks":
        require(len(parts)==1,"每组导线指定一个发片网格")
        return hair(parts[0],q)
    if kind=="eye":
        return eyes(parts,q)
    raise ValueError("不支持此结构求解")
