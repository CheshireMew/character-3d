"""Shared modelling stages for build, revisions, Designer and MCP."""

from copy import deepcopy

from ..validation import Problem, fields, require
from ..model_state import SECTIONS, state_at
from ..part_changes import changed_channels
from ..topology import same_topology
from . import (
    assembly,
    cloth,
    constraints,
    crossings,
    deform,
    fusion,
    groom,
    hair_fit,
    motion,
    portrait,
    runtime,
    surface,
    traces,
    topology,
)

OPS = {
    "model_edit": "if_rev steps preview activate label editable protect image",
    "model_state": "rev section id",
    "model_audit": "rev against",
    "model_schema": "",
    "model_view": "rev views mode size focus isolate pose expression clip seconds out",
}
STEPS = {
    "bind": "parts|groom rule",
    "playback": "[ground contacts]",
    "design": "patch",
    "edit": "edits",
    "ik": motion.IK,
    "corrective": motion.CORRECT,
    "animate": motion.BAKE,
    "head": portrait.HEAD,
    "face": portrait.FACE,
    "fuse": fusion.OPTIONS,
    "groom": groom.OPTIONS,
    "hair_fit": hair_fit.OPTIONS,
    "panels": "id axes_rev|document [sections center_mm scale supports color]",
    "bundle": "id paths_mm|file distance_mm [samples across]",
    "shade": surface.OPTIONS,
    "diagnose": surface.DIAG,
    "pattern": cloth.PATTERN,
    "drape": cloth.DRAPE,
    "guard": "id part [vertices channels view max_mm max_turn_deg max_stretch baseline against min_gap_mm max_gap_mm side]",
    "remember": "id part channels status [rev note]",
    "inherit": "id [remap max_distance_mm]",
    "release": "section id",
    "deform": deform.OPTIONS,
    "trace": "id part vertices|pick views",
    "crossings": crossings.OPTIONS,
    "fit_trace": "traces tolerance_mm allow_conflicts strength " + deform.OPTIONS,
    "detach": "part",
    "remesh": "part [faces edge_mm | flip_edges | target_faces | vertices_mm triangles] max_distance_mm",
    "cage": "part target_faces [handles pins preserve_view iterations max_distance_mm limit_mm]",
    "regions": "part [regions | labels]",
    "separate": "part [regions | labels] select [mode fair_steps]",
    "attach": "id part parent mode [vertices parent_vertices gap_mm strength max_distance_mm limit_mm]",
}


