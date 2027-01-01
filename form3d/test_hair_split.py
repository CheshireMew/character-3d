"""Regression cases for imported static hair, including a real opening between tips."""

import base64
import importlib.util
import io
import json
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np

from .__main__ import run
from .geometry import loft
from .hair import workbench
from .hair.split import _meshcore
from .hair_preserve import Coverage
from .session import Session


def example():
    return json.loads((Path(__file__).parent / "examples/hair/split.json").read_text("utf8"))


tetgen = unittest.skipUnless(
    importlib.util.find_spec("tetgen") or (_meshcore() / "tetgen").is_dir(),
    "Actual solid subdivision requires tetgen",
)


class HairSplitTests(unittest.TestCase):
    def test_plan_and_protected_inputs_do_not_change_head_or_create_candidates(self):
        create, plan, cut, _ = example()
        row = create["sources"][0]
        row["locked"] = True
        with Session() as s:
            schema = s.execute({"op": "schema"})
            self.assertIn("select", schema["commands"]["hair_split"])
            self.assertIn("rest", schema["hair_checks"])
            s.execute(create)
            history = s.project.history()
            camera = cut["checks"][0]["camera"]
            picks = [{"camera": camera, "pixel": [x, 137]} for x in (68, 100, 132)]
            review = s.execute(dict(plan, labels=cut["labels"], picks=picks))
            self.assertEqual([r["region"] for r in review["picks"]], [1, None, 3])
            self.assertEqual(review["recommendation"], "regional_motion")
            self.assertEqual(len(review["regions"]), 3)
            self.assertIn("protected", review["blockers"])
            self.assertEqual(s.call(cut)["error"]["code"], "split_source")
            self.assertEqual(history, s.project.history())
        row["locked"] = False
        with Session() as s:
            s.execute(
                dict(
                    create, design={"targets": {"sway": {"part": "fringe", "deltas": {"0": [0.5, 0, 0]}}}}
                )
            )
            state = s.execute(plan)
            self.assertIn("bound", state["blockers"])
            self.assertIn("sway", state["controls"]["targets"])
            self.assertFalse(s.call(cut)["ok"])
        row["triangles"].pop()
        with Session() as s:
            s.execute(create)
            self.assertIn("not_one_closed_shell", s.execute(plan)["blockers"])
            self.assertFalse(s.call(cut)["ok"])

    def test_partial_inheritance_is_not_a_full_triangle(self):
        cover = Coverage(np.eye(3), np.array([[0, 1, 2]]))
        corner = np.array([[[1.0, 0, 0], [0.5, 0.5, 0], [0.5, 0, 0.5]]])
        cover.add(np.array([0]), corner)
        self.assertEqual(cover.report()["direct_area_ratio"], 0.25)
        self.assertEqual(cover.report()["partial_faces"], 1)
        with self.assertRaises(ValueError):
            cover.add(np.array([0]), corner[:, ::-1])

    def test_visible_and_occluded_archived_walls_are_distinct(self):
        create, _, cut, _ = example()
        row = create["sources"][0]
        create["sources"].append(
            {
                "kind": "mesh",
                "id": "face",
                "vertices": [[-10, -2, -10], [10, -2, -10], [0, -2, 10]],
                "triangles": [[0, 1, 2]],
            }
        )
        v = np.asarray(row["vertices"])
        f = np.asarray(row["triangles"])
        buf = io.BytesIO()
        np.savez(
            buf,
            v1=v / 1000,
            c1=np.zeros(3),
            f1=f,
            src1=np.arange(len(f)),
            case1=np.ones(len(f), int),
            b1=np.broadcast_to(np.eye(3), (len(f), 3, 3)),
            v2=np.array([[-0.8, -1, -6], [0.8, -1, -6], [0, -1, -2]]) / 1000,
            c2=np.zeros(3),
            f2=[[0, 1, 2]],
            src2=[-1],
            case2=[-1],
            b2=np.zeros((1, 3, 3)),
        )
        query = {
            "op": "hair_split_check",
            "part": "fringe",
            "base": 0,
            "archive": {"path": buf, "offset_mm": [0, 0, 0]},
        }
        sample = dict(cut["checks"][0], path_px=[[100, 137]])
        with Session() as s:
            s.execute(create)
            buf.seek(0)
            visible = s.execute(dict(query, checks=[sample]))
            self.assertEqual(visible["state"], "fail")
            self.assertEqual(visible["checks"]["tips"]["surface"], "wall")
            self.assertEqual(visible["checks"]["tips"]["filled"], 1)
            buf.seek(0)
            hidden = s.execute(dict(query, checks=[dict(sample, against=["face"])]))
            self.assertEqual(hidden["checks"]["tips"]["hidden_both"], 1)
            self.assertEqual(hidden["checks"]["tips"]["filled"], 0)

    @tetgen
    def test_selective_cut_keeps_origins_uv_seams_normals_design_and_gap_after_reload(self):
        create, _, cut, check = example()
        row = create["sources"][0]
        n = len(row["vertices"])
        # Different atlas charts meet on the same geometric vertex.
        uv = np.arange(len(row["triangles"]) * 6).reshape(-1, 3, 2) / 200
        row["paint"] = {"corner_uv": uv.tolist(), "rgba": [0.15, 0.25, 0.7, 1.0]}
        row["normals"] = [[0, -0.8, 0.6]] * n
        create["design"] = {
            "roles": {"hair": {"parts": ["fringe"], "region": "hair"}},
            "materials": {"fringe": {"roughness": 0.32}},
        }
        with Session() as s:
            s.execute(create)
            result = s.execute(cut)
            self.assertEqual(result["head"], 0)
            self.assertTrue(result["pieces"][0]["retained"])
            self.assertEqual(result["pieces"][0]["regions"], [2, 3])
            self.assertGreater(result["interfaces"]["pairs"], 0)
            self.assertEqual(result["surface"]["complete_faces"], len(uv))
            self.assertEqual(result["surface"]["direct_area_ratio"], 1)
            s.project.cache.clear()
            reviewed = s.execute(dict(check, checks=cut["checks"]))
            self.assertTrue(reviewed["passed"])
            r = reviewed["checks"]["tips"]
            self.assertEqual((r["opened"], r["filled"], r["shifted"]), (0, 0, 0))
            self.assertTrue(0 < r["original_hits"] < r["samples"])
            self.assertEqual(s.project.design(1)["roles"]["hair"]["parts"], ["fringe", "fringe.split.1"])
            self.assertEqual(s.project.design(0)["roles"]["hair"]["parts"], ["fringe"])
            camera = cut["checks"][0]["camera"]
            hit = s.execute({"op": "probe", "rev": 1, "camera": camera, "pixel": [68, 137]})["first"]
            self.assertEqual(hit["split"]["surface"], "outer")
            self.assertEqual(hit["split"]["triangle"], 0)
            p = s.project.scene(1)[hit["part"]]
            self.assertEqual(p.name, "fringe.split.1")
            np.testing.assert_allclose(p.normals[p.f[hit["triangle"]][0]], [0, -0.8, 0.6])
            with patch.object(workbench, "page") as page:
                s.execute({"op": "hair_compare", "rev": 1, "out": "in-memory-only.html"})
            _, items, meta, _ = page.call_args.args
            self.assertEqual(meta["base"], 0)
            self.assertEqual(meta["spread"]["fringe"]["delta"], [0.0, 0.0, 0.0])
            self.assertTrue(any(meta["spread"][p.name]["delta"]))
            self.assertTrue(all("shading" in obj for obj in items))
            coords = np.frombuffer(base64.b64decode(items[-1]["xyz"]), "<f4").reshape(-1, 3)
            np.testing.assert_allclose(coords, p.v)
            bad = p.corners.copy()
            bad[hit["triangle"], 0, 0] += 0.05
            saved = s.project.save(
                1, {**s.project.scene(1), p.name: replace(p, corners=bad)}, {"op": "propose"}
            )
            failed = s.execute(dict(check, rev=saved["rev"]))
            self.assertFalse(failed["passed"])
            self.assertGreater(max(x["uv_delta"] for x in failed["pieces"]), 0.04)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertFalse(run(s, json.dumps([dict(check, rev=saved["rev"]), {"op": "history"}])))
            self.assertEqual(json.loads(output.getvalue())["remaining"], 1)

    @tetgen
    def test_new_gaps_and_filled_tips_are_detected_and_failed_cuts_are_atomic(self):
        create, _, cut, check = example()
        with Session() as s:
            s.execute(create)
            wrong = dict(cut["checks"][0], joined=[])
            self.assertEqual(s.call(dict(cut, checks=[wrong]))["error"]["code"], "hair_check")
            result = s.execute(dict(cut, select="all"))
            self.assertEqual(result["rev"], 1)
            self.assertEqual(len(result["pieces"]), 3)
            scene = s.project.scene(1)
            shifted = {k: p.updated(p.v + [1, 0, 0]) for k, p in scene.items()}
            rev = s.project.save(1, shifted, {"op": "propose"})["rev"]
            report = s.execute(dict(check, rev=rev, checks=cut["checks"]))
            self.assertFalse(report["passed"])
            self.assertGreater(report["checks"]["tips"]["filled"], 0)
            self.assertGreater(report["checks"]["tips"]["opened"], 0)
            s.execute({"op": "apply", "rev": 1, "if_rev": 0})
            s.execute({"op": "apply", "rev": rev, "if_rev": 1})
            status = s.execute(
                {
                    "op": "build",
                    "preview": False,
                    "repair": False,
                    "hair_review": {"base": 0, "checks": cut["checks"]},
                }
            )
            self.assertFalse(status["checks"]["hair"]["tips"]["passed"])
            self.assertEqual(status["delivery"]["state"], "blocked")

    @tetgen
    def test_automatic_deep_groove_keeps_original_surface_when_inner_wall_needs_backoff(self):
        t = np.arange(24) * np.pi / 12
        rings = []
        for z in np.linspace(-8, 8, 41):
            w = 0.25 + np.sqrt(1 - 0.88 * ((abs(z) - 4) / 4) ** 2) - 0.3 * np.exp(-((z / 0.48) ** 2))
            rings.append(np.c_[w * np.cos(t) * 3, w * np.sin(t) * 1.65, np.full(len(t), z)])
        v, f = loft(rings)
        source = {
            "kind": "mesh",
            "id": "loose",
            "vertices": v[:, [2, 0, 1]].tolist(),
            "triangles": f.tolist(),
        }
        with Session() as s:
            s.execute({"op": "create", "sources": [source]})
            plan = s.execute({"op": "hair_split_plan", "part": "loose", "regions": {}})
            self.assertEqual(len(plan["regions"]), 2)
            result = s.execute({"op": "hair_split", "base": 0, "part": "loose", "select": "all"})
            self.assertTrue(result["passed"])
            self.assertEqual(result["interfaces"]["peak_mm"], 0)
            self.assertTrue(
                all(p["peak_mm"] < 1e-8 and p["self_intersections"] == 0 for p in result["pieces"])
            )
