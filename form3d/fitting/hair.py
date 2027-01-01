"""Inverse fitting of parted solids. Each sample votes for displacement and width in 3D."""
import numpy as np
from scipy.ndimage import distance_transform_edt, maximum_filter, minimum_filter, gaussian_filter1d
from scipy.spatial import cKDTree

from .reference import extract, load, edge
from ..validation import positive, require, Problem
from ..file_info import stale
from ..character_regions import group
from ..camera import Camera
from ..reference_metrics import masks, rect, evaluate
from ..camera import project
from ..hair_solid import T
from ..parting import retrace
from ..editing import check_update
from .agreement import compare


def drawings(scene,design,root,keys):
    out={}
    for name,ref in design.get("references",{}).items():
        if ref.get("usage","fit")=="display" or name not in keys and ref.get("usage")!="holdout":
            continue
        ids=group(scene,design,ref["role"])
        if not any(scene[n].origin.get("collection")==root for n in ids):
            continue
        require(ref.get("usage","fit")=="fit" or name not in keys,"留出机位不能参与拟合")
        cam=Camera(ref["camera"],scene)
        valid,target=masks(cam,ref)
        require(target is not None,"发型拟合需要轮廓",view=name)
        ink=edge(target)
        if "image" in ref:
            ink=ink|extract(load(ref,cam.size),"edges")
        zone=np.zeros_like(valid)
        if "opening_px" in ref:
            require(ref.get("layer")!="isolated","检查脸侧开口需要保留头部遮挡")
            zone[rect(ref["opening_px"],cam.size)]=True
        elif ref.get("layer")!="isolated" and cam.axes[2,1]<-.7:
            y,x=np.nonzero(target)
            # Limit the opening to the lower-central negative space of the drawing.
            left,right=x.min(),x.max()
            top,bottom=y.min(),y.max()
            zone[round(top+.45*(bottom-top)):round(top+.89*(bottom-top)),
                 round(left+.27*(right-left)):round(left+.73*(right-left))]=True
        record=dict(cam=cam,mask=target,valid=valid,zone=valid&zone&~target,
                    isolated=ref.get("layer")=="isolated",weight=ref.get("weight",1),ids=ids)
        for k,mask in (("ink",ink),("boundary",edge(target))):
            require((mask&valid).any(),"未找到可见笔画或边界",view=name)
            record[k]=distance_transform_edt(~(mask&valid),return_indices=True)
        out[name]=record
    require(set(keys)<=out.keys() and keys,"请指定属于同一发型的参考图")
    return out


