"""Cross-view evidence with immutable cameras. Holdouts never enter a solve."""
from itertools import combinations
from collections import defaultdict
import numpy as np
from ..geometry import basis


def diagnose(records,design):
    observations=defaultdict(list)
    projections=[]
    conflicts=[]
    cameras={}
    for key,r in records.items():
        if r["state"] in ("stale","display_only"):
            continue
        ref=design["references"][key]
        cam=r["camera"]
        pitch=cam["width_mm"]/cam["size"][0]
        axes=basis(cam["view"])[:2]*np.array([[1],[-1]])
        shifts=[]
        for tag,m in r["landmarks"].items():
            if m["state"]!="measured":
                continue
            a=ref["landmarks"][tag]
            delta=np.array(m["delta_mm"])
            shifts.append(delta)
            observations[a["part"],a["vertex"]].append((key,axes,delta,pitch,tag))
        item=cameras[key]=dict(usage=r["usage"],role=ref["role"],pitch_mm=pitch,findings=[])
        if len(shifts)>=3:
            shift=np.median(shifts,axis=0)
            if np.linalg.norm(shift)>pitch and np.median(np.linalg.norm(shifts-shift,axis=1))<pitch:
                item.update(common_shift_mm=shift.tolist())
                item["findings"].append("check_registration")
        if r.get("obstructed_target_px",0) and ref.get("layer")!="isolated":
            item["findings"].append("occlusion")
            item["blockers"]=r.get("blockers",{})
        for axis,l,h in ((0,"left","right"),(1,"top","bottom")):
            spans=[(a[l]["median_mm"],a[h]["median_mm"]) for a in r.get("bands",[]) if l in a and h in a]
            if not spans:
                continue
            u,v=np.median(spans,axis=0)
            diff=float(u+v)
            shift=float((v-u)*.5)
            item["xy"[axis]]=dict(extent_delta_mm=diff,center_delta_mm=shift)
            if abs(shift)>pitch and abs(diff)<pitch*1.25:
                item["findings"].append("possible_translation")
            if abs(diff)>pitch*1.5:
                item["findings"].append("excess_extent" if diff>0 else "missing_extent")
            if not r.get("obstructed_target_px") and not ref.get("ignore_px"):
                projections.append((key,ref["role"],axes[axis],diff,pitch))
    for (name,i),rows in observations.items():
        for (a,A,x,pa,ta),(b,B,y,pb,tb) in combinations(rows,2):
            if a==b:
                continue
            mat=np.vstack([A,B])
            error=np.r_[x,y]
            residual=mat@np.linalg.lstsq(mat,error,rcond=1.e-6)[0]-error
            mismatch=float(np.linalg.norm(residual)*np.sqrt(2.))
            if mismatch>pa+pb:
                conflicts.append(dict(reason="landmark",views=[a,b],part=name,vertex=int(i),
                                      labels=[ta,tb],mismatch_mm=mismatch))
    for (a,ra,x,dx,pa),(b,rb,y,dy,pb) in combinations(projections,2):
        if ra!=rb or a==b or abs(x@y)<.99999 or dx*dy>=0 or abs(dx-dy)<=2*(pa+pb):
            continue
        conflicts.append(dict(reason="extent",views=[a,b],role=ra,axis=x.tolist(),mismatch_mm=abs(dx-dy)))
    for c in conflicts:
        c["held_out"]=any(records[k]["usage"]=="holdout" for k in c["views"])
    return dict(views=cameras,conflicts=conflicts,
                holdouts=[n for n,r in records.items() if r["usage"]=="holdout"])


def compare(before,after,design):
    report=diagnose(after,design)
    regressions=[]
    for name,r in report["views"].items():
        a,b=before[name],after[name]
        def loss(x):
            out={}
            if "target_error" in x:
                e=x["target_error"]
                out["pixels"]=e["lost_px"]+e["gained_px"]
            for k,t in x["landmarks"].items():
                if t["state"]=="measured":
                    out["mark/"+k]=float(np.linalg.norm(t["delta_mm"]))
            if x.get("normal_error_deg") is not None:
                out["normal_deg"]=x["normal_error_deg"]
            return out
        u,v=loss(a),loss(b)
        r.update(before=u,after=v)
        worse=[k for k,t in u.items() if k not in v or v[k]>t+1e-6]
        if a["state"]=="measured" and b["state"]!="measured":
            worse.append("visibility")
        if worse:
            regressions.append(dict(view=name,usage=r["usage"],measures=worse))
    report.update(regressions=regressions,recommendation="retain_base" if any(
        x["usage"]=="holdout" for x in regressions) else "review" if regressions or report["conflicts"]
        else "compare" if report["holdouts"] else "missing_holdout")
    return report


def reconcile(parts,design,keys,observations):
    """Discard mutually inconsistent landmark equations instead of averaging incompatible locations."""
    report=diagnose({k:observations[k] for k in keys},design)
    return {(row["part"],row["vertex"]) for row in report["conflicts"] if row["reason"]=="landmark"}


def objective(records,design,keys,normals=False):
    total=0.
    for k in keys:
        r=records[k]
        if r["state"]!="measured":
            return float("inf")
        pitch=r["camera"]["width_mm"]/r["camera"]["size"][0]
        errors=r.get("target_error",{})
        loss=(errors.get("lost_px",0)+errors.get("gained_px",0))/max(1,np.sqrt(r["measured_px"]))
        for tag,t in r["landmarks"].items():
            if t["state"]=="measured":
                loss+=np.linalg.norm(t["delta_mm"])/pitch
        if normals and r.get("normal_error_deg") is not None:
            loss+=r["normal_error_deg"]
        total+=loss*design["references"][k].get("weight",1)
    return float(total)
