"""Exercise the editable brush and the same protections used by external clients."""

import base64
import unittest

from PIL import Image, ImageDraw

from . import designer_materials as ink, designer_mcp as mcp
from .geometry import Problem
from .session import Session


class EditableLayers(unittest.TestCase):
    def test_changed_assembly_needs_its_own_whole_review(self):
        from io import BytesIO
        from unittest.mock import patch
        from . import review

        with Session() as session:
            session.execute(dict(op="designer_create", template="native"))
            db = session.project
            review.update(
                db, dict(op="review_open", title="Assembly", parts=list(db.scene(0)), assembly=True)
            )
            request = dict(
                op="static_review",
                task=1,
                authors=["Artist"],
                out="candidate.png",
                camera=dict(size=[144, 152]),
                views=["front", 45, "side", "back"],
                columns=["candidate"],
            )
            with patch("pathlib.Path.open", side_effect=lambda *a, **k: BytesIO()):
                session.execute(request)
            session.execute(dict(op="designer_edit", if_rev=0, recipe=dict(strands=dict(preset="long"))))
            self.assertNotEqual(set(db.scene(0)), set(db.scene(1)))
            with patch("pathlib.Path.open", side_effect=lambda *a, **k: BytesIO()):
                self.assertFalse(session.call(dict(request, views=["front"]))["ok"])
                session.execute(request)
            task = review.queue(db)["tasks"][0]
            self.assertEqual((task["state"], task["rev"]), ("pending", 1))
            self.assertEqual(task["rounds"][0]["superseded_by"], 1)
            self.assertEqual(set(task["parts"]), set(db.scene(1)))
            with self.assertRaisesRegex(Problem, "轮次或版本已变化"):
                session.execute(
                    dict(
                        op="review_verdict",
                        task=1,
                        rev=0,
                        round=1,
                        reviewer="Observer",
                        verdict="accept",
                        note="old round",
                    )
                )

    def test_soft_mirrored_paint_eraser_and_texture_alpha(self):
        stroke = dict(
            points=[[0.22, 0.35], [0.22, 0.67]],
            width=0.17,
            color="#e4558a",
            opacity=0.7,
            hardness=0.3,
            mirror=True,
        )
        layer = ink.layer_image(dict(strokes=[stroke]), (101, 101))
        alpha = lambda x: layer.getpixel((x, 50))[3]
        self.assertEqual(alpha(22), alpha(78))
        self.assertTrue(0 < alpha(28) < alpha(22) < 255)
        start = alpha(22)
        ink.brush(layer, dict(stroke, erase=True, opacity=0.5, mirror=False))
        self.assertTrue(0 < alpha(22) < start)
        self.assertEqual(alpha(78), start)
        base = Image.new("RGBA", layer.size, (0, 0, 0, 122))
        combined = ink.compose(base, [dict(strokes=[stroke])])
        self.assertEqual(combined.getchannel("A").getextrema(), (122, 122))
        self.assertGreater(combined.getpixel((22, 50))[0], 0)

    def test_stamp_and_gradient_in_region(self):
        mark = Image.new("RGBA", (100, 100))
        ImageDraw.Draw(mark).rectangle((10, 36, 29, 64), fill="red")
        raw = "data:image/png;base64," + base64.b64encode(ink.png(mark)).decode()
        result = ink.placed_image(raw, mark.size, dict(scale=0.5, angle=90, mirror=True, x=0.15))
        left, top, right, bottom = result.getbbox()
        self.assertAlmostEqual((left + right) / 2, 65, delta=1)
        self.assertAlmostEqual((top + bottom) / 2, 65, delta=1)
        self.assertLess(bottom - top, 14)
        tone = ink.layer_image(
            dict(fill=True, color="#ff0000", ramp=dict(color="#0000ff", horizontal=True)),
            mark.size,
            mark.getchannel("A"),
        )
        self.assertGreater(tone.getpixel((11, 50))[0], 240)
        self.assertGreater(tone.getpixel((29, 50))[2], 240)

    def test_restore_cannot_discard_current_protection(self):
        with Session() as s:

            def call(name, **args):
                msg = dict(
                    jsonrpc="2.0",
                    id=42,
                    method="tools/call",
                    params=dict(name="form3d_" + name, arguments=args),
                )
                return mcp.rpc(s, msg)["result"]["structuredContent"]

            call("create", template="native")
            self.assertEqual(
                call("edit", if_rev=0, values={"face.width": 14}, lock=["face"], freeze=["head"])["rev"], 1
            )
            self.assertEqual(call("restore", if_rev=1, rev=0)["code"], "locked")
            self.assertEqual(call("get_state")["rev"], 1)
            self.assertEqual(call("edit", if_rev=1, unlock=["face"], release=["head"])["rev"], 2)
            self.assertEqual(call("restore", if_rev=2, rev=0)["values"]["face.width"], 0)
