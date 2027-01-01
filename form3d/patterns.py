"""Shared-edge hair from explicit 3D strokes, with optional support and bone chains."""
from dataclasses import replace
import numpy as np
from scipy.interpolate import PchipInterpolator

from .geometry import Part
from .validation import fields, positive, require, vec
from .rig import skeleton, pack
from .hair.surface_constraints import extrusion, fork_path, join_surface, check_faces, smoother, strip_report
from .surfaces import count, solid_sheet


def spline(points):
    points = np.asarray([vec(p) for p in points])
    require(len(points)>=2,"一条边至少需要两个点")
    arc = np.r_[0,np.cumsum(np.linalg.norm(np.diff(points,axis=0),axis=1))]
    require(np.all(np.diff(arc)>1.e-7),"相邻控制点重合")
    return PchipInterpolator(arc/arc[-1],points)


def path(points, t):
    return spline(points)(np.clip(t,0,1))


def separation(t,split,free):
    if split==1:
        return np.zeros_like(t)
    require(0<split<free<=1,"分叉后应逐渐独立")
    k=np.clip((t-split)/(free-split),0,1)
    return smoother(k)


def boundary(edge,t,branch):
    fields(edge,"shared split free left right normal second_per_mm")
    split = edge.get("split",1.)
    require(0 < split <= 1,"分叉位置超出范围")
    shaft = spline(edge["shared"])
    if split == 1:
        require(not {"left","right"} & edge.keys(),"分支需要 split")
        return shaft(t)
    free = edge.get("free",1.)
    require(split<free<=1,"请在分叉后指定完全分开的位置")
    target=path([edge["shared"][-1],*edge[branch]],(t-split)/(1-split))
    return fork_path(shaft,target,t,split,free)


def supported(points,body,gap,blend):
    pts = points.reshape(-1,3)
    starts = pts.copy()
    starts[:,1] = body.bounds[0,1]-gap-1
    rays = np.zeros_like(starts)
    rays[:,1] = 1
    ids,dist,_ = body.tree.intersect_ray_first(body.v,body.f,starts,rays)
    hit = ids.ravel()>=0
    require(hit.any(),"发束与支撑面没有重叠")
    target = starts[hit,1]+dist.ravel()[hit]-gap
    # Round the onset of contact. Never move a strand toward the eye.
    push = pts[hit,1]-target
    width = min(blend,gap)
    pts[hit,1] -= np.maximum(push,0.) + .25*width*np.maximum(1.-abs(push)/width,0.)**2


def weights(vertices,rig,row,u):
    if not rig:
        return None
    ids=skeleton(rig)
    root=ids[row.get("root","Head")]
    chains=row.get("chains",[])
    if not chains:
        return pack(np.full((len(vertices),1),root), np.ones((len(vertices),1)))
    indices, influence=[],[]
    for chain in chains:
        fields(chain,"name u")
        bones = []
        while chain["name"]+"_"+str(len(bones)) in ids:
            bones.append(ids[chain["name"]+"_"+str(len(bones))])
        require(len(bones)>=2,"发束骨链至少需要两节")
        z = np.array([rig[k]["head_mm"][2] for k in bones])
        require(np.all(np.diff(z)<0),"骨链必须从上向下排列")
        coord=np.interp(-vertices[:,2],-z,np.arange(len(z)))
        # Cross-fade to the root above the first moving joint.
        along=np.clip((z[0]-vertices[:,2])/positive(row.get("blend_mm",35),"blend_mm"),0,1)
        lateral=1./(.02+(u-chain["u"])**2)
        indices.append(np.full(len(u),root))
        influence.append((1-along)*lateral)
        for i,bone in enumerate(bones):
            indices.append(np.full(len(u),bone))
            influence.append(lateral*along*np.maximum(0,1-abs(i-coord)))
    return pack(np.column_stack(indices),np.column_stack(influence))