def observe(renderer,scene,draw,locks,system=None):
    cam=draw["cam"]
    full=renderer.surface({n:scene[n] for n in draw["ids"]} if draw["isolated"] else scene,cam)
    mask=full.mask(draw["ids"])
    sel=mask&draw["valid"]
    boundary=edge(mask)
    layer=(maximum_filter(full.labels,3)!=minimum_filter(full.labels,3))&sel
    distance=np.where(boundary,draw["boundary"][0],draw["ink"][0])
    extra=sel&draw["zone"]
    mismatch=(mask^draw["mask"])&draw["valid"]
    score=float((mismatch.sum()+extra.sum()*2+.3*np.minimum(distance[layer],10).sum()) /
                max(1,(draw["mask"]&draw["valid"]).sum()))
    result=dict(loss=score,outline_error_px=int(mismatch.sum()),opening_blocked_px=int(extra.sum()),
                visible_edge_px=int(layer.sum()),locks={})
    axes=cam.axes[:2]*np.array([[1],[-1]])
    for n in locks:
        if n not in draw["ids"]:
            continue
        p=scene[n]
        number=full.names.index(n)
        yy,xx=np.where(layer&(full.labels==number))
        rows=p.v[:-2].reshape(len(T)-2,16,3)
        mid=np.vstack([p.v[-2],(rows[:,4]+rows[:,12])*.5,p.v[-1]])
        xy=np.rint(project(cam,mid)).astype(int)
        x,y=xy.T
        inside=(x>=0)&(y>=0)&(x<cam.size[0])&(y<cam.size[1])
        visible=full.labels[y[inside],x[inside]]
        front,counts=np.unique(visible[(visible!=number)&(visible!=0)],return_counts=True)
        width=np.linalg.norm(rows[:,0]-rows[:,8],axis=1)
        bend=np.gradient(mid,axis=0)
        bend/=np.maximum(1.e-8,np.linalg.norm(bend,axis=1,keepdims=True))
        turn=np.linalg.norm(np.gradient(bend,axis=0),axis=1)
        stages=[0,int(width.argmax()+1),int(turn[6:-3].argmax()+6),len(T)-1]
        result["locks"][n]=dict(visible_edge_px=len(xx),in_front={full.names[k]:int(c) for k,c in zip(front,counts)},
            opening_blocked_px=int((extra&(full.labels==number)).sum()),maximum_width_mm=float(width.max()),
            root_widest_turn_tip_px=xy[stages].tolist())
        if system is None or not len(xx) or p.locked:
            continue
        outer=boundary[yy,xx]
        target=np.where(outer[:,None],draw["boundary"][1][:,yy,xx].T,draw["ink"][1][:,yy,xx].T)
        pixels=np.c_[xx,yy]
        depth=full.depth[yy,xx]
        xyz=((pixels+.5-np.array(cam.size)/2)*full.pitch)@axes+depth[:,None]*cam.axes[2]+cam.center
        ids=cKDTree(p.v).query(xyz)[1]
        sample=ids//16+1
        sample[ids==len(p.v)-2]=0
        sample[ids==len(p.v)-1]=len(T)-1
        delta=(target[:,::-1]-pixels)*full.pitch
        radius=np.vstack([np.zeros(3),(rows[:,0]-rows[:,8])*.5,np.zeros(3)])[sample]
        frac=np.clip(((xyz-mid[sample])*radius).sum(1)/np.maximum(1.e-6,(radius**2).sum(1)),-1,1)
        # Radius expressed as change in mm per 10 mm half-width. Both edges vote independently.
        A=np.empty((len(ids),2,4))
        A[:,:,:3]=axes
        A[:,:,3]=frac[:,None]*(radius@axes.T)/10
        weights=draw["weight"]*np.where(outer,3.,1.)*np.where(extra[yy,xx],3.,1.)
        weights/=np.maximum(1,np.linalg.norm(delta,axis=1)/4)
        normal,rhs=system[n]
        np.add.at(normal,sample,(A.transpose(0,2,1)@A)*weights[:,None,None])
        np.add.at(rhs,sample,np.einsum("nij,ni->nj",A,delta)*weights[:,None])
    return result


