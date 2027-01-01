"""Surfaces from registered design drawings, shared by headless and interactive Blender."""
import numpy as np
from .shape_field import check, fields, number, vector, smooth, curve
from .fabric import gather, SCHEMA as DRAPE
from .plates import SCHEMA as PLATE
from .shape_field import grid_steps

SCHEMA = dict(
    drape=DRAPE,
    plate=PLATE,
    model_rebuild="source(.blend), design, optional frame, shots, samples, device, out(.blend). "
                  "Runs in memory unless a new output is specified. Shots use model_sculpt fields.",
    design="materials {id:finish}, pieces[], optional drawings, hide [old mesh names], recess[], "
           "edits[] (same as model_sculpt on separate parts), checks[]. "
           "All distances are world mm. Original objects remain in the file.",
    piece="name, donor (mesh providing skin weights), material, rows or rings. Optional mirror_x_mm, "
          "mirror_donor, thickness_mm, bevel_mm, smooth, reverse, steps, tension.",
    drawings="Named {origin_px:[x,y], origin_mm:[x,y,z], px_per_mm, side_px, side_scale}. "
             "side_px is the horizontal side-view pixel at origin_mm. Signed side_scale gives pixels per mm in +Y.",
    rows="Rectangular array of control points, left to right, top to bottom. XYZ mm, or [frontX,frontY,Ymm] "
         "if drawing is named. side:true takes the third coordinate from side-view X pixels. "
         "steps:[across,along] per interval. tension:[across,along], 0 linear to 1 cardinal.",
    rings="Each station [x,y,z,half_width,half_depth,tilt_deg,radial_mm,axial_mm,phase_deg]. "
          "Tilt raises +X towards +Z. steps:[around,along]. folds is a periodic array of [radial,axial] "
          "coefficients starting at front. Optional repeats. tones sets fold shadow strength per station. "
          "Use reverse for bottom-up rows.",
    finish="color (#RRGGBB), optional shadow (#RRGGBB at fold valleys), opacity, grazing_opacity, tint, tint_shadow, roughness, metal, glow. "
           "Use edge on a piece to set a separate edge material on its solidified rim.",
    tracks="For rows, tracks:[{path:[[column,row],...],width_mm,material}] puts narrow trim or a seam on the "
           "sampled 3-D surface. Fractional grid indices are supported. Optional lift_mm.",
    contours="Optional contours:[{drawing, stations:[[y_px,left_px,right_px],...],fade_mm,limit_mm,side?}]. "
             "Fits projected widths of the actual mesh by a smooth scale and translation. Use independent "
             "measurements in checks. rows can also take tones [0..1 per column] controlling the colour blend.",
    recess="For a joined mesh, parts, stations ordered by Z [z,xCenter,innerRadius,outerRadius,frontY], "
           "fade_mm, keep (0..1), optional mirror_x_mm. Compress front relief into a backing without cutting. "
           "axis:'x' or '-x' uses [z,yCenter,innerRadius,outerRadius,planeX] to tuck an outer or inner wall, with optional reflection.",
    checks="Compare the horizontal span of before/after mesh lists against a drawing at y_px. "
           "Supply drawing, y_px, span_px, before, after, optional side, window_mm [minX,maxX]. "
           "Ignores occlusion and modifiers. Does not score artistic quality."
)


def sample(values, t, tension=1., cyclic=False):
    """Interpolate a curve, passing through every control point, including the seam."""
    n=len(values)
    i=np.floor(t).astype(int)
    u=(t-i).reshape((-1,)+(1,)*(values.ndim-1))
    def get(j):
        return values[j%n if cyclic else np.clip(j,0,n-1)]
    a,b=get(i),get(i+1)
    linear=a+(b-a)*u
    if not tension:
        return linear
    return linear + .5*tension*u*(1-u)*((1-u)*(2*a-b-get(i-1))-u*(get(i+2)-2*b+a))


def drawing(d):
    fields(d,"origin_px origin_mm px_per_mm side_px side_scale")
    px=vector(d["origin_px"],2)
    origin=vector(d["origin_mm"])
    k=number(d["px_per_mm"])
    check(k>0,"px_per_mm 必须为正")
    return px,origin,k


