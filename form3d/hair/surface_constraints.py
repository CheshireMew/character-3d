"""Geometric constraints shared by the solid strips and the joined tail loft."""
import numpy as np

from ..validation import require, vec, positive
from .geometry import smoother
from .curvature import couple, seam_report, guard, fork_report


def unit(v):
    norm=np.linalg.norm(v,axis=-1,keepdims=True)
    require(np.all(norm>1.e-9),"截面或切线退化，请检查控制点和宽度方向","surface")
    return v/norm


def continuation(curve,at,dt):
    """Second order extension in the original parameter, not extrapolated control points."""
    return curve(at)+curve(at,1)*dt+.5*curve(at,2)*dt**2


def fork_path(shaft, target, t, split, free):
    # At the branch the new curve inherits position, velocity and acceleration.
    # The window returns to the artist's free path with two zero derivatives.
    s=np.clip(t/split,0,1)
    dt=np.maximum(0,t/split-1)[:,None]
    lead=continuation(shaft,1.,dt)
    blend=smoother((t-split)/(free-split))[:,None]
    return np.where((t<=split)[:,None],shaft(s),lead+(target-lead)*blend)


def frame(a,b,edge):
    """An orthonormal frame along the actual shared rail, oriented like the grid."""
    center=(a[:,-1]+b[:,0])*.5
    along=unit(np.gradient(center,axis=0))
    chord=unit(a[:,-1]-a[:,0])+unit(b[:,-1]-b[:,0])
    natural=unit(np.cross(chord,along))
    if "normal" in edge:
        ref=vec(edge["normal"])
        normal=unit(ref-along*(along@ref)[:,None])
        require(np.all((normal*natural).sum(1)>.05),
                "指定的分缝法线与发面相反或近乎垂直，请核对边界顺序","surface")
    else:
        # Use the rail alone on near-frontal strips. Reparametrizing its
        # neighbour's far edge must not pull the next strip along with it.
        ref=np.array([0.,-1.,0.])
        projected=ref-along*(along@ref)[:,None]
        cosine=(projected*natural).sum(1)
        if np.all(abs(cosine)>.35) and np.all(abs(natural[:,0])<.08):
            normal=unit(projected)*np.sign(cosine[:,None])
        else:
            normal=natural
    return normal,unit(np.cross(along,normal))


def extrusion(xyz,normals,depth):
    # At a narrow curl offsetting along diverging normals can turn the
    # inner surface inside out. Bound transverse normal travel by half
    # the distance between samples. In the limit use a parallel extrusion.
    dx=np.linalg.norm(np.diff(xyz,axis=1),axis=-1)
    dn=np.linalg.norm(np.diff(normals,axis=1),axis=-1)
    ratio=np.max(depth[:,None]*dn/np.maximum(dx,1e-9),axis=1)
    factor=smoother((ratio-.55)/.55)[:,None,None]
    axis=unit(np.cross(xyz[:,-1]-xyz[:,0],np.gradient(xyz[:,4],axis=0)))
    return unit(normals*(1-factor)+axis[:,None]*factor)


