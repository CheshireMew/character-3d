"""Cross-module regression tests for saved edits, preview-only caches and external tools."""

from unittest import TestCase
from io import BytesIO
import base64
import numpy as np
from PIL import Image

from .designer_web import Workspace, build_glb
from . import designer_api, designer_sculpt, designer_mcp, delivery
from .session import Session
from .geometry import Problem


class DesignerWorkflowTests(TestCase):
    def test_combination_sculpt_from_source_not_previous(self):
        with Session() as session:
            state = session.execute(dict(op="designer_create", template="native"))
            parts = session.project.scene(0)
            head = parts["head"]
            i = int(np.argmin(np.linalg.norm(head.v - [38.0, -75.0, -36.0], axis=1)))
            brush = dict(vertex=i, mode="move", radius=15.0, mirror=True, delta=[0, -0.12, 0])
            shape = dict(id="A", part="head", count=len(head.v), strokes=[brush], weight=50)
            layer = dict(id="B", part="head", weight=80, drivers=["A"], deltas=[[i, 0, -0.10, 0]])
            config = dict(targets=[shape, layer])
            direct = designer_sculpt.apply(parts, config)
            self.assertAlmostEqual(float(direct["head"].v[i, 1] - head.v[i, 1]), -0.10, places=4)
            off = designer_sculpt.apply(parts, dict(config, enabled=False))
            self.assertIs(off["head"], head)
            result = designer_sculpt.sparse(parts, state["values"], {"sculpt": config}, "A")
            imported = dict(shape, strokes=[], deltas=result["deltas"])
            via_target = designer_sculpt.apply(parts, dict(targets=[imported, layer]))
            np.testing.assert_allclose(via_target["head"].v, direct["head"].v, atol=2e-6)
            with self.assertRaises(Problem):
                designer_sculpt.apply(parts, dict(targets=[dict(shape, count=1)]))

    def test_lock_release_relock_and_replace_clasp(self):
        workspace = Workspace(template="native")
        self.addCleanup(workspace.close)
        data = workspace.handle("/api/model")
        q = dict(session=data["session"], if_rev=0)
        stage = workspace.handle(
            "/api/apply",
            dict(
                q,
                lock=["face"],
                freeze=["head"],
                recipe=dict(materials=dict(parts={"top.gem": dict(metallic=0.2)})),
            ),
        )
        q.update(if_rev=stage["rev"], values={"face.width": 18})
        with self.assertRaises(Problem):
            workspace.handle("/api/apply", q)
        with self.assertRaises(Problem):
            workspace.handle("/api/apply", dict(q, unlock=["face"]))
        config = data["catalog"]["wardrobe"]["presets"][0]["config"]
        result = workspace.handle(
            "/api/apply", dict(q, relock=["face"], refreeze=["head"], recipe=dict(wardrobe=config))
        )
        self.assertEqual(result["locks"], ["face"])
        self.assertEqual(result["frozen"], ["head"])
        self.assertEqual(result["values"]["face.width"], 18)
        self.assertIn("top.gem", result["removed"])
        part = next(row for row in result["replacements"] if row["name"].startswith("wear.pin."))
        self.assertEqual(part["metallic"], workspace.db.scene(2)[part["name"]].origin["_metal"])
        reset = workspace.handle("/api/apply", dict(session=data["session"], if_rev=2, reset=["wardrobe"]))
        self.assertEqual(workspace.db.design(reset["rev"])["materials"]["top.gem"]["metallic"], 0.2)

    def test_pose_scale_topology_save_preview_and_export(self):
        w = Workspace(template="full")
        self.addCleanup(w.close)
        m = w.handle("/api/model")
        look = next(p for p in m["catalog"]["looks"] if p["id"] == "familiar")
        pose = dict(translate={"body_head": [0, 0, 9.0]}, expressions={"半闭眼": 0.9})
        motion = dict(
            poses={"pose": pose, "rest": {}},
            expressions={"半闭眼": {"head.blink": 0.5}},
            clips={"motion": dict(keys=[[0, "rest"], [1.25, "pose"]])},
        )
        q = dict(
            if_rev=0,
            session=m["session"],
            values={**look["values"], "body.scale": 131},
            recipe={**look["recipe"], "motion": motion},
        )
        pre = w.handle("/api/preview", q)
        posed = w.handle("/api/preview", dict(q, pose=pose, previous=pre["frameId"]))
        self.assertNotEqual(posed["positions"]["head"], pre["positions"]["head"])
        kept = w.handle("/api/preview", dict(q, previous="old frame"))
        self.assertFalse(kept["retained"])
        reuse = w.handle("/api/preview", dict(q, previous=kept["frameId"]))
        self.assertEqual(set(reuse["retained"]), {r["name"] for r in kept["replacements"]})
        self.assertEqual(w.db.head, 0)
        result = w.handle("/api/apply", q)
        self.assertEqual(result["headAnchor"], pre["headAnchor"])
        w.db.cache.clear()
        state = designer_api.state(w.db)
        self.assertEqual(state["recipe"], q["recipe"])
        self.assertEqual(w.db.design(1)["poses"]["pose"], pose)
        raw = build_glb(w.db, 1, w.db.scene(1))
        doc = delivery.decode(raw).d
        self.assertEqual(len(doc["meshes"]), len(w.db.scene(1)))
        self.assertNotIn("animations", doc)
        with self.assertRaises(Problem) as caught:
            w.handle("/api/export", dict(session=m["session"], if_rev=1, format="anim"))
        self.assertEqual(caught.exception.code, "static_review")
        state = w.handle("/api/apply", dict(session=m["session"], if_rev=1, reset=["all"]))
        self.assertFalse(state["recipe"])
        self.assertEqual(set(w.db.scene(0)), set(w.db.scene(2)))

    def test_mcp_tools_stale_preview_inline_cached_paint(self):
        with Session() as session:

            def call(key, **args):
                request = dict(
                    jsonrpc="2.0",
                    id=33,
                    method="tools/call",
                    params=dict(name="form3d_" + key, arguments=args),
                )
                return designer_mcp.rpc(session, request)["result"]

            self.assertFalse(call("create", template="native")["isError"])
            rows = call("list_controls", query="脸", limit=1)["structuredContent"]
            self.assertEqual(len(rows["rows"]), 1)
            cfg = dict(
                parts={
                    "head.iris.L": dict(
                        resolution=512,
                        layers=[
                            dict(id="base", fill=True, color="#d6384c"),
                            dict(
                                id="light",
                                strokes=[
                                    dict(points=[[0.5, 0.5], [0.6, 0.51]], width=0.01, color="#ffefff")
                                ],
                            ),
                        ],
                    )
                }
            )
            request = dict(
                if_rev=0, recipe=dict(materials=cfg), variation=dict(seed=3, groups=["eyes"], amount=0.04)
            )
            preview = call("preview", **request, size=160, views=["front", "side"])
            self.assertFalse(preview["isError"], preview["structuredContent"])
            png = base64.b64decode(preview["content"][1]["data"])
            self.assertEqual(Image.open(BytesIO(png)).size, (322, 160))
            self.assertEqual(session.project.head, 0)
            saved = call("edit", **request)
            self.assertEqual(saved["structuredContent"]["values"], preview["structuredContent"]["values"])
            self.assertEqual(call("edit", **request)["structuredContent"]["code"], "stale")
            self.assertEqual(
                call("edit", if_rev=1, expected={"face.width": -90})["structuredContent"]["code"], "stale"
            )
            self.assertEqual(call("restore", rev=0, if_rev=1)["structuredContent"]["rev"], 2)
