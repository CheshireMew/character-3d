"""Read the existing CC0 reference in memory. Do not build or modify any assets."""
from dataclasses import replace
from pathlib import Path
import sqlite3
import unittest

from PIL import ImageChops

from . import designer_masks as masks
from .geometry import Problem
from .project import Project


SICK = Path(__file__).resolve().parents[1] / "artifacts/form3d-bases/sick-fit.f3d"


@unittest.skipUnless(SICK.is_file(), "Sick 基础工程未在本地准备")
class SickMasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        project = Project(":memory:")
        source = sqlite3.connect(SICK.as_uri()+"?mode=ro&immutable=1", uri=True)
        try:
            source.backup(project.connect(create=True))
            cls.scene = project.scene(0)
        finally:
            source.close()
            project.close()

    def test_supported_regions_and_mutable_results(self):
        schema = masks.catalog(self.scene)
        self.assertEqual(set(schema), {"face", "body", "top", "skirt", "socks"})
        for name, rows in schema.items():
            for row in rows:
                img = masks.mask(self.scene[name], row["id"], (512, 512))
                self.assertEqual(img.mode, "L")
                self.assertIsNotNone(img.getbbox(), (name, row))
        p = self.scene["face"]
        left = masks.mask(p, "irisLeft", (512, 512))
        right = masks.mask(p, "irisRight", (512, 512))
        both = masks.mask(p, "iris", (512, 512))
        self.assertIsNone(ImageChops.difference(both, ImageChops.lighter(left, right)).getbbox())
        self.assertLess(left.getbbox()[2], right.getbbox()[0])
        both.paste(0, (0, 0, 512, 512))
        self.assertIsNotNone(masks.mask(p, "iris", (512, 512)).getbbox())

    def test_real_uv_locations_and_unsupported_replacement(self):
        # Samples from the centres of the visible atlas fragments.
        def sample(part, region, u, v):
            return masks.mask(self.scene[part], region, (740, 740)).getpixel((u, v))
        for group, x, y in (("irisLeft", 97, 130), ("irisRight", 640, 130), ("pupil", 105, 290),
                            ("lips", 370, 284), ("blush", 427, 244), ("skin", 370, 185)):
            self.assertGreater(sample("face", group, x, y), 175, group)
        self.assertEqual(sample("face", "skin", 97, 130), 0)
        self.assertEqual(sample("face", "blush", 370, 244), 0)
        self.assertGreater(sample("body", "nails", 295, 515), 200)
        self.assertEqual(sample("body", "skin", 295, 515), 0)
        other = replace(self.scene["face"], origin={"kind": "head"})
        self.assertEqual(masks.catalog({"head": other}), {})
        with self.assertRaises(Problem):
            masks.mask(other, "iris", (512, 512))
