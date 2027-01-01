"""Base selection, UV seams, part attachment and immutable fit proposals."""

import unittest
from unittest.mock import patch

import numpy as np

from . import bases
from .geometry import Part
from .session import Session
from .uv import split_corners


class BaseTests(unittest.TestCase):
    def test_missing_library_has_rebuild_sources(self):
        with patch.object(bases, "LIBRARY", bases.CATALOG / "unavailable"):
            result = bases.select({})
        self.assertFalse(result["matches"])
        self.assertEqual({x["version"] for x in result["excluded"]}, set(bases.PARTS))
        self.assertTrue(
            all("missing_local" in x["reasons"] and x["url"].startswith("https://") for x in result["excluded"])
        )

    @unittest.skipUnless((bases.LIBRARY / "library.json").exists(), "requires local masters")
    def test_shortlist(self):
        with Session() as s:
            select = {"op": "base_select", "role": "head", "requires": ["rig", "vowels"]}
            r = s.execute(dict(select, pixels={"width": 91, "height": 100, "eyes": 36}, max_error=0.05))
            self.assertEqual([x["version"] for x in r["matches"]], ["victoria-head"])
            self.assertEqual(len(r["excluded"]), 2)
            self.assertFalse(s.call(dict(select, pixels={"width": 1, "height": 0}))["ok"])
            ambiguous = s.call({"op": "create", "sources": [{"kind": "base", "select": {"role": "head"}}]})
            self.assertEqual(ambiguous["error"]["code"], "ambiguous")
            self.assertIsNone(s.project.db)
            q = {"role": "assembly", "requires": ["blink", "vowels", "proportion"]}
            self.assertEqual(bases.resolve({"select": q})[1]["version"], "sick")

    def test_seams(self):
        f = np.array([[0, 1, 2], [0, 2, 3]])
        uv = np.array([[[0, 0], [1, 0], [1, 1]], [[0.25, 0], [1, 1], [0, 1]]])
        part = Part("face", np.eye(4, 3), f, source_ids=np.arange(4), art=np.ones((4, 6)), corners=uv)
        view, index = split_corners(part)
        self.assertEqual(len(view.v), 5)
        np.testing.assert_array_equal(view.art[view.f, :2], uv)
        np.testing.assert_array_equal(index[view.f], part.f)
        np.testing.assert_array_equal(view.source_ids[view.f], part.f)

    def test_reference_stretch(self):
        old = Part("face", np.eye(3), np.array([[0, 1, 2]]))
        before = old.updated(old.v * 4)
        same = bases.deformation(old, before, old, before)
        self.assertTrue(same["regression_free"])
        self.assertEqual(same["over_limit"], 3)
        self.assertFalse(bases.deformation(old, before, old, old.updated(old.v * 6))["regression_free"])
        self.assertFalse(bases.deformation(old, before, old, old)["regression_free"])

    def test_mount_labels_and_weights(self):
        host = [{"name": "Root", "head_mm": [0, 0, 0]}, {"name": "Head", "head_mm": [0, 0, 100]}]
        rig = [
            {"name": "Neck", "parent": None},
            {"name": "Head", "head_mm": [0, 0, 20], "parent": "Neck"},
            {"name": "Eye", "parent": "Head"},
        ]
        arrays = {
            "skin0": np.array([[1, 2, 0, 0, 0.8, 0.2, 0, 0], [1, 0, 0, 0, 1, 0, 0, 0]]),
            "v0": np.array([[0, 0, 20], [0, 0, 40]]),
        }
        bones, _, _, scale, loc = bases.mount_head(
            {"bone": "Head", "height_mm": 10}, {"rig": rig}, arrays, host, {"face": "Face"}, 1.0, np.zeros(3)
        )
        self.assertEqual([b["name"] for b in bones], ["Eye"])
        np.testing.assert_allclose(scale * arrays["v0"][0] + loc, host[1]["head_mm"])
        np.testing.assert_allclose(arrays["skin0"][0, [0, 1, 4, 5]], [1, 2, 0.8, 0.2])

    def test_linked_fit(self):
        def load(_, rig):
            out = []
            for name, region in [("body", "body"), ("socks", "clothing"), ("face", "face")]:
                info = {
                    "kind": "base",
                    "version": "fixture",
                    "object": name,
                    "file": {"path": "fixture"},
                    "region": region,
                    "credit": {},
                    "binding": "static",
                    "reduced_weights": 0,
                    "adjustments": ["size"],
                    "controls": {"size": "All_M"},
                }
                out.append(
                    Part(
                        name,
                        np.eye(3),
                        np.array([[0, 1, 2]]),
                        origin=info,
                        morphs=np.ones((1, 3, 3)),
                        source_ids=np.arange(3),
                    )
                )
            return out

        def request(base, value, limit=2):
            return {
                "op": "propose",
                "base": base,
                "edits": [{"op": "base_fit", "part": "body", "values": {"size": value}, "limit_mm": limit}],
            }

        with Session() as s, patch.object(bases, "load", load):
            s.execute({"op": "create", "sources": [{"kind": "base"}]})
            self.assertEqual(s.call(request(0, 1, 0.2))["error"]["code"], "limit")
            r = s.execute(request(0, 0.35))
            self.assertEqual(r["parts"], ["body", "socks"])
            s.execute(request(1, 0.6))
            s.project.cache.clear()
            np.testing.assert_allclose(s.project.scene(2)["socks"].v, np.eye(3) + 0.6)
            np.testing.assert_allclose(s.project.scene(2)["face"].v, np.eye(3))
            self.assertEqual(s.project.head, 0)
            self.assertEqual(s.execute({"op": "apply", "rev": 1, "if_rev": 0})["head"], 1)
            rev = s.execute({"op": "restore", "rev": 0, "if_rev": 1})["head"]
            np.testing.assert_allclose(s.project.scene(rev)["body"].v, np.eye(3))
