"""Second-order joins in a common physical coordinate. All points in mm."""
import numpy as np
from scipy.interpolate import CubicSpline

from ..validation import require


def norm(a):
    return np.linalg.norm(a,axis=-1,keepdims=True)


def jet(net):
    """Cubic Bezier end derivatives in signed distance x = +/-3 |B1-B0| t."""
    d=net[...,1,:]-net[...,0,:]
    h=norm(d)
    require(np.all(h>1.e-9),"曲率接边的首排控制点重合","surface")
    return d/h,(2./3.)*((net[...,2,:]-net[...,1,:])-d)/(h*h),h


def couple(left,right,weight,pinned=None):
    """Modify the second handle only. Layout: station, skin, control, xyz.

    In a common distance parameter the second handles are B0+2d+1.5*h²*K.
    Solve the two-sided least squares problem for K, with no tangential
    acceleration. This fits the original two arches without flattening them.
    """
    live=np.flatnonzero(weight>0)
    if not len(live):
        return
    nets=[left[live],right[live]]
    (u,a,l),(v,b,r)=map(jet,nets)
    axis=v-u
    axis/=np.maximum(norm(axis),1.e-10)
    second=(a*l**4+b*r**4)/(l**4+r**4)
    second-=axis*np.sum(axis*second,axis=-1,keepdims=True)
    # Never reduce the wall depth as the second handles leave the seam.
    # Opposed skins share the same first interval at a fully joined row.
    across=(nets[0][:,0,0]-nets[0][:,1,0])+(nets[1][:,0,0]-nets[1][:,1,0])
    across/=np.maximum(norm(across),1.e-10)
    deficit=np.minimum(0.,np.sum((second[:,0]-second[:,1])*across,axis=-1,keepdims=True))
    second[:,0]-=.5*deficit*across
    second[:,1]+=.5*deficit*across
    if pinned is not None:
        saved=np.asarray(pinned,dtype=float)
        require(saved.shape==second.shape and np.isfinite(saved).all(),
                "接缝的二阶控制量与当前有效排数不一致","surface")
        second=saved
    for p,w in ((left,l),(right,r)):
        base=p[live,:,1]+(p[live,:,1]-p[live,:,0])
        target=base+1.5*w*w*second
        p[live,:,2]+=weight[live,None,None]*(target-p[live,:,2])
    return second


def patch(net,stations):
    """Interpolate one side of a seam. Return cubic controls between mesh rows.

    Interpolate *physical* derivatives along the seam, not the raw unequal
    handles. Both sides then have identical position, mixed derivative and
    second derivative at x=0 even between stations. Interpolate log lengths
    to keep the local changes of parameter regular.
    """
    tangent,accel,h=jet(net)
    def along(a):
        if len(a)==1:
            return np.broadcast_to(a[0],(len(stations),)+a.shape[1:])
        return CubicSpline(np.arange(len(a)),a,bc_type="natural")(stations)
    pos=along(net[...,0,:])
    t=along(tangent)
    require(np.all(norm(t)>1.e-8),"共边的横向切线反转","surface")
    h=np.exp(along(np.log(h)))
    d=h*t/norm(t)
    return np.stack((pos,pos+d,pos+2*d+1.5*h*h*along(accel),along(net[...,3,:])),axis=-2)


def sample_patch(net,stations,parameters):
    """Evaluate the physical join for tessellation. Output [station,skin,u,xyz]."""
    t=np.asarray(parameters,float)
    require(t.ndim==1 and np.all((t>=0)&(t<=1)),"接缝曲面参数应介于 0 和 1","surface")
    basis=np.stack([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3],axis=1)
    return np.einsum('ui,...ij->...uj',basis,patch(net,stations))


def compare_jets(first,second):
    """Both directions point away from the seam. Curvature is a vector."""
    u,a=first
    v,b=second
    def curvature(t,k):
        return k-t*np.sum(t*k,axis=-1,keepdims=True)
    delta=norm(curvature(u,a)-curvature(v,b))
    return dict(curvature_jump_per_mm=float(delta.max()),
                second_jump_per_mm=float(norm(a-b).max()),
                tangent_deg=float(np.degrees(np.arctan2(
                    norm(np.cross(u,v)),np.sum(-u*v,axis=-1,keepdims=True))).max()))


def seam_report(a,b):
    """Evaluate each skin independently at knots and interleaved midpoints."""
    t=.5*np.arange(2*len(a)-1)
    left,right=patch(a,t),patch(b,t)
    result=compare_jets(jet(left)[:2],jet(right)[:2])
    result["gap_mm"]=float(norm(left[...,0,:]-right[...,0,:]).max())
    return result


def guard(report,part,neighbor):
    require(report["second_jump_per_mm"]<1.e-7 and report["curvature_jump_per_mm"]<1.e-7,
            "共边二阶不连续，请用 retrace 联动接缝两侧的第二排控制点",
            "surface",part=part,neighbor=neighbor,**report)


def fork_stations(h,speed,m):
    # Station positions on each side of the neck in one signed parameter.
    return np.array([h[-1:-5:-1]-h[-1],np.arange(4)*speed/m])


def fork_fit(points,steps,columns,tips,tail_steps,stations,tangent,bend):
    """Interpolate a common second-order expansion at the fork.

    Use cubic samples rather than Bezier handles here: sharing the first
    two literal control rows would close up the split and duplicate faces.
    The free third-order terms separate the blades immediately. The fourth
    point on either side is untouched, as are the neck and the tip positions.
    """
    def fit(x,pole,end):
        delta=x[1:3,None,None,None]
        extent=x[3]
        cubic=((end-pole)-extent*(tangent+.5*extent*bend))/extent**3
        return pole+delta*(tangent+delta*(.5*bend+delta*cubic))
    start=(steps+1)*2*(columns*tips+1)
    trunk=points[:start].reshape(steps+1,2,-1,3)
    trunk[-2:-4:-1]=fit(stations[0],trunk[-1],trunk[-4])
    for j in range(tips):
        end=start+(tail_steps-1)*2*(columns+1)
        tail=points[start:end].reshape(tail_steps-1,2,columns+1,3)
        pole=trunk[-1,:,j*columns:(j+1)*columns+1]
        target=tail[2] if tail_steps>3 else points[end]
        tail[:2]=fit(stations[1],pole,target)
        start=end+1


def fork_jet(x,samples):
    """Recover physical derivatives independently from four stored rows."""
    scale=abs(x[-1])
    t=x[1:]/scale
    matrix=np.stack([t,t*t,t**3],axis=1)
    d,dd=np.einsum("ij,j...->i...",np.linalg.inv(matrix)[:2],samples[1:]-samples[0])
    d/=scale
    dd*=2./(scale*scale)
    speed=norm(d)
    require(np.all(speed>1.e-8),"分叉入口的发流退化","surface")
    return d/speed,dd/speed**2,speed


def fork_report(trunk,tail,tip,stations):
    """Check both lips, including the end columns of each blade."""
    left=fork_jet(stations[0],trunk[::-1])
    next_rows=tail[:3] if len(tail)>2 else np.concatenate([tail,np.broadcast_to(tip,trunk[:1].shape)])
    right=fork_jet(stations[1],np.concatenate([trunk[-1:],next_rows]))
    report=compare_jets((-left[0],left[1]),right[:2])
    report["speed_jump"]=float(np.max(abs(left[2]-right[2])))
    return report