def join_surface(a,b,edge,blend,depth,rails):
    """Fit both lips together. Keep the central column and far half of each panel.

    A Hermite segment supplies the initial camber. Couple second handles
    on both skins after thickness and support offsets have been applied.
    Thickness interpolates separately so dissimilar depths cannot pinch the rim.
    """
    both=[p.v.reshape(2,-1,9,3) for p in (a,b)]
    xyz=[v.mean(0) for v in both]
    normal,across=frame(*rails,edge)
    common=(rails[0][:,-1]+rails[1][:,0])*.5
    slope=blend[:,None]
    result=[]
    for v,mid,sign in zip(both,xyz,(-1,1)):
        # Index 0 is always the rail. Before release, both boundaries coincide.
        orig=v[:,:,::sign,:]
        axis=mid[:,::sign,:]
        start=axis[:,0]
        # With unequal support offsets the two raw rails can already be at
        # different depths. Release that difference gradually as well.
        if "against" in a.origin:
            start=common+(start-common)*(1-slope)
        else:
            start=np.where(slope==1,common,start)
        end=axis[:,4]
        step=np.linalg.norm(end-start,axis=1,keepdims=True)*.25
        tangent=across*(sign*step)
        require(np.all(((end-start)*tangent).sum(1)[blend>0]>0),
                "接缝两侧发生反折，请核对宽度方向或分叉落点","surface")
        first=start+tangent
        exit_slope=(axis[:,5]-axis[:,3])*.5
        dest=orig.copy()
        for k in range(4):
            if k==0:
                center=start
            else:
                t=(k-1)/3.
                center=first+(end-first)*(t*t*(3-2*t))+3*t*(1-t)*((1-t)*tangent-t*exit_slope)
            # Blend unit directions, not lengths. The two sides can have
            # different nominal thicknesses, but the joined lip has one depth.
            s=smoother((k-1)/3.)
            raw=orig[0,:,k]-orig[1,:,k]
            d=unit(normal*(1-s)+unit(raw)*s)
            h=(1-s)*depth[:,None]+s*np.linalg.norm(raw,axis=1,keepdims=True)
            center=center*slope+axis[:,k]*(1-slope)
            # Let the centre rails separate before the normals fan out.
            # Otherwise the inner lips can cross just past the last joined row.
            rotation=(1-slope)**2
            d=unit(d*(1-rotation)+unit(raw)*rotation)
            h=h*(1-rotation)+np.linalg.norm(raw,axis=1,keepdims=True)*rotation
            dest[0,:,k]=center+d*h*.5
            dest[1,:,k]=center-d*h*.5
        result.append(dest[:,:,::sign,:].reshape(-1,3))
    left=result[0].reshape(2,-1,9,3)[:,:,::-1].swapaxes(0,1)
    right=result[1].reshape(2,-1,9,3).swapaxes(0,1)
    second=couple(left,right,blend,edge.get("second_per_mm"))
    return result,normal,second


def panel_report(a,b,pairs):
    """Measure actual adjacent vertex rows on both sides of the mesh."""
    ia,ib=np.asarray(pairs).T
    offset=np.linalg.norm(a.v[ia]-b.v[ib],axis=1)
    x=unit(a.v[ia]-a.v[ia-1])
    y=unit(b.v[ib+1]-b.v[ib])
    turn=np.degrees(np.arctan2(np.linalg.norm(np.cross(x,y),axis=1),(x*y).sum(1)))
    report=dict(gap_mm=float(offset.max()),tangent_deg=float(turn.max()))
    if a.origin["_shared_next"].get("order")==2:
        step=np.arange(4)
        left=a.v[ia[:,None]-step].reshape(2,-1,4,3).swapaxes(0,1)
        right=b.v[ib[:,None]+step].reshape(2,-1,4,3).swapaxes(0,1)
        report.update(seam_report(left,right))
    return report


def thickness(v):
    outer,inner=v.reshape(2,-1,3)
    return float(np.min(np.linalg.norm(outer-inner,axis=1)))


def bend_report(part,paths,row):
    """Discrete bend radius along each longitudinal mesh line, in millimetres."""
    worst=0.
    where=None
    for zone,p in paths:
        d=np.diff(p,axis=0)
        lengths=np.linalg.norm(d,axis=-1)
        change=np.linalg.norm(np.diff(unit(d),axis=0),axis=-1)
        curvature=2.*change/(lengths[:-1]+lengths[1:])
        index=np.unravel_index(curvature.argmax(),curvature.shape)
        if curvature[index]>worst:
            worst=float(curvature[index])
            where=dict(zone=zone,row=int(index[0]+1),side=int(index[1]),column=int(index[2]))
    if worst<1.e-10:
        radius=None
    else:
        radius=1./worst
    if "min_bend_radius_mm" in row:
        lower=positive(row["min_bend_radius_mm"],"min_bend_radius_mm")
        require(radius is None or radius+1e-7>=lower,
                f"{part.name} 局部弯折过急，请放宽弧线或延长过渡段","surface",
                part=part.name,minimum_mm=radius,required_mm=lower,location=where)
    return dict(min_bend_radius_mm=radius,bend_at=where if radius is not None else None)


