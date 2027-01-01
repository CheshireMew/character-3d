"""Evaluate edits at fixed viewpoints, retain a reversible candidate only."""
import json
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from ..validation import Problem, require
from ..camera import Camera
from .reference import compare,load,extract,edge,read
from .report import grid,output
from .guard import guarded
from .settle import solve


def rim_error(mask):
    # On the central 70 percent of visible rows, an iris should have a
    # continuous arc on each side, even when the upper lid obscures it.
    y=np.flatnonzero(mask.any(1))
    if len(y)<10:
        return 1.
    y=y[round(len(y)*.15):round(len(y)*.85)]
    left=mask[y].argmax(1)
    right=mask.shape[1]-mask[y,::-1].argmax(1)
    return max(float(np.std(k-np.polyval(np.polyfit(y,k,2),y))/np.mean(right-left)) for k in (left,right))


def measure_eye(buf,q):
    iris=buf.mask(q["iris"])
    white=buf.mask(q["white"])
    lids=buf.mask(q["lids"])
    opening=iris|white
    rows=np.where(opening.any(1))[0]
    if not len(rows) or not iris.any():
        return dict(rim_error=1.,arc_mm=0.,depth_step_mm=999.,white_ratio=0.,eye_mm=0.,sclera_mm=0.,iris_mm=0.,lid_gap_mm=999.,lid_mm=0.)
    y=rows[len(rows)//2]
    col=np.flatnonzero(opening.any(0))
    mid=col[len(col)//5:len(col)-len(col)//5]
    top=opening[:,mid].argmax(0)
    indices=np.arange(iris.shape[0])[:,None]
    above=lids[:,mid]&(indices<top)
    gap=top-1-np.where(above,indices,-1).max(0)
    # Measure just the continuous band at the rim. Do not count the brow.
    final=top-1-gap
    thickness=final-np.where(~above&(indices<final),indices,-1).max(0)
    depth=buf.depth[y,opening[y]]
    arc=0.
    if len(depth)>=6:
        a,b=np.quantile(np.arange(len(depth)),[.15,.85]).astype(int)
        arc=float(depth[(a+b)//2]-.5*(depth[a]+depth[b]))
    adjacent=opening[y,1:]&opening[y,:-1]
    step=float(abs(np.diff(buf.depth[y])[adjacent]).max(initial=0.))
    return dict(rim_error=rim_error(iris),arc_mm=arc,depth_step_mm=step,white_ratio=float(white.sum()/opening.sum()),eye_mm=float(opening[y].sum()*buf.pitch),
                sclera_mm=float(white[y].sum()*buf.pitch),iris_mm=float(iris[y].sum()*buf.pitch),
                lid_gap_mm=float(np.median(gap)*buf.pitch),lid_mm=float(np.median(thickness)*buf.pitch))


def cut(m,rect):
    x,y,u,v=rect
    require(0<=x<u<=m.shape[1] and 0<=y<v<=m.shape[0],"量测范围越界")
    return m[y:v,x:u]


def measure_region(buf,v):
    stats={}
    for z in v.get("regions",[]):
        mask=cut(buf.mask(z["select"]),z["rect"])
        kind=z["measure"]
        if kind=="coverage":
            a=float(mask.mean())
        elif kind=="opening":
            a=float((cut(buf.labels,z["rect"])==0).mean())
        elif kind in ("bow","lean","width"):
            good=np.where(mask.any(1))[0]
            require(len(good)>3,"区域中没有足够可见的扫描行")
            x=np.arange(mask.shape[1])
            pos=np.where(mask[good],x,np.nan)
            left,right=np.nanmin(pos,axis=1),np.nanmax(pos,axis=1)
            track={"left":left,"right":right,"center":(left+right)*.5}[z.get("edge","center")]
            slope,offset=np.polyfit(good,track,1)
            a={"bow":float(np.quantile(abs(track-slope*good-offset),.9)*buf.pitch),
               "lean":float(abs(slope)),"width":float(np.median(right-left+1)*buf.pitch)}[kind]
        else:
            raise ValueError("未知量测 "+kind)
        stats[z["key"]]=a
    return stats


def assess(renderer,scene,v,pictures=False):
    group={n:scene[n] for n in v["only"]}
    cam=Camera(v["camera"],group)
    buf=renderer.surface(group,cam)
    ink=buf.lines()
    stats=measure_region(buf,v)
    if "eye" in v:
        stats.update(measure_eye(buf,v["eye"]))
    diff=ink
    source=v.get("reference")
    if source:
        original=load(source,cam.size)
        a=extract(original,source["mode"],source.get("colors"))
        if source["mode"]=="iris":
            # The coloured iris is an approximate landmark. Enclose its
            # silhouette without treating the white highlights as cut-outs.
            def hull(m):
                contours=cv2.findContours(m.astype("uint8"),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
                require(bool(contours),"虹膜标志不可见")
                poly=cv2.convexHull(max(contours,key=cv2.contourArea))
                return cv2.fillConvexPoly(np.zeros(m.shape,"uint8"),poly,1).astype(bool)
            a=hull(a)
            b=hull(buf.mask(v["eye"]["iris"]))
            stats["iris_center_mm"]=float(np.linalg.norm(np.argwhere(a).mean(0)-np.argwhere(b).mean(0))*buf.pitch)
            a,b=edge(a),edge(b)
        else:
            b=(edge(buf.labels!=0) if source["mode"]=="outline" else np.asarray(ink)[:,:,0]<155)
        valid=np.ones(a.shape,bool)
        for box in source.get("ignore",[]):
            cut(valid,box)[:]=False
        a&=valid
        b&=valid
        require(a.any() and b.any(),"参考或模型没有可辨识的结构")
        values,diff=compare(a,b,source.get("tolerance_px",5))
        stats.update(values)
        stats["line_error_mm"]=float(values["to_test_px"]*buf.pitch)
    else:
        original=None
    issues=[]
    score=0.
    for key,limit in v.get("targets",{}).items():
        lo,hi=limit[:2]
        val=stats[key]
        loss=max(lo-val,val-hi,0.)
        unit=limit[2] if len(limit)>2 else max(hi-lo,.01)
        require(lo<=hi and unit>0 and np.isfinite([unit,lo,hi,val]).all(),"检查目标或实测值无效")
        if loss:
            issues.append(dict(metric=key,actual=round(val,4),expected=[lo,hi],
                               action=v.get("advice","对照相同机位的原图、轮廓和遮挡关系")))
        score+=loss/unit
    result=dict(name=v["name"],score=score,metrics=stats,issues=issues)
    if not pictures:
        return result
    image=renderer.material().image(group,cam,samples=2)
    return result,original,image,ink,diff


def ledger(db,rev,views,results):
    from ..review import update,queue
    existing=queue(db)["tasks"]
    ids=[]
    for v,t in zip(views,results):
        if not t["issues"]:
            continue
        key="结构复审 · "+t["name"]+" · "
        found=next((k for k in existing if k["title"].startswith(key) and k["state"]!="accepted"
                    and k["rev"]==rev and set(k["parts"])==set(v["only"])),None)
        if found:
            ids.append(found["id"])
            continue
        title=key+"、".join(x["metric"]+" "+str(x["actual"])+" 目标 "+str(x["expected"])
                            for x in t["issues"])+"。"+t["issues"][0]["action"]
        item=update(db,dict(op="review_open",parts=v["only"],title=title,rev=rev))
        ids.append(item["task"])
    return ids


def audit(db,renderer,q,views):
    rev=q.get("rev",db.head)
    base=q.get("base",db.head)
    original=db.visual(base)
    candidate=db.visual(rev)
    rows,headers,results=[],[],[]
    for v in views:
        if "out" in q:
            from PIL.ImageOps import pad
            result,source,image,ink,diff=assess(renderer,candidate,v,True)
            if base!=rev:
                group={n:original[n] for n in v["only"]}
                before=renderer.material().image(group,Camera(v["camera"],group))
            else:
                before=image
            row=[source if source else Image.new("RGB",image.size,"#e6eaf0"),before,image,ink,diff]
            rows.append([pad(p,(310,335),color="#e6eaf0") for p in row])
        else:
            result=assess(renderer,candidate,v)
        if rev!=base and v.get("watch"):
            old=assess(renderer,original,v)["metrics"]
            for key,limit in v["watch"].items():
                require(limit>=0 and np.isfinite(limit),"退步提示阈值无效")
                actual=result["metrics"][key]
                if actual>old[key]+limit:
                    result["issues"].append(dict(metric=key,baseline=round(old[key],4),
                        actual=round(actual,4),expected=["≤",round(old[key]+limit,4)],
                        action="对照基准排查其他角度的退步。"+v.get("advice","复核局部几何。")))
        headers.append(v["name"]+("   ·   局部待复审" if result["issues"] else ""))
        results.append(result)
    report=dict(base=base,rev=rev,views=results,review="independent_review_required")
    if rows:
        report["out"]=output(grid(rows,["原画或标线","基准模型","当前候选","可见投影线","红为参考独有，蓝为模型独有"],headers),q["out"])
    if q.get("enqueue"):
        report["task_ids"]=ledger(db,rev,views,results)
    return report


def checkset(renderer,scene,views):
    return [assess(renderer,scene,v) for v in views]


def preserve(scene,deltas,action):
    """Keep vulnerable interfaces fixed, fading the edit over free fabric."""
    from .settle import smooth
    from scipy.spatial import cKDTree
    for h in action.get("hold",[]):
        require(h["ease_mm"]>0 and h["near_mm"]>=0,"请检查接触保护距离")
        if "attachment" in h:
            # A brooch may terminate inside a lock. Protect the actual shared
            # mounting region rather than freezing every nearby strand.
            from igl.copyleft import cgal
            p,r=[scene[n] for n in h["attachment"]]
            pairs=cgal.intersect_other(p.v,p.f,r.v,r.f,detect_only=True)[0]
            require(len(pairs)>0,"指定的连接处没有几何接触")
            points=np.vstack((p.v[p.f[pairs[:,0]].ravel()],r.v[r.f[pairs[:,1]].ravel()]))
        else:
            points=np.vstack([scene[n].v for n in h["against"]])
        tree=cKDTree(points)
        for k in h["parts"]:
            d=tree.query(scene[k].v,distance_upper_bound=h["near_mm"]+h["ease_mm"])[0]
            deltas[k]*=smooth((d-h["near_mm"])/h["ease_mm"])[:,None]


def contacts(scene,checks):
    from igl.copyleft import cgal
    values={}
    for a,b in checks:
        p,q=scene[a],scene[b]
        require(a!=b,"层间检查需两个不同部件")
        hits=cgal.intersect_other(p.v,p.f,q.v,q.f,detect_only=True)[0]
        values[a+"/"+b]=set(map(tuple,hits.tolist()))
    return values


def fit(db,renderer,q,config,views):
    base=q.get("base",db.head)
    scene=db.scene(base)
    history=[]
    changed=set()
    actions=q.get("actions",config.get("actions",[]))
    require(actions,"缺少求解动作")
    for action in actions:
        parts=action["parts"]
        active=[v for v in views if set(parts)&set(v.get("focus",v["only"]))]
        from ..geometry import basis
        require(len({tuple(np.asarray(basis(v["camera"]["view"])).round(6).ravel()) for v in active})>=2,
                "结构修改需要至少两个检查角度")
        require(all(v.get("targets") and "center_mm" in v["camera"] and "width_mm" in v["camera"] for v in active),
                "缺少固定机位或审查标准")
        before=checkset(renderer,scene,active)
        baseline=sum(r["score"] for r in before)
        if baseline==0:
            history.append(dict(type=action["type"],parts=parts,before=before,trials=[],
                                selected=None,reason="within_targets"))
            continue
        deltas,physics=solve(scene,action)
        preserve(scene,deltas,action)
        if action.get("join"):
            from .join import bind
            physics["joins"]=[bind(scene,deltas,a,b) for a,b in action["join"]]
        checks=action.get("contacts",[])
        limits=contacts(scene,checks)
        plies=action.get("plies",[])
        if plies:
            from .plies import conflicts,reconcile
            require(len(set(plies))==len(plies) and set(plies)<=set(parts),"穿插检查需指定求解中的裁片")
            baseline_pairs=conflicts(scene,plies)
            physics["initial_pairs"]={"/".join(k):len(v) for k,v in baseline_pairs.items()}
        physics["intersections"]={k:len(v) for k,v in limits.items()}
        scales=action.get("strengths",[.35,.65,1.])
        require(0<len(scales)<=10,"请指定 1 至 10 个求解强度")
        trials=[]
        best=None
        for scale in scales:
            try:
                trial,geom=guarded(scene,deltas,scale)
                if plies:
                    trial,geom["plies"]=reconcile(scene,trial,plies,baseline_pairs)
                    geom["peak_mm"]=max(float(np.linalg.norm(trial[n].v-scene[n].v,axis=1).max()) for n in parts)
                result=checkset(renderer,trial,active)
            except Problem as exc:
                trials.append(dict(strength=scale,rejected=str(exc),details=exc.details))
                continue
            hits=contacts(trial,checks)
            regressions=[k for k in hits if hits[k]-limits[k]]
            # Embedded roots and skin intentionally meet. Even a small
            # tangential slide may change which adjacent triangle is hit.
            # Check both sides of the seam in space rather than relying on
            # a total count, and keep strict pair checks everywhere else.
            slip={}
            for seam in physics.get("joins",[]):
                from scipy.spatial import cKDTree
                a,b=seam["pair"]
                k=a+"/"+b
                require(k in limits,"接合部位也需要列入 contacts")
                def cloud(pairs):
                    ids=np.array(sorted(pairs))
                    return np.hstack([trial[n].v[trial[n].f[ids[:,i]]].mean(1)
                                      for i,n in enumerate((a,b))])
                if not hits[k]:
                    regressions.append(k+" 接合已分离")
                    continue
                old,new=cloud(limits[k]),cloud(hits[k])
                actual={n:trial[n].v-scene[n].v for n in (a,b)}
                slip[k]=dict(max_mm=bind(scene,actual,a,b,measure=True),
                             drift_mm=max(float(cKDTree(u).query(w)[0].max()) for u,w in ((old,new),(new,old))))
                if (slip[k]["max_mm"]<=action.get("join_gap_mm",.15) and
                        slip[k]["drift_mm"]<=action.get("join_drift_mm",2.5)):
                    if k in regressions:
                        regressions.remove(k)
                elif k not in regressions:
                    regressions.append(k)
            for v,b,r in zip(active,before,result):
                for key,epsilon in v.get("protect",{}).items():
                    delta=r["metrics"][key]-b["metrics"][key]
                    if (delta if key in ("line_error_mm","missing","extra","holes","lid_gap_mm") else abs(delta))>epsilon:
                        regressions.append(v["name"]+"/"+key)
                if r["score"]>b["score"]+v.get("allow_loss",0.01):
                    regressions.append(v["name"])
            score=sum(r["score"] for r in result)
            record=dict(strength=scale,score=score,regressions=regressions,geometry=geom,
                        joins=slip,intersections={k:len(v) for k,v in hits.items()},
                        new_intersections={k:len(hits[k]-limits[k]) for k in hits},
                        views=[dict(name=r["name"],metrics=r["metrics"]) for r in result])
            trials.append(record)
            if not regressions and (best is None or (score,scale)<(best[0]["score"],best[0]["strength"])):
                best=(record,trial)
        # Don't keep stepping away from the original on equal scores.
        accept=best is not None and best[0]["score"]<baseline-1.e-7
        history.append(dict(type=action["type"],parts=parts,before=before,physics=physics,
                          reason="improved" if accept else ("no_safe_trial" if best is None else "no_gain"),
                          trials=trials,selected=best[0]["strength"] if accept else None))
        if accept:
            scene=best[1]
            changed.update(parts)
    result=dict(base=base,rev=base,head=db.head,parts=[],actions=history,review="no_candidate")
    if changed:
        result.update(db.save(base,scene,dict(op="structure_fit",reads=sorted(scene),
                      label=q.get("label","静态结构候选"),actions=actions,selected=[h["selected"] for h in history])))
        result["review"]="independent_review_required"
    return result


def run(db,renderer,q):
    rev=q.get("base",db.head) if q["op"]=="structure_fit" else q.get("rev",db.head)
    design=db.design(rev)
    config=q.get("config")
    if config is None:
        from ..file_info import stale
        from ..character_regions import group
        require(not stale(design),"参考文件已变化，请更新登记","stale")
        views=[]
        for name,item in design.get("structure",{}).items():
            spec=dict(item,name=name)
            if "registered" in item:
                ref=design["references"][item["registered"]]
                if q["op"]=="structure_fit" and ref.get("usage","fit")!="fit":
                    continue
                spec["camera"]=ref["camera"]
                spec.setdefault("only",list(group(db.scene(rev),design,ref["role"])))
                if "image" in ref and ref.get("usage")!="display":
                    spec["reference"]=dict(image=ref["image"],mode=ref.get("extract","outline"),
                                           colors=ref.get("colors"),ignore=ref.get("ignore_px",[]))
            views.append(spec)
        config={"views":views}
    if isinstance(config,str):
        config=json.loads(Path(config).read_text(encoding="utf-8-sig"))
    views=config["views"]
    require(views and len({v["name"] for v in views})==len(views),"机位名称不能重复")
    if q["op"]=="structure_audit":
        return audit(db,renderer,q,views)
    # Hold-outs are measured after choosing the candidate, never during search.
    if "out" in q:
        path=Path(q["out"])
        require(path.suffix.lower()==".png" and path.parent.is_dir() and not path.exists(),
                "请指定新的对照图 PNG 路径")
    active=[v for v in views if v.get("usage","fit")=="fit"]
    for v in active:
        ref=v.get("reference",{})
        if "source_art" in ref or ref.get("generated"):
            require("source_art" in ref,"生成线稿参与求解前需提供对应原画")
            spec=ref["source_art"]
            require(isinstance(spec,dict) and "image" in spec,"请提供原画路径和检查区域")
            # Compare the exact drawing and crop used for this view, never
            # an unrelated or stale preview supplied as a separate report.
            drawing={k:ref[k] for k in ("image","crop") if k in ref}
            check=read({**{k:w for k,w in spec.items() if k!="out"},"drawing":drawing})
            require(not check["flagged"],"原画与生成线稿有分歧，需先核实或改用原画",
                    "drawing_mismatch",view=v["name"],zones=check["flagged"])
    result=fit(db,renderer,q,config,active)
    if "out" in q or q.get("enqueue"):
        options={k:q[k] for k in ("config","out","enqueue") if k in q}
        try:
            result["audit"]=run(db,renderer,dict(op="structure_audit",rev=result["rev"],
                                                base=result["base"],**options))
        except (OSError,KeyError,TypeError,ValueError,RuntimeError) as exc:
            raise Problem("audit_failed",f"版本 {result['rev']} 的复审未完成，请用 structure_audit 重试。{exc}",
                          rev=result["rev"],base=result["base"]) from exc
    return result
