"""Contracts for independent single-lock generation and preview."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from .designer_mcp import ProjectLibrary, rpc
from .geometry import Problem
from .hair import growth


class GrownLocks(TestCase):
    def test_forks_follow_material_rails_and_share_the_cut(self):
        result = growth.grow(31, forks=2)
        self.assertEqual(len(result.axes), 3)
        self.assertFalse(result.part.v.flags.writeable)
        for pair, cut in zip(result.part.origin["fork_vertices"], result.cuts):
            np.testing.assert_allclose(result.part.v[pair].mean(axis=0), cut)
            ids = result.part.f
            self.assertEqual(int(np.isin(ids, pair).all(axis=1).sum()), 0)
            self.assertEqual(int((np.isin(ids, pair).sum(axis=1) == 2).sum()), 2)
        for line in result.axes:
            self.assertLess(np.linalg.norm(result.part.v - line[-1], axis=1).min(), 1.e-8)
        for left, right in zip(result.edges[2::4], result.edges[3::4]):
            self.assertTrue(np.all(np.diff(np.linalg.norm(right-left, axis=1)) < 0))
        same = growth.grow(31, **result.report["parameters"])
        np.testing.assert_array_equal(result.part.v, same.part.v)

    def test_turn_constraints_precede_triangulation(self):
        lock = growth.grow(9, forks=2, bend=145, curl=130, depth=-55, split=.72, spread=.35)
        self.assertLess(lock.report["turnScale"], 1)
        self.assertLessEqual(lock.report["maxCurvatureLoad"], .63 + 1e-10)
        self.assertLessEqual(lock.report["maxAxisStepDegrees"], 6.)
        self.assertLessEqual(lock.report["maxRailStepDegrees"], 8.)
        with patch.object(growth, "stitch") as stitch:
            with self.assertRaises(Problem):
                growth.grow(2, length=65, width=42)
            self.assertFalse(stitch.called)

    def test_mcp_without_project(self):
        with ProjectLibrary(Path.cwd()) as lib:
            request = dict(jsonrpc="2.0", id=5, method="tools/call",
                           params=dict(name="form3d_grow_hair_lock",
                                       arguments=dict(seed=28, forks=1, size=160, views=["side"])))
            result = rpc(lib, request)["result"]
            self.assertFalse(result["isError"], result["content"][0]["text"])
            self.assertEqual(result["structuredContent"]["sharedForks"], 1)
            self.assertEqual(result["content"][-1]["mimeType"], "image/png")
            self.assertIsNone(lib.current)


class GrownBobs(TestCase):
    def test_new_cuts_have_distinct_silhouettes_and_replay(self):
        from .hair.bob import Bob, CUTS
        heights = []
        for i, cut in enumerate(CUTS):
            b = Bob(90 + i, cut="auto")
            self.assertEqual(b.p["cut"], cut)
            self.assertEqual(b.layout(), Bob(b.seed, **b.p).layout())
            model, _, _ = b.make()
            heights.append(float(np.ptp(np.vstack([p.v for p in model.values()])[:, 2])))
        self.assertGreater(heights[1]-heights[0], 30)
        self.assertGreater(heights[2]-heights[1], 100)
        self.assertEqual(Bob(90).p["cut"], "bob")

    def test_entire_plan_precedes_faces_and_is_reproducible(self):
        from .hair import bob

        b = bob.Bob(42)
        self.assertEqual(b.layout(), bob.Bob(42, **b.p).layout())
        with patch.object(bob, "stitch", wraps=bob.stitch) as mesh:
            def limit(*args):
                self.assertFalse(mesh.called)
                return growth.rail_limits(*args)

            with patch.object(bob, "rail_limits", side_effect=limit) as preflight:
                model, axes, report = b.make()
            self.assertEqual(preflight.call_count, len(axes))
            self.assertEqual(mesh.call_count, len(axes))
        self.assertEqual({part.origin["level"] for part in model.values()}, {-1,0,1,2,3})
        self.assertTrue(all(not part.v.flags.writeable for part in model.values()))
        self.assertTrue(all(v["maxRailStepDegrees"] <= 8 for v in report.values()))
        inner, _, _ = b.make(level=0)
        for key, part in inner.items():
            np.testing.assert_array_equal(part.v, model[key].v)

    def test_mcp_standard_bob(self):
        with ProjectLibrary(Path.cwd()) as lib:
            request = dict(jsonrpc="2.0", id=7, method="tools/call",
                           params=dict(name="form3d_grow_hair_bob",
                                       arguments=dict(seed=24, fringe="curtain", cut="flip",
                                                      size=160, views=["front","side"])))
            result = rpc(lib, request)["result"]
            self.assertFalse(result["isError"], result["content"][0]["text"])
            report = result["structuredContent"]
            self.assertEqual(report["parameters"]["fringe"], "curtain")
            self.assertEqual(report["parameters"]["cut"], "flip")
            self.assertEqual(report["hairIntersections"]+report["headIntersections"], 0)
            self.assertGreater(report["branches"], 0)
            self.assertGreater(report["coverage"]["rays"],0)
            self.assertIsNone(lib.current)


class GrownPanels(TestCase):
    @staticmethod
    def call(lib, **args):
        return rpc(lib, {
            "jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "form3d_grow_hair_panels", "arguments": args},
        })["result"]

    def test_guide_only_is_not_a_render_of_a_finished_mesh(self):
        from .hair.guide_panels import Panel

        args = {"seed": 7, "size": 152, "views": ["three"], "head": False,
                "isolate": ["fringe.right"], "edits": {"fringe.right": {"splitMm": 4}}}
        with ProjectLibrary(Path.cwd()) as lib:
            with patch.object(Panel, "cage", side_effect=AssertionError):
                drawing = self.call(lib, stage="guides", **args)
                error = self.call(lib, stage="guides", glb="invalid.glb", **args)
            self.assertTrue(error["isError"])
            self.assertFalse(drawing["isError"], drawing["content"][0]["text"])
            self.assertEqual(drawing["content"][-1]["mimeType"], "image/png")
            guide = drawing["structuredContent"]
            self.assertNotIn("triangles", guide)
            self.assertEqual(guide["visibleGroups"], ["fringe.right"])
            finished = self.call(lib, **args)
            self.assertFalse(finished["isError"], finished["content"][0]["text"])
            model = finished["structuredContent"]
            for key in ("groups", "frame", "parameters", "visibleGroups"):
                self.assertEqual(guide[key], model[key])
            for view in ("front", "side", "back"):
                gaps = model["upperOpenings"]["byView"][view]
                self.assertFalse(any(g["kind"] == "enclosed" and g["heightMm"] >= 10 for g in gaps))
            self.assertIsNone(lib.current)

    def test_custom_sheet_replaces_style_and_preserves_inlet(self):
        from .hair.guide_panels import LayeredCut

        sheet = {
            "id": "arc", "level": 1,
            "rows": [
                [[-4,-112,104],[-2,-112,104],[0,-112,104],[2,-112,104],[4,-112,104]],
                [[-14,-125,77],[-6,-126,77],[2,-126,77],[10,-126,77],[18,-125,77]],
                [[-17,-134,40],[-6,-135,40],[5,-135,40],[16,-135,40],[27,-134,40]],
                [[-14,-135,9],[-4,-136,9],[6,-136,9],[16,-136,9],[26,-135,9]],
            ],
            "tips": [{"end": [-16,-129,-39], "direction": [-1,.2,-1]},
                     {"end": [24,-127,-50], "direction": [-.2,.3,-1]}],
        }
        start = LayeredCut(sheets=[sheet]).plan()[0]
        edit = {"arc": {"tips": {"1": [3,0,-3]}, "splitMm": 4, "thickness": .9}}
        cut = LayeredCut(sheets=[sheet], edits=edit)
        plan = cut.plan()
        self.assertEqual([g.name for g in plan], ["arc"])
        group = plan[0]
        np.testing.assert_allclose(group.paths[0][0], start.paths[0][0])
        np.testing.assert_allclose(group.paths[0][-1], start.paths[0][-1])
        np.testing.assert_allclose(group.paths[1][-1]-start.paths[1][-1], [3,0,-3])
        nets, model, _ = cut.build(plan)
        cage = nets["hair.arc"]
        np.testing.assert_array_equal(cage.vertices[cage.root], model["hair.arc"].v[cage.root])
        left, right = [ids for ids, _ in cage.tails]
        np.testing.assert_array_equal(left[0,:,-1], right[0,:,0])
        self.assertFalse(np.intersect1d(left[1:], right[1:]).size)
        with self.assertRaises(Problem):
            LayeredCut(sheets=[sheet], edits={"arc": {"tips": {"2": [0,1,0]}}}).plan()
        with self.assertRaises(Problem):
            LayeredCut(sheets=[sheet], edits={"arc": {"splitMm": 13}})

    def test_profile_range_and_replay(self):
        from .designer_growth import grow_panels
        from .hair.guide_panels import LayeredCut

        for seed, length, curl in [(2, .88, 0.), (3, 1.12, 1.)]:
            with self.subTest(seed=seed):
                model, axes, report, nets, low = grow_panels(
                    seed, length=length, curl=curl, volume=curl, part=(curl-.5)*.5)
                self.assertEqual(set(model), set(low))
                self.assertLessEqual(report["maxAxisTurnDeg"], 10)
                self.assertLessEqual(report["maxEdgeTurnDeg"], 16)
                self.assertEqual(report["hairIntersections"] + report["headIntersections"], 0)
                self.assertGreater(report["baseQuads"], 0)
                self.assertIn("top", report["coverage"]["byView"])
                replay = LayeredCut(report["seed"], **report["parameters"]).plan()
                for group in replay:
                    key = "hair." + group.name
                    np.testing.assert_array_equal(nets[key].vertices, group.points)
                    for axis, original in zip(axes[key], group.paths):
                        np.testing.assert_array_equal(axis, original)
                    for ids, _ in nets[key].tails:
                        rows = nets[key].vertices[ids].mean(axis=1)
                        width = np.linalg.norm(rows[:,0] - rows[:,-1], axis=1)
                        self.assertTrue(np.all(np.diff(width) < 0))

    def test_refinement_does_not_move_the_designed_spline(self):
        from .hair.guide_panels import rail_spline, control_rows

        points = np.array([[0, 4, 150], [35, 5, 140], [53, 15, 135],
                           [60, 18, 127], [90, 17, 80], [78, 13, 14]], float)
        before = rail_spline(points)
        knots = np.unique(before.t)
        extra = .5 * (knots[:-1] + knots[1:])
        after = type(before)(np.sort(np.r_[before.t, extra]), control_rows(points), before.k)
        t = np.linspace(0, 1, 61)
        np.testing.assert_allclose(before(t), after(t), atol=1e-10)
        np.testing.assert_allclose(before(t, 1), after(t, 1), atol=1e-10)
