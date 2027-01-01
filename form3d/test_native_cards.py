"""Native geometry, stage identity and read-only guide inspection."""

import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

import numpy as np

from .hair import native
from .session import Session


def sample():
    path = Path(__file__).parent / "examples" / "hair" / "native-cards.json"
    return json.loads(path.read_text(encoding="utf-8"))


def raw():
    return {
        "shape": "triangle",
        "seq": [
            [0, y, 0.002, 0.012, 0.003, 1, 0, 0] for y in (0.07, 0.06, 0.05, 0.04, 0.03)
        ],
        "colors": [[0.1, 0.2, 0.3], [0.4, 0.5, 0.6]],
    }


class NativeCards(unittest.TestCase):
    def test_source_schema_and_exact_upstream_geometry(self):
        from ._vendor.hairdeck.cards import mesh

        item = raw()
        row = {
            "kind": "hairdeck",
            "id": "locks",
            "cards": [item, dict(item, shape="square")],
            "center_mm": [0, 3, 5],
        }
        with Session() as s:
            schema = s.execute({"op": "schema"})
            self.assertIn("hairdeck", schema["sources"])
            self.assertIn("hair_guides", schema["commands"])
            self.assertIn("hairdeck_check", schema["commands"])
            s.execute({"op": "create", "sources": [row]})
            scene = s.project.scene(0)
            for name, kind in (("locks.000", 1), ("locks.001", 0)):
                p = scene[name]
                v, f = mesh.card_mesh_vf(np.asarray(item["seq"]), kind)
                np.testing.assert_array_equal(p.f, f)
                np.testing.assert_allclose(
                    p.v, v[:, [0, 2, 1]] * [1000, -1000, 1000] + [0, 3, 5]
                )
                np.testing.assert_allclose(p.art[:, :2], mesh.card_uv(item["seq"]))
                self.assertTrue(p.locked)
                self.assertFalse(p.origin["constraints"]["solved"])
            self.assertEqual(s.execute({"op": "hairdeck_check"})["state"], "measured")
            p = scene["locks.000"]
            v = p.v.copy()
            # Same centreline, wrong thickness.
            v[1, 1] += 0.2
            self.assertEqual(native.audit({p.name: p.updated(v)})["failed"], [p.name])
            with patch.object(
                native, "backend", side_effect=AssertionError("remeshed")
            ):
                lines = s.execute(
                    {"op": "hair_guides", "mode": "both", "only": [p.name]}
                )
                self.assertEqual(lines["stages"], ["source"])
                self.assertEqual(
                    lines["lines_mm"]["source"][p.name]["center"][0], [0, 1, 75]
                )
                self.assertFalse(
                    s.call({"op": "hair_guides", "stages": ["natural"]})["ok"]
                )

    def test_three_stages_and_svg_do_not_recompute(self):
        with Session() as s:
            s.execute(sample())
            result = s.execute({"op": "hairdeck_check"})
            self.assertFalse(result["failed"])
            projected = result["parts"]["demo.arc"]["projected_edges"]
            self.assertEqual(projected["three"]["usage"], "holdout")
            self.assertEqual(projected["three"]["marks"], 5)
            with patch(
                "form3d.hair.native_groom.solve", side_effect=AssertionError("solved")
            ):
                g = s.execute({"op": "hair_guides", "mode": "both"})
                self.assertEqual(g["stages"], list(native.STAGES))
                self.assertFalse(g["solved"])
                for name, p in s.project.scene(0).items():
                    values = p.origin["constraints"]
                    self.assertTrue(values["solved"])
                    n = values["protected_rings"]
                    self.assertLess(values["crown_surface_shift_mm"], 1e-5)
                    self.assertLess(values["length_change_mm"], 1e-4)
                    self.assertTrue(
                        all(not c["active"] for c in values["contacts"].values())
                    )
                    lines = g["lines_mm"]
                    for key in ("center", "a", "b"):
                        before = np.asarray(lines["combed"][name][key])
                        final = np.asarray(lines["curled"][name][key])
                        np.testing.assert_allclose(before[:n], final[:n], atol=1e-6)
                        self.assertGreater(np.linalg.norm(before[-1] - final[-1]), 0.1)
                out = io.StringIO()
                with (
                    patch.object(Path, "open", return_value=out) as opened,
                    patch.object(out, "close"),
                ):
                    s.execute(
                        {
                            "op": "hair_guides",
                            "only": ["demo.arc"],
                            "views": ["front", "side"],
                            "mode": "edges",
                            "out": "example.svg",
                        }
                    )
                    opened.assert_called_once_with("x", encoding="utf-8")
                    svg = ElementTree.fromstring(out.getvalue())
                    self.assertEqual(len(svg.findall(".//{*}polyline")), 12)
                self.assertEqual(s.project.head, 0)

    def test_withheld_drawing_can_block_delivery_without_moving_the_fit(self):
        q = sample()
        src = q["sources"][0]
        src["locks"] = src["locks"][:1]
        spec = src["locks"][0]
        spec["max_error_px"] = 25
        with Session() as base:
            base.execute(q)
            p = base.project.scene(0)["demo.arc"]
            self.assertFalse(base.execute({"op": "hairdeck_check"})["failed"])
        spec["edge_fit"]["views"]["three"]["tip_px"] = [20, 20]
        with Session() as s:
            r = s.execute(
                {
                    "sources": [src],
                    "preview": False,
                    "repair": False,
                    "delivery": {"appearance": False},
                }
            )
            np.testing.assert_allclose(s.project.scene(0)["demo.arc"].v, p.v, atol=1e-8)
            self.assertEqual(r["state"], "fail")
            self.assertEqual(r["checks"]["hairdeck"]["failed"], ["demo.arc"])
            self.assertEqual(r["delivery"]["state"], "blocked")
            self.assertIn("demo.arc", r["hair"])

    def test_triangle_interior_and_flat_face_difference(self):
        v = np.array([[-2.0, -2, 0.5], [2.0, -2, 0.5], [0.0, 2, 0.5]])
        f = np.array([[0, 1, 2]], dtype=np.int64)
        scalp = {"center_mm": [0, 0, 0], "radii_mm": [1, 1, 1]}
        self.assertAlmostEqual(native.surface_margin(v, f, scalp), -0.5)
        comparison = native.geometry_result(v, np.vstack([f, [0, 0, 1]]), v, f)
        self.assertFalse(comparison["passed"])
        self.assertEqual(comparison["omitted_flat_faces"], 1)
        self.assertFalse(native.geometry_result(v, f, v, f[:, ::-1])["passed"])

    def test_archive_uses_existing_middle_lane_only(self):
        data = np.zeros((3, 1, 3, 8, 3))
        data[:, 0, 1, :, 0] = np.arange(8)
        stream = io.BytesIO()
        np.savez(
            stream,
            stages=native.STAGES,
            guides=["A"],
            groups=["back"],
            origin_mm=[1, 0, 0],
            xyz_mm=data,
        )
        with (
            Session() as s,
            patch(
                "form3d.hair.guide_sheet.np.load",
                return_value=np.load(io.BytesIO(stream.getvalue())),
            ),
        ):
            g = s.execute(
                {"op": "hair_guides", "path": "old.npz", "stages": ["curled"]}
            )
            self.assertEqual(g["lines_mm"]["curled"]["A"]["center"][-1], [8.0, 0, 0])
            self.assertEqual(g["count"], 1)

    def test_no_fallback_for_invalid_formats(self):
        with Session() as s:
            for item in (
                dict(raw(), shape="bevel"),
                dict(raw(), seq=[x[:5] for x in raw()["seq"]]),
                dict(
                    raw(), seq=[[0, y, 0, 0.01, 0.01, 0, 1, 0] for y in (0.1, 0.2, 0.3)]
                ),
            ):
                fault = s.call(
                    {
                        "op": "create",
                        "sources": [{"kind": "hairdeck", "id": "x", "cards": [item]}],
                    }
                )
                self.assertFalse(fault["ok"])
                self.assertEqual(fault["error"]["code"], "invalid")

    def test_rebuild_keeps_group_and_original_revision(self):
        row = {
            "kind": "hairdeck",
            "id": "bank",
            "locked": False,
            "cards": [raw(), raw()],
        }
        with Session() as s:
            s.execute({"op": "create", "sources": [row]})
            request = {"op": "hair_rebuild", "base": 0, "sources": [row]}
            row["cards"].pop()
            self.assertFalse(s.call(request)["ok"])
            row["cards"].append(raw())
            row["cards"][0]["seq"][-1][0] = 0.002
            row["scalp"] = {"center_mm": [0, -2, 50], "radii_mm": [30, 30, 30]}
            self.assertEqual(s.call(request)["error"]["code"], "constraint")
            row.pop("scalp")
            row["locked"] = True
            result = s.execute(request)
            self.assertEqual(result["rev"], 1)
            self.assertEqual(result["hairdeck"]["state"], "measured")
            self.assertEqual(s.project.head, 0)
            for rev, x in ((0, 0), (1, 2)):
                g = s.execute({"op": "hair_guides", "only": ["bank.000"], "rev": rev})
                self.assertAlmostEqual(
                    g["lines_mm"]["source"]["bank.000"]["center"][-1][0], x
                )
            request["base"] = 1
            row["locked"] = False
            self.assertFalse(s.call(request)["ok"])
            self.assertEqual(s.project.head, 0)

    def test_basic_groom_keeps_crown_for_guides_and_requested_fibres(self):
        from .line_groom import Cut, fiber_pass, guide_pass, line_check
        from .rear_lines import fill

        head = {"center": np.zeros(3), "radii": np.array([80.0, 90.0, 100.0])}
        cfg = {
            "samples": 49,
            "material": {},
            "gravity": 0.000012,
            "spacing_mm": 2.6,
            "protect_through": 0.28,
        }
        cuts = [Cut("one", "fringe", 0, 34, 150, 5)]
        cues = np.asarray([[0.2, 0.1, 3.0, 1.1, 44.0, 9.0, 0.02]]).T
        with patch("form3d.line_groom.signals", return_value=cues):
            b, phases, rolls, _, offset = guide_pass(cfg, {}, head, cuts)
        n = b.fixed_count[0]
        self.assertGreater(n, 2)
        np.testing.assert_allclose(rolls[1][0, :n], rolls[2][0, :n])
        center = fiber_pass(cfg, head, cuts, b, phases, rolls, offset)
        self.assertEqual(center.shape, (3, 1, 1, 49, 3))
        with patch("form3d.rear_lines.brush_frames", return_value=(None, rolls)):
            main, extras, _, _ = fill(
                cfg, head, cuts, center, np.array([0]), [], b, np.stack(phases), offset
            )
        self.assertEqual(extras.shape[1], 0)
        np.testing.assert_array_equal(center, main)
        dense = fiber_pass(dict(cfg, bristles=3), head, cuts, b, phases, rolls, offset)
        np.testing.assert_array_equal(center[:, :, 0], dense[:, :, 1])
        np.testing.assert_allclose(dense[1, :, :, :n], dense[2, :, :, :n], atol=1e-7)
        self.assertLess(line_check(head, dense)["length_change_mm"], 1e-4)

    def test_legacy_adapter_stores_only_real_stages(self):
        from .inkdeck import Stroke, build, saved_rails, solve

        head = {"center": np.zeros(3), "radii": np.full(3, 40.0)}
        t = np.linspace(0.0, 1.0, 25)
        p = np.column_stack([15 * t**3, -50 - 5 * np.sin(t * 2), 45 - 95 * t])
        strokes = [
            Stroke(
                "sample", "fringe", p, np.linspace(8.0, 0.15, len(t)), "outer", "F", 9
            )
        ]
        cfg = {"material": {}, "gravity": 0.000012, "spacing_mm": 2.0}
        comb, final, checks, _ = solve(strokes, cfg, head)
        cards = build(strokes, final, head, native.backend())
        edges, drift = saved_rails(strokes, cards, comb, native.backend())
        self.assertEqual(edges.shape, (2, 1, 25, 2, 3))
        self.assertLess(drift, 1e-5)
        self.assertLess(checks["crown_mm"], 1e-5)
