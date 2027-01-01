"""Preview, export checks and optional publication of an approved build."""

from copy import deepcopy
from pathlib import Path

from . import actor_plan
from .review import queue
from .validation import require


def preview(session, q, rev, start, needs_review):
    db = session.project
    config = dict(
        op="static_review",
        base=start,
        rev=rev,
        mode="material",
        views=["front", "three", "side", "back"],
        camera=dict(size=[384, 448]),
        columns=(["base"] if rev != start else []) + ["candidate", "clay", "lines", "raking"],
    )
    dest = q.get("preview")
    if dest is False:
        return dict(state="disabled")
    if dest is None and db.path != ":memory:":
        path = Path(db.path)
        dest = path.with_name(path.stem + f".r{rev}.png")
        i = 1
        while dest.exists():
            dest = path.with_name(path.stem + f".r{rev}.{i}.png")
            i += 1
    if dest is not None:
        config["out"] = str(dest)
    if needs_review and "out" in config and db.path != ":memory:" and q.get("authors"):
        from .review import can_renew, shows_candidate, update

        todo = queue(db)
        names = sorted(db.scene(rev))
        title = "角色整体静态复审"
        # Do not convert a fixed, artist-created review into an assembly review.
        task = next((t for t in reversed(todo["tasks"]) if t.get("assembly")), None)
        if not task:
            task = next(
                (t for t in todo["tasks"] if t["title"] == title and sorted(t["parts"]) == names), None
            )
        if not task and not todo["pending_ids"] and not todo["blocked_ids"]:
            number = update(db, dict(op="review_open", title=title, parts=names, assembly=True, rev=rev))[
                "task"
            ]
            task = dict(id=number, assembly=True, rounds=[], state="open", rev=rev)
        if task and (
            task["state"] == "open"
            or can_renew(db, task)
            or (task["rev"] != rev and (task.get("assembly") or task["state"] == "accepted"))
        ):
            config.update(task=task["id"], authors=q["authors"])
            if task.get("assembly"):
                config.update(base=rev, columns=["candidate", "clay", "lines", "raking"])
            if task["rounds"]:
                last = task["rounds"][-1]
                camera = last["cameras"][0]
                config.update(
                    views=[c["view"] for c in last["cameras"]],
                    mode=last["mode"],
                    camera=dict(size=camera["size"]),
                )
                if not task.get("assembly"):
                    config["camera"].update(center_mm=camera["center_mm"], width_mm=camera["width_mm"])
                    config["base"] = last["base"]
                if task.get("assembly") and not shows_candidate(last):
                    config["columns"] = ["candidate"]
                elif last["columns"] is None:
                    config.pop("columns")
                else:
                    config["columns"] = last["columns"]
    r = session.execute(config)
    return dict(
        state="measured",
        path=r.get("path"),
        review=r.get("review"),
        views=len(r["rows"]),
        clipped=any(x["candidate"]["isolated"]["touches_frame"] for x in r["rows"]),
    )


def delivery_plan(parts, d, q, info):
    request = deepcopy(q.get("delivery", {}))
    cams = actor_plan.cameras(parts, info["regions"])
    request.setdefault(
        "cameras", cams + [k for k, r in d.get("references", {}).items() if r.get("usage") == "holdout"]
    )
    request.setdefault("appearance", dict(cameras=[cams[1], cams[-1]]))
    if not any((p.origin or {}).get("_runtime") for p in parts.values()):
        if any(r.get("cut") for r in d.get("wardrobe", {}).values()):
            request.setdefault("wardrobe", True)
        # Preserve painted UVs and original topology. Generate missing UVs on the delivery copy.
        fresh = [
            n
            for n, p in parts.items()
            if p.art is None
            and p.corners is None
            and (p.origin or {}).get("kind") not in ("base", "snapshot", "file", "measured")
        ]
        if fresh:
            request.setdefault("atlas", dict(parts=fresh))
        paint = [
            n
            for n, p in parts.items()
            if (p.origin or {}).get("fold_shade")
            and (p.art is not None or n in (request.get("atlas") or {}).get("parts", fresh))
        ]
        if paint:
            request.setdefault("bake", dict(parts=paint))
    return {k: v for k, v in request.items() if v is not False}


