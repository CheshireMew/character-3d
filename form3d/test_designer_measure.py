"""Designer dimensional fitting reads the rest mesh and respects slider locks."""

import unittest

import numpy as np

from . import bases
from .designer_face import deform, full_sources, sick_source, presets
from .designer_hair import native_sources
from .designer_measure import catalog, solve
from .geometry import Problem
from .sources import build


class DesignerMeasureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full = build(full_sources())

    def _round_trip(self, scene):
        settings = {"face.chinLength": 34, "body.headSize": -20, "body.neckLength": 27,
                    "body.armLength": 75, "body.waist": -16}
        expected = {"body.height": 36, "body.headSize": 44, "body.shoulders": 45,
                    "body.armLength": -33, "body.legLength": 37, "body.elbow": 32,
                    "body.knee": -32, "body.handSize": -24, "body.footSize": 49}
        before = catalog(deform(scene, settings))
        wanted = catalog(deform(scene, {**settings, **expected}))
        result = solve(scene, settings, [], {row["id"]: row["value"] for row in wanted})
        self.assertEqual(result["before"], before)
        self.assertEqual(result["values"], expected)
        self.assertEqual(result["after"], wanted)
        self.assertTrue(all(v == 0 for v in result["residual"].values()))
        self.assertEqual(settings["body.armLength"], 75)

    def test_native_landmarks_and_joint_fit(self):
        initial = catalog(self.full)
        measured = {c["id"]: c["value"] for c in initial}
        self.assertEqual(measured["shoulderWidth"], 31.4)
        self.assertEqual(measured["height"], 157.6)
        self.assertEqual(measured["inseam"], 71.8)
        self.assertEqual(measured["kneeHeight"], 42.2)
        self.assertEqual(catalog({k: p for k, p in self.full.items()
                                  if k in ("head", "body", "body_Left", "body_Right")}), initial)
        self._round_trip(self.full)

    @unittest.skipUnless((bases.LIBRARY / "sick.blend").exists(), "requires the local Sick assembly")
    def test_sick_joint_fit(self):
        scene = build([sick_source()])
        self._round_trip(scene)
        sized = solve(scene, {}, [], {"height": 160}, allow_scale=True)
        self.assertEqual(sized["values"], {"body.scale": 127.29})
        self.assertEqual(sized["residual"], {"height": 0.})
        self.assertEqual(sized["before"][1], sized["after"][1])
        design = next(row["values"] for row in presets(scene) if row["id"] == "familiar")
        target = {"height": 138, "armSpan": 142}
        fit = solve(scene, design, [], target, allow_scale=True)
        self.assertLessEqual(max(abs(r) for r in fit["residual"].values()), .05)
        limited = solve(scene, design, ["body.scale"], target, allow_scale=True)
        self.assertNotIn("body.scale", limited["values"])
        self.assertLess(limited["residual"]["armSpan"], -5.)

    def test_uniform_scale_follows_wardrobe_eyes_and_strand_rig(self):
        from . import designer_recipe, designer_strands, designer_wardrobe
        from .character import infer
        from .performance import pose_scene

        scene = self.full
        design = infer(scene)
        recipe = dict(strands={"preset": "twin"}, wardrobe=designer_wardrobe.catalog(scene)["presets"][2]["config"])
        cache = {}
        values = {"body.headSize": 37, "body.height": -24}
        first, initial = designer_recipe.rebuild(scene, design, values, recipe, cache)
        bigger, result = designer_recipe.rebuild(scene, design, {**values, "body.scale": 120}, recipe, cache)
        pose = {"rotate": {"body_head": [0, 0, 25], "body_LeftLowerArm": [0, -20, 0]},
                "expressions": {"head.blink": 1., "head.aa": 1.}}
        old, new = pose_scene(first, initial, pose), pose_scene(bigger, result, pose)
        pivot = [0., 0., first["body"].v[:, 2].min()]
        for name in ("top", "wear.top.cuffs", "wear.ears", "head.lashes.L", "head.mouth",
                     next(k for k in bigger if k.startswith("hair.strand."))):
            self.assertIs(first[name].skin, bigger[name].skin)
            np.testing.assert_allclose(new[name].v, (old[name].v - pivot)*1.2 + pivot, atol=1.e-5)
        a, s = designer_strands._head(first)
        b, t = designer_strands._head(bigger)
        np.testing.assert_allclose(b, (a-pivot)*1.2 + pivot)
        self.assertAlmostEqual(t, s * 1.2)
        for kind in ("colliders", "springs"):
            radius = initial["drivers"]["designerStrands"][kind][0]["radius"]
            self.assertAlmostEqual(result["drivers"]["designerStrands"][kind][0]["radius"], 1.2 * radius)
        self.assertEqual(solve(scene, {"body.scale": 120}, [], {"height": 188})["before"][0]["value"], 189.12)

    def test_lock_limit_and_partial_bust(self):
        self.assertFalse(catalog(build(native_sources()[:2])))
        result = solve(self.full, {}, ["body.height"], {"height": 163, "armSpan": 300})
        self.assertEqual(result["values"], {"body.armLength": 100})
        self.assertLess(result["residual"]["armSpan"], 0.)
        self.assertEqual(result["residual"]["height"], -5.4)
        frozen = solve(self.full, {}, ["body"], {"height": 164, "inseam": 62.1})
        self.assertFalse(frozen["values"])
        self.assertEqual(frozen["after"], frozen["before"])
        for bad in ({"height": -2}, {"unknown": 2}, {"armSpan": float("inf")}):
            with self.assertRaises(Problem):
                solve(self.full, {}, [], bad)