def unproject(p,d,side):
    px,origin,k=drawing(d)
    x,y,z=np.moveaxis(p,-1,0)
    if side:
        factor=number(d['side_scale'])
        check(factor!=0,"侧视比例不能为 0")
        z=origin[1]+(z-number(d['side_px']))/factor
    return np.stack([origin[0]+(x-px[0])/k,z,origin[2]-(y-px[1])/k],axis=-1)


def fit_outline(v,faces,d,spec):
    fields(spec,"drawing stations fade_mm limit_mm side")
    px,origin,k=drawing(d)
    side=spec.get('side',False)
    dim=1 if side else 0
    scale=number(d['side_scale']) if side else k
    center=number(d['side_px']) if side else px[0]
    fade=number(spec['fade_mm'])
    limit=number(spec['limit_mm'])
    rows=np.asarray(spec['stations'],float)
    check(fade>0 and limit>0 and scale!=0 and rows.ndim==2 and len(rows)>=2 and rows.shape[1]==3 and
          np.all(np.diff(rows[:,0])>0) and np.all(rows[:,1]<rows[:,2]),"轮廓标注按画面从上到下排列，左右边界不能交叉")
    heights=origin[2]-(rows[:,0]-px[1])/k
    edges=np.stack([faces,np.roll(faces,-1,axis=1)],axis=2).reshape(-1,2)
    a,b=v[edges].transpose(1,0,2)
    anchors=[]
    for z,(_,lo,hi) in zip(heights,rows):
        hit=(a[:,2]>z)!=(b[:,2]>z)
        check(hit.any(),"轮廓标注没有截到该曲面")
        start,end=a[hit],b[hit]
        x=start[:,dim]+(end[:,dim]-start[:,dim])*(z-start[:,2])/(end[:,2]-start[:,2])
        check(np.ptp(x)>1.e-5,"截面太窄")
        targets=np.sort((np.array([lo,hi])-center)/scale+origin[dim])
        anchors.append([x.min(),x.max(),*targets])
    z=v[:,2]
    left,right,lo,hi=curve(z,heights[::-1],np.asarray(anchors)[::-1]).T
    check(np.all(right>left) and np.all(hi>lo),"轮廓插值发生交叉")
    w=smooth(1+np.minimum(z-heights[-1],heights[0]-z)/fade)
    shift=(lo+(v[:,dim]-left)*(hi-lo)/(right-left)-v[:,dim])*w
    check(np.max(np.abs(shift))<=limit,"轮廓位移超过限制")
    out=v.copy()
    out[:,dim]+=shift
    return out


