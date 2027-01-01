"""Editable hairstyle recipes, rebuilt in memory from the native portrait."""

from copy import deepcopy
import json
import unittest

import numpy as np

from . import character, designer_api, designer_strands as hair, rig
from .designer_hair import native_sources
from .geometry import Problem
from .project import Project


class DesignerStrandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = Project(":memory:")
        cls.addClassCleanup(db.close)
        db.create(native_sources())
        cls.scene, cls.design = db.scene(0), db.design(0)
        cls.library = json.loads(json.dumps(hair.catalog(cls.scene), allow_nan=False))

    def test_all_styles_are_drawable_and_clear_both_irises(self):
        self.assertEqual({s["id"] for s in self.library["presets"]}, {
            "original", "nocturne", "softBob", "long", "princess", "twin", "pony", "crop"})
        for style in self.library["presets"]:
            with self.subTest(preset=style["id"]):
                cfg = style["config"]
                scene = hair.apply(self.scene, cfg)
                character.validate(scene, hair.design(scene, cfg, self.design))
                if style["id"] == "original":
                    self.assertTrue(all(p is scene[k] for k, p in self.scene.items()))
                    continue
                self.assertNotIn("hair.front", scene)
                self.assertNotIn("hair.back", scene)
                self.assertIn("hair.foundation", scene)
                for name in scene.keys() - self.scene.keys():
                    lock = scene[name]
                    a, b, c = lock.v[lock.f].transpose(1, 0, 2)
                    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
                    self.assertGreater(area.min(), 1.e-8, name)
                    for side in ("L", "R"):
                        x, y, z = scene["head.iris." + side].bounds.mean(0)
                        for dx in (-7, 0, 7):
                            if not lock.bounds[0, 0] <= x + dx <= lock.bounds[1, 0]:
                                continue
                            hits = lock.hits(np.array([x + dx, -250., z]), np.array([0., 1., 0.]))
                            self.assertFalse(any(hit["point_mm"][1] < y for hit in hits), name)

    def test_editable_guides_and_group_color_are_saved(self):
        db = Project(":memory:")
        self.addCleanup(db.close)
        db.create(native_sources())
        guide = deepcopy(self.library["guides"]["front"])
        guide[4][1][0] -= 8
        group = dict(id="front", guide=guide, guideRadius=45., smooth=46., faceFit=85.,
                     sheenColor="#aaccff", sheen=160., shineHeight=76., dyeStart=67.)
        row = dict(id="line", group="front", points=[r[1] for r in guide], mirror=True)
        cfg = dict(groups=[group], strands=[row])
        state, scene, _ = designer_api.apply(db, designer_api.state(db), dict(if_rev=0, recipe=dict(strands=cfg)))
        self.assertEqual(state["recipe"]["strands"], cfg)
        self.assertEqual(designer_api.state(db)["recipe"]["strands"], cfg)
        item = scene["hair.strand.line"]
        plain = hair.apply(self.scene, dict(groups=[dict(id="front")], strands=[row]))[item.name]
        np.testing.assert_allclose(plain.v[-2], item.v[-2], atol=.001)
        self.assertGreater(float(np.linalg.norm(item.v[-1] - plain.v[-1])), .2)
        self.assertFalse(np.allclose(plain.art[:, 2:], item.art[:, 2:]))
        for bad in (dict(guide=guide[1:]), dict(guideRadius=0.), dict(guideFollow=1),
                    dict(sheen=250), dict(faceFit=-1), dict(smooth=130)):
            with self.assertRaises(Problem):
                hair.apply(self.scene, dict(cfg, groups=[dict(group, **bad)]))

    def test_nocturne_layers_have_pinned_roots_and_adapt_to_the_forehead(self):
        cfg, groups, rows = hair._recipe(dict(preset="nocturne"))
        self.assertGreaterEqual(len(groups), 8)
        self.assertTrue(any(row["kind"] == "ahoge" for row in rows))
        self.assertTrue(cfg["protectEyes"])
        middle = next(row for row in rows if row["id"] == "F4")
        group = groups["bangs"]
        loose, close = [hair._path(middle, group, depth) for depth in (0., 22.)]
        np.testing.assert_array_equal(loose[0], close[0])
        self.assertGreater(close[-1, 1] - loose[-1, 1], 16.)
        np.testing.assert_array_equal(close[-1, [0, 2]], loose[-1, [0, 2]])
        # In profile, cheek locks should retreat towards the ear above the
        # cheekbone. Check both eye and nose rays in the common head frame.
        center, scale = hair._head(self.scene)
        for name, lock in hair.apply(self.scene, cfg).items():
            if not name.startswith("hair."):
                continue
            for sign in (-1., 1.):
                for y, z, x in ((-61., -30., 35.), (-82., -51., 2.)):
                    eye = center + np.array([x * sign, y, z]) * scale
                    self.assertIsNone(next(lock.hits(eye, np.array([sign, 0., 0.])), None), name)

    def test_drawn_control_points_mirror_color_and_station_limit(self):
        item = dict(id="test", group="sides", mirror=True, profile="ridge", highlight=94,
                    points=[[30, -13, 120], [77, -38, 78], [92, -46, 16], [94, -40, -79]])
        cfg = dict(strands=[item])
        initial = deepcopy(cfg)
        scene = hair.apply(self.scene, cfg)
        p, q = scene["hair.strand.test"], scene["hair.strand.test.mirror"]
        self.assertEqual(cfg, initial)
        self.assertIs(scene["hair.front"], self.scene["hair.front"])
        np.testing.assert_array_equal(p.f[:, ::-1], q.f)
        np.testing.assert_allclose(p.v * [-1, 1, 1], q.v)
        np.testing.assert_array_equal(p.art, q.art)
        self.assertGreater(float(np.ptp(p.art[:, 2])), .25)
        item.update(width=38, twist=40, curl=-80, bend=12, length=116, layer=8)
        changed = hair.apply(self.scene, cfg)
        edited = changed["hair.strand.test"]
        self.assertGreater(float(np.linalg.norm(edited.v[-1] - p.v[-1])), 5.)
        _, groups, rows = hair._recipe(cfg)
        path = hair._path(rows[0], groups["sides"])
        np.testing.assert_allclose(path[0], item["points"][0])
        d = hair.unit(np.diff(path, axis=0))
        self.assertGreaterEqual(float((d[1:] * d[:-1]).sum(1).min()), np.cos(np.deg2rad(12)))
        np.testing.assert_array_equal(hair.apply(self.scene, initial)[p.name].v, p.v)

    def test_illustrated_fork_normals_group_binding_and_patch(self):
        from .performance import pose_scene
        import igl

        group = dict(id="side", region="side", illustrated=True, dynamic=True, sharedMotion=True,
                     bones=3, relief=12, locked=True)
        a = dict(id="a", group="side", mirror=True, split=65, division=38, stagger=-20,
                 sections=[[0, 100, 85, 95, 0, 32], [66, 118, 74, 86, 5, 23], [100, 95, 76, 48, -8, 7]],
                 points=[[30, -13, 120], [77, -38, 78], [92, -46, 16], [94, -40, -79]])
        b = dict(id="b", group="side", mirror=True, points=[[40, 10, 120], [98, 4, 66], [106, -10, -79]])
        cfg = dict(groups=[group], strands=[a, b])
        scene = hair.apply(self.scene, cfg)
        design = hair.design(scene, cfg, self.design)
        character.validate(scene, design)
        p = scene["hair.strand.a"]
        self.assertTrue(igl.is_edge_manifold(p.f))
        self.assertEqual(igl.facet_components(p.f)[0], 1)
        self.assertFalse(len(igl.boundary_loop(p.f)))
        self.assertEqual(p.texture[:8].tobytes(), b"\x89PNG\r\n\x1a\n")
        self.assertTrue(np.all(p.art[:, 2:] == 1.))
        self.assertTrue(np.all((p.art[:, :2] >= 0) & (p.art[:, :2] <= 1)))
        np.testing.assert_allclose(np.linalg.norm(p.normals, axis=1), 1., atol=1.e-5)
        np.testing.assert_allclose(scene[p.name + ".mirror"].normals, p.normals * [-1., 1., 1.])
        springs = design["drivers"]["designerStrands"]["springs"]
        self.assertEqual(len(springs), 6)
        posed = pose_scene(scene, design, dict(rotate=dict(HairGroup_side_0=[0., 15., 0.])))
        for name in ("hair.strand.a", "hair.strand.b"):
            src, dst = scene[name], posed[name]
            moved = np.linalg.norm(src.v - dst.v, axis=1)
            self.assertLess(moved[src.art[:, 1] < .25].max(), 1.e-4)
            self.assertGreater(moved.max(), 5.)
            self.assertGreater(np.abs(src.shading - dst.shading).max(), .01)
            np.testing.assert_allclose(scene[name + ".mirror"].v, posed[name + ".mirror"].v)
        patch = dict(patch=dict(groups=dict(side=dict(relief=100))))
        with self.assertRaises(Problem):
            hair.resolve_groups(cfg, patch, [])
        result = hair.resolve_groups(cfg, patch, ["side"])
        q = hair.apply(self.scene, result)[p.name]
        np.testing.assert_array_equal(p.v, q.v)
        self.assertGreater(np.abs(p.normals - q.normals).max(), .05)
        self.assertTrue(result["groups"][0]["locked"])
        with self.assertRaises(Problem):
            hair.resolve_groups(cfg, dict(patch=dict(strands=dict(a=dict(split=11)))), ["side"])

    def test_edge_fit_from_registered_views(self):
        def marks(view):
            def edge(sign):
                return [[t, 160 + (20 + 9*t + sign*14*(1-t*t) if view == "front" else -94-16*t),
                         160 - (84-86*t)] for t in (0., .25, .5, .75, 1.)]

            return dict(camera=dict(view=view, size=[321, 321], width_mm=321, center_mm=[0, 0, 0]),
                        a_px=edge(-1), b_px=edge(1))

        fit = dict(views={k: marks(k) for k in ("front", "side")})
        with self.assertRaises(Problem):
            hair.surface.fit_edges(dict(views=dict(front=marks("front"))))
        result = hair.surface.fit_edges(fit)
        self.assertAlmostEqual(result["strand"]["width"], 28., places=1)
        self.assertLess(result["report"]["after"]["front"]["rms_px"], .1)
        row = dict(id="rail", group="front", **result["strand"])
        config = dict(groups=[dict(id="front", illustrated=True)], strands=[row])
        self.assertIn("hair.strand.rail", hair.apply(self.scene, config))
        for key, bad in (("sections", [[0, 80, 70, 100, 0, 12], [99, 30, 10, 20, 0, 0]]),
                         ("spans", [[0, 0, 0, 0], [100, 0, 0, 0]])):
            with self.assertRaises(Problem):
                hair.apply(self.scene, dict(config, strands=[dict(row, **{key: bad})]))

    def test_saved_dynamic_chains_glb_and_removal(self):
        db = Project(":memory:")
        self.addCleanup(db.close)
        db.create(native_sources())
        cfg = dict(preset="twin")
        request = dict(if_rev=0, recipe=dict(strands=cfg))
        state, scene, _ = designer_api.apply(db, designer_api.state(db), request)
        self.assertEqual(designer_api.state(db)["recipe"], request["recipe"])
        design = db.design(state["rev"])
        driver = design["drivers"]["designerStrands"]
        self.assertEqual(len(driver["springs"]), 32)
        self.assertEqual(len(driver["colliders"]), 2)
        bones = scene["head"].origin["_rig"]
        self.assertEqual(bones[1]["parent"], "StrandHead")
        for link in driver["springs"]:
            self.assertTrue(any(b.get("parent") == link["node"] and
                                b["name"] == link["child"] for b in bones))
        part = scene["hair.strand.P2"]
        np.testing.assert_allclose(part.skin[:, 4:].sum(1), 1.)
        self.assertTrue(np.all(part.skin[:hair.SIDES, 0] == 0))
        self.assertTrue(np.all(part.skin[:hair.SIDES, 4] == 1))
        raw = rig.model(scene, design)
        data = json.loads(raw[20:20 + int.from_bytes(raw[12:16], "little")])
        self.assertIn("Strand_P1_M_4", {n["name"] for n in data["nodes"]})
        mesh = next(m for m in data["meshes"] if m["name"] == part.name)
        self.assertTrue({"JOINTS_0", "WEIGHTS_0", "COLOR_0"} <= mesh["primitives"][0]["attributes"].keys())
        restore, original, _ = designer_api.apply(db, state, dict(if_rev=state["rev"], reset=["strands"]))
        self.assertEqual(set(original), set(self.scene))
        self.assertNotIn("_rig", original["head"].origin)
        self.assertNotIn("designerStrands", db.design(restore["rev"]).get("drivers", {}))

    def test_invalid_groups_duplicate_points_and_hidden_locks(self):
        stamp = self.library["stamps"][0]
        for bad in (dict(group="missing"), dict(width=-1), dict(profile="bad"),
                    dict(points=[[0, 0, 120], [0, 0, 120]])):
            with self.assertRaises(Problem):
                hair.apply(self.scene, dict(strands=[dict(stamp, **bad)]))
        cfg = dict(strands=[dict(stamp, visible=False)])
        self.assertEqual(set(hair.apply(self.scene, cfg)), set(self.scene))

    def test_locked_groups_are_enforced_by_session_and_allow_explicit_unlock(self):
        from .session import Session
        with Session() as session:
            session.execute(dict(op="designer_create", template="native"))
            cfg = hair.preset("softBob")
            cfg["groups"][0]["locked"] = True
            session.execute(dict(op="designer_edit", if_rev=0, recipe=dict(strands=cfg)))

            def request(changes, rev=1, **rest):
                return dict(op="designer_edit", if_rev=rev, recipe=dict(strands=changes), **rest)

            for edit in (lambda d: d["groups"][0].update(width=123),
                         lambda d: d["groups"][0].update(locked=False),
                         lambda d: d["strands"][0].update(group="sides"),
                         lambda d: d["strands"][-1].update(group="bangs"),
                         lambda d: d["strands"].pop(0),
                         lambda d: d["strands"].append(dict(d["strands"][0], id="Other")),
                         lambda d: d["strands"][0]["points"][1].__setitem__(0, 8.),
                         lambda d: d.update(protectEyes=False),
                         lambda d: d.update(groups=d["groups"][1:],
                                            strands=[s for s in d["strands"] if s["group"] != "bangs"])):
                incoming = deepcopy(cfg)
                edit(incoming)
                response = session.call(request(incoming))
                self.assertEqual(response["error"]["code"], "locked")
                self.assertEqual(session.project.head, 1)
            changed = deepcopy(cfg)
            changed["groups"][0]["width"] = 123
            response = session.call(request(changed, unlock_strand_groups=["sides"]))
            self.assertEqual(response["error"]["code"], "mapping")
            relocked = session.execute(request(changed, unlock_strand_groups=["bangs"]))
            self.assertTrue(relocked["recipe"]["strands"]["groups"][0]["locked"])
            self.assertEqual(relocked["recipe"]["strands"]["groups"][0]["width"], 123)
            self.assertFalse(session.call(request(cfg, rev=2))["ok"])
            changed["groups"][0]["locked"] = False
            session.execute(request(changed, rev=2, unlock_strand_groups=["bangs"]))
            changed["groups"][0]["width"] = 109
            self.assertEqual(session.execute(request(changed, rev=3))["rev"], 4)

    def test_reset_and_compact_preset_keep_saved_bangs(self):
        cfg = hair.preset("softBob")
        cfg["groups"][0].update(width=123, locked=True)
        before = {"recipe": {"strands": cfg}}
        expected = [s for s in cfg["strands"] if s["group"] == "bangs"]
        from .designer_recipe import resolve
        for reset, change in ((["all"], {}), (["strands"], {}), ([], {"strands": {}}),
                              ([], {"strands": {"preset": "princess"}})):
            fresh = resolve(before, {"recipe": change}, set(), set(reset))["strands"]
            self.assertEqual(next(g for g in fresh["groups"] if g["id"] == "bangs"), cfg["groups"][0])
            self.assertEqual([s for s in fresh["strands"] if s["group"] == "bangs"], expected)
            self.assertFalse(fresh["base"]["front"])

    def test_mcp_parametric_strand_without_guides(self):
        import igl
        from .designer_mcp import run_tool
        from .session import Session

        with Session() as session:
            def call(name, **q):
                return run_tool(session, "form3d_"+name, q)

            call("create", template="native")
            cut = dict(count=7, layers=3, locks={"F1":dict(bend=-13)})
            call("edit", if_rev=0, recipe=dict(strands=dict(cut=cut)))
            old = session.project.scene(1)
            change = dict(id="F0", length=100, bend=-15, split=68)
            preview = call("preview", if_rev=1, strand=change, inline=False)
            self.assertEqual(set(preview["movement"]), {"hair.strand.F0"})
            self.assertEqual(session.project.head, 1)
            call("edit", if_rev=1, strand=change)
            cfg = call("get_state", sections=["strands"])["recipe"]["strands"]
            self.assertTrue(all("points" not in r and "spans" not in r for r in cfg["strands"]))
            rows = {r["id"]:r for r in cfg["strands"]}
            self.assertEqual((rows["FL1"]["bend"],rows["FR1"]["bend"]),(13,-13))
            self.assertEqual(rows["F0"]["split"],68)
            part = session.project.scene(2)["hair.strand.F0"]
            self.assertTrue(part.origin["connected"])
            self.assertEqual(igl.facet_components(part.f)[0],1)
            self.assertNotEqual(len(part.v),len(old[part.name].v))
            report = call("check_hair", if_rev=2)["hair"]
            self.assertTrue(report["passed"],report)
            self.assertEqual(report["hiddenPairs"] + report["joinedPairs"],0)
            with self.assertRaises(Problem):
                call("edit", if_rev=2, strand=dict(id="F0", points=[[0,0,10],[0,0,0]]))
            self.assertEqual(session.project.head, 2)

    def test_sheet_haircuts_are_closed_and_share_their_scalp(self):
        import igl
        for style in self.library["sheets"]["presets"]:
            with self.subTest(style=style["id"]):
                scene = hair.apply(self.scene, style["config"])
                cap = scene["hair.strand.back"]
                self.assertNotIn("hair.strand.fringe", scene)
                self.assertGreater(len(cap.origin["sheetTracks"]), 10)
                self.assertEqual(len({r[0][0] for r in cap.origin["sheetTracks"]}), 1)
                for part in scene.values():
                    if not (part.origin or {}).get("sheetTracks"):
                        continue
                    self.assertEqual(igl.facet_components(part.f)[0], 1)
                    self.assertTrue(igl.is_edge_manifold(part.f))
                    self.assertFalse(len(igl.boundary_loop(part.f)))
                    self.assertGreater(igl.doublearea(part.v, part.f).min(), 1e-9)

    def test_sheet_mcp_multi_fork_and_revision(self):
        from .designer_mcp import run_tool
        from .session import Session
        with Session() as session:
            def call(name, **q):
                return run_tool(session, "form3d_"+name, q)
            call("create", template="native")
            call("edit", if_rev=0, recipe={"strands":{"cut":{"style":"bob","tuft":40}}})
            tips = [dict(share=4, fork=42), dict(share=2, length=77)]
            change = dict(id="sideR", tips=tips)
            preview = call("preview", if_rev=1, strand=change, inline=False)
            self.assertIn("hair.strand.sideR", preview["movement"])
            self.assertEqual(session.project.head, 1)
            call("edit", if_rev=1, strand=change)
            lock = session.project.scene(2)["hair.strand.sideR"]
            paths = lock.origin["sheetTracks"]
            self.assertEqual(len({r[-1][0] for r in paths}), 3)
            self.assertEqual(paths[0][:30], paths[1][:30])
            cfg = call("get_state", sections=["strands"])["recipe"]["strands"]
            self.assertTrue(all("points" not in r for r in cfg["strands"]))
            report = call("check_hair", if_rev=2)["hair"]
            self.assertTrue(report["passed"] and report["coverageChecked"], report)
            for bad in [dict(id="sideR",tips=[{"fork":12}]), dict(id="fringe",visible=False),
                        dict(id="sideR",points=[]), dict(id="frameL",thickness=2,width=65)]:
                with self.assertRaises(Problem):
                    call("edit", if_rev=2, strand=bad)
            self.assertEqual(session.project.head, 2)

    def test_sheet_ink_and_depth_stay_editable(self):
        from unittest.mock import patch
        from PIL import Image, ImageDraw
        from .designer_hair_trace import envelope
        cfg = hair.resolve_groups({}, {"cut":{"style":"bob"}}, [])
        source = hair.apply(self.scene, cfg)["hair.strand.sweep"]
        z = np.arange(16, 85, .25)
        expected = envelope(source.v, source.f, z)
        art = Image.new("RGB", (420, 500), "white")
        draw = ImageDraw.Draw(art)
        for edge,dx in zip(expected.T, [-1,1]):
            draw.line(list(zip(210 + (edge+dx)*4, 420 - 4*z)), fill="black", width=3)
        trace = {"image":"drawing.png","origin":[210,420],"pixelsPerMm":4,"locks":["sweep"],"search":4}
        with patch("PIL.Image.open",return_value=art):
            fitted = hair.resolve_groups(cfg, {"trace":trace}, [])
        self.assertNotIn("drawing.png",json.dumps(fitted))
        result = hair.apply(self.scene, fitted)["hair.strand.sweep"]
        report = result.origin["edgeFit"]
        self.assertLess(report["afterMm"], report["beforeMm"]*.5)
        adjusted = hair.resolve_groups(fitted, {"strand":{"id":"sweep","profile":2,"tipDepth":1}}, [])
        v = hair.apply(self.scene,adjusted)["hair.strand.sweep"].v
        np.testing.assert_allclose(result.v[:,[0,2]], v[:,[0,2]], atol=1.e-8)
        self.assertGreater(abs(result.v[:,1]-v[:,1]).max(),1.)

    def test_volume_parting_coverage_and_shapes(self):
        import igl
        from .designer_hair_guard import inspect

        cut = dict(count=5, part=8, start=86, layers=4, tuft=46, volume=25, curl=32,
                   locks={"F0":dict(bend=15,split=68),"S2":dict(profile="ridge",puff=5,twist=11)})
        cfg=hair.resolve_groups({},{"cut":cut},[])
        scene=hair.apply(self.scene,cfg)
        report=inspect(scene)
        self.assertTrue(report["passed"] and report["coverageChecked"],report)
        self.assertFalse(report["gaps"] or report["flat"])
        side=scene["hair.strand.SR2"]
        r=side.v[:-2].reshape(-1,side.origin["sides"],3)
        thickness=np.linalg.norm(r[:,6]-r[:,18],axis=1)
        self.assertGreater(thickness.max(),5.)
        self.assertLess(max(thickness[0],thickness[-1]),.1*thickness.max())
        self.assertTrue(igl.is_edge_manifold(side.f))
        self.assertFalse(len(igl.boundary_loop(side.f)))
        missing={n:p for n,p in scene.items() if not n.startswith("hair.strand.S")}
        gap=inspect(missing)
        self.assertTrue(gap["gaps"])
        self.assertFalse(gap["passed"])
        thin=hair.resolve_groups(cfg,{"strand":dict(id="SR2",thickness=1.)},[])
        with self.assertRaises(Problem) as err:
            hair.apply(self.scene,thin)
        self.assertEqual(err.exception.code,"hair_guard")
        self.assertIn("SR2",[q["id"] for q in err.exception.details["hair"]["flat"]])

    def test_mesh_guard_blocks_floating_crossed_and_wavy_locks(self):
        from .designer_hair_guard import inspect

        def strand(key, points):
            return dict(id=key, group="sides", width=15, points=points)
        cfg = dict(protectEyes=False,strands=[
            strand("fly", [[150,-100,94],[160,-115,43],[160,-120,-40]]),
            strand("first", [[-40,-130,92],[0,-130,30],[40,-130,-52]]),
            strand("second", [[40,-127,92],[0,-130,30],[-40,-135,-52]]),
            strand("wave", [[105+(-1)**i*15,-80,80-33*i] for i in range(7)]),
        ])
        report = inspect(hair.apply(self.scene,cfg))
        self.assertIn("fly",report["detached"])
        self.assertEqual(report["waves"][0]["id"],"wave")
        self.assertEqual(report["exposedPairs"],1)
        with self.assertRaises(Problem) as err:
            hair.apply(self.scene,dict(cfg,guard="strict"))
        self.assertEqual(err.exception.code,"hair_guard")
        self.assertEqual(err.exception.details["hair"],report)

    def test_mcp_lock_preview_restore_and_relock(self):
        from .designer_mcp import rpc
        from .session import Session

        with Session() as session:
            def call(name, **params):
                request = dict(jsonrpc="2.0", id=1, method="tools/call",
                               params=dict(name="form3d_" + name, arguments=params))
                return rpc(session, request)["result"]["structuredContent"]

            call("create", template="native")
            cfg = hair.preset("softBob")
            cfg["groups"][0]["locked"] = True
            self.assertEqual(call("edit", if_rev=0, recipe=dict(strands=cfg))["rev"], 1)
            cfg["groups"][0]["width"] = 123
            change = dict(if_rev=1, recipe=dict(strands=cfg))
            self.assertEqual(call("preview", inline=False, **change)["code"], "locked")
            self.assertEqual(call("edit", **change)["code"], "locked")
            self.assertEqual(call("restore", if_rev=1, rev=0)["code"], "locked")
            self.assertEqual(call("edit", unlock_strand_groups=["bangs"], **change)["rev"], 2)
            after = call("get_state", sections=["strands"])["recipe"]["strands"]
            self.assertEqual(after["groups"][0]["width"], 123)
            self.assertTrue(after["groups"][0]["locked"])


if __name__ == "__main__":
    unittest.main()