def schema():
    from ..shape_field import SCHEMA as profile_schema
    from ..rail_surface import SCHEMA as rebuild_schema
    from ..refine_field import SCHEMA as refine_schema
    from ..model_canvas import SCHEMA as canvas_schema
    return dict(
        operations=OPS,
        steps=STEPS,
        profile_sculpt=profile_schema,
        model_rebuild=rebuild_schema,
        model_refine=refine_schema,
        model_canvas=canvas_schema,
        hair_fit=hair_fit.SCHEMA,
        crossings=dict(
            source="build sources: [{kind: hair_reconstruction, path: directory}], step source: same directory",
            cameras="{id: [yaw_deg or view, cx_px, cy_px, pixels_per_mm]}",
            marks="[{view, over: front part, under: back part, at: [x_px,y_px]}]",
            checks="passes=0 measure only. Fit preserves matched pairs and visible marks. beyond_limit gives minimum per-part projected travel from input.",
        ),
        sections=list(SECTIONS),
        examples=[
            [
                dict(
                    kind="deform",
                    part="panel",
                    handles=[dict(vertex=4, delta_mm=[0, 1, 0])],
                    preserve_view="front",
                    radius_mm=16,
                )
            ],
            [
                dict(
                    kind="pattern",
                    part="panel",
                    width_mm=80,
                    height_mm=60,
                    cols=8,
                    rows=6,
                ),
                dict(
                    kind="drape",
                    id="cape",
                    panels=[dict(part="panel", pins="top", stretch=0.96, bend=0.18)],
                ),
            ],
            [
                dict(
                    kind="groom",
                    id="cut",
                    stage="branch",
                    parting_mm=[[-18, 0, 110], [18, 0, 110]],
                    groups=[
                        dict(
                            id="outer",
                            count=3,
                            flow_mm=[[0, -12, -36], [3, -15, -94]],
                            forks=[dict(at=0.56, side=-1)],
                            width_mm=11,
                        )
                    ],
                )
            ],
            [
                dict(
                    kind="groom",
                    id="cut",
                    stage="finish",
                    patches=dict(outer=dict(fines=3)),
                    lock=["outer"],
                )
            ],
            [
                dict(
                    kind="remember",
                    id="finish",
                    part="panel",
                    status="accepted",
                    channels=["material"],
                )
            ],
            [dict(kind="animate", id="draped", source="walk", cloth=["cape"], fps=24)],
        ],
        groom=dict(
            stages=groom.STAGES,
            group=groom.GROUP,
            reconstruct="group.reconstruct: {fit: hair_fit id, part: source part} or {cameras, center_mm, curves}. Optional smoothing. Returns projected_px after placement.",
            fork="at side [end share spread depth]",
            layout="count length_mm fringe_mm lift_mm thickness_mm fullness part_offset color fines sweep_deg curl_mm split_rate layers(1-4) layer_gap_mm",
            section="asymmetry edge_power curvature_mm ridges[{u,width,gain,span?}]",
            coordinates="roots_mm / tips_mm / paths_mm absolute; flow_mm relative to each root",
            layer="lower layers support higher layers; negative angles reverse twist",
        ),
        portrait=dict(
            regions=list(portrait.ZONES),
            features="region -> forward_mm | {forward_mm,width_mm,lift_mm,side}",
            sections="[{z_mm,rays:[[angle_deg,radius_mm],...]}] 0 front, +90 right",
            anatomy="center_mm height_mm width_mm depth_mm jaw chin_mm nose_mm lip_mm sockets_mm neck_mm eyes mouth color",
        ),
        cloth=dict(
            panel=cloth.PANEL,
            pins="indices | edge | {axis, min_mm?, max_mm?}",
            prevent_new="[[panel, other], ...] compare final triangle pairs to input and correct new crossings",
            imported="weld_mm joins split render vertices for simulation. couple_mm shares displacement between layers. preserve_view constrains all iterations.",
            seam="a b reverse gap_mm strength",
            edge="[part, top|bottom|left|right|indices|{edge,span}]",
            fold="axis(x|y) at_mm angle_deg",
            origin="top centre or axis centre when wrapped",
            units="mm, second, g/m²",
            support="parts with outward winding, solved in list order",
        ),
        topology=dict(
            regions="threshold min_area_ratio weld flip (analysis only)",
            mode="solid (default) closes cuts | surface keeps original faces, retains region 0 and adds no walls",
            select="all or nonzero region IDs",
            pairs="[[donor vertex or xyz,target vertex or xyz],...]",
            bind="bone name | {bones,from?,faces?,max_mm?,power?,axis?,side?,ends?}",
        ),
        shade=dict(
            reference="image crop[left,top,right,bottom]",
            flow="color shadow highlight width band contrast",
            zone="vertices|trace normal|center_mm|smooth blend shadow tint outline_mm",
            material="base normal orm emissive alpha metallic roughness color finish outline pattern",
        ),
        motion=dict(
            joints="bone -> [minXYZ,maxXYZ] in degrees",
            targets="bone start end offset_mm to_mm height_mm weight support",
            hair="id groups supports gravity_mm_s2 drag stiffness twist_deg swing_deg follow iterations",
            contacts="layers solver(exact|realtime) backend(auto|cpu|gpu) gapMM limitMM passes refinePasses self exclude stitches watch",
            ground="root clips feet fps floorMM bandMM",
        ),
        image=dict(
            modes="material clay geometry illumination contour normals flat checker studio wireframe",
            views="front three side left top back crown",
            focus="body|head",
            size="128..2048 per view",
        ),
        channels=list(constraints.CHANNELS),
        status=["accepted", "trial", "rejected"],
        handles="vertex|vertices|at_mm delta_mm|to_mm",
        features="vertices weight smooth max_turn_deg",
        views="camera|registered image crop points_px snap_px role usage weight priority delta_px span",
        roles="outline seam groove auto area direction shade decoration occlusion",
        pick="camera points_px mode(line|area) [snap_px nearest visible vertex for line, up to 48 px]",
        attachments="fixed fit sew slide suspend embed spring",
        units="mm",
        versioning="if_rev → preview | candidate | activate",
    )