def _base(piece,drawings,metrics=None):
    fields(piece,"name donor material edge tracks contours tones rows rings mirror_x_mm mirror_donor thickness_mm bevel_mm "
           "smooth reverse steps tension folds repeats drawing side studs drape plate")
    closed="rings" in piece
    check(closed!=("rows" in piece),"指定 rows 或 rings 其中一种")
    steps=piece.get("steps",[128,6] if closed else [2,3])
    check(isinstance(steps,list) and len(steps)==2 and all(type(v)==int and 0<v<=1024 for v in steps),
          "steps 要求两个正整数")
    ns,nt=steps
    su,sv=vector(piece.get("tension",[1,1]),2)
    check(0<=su<=1 and 0<=sv<=1,"tension 超出范围")
    p=np.asarray(piece["rings" if closed else "rows"],float)
    check(np.isfinite(p).all() and p.ndim>=2 and len(p)>=2,"至少需要两排有效控制点")
    count=(len(p)-1)*nt+1
    width=ns if closed else (p.shape[1]-1)*ns+1
    check(2<=width and count*width<=1500000,"请检查采样密度")
    along=np.arange(count)/nt
    if closed:
        check(p.shape[1:]==(9,) and ns>=8 and np.all(p[:,3:5]>0),"截面应为 9 列，半径必须为正")
        check(not (piece.keys() & {"drawing","side"}),"环截面使用毫米")
        profile=np.asarray(piece.get("folds",[[0,0]]),float)
        cycles=piece.get("repeats",1)
        check(type(cycles)==int and cycles>=1 and profile.ndim==2 and profile.shape[1]==2 and
              len(profile) and np.isfinite(profile).all(),"请检查周期褶线")
        x,y,z,w,d,tilt,amp,lift,phase=sample(p,along,sv).T[:,:,None]
        a=np.arange(ns)[None,:]*(2*np.pi/ns)
        tilt=np.deg2rad(tilt)
        t=((a-np.deg2rad(phase))*cycles/(2*np.pi))%1
        wave=sample(profile,t.ravel()*len(profile),su,True).reshape(count,width,2)
        dr=wave[:,:,0]*amp
        check(np.min(np.minimum(w,d)+dr)>0,"局部褶深超过截面半径")
        rise=wave[:,:,1]*lift
        h=(w+dr)*np.sin(a)
        v=np.stack([x+h*np.cos(tilt)-rise*np.sin(tilt),
                    y-(d+dr)*np.cos(a),z+h*np.sin(tilt)+rise*np.cos(tilt)],axis=-1)
        shade=np.clip(.5+.5*wave[:,:,0],0,1)
        if "tones" in piece:
            intensity=sample(vector(piece['tones'],len(p)),along,sv)
            shade=1-(1-shade)*np.clip(intensity[:,None],0,1)
    else:
        check(p.ndim==3 and p.shape[2]==3 and p.shape[1]>=2,"rows 需要矩形三维控制网")
        check(not piece.get("side") or "drawing" in piece,"侧视点需要原画坐标系")
        if "drawing" in piece:
            p=unproject(p,drawings[piece["drawing"]],piece.get("side",False))
        strips=sample(p,along,sv)
        v=sample(strips.transpose(1,0,2),np.arange(width)/ns,su).transpose(1,0,2)
        tones=vector(piece.get('tones',[1.]*p.shape[1]),p.shape[1])
        shade=np.tile(np.clip(sample(tones,np.arange(width)/ns,su),0,1),(count,1))
    if piece.get("drape"):
        check(not piece.get("plate"),"同一曲面不能同时指定布料和硬板")
        radial=None
        if closed:
            radial=np.stack(np.broadcast_arrays(np.sin(a)*np.cos(tilt),-np.cos(a),np.sin(a)*np.sin(tilt)),axis=-1)
        v,shade,info=gather(v,shade,closed,piece["drape"],radial)
        if metrics is not None:
            metrics["drape"]=info
    ids=np.arange(count*width).reshape(count,width)
    left=ids[:-1,:width if closed else width-1]
    right=np.roll(ids[:-1],-1,axis=1)[:,:left.shape[1]]
    faces=np.stack((left,left+width,right+width,right),axis=-1).reshape(-1,4)
    if piece.get("reverse"):
        faces=faces[:,::-1]
    v=v.reshape(-1,3)
    for constraint in piece.get("contours",[]):
        v=fit_outline(v,faces,drawings[constraint['drawing']],constraint)
    quads=v[faces]
    check(np.isfinite(v).all() and np.all(np.linalg.norm(np.cross(quads[:,2]-quads[:,0],
          quads[:,3]-quads[:,1]),axis=1)>1.e-9),"控制网中有塌陷的面")
    return v,faces,shade.ravel()


