"""Run with python -B -m unittest discover -s tests -p test_pixel_compare.py."""
import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from scripts.pixel_compare import compare, lab, mask_spec
from scripts.commands import validate

ROOT = Path(__file__).resolve().parents[1]


class PixelComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = ROOT / "artifacts" / ".temp"
        tmp.mkdir(exist_ok=True, parents=True)
        cls.work = Path(tempfile.mkdtemp(prefix="pixel-test-",dir=tmp))
        ref = np.zeros((44,64,4), np.uint8)
        ref[8:36,10:45] = [115,70,50,255]
        cls.a = cls.work/"reference.png"
        cls.b = cls.work/"shift.png"
        cls.c = cls.work/"tint.png"
        Image.fromarray(ref).save(cls.a)
        Image.fromarray(np.roll(ref,5,axis=1)).save(cls.b)
        ref[10:34,12:43,0] += 12
        Image.fromarray(ref).save(cls.c)

    def test_known_shift_and_registration(self):
        out = self.work/"native"
        raw = compare(self.a,self.b,out)
        validate("pixel-compare",raw)
        row = raw["overall"]
        self.assertEqual(row["reference_only_px"],140)
        self.assertEqual(row["model_only_px"],140)
        self.assertEqual(row["reference_edges"]["max_px"],5)
        self.assertEqual(row["model_edges"]["max_px"],5)
        self.assertEqual(row["color"]["mean_de"],0)
        with self.assertRaises(FileExistsError):
            compare(self.a,self.b,out)
        fix = compare(self.a,self.b,self.work/"aligned",
                      {"anchors":{"one":[[10,8],[15,8]],"two":[[44,35],[49,35]]}})
        self.assertEqual(fix["overall"]["model_edges"]["max_px"],0)
        self.assertEqual(fix["overall"]["color"]["identical_px"],980)
        self.assertEqual(fix["overall"]["valid_px"],44*59)
        self.assertTrue(fix["registration"]["two_points_only"])

    def test_delta_coverage_and_portable_output(self):
        out = self.work/"tint"
        mask = np.zeros((44,64),np.uint8)
        mask[14:28,18:34] = 255
        Image.fromarray(mask).save(self.work/"part.png")
        config = self.work/"regions.json"
        config.write_text(json.dumps(dict(title="</script>",regions={
            "part":{"reference_mask":"part.png","model_mask":"part.png"},
            "空":{"box":[50,5,60,20]}}, ignore=[[[21,20],[26,20],[26,23],[21,23]]])),
            encoding="utf-8")
        report = compare(self.a,self.c,out,config)
        self.assertEqual(report["regions"]["part"]["color"]["pixels"],16*14-6*4)
        self.assertEqual(report["regions"]["part"]["interior"]["mean_rgb_delta"],[12.,0.,0.])
        self.assertIsNone(report["regions"]["空"]["color"]["mean_de"])
        self.assertGreater(report["regions"]["part"]["color"]["mean_de"],0)
        self.assertEqual(len(report["files"]),5)
        for name in report["files"]:
            with Image.open(out/name) as im:
                self.assertEqual(im.size,(64,44))
        html = Path(report["viewer"]).read_text(encoding="utf-8")
        self.assertNotIn("__PIXEL_DATA__",html)
        self.assertEqual(html.lower().count("</script>"),2)
        self.assertNotIn(str(self.work),html)

    def test_color_space_and_masks(self):
        expected = [[0,0,0],[100,0,0],[53.2408,80.0925,67.2032]]
        np.testing.assert_allclose(lab(np.array([[0,0,0],[255,255,255],[255,0,0]])),expected,atol=.001)
        gray = np.full((10,10,3),180,np.uint8)
        gray[3:8,3:8]=10
        gray[5,5]=180
        mask,_ = mask_spec({"background":[[0,180,180,180]],"sides":["top"],"distance":2},
                           gray,np.full((10,10),255),self.work)
        self.assertEqual(int(mask.sum()),25)
        self.assertTrue(mask[5,5])

    def test_invalid_profiles_do_not_write(self):
        out = self.work/"bad"
        for spec in ({"anchors":{"A":[[1,1],[2,2]]}}, {"edge_margin_px":-1},
                     {"regions":{"bad":{"box":[0,0,65,44]}}}, {"edgeThresh":3}):
            with self.assertRaises(ValueError):
                compare(self.a,self.b,out,spec)
        Image.new("RGB",(66,55)).save(self.work/"other.png")
        with self.assertRaisesRegex(ValueError,"大小不同"):
            compare(self.a,self.work/"other.png",out)
        self.assertFalse(out.exists())
