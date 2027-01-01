"""Length-controlled gather and hanging folds on a sampled cloth surface."""
import numpy as np
from .shape_field import check, fields, number, vector, smooth, curve
from .screen_brush import normalized

SCHEMA = ("drape: stations [[along_0_1,rest_length_ratio,drop_mm,phase_turns],...], limit_mm, "
          "count or pleats [[u_0_1,amplitude_weight,drift_turns,hang_weight],...]. "
          "Optional gravity, softness 0..1, shade 0..1, falloff 0..1, hang_phase in cycles, hem [[u,additional_drop_mm],...], hem_start. "
          "Closed rings wrap. Open rows pin the two longitudinal edges. "
          "Ratio is the target cloth length divided by the ungathered section length.")


def arc(grid,closed):
    poly=np.concatenate([grid,grid[:,:1]],axis=1) if closed else grid
    return np.linalg.norm(np.diff(poly,axis=1),axis=2).sum(axis=1)


def gather(base,shade,closed,spec,radial=None):
    fields(spec,"stations count pleats gravity limit_mm softness shade falloff hem hem_start hang_phase")
    rows,cols=base.shape[:2]
    keys=np.asarray(spec["stations"],float)
    check(keys.ndim==2 and keys.shape[1]==4 and len(keys)>=2 and np.isfinite(keys).all()
          and keys[0,0]==0 and keys[-1,0]==1 and np.all(np.diff(keys[:,0])>0)
          and np.min(keys[:,1])>=1 and np.min(keys[:,2])>=0,
          "褶皱截面从 0 到 1 递增，布长比至少为 1，下垂量不能为负")
    cap=number(spec["limit_mm"])
    gravity=vector(spec.get("gravity",[0,0,-1]))
    contrast=number(spec.get("shade",.55))
    softness=number(spec.get("softness",.55))
    fade=number(spec.get("falloff",.1))
    check(cap>0 and np.linalg.norm(gravity)>1.e-8 and all(0<=x<=1 for x in (contrast,softness,fade)),
          "请检查褶深上限、重力方向、柔软度、阴影和边缘衰减")
    check(("count" in spec)!=("pleats" in spec),"指定褶数或逐个指定褶位")
    if "count" in spec:
        n=spec["count"]
        check(type(n)==int and 1<=n<=cols//5,"每个褶至少需要五个采样点")
        marks=np.column_stack(((np.arange(n)+.5)/n,np.ones(n),np.zeros(n),np.ones(n)))
    else:
        marks=np.asarray(spec["pleats"],float)
    check(marks.ndim==2 and marks.shape[1]==4 and 1<=len(marks)<=cols//5 and np.isfinite(marks).all()
          and marks[:,0].min()>=0 and marks[:,0].max()<1 and marks[:,1].min()>0 and marks[:,3].min()>=0,
          "每个褶需指定位置、强度、末端偏移和下垂权重，并留出采样空间")
    u,weight,drift,hang=marks.T
    start=np.diff(np.r_[u,u[0]+1])
    stop=np.diff(np.r_[u+drift,u[0]+drift[0]+1])
    check(min(start.min(),stop.min())*cols>=3,"相邻褶位置交叉或过近，请增加采样")
    t=np.linspace(0,1,rows)
    ratio,drop,phase=curve(t,keys[:,0],keys[:,1:]).T
    # Use the same material coordinate throughout the loft. Each tuck travels
    # from its anchor to its free end without changing order with adjacent tucks.
    grid=np.linspace(0,1,cols,endpoint=not closed)
    offset=phase[:,None]+u+smooth(t)[:,None]*drift
    pos=np.empty((rows,cols))
    depth=np.empty_like(pos)
    sag=np.empty_like(pos)
    for i,knots in enumerate(offset):
        coord=(grid-knots[0])%1+knots[0]
        q=np.interp(coord,np.r_[knots,knots[0]+1],np.arange(len(knots)+1))
        pos[i]=q
        k=np.minimum(np.floor(q).astype(int),len(knots)-1)
        blend=smooth(q-k)
        depth[i]=(1-blend)*weight[k]+blend*weight[(k+1)%len(knots)]
        sag[i]=(1-blend)*hang[k]+blend*hang[(k+1)%len(knots)]
    # Narrow valley, broad raised fabric and gravity sag between anchors.
    arch=.5-.5*np.cos(2*np.pi*pos)
    wave=(2*arch/(1+(1.8-1.6*softness)*(1-arch))-1)*depth
    wave-=wave.mean(axis=1,keepdims=True)
    edge=1 if closed else smooth(np.minimum(grid,1-grid)/max(fade,1.e-6))
    if radial is None:
        radial=normalized(np.cross(np.gradient(base,axis=0),np.gradient(base,axis=1)))
    phase_lag=number(spec.get("hang_phase",0))
    hanging=drop[:,None]*sag*(.5-.5*np.cos(2*np.pi*(pos-phase_lag)))
    if "hem" in spec:
        hem=np.asarray(spec["hem"],float)
        begin=number(spec.get("hem_start",0))
        check(hem.ndim==2 and hem.shape[1]==2 and len(hem)>=2 and np.isfinite(hem).all() and
              0<=begin<1 and np.all(np.diff(hem[:,0])>0) and 0<=hem[0,0] and hem[-1,0]<=1,
              "下摆需要递增的位置与下垂修正量")
        if closed:
            check(hem[-1,0]-hem[0,0]<1,"环形下摆的起点和终点不可重合")
            hem=np.vstack((hem-[1,0],hem,hem+[1,0]))
        hem_drop=curve(grid,hem[:,0],hem[:,1:]).ravel()
        hanging+=smooth((t[:,None]-begin)/(1-begin))*hem_drop
    vertical=(hanging*edge)[:,:,None]*normalized(gravity)
    ripple=(wave*edge)[:,:,None]*radial
    # Solve per section for the smallest amplitude that spends the material
    # allowance. If gravity would consume more, scale it first.
    base_length=arc(base,closed)
    check(np.all(base_length>1.e-6) and np.all(np.linalg.norm(radial,axis=2)>.99),"褶皱区存在塌陷截面")
    target=ratio*base_length
    def solve(seed,direction,upper):
        lo=np.zeros(rows)
        hi=upper.copy()
        for _ in range(18):
            mid=(lo+hi)*.5
            under=arc(seed+direction*mid[:,None,None],closed)<target
            lo,hi=np.where(under,mid,lo),np.where(under,hi,mid)
        return np.where(ratio<=1,0,lo)
    gravity_factor=np.ones(rows)
    if np.any(arc(base+vertical,closed)>target):
        gravity_factor=solve(base,vertical,gravity_factor)
        vertical*=gravity_factor[:,None,None]
    upper=cap/np.maximum(np.max(abs(wave),axis=1),1.e-6)
    amp=solve(base+vertical,ripple,upper)
    delta=vertical+amp[:,None,None]*ripple
    peak=np.linalg.norm(delta,axis=2).max(1)
    limit=np.minimum(1,cap/np.maximum(peak,1.e-9))
    delta*=limit[:,None,None]
    full=base+delta
    actual=arc(full,closed)/base_length
    check(np.max(ratio-actual)<.016,"给定褶深不足以容纳布长，请调节褶数、布长比或位移上限")
    # Compare the local overturn, allowing steep slopes but no rolled panels.
    def normal(a):
        if closed:
            a=np.concatenate([a,a[:,:1]],axis=1)
        return np.cross(a[1:,1:]-a[:-1,:-1],a[:-1,1:]-a[1:,:-1])
    check(np.all((normal(base)*normal(full)).sum(2)>0),"收褶区域翻面，请拉开截面或降低褶深和下垂量")
    strength=smooth((ratio-1)/.08)[:,None]
    tone=shade*(1-contrast*strength*(1-arch)**1.5*edge)
    hem_motion=hanging[-1]*edge*gravity_factor[-1]*limit[-1]
    stats=dict(max_length_error=float(np.max(np.abs(actual-ratio))),pleats=len(marks),
               hem_drop_mm=[float(hem_motion.min()),float(hem_motion.max())],
               peak_mm=float(np.linalg.norm(delta,axis=2).max()),ratios=actual.round(4).tolist())
    return full,tone,stats
