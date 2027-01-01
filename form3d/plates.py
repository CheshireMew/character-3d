"""Split an open loft into editable solid panels. Shared by the canvas and Blender."""
import numpy as np
from .shape_field import check,fields,number,vector,smooth
from .screen_brush import normalized

SCHEMA=("plate on rows: axis u|v chooses the split coordinate. Each splits entry "
        "{path:[[column,row],...],gap_mm} runs edge to edge across the other coordinate. "
        "Physical gaps are measured along the surface. Grooves [{path,width_mm,depth_mm,tone?,taper?}] "
        "are partial incisions. Supply thickness_mm, bevel_mm, bevel_depth_mm, profile (0 flat to 1 round), "
        "lift_mm, edge_tone, material, edge, optional outward [x,y,z]. Edge finishes use bands "
        "[{sides:[top|bottom|left|right,...],material,width_mm,feather_mm?}]. The panels array overrides each "
        "section in order. All paths use control grid coordinates. Do normal brush work before splitting.")

STYLE="thickness_mm bevel_mm bevel_depth_mm profile lift_mm edge_tone material edge outward bands"


def distance(a,axis):
    return np.cumsum(np.linalg.norm(np.diff(a,axis=axis,prepend=np.take(a,[0],axis=axis)),axis=2),axis=axis)


def channels(grid,tone,uv,paths,sign):
    # Measure in the local metric, so slopes and uneven control spacing do not
    # turn straight, constant-width grooves into bands of variable width.
    dy,dx=np.gradient(grid,axis=(0,1))
    normal=sign*normalized(np.cross(dy,dx))
    shift=np.zeros_like(tone)
    for spec in paths:
        fields(spec,"path width_mm depth_mm tone taper")
        path=np.asarray(spec["path"],float)
        width=number(spec["width_mm"])
        depth=number(spec["depth_mm"])
        mix=number(spec.get("tone",.18))
        taper=number(spec.get("taper",.08))
        check(path.ndim==2 and path.shape[1]==2 and len(path)>=2 and np.isfinite(path).all()
              and np.all(path>=0) and np.all(path<=uv[-1,-1]) and 0<=mix<=1 and 0<=taper<=.5
              and width>0 and depth>0,"板面刻槽路径、深度或宽度无效")
        scale=(np.array(grid.shape[:2][::-1])-1)/uv[-1,-1]
        track=path*scale
        x,y=np.meshgrid(np.arange(grid.shape[1]),np.arange(grid.shape[0]))
        field=np.zeros_like(tone)
        for i,(a,b) in enumerate(zip(track,track[1:])):
            check(np.linalg.norm(b-a)>1.e-6,"刻槽路径重复点")
            line=(b[0]-a[0])*dx+(b[1]-a[1])*dy
            off=(x-a[0])[...,None]*dx+(y-a[1])[...,None]*dy
            along=np.clip((line*off).sum(2)/np.maximum((line*line).sum(2),1.e-12),0,1)
            d=np.linalg.norm(off-line*along[...,None],axis=2)
            weight=1-smooth(2*d/width)
            if taper:
                if i==0:
                    weight*=smooth(along/taper)
                if i==len(track)-2:
                    weight*=smooth((1-along)/taper)
            field=np.maximum(field,weight)
        check(field.max()>.25,"刻槽未覆盖足够顶点，请加密网格或加宽槽口")
        shift=np.maximum(shift,field*depth)
        tone=tone*(1-field)+field*mix
    return grid-shift[...,None]*normal,tone