class Context:
    def __init__(self, db, base):
        self.db, self.base = db, base
        self.scene = dict(db.scene(base))
        self.design = deepcopy(db.design(base))
        self.state = state_at(db, base)
        self.reads = set()
        self.rebound = []

    def part(self, name):
        require(name in self.scene, "未找到部件", "mapping", part=name)
        self.reads.add(name)
        return self.scene[name]

    def step(self, row):
        require(isinstance(row, dict) and row.get("kind") in STEPS, "未知建模步骤")
        kind = row["kind"]
        if kind == "bind":
            return runtime.bind(self, row)
        if kind in ("playback", "design"):
            from ..character import prepare

            fields(row, "kind ground contacts" if kind == "playback" else "kind patch")
            if kind == "playback":
                profile = dict(self.design.get("playback", {}).get("default", {}))
                profile.update({k: v for k, v in row.items() if k != "kind"})
                patch = dict(playback=dict(default=profile))
            else:
                patch = row["patch"]
            self.design = prepare(self.scene, patch, self.design)
            return dict(sections=list(patch))
        if kind == "edit":
            fields(row, "kind edits")
            from ..editing import edit_scene, dependencies

            self.reads.update(dependencies(self.scene, row["edits"]))
            self.scene, results = edit_scene(self.scene, row["edits"], self.design)
            return results
        if kind in ("ik", "corrective", "animate"):
            return getattr(motion, kind)(self, row)
        if kind == "head":
            return portrait.generate(self, row)
        if kind == "face":
            return portrait.sculpt(self, row)
        if kind == "fuse":
            return fusion.fit(self, row)
        if kind == "groom":
            return groom.groom(self, row)
        if kind == "hair_fit":
            return hair_fit.apply(self, row)
        if kind == "panels":
            return groom.panels(self, row)
        if kind == "bundle":
            return groom.infer(self, row)
        if kind in ("shade", "diagnose"):
            return getattr(surface, kind)(self, row)
        if kind in ("pattern", "drape"):
            return getattr(cloth, kind)(self, row)
        if kind in ("guard", "remember", "release", "inherit"):
            return constraints.configure(self, row)
        if kind == "deform":
            return deform.edit(self, row)
        if kind == "attach":
            return assembly.register(self, row)
        if kind == "trace":
            return traces.register(self, row)
        if kind == "crossings":
            return crossings.apply(self, row)
        if kind == "fit_trace":
            return traces.fit(self, row)
        if kind in ("detach", "remesh", "cage", "regions", "separate"):
            return getattr(topology, kind)(self, row)
        raise Problem("invalid", "未知建模步骤")


def audit(db, rev, scene, design, state, strict=False):
    report = constraints.evaluate(db, scene, design, state, strict=strict)
    report["traces"] = {}
    for key, t in state.get("traces", {}).items():
        try:
            report["traces"][key] = traces.measure(scene, t)
        except (Problem, KeyError, IndexError):
            report["traces"][key] = dict(stale=True, part=t["part"])
            report["failed"].append("traces/" + key)
            report["passed"] = False
    report["links"] = {
        k: dict(
            part=row["part"],
            parent=row["parent"],
            mode=row["mode"],
            vertices=len(row["vertices"]),
        )
        for k, row in state.get("links", {}).items()
    }
    for key, recipe in state["recipes"].items():
        if recipe.get("kind") == "hair_fit":
            try:
                report.setdefault("hair_fit", {})[key] = hair_fit.audit(scene, recipe)
            except (Problem, KeyError, IndexError, ValueError):
                report.setdefault("hair_fit", {})[key] = dict(stale=True)
                report["failed"].append("recipes/" + key)
                report["passed"] = False
    return report


