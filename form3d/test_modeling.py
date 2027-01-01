"""Model, preview, resume and export generic in-memory assemblies."""

from unittest import TestCase
import numpy as np
from .session import Session
from .geometry import Problem
from .test_engine import sheet
from .designer_mcp import rpc
from .modeling import schema
from .modeling.motion import posed
from .modeling import state_at


class ModelingTests(TestCase):
    def setUp(self):
        self.s = Session()
        self.addCleanup(self.s.__exit__, None, None, None)
        self.db = self.s.project

    def edit(self, *steps, **kwargs):
        return self.s.execute(
            dict(
                op="model_edit",
                if_rev=self.db.head,
                steps=list(steps),
                **{"activate": True, **kwargs},
            )
        )

    def test_guard_all_routes_candidates_and_choice(self):
        self.db.create([sheet("a", 0, 0, 10), sheet("b", 20, 0, 5)])
        guard = dict(kind="guard", id="silhouette", part="a", view="front")
        shift = dict(
            kind="deform",
            part="a",
            handles=[dict(vertex=1, delta_mm=[0, 1, 0])],
            pins=[0, 2, 3],
            preserve_view="front",
            scales=[dict(passes=3, gain=0.9)],
        )
        old = self.db.history()
        self.edit(guard, shift, preview=True, activate=False)
        self.assertEqual(self.db.history(), old)
        r = self.edit(
            guard,
            shift,
            dict(
                kind="remember",
                id="paint",
                part="a",
                status="accepted",
                channels=["material"],
            ),
            activate=False,
        )
        self.assertEqual(self.db.head, 0)
        self.db.apply(r["rev"], 0)
        self.db.cache.clear()
        self.assertEqual(self.db.scene(1)["a"].v[1, 1], 1)
        with self.assertRaises(Problem):
            self.s.execute(
                dict(
                    op="translate", base=1, parts=["a"], delta_mm=[2, 0, 0], limit_mm=3
                )
            )
        with self.assertRaises(Problem) as ex:
            self.edit(dict(kind="shade", part="a", color="#c6c6c6"))
        self.assertIn("choices/paint", ex.exception.details["conflicts"])
        self.assertEqual(self.db.head, 1)
        self.db.restore(0, 1)
        saved = state_at(self.db, self.db.head)
        self.assertIn("silhouette", saved["guards"])
        self.assertIn("paint", saved["choices"])

    def test_surface_split_keeps_unassigned_and_uv_seam(self):
        src = sheet("a", 0, 0, 10)
        src["vertices"].extend([src["vertices"][2], src["vertices"][0]])
        src["triangles"][1] = [4, 3, 5]
        uv = [[0, 0], [1, 0], [1, 1], [0, 1], [0.75, 1], [0.25, 0]]
        src["paint"] = dict(uv=uv)
        self.db.create([src])
        step = dict(kind="separate", part="a", labels=[0, 1], select="all")
        with self.assertRaises(Problem):
            self.edit(step)
        out = self.edit(
            dict(kind="regions", part="a", regions=dict(weld=True)),
            dict(step, mode="surface"),
        )
        self.assertEqual(len(out["results"][0]["result"]["groups"]), 1)
        scene = self.db.scene(self.db.head)
        for name, face in zip(("a", "a.split.1"), src["triangles"]):
            self.assertEqual(len(scene[name].f), 1)
            np.testing.assert_array_equal(scene[name].corners[0], np.asarray(uv)[face])

    def test_projection_and_topology_transfer(self):
        src = sheet("a", 0, 0, 10)
        src.update(bind="Root", paint=dict(uv=[[0, 0], [1, 0], [1, 1], [0, 1]]))
        self.db.create(
            [src],
            rig=[dict(name="Root", head_mm=[0, 0, 0])],
            design=dict(
                targets={"raise": dict(part="a", deltas={"1": [0, 0, 1]})},
                expressions={"smile": dict(bind={"raise": 1})},
            ),
        )

        def view(name, dx):
            return dict(
                camera=dict(
                    view=name, size=[100, 100], width_mm=100, center_mm=[0, 0, 0]
                ),
                role="direction",
                delta_px=[dx, 0],
            )

        trace = dict(
            kind="trace",
            id="line",
            part="a",
            vertices=[0, 1],
            views=dict(front=view("front", 0), side=view("side", 1)),
        )
        fit = dict(
            kind="fit_trace",
            part="a",
            traces=["line"],
            pins=[2, 3],
            preserve_view="front",
        )
        r = self.edit(trace, fit)
        self.assertLess(r["audit"]["traces"]["line"]["side"]["peak_px"], 1.0e-5)
        self.edit(dict(kind="remesh", part="a", faces=[0], max_distance_mm=0.1))
        self.db.cache.clear()
        p = self.db.scene(2)["a"]
        self.assertEqual(len(p.v), 7)
        self.assertTrue(p.has_uv)
        np.testing.assert_allclose(p.skin[:, 4:].sum(1), 1)
        self.assertGreater(len(self.db.design(2)["targets"]["raise"]["deltas"]), 1)
        self.assertEqual(state_at(self.db, 2)["traces"]["line"]["vertices"], [0, 1])

    def test_merge_rules_and_contact_conflict(self):
        self.db.create([sheet("wall", 0, 0, 20), sheet("pin", 0, -1, 5)])
        a = self.edit(
            dict(kind="guard", id="wall", part="wall", channels=["shape"]),
            activate=False,
        )
        b = self.edit(
            dict(kind="guard", id="gap", part="pin", against="wall", min_gap_mm=0.8),
            activate=False,
        )
        merged = self.db.merge(a["rev"], b["rev"])
        self.db.apply(merged["rev"], 0)
        self.assertEqual(len(state_at(self.db, self.db.head)["guards"]), 2)
        with self.assertRaises(Problem) as exc:
            self.edit(
                dict(
                    kind="deform",
                    part="pin",
                    handles=[dict(vertices=[0, 1, 2, 3], delta_mm=[0, 1.1, 0])],
                )
            )
        self.assertAlmostEqual(
            exc.exception.details["conflicts"]["guards/gap"]["min_gap_mm"], -0.1
        )

    def test_sewing_and_support_dependencies(self):
        self.db.create([sheet("support", 0, 0, 8)])
        pattern = dict(kind="pattern", width_mm=20, height_mm=30, cols=4, rows=4)
        fabric = dict(
            kind="drape",
            id="cape",
            panels=[dict(part=n, pins="top") for n in ("a", "b")],
            seams=[dict(a=["a", "right"], b=["b", "left"])],
            steps=4,
            max_seam_mm=0.2,
        )
        result = self.edit(
            dict(pattern, part="a", origin_mm=[-10, -1, 8]),
            dict(pattern, part="b", origin_mm=[10, -1, 8]),
            fabric,
            dict(
                kind="attach",
                id="edge",
                parent="support",
                part="a",
                mode="spring",
                strength=1,
                vertices=list(range(5)),
            ),
            dict(
                kind="playback",
                contacts=dict(layers=["support", ["a", "b"]], backend="auto"),
            ),
        )
        self.assertLess(result["results"][2]["result"]["seam_error_mm"], 0.2)
        self.edit(
            dict(
                kind="deform",
                part="support",
                handles=[dict(vertices=[0, 1, 2, 3], delta_mm=[0, -0.1, 0])],
            )
        )
        self.assertAlmostEqual(self.db.scene(2)["a"].v[0, 1], -1.1)
        from .rig import model
        from .delivery import decode

        gl = decode(model(self.db.scene(2), self.db.design(2)))
        self.assertEqual(
            gl.d["scenes"][0]["extras"]["form3dContacts"]["layers"][0], "support"
        )

    def test_groom_group_replay(self):
        self.db.create([sheet("base", 0, 0, 10)])
        group = dict(
            id="a",
            root_mm=[0, 0, 80],
            flow_mm=[[0, -10, -36], [2, -10, -78]],
            fines=1,
            width_mm=12,
            forks=[dict(at=0.56, side=-1)],
            section=dict(edge_power=1.2, asymmetry=0.25),
        )
        r = dict(
            kind="groom",
            id="style",
            groups=[group, dict(group, id="b", root_mm=[40, 0, 80])],
            lock=["a"],
        )
        self.edit(r)
        before = self.db.scene(1)["style.a.0"]
        result = self.edit(
            dict(kind="groom", id="style", patches=dict(b=dict(width_mm=14)))
        )
        self.assertIn(before.name, result["results"][0]["result"]["retained"])
        self.assertIs(self.db.scene(2)[before.name], before)
        with self.assertRaises(Problem):
            self.edit(dict(kind="shade", part=before.name, color="#eeffff"))
        self.edit(dict(kind="groom", id="style", stage="panel", unlock=["a"]))
        self.assertNotIn("style.a.0.fine", self.db.scene(3))
        self.db.restore(1, 3)
        self.assertEqual(
            state_at(self.db, 4)["recipes"]["groom.style"]["stage"], "finish"
        )
        self.assertIn("style.a.0.fine", self.db.scene(4))

    def test_dense_seam_uses_final_positions(self):
        self.db.create([sheet("support", 0, 0)])
        result = self.edit(
            dict(
                kind="pattern",
                part="wrap",
                width_mm=120,
                height_mm=80,
                hem_mm=200,
                cols=18,
                rows=10,
                wrap_deg=360,
            ),
            dict(
                kind="drape",
                id="hem",
                panels=[dict(part="wrap", target_faces=168, pins="top")],
                steps=7,
                max_seam_mm=0.01,
                seams=[dict(a=["wrap", "left"], b=["wrap", "right"])],
            ),
        )
        p = self.db.scene(1)["wrap"]
        measured = float(np.linalg.norm(p.v[::19] - p.v[18::19], axis=1).max())
        self.assertAlmostEqual(
            measured, result["results"][1]["result"]["seam_error_mm"]
        )
        self.assertLess(measured, 0.01)

    def test_head_eyelids_and_expression_transfer(self):
        self.db.create([sheet("marker", 0, 0)])
        self.edit(dict(kind="head", part="base", anatomy=dict(mouth=False)))
        self.edit(
            dict(
                kind="face", part="base", features=dict(socket=-0.4, brow=0.6), pins=[0]
            )
        )
        scene = self.db.scene(2)
        name = "base.upper_lid.R"
        self.assertFalse(np.array_equal(scene[name].v, self.db.scene(1)[name].v))
        blink = posed(
            scene,
            self.db.design(2),
            dict(expressions={"base.blink": 1}),
            state_at(self.db, 2),
        )
        self.assertGreater(np.linalg.norm(blink[name].v - scene[name].v), 1)
        r = self.edit(
            dict(
                kind="fuse",
                part=name,
                donor=name,
                rev=1,
                channels=["expression"],
                max_distance_mm=3,
            )
        )
        self.assertTrue(r["results"][0]["result"]["targets"])

    def test_ik_corrective_cloth_and_baked_motion(self):
        self.db.create(
            [dict(sheet("body", 0, 0, 10), bind="Root")],
            rig=[
                dict(name="Root", head_mm=[0, 0, 100]),
                dict(name="Knee", parent="Root", head_mm=[0, 0, 50]),
                dict(name="Foot", parent="Knee", head_mm=[0, 0, 0]),
            ],
            design=dict(
                poses=dict(
                    a=dict(rotate=dict(Root=[0, 0, 0])),
                    b=dict(rotate=dict(Root=[0, 18, 0])),
                ),
                motions=dict(walk=dict(keys=[[0, "a"], [0.1, "b"]])),
            ),
        )
        cloth = [
            dict(
                kind="pattern", part="cape", width_mm=40, height_mm=60, cols=4, rows=5
            ),
            dict(kind="bind", parts=["cape"], rule="Root"),
            dict(kind="drape", id="c", panels=[dict(part="cape", pins="top")], steps=2),
        ]
        solve = dict(
            kind="ik",
            id="balanced",
            source="walk",
            root="Root",
            joints=dict(Knee=[[0, -70, 0], [0, 70, 0]]),
            targets=[dict(bone="Foot", support=True)],
            fps=20,
            tolerance_mm=1,
        )
        adjust = dict(
            kind="corrective",
            id="joint",
            part="body",
            bone="Root",
            axis="y",
            peak_deg=18,
            range_deg=10,
            handles=[dict(vertex=0, delta_mm=[0, 0.2, 0])],
            pins=[1, 2, 3],
        )
        bake = dict(
            kind="animate",
            id="final",
            source="balanced",
            cloth=["c"],
            corrections=["joint"],
        )
        result = self.edit(*cloth, solve, adjust, bake)
        self.assertGreater(result["results"][-1]["result"]["corrections"], 0)
        self.assertEqual(len(self.db.design(1)["motions"]["final"]["keys"]), 3)
        with self.assertRaises(Problem):
            self.edit(dict(bake, id="repeat", source="final"))

    def test_sculpt_mirror_stays_editable_after_modeling(self):
        from .test_relief import CAM, brush, panel

        self.db.create([panel()])
        self.s.execute(
            dict(
                op="surface_sculpt",
                base=0,
                activate=True,
                part="ceramic",
                mirror={},
                view_limits={"front":dict(camera=CAM,max_px=.001)},
                limit_mm=2,
                layers=[
                    dict(id="first", tool=dict(brush("raise", -2.5), width_mm=2.5))
                ],
            )
        )
        change = self.edit(
            dict(
                kind="deform",
                part="ceramic",
                radius_mm=1.5,
                preserve_view="front",
                handles=[dict(at_mm=[-2.5, 0, 0], delta_mm=[0, -0.12, 0])],
            )
        )
        saved = change["results"][0]["result"]["surface_layers"]["ceramic"]
        self.assertTrue(saved["view_limits"]["front"]["passed"])
        layer = saved["layer"]
        self.db.cache.clear()
        y = self.db.scene(2)["ceramic"].v[:, 1].reshape(-1, 21)
        np.testing.assert_allclose(y, y[:, ::-1])
        off = self.s.execute(
            dict(
                op="surface_sculpt",
                base=2,
                part="ceramic",
                layers=[dict(id=layer, enabled=False)],
            )
        )
        np.testing.assert_allclose(
            self.db.scene(off["rev"])["ceramic"].v, self.db.scene(1)["ceramic"].v
        )
        self.assertEqual(off["view_limits"]["front"]["rev"],0)

    def test_drape_render_seam_and_anchored_layer(self):
        p = sheet("cloth", 0, 0, 10)
        p["vertices"].extend([p["vertices"][0], p["vertices"][2]])
        p["triangles"] = [[0, 1, 2], [5, 3, 4]]
        self.db.create([p, sheet("lining", 0, -2, 10)])
        cloth = dict(
            kind="drape",
            id="set",
            couple_mm=10,
            preserve_view="front",
            max_surface_strain=0.1,
            gravity_mm_s2=[0, 1000, -9810],
            steps=4,
            prevent_new=[["cloth", "lining"]],
            panels=[
                dict(part=n, pins=dict(min_mm=9), weld_mm=0.001)
                for n in ("cloth", "lining")
            ],
        )
        result = self.edit(cloth)["results"][0]["result"]
        self.assertEqual(result["intersections"][0]["added"], 0)
        self.assertEqual(result["panels"]["cloth"]["welded"], 2)
        after = self.db.scene(1)["cloth"].v
        self.assertGreater(after[0, 1], 0)
        np.testing.assert_allclose(after[[0, 2]], after[[4, 5]])
        np.testing.assert_allclose(
            after[:, [0, 2]], self.db.scene(0)["cloth"].v[:, [0, 2]]
        )

    def test_hair_tracks_share_oblique_views_and_survive_reload(self):
        self.db.create([sheet("a", -6, 0, 2), sheet("b", 6, 0, 2)])
        step = dict(
            kind="hair_fit",
            id="bangs",
            parts=["a", "b"],
            center_mm=[0, 0, 0],
            cameras={"face": [0, 50, 50, 1], "profile": [90, 50, 50, 1]},
            curves={
                "one": dict(view="face", points_px=[[44, 48], [44, 52]]),
                "two": dict(view="profile", points_px=[[50, 48], [50, 52]]),
                "three": dict(view="face", points_px=[[56, 48], [56, 52]]),
            },
            tracks=[["one", "two"]],
            rounds=0,
            passes=0,
            details=True,
        )
        result = self.edit(step)["results"][0]["result"]
        self.assertEqual(result["mapping"], {"one": "a", "two": "a", "three": "b"})
        self.assertEqual(result["moved"], 0)
        self.db.cache.clear()
        audit = self.s.execute(dict(op="model_audit"))["hair_fit"]["hair_fit.bangs"]
        self.assertEqual(audit["after_px"], result["after_px"])
        again = self.edit(dict(kind="hair_fit", id="bangs", rounds=0, details=True))[
            "results"
        ][0]["result"]
        self.assertEqual(again["mapping"], result["mapping"])
        self.assertEqual(again["uncertain"], result["uncertain"])
        with self.assertRaises(Problem):
            self.edit(dict(step, fixed={"one": "a", "two": "b"}))

    def test_hair_field_has_one_limit_for_all_views_and_layers(self):
        self.db.create([sheet("a", 0, -5, 4), sheet("b", 0, 6, 4)])
        q = dict(
            kind="hair_fit",
            id="sweep",
            parts=["a"],
            center_mm=[0, 0, 0],
            cameras={"face": [0, 50, 50, 1], "profile": [90, 50, 50, 1]},
            curves={
                "one": dict(view="face", points_px=[[51, 46], [51, 54]]),
                "two": dict(view="profile", points_px=[[44, 46], [44, 54]]),
            },
            fixed={"one": "a", "two": "a"},
            layers={"a": 0.5},
            limit_mm=1.5,
            spacing_mm=5,
            rounds=2,
        )
        result = self.edit(q)["results"][0]["result"]
        self.assertTrue(0 < result["peak_mm"] <= 1.5)
        self.assertEqual(result["flipped"], 0)
        for view in q["cameras"]:
            self.assertLess(
                result["after_px"][view]["mean_px"],
                result["assigned_px"][view]["mean_px"],
            )
        np.testing.assert_array_equal(self.db.scene(1)["b"].v, self.db.scene(0)["b"].v)

    def test_reconstruct_multiview_and_refuse_unobservable_depth(self):
        self.db.create([sheet("base", 40, 0, 4)])
        source = dict(
            center_mm=[0, 0, 0],
            cameras={"a": [0, 50, 50, 2], "b": [90, 50, 50, 2]},
            curves={
                "u": dict(view="a", points_px=[[50, 10], [52, 40], [60, 90]]),
                "v": dict(view="b", points_px=[[50, 10], [42, 40], [38, 90]]),
            },
        )
        new = dict(
            kind="groom",
            id="style",
            stage="panel",
            groups=[dict(id="main", reconstruct=source, width_mm=5, thickness_mm=1)],
        )
        result = self.edit(new)["results"][0]["result"]
        errors = result["projected_px"]["style.main.0"]
        self.assertTrue(max(errors.values()) < 1.0)
        path = state_at(self.db, 1)["recipes"]["groom.style"]["axes"]["style.main.0"][
            "path_mm"
        ]
        np.testing.assert_allclose(path[-1], [5, -6, -20], atol=0.4)
        source["cameras"]["b"][0] = 180
        with self.assertRaises(Problem):
            self.edit(new)
        self.assertEqual(self.db.head, 1)

    def test_crossing_needs_evidence_at_original_pixel(self):
        self.db.create([sheet("top", 0, -1), sheet("base", 0, 1)])
        step = dict(
            kind="crossings",
            parts=["top", "base"],
            cameras={"front": [0, 100, 100, 1]},
            center_mm=[0, 0, 0],
            limit_mm=2,
            radius_mm=20,
            marks=[
                dict(over="top", under="base", at=[x, 100], view="front")
                for x in (100, 101.15, 140)
            ],
        )
        result = self.edit(step)["results"][0]["result"]
        self.assertEqual(result["before"]["matched_at_mark"], 1)
        self.assertEqual(result["after"]["matched_at_mark"], 2)
        self.assertEqual(result["lost"], [])
        self.assertEqual(result["gained"], [1])
        self.assertEqual(
            result["beyond_limit"], [dict(mark=2, minimum_mm={"top": 39, "base": 39})]
        )

    def test_turning_root_does_not_throw_hair(self):
        self.db.create(
            [dict(sheet("panel", 0, 0), bind="head")],
            rig=[dict(name="head", head_mm=[0, 0, 100])],
            design=dict(
                poses=dict(
                    a=dict(rotate=dict(head=[0, 0, 0])),
                    b=dict(rotate=dict(head=[0, 0, 60])),
                ),
                motions=dict(turn=dict(keys=[[0, "a"], [0.18, "b"], [0.36, "a"]])),
            ),
        )
        result = self.edit(
            dict(
                kind="groom",
                id="cut",
                groups=[
                    dict(
                        id="lock",
                        root_mm=[30, 0, 140],
                        flow_mm=[[0, -70, -25], [0, -100, -190]],
                        width_mm=12,
                        fines=1,
                    )
                ],
            ),
            dict(kind="bind", groom="cut", rule="head"),
            dict(
                kind="animate",
                source="turn",
                id="move",
                hair=[dict(id="cut", swing_deg=15)],
            ),
        )
        stats = result["results"][-1]["result"]
        self.assertLess(stats["max_length_error_mm"], 0.001)
        self.assertTrue(0 < stats["peak_mm"] < 30)

    def test_build_and_mcp(self):
        def call(name, **args):
            msg = dict(
                jsonrpc="2.0",
                id=1,
                method="tools/call",
                params=dict(name="form3d_model_" + name, arguments=args),
            )
            res = rpc(self.s, msg)["result"]
            self.assertFalse(res["isError"], res)
            return res["structuredContent"]

        stages = schema()["examples"][1]
        result = call(
            "build",
            job=dict(
                sources=[],
                modeling=stages,
                preview=False,
                repair=False,
                delivery=dict(atlas=False, appearance=False),
            ),
        )
        self.assertEqual(result["assembly"]["unmapped"], [])
        self.assertIn("modeling", result["steps"])
        rev = result["rev"]
        self.assertIn("cloth.cape", call("state", section="recipes")["modeling"])
        draft = call(
            "edit",
            if_rev=rev,
            steps=[dict(kind="guard", id="form", part="panel", channels=["shape"])],
        )
        self.assertEqual(draft["head"], rev)
        call("apply", if_rev=rev, rev=draft["rev"])
        self.assertTrue(call("audit")["passed"])