def surface(piece,drawings,reports=None,metrics=None):
    from .screen_brush import apply_brush, interpolate_grid, retopologize, safe_delta
    base=dict(piece)
    layers=base.pop("brushes",[])
    level=base.pop("detail",0)
    grid_steps(base,level)
    if not layers and not level:
        return _base(base,drawings,metrics)
    check(isinstance(layers,list) and len({row["id"] for row in layers})==len(layers),"笔触名称必须唯一")
    check(all(type(r.get("level",0))==int and 0<=r.get("level",0)<=level for r in layers),"笔触等级超出网格")
    closed="rings" in base
    holes=[]
    for current in range(level+1):
        x,y=grid_steps(base,current)
        root,f,c0=_base(dict(base,steps=[x,y]),drawings,metrics if current==level else None)
        if current:
            v=root+interpolate_grid(dv,h,w,closed)
            c=np.clip(c0+interpolate_grid(dc,h,w,closed),0,1)
        else:
            v,c=root,c0
        w=x if closed else x*(len(base["rows"][0])-1)+1
        h=len(v)//w
        def clip(faces,start,rect):
            a,b,i,j=np.array(rect)*(2**(current-start))
            k=faces[:,3] if piece.get("reverse") else faces[:,0]
            faces=faces[~((k%w>=a)&(k%w<i)&(k//w>=b)&(k//w<j))]
            check(len(faces)>0,"不能切掉整个曲面")
            return faces
        for start,rect in holes:
            f=clip(f,start,rect)
        for row in layers:
            if row.get('level',0)!=current or not row.get("enabled",True):
                continue
            if row["kind"] in ("cut","reface"):
                fields(row,"kind id level enabled rect limit_mm")
                rect=row["rect"]
                check(len(rect)==4 and all(type(t)==int for t in rect),"rect 需要四个网格索引")
                a,b,i,j=rect
                check(0<=a<i<=(w if closed and row["kind"]=="cut" else w-1) and 0<=b<j<h,"局部范围超出控制网")
                if row["kind"]=="cut":
                    holes.append((current,rect))
                    prior=len(f)
                    f=clip(f,current,rect)
                    report=dict(id=row["id"],removed=prior-len(f))
                else:
                    change=retopologize(v,h,w,rect)
                    peak=float(np.linalg.norm(change,axis=1).max())
                    check(peak<=number(row["limit_mm"]) and safe_delta(v,f,change)==1,"重建区过大或出现翻面")
                    v=v+change
                    report=dict(id=row["id"],peak_mm=peak)
            else:
                v,c,report=apply_brush(v,f,c,row,None if closed else w)
            if reports is not None:
                reports.append(dict(report,level=current))
        dv,dc=v-root,c-c0
    return v,f,c


def trim(piece,v,spec):
    """A swept ribbon resting on the actual sampled surface, including across creases."""
    fields(spec,"path width_mm material lift_mm")
    check("rows" in piece,"饰边需要开放控制网")
    path=np.asarray(spec["path"],float)
    size=np.array([len(piece["rows"][0]),len(piece["rows"])])-1
    steps=np.array(grid_steps(piece,piece.get("detail",0)))
    check(path.ndim==2 and len(path)>=2 and path.shape[1]==2 and
          np.all((path>=0)&(path<=size)),"饰线超出控制网")
    width=number(spec["width_mm"])
    check(width>0,"饰线宽度必须为正")
    mx,my=size*steps
    grid=v.reshape(my+1,mx+1,3)
    counts=np.ceil(np.linalg.norm(np.diff(path,axis=0)*steps,axis=1)*2).astype(int)
    check(np.all(counts>0) and counts.sum()<30000,"路径点重复或过多")
    uv=np.concatenate([np.linspace(a,b,n,endpoint=False) for a,b,n in zip(path,path[1:],counts)]+[path[-1:]])*steps
    i,j=np.minimum(uv.astype(int),[mx-1,my-1]).T
    s,t=(uv.T-[i,j])[:,:,None]
    a,b,c,d=grid[j,i],grid[j,i+1],grid[j+1,i],grid[j+1,i+1]
    points=(1-t)*((1-s)*a+s*b)+t*((1-s)*c+s*d)
    def unit(x):
        return x/np.maximum(1.e-10,np.linalg.norm(x,axis=1)[:,None])
    norm=unit(np.cross((1-s)*(c-a)+s*(d-b),(1-t)*(b-a)+t*(d-c)))
    if piece.get("reverse"):
        norm=-norm
    points+=norm*number(spec.get("lift_mm",.15))
    offset=unit(np.cross(norm,np.gradient(points,axis=0)))*width*.5
    strip=np.stack([points-offset,points+offset],axis=1).reshape(-1,3)
    faces=np.arange(0,len(strip)-2,2)[:,None]+[0,2,3,1]
    return strip,faces


def ornaments(piece,v,f,flip=False):
    """Small turned fasteners attached by triangle coordinates, in the host's current frame."""
    from .screen_brush import normalized,triangles
    for j,item in enumerate(piece.get("studs",[])):
        fields(item,"id material vertices barycentric radius_mm height_mm enabled")
        if not item.get("enabled",True):
            continue
        ids=np.asarray(item["vertices"])
        weights=vector(item["barycentric"])
        check(ids.shape==(3,) and ids.dtype.kind in "iu" and ids.min()>=0 and ids.max()<len(v)
              and np.min(weights)>=-1.e-6 and abs(weights.sum()-1)<1.e-5,"附着点无效")
        check(np.any(np.all(triangles(f)==ids,axis=1)),"附着面已被切掉或重排")
        r,h=number(item["radius_mm"]),number(item["height_mm"])
        check(0<r and 0<h,"饰钉的半径和高度应为正")
        a,b,c=v[ids]
        n=normalized(np.cross(b-a,c-a))
        if flip:
            n=-n
        x=normalized(b-a)
        y=np.cross(n,x)
        center=weights@v[ids]
        angle=np.arange(24)*np.pi/12
        radial=np.cos(angle[:,None])*x+np.sin(angle[:,None])*y
        rings=np.array([center+r*w*radial+h*z*n for w,z in
                        ((.87,-.22),(1.,.12),(.96,.42),(.76,.74),(.42,.94),(.12,1.))])
        ids=np.arange(rings.shape[0]*24).reshape(-1,24)
        a=ids[:-1].ravel()
        b=np.roll(ids[:-1],-1,axis=1).ravel()
        side=np.column_stack((a,b,b+24,a+24))
        cap=np.array([[row[0],row[i],row[i+1],row[i+2]]
                      for row in (ids[0,::-1],ids[-1]) for i in range(1,22,2)])
        yield ".stud"+str(j+1),item["material"],rings.reshape(-1,3),np.vstack((side,cap))


def instances(piece,drawings):
    v,f,c=surface(piece,drawings)
    yield piece["name"],piece["donor"],v,f,c
    if "mirror_x_mm" in piece:
        v=v.copy()
        v[:,0]=2*number(piece["mirror_x_mm"])-v[:,0]
        yield piece["name"]+".mirror",piece.get("mirror_donor",piece["donor"]),v,f[:,::-1],c


def recess(v,rule):
    fields(rule,"parts stations keep fade_mm mirror_x_mm axis")
    p=np.array(rule["stations"],float)
    check(p.ndim==2 and p.shape[1]==5 and len(p)>=2 and np.all(np.diff(p[:,0])>0) and
          np.all((p[:,2]>=0)&(p[:,3]>p[:,2])) and np.isfinite(p).all(),"底层截面无效")
    fade,keep=number(rule["fade_mm"]),number(rule["keep"])
    check(fade>0 and 0<keep<=1,"过渡宽度或保留比例无效")
    x,y,z=v.T
    axis=rule.get("axis","y")
    side=axis in ("x","-x")
    check(axis in ("x","-x","y"),"压低方向需要 x、-x 或 y")
    direction=np.ones_like(x)
    if "mirror_x_mm" in rule:
        plane_x=number(rule["mirror_x_mm"])
        direction[x<plane_x]=-1
        x=np.maximum(x,2*plane_x-x)
    cx,a,b,plane=[np.interp(z,p[:,0],col) for col in p.T[1:]]
    gain=smooth(np.minimum(z-p[0,0],p[-1,0]-z)/fade)*smooth((b-abs((y if side else x)-cx))/(b-a))
    out=v.copy()
    if side:
        offset=np.maximum(x-plane,0) if axis=="x" else np.minimum(x-plane,0)
        out[:,0]-=direction*offset*(1-keep)*gain
    else:
        out[:,1]+=np.maximum(plane-y,0)*(1-keep)*gain
    return out


def span(meshes,check_spec,drawings):
    d=drawings[check_spec["drawing"]]
    px,o,k=drawing(d)
    z=o[2]-(number(check_spec["y_px"])-px[1])/k
    xs=[]
    for v,edges in meshes:
        a,b=v[edges].transpose(1,0,2)
        cuts=(a[:,2]>z)!=(b[:,2]>z)
        a,b=a[cuts],b[cuts]
        p=a+(b-a)*((z-a[:,2])/(b[:,2]-a[:,2]))[:,None]
        if "window_mm" in check_spec:
            lo,hi=vector(check_spec["window_mm"],2)
            p=p[(p[:,0]>=lo)&(p[:,0]<=hi)]
        xs.extend((d["side_px"]+(p[:,1]-o[1])*d["side_scale"]) if check_spec.get("side")
                  else (px[0]+(p[:,0]-o[0])*k))
    if not xs:
        return None
    bounds=np.array([min(xs),max(xs)])
    return dict(span_px=bounds.round(2).tolist(),
                delta_px=(bounds-vector(check_spec["span_px"],2)).round(2).tolist())
