"""Registered drawing regions, held-out views and constrained edits in project coordinates."""
from dataclasses import replace

import numpy as np
from PIL import Image as Image

from .camera import Camera, project
from .character_regions import group
from .file_info import stale
from .reference_metrics import attachments, evaluate, masks, normal_map, region
from .reference_metrics import bands as bands
from .reference_metrics import eye_channels as eye_channels
from .reference_metrics import eye_shape as eye_shape
from .reference_metrics import motif_stats as motif_stats
from .reference_metrics import rect as rect
from .review_samples import sample
from .validation import positive, require, vec


def constraints(renderer,parts,design,name,keys,use_contour,use_normals,normal_maps=None):
    """Point equations for projection, or edge-plane equations for painted normals."""
    from scipy.ndimage import binary_erosion, distance_transform_edt
    from scipy.spatial import cKDTree
    p=parts[name]
    equations=[]
    free=np.zeros(len(p.v),bool)
    freeze=np.zeros_like(free)
    for key in keys:
        ref=design["references"][key]
        require(ref.get("usage","fit")=="fit","留出或展示用机位不能参与拟合")
        require(ref.get("layer","visible") in ("visible","isolated"),"不可将绘制的眼部色块当作几何边界")
        cam=Camera(ref["camera"],parts)
        valid,mask=masks(cam,ref)
        seen,hidden,full,ids=region(renderer,parts,design,ref,cam)
        require(name in ids,"参考中不含目标部件")
        part_ids=np.unique(p.f[ids[name]])
        free[part_ids]=True
        axes=cam.axes[:2]*np.array([[1],[-1]])
        weight=positive(ref.get("weight",1),"weight")
        xy=project(cam,p.v)
        isolated=ref.get("layer")=="isolated"
        x,y=np.rint(xy).astype(int).T
        ok=(x>=0)&(y>=0)&(x<cam.size[0])&(y<cam.size[1])
        x=np.clip(x,0,cam.size[0]-1)
        y=np.clip(y,0,cam.size[1]-1)
        ok &= valid[y,x]
        if not isolated:
            ok &= ~hidden[y,x]&((p.v-cam.center)@cam.axes[2]>=full.depth[y,x]-2*full.pitch)
        for a in ref.get("landmarks",{}).values():
            if a["part"]==name and ok[a["vertex"]]:
                i=a["vertex"]
                for axis,d in zip(axes,(vec(a["pixel"],2)-xy[i])*full.pitch):
                    equations.append((i,None,axis,d,weight*a.get("weight",1),"point"))
        edge=seen & ~binary_erosion(seen)
        if use_contour and mask is not None:
            # The isolated contour belongs to this part even where the assembled
            # view is covered by hair, another garment or a foreground accessory.
            valid_edge=binary_erosion(valid)
            if not isolated:
                from scipy.ndimage import binary_dilation
                valid_edge &= ~binary_dilation(hidden)
            source=np.argwhere(edge&valid_edge)[:,::-1]
            target=np.argwhere(mask&~binary_erosion(mask)&valid_edge)[:,::-1]
            if len(source) and len(target):
                d,ix=cKDTree(xy[part_ids]).query(source)
                hits={}
                for row,nearest in enumerate(ix):
                    i=int(part_ids[nearest])
                    if ok[i] and (i not in hits or d[row]<d[hits[i]]):
                        hits[i]=row
                if hits:
                    start=source[list(hits.values())]
                    end=target[cKDTree(target).query(start)[1]]
                    for i,delta in zip(hits,(end-start)*full.pitch):
                        for axis,amount in zip(axes,delta):
                            equations.append((i,None,axis,amount,weight,"contour"))
        if use_normals and "normals" in ref:
            normal=normal_maps[key] if normal_maps is not None else normal_map(ref,cam)
            pixels=normal[y,x]
            nv=(pixels[:,:3]/127.5-1)@cam.axes
            length=np.linalg.norm(nv,axis=1)
            nv/=np.maximum(length[:,None],1e-10)
            safe=ok & seen[y,x] & (pixels[:,3]>0) & (length>.5) & ((nv@cam.axes[2])>.1)
            near=distance_transform_edt(~edge)[y,x]<=2
            freeze[part_ids[near[part_ids]]]=True
            import igl
            edges=igl.edges(p.f[ids[name]])
            for i,j in edges[safe[edges].all(axis=1)]:
                n=(nv[i]+nv[j])*.5
                equations.append((int(i),int(j),n,-(p.v[i]-p.v[j])@n,weight,"normal"))
    for key,role in design.get("roles",{}).items():
        if role.get("protect"):
            ids=group(parts,design,key)
            if name in ids:
                freeze[p.f[ids[name]]]=True
    for seam in design.get("seams",{}).values():
        for k,side in enumerate(("a","b")):
            if name==seam[side]:
                freeze[np.asarray(seam["pairs"])[:,k]]=True
    if p.origin.get("kind")=="head":
        freeze[p.origin["rings"]["neck"]]=True
        for rim in ("mouthLower","mouthUpper"):
            if rim in p.origin["rings"]:
                freeze[p.origin["rings"][rim]]=True
        if use_normals:
            for child,tri,w in attachments(parts,p):
                freeze[tri]=True
    return equations,free&~freeze