def prepare_revision(db, base, scene, info):
    """Only explicit modelling steps can release a contract. Undo cannot bypass it."""
    _, prior = db.version(base)
    if "modeling" in prior:
        parent = base
    else:
        parent = prior.get("modeling_from")
    if "modeling" not in info and parent is None:
        return scene
    previous = state_at(db, base)
    state = info.get("modeling", previous)
    if "modeling" not in info and parent is not None:
        info["modeling_from"] = parent
    original = db.scene(base)
    design = info.get("design", db.design(base))
    if info["op"] not in ("restore", "merge", "model_edit"):
        rest = original
        if scene is not original:
            if info["op"] == "designer":
                from ..designer_revision import rest_scene
                rest = rest_scene(db, info["designer"])
            scene = assembly.propagate(rest, scene, state["links"], previous["links"])
            scene = cloth.refit(rest, scene, state)
    if info["op"] == "merge":
        try:
            assembly.order(state["links"])
        except ValueError as exc:
            raise Problem("conflict", str(exc)) from exc
    for recipe, old in previous["recipes"].items():
        if old.get("kind") != "groom" or "owners" not in old:
            continue
        held = set(old["locked"])
        if info["op"] == "model_edit":
            held.intersection_update(state["recipes"].get(recipe, {}).get("locked", []))
        for name, group in old["owners"].items():
            if group in held:
                diff = changed_channels(
                    original.get(name), scene.get(name), db.design(base), design, name
                )
                require(
                    not diff,
                    "发组已锁定",
                    "locked",
                    group=group,
                    part=name,
                    channels=diff,
                )
        if held:
            require(
                held <= set(state["recipes"].get(recipe, {}).get("locked", [])),
                "请先解锁发组再恢复旧版本",
                "locked",
                groups=sorted(held),
            )
    for key, row in state["traces"].items():
        name = row["part"]
        require(name in scene, "已登记特征的部件缺失", "mapping", trace=key)
        if (
            info["op"] != "restore"
            and key in previous["traces"]
            and row == previous["traces"][key]
        ):
            require(
                name in original and same_topology(original[name], scene[name]),
                "网格已变化，需要重建标记",
                "mapping",
                trace=key,
            )
        constraints.ids(row, len(scene[name].v))
    constraints.evaluate(db, scene, design, state)
    return scene


