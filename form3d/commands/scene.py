"""Inspect, measure, render and compare selected parts."""

from .registry import Command
from ..geometry import basis
from ..validation import require
from ..camera import Camera
from ..hair import split
from ..editing import distances
from ..sources import write_obj
from .. import modeling


def driven_scene(db, rev, parts, q):
    design = db.design(rev)
    if "clip" in q:
        from ..review import require_project

        require_project(db, rev)
        from ..studio.playback import runtime, tracks, sample_scene, sample_times

        require(not {"pose", "expressions"} & q.keys(), "一次查看一种驱动来源")
        with runtime(parts, design) as gl:
            channels = tracks(gl, q["clip"])
            seconds = sample_times(channels, [q.get("seconds", 0)])[0]
            parts = sample_scene(gl, parts, channels, seconds)
    else:
        require("seconds" not in q, "指定时间需要 clip")
        pose = dict(design["poses"][q["pose"]]) if "pose" in q else {}
        if "expressions" in q:
            pose["expressions"] = q["expressions"]
        parts = modeling.motion.posed(parts, design, pose, modeling.state_at(db, rev))
    return parts


def render(session, db, q, rev, parts):
    op = q["op"]
    previous = middle = None
    if op == "compare":
        origin = db.scene(q["base"])
        previous = {n: origin[n] for n in parts if n in origin} if "only" in q else origin
        if "middle" in q:
            require(q.get("mode") not in ("linkage", "warnings"), "联动与警报需比较相邻两版")
            interim = db.scene(q["middle"])
            middle = {n: interim[n] for n in parts if n in interim} if "only" in q else interim
    framing = parts if previous is None else {**parts, **{("base", n): p for n, p in previous.items()}}
    if middle is not None:
        framing.update({("middle", n): p for n, p in middle.items()})
    camera = Camera(q.get("camera", {}), framing)
    if op == "probe":
        result = camera.probe(parts, q["pixel"])
        split.trace(parts, result["layers"])
        from ..character_regions import identify

        design = db.design(rev)
        for hit in result["layers"]:
            hit["roles"] = identify(design, hit["part"], hit["triangle"])
    else:
        renderer = session.get_renderer()
        mode = q.get("mode", "shaded")
        if mode in ("material", "anime", "anime_no_iris"):
            from ..character_materials import painted

            parts = painted(parts, db.design(rev))
            if previous is not None:
                previous = painted(previous, db.design(q["base"]))
            if middle is not None:
                middle = painted(middle, db.design(q["middle"]))
        if mode == "linkage":
            from ..hair.scene import linkage

            parent, info = db.version(rev)
            require(
                previous is not None and parent == q["base"] and info["op"] == "hair_edit",
                "linkage 用于发束提案与其基线的 compare",
            )
            previous, parts, legend = linkage(previous, parts, info)
            result = renderer.render(parts, camera, "studio", q["out"], previous)
            result.update(mode=mode, **legend)
        elif mode == "warnings":
            from ..hair_check import review

            require(previous is not None, "曲线警报需要 compare 的前后两版")
            markers = [
                dict(part=k, **warning)
                for k, p in parts.items()
                if p.guide is not None
                and k in previous
                and p is not previous[k]
                and previous[k].guide is not None
                and previous[k].guide.shape == p.guide.shape
                for warning in review(previous[k], p)["warnings"]
            ]
            result = renderer.render(parts, camera, "studio", q["out"], previous, markers)
            result.update(mode=mode, markers=markers)
        else:
            result = renderer.render(parts, camera, mode, q["out"], previous, middle=middle)
        if previous is not None:
            result.update(left=q["base"], right=rev, right_offset_px=camera.size[0] + 4)
            if middle is not None:
                result.update(
                    middle=q["middle"],
                    middle_offset_px=camera.size[0] + 4,
                    right_offset_px=2 * (camera.size[0] + 4),
                )
    return result


def scene(session, q):
    db = session.project
    op = q["op"]
    head = db.head
    rev = q.get("rev", head)
    parts = db.scene(rev)
    if op == "render" and {"pose", "expressions", "clip", "seconds"} & q.keys():
        parts = driven_scene(db, rev, parts, q)
    if "only" in q:
        names = q["only"]
        require(isinstance(names, list) and names, "only 需要非空部件 ID 数组")
        parts = {n: parts[n] for n in names}
    if op == "inspect":
        result = dict(head=head, parts=[p.summary() for p in parts.values()])
    elif op == "rims":
        part = parts[q["part"]]
        chains = part.origin.get("_rims")
        require(chains, "此部件没有已记录的裁切边")
        result = dict(
            part=part.name,
            rims=[
                dict(closed=chain[0] == chain[-1], vertices=chain, points_mm=part.v[chain].tolist())
                for chain in chains
            ],
        )
    elif op == "measure":
        _, _, result = distances(parts[q["part"]], parts[q["against"]], basis(q.get("view", "front"))[2])
    elif op == "export":
        result = write_obj(parts, q["out"])
    else:
        result = render(session, db, q, rev, parts)
    return dict(rev=rev, **result)


COMMANDS = {
    "render": Command("rev only camera mode out pose expressions clip seconds", scene),
    "compare": Command("base middle rev only camera mode out", scene),
    "probe": Command("rev only camera pixel", scene),
    "inspect": Command("rev only", scene),
    "measure": Command("rev part against view", scene),
    "export": Command("rev only out", scene),
    "rims": Command("rev part", scene),
}
