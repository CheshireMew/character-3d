"""Focused tests for material settings and local, registered comparisons."""
import unittest
from unittest.mock import patch

from PIL import Image

from .designer_mcp import run_tool
from .geometry import Problem
from .look import check
from .session import Session


class LookTests(unittest.TestCase):
    def test_registration_exclusions_and_drift(self):
        art=Image.new("RGB",(80,80),"white")
        art.paste("black",(35,5,45,15))
        render=Image.new("RGB",(160,160),"white")
        q=dict(reference="art",regions={"crown":[20,10,140,66]},
               guide=dict(anchors={"left":[[20,50],[40,100]],"right":[[60,50],[120,100]]},
                          exclude={"discarded":[[31,3],[49,3],[49,18],[31,18]]}),
               marks_px={"tip":[26,35]},
               stages=[dict(label="start",image="a",marks_px={"tip":[53,70]}),
                       dict(label="trial",image="b",change="geometry",marks_px={"tip":[52,75]}),
                       dict(label="end",image="c",change="curve",marks_px={"tip":[52,72]})])
        def study():
            with Session() as s,patch("form3d.fitting.reference.load",side_effect=[art,render,render,render]):
                return run_tool(s,"form3d_look_study",q)
        r=study()
        self.assertEqual(r["registration"]["scale"],2)
        self.assertEqual(r["stages"][0]["regions"]["crown"]["error"]["tone"],0)
        self.assertGreater(r["coverage"]["crown"],64)
        mark=r["stages"][-1]["marks"]["tip"]
        self.assertEqual(mark["offset_px"],[0,2])
        self.assertEqual(mark["baseline_gain_px"],-1)
        q["guide"]["anchors"]["third"]=[[50,60],[105,120]]
        q["guide"]["max_error_px"]=1
        with self.assertRaisesRegex(Problem,"等比"):
            study()
        q["guide"]["anchors"]["third"]=[[38,9],[76,18]]
        with self.assertRaisesRegex(Problem,"排除"):
            study()

    def test_invalid_settings(self):
        for key, data in [
            ("normal", dict(direction=[0,0,0], strength=.1)),
            ("outline", dict(color=[1,0,0], strength=.1, width=1, weight="")),
            ("flow", dict(across=3, along=0, depth=.15)),
            ("shade", dict(direction=[0,1,0], range=[1,-1], gain=[.8,1])),
            ("shadow", dict(attribute="a", color=[.2,.3,.4], strength=2)),
        ]:
            with self.subTest(key=key), self.assertRaises(Problem):
                check(dict(materials={"part":{key:data}}))

    def test_registered_stages(self):
        ref = Image.new("RGB", (48,32), "white")
        ref.paste((0,0,0), (0,0,12,32))
        before = Image.new("RGB", ref.size, "white")
        before.paste((0,0,0), (0,0,16,32))
        q = dict(reference="ref", regions={"edge":[0,0,24,32], "blank":[32,0,48,32]},
                 stages=[dict(label="before",image="a"), dict(label="after",image="b",change="move")])
        with Session() as s, patch("form3d.fitting.reference.load", side_effect=[ref,before,ref]):
            result = run_tool(s,"form3d_look_study",q)
        stage = result["stages"][-1]["regions"]
        self.assertEqual(stage["edge"]["gain"]["edges_px"],4.)
        self.assertEqual(stage["edge"]["error"]["tone"],0.)
        self.assertNotIn("edges_px",stage["blank"]["error"])
        self.assertEqual(stage["blank"]["gain"]["tone"],0.)
        with Session() as s, patch("form3d.fitting.reference.load", side_effect=[ref,Image.new("RGB",(24,32))]):
            with self.assertRaises(Problem):
                s.execute(dict(q,op="look_study"))
