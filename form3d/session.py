"""Single command boundary for Python, one-shot jobs and persistent clients."""
from . import __version__
from .editing import distances
from .geometry import Problem, basis, fields, require
from .project import Project
from .sources import write_obj
from .view import Camera, Renderer


COMMANDS = {
    "studio_versions": "character",
    "studio_status": "character version",
    "studio_layers": "character version front back at_mm",
    "studio_publish": "character version master runtime adapter label home voice sheen project rev use",
    "studio_build": "character version master label project rev use blender quality",
    "studio_sync": "character version project rev out label use blender mode quality",
    "studio_activate": "character version",
    "studio_actions": "character version",
    "studio_takes": "character version",
    "studio_render": "character version args",
    "studio_plan": "character version args",
    "studio_check": "character version args",
    "studio_compose": "character version args",
    "studio_arrange": "character version args",
    "schema": "",
    "create": "sources rig chains",
    "anime_template": "out",
    "anime_check": "source rev only out pilot sheets bones head arms_down stand sets size center_mm width_mm pairs clip time scale offset_mm settle swings chest contacts",
    "anime_physics": "source rev out pilot bones head root chest swings clip gait name fps duration velocity gust contacts",
    "rig_export": "rev out",
    "capture": "source out parts frame anchor blender",
    "writeback": "rev out mode key tolerance_mm blender",
    "inspect": "rev only",
    "measure": "rev part against view",
    "rims": "rev part",
    "propose": "base edits label",
    "variants": "base choices camera views mode only out references",
    "hair_edit": "base edits label collection contacts threshold_mm weave",
    "hair_lines": "plan out",
    "hair_vectorize": "atlas out",
    "hair_redraw": "source out atlas",
    "hair_correspond": "source out highlights examples",
    "hair_tree": "source links atlas out examples",
    "hair_widths": "tree links out",
    "hair_boundaries": "source out references portrait",
    "hair_reconstruct": "source head references cameras out",
    "hair_flow": "base collection atlas plan out",
    "hair_fork": "base collection forks atlas plan out",
    "hair_flow_check": "base collection atlas plan",
    "hair_audit": "base rev collection threshold_mm details",
    "hair_export": "rev collection out",
    "hair_section": "base middle rev only collection center_mm width_mm size out",
    "hair_relations": "rev collection rules only details",
    "hair_groom": "base collection rules gap_mm limit_mm label preserve",
    "hair_crown": "base collection reference radius_mm normal_strength limit_mm label",
    "hair_contour": "base collection reference radius_mm normal_strength limit_mm label",
    "hair_seams": "rev collection reference radius_mm",
    "hair_volume": "rev collection reference close_mm",
    "apply": "rev if_rev",
    "restore": "rev if_rev",
    "history": "",
    "merge": "left right label",
    "diff": "base rev",
    "render": "rev only camera mode out",
    "compare": "base middle rev only camera mode out",
    "probe": "rev only camera pixel",
    "export": "rev only out",
}


