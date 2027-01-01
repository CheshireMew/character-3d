"""Candidate generation and acceptance share the original review thresholds."""
from collections import Counter, defaultdict
from .actor_plan import limits
from .character_regions import group
from .fitting.agreement import compare
from .stress import summarize


def defects(rows):
    scores=Counter()
    for key,row in rows.items():
        for n,item in row["shape"].items():
            for prop in ("degenerate","collapsed","reversed_triangles","pinched","self_intersections"):
                if item.get(prop):
                    scores[key,n,prop]=item[prop]
        for test in ("face","contacts","seams","visibility","framing"):
            for n,item in row.get(test,{}).items():
                if item.get("state") in ("fail","review","not_run"):
                    scores[key,n,test+"/"+item["state"]]=max(1,item.get("outside",0),item.get("triangle_pairs",0))
                if item.get("weight_mismatches"):
                    scores[key,n,"weights"]=item["weight_mismatches"]
        for a in row.get("areas") or []:
            if a.get("iterations_pending"):
                scores[key,a["part"],"pending"]=a["iterations_pending"]
    return scores


def quality(report):
    events=summarize(report["cases"])
    counts=Counter(e["check"] for e in report["review"]+report["failures"])
    totals=Counter()
    for (_,_,issue),num in defects(report["cases"]).items():
        totals[issue]+=int(num)
    return dict(state=report["state"],cases=len(report["cases"]),failures=len(report["failures"]),
                notes=len(report["review"]),checks=dict(counts),counts=dict(totals),
                first=events["first"],worst=events["worst"])


def regressions(old,new,design):
    a=defects(old["cases"])
    b=defects(new["cases"])
    worse=[list(key) for key in b if b[key]>a[key]]
    for k in ("failures","review"):
        previous={(e.get("case"),e["check"],e.get("id")) for e in old[k]}
        for issue in new[k]:
            key=issue.get("case"),issue["check"],issue.get("id")
            if key not in previous:
                worse.append(list(key))
    if old["references"]:
        worse+=compare(old["references"],new["references"],design)["regressions"]
    if new["changed_files"] or new["cases"].keys()!=old["cases"].keys():
        worse.append("coverage")
    return worse,sum(b.values())<sum(a.values())


def fitting(parts,design):
    jobs=defaultdict(list)
    protected={n for k,r in design.get("roles",{}).items() if r.get("protect") for n in group(parts,design,k)}
    for key,r in design.get("references",{}).items():
        if r.get("usage","fit")!="fit" or r.get("layer","visible") not in ("isolated","visible"):
            continue
        if not ({"polygon","mask","extract","normals","landmarks"}&r.keys()):
            continue
        members=group(parts,design,r["role"])
        names={n for n in members if not parts[n].locked and n not in protected}
        layouts={parts[n].origin.get("collection") for n in names if parts[n].origin.get("kind")=="parted"}
        if len(layouts)==1 and {"polygon","mask","extract"}&r.keys():
            root=next(iter(layouts))
            if len(names)==len(members) and all(parts[n].origin.get("collection")==root for n in names):
                jobs[root].append(key)
                continue
        marked={item["part"] for item in r.get("landmarks",{}).values()}
        for n in sorted(names if len(members)==1 else names&marked):
            if parts[n].guide is None and parts[n].origin.get("kind") not in ("parted","locks"):
                jobs[n].append(key)
    for n,keys in jobs.items():
        refs=[design["references"][k] for k in keys]
        yield dict(part=n,references=keys,contour=any({"polygon","mask","extract"}&r.keys() for r in refs),
                   normals=any("normals" in r for r in refs),limit_mm=2.,radius_mm=15.)


def repairs(parts,d,report,profile):
    touched=defaultdict(set)
    for case,row in report["cases"].items():
        for n,shape in row["shape"].items():
            for key in ("degenerate","collapsed","reversed_triangles"):
                if shape.get(key):
                    touched[n].add(key)
            if shape.get("collapsed") and case.startswith(("stress/","pose/")):
                touched[n].add("posed_collapse")
    protected={n for role,r in d.get("roles",{}).items() if r.get("protect") for n in group(parts,d,role)}
    for n,issues in touched.items():
        p=parts[n]
        if p.locked or n in protected or p.origin.get("kind")!="base":
            continue
        bounds=limits(p,profile)
        spec=dict(op="stabilize",part=n,limit_mm=bounds["limit_mm"])
        if p.skin is not None and (issues & {"reversed_triangles","posed_collapse"} or
                                   ("collapsed" in issues and p.morphs is None)):
            spec.update(weight_limit=bounds["weight_limit"],pose_limit_mm=bounds["pose_limit_mm"])
        yield spec


