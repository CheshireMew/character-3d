"""Static and posed evidence. Intersection, occlusion and intended contact are separate."""
import numpy as np


from .file_info import stale
from .character_regions import group
from .validation import require

from .performance import pose_scene, skeleton
from .pose_metrics import surface as surface, address as address, proximity as proximity, contacts, seams, shape, face_gaps, visibility


def review(db,renderer,q):
    from .reference_metrics import evaluate
    from .uv import inspect
    rev=q.get("rev",db.head)
    parts,d=db.scene(rev),db.design(rev)
    cases={"rest":{}}
    baseline=q.get("baseline")
    if "baseline" in q:
        require(type(baseline) is int,"baseline 需要工程修订号")
        neutral,previous=db.scene(baseline),db.design(baseline)
        require(parts.keys()==neutral.keys() and all(
            p.v.shape==neutral[n].v.shape and np.array_equal(p.f,neutral[n].f)
            and np.array_equal(p.source_ids,neutral[n].source_ids) for n,p in parts.items()),
            "基准与当前部件的顶点或拓扑不一致","mapping")
    selected=q.get("poses",list(d.get("poses",{})))
    for k in selected:
        cases["pose/"+k]=d["poses"][k]
    from .stress import suite,summarize,joint_folds,locate
    if q.get("stress"):
        tests,spec=suite(parts,d)
        cases.update({"stress/"+k:v for k,v in tests.items()})
    expressions=q.get("expressions",True)
    require(type(expressions) is bool or isinstance(expressions,list),"expressions 需要布尔值或控制名列表")
    if expressions:
        for k in (d.get("expressions",{}) if expressions is True else expressions):
            require(k in d.get("expressions",{}),f"未知表情 {k}")
            cases["expression/"+k]=dict(expressions={k:1})
    report=dict(rev=rev,changed_files=stale(d),cases={},unbound=[n for n,p in parts.items() if p.skin is None],
                references=evaluate(renderer,parts,d),physics="studio_only" if d.get("drivers") else "not_applicable")
    if d.get("structure"):
        from .fitting.study import run as audit
        report["structure"]=audit(db,renderer,dict(op="structure_audit",rev=rev))
    grouped=set()
    if "atlases" in q:
        from .atlas_review import shared_atlases
        report["atlases"]=shared_atlases(parts,q["atlases"])
        grouped={n for atlas in report["atlases"].values() for n in atlas["objects"]}
    if q.get("uv",True):
        report["uv"]={n:inspect(p,d,q.get("resolution",256),q.get("padding",2))
                      for n,p in parts.items() if n not in grouped}
    failures=[]
    notes=[]
    from .fitting.agreement import diagnose
    report["agreement"]=diagnose(report["references"],d)
    notes.extend(dict(check="reference_conflict",**entry) for entry in report["agreement"]["conflicts"])
    for view in report.get("structure",{}).get("views",[]):
        if view["issues"]:
            notes.append(dict(check="structure",id=view["name"],issues=view["issues"]))
    if "clips" in q:
        from .review import require_project
        require_project(db,rev)
        from .studio.playback import review as clip_review
        report["clips"]=clip_review(parts,d,renderer,q["clips"])
        for name,clip in report["clips"].items():
            for issue in clip.get("timing",{}).get("failures",[]):
                failures.append(dict(check="timing",id=name,**issue))
            for frame in clip["frames"]:
                if frame["issues"]:
                    bad=any(r["state"]=="fail" for key in ("contacts","seams") for r in frame[key].values()) or any(
                        s["degenerate"] or s.get("self_intersections") for s in frame["shape"].values())
                    (failures if bad else notes).append(dict(check="clip",id=name,seconds=frame["seconds"]))
    for k,pose in cases.items():
        scene=pose_scene(parts,d,pose) if pose else parts
        result=report["cases"][k]=dict(contacts=contacts(scene,d,renderer),seams=seams(scene,d),shape=shape(scene,parts))
        result["face"]=face_gaps(scene)
        if q.get("stress") and pose.get("rotate"):
            # Compare joint rotation against the same expression before skinning.
            # The shape report above still measures compression against the neutral mesh.
            unposed=pose_scene(parts,d,{"expressions":pose["expressions"]}) if pose.get("expressions") else parts
            for n,p in scene.items():
                folds=joint_folds(p,unposed[n],pose,skeleton(parts))
                result["shape"][n].update(folds)
                if folds.get("reversed_triangles"):
                    notes.append(dict(case=k,check="orientation",id=n,**folds))
        if pose:
            eye_refs={n:{k:v for k,v in ref.items() if k not in ("motifs","mask","polygon","extract","landmarks")}
                      for n,ref in d.get("references",{}).items()
                      if ref.get("layer") in ("opening","iris","sclera","lashes")}
            if eye_refs:
                result["eyes"]=evaluate(renderer,scene,dict(d,references=eye_refs))
        if baseline is not None and pose:
            from .bases import deformation
            original=pose_scene(neutral,previous,pose)
            result["relative_to"]=baseline
            result["deformation"]={}
            for n,p in scene.items():
                test=deformation(neutral[n],original[n],parts[n],p)
                if test:
                    result["deformation"][n]=test
                    if not test["regression_free"]:
                        failures.append(dict(case=k,check="deformation",id=n))
                    elif test["over_limit"] or test["collapsed"]:
                        notes.append(dict(case=k,check="deformation",id=n))
            if not result["deformation"]:
                notes.append(dict(case=k,check="no_displacement"))
        views=q.get("views",["front","three","side","back","left","top"])
        result["visibility"]=visibility(scene,d,renderer,views)
        if q.get("stress"):
            locate(scene,result,renderer,views)
        for group_name in ("contacts","seams","shape","visibility","face"):
            for n,row in result[group_name].items():
                issue=dict(case=k,check=group_name,id=n)
                if row.get("state")=="fail" or row.get("degenerate") or row.get("self_intersections"):
                    failures.append(issue)
                elif row.get("state") in ("review","not_run") or row.get("collapsed") or row.get("pinched") or row.get("weight_mismatches"):
                    notes.append(issue)
    if q.get("stress"):
        report["stress"]=dict(**spec,**summarize(report["cases"]))
        for side,probe in spec["fingertips"].items():
            if probe["state"]!="pass":
                notes.append(dict(check="pinch",id=side,state=probe["state"],case="stress/hand"+side+".pinch"))
        if not spec["generated"]:
            notes.append(dict(check="stress",state="not_run"))
    if q.get("wardrobe"):
        from .wardrobe import inspect as inspect_wardrobe
        wardrobe=report["wardrobe"]=inspect_wardrobe(renderer,parts,d,q["wardrobe"])
        if wardrobe["state"]!="measured":
            notes.append(dict(check="wardrobe",state=wardrobe["state"]))
    if q.get("runtime"):
        from .review import require_project
        from .studio.inspection import check
        require_project(db,rev)
        live=report["runtime"]=check(parts,d,renderer,q["runtime"],db.scene(0),rev)
        report["physics"]=live["physics"]
        if live["state"]!="measured":
            (failures if live["state"]=="fail" else notes).append(dict(check="runtime",state=live["state"]))
    for n,row in report.get("atlases",{}).items():
        if row["state"]!="measured":
            notes.append(dict(check="atlas",id=n))
    for n,row in report.get("uv",{}).items():
        if row["state"]=="review":
            notes.append(dict(check="uv",id=n))
    for n,row in report["references"].items():
        if row["state"]!="measured" or row.get("target_error",{}).get("gained_px") or row.get("target_error",{}).get("lost_px"):
            notes.append(dict(check="references",id=n,state=row["state"]))
        for motif,measure in row.get("motifs",{}).items():
            if measure["state"]!="measured" or measure.get("iou",1)<1 or any(measure.get("delta_rgb",[])):
                notes.append(dict(check="motif",id=motif,view=n,state=measure["state"]))
    tested={n for r in d.get("contacts",{}).values() for role in ("a","b") for n in group(parts,d,r[role])}
    report["coverage"]=dict(skeleton=bool(skeleton(parts)),poses=len(selected),contacts=len(d.get("contacts",{})),
        untested_contacts=sorted(parts.keys()-tested),contact_rules=d.get("contacts",{}),
        stress=len(spec["generated"]) if q.get("stress") else "not_run",
        runtime=report.get("runtime",{}).get("state","not_run"),
        seams=len(report["cases"]["rest"]["seams"]),references=len(report["references"]),
        uv="measured" if any(parts[n].art is not None for n in (grouped|report.get("uv",{}).keys())) else
           "not_applicable" if "uv" in report else "not_run")
    report.update(state="fail" if failures else "review" if notes or report["changed_files"] else "measured",
                  failures=failures,review=notes)
    return report
