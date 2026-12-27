"""Relief, piping, topstitching and zipper components sewn into material space."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from .geometry import fields, positive, require, vec
from .surfaces import count, sample, layout, strip_faces


def folds(rows,nu,nv,closed):
    # Gaussian fold section of models/coat.ts, generalized to sloping or curved centre lines.
    u=np.linspace(0,1,nu+int(not closed),endpoint=not closed)[None,:]
    v=np.linspace(0,1,nv+1)[:,None]
    lift=np.zeros((len(v),u.size))
    for r in rows:
        fields(r,"center width height_mm fade")
        width=positive(r["width"],"width")
        require(width*nu>=1,"褶皱窄于一列顶点，加密横向 samples")
        path=r["center"]
        if isinstance(path,list):
            require(len(path)>=2,"褶线至少两点，从下到上")
            center=PchipInterpolator(np.linspace(0,1,len(path)),vec(path,len(path)))(v)
        else:
            center=float(path)
        a,b=vec(r.get("fade",[1,0]),2)
        require(0<=min(a,b)<max(a,b)<=1,"fade 指定开始和结束的高度")
        t=np.clip((v-a)/(b-a),0,1)
        d=u-center
        if closed:
            d=(d+.5)%1-.5
        lift+=r["height_mm"]*np.exp(-(d/width)**2)*t*t*(3-2*t)
    return lift[...,None]


def coordinates(part):
    spec=part.origin
    if spec["kind"]=="sewing":
        return np.array(spec["_on"]).T
    u0,u1,v0,v1=spec["span"]
    if spec["kind"]=="drape":
        a,b,_=np.array(spec["_uvh"]).T
        return u0+(u1-u0)*a,v0+(v1-v0)*b
    ny,nx,closed=layout(spec)
    uv=np.meshgrid(np.linspace(u0,u1,nx,endpoint=not closed),np.linspace(v0,v1,ny))
    return tuple(np.tile(x.ravel(),2) for x in uv)


def sewing(spec,parent):
    fields(spec,"kind id parent line detail samples count width_mm height_mm gap_mm slider color locked _on bind _rig")
    path=np.array([vec(p,2) for p in spec["line"]])
    require(len(path)>=2 and np.all((path[:,1]>=0)&(path[:,1]<=1)),"检查曲面路线")
    closed=layout(parent.origin)[2]
    require(closed or np.all((path[:,0]>=0)&(path[:,0]<=1)),"已越过开放衣片")
    steps=count(spec.get("samples",72),4,2048)
    detail=spec["detail"]
    require(detail in ("piping","stitches","tape","teeth","pull"),"检查缝制类型")
    width=positive(spec.get("width_mm",2.),"width_mm")
    height=positive(spec.get("height_mm",1.),"height_mm")
    gap=float(spec.get("gap_mm",0))
    intervals=count(spec.get("count",32),2,1024)
    slide=spec.get("slider",.8)
    require(0<slide<1,"拉头位置需要在 0 和 1 之间")
    # Sample the centre line in material coordinates. Resample by length for even teeth.
    t=np.linspace(0,1,max(steps*3,intervals*3,96))
    uv=PchipInterpolator(np.linspace(0,1,len(path)),path,axis=0)(t)
    raw=sample(parent,*uv.T,paired=True)
    distance=np.r_[0,np.cumsum(np.linalg.norm(np.diff(raw,axis=0),axis=1))]
    require(np.min(np.diff(distance))>1.e-8,"缝线路径含重复点")
    length=distance[-1]
    if "_on" not in spec:
        stations=PchipInterpolator(distance/length,uv,axis=0)
    verts,faces,uvs=[],[],[]
    cursor=0
    def sweep(a,b,n,shape,offset=0.,z=0.):
        nonlocal cursor
        m=len(shape)
        if "_on" in spec:
            at=stored[cursor:cursor+m*(n+1):m]
        else:
            at=stations(np.linspace(a,b,n+1))
        u,v=at.T
        def at_uv(x,y):
            return sample(parent,x if closed else np.clip(x,0,1),np.clip(y,0,1),paired=True)
        center=at_uv(u,v)
        du=at_uv(u+.0001,v)-at_uv(u-.0001,v)
        dv=at_uv(u,v+.0001)-at_uv(u,v-.0001)
        def unit(x):
            norm=np.linalg.norm(x,axis=1,keepdims=True)
            require(norm.min()>1e-10,"缝线截面退化")
            return x/norm
        out=unit(np.cross(du,dv))
        cross=unit(np.cross(np.gradient(center,axis=0),out))
        # The loop runs from local +X towards the outward normal.
        w,h=np.array(shape).T
        points=center[:,None,:]+cross[:,None,:]*(w+offset)[None,:,None]+out[:,None,:]*(h+gap+z)[None,:,None]
        verts.append(points.reshape(-1,3)); uvs.append(np.repeat(at,m,axis=0))
        grid=cursor+np.arange((n+1)*m).reshape(n+1,m)
        cursor+=grid.size
        faces.append(strip_faces(grid,True)[:,::-1])
        for ring in (grid[0],grid[-1,::-1]):
            faces.append(np.array([[ring[0],ring[i],ring[i+1]] for i in range(1,m-1)]))
    if "_on" in spec:
        stored=np.asarray(spec["_on"])
    def box(w,h):
        return [(-w*.5,0),(w*.5,0),(w*.5,h),(-w*.5,h)]
    if detail=="piping":
        angle=np.arange(12)*np.pi/6
        sweep(0,1,steps,np.c_[.5*width*np.cos(angle),height*(.45+.55*np.sin(angle))])
    if detail=="stitches":
        angle=np.arange(8)*np.pi/4
        for i in range(intervals):
            sweep((i+.12)/intervals,(i+.88)/intervals,2,np.c_[.5*width*np.cos(angle),height*(.35+.65*np.sin(angle))])
    if detail=="tape":
        for side in (-1,1):
            sweep(0,1,steps,box(width*.49,height),side*.255*width)
    if detail=="teeth":
        for i in range(intervals):
            for side in (-1,1):
                start=i+(.05 if side<0 else .55)
                sweep(start/intervals,(start+.4)/intervals,1,box(width*.58,height),side*.21*width)
    if detail=="pull":
        half=min(.7*width/length,.8*slide,.8*(1-slide))
        sweep(slide-half,slide+half,6,box(width,height))
        start=max(0,slide-half*3.5)
        for side in (-1,1):
            sweep(start,slide,8,box(.14*width,.42*height),side*width*.29,height)
        for a in (start,slide-.32*half):
            sweep(a,a+.32*half,2,box(.72*width,.42*height),0,height)
    if "_on" not in spec:
        spec["_on"]=np.vstack(uvs).tolist()
    return np.vstack(verts),np.vstack(faces)