def generate(row,rig,parts,controls=None):
    fields(row,"kind edges spans mode steps ease root pivot_mm unit chains against gap_mm blend_mm color locked min_thickness_mm min_bend_radius_mm")
    require(row["mode"] in ("fringe","back","side","cap","under"),"未知发束分区")
    edges,spans = row["edges"],row["spans"]
    require(len(edges)==len(spans)+1>=2,"N 束需要 N+1 条边界")
    t = np.linspace(0,1,count(row.get("steps",48),3,1024)+1)
    t = t**positive(row.get("ease",1.),"ease")
    unit=positive(row.get("unit",1.),"unit")
    pivot=vec(row.get("pivot_mm",[0,0,0]))
    u = np.linspace(0,1,9)
    floor=positive(row["min_thickness_mm"],"min_thickness_mm") if "min_thickness_mm" in row else 0.
    depths=[max(floor,positive(s.get("thick_mm",4),"thick_mm")*unit) for s in spans]
    sheets,rails,profiles=[],[],[]
    for i,span in enumerate(spans):
        fields(span,"id range bend_mm thick_mm camber_mm lift_mm tint taper_from")
        left=boundary(edges[i],t,"right")
        right=boundary(edges[i+1],t,"left")
        xyz = (left[:,None,:]*(1-u[None,:,None])+right[:,None,:]*u[None,:,None])
        xyz = (xyz-pivot)*unit+pivot
        depth=depths[i]
        taper=span.get("taper_from")
        height=np.full_like(t,depth)
        if taper is not None:
            require(type(taper) in (int,float) and 0<=taper<1,"taper_from 应在 0 和 1 之间")
            end=min(depth,max(floor,.08*depth))
            height+=(end-depth)*smoother((t-taper)/(1-taper))
        height=height[::-1]
        profiles.append(height)
        convex, lift, bend = vec([span.get("camber_mm",1.3),span.get("lift_mm",0.),span.get("bend_mm",0.)])
        offset=np.c_[bend*np.sin(np.pi*t),-convex-lift*t,np.zeros_like(t)]*unit
        # Limit the slope at a narrowing end so its crest doesn't turn
        # back past its own border. Keep unaffected rows unchanged.
        chord=xyz[:,-1]-xyz[:,0]
        size=np.linalg.norm(chord,axis=1)
        gain=np.minimum(1.,.19*size/np.maximum(1e-9,np.linalg.norm(offset,axis=1)))
        xyz+=(4*u*(1-u))[None,:,None]*(gain[:,None]*offset)[:,None]
        if "against" in row:
            supported(xyz,parts[row["against"]],positive(row.get("gap_mm",4),"gap_mm")+depth/2,
                      positive(row.get("blend_mm",35),"blend_mm"))
        xyz = xyz[::-1]
        normals = np.cross(np.gradient(xyz,axis=1),np.gradient(xyz,axis=0))
        size=np.linalg.norm(normals,axis=2,keepdims=True)
        require(size.min()>1.e-9,"发束边界重合，请给发梢保留宽度")
        rails.append(xyz)
        h=height[:,None,None]
        v,f=solid_sheet(xyz,extrusion(xyz,normals/size,height),False,-h/2,h)
        lo,hi=vec(span.get("range",[-1+2*i/len(spans),-1+2*(i+1)/len(spans)]),2)
        across,along=np.meshgrid(lo+(hi-lo)*u,t[::-1])
        uv=np.tile(np.c_[across.ravel(),along.ravel()],(2,1))
        paint=np.tile(np.r_[vec(span.get("tint",[1,1,1])),1.],(len(v),1))
        origin=dict(kind="locks",mode=row["mode"],span=i,collection=spans[0]["id"])
        if i==0:
            origin["_pattern"]=row
        if "against" in row:
            origin["against"]=row["against"]
        sheets.append(Part(span["id"],v,f,row.get("color","#29243e"),row.get("locked",False),origin,
                           art=np.c_[uv,paint],skin=weights(v,rig,row,uv[:,0])))
    # The offset surfaces drift apart if each panel thickens along its own normal.
    # Join both lips on the actual output, including skin weights and the painted normals.
    for i,edge in enumerate(edges[1:-1]):
        split=edge.get("split",1.)
        blend=1-separation(t[::-1],split,edge.get("free",1.))
        a,b=sheets[i:i+2]
        n=9*len(t)
        ia=np.arange(8,n,9)
        ib=ia-8
        left,right=np.r_[ia,ia+n],np.r_[ib,ib+n]
        factor=np.tile(blend,2)[:,None]
        fitted,outer,second=join_surface(a,b,edge,blend,np.minimum(*profiles[i:i+2]),rails[i:i+2])
        if controls is not None:
            controls[i+1]=second
        normal=np.vstack([outer,-outer])
        for j,p,ix,v in ((i,a,left,fitted[0]),(i+1,b,right,fitted[1])):
            shading=replace(p,v=v,shading=None).normals.copy()
            if j==i and i>0:
                shading[right]=p.shading[right]
            shading[ix]=shading[ix]*(1-factor)+normal*factor
            shading[ix]/=np.maximum(np.linalg.norm(shading[ix],axis=1,keepdims=True),1.e-10)
            skin=None if p.skin is None else p.skin.copy()
            if skin is not None:
                skin[ix]=pack(np.c_[p.skin[ix,:4],a.skin[left,:4],b.skin[right,:4]],
                              np.c_[p.skin[ix,4:]*(1-factor),a.skin[left,4:]*factor*.5,b.skin[right,4:]*factor*.5])
            origin=dict(p.origin)
            if j==i:
                origin["_shared_next"]=dict(part=b.name,rows=len(t),split=split,order=2,
                                            pairs=np.c_[left,right][factor[:,0]==1].tolist())
            sheets[j]=replace(p,v=v,shading=shading,skin=skin,origin=origin)
    for i,p in enumerate(sheets):
        check_faces(p)
        report=strip_report(p,sheets[i+1] if i+1<len(sheets) else None,row)
        yield replace(p,origin=dict(p.origin,surface=report))


