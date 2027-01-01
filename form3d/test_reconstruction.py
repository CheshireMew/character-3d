"""Small public-session regressions. No character files or writes required."""

import json
import unittest
from io import BytesIO
from unittest.mock import patch

import numpy as np

from .appearance import assess, decoded_parts
from .delivery import decode
from .rig import model
from .session import Session
from .test_engine import sheet


class Reconstruction(unittest.TestCase):
    def test_independent_fit_and_required_channels(self):
        # A different character with no adapter, weights, UV or source model.
        desc = {
            "key": "bow",
            "group": "accessory",
            "type": "loft",
            "n": 3,
            "res": [4, 6],
            "ring": False,
            "flip": False,
        }
        spec = {"units": "mm", "source": "Costume", "parts": [desc]}
        data = BytesIO()
        grid = np.array(
            [[[0, 0, 1], [1, 0, 2], [2, 0, 1]], [[0, 2, 1], [1, 2, 2], [2, 2, 1]]]
        )
        np.savez(
            data, bow_section=grid, bow_color=np.array([[255, 128, 0]], dtype="uint8")
        )
        data.seek(0)
        with Session() as s, np.load(data, allow_pickle=False) as fitted:
            src = {
                "kind": "measured",
                "path": "costume",
                "adjustments": {"bow": {"offset_mm": [3, 0, 2]}},
            }
            with (
                patch("form3d.measured.stamp", side_effect=lambda p: {"path": str(p)}),
                patch("pathlib.Path.read_text", return_value=json.dumps(spec)),
                patch("form3d.measured.np.load", return_value=fitted) as read,
            ):
                s.execute({"op": "create", "sources": [src]})
                self.assertFalse(read.call_args.kwargs["allow_pickle"])
            p = s.project.scene(0)["bow"]
            np.testing.assert_allclose(p.v[0], [3, -1, 2])
            self.assertFalse(p.has_uv)
            with patch("form3d.rig.output") as write:
                rejected = s.execute(
                    {
                        "op": "rig_export",
                        "out": "unused.glb",
                        "look": {"requires": {"bow": ["uv", "base"]}},
                    }
                )
                write.assert_not_called()
            self.assertEqual(rejected["state"], "fail")
            info = rejected["verification"]["look"]
            self.assertTrue(info["colors_only"])
            self.assertNotIn("uv", info["channels"])
            self.assertEqual(info["issues"][0]["channels"], ["base", "uv"])

    def test_declared_pattern_and_lights_in_build(self):
        src = dict(sheet("cloth", 0, 0), paint={"uv": [[0, 1], [1, 1], [1, 0], [0, 0]]})
        mat = {
            "roughness": 0.65,
            "finish": {"kind": "cloth"},
            "color": [0.4, 0.1, 0.2, 0.7],
            "emissive_factor": [0.05, 0.03, 0.02],
            "pattern": {"kind": "weave", "size": 64, "repeats": [6, 6]},
            "normal_scale": 0.6,
            "occlusion_strength": 0.45,
        }
        design = {
            "materials": {"cloth": mat},
            "lighting": {
                "key": {"direction": [1, 2, 3], "color": "#ffbbcc", "intensity": 2}
            },
        }
        cam = {"view": "front", "size": [112, 112]}
        required = {
            "cloth": [
                "uv",
                "tangents",
                "normal_map",
                "orm",
                "occlusion",
                "blend",
                "finish",
            ],
            "*": ["lighting"],
        }
        delivery = {
            "look": {"requires": required},
            "cameras": [cam],
            "appearance": {"cameras": [cam]},
        }
        with Session() as s:
            built = s.execute(
                {
                    "sources": [src],
                    "design": design,
                    "preview": False,
                    "profile": {"regions": {"cloth": "clothing"}},
                    "delivery": delivery,
                }
            )
            info = built["delivery"]
            self.assertEqual(info["images"], 2)
            self.assertEqual(info["look"]["state"], "measured")
            self.assertEqual(info["appearance"]["state"], "measured")
            self.assertEqual(info["appearance"]["readback"], "glb_buffers")
            self.assertEqual(info["appearance"]["runtime"], "not_rendered")
            self.assertEqual(info["appearance"]["comparisons"], 3)
            parts = s.project.scene(built["rev"])
            gl = decode(model(parts, design, rev=built["rev"]))
            gl.d["materials"][0]["pbrMetallicRoughness"]["baseColorFactor"] = [
                0.9,
                0,
                0,
                1,
            ]
            read = decoded_parts(gl, parts)["cloth"]
            self.assertEqual(read.origin["_color"], [0.9, 0, 0, 1])
            self.assertTrue(read.origin["_decoded"]["_normal"].startswith(b"\x89PNG"))
            del gl.d["meshes"][0]["primitives"][0]["attributes"]["TEXCOORD_0"]
            self.assertEqual(assess(gl.d)["state"], "fail")

    def test_active_scene_and_split_readback(self):
        from dataclasses import replace

        with Session() as s:
            s.execute(
                {"op": "create", "sources": [sheet("pin", 0, 0), sheet("cap", 0, 1)]}
            )
            scene = s.project.scene(0)
            gl = decode(model(scene, {}, rev=0))
            gl.d["scenes"][0]["nodes"] = [0]
            gl.d["materials"][0]["extensions"] = {"KHR_materials_unlit": {}}
            checked = assess(gl.d, {"requires": {"pin": ["lit"]}})
            self.assertEqual(checked["meshes"], 1)
            self.assertEqual(checked["channels"]["unlit"], 1)
            self.assertEqual(checked["state"], "fail")
            p = scene["pin"]
            split = replace(
                p,
                name="piece",
                source_ids=np.arange(len(p.v)),
                origin={"_runtime": True, "mesh": "pin"},
            )
            actual = decoded_parts(gl, {"piece": split})["piece"]
            np.testing.assert_array_equal(actual.f, p.f)
            np.testing.assert_allclose(actual.v, p.v, atol=1.0e-6)

    def test_projection_lash_and_weight(self):
        with Session() as s:
            s.execute(
                {
                    "op": "create",
                    "sources": [sheet("lid", 0, 0), sheet("lash", 0, -0.1)],
                }
            )
            r = s.execute(
                {
                    "op": "translate",
                    "base": 0,
                    "parts": ["lash"],
                    "limit_mm": 1,
                    "delta_mm": [0, -0.2, 0],
                }
            )
            rules = {
                "iris": {
                    "kind": "front",
                    "part": "lash",
                    "vertices": [0, 1],
                    "max_shift_mm": 0,
                },
                "roots": {
                    "kind": "root",
                    "part": "lash",
                    "vertices": [0, 1, 2],
                    "against": "lid",
                    "faces": [0],
                    "max_gap_mm": 0.15,
                },
                "arc": {
                    "kind": "curve",
                    "part": "lash",
                    "vertices": [0, 1, 2],
                    "views": [65.5, "side"],
                    "max_turn_deg": 70,
                },
                "chain": {
                    "kind": "plumb",
                    "pivot": {"part": "lash", "vertices": [2, 3]},
                    "tip": {"part": "lash", "vertices": [0, 1]},
                    "max_tilt_deg": 0,
                },
            }
            result = s.execute(
                {"op": "feature_check", "base": 0, "rev": r["rev"], "checks": rules}
            )
            self.assertEqual(set(result["failed"]), {"roots", "arc"})
            c = result["checks"]
            self.assertAlmostEqual(c["iris"]["depth_mm"], 0.2)
            self.assertAlmostEqual(c["iris"]["shift_mm"], 0.0)
            self.assertAlmostEqual(c["roots"]["gap_mm"], 0.3)
            self.assertEqual(c["arc"]["views"][-1]["collapsed_edges"], [[0, 1]])
            self.assertEqual(c["chain"]["tilt_deg"], 0)
            self.assertEqual(s.project.head, 0)

    def test_build_holds_bad_anchor(self):
        checks = {
            "pin": {
                "kind": "plumb",
                "pivot": {"part": "pin", "vertices": [2]},
                "tip": {"part": "pin", "vertices": [0]},
                "max_tilt_deg": 10,
            }
        }
        with Session() as s:
            r = s.execute(
                {
                    "sources": [sheet("pin", 0, 0)],
                    "feature_check": {"checks": checks},
                    "preview": False,
                    "repair": False,
                    "profile": {"regions": {"pin": "accessory"}},
                }
            )
            self.assertEqual(r["checks"]["features"]["failed"], ["pin"])
            self.assertEqual(r["delivery"]["state"], "blocked")
            self.assertEqual(r["state"], "fail")
