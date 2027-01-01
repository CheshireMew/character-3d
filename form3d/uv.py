"""UV layout on export copies. Source order remains editable in the project."""
from dataclasses import replace

import numpy as np
from numba import njit

from .validation import fields, require


def split_corners(p):
    """Only split render/export copies. Editable vertices keep their source IDs."""
    if p.corners is None:
        return p, None
    require(p.corners.shape == (*p.f.shape, 2), "底模 UV 与三角面不匹配", part=p.name)
    rows = np.c_[p.f.ravel(), p.corners.reshape(-1,2)]
    unique, inverse = np.unique(rows, axis=0, return_inverse=True)
    ix = unique[:,0].astype(int)
    return replace(p, v=p.v[ix], f=inverse.reshape(p.f.shape), corners=None,
                   art=np.c_[unique[:,1:],p.art[ix,2:]], shading=p.normals[ix],
                   skin=p.skin[ix] if p.skin is not None else None,
                   source_ids=p.source_ids[ix] if p.source_ids is not None else ix), ix


def layout(parts, spec):
    import xatlas
    fields(spec,"parts resolution padding")
    names=spec.get("parts",[k for k,p in parts.items() if not p.has_uv])
    require(isinstance(names,list) and names and len(names)==len(set(names)) and set(names)<=parts.keys(),
            "请选择需要展开的新部件")
    pack=xatlas.PackOptions()
    pack.resolution=spec.get("resolution",1024)
    pack.padding=spec.get("padding",4)
    require(32<=pack.resolution<=8192 and 0<=pack.padding<pack.resolution//4,"图集尺寸或间距不合适")
    atlas=xatlas.Atlas()
    for name in names:
        p=parts[name]
        require(not p.has_uv,"已有 UV，拒绝自动重排",part=name)
        atlas.add_mesh(p.v.astype('f'),p.f.astype('uint32'))
    atlas.generate(pack_options=pack)
    result=dict(parts)
    mapping={}
    for i,name in enumerate(names):
        p=parts[name]
        old,f,uv=atlas.get_mesh(i)
        require(np.array_equal(old[f],p.f),"UV 展开改变了源三角面次序")
        mapping[name]=old
        result[name]=replace(p,v=p.v[old],f=f,shading=p.normals[old],
            source_ids=(p.source_ids[old] if p.source_ids is not None else old),
            skin=p.skin[old] if p.skin is not None else None,
            origin=dict(p.origin or {},_color_only=False),
            art=np.c_[uv,p.art[old,2:] if p.art is not None else np.ones((len(old),4))])
    return result,mapping,dict(width=atlas.width,height=atlas.height,charts=atlas.chart_count,
                               padding=pack.padding,parts=names)


def tangents(p):
    uv=p.art[:,:2].astype(float)
    a,b,c=p.f.T
    dp,dq=p.v[b]-p.v[a],p.v[c]-p.v[a]
    du,dv=uv[b]-uv[a],uv[c]-uv[a]
    det=du[:,0]*dv[:,1]-du[:,1]*dv[:,0]
    u=np.zeros_like(p.v)
    v=np.zeros_like(p.v)
    for ix in (a,b,c):
        np.add.at(u,ix,(dp*dv[:,1:]-dq*du[:,1:])*np.sign(det[:,None]))
        np.add.at(v,ix,(dq*du[:,:1]-dp*dv[:,:1])*np.sign(det[:,None]))
    n=p.normals
    u-=n*(u*n).sum(1,keepdims=True)
    bad=np.linalg.norm(u,axis=1)<1e-10
    u[bad]=np.cross(n[bad],np.eye(3)[abs(n[bad]).argmin(1)])
    u/=np.maximum(np.linalg.norm(u,axis=1,keepdims=True),1e-12)
    return np.c_[u,np.where((np.cross(n,u)*v).sum(1)<0,-1.,1.)]


@njit
def occupancy(uv,faces,labels,size):
    image=np.zeros((size,size),np.int32)
    overlaps=0
    for j in range(len(faces)):
        i,k,l=faces[j]
        a,b,c=uv[i]*size,uv[k]*size,uv[l]*size
        d,e=b-a,c-a
        area=d[0]*e[1]-d[1]*e[0]
        if abs(area)<1e-12:
            continue
        for y in range(max(0,int(min(a[1],b[1],c[1]))),min(size,1+int(max(a[1],b[1],c[1])))):
            for x in range(max(0,int(min(a[0],b[0],c[0]))),min(size,1+int(max(a[0],b[0],c[0])))):
                # Offset the sample slightly to avoid counting shared diagonals twice.
                dx,dy=x+.49997-a[0],y+.50003-a[1]
                s=(dx*e[1]-dy*e[0])/area
                t=(d[0]*dy-d[1]*dx)/area
                if s>0 and t>0 and s+t<1:
                    if image[y,x]!=0:
                        overlaps+=1
                    image[y,x]=labels[j]+1
    return image,overlaps


def inspect(p, design, size=256, padding=2):
    from scripts.uv_atlas import fragmentation
    p=split_corners(p)[0]
    if not p.has_uv:
        return dict(state="not_applicable",reason="no_uv")
    import igl
    from scipy.ndimage import maximum_filter,minimum_filter
    from .character_regions import identify
    require(type(size) is int and 32<=size<=2048 and type(padding) is int and 0<=padding<=64,"采样分辨率或留白越界")
    uv=p.art[:,:2].astype(float)
    f=p.f
    v=p.v[f]
    area=np.linalg.norm(np.cross(v[:,1]-v[:,0],v[:,2]-v[:,0]),axis=1)
    e1=uv[f[:,1]]-uv[f[:,0]]
    e2=uv[f[:,2]]-uv[f[:,0]]
    signed=e1[:,0]*e2[:,1]-e1[:,1]*e2[:,0]
    ratio=np.sqrt(abs(signed)/np.maximum(area,1e-14))*size
    valid=(area>1e-12)&(abs(signed)>1e-14)
    density=np.percentile(ratio[valid],[5,50,95]).tolist() if valid.any() else []
    # Singular value ratio of the UV-to-surface derivative, independent of model scale.
    du=(v[:,1]-v[:,0])*e2[:,1:]- (v[:,2]-v[:,0])*e1[:,1:]
    dv=(v[:,2]-v[:,0])*e1[:,:1]- (v[:,1]-v[:,0])*e2[:,:1]
    trace=(du*du+dv*dv).sum(1)
    disc=np.sqrt(np.maximum(0,trace**2-4*(area*signed)**2))
    stretch=(trace+disc)/(2*np.maximum(area*abs(signed),1e-30))
    # Corners are already split. A single shared vertex or collapsed UV bridge
    # must not turn two separate islands into one and hide their padding issue.
    mapped=f[valid]
    labels=igl.facet_components(mapped)[1].ravel() if len(mapped) else np.empty(0,dtype=np.int64)
    fragments=fragmentation(labels,area[valid],np.flatnonzero(valid))
    raster,overlap=occupancy(uv,mapped,labels,size)
    width=2*padding+1
    lo=minimum_filter(np.where(raster>0,raster,len(mapped)+2),size=width)
    hi=maximum_filter(raster,size=width)
    close=int(np.sum((raster>0)&(lo!=hi)))
    allow=any(design["roles"][k].get("mirror_uv") for k in identify(design,p.name))
    outside=int(np.count_nonzero(((uv<0)|(uv>1)).any(1)))
    return dict(state="review" if outside or ((overlap or close) and not allow) or not valid.all() else "measured",
                samples=size,overlap_samples=int(overlap),near_island_samples=close,padding_px=padding,
                out_of_bounds=outside,degenerate=int((~valid).sum()),density_px_mm=density,
                stretch_p95=float(np.percentile(stretch[valid],95)) if valid.any() else None,
                islands=fragments["islands"],fragmentation=fragments,
                degenerate_faces=np.flatnonzero(~valid)[:8].tolist(),
                mirrored_faces=int((signed<0).sum()),mirror_declared=allow)