class Session:
    def __init__(self, path=":memory:"):
        self.project = Project(path)
        self.renderer = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        if self.renderer is not None:
            self.renderer.close()
        self.project.close()

    def execute(self, request):
        require(isinstance(request, dict), "请求需为对象")
        op = request["op"]
        require(op in COMMANDS, "未知命令，使用 schema 查询")
        fields(request, "op " + COMMANDS[op])
        q = request
        db = self.project
        if op.startswith("studio_"):
            from .studio import api
            spec = {k: v for k, v in q.items() if k != "op"}
            if (op == "studio_sync" or (op in ("studio_publish", "studio_build") and "rev" in spec)) and "project" not in spec:
                require(db.path != ":memory:", "请指定已保存的 Form3D 工程")
                spec["project"] = db.path
            return api(op[7:], spec)
        if op == "schema":
            return dict(version=__version__, units="mm", up="+Z", front="-Y",
                        commands={k: v.split() for k, v in COMMANDS.items()},
                        sources=["loft", "profile", "wrap", "drape", "field", "processed", "mesh", "file",
                                 "snapshot", "hairlab", "strand_cards", "sculta", "pilot_pattern", "locks", "ear", "sewing"],
                        edits=dict(brush="part, vertex|point_mm, radius_mm, delta_mm, limit_mm, [core_mm, preserve]",
                                   arap="part, vertex|point_mm, radius_mm, delta_mm, limit_mm, [core_mm, preserve]",
                                   conform="part, against, gap_mm, limit_mm, [view]",
                                   reshape="part, set, limit_mm, [row or ridge]",
                                   retrace="part, edge, set, limit_mm",
                                   style="part, set"),
                        hair=dict(scopes=["all", "group", "lock", "detail"],
                                  fields="scope part group side at station delta_mm spread_mm twist_deg pin_tip neighbors_mm strength radius material limit_mm",
                                  contacts=["report", "protect", "resolve"],
                                  relations=["merge", "fit", "separate"]),
                        modes=["shaded", "flat", "normals", "clay", "studio", "anime"],
                        camera=["center_mm", "width_mm", "size", "view"])
        if op == "create":
            return db.create(q["sources"], q.get("rig"), q.get("chains"))
        if op == "anime_template":
            from .portrait import node
            from pathlib import Path
            import json
            path=Path(q["out"]).resolve()
            require(path.suffix.lower()==".json","模板需要新的 .json 文件")
            recipe=node("patterns",{"kind":"template"})
            with path.open("x",encoding="utf8") as f:
                json.dump(recipe,f,ensure_ascii=False,allow_nan=False,indent=2)
            return dict(out=str(path),tables=list(recipe["sources"][0]["tables"]))
        if op in ("anime_check","anime_physics","rig_export"):
            from . import rig
            require("source" not in q or "rev" not in q,"请选择 GLB 或当前工程版本")
            parts = None if "source" in q else db.scene(q.get("rev",db.head))
            if op == "anime_physics":
                return rig.physics(q,parts)
            if op == "rig_export":
                return dict(out=rig.output(q["out"],rig.model(parts)),parts=len(parts),
                            bound=[k for k,p in parts.items() if p.skin is not None])
            from .review import review
            if self.renderer is None:
                self.renderer = Renderer()
            return review(self.renderer,q,parts)
        if op in ("capture", "writeback"):
            from .bridge import capture, writeback
            return capture(q) if op == "capture" else writeback(db, q)
        if op == "variants":
            from .variants import variants
            if self.renderer is None:
                self.renderer = Renderer()
            return variants(db, self.renderer, q)
        if op == "history":
            return db.history()
        if op == "propose":
            return db.propose(q["base"], q["edits"], q.get("label", ""))
        if op == "hair_lines":
            from .line_groom import run
            return run(q)
        if op == "hair_reconstruct":
            from .reconstruct import run
            return run(q)
        if op in ("hair_widths", "hair_boundaries"):
            from .hair_boundaries import run
            return run(q)
        if op == "hair_tree":
            from .hair_tree import run
            return run(q)
        if op == "hair_correspond":
            from .correspondence import run
            return run(q)
        if op in ("hair_vectorize", "hair_redraw"):
            from .vector_hair import run
            return run(q)
        if op in ("hair_flow", "hair_flow_check", "hair_fork"):
            from .flow import run
            return run(db, q)
        if op == "hair_section":
            from .section import section
            return section(db.scene(q["base"]), db.scene(q["rev"]), q,
                           db.scene(q["middle"]) if "middle" in q else None)
        if op == "hair_relations":
            from .relations import inspect
            rev = q.get("rev", db.head)
            return dict(rev=rev, **inspect(db,rev,q))
        if op == "hair_groom":
            from .groom import propose
            return propose(db, q)
        if op == "hair_contour":
            from .contour import propose
            return propose(db,q)
        if op in ("hair_crown","hair_seams"):
            from . import crown
            if op == "hair_seams":
                return crown.inspect(db,q.get("rev",db.head),q)
            return crown.propose(db,q)
        if op == "hair_volume":
            from .fullness import inspect
            return inspect(db,q.get("rev",db.head),q)
        if op.startswith("hair_"):
            from . import hair
            if op == "hair_edit":
                return hair.propose(db, q)
            rev = q.get("rev", db.head)
            run = hair.inspect if op == "hair_audit" else hair.export
            return dict(rev=rev, **run(db, rev, q))
        if op == "merge":
            return db.merge(q["left"], q["right"], q.get("label", ""))
        if op == "diff":
            return db.diff(q["base"], q["rev"])
        if op in ("restore", "apply"):
            return getattr(db, op)(q["rev"], q["if_rev"])

        head = db.head
        rev = q.get("rev", head)
        parts = db.scene(rev)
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
            result = dict(part=part.name, rims=[dict(closed=chain[0] == chain[-1],
                          vertices=chain, points_mm=part.v[chain].tolist()) for chain in chains])
        elif op == "measure":
            _, _, result = distances(parts[q["part"]], parts[q["against"]], basis(q.get("view", "front"))[2])
        elif op == "export":
            result = write_obj(parts, q["out"])
        else:
            previous = middle = None
            if op == "compare":
                origin = db.scene(q["base"])
                previous = {n: origin[n] for n in parts}
                if "middle" in q:
                    require(q.get("mode") not in ("linkage","warnings"), "联动与警报需比较相邻两版")
                    interim = db.scene(q["middle"])
                    middle = {n: interim[n] for n in parts}
            framing = parts if previous is None else {**parts, **{("base", n): p for n, p in previous.items()}}
            if middle is not None:
                framing.update({("middle", n): p for n,p in middle.items()})
            camera = Camera(q.get("camera", {}), framing)
            if op == "probe":
                result = camera.probe(parts, q["pixel"])
            else:
                if self.renderer is None:
                    self.renderer = Renderer()
                mode = q.get("mode", "shaded")
                if mode == "linkage":
                    from .hair import linkage
                    parent, info = db.version(rev)
                    require(previous is not None and parent == q["base"] and info["op"] == "hair_edit",
                            "linkage 用于发束提案与其基线的 compare")
                    previous, parts, legend = linkage(previous, parts, info)
                    result = self.renderer.render(parts, camera, "studio", q["out"], previous)
                    result.update(mode=mode, **legend)
                elif mode == "warnings":
                    from .hair_check import review
                    require(previous is not None, "曲线警报需要 compare 的前后两版")
                    markers = [dict(part=k, **warning) for k, p in parts.items()
                               if p.guide is not None and p is not previous[k]
                               for warning in review(previous[k], p)["warnings"]]
                    result = self.renderer.render(parts, camera, "studio", q["out"], previous, markers)
                    result.update(mode=mode, markers=markers)
                else:
                    result = self.renderer.render(parts, camera, mode, q["out"], previous, middle=middle)
                if previous is not None:
                    result.update(left=q["base"], right=rev, right_offset_px=camera.size[0]+4)
                    if middle is not None:
                        result.update(middle=q["middle"], middle_offset_px=camera.size[0]+4,
                                      right_offset_px=2*(camera.size[0]+4))
        return dict(rev=rev, **result)

    def call(self, request):
        try:
            return dict(ok=True, **self.execute(request))
        except Problem as exc:
            error = dict(code=exc.code, message=str(exc), **exc.details)
        except KeyError as exc:
            error = dict(code="missing", message=f"缺少字段或部件 {exc}")
        except FileExistsError as exc:
            error = dict(code="exists", message=f"输出已存在 {exc.filename}")
        except (ValueError, TypeError, IndexError, AttributeError, OverflowError) as exc:
            error = dict(code="invalid", message=str(exc))
        except Exception as exc:
            error = dict(code="runtime", message=f"{type(exc).__name__}: {exc}")
        return dict(ok=False, error=error)
