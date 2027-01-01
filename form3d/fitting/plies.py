"""Local deformation compatibility for incident faces and neighbouring plies."""
import numpy as np
from igl.copyleft import cgal
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import lsmr

from ..validation import require
from .guard import guarded


def conflicts(scene,names):
    # Keep original triangle indices. UV cuts must not count as collisions.
    result={}
    for i,a in enumerate(names):
        p=scene[a]
        _,ix,inv=np.unique(p.v,axis=0,return_index=True,return_inverse=True)
        pairs=cgal.remesh_self_intersections(p.v[ix],inv.ravel()[p.f],True,False)[2]
        result[a,a]=set(map(tuple,np.sort(pairs,axis=1).tolist()))
        for b in names[i+1:]:
            q=scene[b]
            hits=cgal.intersect_other(p.v,p.f,q.v,q.f,detect_only=True)[0]
            result[a,b]=set(map(tuple,hits.tolist()))
    return result


def compatible(scene,offsets,group):
    # Require the six points locally to follow one affine map. A nonsingular
    # affine map preserves disjointness. For nearly coplanar inputs the solve
    # is approximate, so always re-test using the actual triangles.
    names=list(offsets)
    xyz=np.vstack([scene[n].v for n in names])
    pos,ix,ids=np.unique(xyz,axis=0,return_index=True,return_inverse=True)
    cuts=np.cumsum([len(scene[n].v) for n in names])[:-1]
    mp=dict(zip(names,np.split(ids.ravel(),cuts)))
    cells=[]
    for key,pairs in group.items():
        if pairs:
            indices=np.array(sorted(pairs))
            cells.append(np.hstack([mp[n][scene[n].f[indices[:,k]]] for k,n in enumerate(key)]))
    cells=np.vstack(cells)
    d=np.vstack([offsets[n] for n in names])[ix]
    v=pos[cells]
    m=v-v.mean(1,keepdims=True)
    u=np.linalg.svd(np.concatenate((m,np.ones_like(m[:,:,:1])),axis=2),full_matrices=True)[0]
    coeff=u[:,:,4:].transpose(0,2,1)
    adj,where=np.unique(cells,return_inverse=True)
    rows=len(cells)*2
    cols=np.broadcast_to(where.reshape(-1,1,6),coeff.shape)
    C=coo_matrix((coeff.ravel(),(np.repeat(np.arange(rows),6),cols.ravel())),shape=(rows,len(adj))).tocsr()
    free=np.linalg.norm(d[adj],axis=1)>1.e-9
    m=C[:,free]
    rhs=C@d[adj]
    for i in range(3):
        d[adj[free],i]-=lsmr(m,rhs[:,i],damp=.045,atol=1e-9,btol=1e-9,maxiter=250)[0]
    return {n:d[j] for n,j in mp.items()}


def reconcile(scene,trial,names,baseline):
    group={k:set() for k in baseline}
    proposed={n:trial[n].v-scene[n].v for n in names}
    report=[]
    for i in range(7):
        hits=conflicts(trial,names)
        new={k:pairs-baseline[k] for k,pairs in hits.items()}
        report.append({"/".join(k):len(v) for k,v in new.items()})
        if not any(new.values()):
            return trial,dict(iterations=report,correction_mm=max(float(np.linalg.norm(
                trial[n].v-scene[n].v-d,axis=1).max()) for n,d in proposed.items()))
        require(sum(map(len,new.values()))<=4096,"布料穿插过多，请先调整裁片或固定位置")
        if not any(v-group[k] for k,v in new.items()):
            break
        for k,v in new.items():
            group[k].update(v)
        if i<6:
            involved={n for k,v in group.items() if v for n in k}
            selected={n:d for n,d in proposed.items() if n in involved}
            revised,_=guarded(scene,compatible(scene,selected,group),1.)
            trial={**trial,**{n:revised[n] for n in involved}}
    require(False,"保留褶面后仍有新增穿插，请改版型或降低强度","intersections",passes=report)
