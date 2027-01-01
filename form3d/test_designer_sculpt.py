"""Brush, region protection and shape-key composition on actual Designer geometry."""

from dataclasses import replace
import unittest

import numpy as np

from . import bases, designer_face, designer_sculpt as sculpt
from .designer_hair import native_sources
from .geometry import Problem
from .sources import build


class DesignerSculptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = build(native_sources())

    def test_shared_rings_and_painted_mask(self):
        head = self.scene["head"]
        ids = next(r["seams"] for r in sculpt.catalog(self.scene)["parts"] if r["name"] == "head")
        self.assertTrue(set(head.origin["rings"]["neck"]) <= set(ids))
        index = int(np.argmin(np.linalg.norm(head.v - [40, -72, -45], axis=1)))
        offsets = [[i, .05, 0, 0] for i in ids] + [[index, 0, .1, 0]]
        layer = dict(id="edit", part="head", deltas=offsets)
        result = sculpt.apply(self.scene, dict(targets=[layer]))
        np.testing.assert_array_equal(result["head"].v[ids], head.v[ids])
        self.assertAlmostEqual(result["head"].v[index, 1] - head.v[index, 1], .1)
        masked = dict(layer, protected=[index], feather=3)
        self.assertIs(sculpt.apply(self.scene, dict(targets=[masked]))["head"], head)
        with self.assertRaises(Problem):
            sculpt.apply(dict(self.scene, head=replace(head, locked=True)), dict(targets=[layer]))
        with self.assertRaises(Problem):
            sculpt.apply(self.scene, dict(targets=[dict(layer, protected=[len(head.v)])]))

    def test_nested_correction_strengths_and_cycle(self):
        head = self.scene["head"]
        i = int(np.argmin(np.linalg.norm(head.v - [35, -81, -35], axis=1)))
        a = dict(id="A", part="head", weight=50)
        b = dict(id="B", part="head", weight=80, drivers=["A"])
        c = dict(id="C", part="head", weight=75, drivers=["B"], deltas=[[i, 0, -.1, 0]])
        result = sculpt.apply(self.scene, dict(targets=[c, b, a]))
        self.assertAlmostEqual(result["head"].v[i, 1] - head.v[i, 1], -.03)
        off = sculpt.apply(self.scene, dict(targets=[c, b, dict(a, enabled=False)]))
        self.assertIs(off["head"], head)
        with self.assertRaises(Problem) as err:
            sculpt.apply(self.scene, dict(targets=[c, b, dict(a, drivers=["C"])]))
        self.assertEqual(err.exception.code, "cycle")

    @unittest.skipUnless((bases.LIBRARY / "sick.blend").exists(), "requires local Sick")
    def test_dense_cheek_mirror_and_protected_target_round_trip(self):
        baseline = build([designer_face.sick_source()])
        values = next(t["values"] for t in designer_face.presets(baseline) if t["id"] == "nocturne")
        source = designer_face.deform(baseline, values)
        face = source["face"]
        # Thin triangles near the lower cheek are sensitive to an unconstrained
        # one-ring average. Exercise every brush in that neighborhood.
        point = int(np.argmin(np.linalg.norm(face.v - [-20, -86, 1115], axis=1)))
        stroke = dict(vertex=point, radius=22, mirror=True, strength=.38, delta=[1, -.2, 0])
        layer = dict(id="cheek", part="face", count=len(face.v))
        for mode in sculpt.catalog(source)["modes"]:
            item = dict(layer, strokes=[dict(stroke, mode=mode)])
            delta = sculpt.apply(source, {"targets": [item]})["face"].v - face.v
            for sign in (-1, 1):
                self.assertGreater(np.abs(delta[sign * face.v[:, 0] > 0]).max(), .01, mode)
        masked = dict(layer, strokes=[dict(stroke, mode=mode, strength=.12) for mode in sculpt._MODES],
                      protected=[point], feather=5)
        recipe = dict(targets=[masked])
        edited = sculpt.apply(source, recipe)["face"]
        np.testing.assert_array_equal(edited.v[point], face.v[point])
        sparse = sculpt.sparse(baseline, {**values, "body.scale": 125}, {"sculpt": recipe}, "cheek")
        self.assertNotIn(point, [d[0] for d in sparse["deltas"]])
        imported = sculpt.apply(source, {"targets": [dict(sparse, id="imported")]})["face"]
        np.testing.assert_allclose(imported.v, edited.v, atol=1.e-6)
