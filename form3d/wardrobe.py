"""Conservative, reversible removal of occluded skin on delivery copies only."""
from dataclasses import replace
import numpy as np
from scipy.ndimage import minimum_filter
from .validation import require, fields
from .character_regions import group, subset, selections
from .camera import Camera
from .camera import project
from .performance import pose_scene
from .stress import suite


def validate(parts,d):
    for k,r in d.get("wardrobe",{}).items():
        body=group(parts,d,r["body"])
        cover=group(parts,d,r["cover"])
        require(not body.keys()&cover.keys(),"遮盖物不能同时是被裁身体")
        require(r["relation"] in ("sewn","fitted","layer","clear"),"无法识别穿衣关系")
        require(type(r.get("cut",False)) is bool,"cut 需要布尔值")
        for side in r.get("preserve",[]):
            group(parts,d,side)
        if r.get("cut"):
            require(r["relation"] in ("fitted","layer"),"仅贴身和叠穿可声明裁片")
            for n in cover:
                p=parts[n]
                style=d.get("materials",{}).get(n,{})
                require(style.get("alpha",p.origin.get("alpha","OPAQUE"))=="OPAQUE"
                        and p.origin.get("opacity",1.)==1.,"透明或镂空材料不能充当遮盖证据",part=n)


def apply(parts,removed):
    result=dict(parts)
    for n,spans in removed.items():
        p=parts[n]
        keep=np.ones(len(p.f),bool)
        for a,b in spans:
            require(0<=a<b<=len(keep),"裁剪三角面越界")
            keep[a:b]=False
        require(keep.any(),"不能裁掉整个角色部件",part=n)
        result[n]=replace(p,f=p.f[keep],corners=p.corners[keep] if p.corners is not None else None)
    return result


def ranges(ids):
    return [[int(a[0]),int(a[-1]+1)] for a in np.split(ids,np.flatnonzero(np.diff(ids)!=1)+1) if len(a)]


def keep_ids(parts,d,n,rule):
    p=parts[n]
    marked=np.zeros(len(p.v),bool)
    for key,r in d["roles"].items():
        for name,spans in selections(r):
            if n==name and (r.get("protect") or spans or key in rule.get("preserve",[])):
                marked[p.f[group(parts,d,key)[n]]]=True
    for ref in d.get("references",{}).values():
        for a in ref.get("landmarks",{}).values():
            if a["part"]==n:
                marked[a["vertex"]]=True
    for seam in d.get("seams",{}).values():
        for i,k in enumerate(("a","b")):
            if seam[k]==n:
                marked[np.asarray(seam["pairs"])[:,i]]=True
    for owner in parts.values():
        o=owner.origin
        for seam in o.get("_shared",[])+([o["_shared_next"]] if "_shared_next" in o else []):
            if n in (owner.name,seam["part"]):
                marked[np.asarray(seam["pairs"])[:,int(owner.name!=n)]]=True
    return marked


