"""Bound rest-shape edits before they enter the project."""
from dataclasses import replace
import numpy as np
from scipy.spatial import cKDTree
from ..validation import require
from .settle import smooth


def vectors(part,v):
    a,b,c=v[part.f].transpose(1,0,2)
    return np.cross(b-a,c-a)


def tilt(part,v):
    n=vectors(part,part.v)
    after=vectors(part,v)
    return ((n*after).sum(1)<=.08*(n*n).sum(1))&((n*n).sum(1)>1.e-18)


def project(scene,delta):
    # Correct the signed area in the original tangent plane, by the
    # minimum-norm displacement along its gradient. Keep shared UVs welded.
    keys=list(delta)
    xyz=np.vstack([scene[k].v for k in keys])
    _,ix,ids=np.unique(xyz,axis=0,return_index=True,return_inverse=True)
    ids=ids.ravel()
    x=xyz[ix]
    d=np.vstack([delta[k] for k in keys])[ix]
    free=np.linalg.norm(d,axis=1)>1e-10
    maps=np.split(ids,np.cumsum([len(delta[k]) for k in keys])[:-1])
    faces=np.vstack([m[scene[k].f] for k,m in zip(keys,maps)])
    a,b,c=x[faces].transpose(1,0,2)
    n=np.cross(b-a,c-a)
    area=np.sum(n*n,axis=1)
    count=0
    all_ids=np.arange(len(faces))
    for it in range(480):
        if not it%16:
            active=all_ids
        j=faces[active]
        a,b,c=(x[j]+d[j]).transpose(1,0,2)
        sign=(np.cross(b-a,c-a)*n[active]).sum(1)
        bad=(sign<area[active]*.14)&(area[active]>1e-18)
        if not bad.any():
            if len(active)==len(all_ids):
                break
            active=all_ids
            continue
        count+=int(bad.sum())
        active=active[bad]
        j=j[bad]
        grad=np.cross(np.stack([b[bad]-c[bad],c[bad]-a[bad],a[bad]-b[bad]],1),n[active,None,:])
        grad*=free[j,None]
        impulse=(.26*area[active]-sign[bad])/np.maximum((grad*grad).sum((1,2)),1e-32)
        correction=grad*impulse[:,None,None]
        multiplicity=np.bincount(j.ravel(),minlength=len(x))
        np.add.at(d,j,correction/multiplicity[j,None])
    return {k:d[m] for k,m in zip(keys,maps)},count


def guarded(scene,offsets,scale):
    require(np.isfinite(scale) and 0<scale<=1.5,"候选强度无效")
    delta={k:v*scale for k,v in offsets.items()}
    # Share the same falloff between pieces at common seams. Protect any
    # poorly conditioned triangles instead of dropping them from the audit.
    protected=0
    if any(tilt(scene[k],scene[k].v+d).any() for k,d in delta.items()):
        delta,protected=project(scene,delta)
    for radius in [6,12,24,48,96,192]:
        points=[]
        for k,d in delta.items():
            p=scene[k]
            bad=tilt(p,p.v+d)
            if bad.any():
                points.append(p.v[p.f[bad].ravel()])
                protected+=int(bad.sum())
        if not points:
            break
        tree=cKDTree(np.vstack(points))
        for k,d in delta.items():
            d*=smooth(tree.query(scene[k].v,distance_upper_bound=radius)[0]/radius)[:,None]
    updated=dict(scene)
    peak=0.
    for k,d in delta.items():
        p=scene[k]
        v=p.v+d
        require(not tilt(p,v).any(),f"{k} 仍会翻面，降低求解强度","flipped")
        peak=max(peak,float(np.linalg.norm(d,axis=1).max()))
        # Rotate custom normals by the local change of the geometric normal.
        shading=p.shading
        if shading is not None:
            def normals(verts):
                n=vectors(p,verts)
                out=np.zeros_like(verts)
                for j in range(3):
                    np.add.at(out,p.f[:,j],n)
                return out/np.maximum(np.linalg.norm(out,axis=1)[:,None],1.e-12)
            a,b=normals(p.v),normals(v)
            axis=np.cross(a,b)
            c=np.cross(axis,shading)
            shading=shading+c+np.cross(axis,c)/np.maximum(1+(a*b).sum(1)[:,None],1.e-6)
        updated[k]=replace(p,v=v,shading=shading)
    require(peak>1.e-7,"选区无可见形变","unchanged")
    return updated,dict(peak_mm=peak,protected_faces=protected,flipped=0)