def summary_delivery(result):
    verify = result["verification"]
    appearance = verify.get("appearance", {})
    return dict(
        state=result.get("state", verify["state"]),
        bytes=result["bytes"],
        parts=result["parts"],
        out=result.get("out"),
        release=result.get("release"),
        images=verify.get("images"),
        animations=list(verify.get("animations", {})),
        look=verify["look"],
        projections={k: r["state"] for k, r in verify.get("projections", {}).items()},
        appearance=dict(
            state=appearance.get("state", "not_run"),
            player=appearance.get("player"),
            readback=appearance.get("readback"),
            scope=appearance.get("scope"),
            runtime=appearance.get("runtime", "not_rendered"),
            comparisons=len(appearance.get("images", [])),
        ),
        **{k: result[k] for k in ("atlas", "bake", "budget", "wardrobe", "lod") if k in result},
    )


def check_export(session, q, work, d, info, pending):
    db = session.project
    result = work.result
    rev = result["rev"]
    db.expect(rev)
    work.stage = "export_check"
    if not pending and result["state"] != "fail":
        spec = delivery_plan(db.scene(rev), d, q, info)
        if q.get("out"):
            spec["out"] = q["out"]
        exported = session.execute(dict(op="rig_export", rev=rev, **spec))
        summary = result["delivery"] = summary_delivery(exported)
        if summary["state"] == "fail":
            work.flag("delivery", "fail")
        if summary["look"]["state"] != "measured":
            work.flag("look", summary["look"]["state"], issues=summary["look"]["issues"])
        if summary["appearance"]["state"] in ("fail", "review"):
            work.flag("appearance", summary["appearance"]["state"])
        if any(state != "measured" for state in summary["projections"].values()):
            work.flag("projection")
        if summary.get("budget", {}).get("state") == "quality_limit" or any(
            not x.get("reached", True) for x in summary.get("lod", {}).values()
        ):
            work.flag("quality_limit")
        if (
            summary["state"] != "fail"
            and isinstance(spec.get("appearance"), dict)
            and spec["appearance"].get("blender_out")
        ):
            require("out" in spec, "Blender 对照需要 out")
            check = session.execute(
                dict(op="rig_check", path=spec["out"], rev=rev, appearance=spec["appearance"])
            )
            summary["blender"] = check["verification"]["appearance"]["blender"]
            if summary["blender"]["state"] != "measured":
                work.flag("blender", "fail" if check.get("state") == "fail" else "review")
        work.mark("export_check")
    else:
        result["delivery"] = dict(state="blocked", reason="static_review" if pending else "model")


def finish(session, q, work):
    db = session.project
    result = work.result
    rev = result["rev"]
    if q.get("benchmark"):
        work.stage = "benchmark"
        result["benchmark"] = session.execute(
            dict(op="character_profile", rev=rev, **({} if q["benchmark"] is True else q["benchmark"]))
        )
        if result["benchmark"]["state"] != "repeatable":
            work.flag("repeatability")
        work.mark("benchmark")
    if q.get("vrm"):
        work.stage = "vrm"
        result["vrm"] = session.execute(dict(op="vrm_check", **q["vrm"]))
        if result["vrm"]["state"] != "measured":
            work.flag("vrm", "fail")
        work.mark("vrm")
    db.expect(rev)
    if "writeback" in q or "studio" in q:
        work.stage = "deliver"
        if result["state"] == "measured":
            if "writeback" in q:
                result["writeback"] = session.execute(dict(op="writeback", rev=rev, **q["writeback"]))
            if "studio" in q:
                result["studio"] = session.execute(
                    dict(op="studio_publish", project=db.path, rev=rev, runtime=q["out"], **q["studio"])
                )
            work.mark("deliver")
        else:
            work.flag("release_held")
