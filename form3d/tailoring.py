"""Relief, piping, topstitching and zipper components sewn into material space."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from .validation import fields, positive, require, vec
from .surface_grid import count, sample, layout, strip_faces, solid_sheet


def validate_opacity(spec):
    value=spec.get("opacity",1.)
    require(type(value) in (int,float) and 0 < value <= 1, "opacity 需要大于 0 且不超过 1")
    shade=spec.get("fold_shade",0.)
    require(type(shade) in (int,float) and 0<=shade<=1, "fold_shade 需要 0 到 1 之间的数")
    if shade:
        require("puff" in spec or (spec.get("detail")=="ruffle" and "rows" in spec),
                "褶影需要灯笼袖或多排 ruffle")


def puff_phase(u,v,params):
    twist,phase=np.deg2rad([params.get("twist_deg",0),params.get("phase_deg",0)])
    a=2*np.pi*u
    return (params.get("count",9)*(a+twist*(v-.5))+phase
            +.41*np.sin(2*a+3*v)+.22*np.sin(3*a-4*v))


def cloth_colors(part):
    """Linear vertex multipliers for material preview and GLB, before any UV splits."""
    spec=part.origin or {}
    gain=spec.get("fold_shade",0.)
    if not gain:
        return None
    if "puff" in spec:
        nu,nv=spec["samples"]
        u=np.arange(nu)[None,:]/nu
        v=np.linspace(0,1,nv+1)[:,None]
        angle=puff_phase(u,v,spec["puff"])
        valley=(.5+.5*np.cos(angle))**2
        wrist=np.exp(-((v-.12)/.115)**2)
        upper=np.clip((v-.55)/.45,0,1)**2
        pinch=spec["puff"].get("pinch",.42)
        dark=.78*upper+.34*wrist+pinch*(.54+.46*wrist)*valley
        # The return folds transmit less light than the broad single spans.
        transmission=.36*pinch*(1.-valley)*(1.-.82*upper)*(1.-.73*wrist)
    else:
        nv=spec["rows"]
        nu=len(part.v)//(2*(nv+1))
        u=np.arange(nu)[None,:]/spec.get("samples",nu)
        v=np.linspace(0,1,nv+1)[:,None]
        phase=2*np.pi*spec.get("count",32)*u+np.deg2rad(spec.get("phase_deg",0))
        valley=.5-.5*np.sin(phase)
        gather=.5-.5*np.sin(spec.get("gather_ratio",2)*phase+.58*np.sin(6*np.pi*u)+.34)
        dark=.76*(1-v)**2+.52*valley**2+.32*gather**2*np.sin(np.pi*v)**2
        transmission=np.zeros_like(dark)
    depth=gain*np.clip(dark,0,1)
    tint=1-depth[...,None]*np.array([.96,.99,.80])
    rgba=np.dstack((tint,1-gain*transmission*(spec.get("opacity",1.)<1)))
    return np.tile(rgba.reshape(-1,4),(2,1)).astype("f4")


def puff(params, nu, nv, closed):
    """Extra clearance over a sleeve block, pinned at both sewn ends."""
    fields(params,"bulge_mm peak count pinch twist_deg phase_deg")
    require(closed and nv>=12, "灯笼袖需要闭合衣片，纵向至少 12 段")
    radius=positive(params["bulge_mm"],"bulge_mm")
    folds=count(params.get("count",9),3,128)
    require(nu>=folds*12, "灯笼袖每褶至少需要 12 段横向采样")
    peak,pinch,twist,phase=vec([params.get("peak",.32),params.get("pinch",.42),
                                params.get("twist_deg",0),params.get("phase_deg",0)],4)
    require(.1<=peak<=.9 and 0<=pinch<=1, "peak 应为 0.1 到 0.9，pinch 应为 0 到 1")
    require(abs(twist)*folds<=60*nv,"扭转过大，请增加纵向采样")
    v=np.linspace(0,1,nv+1)[:,None]
    # Broad outside of the balloon, a quicker return into the wrist.
    # Keep one interval of seam allowance at both ends. The panel offset and
    # attached trims use the end normals, not just the end centre positions.
    seam=1./nv
    dist=np.where(v<peak,(peak-v)/(peak-seam),(v-peak)/(1-peak-seam))
    dist[[0,1,-2,-1]]=1.
    fullness=np.maximum(0.,1.-dist**2)**1.45
    phi=puff_phase(np.arange(nu)[None,:]/nu,v,params)
    valley=(.5+.5*np.cos(phi))**2
    strength=.35+.65*dist
    return (radius*fullness*(1-pinch*strength*valley))[...,None]


def folds(rows,nu,nv,closed):
    # Compact raised-cosine ridges end exactly at their material-space support.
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
        lift+=r["height_mm"]*(.5+.5*np.cos(np.pi*np.clip(d/(2*width),-1.,1.)))*t*t*(3-2*t)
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


def flounce(spec, parent, at, loop, intervals, rows, width, thick, gap):
    """Sweep a gathered strip. Station zero is shared across a complete loop."""
    u,v = at.T
    inner = spec.get("layer")=="inner"
    closed = layout(parent.origin)[2]
    def surface(x,y):
        return sample(parent, x if closed else np.clip(x,0,1), np.clip(y,0,1), paired=True,inner=inner)
    def unit(x):
        length = np.linalg.norm(x,axis=-1,keepdims=True)
        require(length.min()>1e-10, "褶边路径或厚度方向退化")
        return x/length
    def across(x):
        return (np.roll(x,-1,axis=-2)-np.roll(x,1,axis=-2) if loop
                else np.gradient(x,axis=-2))
    ny,nx,_ = layout(parent.origin)
    du = surface(u+1/nx,v)-surface(u-1/nx,v)
    dv = surface(u,v+1/ny)-surface(u,v-1/ny)
    normal = unit(np.cross(du,dv))
    root = surface(u,v)
    down = unit(np.cross(across(root),normal))
    # The same bottom hem drops down even when sewn onto the lining or reversed.
    if "edge" in spec:
        toward = {"bottom":-dv,"top":dv,"left":-du,"right":du}[spec["edge"]]
        if np.sum(down*toward)<0:
            down = -down
    out = -normal if inner else normal
    turn,curl,phase,lift = vec([spec.get("turn_deg",0),spec.get("curl_deg",0),
                                spec.get("phase_deg",0),spec.get("lift_mm",.23*width)],4)
    arc = np.linspace(0,1,len(u),endpoint=not loop)
    angle = 2*np.pi*intervals*arc+np.deg2rad(phase)
    # Spread the crowns of deep gathers and narrow the returns between them.
    # Keep the phase periodic at the join and monotone even for large lifts.
    pitch = np.linalg.norm(np.diff(root,axis=0),axis=1).sum()
    if loop:
        pitch += np.linalg.norm(root[-1]-root[0])
    slope = 2*np.pi*intervals*abs(lift)/pitch
    wave = np.sin(angle + (.25*slope/(1+slope))*np.sin(2*angle))
    gather,scallop = vec([spec.get("gather_mm",0),spec.get("scallop_mm",0)],2)
    require(0<=gather<=width*.4 and 0<=scallop<=width*.25,
            "抽褶深度不超过布宽的 40%，波边落差不超过 25%")
    if gather or scallop:
        require(rows>=6 and len(arc)-int(not loop)>=12*intervals,
                "细抽褶需要至少 6 排且每个主褶至少 12 段")
    # A second, finer gather fans out from the heading. Its crests alternate
    # against the main lobes. Periodic modulation keeps the seam continuous.
    ratio = count(spec.get("gather_ratio",2),1,8)
    if gather:
        require(len(arc)-int(not loop)>=6*intervals*ratio,"根部每道细褶至少需要六段采样")
    secondary = np.sin(ratio*angle+.58*np.sin(2*np.pi*arc*3)+.34)
    length_wave = np.cos(angle+.31)+.23*np.cos(2*angle-.41)
    # Integrate a rotating tangent along the cloth. Ease out the gathers at the
    # seam so phase or amplitude edits cannot shift either edge of the join.
    def direction(t):
        angle = np.deg2rad(turn+curl*t**2)
        forward = down*np.cos(angle)+out*np.sin(angle)
        side = out*np.cos(angle)-down*np.sin(angle)
        # Derivatives of t² and 16 t² (1-t)² vanish at the seam. The fine
        # gather relaxes again before the free scalloped lip.
        # For the pair, fine gathers peak one third of the way down the cloth.
        fine=(2*t*(1-t)**3*(1-3*t)/(1/3)**2/(2/3)**4 if "_pair" in spec
              else 32*t*(1-t)*(1-2*t))
        rise=2*t*lift*wave[:,None]+gather*fine*secondary[:,None]
        drop=2*t*scallop*length_wave[:,None]
        return forward*(1+drop/width) + side*(rise/width)
    t = np.linspace(0,1,rows+1)[:,None,None]
    step = direction((t[1:]+t[:-1])/2)*(width/rows)
    # Gap is measured to the nearer face of the seam. Keep the entire strip
    # on the selected side instead of burying half its thickness in the panel.
    require(abs(turn)<90,"多排褶边的起始角需在 -90 到 90 度之间")
    root = root + out*(gap+.5*thick*np.cos(np.deg2rad(turn)))
    xyz = root + np.concatenate((np.zeros_like(step[:1]),step.cumsum(axis=0)))
    sheet_normal = unit(np.cross(across(xyz),direction(t)))
    if "_on" not in spec:
        spec["_on"] = np.tile(at,(2*(rows+1),1)).tolist()
    return solid_sheet(xyz,sheet_normal,loop,-thick/2,thick)


def sewing(spec,parent):
    fields(spec,"kind id _pair gather_ratio parent line edge interval layer detail samples count width_mm height_mm gap_mm slider color locked _on bind _rig phase_deg turn_deg lift_mm rows curl_deg gather_mm scallop_mm opacity fold_shade")
    validate_opacity(spec)
    require(("line" in spec)!=("edge" in spec),"缝线使用曲面路线或裁片边界之一")
    require(spec.get("layer","outer") in ("inner","outer"),"缝线应指定内层或外层")
    if "edge" in spec:
        edges=dict(top=[[0,1],[1,1]],bottom=[[0,0],[1,0]],left=[[0,0],[0,1]],right=[[1,0],[1,1]])
        require(spec["edge"] in edges,"请指定 top、bottom、left 或 right")
        first,last=np.asarray(edges[spec["edge"]])
        t=vec(spec.get("interval",[0,1]),2)
        require(t[0]!=t[1] and np.all((t>=0)&(t<=1)),"裁片边界区间不合法")
        path=first+t[:,None]*(last-first)
    else:
        require("interval" not in spec,"interval 只适用于边界")
        path=np.array([vec(p,2) for p in spec["line"]])
    require(len(path)>=2 and np.all((path[:,1]>=0)&(path[:,1]<=1)),"检查曲面路线")
    closed=layout(parent.origin)[2]
    require(closed or np.all((path[:,0]>=0)&(path[:,0]<=1)),"已越过开放衣片")
    detail=spec["detail"]
    require(detail in ("piping","stitches","tape","teeth","pull","ruffle"),"检查缝制类型")
    require(detail=="ruffle" or not {"phase_deg","turn_deg","lift_mm","rows","curl_deg"}.intersection(spec),"褶边参数仅用于 ruffle")
    require("curl_deg" not in spec or "rows" in spec,"curl_deg 需要多排褶边 rows")
    if {"gather_mm","scallop_mm","gather_ratio"}.intersection(spec):
        require(detail=="ruffle" and "rows" in spec,"抽褶与波边需要多排 ruffle")
    width=positive(spec.get("width_mm",2.),"width_mm")
    height=positive(spec.get("height_mm",1.),"height_mm")
    gap=float(spec.get("gap_mm",0))
    intervals=count(spec.get("count",32),2,1024)
    density=16 if spec.get("gather_mm") or spec.get("scallop_mm") else 8
    steps=count(spec.get("samples",max(72,intervals*density) if detail=="ruffle" else 72),4,2048)
    if detail=="ruffle" and "rows" in spec:
        spec.setdefault("samples",steps)
    slide=spec.get("slider",.8)
    require(0<slide<1,"拉头位置需要在 0 和 1 之间")
    # Sample the centre line in material coordinates. Resample by length for even teeth.
    t=np.linspace(0,1,max(steps*3,intervals*3,96))
    uv=PchipInterpolator(np.linspace(0,1,len(path)),path,axis=0)(t)
    inner=spec.get("layer")=="inner"
    raw=sample(parent,*uv.T,paired=True,inner=inner)
    distance=np.r_[0,np.cumsum(np.linalg.norm(np.diff(raw,axis=0),axis=1))]
    require(np.min(np.diff(distance))>1.e-8,"缝线路径含重复点")
    length=distance[-1]
    if "_on" not in spec:
        stations=PchipInterpolator(distance/length,uv,axis=0)
    if detail=="ruffle":
        require(steps>=intervals*6,"每个褶皱至少需要六段 samples")
        if "rows" in spec:
            rows=count(spec["rows"],2,64)
            loop = closed and np.allclose(abs(path[-1]-path[0]),[1,0],rtol=0,atol=1e-9)
            n = steps if loop else steps+1
            if "_on" in spec:
                require(len(spec["_on"])==2*n*(rows+1),"褶边采样或闭合状态已改变，请重新建片")
                at=np.asarray(spec["_on"][:n])
            else:
                at=stations(np.linspace(0,1,n,endpoint=not loop))
            return flounce(spec,parent,at,loop,intervals,rows,width,height,gap)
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
            return sample(parent,x if closed else np.clip(x,0,1),np.clip(y,0,1),paired=True,inner=inner)
        center=at_uv(u,v)
        du=at_uv(u+.0001,v)-at_uv(u-.0001,v)
        dv=at_uv(u,v+.0001)-at_uv(u,v-.0001)
        def unit(x):
            norm=np.linalg.norm(x,axis=1,keepdims=True)
            require(norm.min()>1e-10,"缝线截面退化")
            return x/norm
        out=unit(np.cross(du,dv))
        if spec.get("layer")=="inner":
            out=-out
        cross=unit(np.cross(np.gradient(center,axis=0),out))
        # The loop runs from local +X towards the outward normal.
        w,h=np.array(shape).T
        lateral,normal=(w+offset)[None,:],(h+z)[None,:]
        if detail=="ruffle":
            # The sewn edge stays on the panel. Only the free edge flares.
            angle=np.deg2rad(spec.get("turn_deg",0))
            phase=np.deg2rad(spec.get("phase_deg",0))
            lift=spec.get("lift_mm",width*.23)
            wave=lift*np.sin(np.linspace(0,intervals*2*np.pi,n+1)[:,None]+phase)
            normal=normal+wave*(lateral/width)
            lateral,normal=(lateral*np.cos(angle)-normal*np.sin(angle),
                            lateral*np.sin(angle)+normal*np.cos(angle))
        points=center[:,None,:]+cross[:,None,:]*lateral[...,None]+out[:,None,:]*(normal+gap)[...,None]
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
    if detail=="ruffle":
        sweep(0,1,steps,[(0,0),(width,0),(width,height),(0,height)])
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
