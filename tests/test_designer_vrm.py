"""In-memory VRM checks. The native template needs no external model or runtime."""
import unittest

import numpy as np
from scipy.spatial import cKDTree

from form3d import delivery, designer_face, designer_recipe, designer_vrm, performance
from form3d.designer_web import build_glb
from form3d.geometry import Problem
from form3d.project import Project


META = dict(name="原生测试角色", authors=["Form3D"], version="1.0")


class DesignerVRMTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = Project(":memory:")
        cls.addClassCleanup(db.close)
        db.create(designer_face.full_sources())
        cls.scene, cls.design = designer_recipe.rebuild(
            db.scene(0), db.design(0), {}, {
                "strands": {"preset": "pony"},
                "wardrobe": {"shoes": {"style": "mary"}},
                "motion": {"expressions": {"眨眼微笑": {"head.smile": .72, "head.blink": 1.}}},
            })
        cls.raw = build_glb(db, 0, cls.scene, design=cls.design, draft=True)
        cls.vrm = delivery.decode(designer_vrm.avatar(cls.raw, cls.scene, cls.design, META))
        cls.doc = cls.vrm.d
        cls.root = cls.doc["extensions"]["VRMC_vrm"]

    def vertices(self, name):
        mesh = next(m for m in self.doc["meshes"] if m["name"] == name)
        return self.vrm.values(mesh["primitives"][0]["attributes"]["POSITION"], 3)

    def test_ground_finger_directions_and_bind_pose(self):
        joints = self.root["humanoid"]["humanBones"]
        self.assertEqual(len(joints), 47)
        self.assertEqual(self.root["specVersion"], "1.0")
        self.assertEqual(self.root["meta"]["authors"], META["authors"])
        self.assertEqual(self.root["meta"]["licenseUrl"], "https://vrm.dev/licenses/1.0/")
        self.assertEqual(self.root["lookAt"]["type"], "expression")
        self.assertAlmostEqual(float(self.vertices("wear.shoes.sole")[:, 1].min()), 0., places=6)
        bind = self.vrm.values(self.doc["skins"][0]["inverseBindMatrices"], 16)
        xyz = -bind[:, 12:15]
        for i, n in enumerate(self.doc["nodes"][:len(xyz)]):
            for child in n.get("children", []):
                np.testing.assert_allclose(xyz[child] - xyz[i], self.doc["nodes"][child]["translation"],
                                           atol=2.e-7)
        for side, sign in (("left", 1.), ("right", -1.)):
            def bone(name):
                return xyz[joints[side + name]["node"]]
            np.testing.assert_allclose(bone("Hand")[1:], bone("UpperArm")[1:], atol=1.e-6)
            self.assertGreater(sign * bone("Hand")[0], .4)
            for digit in ("Index", "Middle", "Ring", "Little"):
                np.testing.assert_allclose(bone(digit + "Distal")[1:], bone(digit + "Proximal")[1:], atol=1.e-6)
            diagonal = bone("ThumbDistal") - bone("ThumbMetacarpal")
            np.testing.assert_allclose(diagonal, diagonal[2] * np.array([sign, 0., 1.]), atol=1.e-6)
            hand = self.vertices("body_" + side.title())
            self.assertGreaterEqual(int((cKDTree(self.vertices("body")).query(hand)[0] < 1.e-6).sum()), 36)

    def test_expressions_springs_and_vertex_color_fallback(self):
        expressions = self.root["expressions"]
        self.assertTrue({"aa", "ih", "ou", "ee", "oh", "blinkLeft", "blinkRight", "blink", "happy",
                         "surprised", "lookLeft", "lookRight", "lookUp", "lookDown"} <= expressions["preset"].keys())
        mixed = expressions["custom"]["眨眼微笑"]["morphTargetBinds"]
        self.assertEqual({link["weight"] for link in mixed}, {.72, 1.})
        for link in mixed:
            mesh = self.doc["nodes"][link["node"]]["mesh"]
            self.assertLess(link["index"], len(self.doc["meshes"][mesh]["primitives"][0]["targets"]))
        spring = self.doc["extensions"]["VRMC_springBone"]
        self.assertEqual(len(spring["colliders"]), 2)
        self.assertEqual(len(spring["springs"]), 4)
        self.assertEqual(len(spring["colliderGroups"]), 1)
        for chain in spring["springs"]:
            self.assertEqual(len(chain["joints"]), 5)
            self.assertEqual(set(chain["joints"][-1]), {"node"})
            for parent, child in zip(chain["joints"], chain["joints"][1:]):
                self.assertIn(child["node"], self.doc["nodes"][parent["node"]]["children"])
                self.assertEqual(parent["gravityDir"], [0., -1., 0.])
                self.assertGreater(parent["hitRadius"], 0.)
        self.assertIn("VRMC_materials_mtoon", self.doc["extensionsUsed"])
        material = next(m for m in self.doc["materials"] if m["name"] == "hair.strand.P1")
        self.assertNotIn("VRMC_materials_mtoon", material.get("extensions", {}))

    def test_source_is_unchanged_and_metadata_is_checked(self):
        self.assertNotIn("VRMC_vrm", delivery.decode(self.raw).d.get("extensions", {}))
        self.assertNotIn("VRMC_vrm", self.design)
        source = performance.skeleton(self.scene)
        hand = next(b for b in source if b["name"] == "body_Left_index_0")
        self.assertGreater(abs(hand["head_mm"][2] - 1232.), 20.)
        for info in (dict(name="", authors=["A"]), dict(name="A", authors=[]), dict(name="A", authors="B")):
            with self.assertRaises(Problem):
                designer_vrm.avatar(self.raw, self.scene, self.design, info)
        with self.assertRaises(Problem):
            designer_vrm.avatar(self.raw, {}, {}, META)

    def test_permission_defaults_and_explicit_choices(self):
        values = dict(avatarPermission="onlySeparatelyLicensedPerson", commercialUsage="personalProfit",
                      allowRedistribution=False, modification="allowModificationRedistribution",
                      creditNotation="unnecessary")
        self.assertFalse(values.keys() & self.root["meta"].keys())
        configured = designer_vrm.avatar(self.raw, self.scene, self.design, dict(META, **values))
        meta = delivery.decode(configured).d["extensions"]["VRMC_vrm"]["meta"]
        self.assertEqual({key: meta[key] for key in values}, values)
        self.assertIs(meta["allowRedistribution"], False)
        for key in values:
            invalid = 1 if key == "allowRedistribution" else "unknown"
            with self.assertRaises(Problem):
                designer_vrm.avatar(self.raw, self.scene, self.design, {**META, key: invalid})


if __name__ == "__main__":
    unittest.main()