def solve(db,renderer,scene,design,q):
    require(not stale(design),"请重新登记已更新的原图","stale")
    root=q["part"]
    locks={n:p for n,p in scene.items() if p.origin.get("collection")==root and p.origin.get("lock")}
    owner=next(p for p in locks.values() if "_layout" in p.origin)
    keys=q.get("references",[k for k,r in design.get("references",{}).items() if r.get("usage","fit")=="fit"
                             and set(locks).intersection(group(scene,design,r["role"]))])
    require(keys and len(keys)==len(set(keys)),"需要唯一的发型机位")
    limit=positive(q["limit_mm"],"limit_mm")
    draw=drawings(scene,design,root,keys)
    system={n:(np.zeros((len(T),4,4)),np.zeros((len(T),4))) for n in locks}
    prior=owner.origin["_layout"].get("flow",{}).get("measured",{})
    before={k:observe(renderer,scene,draw[k],locks,system if k in keys else None) for k in draw}
    frozen={n for role,r in design.get("roles",{}).items() if r.get("protect") for n in group(scene,design,role)}
    step={}
    for n,(N,rhs) in system.items():
        if not N.any() or n in frozen:
            continue
        length=np.linalg.norm(np.diff(locks[n].origin["_guide"],axis=0),axis=1).sum()
        sigma=np.clip(positive(q.get("radius_mm",15),"radius_mm")*len(T)/length,1.8,12.)
        def smooth(a):
            return gaussian_filter1d(a,sigma,axis=0,mode="nearest")
        N=smooth(N)
        delta=np.linalg.solve(N+np.diag([1,1,1,1.8])[None]*(
            .7+.05*N.trace(axis1=1,axis2=2))[:,None,None],smooth(rhs)[...,None])[...,0]
        fade=np.clip((T-.10)/.28,0,1)
        delta*=fade[:,None]**2*(3-2*fade[:,None])
        delta[:,3]=np.clip(delta[:,3]/10,-.2,.2)
        delta[:,:3]*=np.minimum(1,.7*limit/np.maximum(1.e-9,np.linalg.norm(delta[:,:3],axis=1,keepdims=True)))
        step[locks[n].origin["lock"]]=delta
    require(step,"没有未锁定的可见发束")
    def loss(stats):
        return sum(draw[k]["weight"]*stats[k]["loss"] for k in keys)
    attempts=[]
    for scale in (1.,.5,.25,.125,.0625):
        measured=dict(prior)
        for n,v in step.items():
            fit=np.asarray(prior.get(n,0))+v*scale
            fit[:,3]=np.clip(fit[:,3],-.65,.65)
            measured[n]=fit.tolist()
        after=dict(scene)
        try:
            edit=dict(op="retrace",part=owner.name,set=dict(measured=measured),limit_mm=limit)
            changes=retrace(after,edit,check_update,design)
            for n in frozen.intersection(locks):
                require(np.array_equal(scene[n].v,after[n].v),"受保护的共边会移动","protected",part=n)
        except Problem as ex:
            if ex.code not in ("limit","fold"):
                raise
            attempts.append(dict(scale=scale,reason=ex.code,**ex.details))
            continue
        stats={k:observe(renderer,after,draw[k],locks) for k in keys}
        attempts.append(dict(scale=scale,loss=loss(stats)))
        if loss(stats)<loss(before) and all(stats[k]["opening_blocked_px"]<=before[k]["opening_blocked_px"] for k in keys):
            break
    else:
        raise Problem("no_improvement","该位移范围内没有保持脸侧留白并改善线稿的提案",attempts=attempts)
    stats.update({k:observe(renderer,after,r,locks) for k,r in draw.items() if k not in keys})
    old=evaluate(renderer,scene,design)
    new=evaluate(renderer,after,design)
    agreement=compare(old,new,design)
    from ..pose_metrics import contacts, seams
    rules=dict(design.get("contacts",{}))
    for n,p in scene.items():
        if p.origin.get("kind")=="head":
            rules.setdefault("skin/"+n,dict(a=root,b=n,mode="clear",gap_mm=0))
    check=dict(design,contacts=rules)
    geometry=dict(before=contacts(scene,check,renderer),candidate=contacts(after,check,renderer),
                  seams=seams(after,design),internal_overlap="permitted")
    if any(x["state"]=="fail" for x in geometry["seams"].values()):
        agreement["recommendation"]="retain_base"
    for n,a in geometry["candidate"].items():
        b=geometry["before"][n]
        if a["state"]=="fail" and (b["state"]!="fail" or a["triangle_pairs"]>b["triangle_pairs"]):
            agreement["recommendation"]="retain_base"
        elif a["state"]=="fail" and agreement["recommendation"]!="retain_base":
            agreement["recommendation"]="review"
    for k,t in stats.items():
        bad=[metric for metric in ("loss","opening_blocked_px") if t[metric]>before[k][metric]]
        if bad and k not in keys:
            agreement["regressions"].append(dict(view=k,usage="holdout",measures=bad))
            agreement["recommendation"]="retain_base"
    info=dict(op="fit_reference",reads=list(scene),references=keys,label=q.get("label",""),agreement=agreement,
              fitting=dict(collection=root,locks=len(step),attempts=attempts,original=loss(before),proposal=loss(stats)))
    return dict(**db.save(q["base"],after,info),applied=False,changes=changes,before=old,candidate=new,
                agreement=agreement,hair=dict(**info["fitting"],before=before,candidate=stats,geometry=geometry))
