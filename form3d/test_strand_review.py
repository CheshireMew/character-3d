"""Small in-memory grooms. Never open a character or start a hair solver."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from .__main__ import run
from .designer_mcp import ProjectLibrary, run_tool
from .session import Session
from .test_engine import sheet


CAM = dict(view="front", width_mm=16, center_mm=[0, 0, 0], size=[64, 64])
OP = "hair_strand_review"


class StrandReview(unittest.TestCase):
    def setUp(self):
        self.files = {}
        self.session = Session()
        self.addCleanup(self.session.__exit__, None, None, None)
        load = np.load

        def read(path, **kwargs):
            return load(io.BytesIO(self.files[str(path)]), **kwargs)

        p = patch("form3d.hair.groom_data.np.load", side_effect=read)
        p.start()
        self.addCleanup(p.stop)

    def archive(self, name, xyz, **extra):
        stream = io.BytesIO()
        np.savez(stream, xyz=xyz, **extra)
        self.files[name+".npz"] = stream.getvalue()
        return dict(path=name+".npz", space="z-up-mm")

    def test_variable_lengths_and_mcp_do_not_show_guides_or_join_tips(self):
        source = self.archive("ragged", [[0,-3,5],[0,-3,-5],[-4,-2,5],[-4,-2,-5],
                                         [4,-2,5],[4,-2,0],[4,-2,-5]],
                              offsets=[0,2,4,7], radius=[1]*7, groom_guide=[1,0,0])
        args = dict(source=source, shots=[dict(camera=CAM, regions=[
            dict(name="empty", box_px=[29,28,35,36], depth_mm=0, max_cover=0),
            dict(name="lock", box_px=[14,28,18,36], depth_mm=0, min_cover=1)])])
        self.assertIn(OP, self.session.execute(dict(op="schema"))["commands"])
        with ProjectLibrary(Path(".")) as library:
            r = library.call("form3d_"+OP, args)
        self.assertEqual(r["candidate"]["strands"], 2)
        self.assertEqual(r["candidate"]["guides"], 1)
        self.assertEqual(r["state"], "measured")
        self.assertEqual(r["shots"][0]["regions"]["empty"]["candidate"]["covered"], 0)

    def test_more_hair_behind_the_face_can_still_leave_a_gap_and_hide_the_clip(self):
        s = self.session
        s.execute(dict(op="create", sources=[sheet("face", 0, 0, 7), sheet("moon", 3, -2, 1)]))
        left = [[-3,-1,5],[-3,-1,-5]]
        before = self.archive("old", [left], radius=[[1,1]])
        after = self.archive("new", [[[-3,2,5],[-3,2,-5]],[[3,-3,5],[3,-3,-5]]],
                             radius=[[1,1],[1,1]])
        q = dict(source=after, baseline=before, context=dict(head="face", pin="moon"),
                 scalp="head", max_root_mm=2.5, shots=[dict(camera=CAM, regions=[
                    dict(name="bang", part="head", box_px=[18,28,22,36], min_cover=.8),
                    dict(name="star", part="pin", box_px=[42,30,46,34], max_cover=.1),
                    dict(name="missing", part="pin", box_px=[4,4,10,10])])])
        r = run_tool(s, "form3d_"+OP, q)
        self.assertEqual(r["failed"], ["root_distance", "0/bang", "0/star"])
        self.assertEqual(r["review"], ["0/missing"])
        self.assertAlmostEqual(r["roots"]["max_mm"], 3)
        b = r["shots"][0]["regions"]["bang"]
        self.assertEqual(b["change"], -1)
        self.assertEqual(s.project.head, 0)
        with redirect_stdout(io.StringIO()) as out:
            self.assertFalse(run(s, json.dumps([dict(op=OP, **q), dict(op="schema")])))
        self.assertEqual(json.loads(out.getvalue())["remaining"], 1)

    def test_protection_units_and_actual_projection(self):
        base = self.archive("fixed", [[[-1, -2, 3],[-1, -2, -3]]], radius=[[.1,0]])
        other = self.archive("meters", [[[-.001,.003,.002],[-.001,-.003,.002]]],
                             radius=[[.0002,0]])
        other["space"] = "y-up-m"
        q = dict(op=OP, baseline=base, source=other, protect_mm=0,
                 shots=[dict(camera=CAM)], out="review.png")

        class Capture(io.BytesIO):
            def __exit__(self, *_):
                pass

        image = Capture()
        with patch.object(Path, "open", return_value=image) as write, patch.object(Path, "exists", return_value=False):
            r = self.session.execute(q)
        write.assert_called_once_with("xb")
        self.assertAlmostEqual(r["movement"]["max_radius_change_mm"], .1)
        self.assertEqual(r["state"], "measured")
        self.assertEqual(Image.open(image).size, (128,64))
        other["center_mm"] = [2,0,0]
        q.pop("out")
        q.pop("shots")
        self.assertEqual(self.session.execute(q)["failed"], ["path_changed"])

    def test_gap_inside_dense_fringe_and_sampling_warning(self):
        # Two 3 mm wide strips, separated by 1 mm. The wide region includes both.
        src = self.archive("paired", [[[-2,-1,4],[-2,-1,-4]],[[2,-1,4],[2,-1,-4]]],
                           radius=[[1.5,1.5],[1.5,1.5]])
        check = dict(name="centre", depth_mm=0, box_px=[18,24,46,40],
                     min_cover=.8, max_gap_mm=.5)
        q = dict(op=OP, source=src, shots=[dict(camera=CAM, regions=[check])])
        r = self.session.execute(q)["shots"][0]["regions"]["centre"]
        self.assertEqual(r["reasons"], ["gap"])
        self.assertAlmostEqual(r["candidate"]["gap_mm"], 1.)
        self.assertEqual(r["candidate"]["gap_px"][::2], [30, 34])
        fine = self.archive("silk", [[[0,-1,4],[0,-1,-4]]], radius=[[.01,.01]])
        check.pop("min_cover")
        check.pop("max_gap_mm")
        r = self.session.execute(dict(q, source=fine))
        self.assertEqual(r["state"], "review")
        self.assertIn("0/coarse_sampling", r["review"])

    def test_invalid_inputs_never_count_as_coverage(self):
        src = self.archive("only", [[0,0,0],[1,0,0]], offsets=[0,2], groom_guide=[1])
        bad = self.archive("bad", [[0,0,0],[1,0,0]], offsets=[0,3])
        for spec in (src, bad):
            self.assertFalse(self.session.call(dict(op=OP, source=dict(spec, radius_mm=.1)))["ok"])
        with patch.object(Path, "read_bytes", return_value=b"Ogawa\xff\0\1"):
            response = self.session.call(dict(op=OP, source=dict(path="truncated.abc")))
        self.assertEqual(response["error"]["code"], "invalid")
