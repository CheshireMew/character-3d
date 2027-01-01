"""Constrain an embedded accessory at the original mesh intersection segments."""
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import lsmr
from igl.copyleft import cgal
from ..validation import require


def bind(scene,deltas,a,b,measure=False):
    p,q=scene[a],scene[b]
    require(a in deltas and b in deltas,"接合的两层需一起求解")
    hits=cgal.intersect_other(p.v,p.f,q.v,q.f,detect_only=True)[0]
    require(len(hits)>0,"未找到嵌接位置")
    v=np.vstack((p.v,q.v))
    f,g=p.f[hits[:,0]],q.f[hits[:,1]]+len(p.v)
    indices,coeff=[],[]
    for i,j in ((f,g),(g,f)):
        t,u,w=v[j].transpose(1,0,2)
        e,h=u-t,w-t
        n=np.cross(e,h)
        for k in range(3):
            x,y=i[:,k],i[:,(k+1)%3]
            start,d=v[x],v[y]-v[x]
            dot=lambda m,o:(m*o).sum(1)
            denom=dot(n,d)
            good=abs(denom)>1.e-11
            ray=np.cross(start-t,e)
            z=np.cross(d,h)
            denom=np.where(good,-denom,1.)
            s=dot(h,ray)/denom
            r=dot(start-t,z)/denom
            l=dot(d,ray)/denom
            ok=good&(s>=0)&(s<=1)&(r>=0)&(l>=0)&(r+l<=1)
            indices.append(np.c_[x,y,j][ok])
            coeff.append(np.c_[1-s,s,r+l-1,-r,-l][ok])
    ids=np.vstack(indices)
    mat=np.vstack(coeff)
    require(len(ids)>0,"交点退化，请检查共面或重合的面")
    _,ix,inv=np.unique(v,axis=0,return_index=True,return_inverse=True)
    inv=inv.ravel()
    # Local solve on the actual contacting vertices, independent of scene size.
    local,where=np.unique(inv[ids],return_inverse=True)
    C=coo_matrix((mat.ravel(),(np.repeat(np.arange(len(ids)),5),where.ravel())),
                 shape=(len(ids),len(local))).tocsr()
    d=np.vstack((deltas[a],deltas[b]))[ix]
    before=C@d[local]
    if measure:
        return float(np.linalg.norm(before,axis=1).max())
    for k in range(3):
        if np.any(before[:,k]):
            d[local,k]-=lsmr(C,before[:,k],damp=.65,atol=1e-8,btol=1e-8,maxiter=320)[0]
    after=C@d[local]
    deltas[a],deltas[b]=np.split(d[inv],[len(p.v)])
    return dict(pair=[a,b],points=len(ids),initial_mm=float(np.linalg.norm(before,axis=1).max()),
                residual_mm=float(np.linalg.norm(after,axis=1).max()))