def retrace(scene,edit,check):
    """Move one named edge on every sharing strand, retaining local edits on top."""
    fields(edit,"op part edge set limit_mm")
    part=scene[edit["part"]]
    require(part.origin.get("kind")=="locks","retrace 只编辑共边发束")
    owner=scene[part.origin["collection"]]
    row=owner.origin["_pattern"]
    edges=list(row["edges"])
    i=edit["edge"]
    require(type(i) is int and 0<=i<len(edges),"边界编号超出范围")
    limit=positive(edit["limit_mm"],"limit_mm")
    edges[i]=dict(edges[i])
    edges[i].pop("second_per_mm",None)
    edges[i].update(edit["set"])
    nextrow=dict(row,edges=edges)
    linked=regenerate(scene,scene,owner,nextrow,limit,check,edge_index=i)
    return dict(op="retrace",part=part.name,edge=i,linked=linked)


def regenerate(scene,previous,owner,nextrow,limit,check,edge_index=None):
    """Fit the old and new strokes against their respective support surfaces."""
    from dataclasses import replace
    row=owner.origin["_pattern"]
    rig=next((p.origin["_rig"] for p in scene.values() if "_rig" in (p.origin or {})),[])
    # Changing one boundary changes panel width. Retain the second-order
    # conditions of its neighbours so retracing does not pull the next lock.
    original={}
    old=list(generate(row,rig,previous,original if edge_index is not None else None))
    for j,second in original.items():
        if abs(j-edge_index)==1:
            nextrow["edges"][j]=dict(nextrow["edges"][j],second_per_mm=second.tolist())
    fresh=list(generate(nextrow,rig,scene))
    linked=[]
    for basis,item in zip(old,fresh):
        current=scene[item.name]
        if ((item.name!=owner.name or row==nextrow) and np.array_equal(basis.v,item.v)
                and np.array_equal(basis.art,item.art) and np.array_equal(basis.shading,item.shading)
                and np.array_equal(basis.skin,item.skin)):
            continue
        require(not current.locked,"相邻发束或边界已锁定","locked",part=item.name)
        require(np.array_equal(item.f,current.f),"不能改变已有发束的拓扑")
        revised=replace(current,v=item.v+(current.v-basis.v),art=item.art,
                        shading=item.shading,skin=item.skin,origin=dict(current.origin,**item.origin))
        linked.append(check(current,revised,limit))
        scene[item.name]=revised
    return linked