def repair(session,rev,report,review,profile,run):
    db=session.project
    parts,d=db.scene(rev),db.design(rev)
    jobs=list(fitting(parts,d))
    def attempt(command,kind):
        nonlocal rev,report
        log=dict(type=kind,base=rev,accepted=False,command=command)
        run.append(log)
        result=session.call(dict(command,base=rev))
        if not result["ok"]:
            log["error"]=result["error"]
            return False
        candidate=log["candidate"]=result["rev"]
        if kind=="fit":
            info=result["agreement"]
            log["recommendation"]=info["recommendation"]
            if result.get("hair"):
                log["hair"]={k:result["hair"][k] for k in ("before","candidate")}
            else:
                log["objective"]=[info.get("objective_before"),info.get("objective_after")]
        else:
            log["changes"]=result["edits"]
        test=session.call(dict(review,rev=candidate))
        if not test["ok"]:
            log["error"]=test["error"]
            return False
        log["recheck"]=quality(test)
        worse,better=regressions(report,test,d)
        log["regressions"]=worse[:20]
        if kind=="fit":
            better=log["recommendation"]=="compare"
            if "hair" in log:
                h=log["hair"]
                better=better and any(h["candidate"][k]["loss"]<h["before"][k]["loss"] for k in command["references"])
            else:
                goal,value=log["objective"]
                better=better and goal is not None and value<goal-1e-6
        if worse or not better:
            log["reason"]="regression" if worse else "no_verified_gain"
            return False
        db.apply(candidate,rev)
        rev,report=candidate,test
        log["accepted"]=True
        return True
    for job in jobs:
        attempt(dict(op="fit_reference",**job),"fit")
    changes=list(repairs(db.scene(rev),d,report,profile))
    if changes:
        if not attempt(dict(op="propose",edits=changes),"shape") and len(changes)>1:
            # One locked or over-limit component should not prevent an independent repair.
            for edit in changes:
                attempt(dict(op="propose",edits=[edit]),"shape")
    return rev,report


def repair_player(session,rev,live,options,profile,log,review,report):
    """Only called after require_project. A changed candidate needs its own static review."""
    from .studio.inspection import check
    db=session.project
    parts=db.scene(rev)
    shapes={n for f in live["frames"] for n,a in f["shape"].items() if a["collapsed"] or a["degenerate"]}
    if not shapes:
        return rev,live,report
    d=db.design(rev)
    protected={n for role,r in d.get("roles",{}).items() if r.get("protect") for n in group(parts,d,role)}
    shapes-=protected
    edits=[]
    clips=[dict(name=c) if isinstance(c,str) else {k:v for k,v in c.items() if k in ("name","times")}
           for c in options["clips"]]
    for name in sorted(shapes):
        p=parts[name]
        if not p.origin.get("_runtime") or p.locked:
            continue
        if p.origin.get("_targets"):
            edits.append(dict(op="stabilize",part=name,limit_mm=limits(p,profile)["limit_mm"],clips=clips))
    base=rev
    candidate=live
    for kind in ("targets","areas"):
        if kind=="areas":
            edits=[]
            for n,indices in candidate.get("area_candidates",{}).items():
                if n not in shapes or parts[n].locked:
                    continue
                prev=parts[n].origin.get("_area",{})
                ids=sorted(set(indices)|set(prev.get("triangles",[])))
                if ids!=prev.get("triangles"):
                    edits.append(dict(op="stabilize",part=n,triangles=ids,
                                      limit_mm=prev.get("limit_mm",limits(parts[n],profile)["area_mm"])))
        if not edits:
            continue
        result=session.call(dict(op="propose",base=base,edits=edits))
        entry=dict(type=kind,base=base,parts=[e["part"] for e in edits],accepted=False)
        log.append(entry)
        if not result["ok"]:
            entry["error"]=result["error"]
            continue
        new=entry["candidate"]=result["rev"]
        # Diagnostic comparison only, never create a clearance record for the candidate.
        test=check(db.scene(new),d,session.renderer,options,db.scene(0),new)
        a,b=(defects(dict(enumerate(r["frames"]))) for r in (candidate,test))
        if (len(test["frames"])!=len(candidate["frames"]) or any(b[k]>a[k] for k in b)
                or sum(b.values())>=sum(a.values())):
            entry["reason"]="no_verified_gain"
            continue
        static=session.call(dict(review,rev=new))
        if not static["ok"]:
            entry["error"]=static["error"]
            continue
        worse,_=regressions(report,static,d)
        entry["recheck"]=quality(static)
        if worse:
            entry.update(reason="static_regression",regressions=worse[:20])
            continue
        report=static
        entry.update(accepted=True,before=sum(a.values()),after=sum(b.values()))
        base,candidate=new,test
    if base!=rev:
        for row in log:
            if row["type"] in ("targets","areas") and row["accepted"]:
                db.apply(row["candidate"],row["base"])
    return base,candidate,report