def closed_lock(vertices, faces, origin):
    """Orient a single lock outwards and reject a disconnected or open surface."""
    import igl
    from ..geometry import Part
    from ..blade_projection import volume

    if volume(vertices, faces) < 0:
        faces = faces[:, ::-1].copy()
    require(
        igl.facet_components(faces)[0] == 1
        and igl.is_vertex_manifold(faces).all()
        and igl.is_edge_manifold(faces)[0]
        and not len(igl.boundary_facets(faces)[0])
        and volume(vertices, faces) > 0,
        "单束表面没有闭合",
    )
    return Part("hair.axis", vertices, faces, origin=origin)


def check_faces(part):
    """Reject invalid geometry before the project can store a candidate."""
    from igl.copyleft.cgal import remesh_self_intersections
    p,q,r=part.v[part.f].transpose(1,0,2)
    require((np.linalg.norm(np.cross(q-p,r-p),axis=1)>1.e-10).all(),
            f"{part.name} 出现退化面，请检查宽度与截面方向","surface")
    hits=remesh_self_intersections(part.v,part.f,True,True)[2]
    require(not len(hits),f"{part.name} 曲面自交，请调整转弯、发尾次序或分叉长度",
            "surface",part=part.name,faces=hits[:1].tolist())


def web_report(part):
    # All measurements are taken after optional silhouette carving.
    row=part.origin["recipe"]
    n,m,c=row.get("steps",48),row.get("tail_steps",22),row.get("columns",8)
    count=len(row["tips"])
    start=(n+1)*2*(count*c+1)
    trunk=part.v[:start].reshape(n+1,2,-1,3)
    floor=float(row.get("min_thickness_mm",0))
    low=float(np.min(np.linalg.norm(trunk[:,0]-trunk[:,1],axis=-1)))
    require(low+1.e-7>=floor,f"{part.name} 主段厚度与轮廓或后续调整冲突",
            "surface",minimum_mm=low,required_mm=floor)
    limit=row.get("max_fork_deg",180.)
    peaks=[]
    joins=[]
    paths=[("shaft",trunk)]
    for j in range(count):
        last=start+(m-1)*2*(c+1)
        neck=trunk[-2:,:,j*c:(j+1)*c+1]
        tail=part.v[start:last].reshape(m-1,2,c+1,3)
        incoming=unit(neck[1]-neck[0])
        outgoing=unit(tail[0]-neck[1])
        theta=np.degrees(np.arctan2(np.linalg.norm(np.cross(incoming,outgoing),axis=-1),
                                    np.sum(incoming*outgoing,axis=-1)))
        peak=float(theta.max())
        require(peak<=limit+1.e-7,f"{part.name} 分叉入口超过允许转角，请调整走向或跟随比例",
                "surface",tip=j+1,peak_deg=peak,limit_deg=limit)
        peaks.append(peak)
        if "_neck_mm" in part.origin:
            local=trunk[-4:,:,j*c:(j+1)*c+1]
            seam=fork_report(local,tail,part.v[last],np.asarray(part.origin["_neck_mm"]))
            guard(seam,part.name,f"tip-{j+1}")
            require(seam["tangent_deg"]<1.e-5 and seam["speed_jump"]<1.e-7,
                    "分叉入口的一阶变化不一致，请调整发流","surface",part=part.name,tip=j+1,**seam)
            joins.append(seam)
        point=np.broadcast_to(part.v[last],neck[:1].shape)
        paths.append((f"tip-{j+1}",np.concatenate([neck,tail,point])))
        rings=np.concatenate([neck[1:],tail])
        center=rings.mean(axis=1)
        width=np.linalg.norm(center[:,-1]-center[:,0],axis=-1)
        thick=np.linalg.norm(rings[:,0]-rings[:,1],axis=-1)
        require(np.max(np.diff(width))<=1.e-7 and np.max(np.diff(thick,axis=0))<=1.e-7,
                f"{part.name} 发尖由细变粗，请核对遮挡约束或分叉控制点","surface",tip=j+1)
        start=last+1
    continuity={k:max(r[k] for r in joins) for k in joins[0]} if joins else {}
    return dict(min_thickness_mm=low,max_fork_deg=max(peaks),fork_deg=peaks,**continuity,
                taper=True,follow=row.get("follow",.28),**bend_report(part,paths,row))