def fit(db,renderer,q):
    from collections import Counter

    from scipy.sparse import coo_matrix, eye, kron, vstack
    from scipy.sparse.csgraph import dijkstra
    from scipy.sparse.linalg import lsqr

    from .editing import check_update
    from .patterns import regenerate
    from .rig import rebind_layers
    from .surfaces import propagate
    base,name=q["base"],q["part"]
    scene,design=db.scene(base),db.design(base)
    refs=design.get("references",{})
    if any(p.origin.get("kind")=="parted" and p.origin.get("collection")==name for p in scene.values()):
        from .fitting.hair import solve
        return solve(db,renderer,scene,design,q)
    keys=q.get("references",[k for k,r in refs.items() if r.get("usage","fit")=="fit"
                             and name in group(scene,design,r["role"]) and r.get("layer","visible") in ("visible","isolated")])
    require(keys and isinstance(keys,list) and len(keys)==len(set(keys)),"需要参与拟合的参考")
    require(not stale(design),"参考图或贴图已更新，请重新登记","stale")
    p=scene[name]
    require(not p.locked and p.guide is None and p.origin.get("kind") not in ("locks","parted"),"锁定或导向发束需由原参数调整")
    limit=positive(q["limit_mm"],"limit_mm")
    radius=positive(q["radius_mm"],"radius_mm")
    from .fitting.agreement import compare, diagnose, reconcile
    maps={k:normal_map(r,Camera(r["camera"],scene)) for k,r in refs.items()
          if "normals" in r and r.get("usage")!="display"}
    before=evaluate(renderer,scene,design,normal_maps=maps)
    excluded=reconcile(scene,design,keys,before)
    equations,eligible=constraints(renderer,scene,design,name,keys,q.get("contour",False),q.get("normals",False),maps)
    if excluded:
        for part,i in excluded:
            if part==name:
                eligible[i]=False
        equations=[r for r in equations if (name,r[0]) not in excluded and (name,r[1]) not in excluded]
        require(equations,"不同机位给出的目标相互矛盾，无其他可用位置","reference_conflict",
                conflicts=diagnose(before,design)["conflicts"])
    require(equations,"指定的参考层内没有有效拟合目标")
    fade = None
    if "bounds_mm" in q or "fade_mm" in q:
        from .cross_sections import range_weight
        require("bounds_mm" in q and "fade_mm" in q, "局部拟合需要 bounds_mm 与 fade_mm")
        fade = range_weight(p,q["bounds_mm"],positive(q["fade_mm"],"fade_mm"))
        eligible &= fade>0
        equations=[eq for eq in equations if eligible[eq[0]] or (eq[1] is not None and eligible[eq[1]])]
        require(equations,"范围内没有可拟合目标")
    seeds=np.unique([i for i,j,*_ in equations])
    use=eligible & (dijkstra(p.graph,directed=False,indices=seeds,min_only=True,limit=radius)<radius)
    require(use.any(),"所有拟合位置都处于保护范围")
    lookup=np.cumsum(use)-1
    rows=[]; cols=[]; values=[]; rhs=[]
    for i,j,axis,value,w,kind in equations:
        for point,sign in ((i,1),(j,-1)):
            if point is not None and use[point]:
                rows.extend([len(rhs)]*3)
                cols.extend(3*lookup[point]+np.arange(3))
                values.extend(sign*axis*np.sqrt(w))
        rhs.append(value*np.sqrt(w))
    n=int(use.sum())
    A=coo_matrix((values,(rows,cols)),shape=(len(rhs),3*n))
    edges=p.graph.tocoo()
    active=use[edges.row]|use[edges.col]
    a,b=edges.row[active],edges.col[active]
    ids=np.arange(len(a))
    D=coo_matrix((np.tile([1.,-1.],len(a)),(np.repeat(ids,2),np.column_stack([a,b]).ravel())),
                 shape=(len(a),len(p.v))).tocsr()[:,use]
    matrix=vstack([A,kron(D,eye(3))*positive(q.get("smooth",.35),"smooth")])
    result=lsqr(matrix,np.pad(rhs,(0,len(a)*3)),damp=.03,iter_lim=150)
    offsets=result[0].reshape(-1,3)
    if fade is not None:
        offsets *= fade[use,None]
    xyz=p.v.copy()
    xyz[use]+=offsets*np.minimum(1,limit/np.maximum(np.linalg.norm(offsets,axis=1,keepdims=True),1e-12))
    from .fitting.agreement import objective
    from .validation import Problem
    goal=objective(before,design,keys,q.get("normals"))
    attempts=[]
    def candidate(xyz):
        new=p.updated(xyz)
        if p.shading is not None:
            normals=p.shading.copy()
            normals[p.f[(xyz!=p.v).any(1)[p.f].any(1)]]=0
            new=replace(new,shading=normals)
        changes=[check_update(p,new,limit)]
        after={**scene,name:new}
        if p.origin.get("kind")=="head":
            move=xyz-p.v
            for child,tri,w in attachments(scene,p):
                delta=np.einsum("ij,ijk->ik",w,move[tri])
                if not np.any(delta):
                    continue
                require(not child.locked,"贴合在脸上的部件已锁定",part=child.name)
                after[child.name]=child.updated(child.v+delta)
                changes.append(check_update(child,after[child.name],limit))
        changes.extend(propagate(after,p,limit,check_update))
        for owner in scene.values():
            row=owner.origin.get("_pattern",{})
            if row.get("against") in scene and after[row["against"]] is not scene[row["against"]]:
                changes.extend(regenerate(after,scene,owner,row,limit,check_update))
        rebind_layers(after,scene)
        return after,changes
    best=None
    for scale in (1.,.5,.25,.125,.0625):
        try:
            after,changes=candidate(p.v+(xyz-p.v)*scale)
        except Problem as ex:
            if ex.code not in ("fold","limit"):
                raise
            attempts.append(dict(scale=scale,reason=ex.code))
            continue
        test=evaluate(renderer,after,design,names=keys,normal_maps=maps)
        value=objective(test,design,keys,q.get("normals"))
        attempts.append(dict(scale=scale,loss=value if np.isfinite(value) else None))
        if np.isfinite(value) and (best is None or value<best[0]):
            best=value,after,changes,test
        if value<goal-1e-6:
            break
    require(best is not None,"所有步长都导致无效几何或目标丢失","no_improvement",attempts=attempts)
    value,after,changes,preview=best
    preview.update(evaluate(renderer,after,design,names=[k for k in refs if k not in keys],normal_maps=maps))
    agreement=compare(before,preview,design)
    agreement.update(attempts=attempts,objective_before=goal if np.isfinite(goal) else None,objective_after=value)
    if value>=goal:
        agreement["recommendation"]="retain_base"
    info=dict(op="fit_reference",reads=list(scene),references=keys,label=q.get("label",""),
              equations=dict(Counter(item[-1] for item in equations)),agreement=agreement)
    return dict(**db.save(base,after,info),changes=changes,equations=info["equations"],
                before=before,candidate=preview,iterations=result[2],agreement=agreement,applied=False)