def strips(grid,tone,uv,axis,splits):
    if not splits:
        yield grid,tone,()
        return
    # Arrange each rail as a row. Cut positions may vary on every rail.
    if axis:
        grid=grid.swapaxes(0,1)
        tone=tone.T
        uv=uv.swapaxes(0,1)
    along=uv[:,0,1-axis]
    across=uv[0,:,axis]
    length=distance(grid,1)
    check(np.all(np.diff(length,axis=1)>1.e-9),"分片轨线上有重合顶点")
    low=np.zeros(len(along))
    spans=[]
    for split in splits:
        fields(split,"path gap_mm")
        path=np.asarray(split["path"],float)
        gap=number(split["gap_mm"])
        check(path.ndim==2 and path.shape[1]==2 and len(path)>=2 and gap>=0 and np.isfinite(path).all(),
              "板缝需要贯穿控制面的路径及非负缝宽")
        a,b=path[:,1-axis],path[:,axis]
        check(a[0]==0 and a[-1]==along[-1] and np.all(np.diff(a)>0) and b.min()>0 and b.max()<across[-1],
              "分片线必须沿另一坐标从首边递增到末边")
        cut=np.interp(along,a,b)
        center=np.array([np.interp(value,across,rail) for value,rail in zip(cut,length)])
        spans.append((low,center-gap*.5))
        low=center+gap*.5
    spans.append((low,length[:,-1]))
    for idx,(low,high) in enumerate(spans):
        check(np.min(high-low)>1.e-5,"分片线交叉或缝宽超过剩余板面")
        # Retain the base sampling density even on the narrower panel.
        edges=np.arange(len(across),dtype=float)
        ranges=np.array([np.interp([a,b],rail,edges) for a,b,rail in zip(low,high,length)])
        count=max(4,int(np.ceil(np.max(ranges[:,1]-ranges[:,0]))))
        t=np.linspace(0,1,count+1)
        pos=ranges[:,:1]*(1-t)+ranges[:,1:] * t
        j=np.minimum(pos.astype(int),len(across)-2)
        i=np.arange(len(grid))[:,None]
        u=pos-j
        section=grid[i,j]*(1-u[...,None])+grid[i,j+1]*u[...,None]
        paint=tone[i,j]*(1-u)+tone[i,j+1]*u
        walls=[]
        # Both sides of a cut must stay on their own side of the cut plane,
        # even when two panels have different extrusion directions.
        for end,side in ((0,1),(-1,-1)):
            if (end==0 and not idx) or (end==-1 and idx==len(spans)-1):
                continue
            rail=section[:,end]
            tangent=normalized(np.gradient(rail,axis=0))
            origin=np.minimum(np.maximum(np.rint(pos[:,end]).astype(int),1),len(across)-2)
            along_grid=np.arange(len(grid))
            direction=grid[along_grid,origin+1]-grid[along_grid,origin-1]
            inward=side*normalized(direction-tangent*(direction*tangent).sum(1)[:,None])
            # The wall spans a finite width, so a single sharp guide corner
            # should not reverse its direction from one cross-section to the next.
            for _ in range(4):
                near=np.pad(inward,((1,1),(0,0)),mode="edge")
                inward=normalized(near[:-2]+2*inward+near[2:])
            walls.append((axis,end,inward))
        yield (section.swapaxes(0,1),paint.T,walls) if axis else (section,paint,walls)


