"""Checks for the model-to-render path. No input character, textures or files are written."""
import unittest

import numpy as np

from .rig import model
from .session import Session


class PatternTests(unittest.TestCase):
    def setUp(self):
        session = Session()
        self.addCleanup(session.__exit__, None, None, None)
        self.run_op = session.execute
        self.db = session.project

    def test_shared_edit_and_rig_export(self):
        base_edges=[dict(shared=[[x,-50,110],[x,-80,85],[x,-90,25]]) for x in (-25,-5,10,25)]
        locks=dict(kind="locks",mode="fringe",steps=12,edges=base_edges,
                   spans=[dict(id=n) for n in ("left","center","right")],
                   chains=[dict(name="bang",u=0.)])
        self.run_op(dict(op="create",sources=[locks],rig=[dict(name="Head",head_mm=[0,0,100])],
                         chains=[dict(name="bang",parent="Head",points_mm=[[0,-80,z] for z in (90,65,30)])]))
        update=dict(op="retrace",part="center",edge=1,limit_mm=5,
                    set=dict(shared=[[-5,-50,110],[-7,-80,85],[-6,-90,25]]))
        rev=self.run_op(dict(op="propose",base=0,edits=[update]))["rev"]
        self.db.cache.clear()
        scene=self.db.scene(rev)
        self.assertEqual([r["part"] for r in self.db.diff(0,rev)["changes"]],["left","center"])
        for part in scene.values():
            np.testing.assert_allclose(part.skin[:,4:].sum(1),1,atol=1.e-6)
        self.assertTrue(np.any((scene["center"].skin[:,4:]>0).sum(1)>1))
        self.assertEqual(model(scene)[:4],b"glTF")

    def test_ear_and_chest_relief(self):
        sources = [
            dict(kind="ear",id="pin",center_mm=[70,3,1510],side=1,
                 bind="Head"),
            dict(kind="profile",id="body",sides=64,steps=6,
                 sections=[[1100,150,80,80,0,2],[1300,155,95,80,0,2],[1430,110,70,65,0,2]]),
            dict(kind="locks",mode="side",against="body",spans=[{"id":"sideL"}],steps=34,
                 edges=[dict(shared=[[x,-48,h] for h in (1500,1405,1350,1300,1260,1210)])
                        for x in (12,30)])]
        self.run_op(dict(op="create",rig=[dict(name="Head",head_mm=[0,6,1446])],sources=sources))
        scene = self.db.scene(0)
        hair = scene["sideL"].v
        a,b,c = hair[scene["sideL"].f].transpose(1,0,2)
        self.assertTrue((np.linalg.norm(np.cross(b-a,c-a),axis=1)>0).all())
        chest = hair[np.abs(hair[:,2]-1300)<10]
        self.assertGreater(len(chest),0)
        self.assertLess(np.mean(chest[:,1]),-90)
        edit = dict(op="reshape",part="body",row=1,set={"front":102},limit_mm=12)
        rev = self.run_op(dict(op="propose",base=0,edits=[edit]))["rev"]
        changed = self.db.scene(rev)["sideL"].v
        self.assertLess(np.mean(changed[np.abs(hair[:,2]-1300)<10,1]),np.mean(chest[:,1])-4)
        self.assertGreater(np.ptp(scene["pin"].v[:,2]),46)

    def test_folds_seams_zipper_and_binding(self):
        rig=[dict(name="lower",head_mm=[0,0,0],tail_mm=[0,0,100]),
             dict(name="upper",head_mm=[0,0,100],tail_mm=[0,0,200])]
        sources=[dict(kind="profile",id="torso",sections=[[0,90,70,65,0,2],[200,73,60,58,0,2]],
                      bind=dict(bones=["lower","upper"]),steps=10),
                 dict(kind="wrap",id="shell",parent="torso",span=[0,1,0,1],closed=True,samples=[64,24],
                      thick_mm=1.8,folds=[dict(center=.25,width=.07,height_mm=4)])]
        for name,detail in zip(("edge","dart","tape","teeth","pull"),("piping","stitches","tape","teeth","pull")):
            sources.append(dict(kind="sewing",id=name,parent="shell",detail=detail,line=[[0,.03],[0,.96]]))
        self.run_op(dict(op="create",rig=rig,sources=sources))
        base = self.db.scene(0)
        change = dict(op="reshape",part="shell",limit_mm=32,set={"span":[0,1,.08,.985]})
        rev = self.run_op(dict(op="propose",base=0,edits=[change]))["rev"]
        after = self.db.scene(rev)
        for name in ("shell","edge","dart","tape","teeth","pull"):
            self.assertGreater(np.linalg.norm(after[name].v-base[name].v), .1)
            self.assertEqual(after[name].origin["bind"],"inherit")
            np.testing.assert_allclose(after[name].skin[:,4:].sum(1),1,atol=1.e-6)
        self.assertFalse(np.allclose(after["teeth"].skin,base["teeth"].skin))
