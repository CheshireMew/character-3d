"""Shared parameter API, project history and wire format. No files or user projects."""
import unittest

import numpy as np

from .designer_web import Workspace
from .session import Session


class DesignerTests(unittest.TestCase):
    def test_check_hair_scope(self):
        with Session() as s:
            s.execute(dict(op="designer_create", template="native"))
            request = dict(op="designer_check_hair", if_rev=0, values={"face.width": 20})
            for scope in (dict(protect=["head"]), dict(editable=["head.teeth"])):
                result = s.call(dict(request, **scope))
                self.assertEqual(result["error"]["code"], "protected")
                self.assertIn("head", result["error"]["parts"])
            self.assertIn("hair", s.execute(request))
            self.assertEqual(s.project.head, 0)

    def test_freeze_and_protect_after_assembly(self):
        from . import designer_api

        with Session() as s:
            run = s.execute
            run(dict(op="designer_create", template="native"))
            link = dict(kind="attach", id="pin", mode="fixed", parent="head", part="top")
            run(dict(op="model_edit", if_rev=0, activate=True, steps=[link]))
            run(dict(op="designer_edit", if_rev=1, freeze=["top"]))
            request = dict(if_rev=2, values={"face.width": 20})
            for op in ("designer_preview", "designer_edit"):
                for extras in ({}, dict(release=["top"], protect=["top"])):
                    failed = s.call(dict(request, op=op, **extras))
                    self.assertEqual(failed["error"]["code"], "protected")
                    self.assertIn("position", failed["error"]["parts"]["top"])
                    self.assertEqual(s.project.head, 2)
            result, _, changed = designer_api.apply(
                s.project, designer_api.state(s.project), dict(request, refreeze=["top"])
            )
            self.assertIn("top", changed)
            self.assertEqual(result["frozen"], ["top"])
            self.assertFalse(s.call(dict(op="restore", rev=1, if_rev=3))["ok"])

    def test_absolute_link_with_structure_and_motion(self):
        with Session() as s:
            run, db = s.execute, s.project
            run(dict(op="designer_create", template="native"))
            link = dict(kind="attach", id="pin", mode="fixed", parent="head", part="top.gem")
            run(dict(op="model_edit", if_rev=0, activate=True, steps=[link]))
            run(dict(op="designer_edit", if_rev=1, values={"face.width": 20}, lock=["face.width"]))
            motion = dict(poses={"a": {}, "b": {}}, clips={"clip01": dict(keys=[[0, "a"], [1, "b"]])})
            run(dict(op="designer_edit", if_rev=2, recipe=dict(motion=motion)))
            self.assertFalse(np.array_equal(db.scene(1)["top.gem"].v, db.scene(2)["top.gem"].v))
            np.testing.assert_array_equal(db.scene(2)["top.gem"].v, db.scene(3)["top.gem"].v)
            panel = dict(kind="pattern", part="cape", width_mm=20, height_mm=20, cols=3, rows=3)
            run(dict(op="model_edit", if_rev=3, activate=True, steps=[
                dict(kind="design", patch=dict(poses=dict(extra={}))), panel]))
            db.cache.clear()
            state = run(dict(op="designer_state"))
            self.assertEqual(state["recipe"]["motion"], motion)
            self.assertEqual(state["values"]["face.width"], 20)
            self.assertEqual(state["locks"], ["face.width"])
            self.assertIn("extra", db.design(4)["poses"])
            motion["clips"]["clip02"] = dict(keys=[[0, "a"], [1, "extra"]])
            run(dict(op="designer_edit", if_rev=4, recipe=dict(
                motion=motion, materials=dict(parts=dict(cape=dict(roughness=0.5))))))
            self.assertEqual(db.design(5)["materials"]["cape"]["roughness"], 0.5)
            run(dict(op="designer_edit", if_rev=5, unlock=["face.width"], reset=["all"]))
            self.assertIn("extra", db.design(6)["poses"])
            self.assertNotIn("a", db.design(6)["poses"])
            np.testing.assert_array_equal(db.scene(1)["top.gem"].v, db.scene(6)["top.gem"].v)
            np.testing.assert_array_equal(db.scene(4)["cape"].v, db.scene(6)["cape"].v)

    def test_binding_on_non_default_shape_has_its_own_rest_pose(self):
        with Session() as s:
            run, db = s.execute, s.project
            run(dict(op="designer_create", template="native"))
            run(dict(op="designer_edit", if_rev=0, values={"face.width": 20}))
            link = dict(kind="attach", id="pin", mode="fixed", parent="head", part="top.gem")
            run(dict(op="model_edit", if_rev=1, activate=True, steps=[link]))
            rest = db.scene(2)["top.gem"].v
            run(dict(op="designer_edit", if_rev=2, recipe=dict(motion=dict(poses={"a": {}}))))
            np.testing.assert_array_equal(db.scene(3)["top.gem"].v, rest)
            run(dict(op="designer_edit", if_rev=3, values={"face.width": 0}))
            self.assertFalse(np.array_equal(db.scene(4)["top.gem"].v, rest))
            run(dict(op="designer_edit", if_rev=4, values={"face.width": 20}))
            np.testing.assert_array_equal(db.scene(5)["top.gem"].v, rest)

    def test_absolute_values_locks_and_revision_guard(self):
        with Session() as s:
            start = s.execute(dict(op="designer_create", template="native"))
            self.assertEqual(start["template"], "native")
            db = s.project
            args = dict(if_rev=0, values={"face.width": 52, "hair.backLength": 108}, lock=["face"])
            preview = s.execute(dict(op="designer_preview", **args))
            self.assertEqual(db.head, 0)
            self.assertIn("head", preview["movement"])
            self.assertIn("hair.back", preview["movement"])
            self.assertEqual(s.execute(dict(op="designer_edit", **args))["rev"], 1)
            for change, code in (
                (dict(if_rev=0), "stale"),
                (dict(values={"face.width": 14}), "locked"),
                (dict(values={"hair.volume": 350}), "range"),
                (dict(values={"hair.magic": 1}), "mapping"),
                (dict(values={"hair.volume": 120}, protect=["hair.back"]), "protected"),
            ):
                r = s.call(dict({"op": "designer_edit", "if_rev": 1}, **change))
                self.assertFalse(r["ok"])
                self.assertEqual(r["error"]["code"], code)
                self.assertEqual(db.head, 1)

            s.execute(dict(op="designer_edit", if_rev=1, values={"hair.backLength": 98}))
            s.execute(dict(op="designer_edit", if_rev=2, values={"hair.backLength": 108}))
            db.cache.clear()  # Repeat the behavior after reopening a real SQLite project.
            np.testing.assert_array_equal(db.scene(1)["hair.back"].v, db.scene(3)["hair.back"].v)
            s.execute(dict(op="designer_edit", if_rev=3, reset=["all"]))
            self.assertEqual(s.execute(dict(op="designer_state"))["values"]["face.width"], 52)
            s.execute(dict(op="designer_edit", if_rev=4, unlock=["face"], reset=["all"]))
            for name, part in db.scene(0).items():
                np.testing.assert_array_equal(part.v, db.scene(5)[name].v)
            locked = s.execute(dict(op="designer_edit", if_rev=5, lock=["hair.width"]))
            self.assertEqual(locked["parts"], [])
            denied = s.call(dict(op="restore", rev=5, if_rev=6))
            self.assertEqual(denied["error"]["code"], "locked")
            s.execute(dict(op="designer_edit", if_rev=6, unlock=["hair.width"]))
            self.assertEqual(s.execute(dict(op="designer_state"))["locks"], [])
            s.execute(dict(op="restore", rev=1, if_rev=7))
            back = s.execute(dict(op="designer_state"))
            self.assertEqual(back["base"], 0)
            self.assertEqual(back["values"]["face.width"], 52)
            self.assertEqual(back["locks"], ["face"])

    def test_viewport_export_and_expression_never_commit_preview(self):
        from .delivery import decode
        workspace = Workspace(template="native")
        try:
            model = workspace.handle("/api/model")
            q = dict(session=model["session"], if_rev=0, values={"hair.width": 112})
            plain = workspace.handle("/api/preview", q)
            closed = workspace.handle("/api/preview", dict(q, expression="head.blink"))
            self.assertNotEqual(plain["positions"].keys(), closed["positions"].keys())
            export = workspace.handle("/api/export", q)
            metadata = decode(export).d["scenes"][0]["extras"]["form3d"]
            self.assertIsNone(metadata["revision"])
            self.assertIn("head.blink", metadata["expressions"])
            self.assertEqual(workspace.db.head, 0)
            result = workspace.handle("/api/apply", q)
            self.assertEqual(result["positions"], plain["positions"])
            self.assertEqual(result["rev"], 1)
            self.assertEqual(workspace.handle("/api/history")["history"][1]["rev"], 0)
        finally:
            workspace.close()