def shell(grid,tone,style,sign,walls):
    thick=number(style["thickness_mm"])
    width=number(style.get("bevel_mm",0))
    depth=number(style.get("bevel_depth_mm",min(.65*width,.55*thick)))
    lift=number(style.get("lift_mm",0))
    profile=number(style.get("profile",.65))
    dark=number(style.get("edge_tone",.65))
    check(0<=width and 0<=depth<thick and 0<=profile<=1 and 0<=dark<=1,"板厚、倒角宽深或边缘色阶无效")
    dy,dx=np.gradient(grid,axis=(0,1))
    normal=sign*normalized(np.cross(dy,dx))
    if "outward" in style:
        axis=normalized(vector(style["outward"]))
        check(np.linalg.norm(axis)>.99 and np.all(normal@axis>0),"板面背向挤出轴或挤出轴无效")
        normal=np.broadcast_to(axis,grid.shape)
    edge=np.zeros_like(tone)
    u,v=distance(grid,1),distance(grid,0)
    if width>0:
        inside=np.minimum(np.minimum(u,u[:,-1:]-u),np.minimum(v,v[-1:]-v))
        # Clamp locally at narrow corners. The highlight follows the boundary.
        radius=np.minimum(width,.47*np.minimum(u[:,-1:],v[-1:]))
        edge=np.clip(1-inside/np.maximum(radius,1.e-8),0,1)
        edge=(1-profile)*edge+profile*(1-np.sqrt(np.maximum(0,1-edge**2)))
    def constrain(result):
        for axis,end,inward in walls:
            source=grid.swapaxes(0,1) if axis else grid
            target=result.swapaxes(0,1) if axis else result
            dist=distance(source,1)
            dist=np.abs(dist-dist[:,end,None])
            shift=((target[:,end]-source[:,end])*inward).sum(1)
            weight=1-smooth(dist/np.maximum(2.5*np.abs(shift[:,None]),1.e-8))
            target-=np.minimum(shift,0)[:,None,None]*inward[:,None,:]*weight[...,None]
        return result
    outer=constrain(grid+normal*(lift-depth*edge)[...,None])
    inner=constrain(grid+normal*(lift-thick))
    # Reduce normal divergence in tight returns to avoid crossing the back wall.
    def areas(g):
        return np.cross(g[1:,1:]-g[:-1,:-1],g[:-1,1:]-g[1:,:-1])
    original=areas(grid)
    def valid(g):
        return np.all((areas(g)*original).sum(2)>1.e-15)
    check(valid(outer),"边缘翻面，请降低倒角深度或调整板面曲率")
    if not valid(inner):
        n=normal.copy()
        for _ in range(32):
            p=np.pad(n,((1,1),(1,1),(0,0)),mode="edge")
            n=normalized((4*n+p[2:,1:-1]+p[:-2,1:-1]+p[1:-1,2:]+p[1:-1,:-2])/8)
            inner=constrain(grid+normal*lift-n*thick)
            if valid(inner):
                break
        check(valid(inner),"内壁翻面，请减小板厚或指定 outward")
    h,w=tone.shape
    m=h*w
    ids=np.arange(m).reshape(h,w)
    a=ids[:-1,:-1].ravel()
    face=np.column_stack((a,a+w,a+w+1,a+1))
    border=np.r_[ids[:-1,0],ids[-1,:-1],ids[:0:-1,-1],ids[0,:0:-1]]
    nxt=np.roll(border,-1)
    wall=np.column_stack((nxt,border,border+m,nxt+m))
    faces=np.vstack((face,face[:,::-1]+m,wall))
    if sign<0:
        faces=faces[:,::-1]
    points=np.vstack((outer.reshape(-1,3),inner.reshape(-1,3)))
    colors=np.r_[(tone*(1-edge)+dark*edge).ravel(),tone.ravel()]
    # Blend finishes on the solid itself, without floating strips terminating
    # above the bevel or crossing a physical cut.
    bands=[]
    lengths=dict(left=u,right=u[:,-1:]-u,top=v,bottom=v[-1:]-v)
    for spec in style.get("bands",[]):
        fields(spec,"sides material width_mm feather_mm")
        sides=spec["sides"]
        width=number(spec["width_mm"])
        blur=number(spec.get("feather_mm",.25))
        check(isinstance(sides,list) and sides and set(sides)<=lengths.keys()
              and width>0 and blur>0,"请指定有效的边、带宽和过渡距离")
        d=np.minimum.reduce([lengths[k] for k in sides])
        mix=smooth((width+blur*.5-d)/blur)
        bands.append((spec["material"],mix.reshape(-1,1)))
    return points,faces,colors,len(face),bands


def fabricate(piece,v,f,c):
    """Yield physical shells, with a stable first panel name and separate side material."""
    from .shape_field import grid_steps
    spec=piece["plate"]
    fields(spec,STYLE+" axis splits panels grooves")
    check("rows" in piece and not piece.get("tracks") and not piece.get("studs"),
          "分片需要开放控制网，先移除饰钉和浮动饰线，短线可用 grooves 刻槽")
    steps=grid_steps(piece,piece.get("detail",0))
    size=np.array([len(piece["rows"][0]),len(piece["rows"])])-1
    w,h=size*steps+1
    check(len(f)==(w-1)*(h-1),"分片前请先恢复完整控制面")
    splits=spec.get("splits",[])
    overrides=spec.get("panels",[{} for _ in range(len(splits)+1)])
    axis=spec.get("axis","u")
    check(axis in ("u","v") and len(splits)+1==len(overrides),"分片方向或分片参数数量不符")
    defaults={k:spec.get(k,piece.get(k)) for k in STYLE.split() if k in spec or k in piece}
    check("thickness_mm" in defaults,"分片需要板厚")
    sign=-1 if piece.get("reverse") else 1
    uv=np.stack(np.meshgrid(np.linspace(0,size[0],w),np.linspace(0,size[1],h)),axis=-1)
    grid=v.reshape(h,w,3)
    tone=c.reshape(h,w)
    if spec.get("grooves"):
        grid,tone=channels(grid,tone,uv,spec["grooves"],int(sign))
    for i,(sub,paint,walls) in enumerate(strips(grid,tone,uv,int(axis=="v"),splits)):
        fields(overrides[i],STYLE)
        style={**defaults,**overrides[i]}
        points,quads,colors,front,bands=shell(sub,paint,style,sign,walls)
        suffix="" if i==0 else ".panel"+str(i+1)
        yield suffix,dict(material=style["material"],edge=style.get("edge"),front=front,bands=bands,
                          smooth=piece.get("smooth",True)),points,quads,colors