def inspect(renderer,parts,d,options=True,live=None):
    from .pose_metrics import contacts
    spec={} if options is True else options
    fields(spec,"views resolution padding poses stress")
    views=spec.get("views",[0,45,90,135,180,-135,-90,-45,
                dict(yaw_deg=0,elevation_deg=30),dict(yaw_deg=180,elevation_deg=-30)])
    require(len(views)>=3,"衣物遮盖需要多个方向的证据")
    size=spec.get("resolution",512)
    pad=spec.get("padding",2)
    require(96<=size<=2048 and 1<=pad<=16,"衣片检查分辨率或缝边无效")
    rules=d.get("wardrobe",{})
    require(rules,"需要声明角色的穿衣关系")
    poses={k:d["poses"][k] for k in spec.get("poses",list(d.get("poses",{})))}
    if spec.get("stress",True):
        poses.update({"stress/"+k:v for k,v in suite(parts,d)[0].items()})
    jobs={}
    report={}
    for k,r in rules.items():
        report[k]=dict(relation=r["relation"],body=r["body"],cover=r["cover"],frames={},parts={})
        if not r.get("cut"):
            continue
        for n,ids in group(parts,d,r["body"]).items():
            p=parts[n]
            require(not p.locked,"锁定的身体不能裁剪",part=n)
            safe=~keep_ids(parts,d,n,r)[p.f[ids]].any(1)
            jobs[k,n]=dict(ids=ids,candidate=safe,static=None)
    removed={}
    def walk(tag,scene):
        for k,r in rules.items():
            cover=subset(scene,d,r["cover"])
            mode=dict(clear="clear",fitted="fit",layer="allow",sewn="fit")[r["relation"]]
            query=dict(a=r["body"],b=r["cover"],mode=mode,gap_mm=r.get("gap_mm",3.))
            contact=contacts(scene,dict(d,contacts={k:query}),renderer)[k]
            # Distance alone can pass where a tight cover actually crosses the skin.
            # Preserve intentional sewn contact and leave visibility to the view check.
            if r["relation"]=="fitted" and contact["triangle_pairs"]:
                contact.update(state="review", reason="fitted_surface_contact")
            entry=report[k]["frames"][tag]=dict(contact=contact,exposed_static_faces=0)
            if not r.get("cut"):
                continue
            for n in group(scene,d,r["body"]):
                job=jobs[k,n]
                p=scene[n]
                ids=job["ids"]
                tri=p.v[p.f[ids]]
                normal=np.cross(tri[:,1]-tri[:,0],tri[:,2]-tri[:,0])
                samples=np.concatenate((tri,tri.mean(1)[:,None]),axis=1)
                safe=np.ones(len(ids),bool)
                tested=np.zeros_like(safe)
                for view in views:
                    cam=Camera(dict(view=view,size=[size,size]),{**cover,n:p})
                    active=(normal@cam.axes[2]>0)&safe
                    if not active.any():
                        continue
                    tested|=active
                    surf=renderer.surface(cover,cam)
                    depth=minimum_filter(np.where(surf.labels>0,surf.depth,-np.inf),2*pad+1)
                    xyz=samples[active]
                    xy=np.rint(project(cam,xyz)).astype(int)
                    x,y=np.moveaxis(xy,-1,0)
                    safe[active]=np.all((depth[y.clip(0,size-1),x.clip(0,size-1)]>
                         (xyz-cam.center)@cam.axes[2]+.05)&(x>=pad)&(y>=pad)&(x<size-pad)&(y<size-pad),axis=1)
                safe&=tested
                if tag=="rest":
                    job["static"]=safe&job["candidate"]
                lost=np.flatnonzero(job["static"]&~safe)
                entry["exposed_static_faces"]+=len(lost)
                if len(lost):
                    entry["example"]=dict(part=n,triangle=int(ids[lost[0]]))
                job["candidate"]&=safe
    walk("rest",parts)
    for name,pose in poses.items():
        walk(name,pose_scene(parts,d,pose))
    if live:
        live(lambda index,scene:walk("runtime/"+str(index),scene))
    for (k,n),job in jobs.items():
        p=parts[n]
        candidate=np.zeros(len(p.f),bool)
        candidate[job["ids"][job["candidate"]]]=True
        # One full ring of original body remains around every potential opening.
        boundary=np.zeros(len(p.v),bool)
        boundary[p.f[~candidate]]=True
        candidate &= ~boundary[p.f].any(1)
        removed.setdefault(n,np.zeros(len(p.f),bool))[:] |= candidate
        report[k]["parts"][n]=dict(static_faces=int(job["static"].sum()),safe_faces=int(candidate.sum()),
                exposed_in_motion=int((job["static"]&~job["candidate"]).sum()))
    # Check coverage in actual assembled projections. A failed mask comparison
    # cancels the trim instead of allowing even a one-pixel hole in these views.
    cuts={n:ranges(np.flatnonzero(bits)) for n,bits in removed.items() if bits.any()}
    failures=[]
    def verify(tag,scene):
        cut=apply(scene,cuts)
        for view in views:
            cam=Camera(dict(view=view,size=[size,size]),scene)
            a=renderer.surface(scene,cam)
            b=renderer.surface(cut,cam)
            missing=a.mask(cuts)&((b.labels==0)|(a.labels!=b.labels)|(abs(a.depth-b.depth)>.1))
            if missing.any():
                y,x=np.argwhere(missing)[0]
                failures.append(dict(frame=tag,view=view,pixel=[int(x),int(y)],pixels=int(missing.sum())))
    if cuts:
        verify("rest",parts)
        for name,pose in poses.items():
            verify(name,pose_scene(parts,d,pose))
        if live:
            live(lambda index,scene:verify("runtime/"+str(index),scene))
    trouble=[dict(rule=k,frame=f) for k,r in report.items() for f,v in r["frames"].items()
             if v["contact"]["state"] in ("review","fail")]
    return dict(state="retain_master" if failures else "review" if trouble else "measured",
                views=views,relations=report,contact_issues=trouble,holes=failures,removed={} if failures else cuts,
                physics="sampled" if live else "not_run",master="unchanged")
