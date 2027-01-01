"""Evaluate a revision, repair eligible issues and review the final candidate."""

from . import actor_plan, auto_repair
from .build_motion import runtime_plan
from .validation import Problem


def check_model(session, q, work, parts, d):
    result = work.result
    rev, profile = result["rev"], result["profile"]
    work.stage = "check"
    review = dict(op="character_review", **q.get("review", {}))
    review["stress"] = bool(d.get("bones") or d.get("expressions"))
    if any(k.startswith("speech.") for k in d.get("poses", {})):
        review.setdefault("poses", [k for k in d["poses"] if not k.startswith("speech.")])
    if d.get("wardrobe"):
        review.setdefault("wardrobe", True)
    report = session.execute(dict(review, rev=rev))
    result["before"] = auto_repair.quality(report)
    work.mark("check")
    if q.get("repair", True) and not report["changed_files"]:
        work.stage = "repair_and_recheck"
        rev, report = auto_repair.repair(session, rev, report, review, profile, result["repairs"])
        result["rev"] = rev
        work.mark("repair_and_recheck")
    work.stage = "playback"
    result["coverage"] = report["coverage"]
    result["unavailable"] = report.get("stress", {}).get("unavailable", {})
    if report["state"] != "measured":
        work.flag("model", report["state"], failures=report["failures"], notes=len(report["review"]))
    if report["changed_files"]:
        work.flag("changed_files", "fail", files=report["changed_files"])
    if result["unavailable"]:
        work.flag("incomplete_stress", missing=result["unavailable"])
    if any(not r.get("accepted") for r in result["repairs"]):
        work.flag("candidates_retained")
    if report["coverage"]["untested_contacts"]:
        result["assembly"]["no_contact_rule"] = report["coverage"]["untested_contacts"]
    if not report["coverage"]["contacts"] and len(parts) > 1:
        work.flag("no_contact_rules")
    if d.get("bones") and report["unbound"]:
        work.flag("unbound", parts=report["unbound"])
    return review, report


def check_playback(session, q, work, d, info, review, report):
    from .review import require_project

    db = session.project
    result = work.result
    rev, profile = result["rev"], result["profile"]
    parts = db.scene(rev)
    live = runtime_plan(parts, d, profile, q, info)
    pending = False
    if live:
        try:
            require_project(db, rev)
        except Problem as ex:
            if ex.code != "static_review":
                raise
            pending = True
            work.flag("static_review", "pending", reason=str(ex))
        result["runtime"] = dict(state="pending", plan=live)
        if not pending:
            from .studio.inspection import check

            measured = check(parts, d, session.renderer, live, db.scene(0), rev)
            if q.get("repair", True) and result["state"] != "fail":
                rev, measured, report = auto_repair.repair_player(
                    session, rev, measured, live, profile, result["repairs"], review, report
                )
                if rev != result["rev"]:
                    result["rev"] = rev
                    result["coverage"] = report["coverage"]
                    pending = True
                    work.flag("changed_after_motion", "pending")
            result["runtime"].update(
                state=measured["state"],
                samples=len(measured["frames"]),
                summary=measured["summary"],
                speech=measured["speech"],
                physics=measured["physics"],
                diagnostic=pending,
            )
            result["coverage"]["runtime"] = measured["state"]
            if measured["state"] != "measured":
                work.flag("runtime", measured["state"])
        work.mark("playback")
    else:
        result["runtime"] = dict(state="not_applicable")
    return report, live, pending


def audit(session, q, work, report, pending):
    db = session.project
    result = work.result
    rev = result["rev"]
    from .modeling import state_at

    work.stage = "model_audit"
    if any(state_at(db, rev).values()):
        result["model_audit"] = session.execute(dict(op="model_audit", rev=rev))
        if not result["model_audit"]["passed"]:
            work.flag("modeling", "fail", conflicts=result["model_audit"]["failed"])
    result["after"] = auto_repair.quality(report)
    result["fingertips"] = report.get("stress", {}).get("fingertips", {})
    result["eye_probes"] = actor_plan.eye_probes(db.scene(rev), db.design(rev), session.renderer)
    result["checks"] = {
        k: report[k]
        for k in (
            "references",
            "agreement",
            "failures",
            "review",
            "changed_files",
            "uv",
            "wardrobe",
            "atlases",
            "structure",
        )
        if k in report
    }
    _hair(db, q, work, rev)
    _features(session, q, work, rev, pending)
    result["cases"] = {
        k: dict(
            contacts=r["contacts"],
            seams=r["seams"],
            face=r["face"],
            shape={
                n: v
                for n, v in r["shape"].items()
                if any(
                    v.get(f)
                    for f in (
                        "degenerate",
                        "collapsed",
                        "pinched",
                        "self_intersections",
                        "reversed_triangles",
                    )
                )
            },
        )
        for k, r in report["cases"].items()
    }


def _hair(db, q, work, rev):
    result = work.result
    # Use the final evaluated revision, including any accepted automatic repairs.
    # Guide fitting statistics and solid-surface observations have different scopes.
    from .hair import drawing

    final = db.scene(rev)
    locks = {
        k: drawing.construction(p)
        for k, p in final.items()
        if (p.origin or {}).get("kind")
        in ("hair_wall", "hair_sweep", "hair_web", "parted", "locks", "hairdeck", "hair_split")
    }
    if locks:
        result["hair"] = locks
    if any(v["kind"] == "hairdeck" for v in locks.values()):
        from .hair.native import audit

        native = audit(final)
        result["checks"]["hairdeck"] = native
        if native["failed"]:
            work.flag("hairdeck_geometry", "fail", failed=native["failed"])
        if native["review"]:
            work.flag("hairdeck_reference", parts=native["review"])
        work.mark("hairdeck")
    if "hair_review" in q:
        work.stage = "hair_review"
        spec = q["hair_review"]
        prior = db.scene(spec["base"]) if "base" in spec else None
        checked = drawing.review(final, spec["checks"], prior)
        result["checks"]["hair"] = checked
        failed = [k for k, v in checked.items() if not v["passed"]]
        if failed:
            work.flag("hair_check", "fail", failed=failed)
        work.mark("hair_review")


def _features(session, q, work, rev, pending):
    result = work.result
    if "feature_check" in q:
        work.stage = "feature_check"
        features = session.execute(dict(op="feature_check", rev=rev, **q["feature_check"]))
        result["checks"]["features"] = features
        if features["state"] != "measured":
            work.flag(
                "feature_check", features["state"], failed=features["failed"], review=features["review"]
            )
        work.mark("feature_check")
    if "face_review" in q:
        work.stage = "face_review"
        # Read the actual final revision. Never carry one-off paths into a later build.
        portrait = session.execute(dict(op="face_review", rev=rev, **q["face_review"]))
        result["checks"]["face"] = portrait
        if portrait["state"] == "partial":
            work.flag("face_review", "review", unavailable=portrait["warnings"])
        work.mark("face_review")
    if "fit_review" in q:
        work.stage = "fit_review"
        fit_spec = dict(q["fit_review"])
        if pending and fit_spec.get("clips"):
            fit_spec.setdefault("diagnostic", True)
        fit = session.execute(dict(op="fit_review", rev=rev, **fit_spec))
        result["checks"]["fit"] = fit
        if fit["state"] != "measured":
            work.flag(
                "fit_review",
                fit["state"],
                affected=[k for k, v in fit["checks"].items() if v["state"] != "measured"],
            )
        work.mark("fit_review")