def edit(db, q, session=None, *, preview_packet=None):
    base = q["if_rev"]
    db.expect(base)
    require(isinstance(q["steps"], list) and q["steps"], "steps 需为非空数组")
    for k in ("activate", "preview"):
        require(type(q.get(k, False)) is bool, "preview 和 activate 需为布尔值")
    require(not (q.get("activate") and q.get("preview")), "预览不能启用")
    ctx = Context(db, base)
    results = []
    for index, row in enumerate(deepcopy(q["steps"])):
        try:
            prior = dict(ctx.scene)
            links = dict(ctx.state["links"])
            details = ctx.step(row)
            from ..relief import record_modeling

            surface = record_modeling(ctx, prior, row["kind"])
            if surface:
                if not isinstance(details, dict):
                    details = dict(edits=details)
                details["surface_layers"] = surface
                if row["kind"] == "fit_trace":
                    details["after"] = {
                        k: traces.measure(ctx.scene, ctx.state["traces"][k])
                        for k in row["traces"]
                    }
            ctx.scene = assembly.propagate(prior, ctx.scene, ctx.state["links"], links)
            ctx.scene = cloth.refit(
                prior,
                ctx.scene,
                ctx.state,
                row.get("id") if row["kind"] == "drape" else None,
            )
            if row["kind"] == "hair_fit":
                hair_fit.measure(
                    prior,
                    ctx.scene,
                    ctx.state["recipes"]["hair_fit." + row["id"]],
                    details,
                    row,
                )
            results.append(dict(kind=row["kind"], result=details))
        except Problem as exc:
            exc.details.update(step=index)
            raise
        except (
            KeyError,
            ValueError,
            IndexError,
            TypeError,
            AttributeError,
            OverflowError,
        ) as exc:
            raise Problem("invalid", f"建模参数无效 {exc}", step=index) from exc
    for rule in ctx.state["links"].values():
        if rule["part"] in ctx.reads:
            ctx.reads.add(rule["parent"])
    info = dict(
        op="model_edit",
        reads=sorted(ctx.reads),
        label=q.get("label", ""),
        steps=q["steps"],
        rebound=ctx.rebound,
    )
    if ctx.state != state_at(db, base):
        info["modeling"] = ctx.state
    if ctx.design != db.design(base):
        info["design"] = ctx.design
    original = db.scene(base)
    before = db.design(base)
    revision = db.prepare_revision(base, ctx.scene, info)
    scene = revision.scene
    changes = {
        k: delta
        for k in sorted(original.keys() | scene.keys())
        if (
            delta := changed_channels(
                original.get(k), scene.get(k), before, ctx.design, k
            )
        )
    }
    result = dict(
        base=base,
        head=db.head,
        results=results,
        changes=changes,
        audit=audit(db, base, scene, ctx.design, ctx.state),
    )
    if "image" in q:
        from ..designer_preview import review

        require(session is not None, "生成图片需要 Session")
        fields(q["image"], "out views mode size focus isolate expression pose")
        options = dict(q["image"], inline="out" not in q["image"])
        source = scene
        if "pose" in options or "expression" in options:
            require(
                not ("pose" in options and "expression" in options),
                "一次只能预览一种姿势",
            )
            pose = (
                options.pop("pose")
                if "pose" in options
                else dict(expressions={options.pop("expression"): 1})
            )
            if isinstance(pose, str):
                pose = ctx.design["poses"][pose]
            source = motion.posed(scene, ctx.design, pose, ctx.state)
        result["image"] = review(session.get_renderer(), source, ctx.design, options)
    if q.get("preview"):
        if preview_packet:
            result["packet"] = preview_packet(scene, ctx.design)
        return dict(result, preview=True)
    if not changes and "design" not in info and "modeling" not in info:
        return dict(result, rev=base, unchanged=True)
    result.update(revision.commit(activate=q.get("activate", False)))
    for section in ("guards", "choices"):
        for key, row in ctx.state[section].items():
            if row["rev"] == "result":
                result["audit"]["checks"][section + "/" + key]["rev"] = result["rev"]
    return result


def view(session, q):
    from ..designer_preview import review

    db = session.project
    rev = q.get("rev", db.head)
    design = db.design(rev)
    scene = db.scene(rev)
    require(
        sum(k in q for k in ("pose", "clip", "expression")) <= 1, "请只指定一种姿态来源"
    )
    if "clip" in q:
        from ..review import require_project
        from ..studio.playback import (
            runtime as playback,
            tracks,
            sample_scene,
            sample_times,
        )

        require_project(db, rev)
        with playback(scene, design) as gl:
            channels = tracks(gl, q["clip"])
            t = sample_times(channels, [q.get("seconds", 0)])[0]
            scene = sample_scene(gl, scene, channels, t)
    else:
        require("seconds" not in q, "时间需要配合动作名称")
        if "pose" in q or "expression" in q:
            pose = q["pose"] if "pose" in q else dict(expressions={q["expression"]: 1})
            if isinstance(pose, str):
                pose = design["poses"][pose]
            scene = motion.posed(scene, design, pose, state_at(db, rev))
    options = {
        k: v
        for k, v in q.items()
        if k not in ("op", "rev", "pose", "expression", "clip", "seconds")
    }
    img = review(
        session.get_renderer(), scene, design, dict(options, inline="out" not in options)
    )
    return dict(rev=rev, head=db.head, image=img)


def run(session, q):
    db = session.project
    if q["op"] == "model_schema":
        return schema()
    if q["op"] == "model_edit":
        return edit(db, q, session)
    if q["op"] == "model_view":
        return view(session, q)
    rev = q.get("rev", db.head)
    state = state_at(db, rev)
    if q["op"] == "model_state":
        if "section" in q:
            state = state[q["section"]]
            if "id" in q:
                state = state[q["id"]]
        else:
            require("id" not in q, "请指定 section")
        return dict(head=db.head, rev=rev, modeling=state)
    source = q.get("against", rev)
    return dict(
        head=db.head,
        rev=rev,
        against=source,
        **audit(db, rev, db.scene(rev), db.design(rev), state_at(db, source)),
    )