def strip_report(part,neighbor,row):
    floor=row.get("min_thickness_mm",0.)
    low=thickness(part.v)
    require(low+1.e-7>=floor, "发束厚度低于指定下限，请调整截面或减小变形量",
            "surface",part=part.name,minimum_mm=low,required_mm=floor)
    grid=part.v.reshape(2,-1,9,3).transpose(1,0,2,3)[::-1]
    report=dict(min_thickness_mm=low,**bend_report(part,[("strip",grid)],row))
    seam=part.origin.get("_shared_next")
    if seam:
        require(neighbor is not None,"缺少共边的相邻发束","surface",part=seam["part"])
        report.update(panel_report(part,neighbor,seam["pairs"]))
        require(report["gap_mm"]<1.e-7 and report["tangent_deg"]<1.e-5,
                "共边或切线断开，请用 retrace 同步调整相邻发束",
                "surface",part=part.name,neighbor=neighbor.name,**report)
        if seam.get("order")==2:
            guard(report,part.name,neighbor.name)
    return report


def validate_edits(before,scene):
    """Recheck generated solids after local edits, including the unchanged left owner."""
    from dataclasses import replace
    changed={k for k,p in scene.items() if k in before and before[k] is not p
             and (p.origin or {}).get("kind") in ("locks","hair_web","parted","hair_wall","hair_sweep")
             and (not np.array_equal(before[k].v,p.v) or not np.array_equal(before[k].f,p.f))}
    if not changed:
        return scene
    revised=scene.copy()
    checked=set()
    def check(name):
        if name not in changed or name in checked:
            return
        p=scene[name]
        require(p.v.shape==before[name].v.shape and np.array_equal(p.f,before[name].f),
                "拓扑改变，请按发束配方重建","surface",part=name)
        check_faces(p)
        checked.add(name)
    for name,p in scene.items():
        meta=p.origin or {}
        if meta.get("kind") in ("hair_wall","hair_sweep"):
            check(name)
            continue
        if "surface" not in meta or meta.get("kind") not in ("locks","hair_web","parted"):
            continue
        right=meta.get("_shared_next",{}).get("part")
        walls=[s for s in meta.get("_shared",[]) if "min_thickness_mm" in s]
        if name not in changed and right not in changed and not any(s["part"] in changed for s in walls):
            continue
        check(name)
        if meta["kind"]=="hair_web":
            report=web_report(p)
        elif meta["kind"]=="parted":
            report={}
            for seam in walls:
                check(seam["part"])
                report[seam["part"]]=ring_report(p,scene[seam["part"]],seam)
        else:
            row=scene[meta["collection"]].origin["_pattern"]
            report=strip_report(p,scene.get(right),row)
        if report!=meta["surface"]:
            revised[name]=replace(p,origin=dict(meta,surface=report))
    return revised


def lip_indices(edge,step):
    """Outer and inner ring vertices, counted from the side wall toward the crest."""
    sign=1 if edge==0 else -1
    return (edge+sign*step*np.array([1,-1]))%16


def deepen(points,floor):
    """Give the joined zone real depth at all seven opposed pairs, excluding poles."""
    idx=np.arange(1,8)
    front,back=points[1:-1,idx],points[1:-1,-idx]
    diff=front-back
    need=np.maximum(0.,floor[1:-1,None]-np.linalg.norm(diff,axis=2))
    move=.5*unit(diff)*need[:,:,None]
    points[1:-1,idx]+=move
    points[1:-1,-idx]-=move


