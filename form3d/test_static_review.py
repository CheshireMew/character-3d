"""In-memory scene tests. Simulate review image storage without touching user files."""
from io import BytesIO
import unittest
from unittest.mock import patch

from PIL import Image

from .session import Session
from .test_engine import sheet


class StaticReviewTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.__exit__, None, None, None)
        self.run_op = self.session.execute
        self.request = dict(op="static_review", focus=["eye"], hide=["hair"],
                            views=["front"], protect=["eye"], rows_px=[50],
                            camera=dict(size=[100,100], width_mm=10, center_mm=[0,0,0]))

    def coverage_scene(self):
        self.run_op(dict(op="create", sources=[sheet("eye",0,0,2), sheet("hair",0,-1)]))
        move = dict(op="brush", part="hair", vertex=0, radius_mm=100,
                    delta_mm=[3.5,0,0], limit_mm=4)
        return self.run_op(dict(op="propose", base=0, edits=[move]))["rev"]

    def test_blockers_masks_and_probes(self):
        rev = self.coverage_scene()
        mask = Image.new("L",(100,100))
        mask.paste(255,(30,30,70,70))
        stream = BytesIO()
        mask.save(stream, format="PNG")
        data = self.run_op(dict(self.request, base=0, rev=rev, references=[dict(mask=stream)]))
        row = data["rows"][0]
        prev = row["base"]
        blocker = prev["blockers"][0]
        self.assertEqual((blocker["part"],blocker["covers"]), ("hair","eye"))
        probe = self.run_op(dict(op="probe", rev=0, camera=row["camera"], pixel=blocker["pixel"]))
        self.assertEqual(probe["first"]["part"], "hair")
        self.assertEqual(prev["cutaway"]["gained_px"], prev["hidden_px"])
        self.assertEqual(prev["target_error"]["missing_px"], prev["hidden_px"])
        self.assertEqual(row["candidate"]["target_error"]["missing_px"], 0)
        self.assertEqual(row["changes"]["newly_exposed_px"],prev["hidden_px"])
        self.assertEqual(row["changes"]["isolated"]["gained_px"],0)
        self.assertEqual(row["protected_changes"][0]["part"], "eye")
        self.assertNotIn("geometry",row["protected_changes"][0])
        push = dict(op="brush",part="eye",vertex=0,radius_mm=30,delta_mm=[0,.5,0],limit_mm=1)
        moved = self.run_op(dict(op="propose",base=0,edits=[push]))["rev"]
        alert = self.run_op(dict(self.request,base=0,rev=moved))["rows"][0]["protected_changes"][0]
        self.assertEqual(alert["geometry"]["axis_peak_mm"], [0,.5,0])
        self.assertEqual(alert["lost_px"]+alert["gained_px"], 0)
        self.assertFalse(self.session.call(dict(self.request, camera={},references=[dict(mask=stream)]))["ok"])
        self.assertEqual(self.session.project.head,0)

    def test_review_order_independence_and_recheck(self):
        rev = self.coverage_scene()
        for title in ("First", "Second"):
            self.run_op(dict(op="review_open", title=title, parts=["eye"]))
        queue = dict(op="review_queue")
        submit = dict(self.request, task=1, authors=["Artist"], out="review.png", base=0, rev=0)
        verdict = dict(op="review_verdict", task=1, rev=0, round=1, verdict="revise",
                       reviewer="Reviewer", note="Eye corner obscured")
        with patch("pathlib.Path.open",side_effect=lambda *a,**k: BytesIO()) as store, \
             patch("pathlib.Path.is_file",return_value=True):
            self.run_op(submit)
            self.assertEqual(self.run_op(queue)["next_id"], 2)
            own = self.session.call(dict(verdict, reviewer="ARTIST"))
            self.assertEqual(own["error"]["code"],"not_independent")
            self.run_op(verdict)
            self.assertEqual(self.run_op(queue)["next_id"], 1)
            store.reset_mock()
            self.assertFalse(self.session.call(submit)["ok"])
            different = self.session.call(dict(submit, rev=rev, views=["side"]))
            self.assertEqual(different["error"]["code"], "review_setup")
            self.assertFalse(any("xb" in call.args for call in store.call_args_list))
            self.run_op(dict(submit, rev=rev, out="round2.png"))
            self.assertEqual(self.session.call(verdict)["error"]["code"],"stale")
            self.run_op(dict(verdict, round=2, rev=rev, verdict="accept", note="Clear in fixed view"))
            self.assertEqual(self.run_op(queue)["stale_ids"], [1])
            self.run_op(dict(op="apply", rev=rev, if_rev=0))
            current = self.run_op(queue)
            self.assertEqual(current["stale_ids"], [])
            self.assertFalse(current["accepted_at_head"])

    def test_panel_and_attached_border(self):
        panel = dict(kind="panel",id="outer",mirror=True,thick_mm=.7,sag_mm=1,
                     rails=[[14,-10,40,23,-13,3],[17,4,40,30,8,1],[0,15,40,0,24,0]])
        border = dict(kind="wrap",id="edge",parent="outer",samples=[20,3],
                      span=[.02,.98,.04,.12],thick_mm=.15,gap_mm=.5)
        self.run_op(dict(op="create",sources=[panel,border]))
        move = dict(op="reshape", part="outer",row=1,set=dict(hem_mm=[31,8,1]),limit_mm=2)
        rev = self.run_op(dict(op="propose",base=0,edits=[move]))["rev"]
        changes = self.run_op(dict(op="diff",base=0,rev=rev))["changes"]
        self.assertEqual({p["part"] for p in changes},{"outer","edge"})
        data = self.run_op(dict(op="static_review",rev=rev,base=0,focus=["outer"],
                                pairs=[["outer","outer"]],views=["front","back"],camera=dict(size=[128,128])))
        self.assertEqual(data["intersections"][0]["candidate"]["triangle_pairs"],0)
        self.assertEqual(self.session.project.scene(0)["outer"].origin["rails"], panel["rails"])

    def test_authored_eyes_are_separate_from_mesh_visibility(self):
        self.run_op(dict(op="create",sources=[sheet("face",0,-2,60)]))
        style = dict(face=[0,0,0,27,1], lashes=dict(drop_mm=2,reach_mm=5,thickness=1.3))
        change = dict(op="style",part="face",set=style)
        rev = self.run_op(dict(op="propose",base=0,edits=[change]))["rev"]
        q = dict(op="static_review",rev=rev,views=["front"],focus=["face"],mode="anime",
                 camera=dict(size=[192,128],width_mm=160),eye_layer="iris",without_iris=True)
        layers = self.run_op(q)["rows"][0]["candidate"]["eyes"]
        for name in ("opening","iris","sclera","lashes"):
            self.assertGreater(layers[name]["pixels"],0)
        self.assertEqual(layers["opening"]["pixels"],layers["iris"]["pixels"]+layers["sclera"]["pixels"])
        self.assertFalse(self.session.call(dict(q,rev=0))["ok"])
