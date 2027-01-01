"""Regression checks for rooted hair edits, without a Blender or library dependency."""

from dataclasses import replace
import unittest

import numpy as np
from scipy.sparse.csgraph import connected_components

from .designer_hair import controls, deform, native_sources
from .geometry import Part, Problem
from .project import Project


class DesignerHairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = Project(":memory:")
        cls.addClassCleanup(db.close)
        db.create(native_sources())
        cls.scene = db.scene(0)
        cls.sliders = controls(cls.scene)

    def test_native_portrait_and_defaults(self):
        self.assertEqual(self.scene["head"].origin["kind"], "head")
        for name in ("head.iris.L", "head.iris.R", "body", "top", "scalp", "hair.front", "hair.back"):
            self.assertIn(name, self.scene)
        defaults = {c["id"]: c["default"] for c in self.sliders}
        self.assertEqual(set(defaults), {"hair.volume", "hair.width", "hair.bangsLength",
                                         "hair.bangsSweep", "hair.backLength", "hair.tipCurl"})
        initial = deform(self.scene, {**defaults, "eyes.size": 30})
        self.assertIsNot(initial, self.scene)
        self.assertTrue(all(initial[n] is p for n, p in self.scene.items()))
        with self.assertRaises(Problem):
            deform(self.scene, {"hair.tipCurl": 150})

    def test_repeatable_edits_and_layer_isolation(self):
        args = {"hair.bangsLength": 86, "hair.bangsSweep": 35}
        shorter = deform(self.scene, args)
        longer = deform(self.scene, {"hair.backLength": 119})
        self.assertIs(shorter["hair.back"], self.scene["hair.back"])
        self.assertIs(longer["hair.front"], self.scene["hair.front"])
        self.assertLess(longer["hair.back"].bounds[0, 2], self.scene["hair.back"].bounds[0, 2])
        self.assertGreater(shorter["hair.front"].bounds[0, 2], self.scene["hair.front"].bounds[0, 2])
        np.testing.assert_array_equal(deform(self.scene, args)["hair.front"].v, shorter["hair.front"].v)

    def test_extremes_preserve_roots_faces_and_visible_irises(self):
        for setting in ("min", "max"):
            changed = deform(self.scene, {c["id"]: c[setting] for c in self.sliders})
            self.assertIs(changed["scalp"], self.scene["scalp"])
            for name in ("hair.front", "hair.back"):
                before, after = self.scene[name], changed[name]
                count, island = connected_components(before.graph, directed=False)
                for i in range(count):
                    indices = np.flatnonzero(island == i)
                    z = before.v[indices, 2]
                    roots = indices[z >= z.max() - .1 * np.ptp(z)]
                    np.testing.assert_array_equal(after.v[roots], before.v[roots])
                self.assertIs(after.f, before.f)
                self.assertIs(after.art, before.art)

                def normals(p):
                    a, b, c = p.v[p.f].transpose(1, 0, 2)
                    return np.cross(b - a, c - a)

                self.assertTrue(np.all((normals(after) * normals(before)).sum(axis=1) > 0))
                for side in ("L", "R"):
                    x, y, z = changed["head.iris." + side].bounds.mean(0)
                    for dx in (-7, 0, 7):
                        hits = after.hits(np.array([x + dx, -200., z]), np.array([0., 1., 0.]))
                        self.assertFalse(any(hit["point_mm"][1] < y for hit in hits))

    def test_bound_sheet_metadata_and_unsupported_guides(self):
        v = np.array([[10., 0., 80.], [20., 0., 80.], [14., 0., 0.], [19., 0., 0.]])
        f = np.array([[0, 2, 3], [0, 3, 1]])
        p = Part("hair.back", v, f, origin={"kind": "base", "version": "sick"},
                 skin=np.tile([0., 0., 0., 0., 1., 0., 0., 0.], (4, 1)), source_ids=np.arange(4),
                 texture=np.arange(4, dtype="u1"), corners=np.zeros((2, 3, 2)), art=np.ones((4, 6)))
        result = deform({p.name: p}, {"hair.backLength": 115, "hair.tipCurl": 50})
        self.assertIsNot(result[p.name], p)
        for field in ("skin", "texture", "corners", "art", "source_ids", "origin"):
            self.assertIs(getattr(result[p.name], field), getattr(p, field))
        for excluded in (replace(p, locked=True), replace(p, guide=np.zeros((2, 7)))):
            scene = {p.name: excluded}
            self.assertEqual(controls(scene), [])
            self.assertIs(deform(scene, {"hair.width": 120})[p.name], excluded)
