"""Replay face-attached brush layers. No GPU, SciPy or Blender state needed."""
import numpy as np
from .shape_field import check, fields, number, vector, smooth


def triangles(faces):
    f=np.asarray(faces)
    if f.shape[1]==3:
        return f
    return f[:,[0,1,2,0,2,3]].reshape(-1,3)


def normalized(x):
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1.e-12)


def adjacency(f):
    e=np.stack([f,np.roll(f,-1,axis=1)],axis=2).reshape(-1,2)
    n=int(f.max())+1
    a,b=e.astype(np.int64,copy=False).T
    packed,count=np.unique(np.minimum(a,b)*n+np.maximum(a,b),return_counts=True)
    edges=np.column_stack(divmod(packed,n))
    return edges,np.unique(edges[count==1])


def mean_neighbors(v,edges):
    a,b=np.vstack([edges,edges[:,::-1]]).T
    degree=np.bincount(a,minlength=len(v))
    sums=np.stack([np.bincount(a,weights=x[b],minlength=len(v)) for x in v.T],1)
    return np.divide(sums,degree[:,None],out=v.copy(),where=degree[:,None]>0)


def neighborhood(v,edges,ids,centers,radius):
    # Grow from the actual triangle, not through nearby layers of a folded sheet.
    distance=np.full(len(v),np.inf)
    np.minimum.at(distance,ids.ravel(),np.linalg.norm(v[ids]-centers[:,None],axis=2).ravel())
    d=np.linalg.norm(v[edges[:,0]]-v[edges[:,1]],axis=1)
    a,b=edges.T
    active=distance<radius
    while active.any():
        near=active[a]|active[b]
        if not near.any():
            break
        start,end=a[near],b[near]
        new=distance.copy()
        np.minimum.at(new,start,distance[end]+d[near])
        np.minimum.at(new,end,distance[start]+d[near])
        active=(new<distance)&(new<radius)
        distance=new
    return distance


def falloff(v,edges,ids,anchors,radius,pressure):
    distances=neighborhood(v,edges,ids,anchors,radius*1.65)
    sel=np.flatnonzero(distances<radius*1.65)
    check(len(sel)>0,"网格过疏，先细分或加宽笔触")
    p=v[sel]
    best=np.full(len(sel),np.inf)
    target=np.empty_like(p)
    param=np.zeros(len(sel))
    for j in range(max(1,len(anchors)-1)):
        a=anchors[j]
        line=anchors[min(j+1,len(anchors)-1)]-a
        u=np.clip((p-a)@line/max(line@line,1.e-12),0,1)
        q=a+u[:,None]*line
        d=np.linalg.norm(p-q,axis=1)
        hit=d<best
        best[hit]=d[hit]
        target[hit]=q[hit]
        param[hit]=j+u[hit]
    # Euclidean distance provides a round profile. The surface distance guards
    # against influences leaking across a narrow return or an open seam.
    w=(1-smooth(best/radius))*(1-smooth((distances[sel]/radius-1.)/.65))
    w*=np.interp(param,np.arange(len(pressure)),pressure)
    return sel,w,target,param


def safe_delta(v,f,delta):
    tri=triangles(f)
    tri=tri[(delta!=0).any(axis=1)[tri].any(axis=1)]
    if not len(tri):
        return 1.
    def normals(points):
        x,y,z=points[tri].transpose(1,0,2)
        return np.cross(y-x,z-x)
    old=normals(v)
    sq=(old*old).sum(1)
    factor=1.
    for _ in range(12):
        now=normals(v+factor*delta)
        if np.all(((old*now).sum(1)>.10*sq)|(sq<1.e-18)):
            return factor
        factor*=.78
    raise ValueError("笔触导致翻面，增大半径或调整方向")


