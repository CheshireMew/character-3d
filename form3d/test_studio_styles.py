"""Focused style-library checks with no registered model or rendering process."""

import unittest
from uuid import uuid4

from .studio import catalog
from .studio.style_library import Library, live_default


class Styles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = catalog.WORK / "style-library" / "checks" / uuid4().hex

    def test_copy_preserves_style_but_not_actor_palette(self):
        knight = Library("white-knight", root=self.root)
        self.assertTrue(knight.show("clear-illustration")["settings"]["palettes"])
        knight.save("soft", "轻描线", "clear-illustration", {"line": 0.7})
        other = Library("model", "v2", root=self.root)
        shared = other.show("soft")["settings"]
        self.assertEqual(shared["line"], 0.7)
        self.assertFalse(shared["palettes"] or shared["rules"])
        other.adapt("soft", {"rules": [{"material": "Part2", "role": "hair"}]})
        selected = other.apply("soft", options={"shade": 0.5}, expected=0)
        self.assertTrue(selected["settings"]["rules"])
        self.assertEqual(
            other.save("soft", "细线", "soft", {"line": 0.3}, expected=1)["revision"], 2
        )
        other.adapt("soft", {})
        self.assertEqual(other.current("illustration"), selected)
        self.assertEqual(other.show("soft", 1)["settings"]["line"], 0.7)
        self.assertEqual(
            [r["revision"] for r in other.history("soft")["revisions"]], [2, 1]
        )
        with self.assertRaises(ValueError):
            other.apply("soft", expected=0)
        self.assertEqual(
            other.reset("illustration", expected=1)["id"], "anime-cel-common"
        )

    def test_realtime_is_scoped_and_does_not_change_illustration(self):
        actor = Library("tester", "F3", root=self.root)
        actor.item = dict(
            character="tester",
            version="F3",
            adapter="nyxie",
            factoryStyle="anime-cel-fit",
        )
        actor.fit = True
        actor.apply("anime-cel-fit", options={"withoutFit": ["glint"]})
        self.assertEqual(
            live_default(self.root, actor.item)["defaultEffects"]["withoutFit"],
            ["glint"],
        )
        self.assertFalse(live_default(self.root, dict(actor.item, version="F2")))
        self.assertFalse(actor.current("illustration")["custom"])
        actor.reset("realtime")
        self.assertFalse(live_default(self.root, actor.item))
        actor.fit = False
        with self.assertRaises(ValueError):
            actor.apply("anime-cel-fit")
        native = Library("native", "model", root=self.root)
        native.item = {"adapter": "native"}
        self.assertFalse(native.show("anime-illustration")["compatible"])
        native.apply("native-original", options={"outlines": False})
        self.assertFalse(native.current("realtime")["settings"]["outlines"])

    def test_invalid_writes_leave_library_readable(self):
        lib = Library(root=self.root)
        with self.assertRaises(ValueError):
            lib.save("bad", "非法", "standard", {"withoutFit": ["glint"]})
        with self.assertRaises(ValueError):
            lib.save("clear-illustration", "覆盖", "standard")
        with self.assertRaises(ValueError):
            lib.save("bad", "非法", "clear-illustration", {"rules": []})
        self.assertNotIn("bad", [row["id"] for row in lib.listing()["presets"]])
