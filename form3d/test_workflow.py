"""Check the automatic path through the same Session as the CLI."""
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from .session import Session
from .test_engine import sheet
from .test_character import mark


class AutomaticBuild(unittest.TestCase):
    def setUp(self):
        self.s=Session()
        self.addCleanup(self.s.__exit__,None,None,None)

    def build(self,**spec):
        return self.s.execute(dict(preview=False,delivery=dict(atlas=False,appearance=False),**spec))

    def test_bind_and_reuse(self):
        r=self.build(sources=[dict(kind="body",id="nova",hands=False),
                              dict(kind="head",id="face",eyes=False,mouth=False)])
        self.assertIn("auto/neck/face",r["cases"]["rest"]["seams"])
        self.assertEqual(self.s.project.scene(r["rev"])["face"].origin["bind"],"nova_head")
        self.assertGreater(r["coverage"]["stress"],0)
        self.assertFalse(any(case["seams"]["auto/neck/face"]["peak_mm"]>1.e-5 for case in r["cases"].values()))
        self.assertTrue(self.s.execute(dict(op="build_status"))["current"])

    def test_contact_block_and_explicit_rule(self):
        other=sheet("lens",0,-1)
        other["vertices"][0][1]=1
        out=self.build(sources=[sheet("fringe",0,0,2),other],
                       profile=dict(regions=dict(fringe="hair",lens="eye")))
        self.assertEqual(out["state"],"fail")
        self.assertEqual(out["delivery"]["state"],"blocked")
        self.assertEqual(out["coverage"]["contacts"],1)
        again=self.s.execute(dict(if_rev=out["rev"],preview=False))
        self.assertEqual(again["rev"],out["rev"])
        self.assertEqual(again["assembly"]["added"],{})
        self.assertFalse(self.s.call(dict(op="build",if_rev=-1))["ok"])
        rule=dict(a="lens",b="fringe",mode="internal")
        newer=self.build(design=dict(contacts={"auto/fringe/lens":None,"authored":rule}))
        self.assertEqual(newer["coverage"]["contact_rules"],{"authored":rule})
        self.assertFalse(self.s.execute(dict(op="build_status",run=1))["current"])

    def test_native_speech_and_gate(self):
        track=str(Path(__file__).with_name("examples")/"speech.face.json")
        report=self.build(sources=[dict(sheet("face",0,0),bind="Head")],
            rig=[dict(name="Head",head_mm=[0,0,0])],profile=dict(regions={"face":"face"},face_map={"vowel":"aa"}),
            design=dict(targets=dict(lid=dict(part="face",deltas={"2":[0,0,-.1]}),
                                     lip=dict(part="face",deltas={"0":[0,-.1,0]})),
                        expressions=dict(blink=dict(bind={"lid":1}),aa=dict(bind={"lip":1})),
                        poses=dict(start={},end=dict(rotate={"Head":[0,0,8]}))),
            speech=dict(face_track=track,keys=[[0,"start"],[.5,"end"]]))
        self.assertEqual(report["speech"]["frames"],13)
        self.assertEqual(report["runtime"]["state"],"pending")
        self.assertEqual(report["delivery"]["state"],"blocked")
        self.assertTrue(self.s.execute(dict(op="build_status"))["current"])
        d=self.s.project.design(report["rev"])
        self.assertEqual(len(d["motions"]["speech"]["keys"]),14)
        self.assertEqual(d["poses"]["speech.speech.6"]["rotate"]["Head"][2],8)
        self.assertAlmostEqual(d["poses"]["speech.speech.6"]["expressions"]["blink"],.92)
        self.assertIn("speech",self.s.execute(dict(op="rig_export"))["verification"]["animations"])

    def test_normal_and_local_color(self):
        grid=[[x,0,z] for z in range(-2,3) for x in range(-2,3)]
        faces=[face for i in range(20) if i%5!=4 for face in ([i,i+1,i+6],[i,i+6,i+5])]
        front=mark(normals=__file__,image=__file__,motifs={"patch":{"box":[32,32,65,65]}})
        with patch("form3d.registration.Image.open",return_value=Image.new("RGBA",(100,100),(168,128,248,255))):
            result=self.build(sources=[dict(kind="mesh",id="face",vertices=grid,triangles=faces)],
                              design=dict(roles={"jaw":dict(parts=["face"],region="face")},
                                          references=dict(front=front,hold=dict(front,usage="holdout"))))
        self.assertIn("delta_rgb",result["checks"]["references"]["front"]["motifs"]["patch"])
        action=result["repairs"][0]
        self.assertTrue(action["command"]["normals"])
        self.assertEqual(action["command"]["references"],["front"])
        self.assertIn("recheck",action)
        self.assertEqual(result["rev"],action["candidate"] if action["accepted"] else action["base"])

    def test_schema_and_profile_isolation(self):
        from .actor_plan import sources
        from .session import COMMANDS
        m=self.s.execute(dict(op="schema"))
        self.assertEqual(set(m["commands"]),set(COMMANDS))
        self.assertEqual(m["workflow"]["fields"],m["commands"]["build"])
        self.assertEqual(set(m["sources"]),set(m["source_fields"]))
        self.assertIn("bind",m["source_fields"]["head"])
        self.assertIn("layout",m["source_fields"]["parted"])
        self.assertIn("capture",m["workflow"]["fields"])
        self.assertIn("profiles",m["parting_flow"])
        self.assertIn("stabilize",m["edits"])
        q=dict(sources=[dict(kind="base",version="sick"),dict(kind="base",version="victoria-head")])
        a,b=sources(q,{})
        self.assertIn("surprise.L",a["controls"]["face"])
        self.assertNotIn("controls",b)
        self.assertNotIn("controls",q["sources"][0])

    def test_imported_fingers_require_chain_and_palm(self):
        from .stress import imported_gestures
        from .performance import transforms
        import numpy as np
        for side,sign in (("Left",1),("Right",-1)):
            wrist="Wrist"
            rig=[dict(name=wrist,head_mm=[0,0,0])]
            bones={side+"Hand":wrist}
            for digit,y in (("Index",-16),("Middle",0),("Ring",15),("Little",30),("Thumb",-8)):
                parent=wrist
                start=np.array([55*sign,y,0]) if digit!="Thumb" else np.array([12*sign,y,-9])
                step=np.array([20*sign,0,0]) if digit!="Thumb" else np.array([17*sign,-12,-6])
                for segment in ("Proximal","Intermediate","Distal"):
                    name=digit+segment+"_"+side[0]
                    rig.append(dict(name=name,parent=parent,head_mm=start.tolist(),tail_mm=(start+step).tolist()))
                    start=start+step
                    parent=name
            gestures=imported_gestures(rig,bones,side)
            self.assertEqual(len(gestures),4)
            matrices=transforms(rig,gestures["hand"+side+".pinch"])
            a,b=[(matrices[i]@np.r_[rig[i]["tail_mm"],1])[:3] for i in (3,15)]
            self.assertLess(np.linalg.norm(a-b),10)
            rig[-1]["parent"]=wrist
            self.assertFalse(imported_gestures(rig,bones,side))

    def test_pose_compression_with_morphs(self):
        from types import SimpleNamespace
        from .auto_repair import repairs
        p=SimpleNamespace(name="hand",origin=dict(kind="base"),locked=False,skin=object(),morphs=object())
        def spec(case):
            r=dict(cases={case:dict(shape=dict(hand=dict(collapsed=4)))})
            return list(repairs({"hand":p},{},r,{}))
        self.assertIn("weight_limit",spec("stress/handRight.pinch")[0])
        self.assertNotIn("weight_limit",spec("expression/blink")[0])
        p.locked=True
        self.assertEqual(spec("stress/handLeft.pinch"),[])