def apply_brush(v,f,tone,layer,columns=None):
    fields(layer,"id kind level radius_mm amount_mm strength anchors lock_rim direction_mm restrict_mm "
                 "limit_mm tone enabled pins pair_axis")
    kind=layer['kind']
    check(kind in ('drag','inflate','crease','pinch','flatten','smooth','tone'),"未知画面笔刷")
    data=layer['anchors']
    check(isinstance(data,list) and 0<len(data)<=1024,"笔触缺少有效附着点")
    ids=np.asarray([h["vertices"] for h in data])
    bary=np.asarray([vector(h["barycentric"]) for h in data])
    check(ids.dtype.kind in 'iu' and ids.shape==bary.shape and ids.min()>=0 and ids.max()<len(v)
          and bary.min()>=-1.e-5 and np.allclose(bary.sum(1),1),"笔触和原网格不匹配")
    centers=(v[ids]*bary[:,:,None]).sum(1)
    radius=number(layer['radius_mm'])
    limit=number(layer["limit_mm"])
    strength=number(layer.get('strength',1))
    pressure=[number(h.get('pressure',1)) for h in data]
    check(radius>0 and limit>0 and 0<=strength<=1 and min(pressure)>=0 and max(pressure)<=1,
          "请检查笔刷范围、强度和压力")
    edges,rim=adjacency(f)
    sel,w,target,param=falloff(v,edges,ids,centers,radius,pressure)
    w*=strength
    if layer.get('lock_rim',False):
        w[np.isin(sel,rim)]=0
    if layer.get("pins"):
        w[np.isin(sel,layer['pins'])]=0
    check(np.any(w>0),"笔触未覆盖可编辑顶点")
    p=v[sel]
    if kind=="drag":
        shifts=np.array([vector(h["delta_mm"]) for h in data])
        motion=np.column_stack([np.interp(param,np.arange(len(data)),a) for a in shifts.T])
    elif kind=="smooth":
        motion=mean_neighbors(v,edges)[sel]-p
    elif kind=="tone":
        check("tone" in layer and tone is not None,"当前曲面没有可调色阶")
        motion=np.zeros_like(p)
    else:
        tri=triangles(f)
        a,b,c=v[tri].transpose(1,0,2)
        normal=np.zeros_like(v)
        for col in tri.T:
            np.add.at(normal,col,np.cross(b-a,c-a))
        normal=normalized(normal)
        if kind=="flatten":
            n=normalized(np.sum(normal[sel]*w[:,None],axis=0))
            motion=((centers.mean(0)-p)@n)[:,None]*n
        elif kind=="pinch":
            n=normal[sel]
            inward=target-p
            motion=inward-n*(n*inward).sum(1)[:,None]
        else:
            n=normal[sel]
            if 'direction_mm' in layer:
                n=normalized(vector(layer['direction_mm']))
            depth=number(layer["amount_mm"])
            motion=n*(-abs(depth) if kind=="crease" else depth)
    if "restrict_mm" in layer:
        axis=normalized(vector(layer['restrict_mm']))
        motion=(motion@axis)[:,None]*axis
    delta=np.zeros_like(v)
    delta[sel]=motion*w[:,None]
    if "pair_axis" in layer:
        check(columns and layer["pair_axis"] in ("x","y","z"),"对称笔触需要开放控制网和反射轴")
        axis=("x","y","z").index(layer["pair_axis"])
        if "restrict_mm" in layer:
            check(abs(normalized(vector(layer["restrict_mm"]))[axis])<1.e-7 or
                  abs(normalized(vector(layer["restrict_mm"]))[axis])>1-1.e-7,"保护视角与反射轴不兼容")
        other=np.arange(len(v)).reshape(-1,columns)[:,::-1].ravel()
        coverage=np.zeros(len(v))
        coverage[sel]=w
        # Transfer the stronger stroke through matching UV columns. Average
        # ties (including the middle column) instead of applying pressure twice.
        mirror=delta[other]
        mirror[:,axis]*=-1
        weight=(np.sign(coverage[other]-coverage)+1)*.5
        delta+=weight[:,None]*(mirror-delta)
        coverage=np.maximum(coverage,coverage[other])
        if layer.get("lock_rim"):
            coverage[rim]=0
        if layer.get("pins"):
            coverage[layer["pins"]]=0
        delta[coverage==0]=0
        sel=np.flatnonzero(coverage)
        w=coverage[sel]
    peak=float(np.linalg.norm(delta,axis=1).max())
    check(peak<=limit+1.e-6,f"笔触峰值 {peak:.3f} mm 超出 {limit:g} mm")
    factor=safe_delta(v,f,delta)
    if "tone" in layer:
        x=number(layer["tone"])
        check(tone is not None and 0<=x<=1,"色阶需要在 0 到 1 之间")
        tone=tone.copy()
        tone[sel]+=(x-tone[sel])*w
    return v+delta*factor,tone,dict(id=layer["id"],affected=int(np.count_nonzero(w)),
                                  peak_mm=round(peak*factor,5),applied_fraction=round(factor,5))


def interpolate_grid(x,h,w,closed):
    """Prolong only the sculpt displacement, retaining the analytic base at the fine level."""
    grid=x.reshape(h,w,-1)
    col=np.zeros((h,w*2-int(not closed),grid.shape[-1]))
    col[:,::2]=grid
    col[:,1::2]=((grid+np.roll(grid,-1,axis=1))*.5)[:,:col.shape[1]//2]
    out=np.empty((h*2-1,col.shape[1],grid.shape[-1]))
    out[::2]=col
    out[1::2]=(col[1:]+col[:-1])*.5
    return out.reshape((-1,)+x.shape[1:])


def retopologize(v,rows,cols,rect):
    # Transfinite interpolation: replace the interior with a ruled patch that
    # exactly shares its four boundary curves with the remainder of the surface.
    x0,y0,x1,y1=rect
    check(0<=x0<x1-1<cols-1 and 0<=y0<y1-1<rows-1,"重建区需要有效的内部网格")
    a=v.reshape(rows,cols,3)[y0:y1+1,x0:x1+1]
    u=np.linspace(0,1,a.shape[1])[None,:,None]
    t=np.linspace(0,1,a.shape[0])[:,None,None]
    lr=a[:,0:1]*(1-u)+a[:,-1:]*u
    bridge=(a[:1]-lr[:1])*(1-t)+(a[-1:]-lr[-1:])*t
    delta=np.zeros_like(v)
    delta.reshape(rows,cols,3)[y0+1:y1,x0+1:x1]=(lr+bridge-a)[1:-1,1:-1]
    return delta