def join_rings(a,b,edges,weight,floor):
    """Form a shared side wall on the existing 16-point ring topology."""
    active=np.flatnonzero(weight[1:-1]>0)+1
    w=weight[active,None,None]
    centers=[]
    axes=[]
    heights=[]
    mid=(a[active,edges[0]]+b[active,edges[1]])*.5
    for p,edge in zip((a,b),edges):
        face=p[active[:,None],lip_indices(edge,4)]
        centers.append(face.mean(1))
        diff=face[:,0]-face[:,1]
        axes.append(unit(diff))
        heights.append(np.linalg.norm(diff,axis=1))
    n=unit(axes[0]+axes[1])
    chord=centers[1]-centers[0]
    tangent=unit(chord-n*np.sum(n*chord,axis=1,keepdims=True))
    # Start the contact wall a little thinner than the two crests. Both
    # rings keep their individual depth and arch outside the contact area.
    h=np.maximum(floor[active],.68*np.minimum(*heights))
    lip=mid[:,None,:]+h[:,None,None]*n[:,None,:]*np.array([.5,-.5])[None,:,None]
    for p,edge,center,sign in zip((a,b),edges,centers,(-1,1)):
        reach=np.sum((center-mid)*tangent,axis=1)*sign
        require(np.all(reach[weight[active]==1.]>0),
                "共边超出两个截面中心，请核对连接的边和发束顺序","surface")
        step=tangent*(sign*reach/3.)[:,None]
        for j,target in ((1,lip),(2,lip+step[:,None,:])):
            idx=(active[:,None],lip_indices(edge,j))
            p[idx]+=(target-p[idx])*w
        # Fit back to the unshared crest, using the full width of each half.
        idx=(active[:,None],lip_indices(edge,3))
        crest=p[active[:,None],lip_indices(edge,4)]
        target=.5*(lip+step[:,None,:]+crest)+.25*step[:,None,:]
        d=target[:,0]-target[:,1]
        deficit=np.maximum(0.,floor[active]-np.linalg.norm(d,axis=1))
        target+=unit(d)[:,None,:]*deficit[:,None,None]*np.array([.5,-.5])[None,:,None]
        p[idx]+=(target-p[idx])*w
    rows=active[weight[active]==1.]
    for edge,p in zip(edges,(a,b)):
        p[rows[:,None],lip_indices(edge,1)]=lip[weight[active]==1.]
    nets=[np.stack([p[active[:,None],lip_indices(e,j)] for j in (1,2,3)],axis=2)
          for p,e in zip((a,b),edges)]
    couple(*nets,weight[active])
    for p,e,net in zip((a,b),edges,nets):
        p[active[:,None],lip_indices(e,3)]=net[:,:,2]
    return np.stack([(rows[:,None]-1)*16+lip_indices(edge,1) for edge in edges],axis=2).reshape(-1,2)


def ring_report(a,b,seam):
    """The centre rail, both lips and their two neighbouring rows are material vertices."""
    edges=seam["edges"]
    ia,ib=np.array(seam["pairs"],dtype=int).T
    gap=float(np.max(np.linalg.norm(a.v[ia]-b.v[ib],axis=1)))
    rows=ia[(ia%16==edges[0]) & (ia<len(a.v)-2)]//16
    derivatives=[]
    nets=[]
    lows=[]
    for p,e in zip((a,b),edges):
        v=p.v[:-2].reshape(-1,16,3)
        lips=v[rows[:,None],lip_indices(e,1)]
        nets.append(np.stack([v[rows[:,None],lip_indices(e,i)] for i in range(1,5)],axis=2))
        j=np.arange(1,8)
        lows.append(float(np.linalg.norm(v[rows[:,None],j]-v[rows[:,None],-j],axis=-1).min()))
        derivatives.append(unit(v[rows[:,None],lip_indices(e,2)]-lips))
    u,v=derivatives
    turn=float(np.degrees(np.arctan2(np.linalg.norm(np.cross(u,v),axis=-1),-np.sum(u*v,axis=-1))).max())
    report=dict(gap_mm=gap,tangent_deg=turn,min_thickness_mm=min(lows))
    if seam.get("order")==2:
        report.update(seam_report(*nets))
        report["gap_mm"]=max(gap,report["gap_mm"])
        guard(report,a.name,b.name)
    require(report["gap_mm"]<1.e-7 and report["tangent_deg"]<1.e-5 and min(lows)+1.e-7>=seam["min_thickness_mm"],
            "分缝发束的共边、切线或厚度不满足约束，请同步修改两束","surface",
            part=a.name,neighbor=b.name,**report)
    return report


def _volume(p):
    a, b, c = (p.v - p.v.mean(0))[p.f].transpose(1, 0, 2)
    return float(np.einsum("ij,ij->", a, np.cross(b, c)) / 6)
