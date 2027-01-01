"""Hair pattern authoring and review through normal Form3D scene revisions."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np

from .hair.api import source
from .hair.atlas_flow import compile_atlas
from .session import Session


EXAMPLES = Path(__file__).parent / "examples" / "hair"


def job():
    return json.loads((EXAMPLES / "paired-flow.json").read_text("utf8"))


class PairedTests(unittest.TestCase):
    def test_build_then_rebuild_both_sides_or_neither(self):
        q = job()
        row, = q["sources"]
        checks = q["hair_review"]["checks"]
        with Session() as s:
            schema = s.execute(dict(op="schema"))
            self.assertIn("hair_arch", schema["source_fields"])
            self.assertTrue({"exposure", "arch"} <= schema["hair_checks"].keys())
            report = s.execute(q)
            checks_now = report["checks"]["hair"]
            self.assertTrue(all(test["passed"] for test in checks_now.values()))
            self.assertAlmostEqual(checks_now["paired"]["mirror_error_mm"], 0.)
            self.assertEqual(report["hair"]["arcB"]["pair"]["opposite"], "arcA")
            base = report["rev"]
            request = dict(op="hair_rebuild", base=base, checks=checks)
            flat = dict(row, arch=dict(row["arch"], inset=.27))
            error = s.call(dict(request, sources=[flat]))["error"]
            self.assertEqual(error["code"], "hair_check")
            changed = dict(row, arch=dict(row["arch"], span=.34))
            new = s.execute(dict(request, sources=[changed]))
            self.assertEqual(new["rev"], base + 1)
            self.assertEqual(s.project.head, base)
            s.project.cache.clear()
            read = s.execute(dict(op="hair_connectivity", only=["arcA", "arcB"],
                                  rev=new["rev"], base=base, checks=checks))
            self.assertEqual(read["failed"], [])
            self.assertTrue(all(r["closed_single"] for r in read["parts"]))
            pair = read["checks"]["paired"]
            for k in ("arcA", "arcB"):
                self.assertGreater(pair["sides"][k]["span_mm"], pair["before"]["sides"][k]["span_mm"])

    def test_symmetric_late_bend_does_not_count_as_opening_from_root(self):
        check = job()["hair_review"]["checks"][0]
        path = np.array([[2,0,75],[2,0,56],[2,0,35],[17,0,14],[40,0,-15],[14,0,-57]])
        rows = [dict(kind="hair_sweep", id=k, width_mm=4, depth_mm=2, across=[1,0,0],
                     path_mm=(path * [sign,1,1] + [12,0,0]).tolist())
                for k, sign in zip(["arcA","arcB"], [1,-1])]
        with Session() as s:
            s.execute(dict(op="create", sources=rows))
            result = s.execute(dict(op="hair_connectivity", only=["arcA"], checks=[check]))
            pair = result["checks"]["paired"]
            self.assertAlmostEqual(pair["mirror_error_mm"], 0.)
            self.assertGreater(pair["sides"]["arcA"]["return_mm"], check["min_return_mm"])
            self.assertEqual({i["reason"] for i in pair["failures"]}, {"opening"})
            self.assertEqual(result["failed"], ["paired"])

    def test_whole_scene_area_finds_an_occluder_and_rejects_crops_and_ties(self):
        q = job()
        row, = q["sources"]
        check, area, other = q["hair_review"]["checks"]
        other.pop("min_visible")
        over = dict(row, id="veil", opposite="other", origin_mm=[12,35,80])
        clipped = dict(area, name="crop", camera=dict(area["camera"], width_mm=20))
        with Session() as s:
            s.execute(dict(op="create", sources=[row, over]))
            result = s.execute(dict(op="hair_connectivity", only=["arcA"], checks=[check, area, clipped, other]))
            self.assertEqual(result["failed"], ["broad", "crop"])
            x = result["checks"]["broad"]
            self.assertEqual(x["visible"], 0.)
            self.assertEqual(x["blocked_by"], {"veil": x["samples"]})
            self.assertTrue(result["checks"]["broadB"]["measured_only"])
            self.assertEqual(result["checks"]["broadB"]["visible"], 0.)
            self.assertEqual(result["checks"]["crop"]["reason"], "cropped")
            candidate = s.execute(dict(op="hair_rebuild", base=0,
                                      sources=[dict(over, origin_mm=row["origin_mm"])]))
            read = s.execute(dict(op="hair_connectivity", only=["arcA"], rev=candidate["rev"],
                                  checks=[dict(area, min_visible=0, max_visible=.05)]))
            self.assertEqual(read["checks"]["broad"]["reason"], "ambiguous")

    def test_visible_root_is_kept_and_the_hidden_chord_is_not_scored(self):
        from .hair.atlas_flow import surface_route
        from .hair.bundles import direction_checks, frame
        from .hair.recipes import DEFAULTS, DEFAULT_HEAD

        runs = [[[95,3],[93,6],[90,10]], [[72,49],[73,64],[82,78]]]
        data = dict(views=[dict(id="V", locks={"V1": dict(root=True, visible=runs)})])
        route = dict(id="V1", width_mm=16, thick_mm=5, relief=[[0,0],[1,0]])
        plan = dict(frames={"V":[100,0,100]}, routes=[route], crossings=[],
                    measures=dict(fringe=["V1"]*2, cheek=["V1"]*2, crest=["V1"]*3))
        flow = compile_atlas(data, plan)
        band = flow["bands"]["V1"]
        self.assertTrue(band["root_visible"])
        cfg = dict(DEFAULTS, dress=dict(flow=flow))
        path = surface_route(DEFAULT_HEAD, cfg, band)
        _, height, axis = frame(DEFAULT_HEAD, cfg)
        self.assertAlmostEqual(path[0,0] - axis, height * .05, places=5)
        model = SimpleNamespace(cfg=cfg, head=DEFAULT_HEAD, locks={"G.V1":SimpleNamespace(points=path)})
        result = direction_checks(model)["V1"]
        self.assertEqual(result["run_count"], 2)
        self.assertEqual(result["direction_samples"], 2)
        route["runs"] = [["V1", 6, None]]
        clipped = compile_atlas(data, plan)["bands"]["V1"]
        self.assertFalse(clipped["root_visible"])
        self.assertAlmostEqual(surface_route(DEFAULT_HEAD, cfg, clipped)[0,0], axis, places=5)

    def test_alias_does_not_spawn_a_lock_and_arc_patch_refreshes_both_spines(self):
        data = json.loads((EXAMPLES / "nyxie-atlas.json").read_text("utf8"))
        plan = json.loads((EXAMPLES / "nyxie-paired-back.json").read_text("utf8"))["atlas"]
        for view in data["views"]:
            for hit in view["contacts"]:
                hit["under"] = next((k for k in hit["pair"] if k != hit["over"]), None) if hit["over"] else None
        data["matches"] = {"H22": plan["matches"].pop("H22")}
        flow = compile_atlas(data, plan)
        self.assertNotIn("H22", flow["bands"])
        self.assertEqual(flow["matches"]["H22"], "B04")
        self.assertTrue(any(row["under"] == "B04" and row.get("yaw") for row in flow["order"]))
        with self.assertRaises(ValueError):
            compile_atlas(data, dict(plan, matches={"H22":"B05"}))
        def edit(bands):
            return source(dict(kind="hair", recipe=dict(recipe=dict(style="layered_bob", dress=dict(flow=flow))),
                               change=dict(recipe=dict(dress=dict(flow=dict(bands=bands))))))
        delta = dict(arch=dict(span=.35))
        spec = edit(dict(B05=delta))
        sides = spec["recipe"]["dress"]["flow"]["bands"]
        self.assertEqual(sides["B04"]["arch"]["span"], .35)
        self.assertNotEqual(sides["B04"]["spine"], flow["bands"]["B04"]["spine"])
        np.testing.assert_allclose(np.asarray(sides["B04"]["spine"])*[-1,1], sides["B05"]["spine"])
        with self.assertRaises(ValueError):
            edit(dict(B04=dict(arch=dict(span=.31)), B05=delta))
