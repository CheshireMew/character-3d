"""In-memory wardrobe contract, fit and skinned delivery tests."""

from dataclasses import replace
from copy import deepcopy
import json
import unittest

import numpy as np

from . import delivery, designer_api, designer_recipe, designer_wardrobe as wardrobe, playcheck, rig
from .geometry import Problem
from .performance import pose_scene
from .project import Project


def baseline(key):
    db = Project(":memory:")
    try:
        designer_api.create(db, key)
        return db.scene(0), db.design(0)
    finally:
        db.close()


class WardrobeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.full, cls.design = baseline("full")

    def test_compatible_choices_and_no_mutation(self):
        native, _ = baseline("native")
        schema = wardrobe.catalog(native)
        self.assertEqual(schema["template"], "native")
        self.assertEqual(
            set(s["id"] for s in schema["slots"]), {"top", "cape", "bow", "brooch", "pin", "ears"}
        )
        self.assertEqual(wardrobe.apply(native, {}), native)
        cfg = {"pin": {"style": "flower", "side": "both", "x": -8}, "brooch": {"style": "star"}}
        changed = wardrobe.apply(native, cfg)
        self.assertTrue({"wear.pin.L", "wear.pin.R", "wear.brooch"} <= changed.keys())
        self.assertIs(changed["top"], native["top"])
        self.assertNotIn("wear.brooch", native)
        self.assertNotIn("top.clasp", changed)
        self.assertNotIn("color", cfg["pin"])
        for invalid in (
            {"skirt": {"style": "pleats"}},
            {"ears": {"style": "cat", "size": True}},
            {"pin": {"style": "star", "angle": 200}},
            {"top": {"style": "coat", "color": "red"}},
        ):
            with self.assertRaises(Problem):
                wardrobe.apply(native, invalid)
        with self.assertRaises(Problem) as error:
            wardrobe.apply(dict(native, top=replace(native["top"], locked=True)), {"top": {"style": "knit"}})
        self.assertEqual(error.exception.code, "locked")

    def test_single_piece_reflows_hem_and_preserves_rest(self):
        cfg = {"skirt": {"style": "tiered", "pleats": 24, "back": 85, "ruffle": 20, "flare": 100}}
        worn = wardrobe.apply(self.full, cfg)
        self.assertIs(worn["top"], self.full["top"])
        self.assertIs(worn["socks"], self.full["socks"])
        self.assertIn("wear.skirt.tier.ruffle", worn)
        self.assertIsNot(worn["wear.top.hem"], self.full["wear.top.hem"])
        self.assertLess(worn["skirt"].bounds[0, 2], self.full["skirt"].bounds[0, 2])
        repeated = wardrobe.apply(self.full, cfg)
        np.testing.assert_array_equal(repeated["skirt"].v, worn["skirt"].v)
        self.assertTrue(self.full["skirt"].origin["_default_outfit"])

    def test_shape_pose_and_skinned_glb(self):
        cfg = wardrobe.catalog(self.full)["presets"][2]["config"]
        current, design = designer_recipe.rebuild(
            self.full, self.design, {"body.height": 50, "body.armLength": 35}, {"wardrobe": cfg}
        )
        self.assertGreater(current["top"].bounds[1, 2], self.full["top"].bounds[1, 2])
        self.assertNotIn("wear.top.buttons", current)
        for p in current.values():
            if (p.origin or {}).get("kind") != "designer_wear":
                continue
            self.assertIsNotNone(p.skin, p.name)
            np.testing.assert_allclose(p.skin[:, 4:].sum(1), 1.0, atol=1e-6)
        moved = pose_scene(
            current,
            design,
            {
                "rotate": {
                    "body_head": [0.0, 0.0, 25.0],
                    "body_LeftUpperLeg": [-19.0, 0.0, 0.0],
                    "body_LeftLowerArm": [0.0, -20.0, 0.0],
                }
            },
        )
        for n in ("wear.ears", "wear.pin.R", "wear.top.cuffs", "wear.skirt.ruffle"):
            self.assertGreater(np.abs(moved[n].v - current[n].v).max(), 1.0, n)
        # One raised leg should pull the hem up smoothly across the midline.
        trim = moved["wear.skirt.trim"]
        edge = trim.f[:, :2]
        self.assertLess(np.abs(np.diff(trim.v[edge, 2], axis=1)).max(), 20.0)
        np.testing.assert_allclose(moved["wear.tail"].v, current["wear.tail"].v, atol=1.0e-5)
        parts, mapping, _ = delivery.prepare(current, design, {}, None)
        glb = delivery.decode(rig.model(parts, design, source=current, mapping=mapping))
        playcheck.verify(glb, parts, current, design, mapping, None)

    def test_editable_layers_roundtrip_and_independent_fabric(self):
        outfit = {
            "layers": [
                dict(id="inner", slot="skirt", style="bell", color="#664f97", length=216, ruffle=0),
                dict(
                    id="outer",
                    slot="skirt",
                    style="train",
                    color="#1a1831",
                    length=520,
                    fabric="tulle",
                    opacity=55,
                    trimOpacity=80,
                    edging="stars",
                    ruffle=0,
                ),
                dict(id="top2", slot="top", style="coat", fabric="satin", label="礼服"),
                dict(id="cape1", slot="cape", style="sailor"),
                dict(id="cape2", slot="cape", style="mantilla", enabled=False),
            ]
        }
        old = deepcopy(outfit)
        worn = wardrobe.apply(self.full, outfit)
        self.assertEqual(old, outfit)
        self.assertIs(worn["skirt"], self.full["skirt"])
        self.assertNotIn("wear.layer.cape2", worn)
        self.assertEqual(worn["wear.layer.inner"].color, "#664f97")
        outer = worn["wear.layer.outer"]
        self.assertEqual(outer.origin["alpha"], "BLEND")
        self.assertAlmostEqual(outer.origin["opacity"], 0.55)
        self.assertAlmostEqual(worn["wear.layer.outer.trim"].origin["opacity"], 0.8)
        self.assertNotEqual(outer.origin["_rough"], worn["wear.layer.top2"].origin["_rough"])
        self.assertEqual(set(outer.origin["_wardrobe"]["anchors"]), {"front", "back", "left", "right"})
        for index, scale in outer.origin["_wardrobe"]["anchors"].values():
            self.assertTrue(0 <= index < len(outer.v) and scale > 0)
        imported = json.loads(json.dumps(outfit))
        imported["layers"][-1]["enabled"] = True
        imported["layers"][1].update(
            left=65,
            sections=[
                {"at": 0},
                {"at": 54, "width": 134, "radii": [2, 0, 10, 20, 35, 0, 0, 0]},
                {"at": 100, "x": 24},
            ],
        )
        changed = wardrobe.apply(self.full, imported)
        self.assertIn("wear.layer.cape2", changed)
        np.testing.assert_array_equal(worn["wear.layer.inner"].v, changed["wear.layer.inner"].v)
        self.assertGreater(np.abs(outer.v - changed["wear.layer.outer"].v).max(), 40.0)

    def test_malformed_patterns_leave_base_unchanged(self):
        layer = dict(id="test", slot="top", style="sleeves")
        for rows in (
            [{"at": 0}],
            [{"at": 1}, {"at": 100}],
            [{"at": 0}, {"at": 1}, {"at": 100}],
            [{"at": 0}, {"at": 100, "radii": [1, 2]}],
            [{"at": 0}, {"at": 100, "x": 62}],
            [{"at": 0}, {"at": 100, "depth": True}],
        ):
            with self.assertRaises(Problem):
                wardrobe.apply(self.full, {"layers": [dict(layer, sections=rows)]})
        for rows in (
            [layer, layer],
            [dict(layer, id="a.b")],
            [dict(layer, opacity=0)],
            [dict(layer, slot="shoes")],
            [dict(layer, enabled=1)],
            [dict(layer, id=str(i)) for i in range(13)],
        ):
            with self.assertRaises(Problem):
                wardrobe.apply(self.full, {"layers": rows})
        self.assertFalse(any(p.startswith("wear.layer.") for p in self.full))

    def test_pin_uses_full_crescent_width(self):
        from .designer_wardrobe_items import _ornament, _pin_clearance
        from .geometry import Part

        # A narrow lock crossing the left edge misses the centre ray.
        lock = Part(
            "hair.lock",
            np.array([[-19.0, -9.0, -6.0], [-4.0, -9.0, 0.0], [-19.0, -9.0, 6.0]]),
            np.array([[0, 1, 2]]),
            "#212331",
        )
        piece = _ornament("pendant")
        offset = _pin_clearance([lock], piece, 1.0)
        self.assertGreater(offset, 10.0)
        fitted = [(v - [0.0, offset, 0.0], f) for v, f in piece]
        self.assertLess(_pin_clearance([lock], fitted, 1.0), 1.0e-6)

    def test_nocturne_pose_and_named_assets(self):
        from .designer_motion import fashion_pose
        from .performance import skeleton

        entries = wardrobe.catalog(self.full)["presets"]
        cfg = next(row["config"] for row in entries if row["id"] == "nocturne")
        scene, design = designer_recipe.rebuild(
            self.full, self.design, {"body.scale": 112.0, "body.armLength": -24}, {"wardrobe": cfg}
        )
        required = {
            "wear.layer.sleeve",
            "wear.layer.sleeve.cuffs",
            "wear.layer.mantle.badge",
            "wear.layer.lining",
            "wear.layer.train",
            "wear.layer.train.edges",
            "wear.skirt.ruffle",
            "wear.ears.tuft",
            "wear.pin.R",
            "wear.belt.chain",
            "wear.socks.bands",
            "wear.shoes.gem",
            "wear.shoes.sole",
            "wear.brooch.pupil",
        }
        self.assertTrue(required <= scene.keys())
        bones = [b["name"] for b in skeleton(scene)]
        moved = pose_scene(scene, design, fashion_pose(bones, True))
        for name in required:
            mesh = moved[name]
            self.assertTrue(np.isfinite(mesh.v).all(), name)
            np.testing.assert_allclose(mesh.skin[:, 4:].sum(1), 1.0, atol=1.0e-6)
        for name in ("wear.layer.sleeve.cuffs", "wear.ears.tuft", "wear.pin.R"):
            self.assertGreater(np.abs(moved[name].v - scene[name].v).max(), 5.0, name)
