"""Checks for measured coverage and the Blender delivery commands."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.reference_overlay import compare, coverage, tolerance

ROOT = Path(__file__).resolve().parents[1]


class CoverageTests(unittest.TestCase):
    def test_partial_is_not_full_and_threshold_is_local(self):
        sample = compare([0j,100+0j], [0j,100+10j], 5)
        self.assertEqual(sample["over_arc_percent"], [[51,100]])
        self.assertEqual(sample["over_samples"], 50)
        self.assertEqual(sample["p95_px"], 9.5)
        curves = dict(jaw={"difference":sample}, ear={})
        marks = dict(clip={"actual":[1,1],"over":True}, pupil={})
        info = coverage(curves,marks)
        self.assertEqual(info, dict(status="partial", measured=2, total=4, unmeasured_curves=["ear"],
                                    unmeasured_marks=["pupil"], over_curves=["jaw"], over_marks=["clip"]))
        self.assertEqual(coverage({"edge":{}},{})["status"], "unmeasured")
        self.assertEqual(coverage({},{"clip":marks["clip"]})["status"], "complete")
        self.assertNotIn("over_samples",compare([0j,10j], [1j,11j]))
        for bad in (True, float("inf"), -1, "3"):
            with self.assertRaises(ValueError):
                tolerance(bad)


class DeliveryTests(unittest.TestCase):
    def test_transfer_records_and_dependency(self):
        from scripts.blend_delivery import run
        settings = ROOT / "local.json"
        if not settings.exists():
            self.skipTest("Requires local Blender configuration")
        exe = json.loads(settings.read_text(encoding="utf-8-sig")).get("blender")
        if not exe or not Path(exe).is_file():
            self.skipTest("Requires Blender")
        temp = ROOT / "artifacts" / ".temp"
        temp.mkdir(parents=True,exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="delivery-test-",dir=temp))
        subprocess.run([exe, "-b", "--factory-startup","--disable-autoexec","--python-exit-code","1",
                        "--python", str(Path(__file__).with_name("delivery_fixture.py")), "--", str(work)],
                       check=True, timeout=60, capture_output=True)
        src = work / "embedded.blend"
        with self.assertRaises(FileExistsError):
            run("blend-clean",src,out=src)
        result = run("blend-clean",src,out=work/"shared.blend")
        self.assertTrue(result["verified"])
        self.assertEqual(result["cleared"],dict(weak_records=1,packed_path_fields=2))
        after = result["review"]
        self.assertEqual(after["paths"]["packed_images"],1)
        self.assertEqual(after["paths"]["packed_path_fields"],0)
        self.assertEqual(after["inventory"]["actions"],1)
        self.assertEqual(run("blend-review",src)["paths"]["weak_records"],1)
        dep = work / "external.blend"
        self.assertIn("absent.png",run("blend-review",dep)["paths"]["missing"])
        out = work / "blocked.blend"
        with self.assertRaisesRegex(ValueError, "外链"):
            run("blend-clean",dep,out=out)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
