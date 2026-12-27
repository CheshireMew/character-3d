"""Checks for the model-to-render path. No input character, textures or files are written."""
import json
from pathlib import Path
import unittest

import numpy as np

from .portrait import node
from .review import decode
from .rig import payload
from .session import Session


def example(name):
    path = Path(__file__).resolve().parents[1] / "examples" / "anime" / (name + ".json")
    return json.loads(path.read_text(encoding="utf-8"))


class PatternTests(unittest.TestCase):
    def setUp(self):
        session = Session()
        self.addCleanup(session.__exit__, None, None, None)
        self.run_op = session.execute
        self.db = session.project

    def test_shared_edit_and_layered_animation(self):
        self.run_op(dict(op="create", **example("shared")))
        base = self.db.scene(0)
        update = dict(op="retrace", part="sweepM", edge=1, limit_mm=12,
                      set={"shared":[[-6,-39,1668],[-25,-78,1628],[-34,-94,1580]]})
        rev = self.run_op(dict(op="propose",base=0,edits=[update]))["rev"]
        self.db.cache.clear()
        scene = self.db.scene(rev)
        changed = {name for name in scene if not np.array_equal(base[name].v, scene[name].v)}
        self.assertEqual(changed, {"sweepL","sweepM"})
        paint = dict(op="style",part="sweepM",set={"pilot":{"bands":{"streaks":[]}}})
        shown = self.run_op(dict(op="propose",base=rev,edits=[paint]))["rev"]
        self.assertEqual(set(self.db.scene(shown)["sweepM"].style["pilot"]["bands"]),{"brow","streaks"})
        self.assertEqual(set(scene["sweepM"].style["pilot"]["bands"]),{"brow"})
        for part in scene.values():
            self.assertEqual(part.art.shape,(len(part.v),6))
            np.testing.assert_allclose(part.skin[:,4:].sum(1), 1, atol=1.e-6)
        self.assertTrue(np.any((scene["sweepM"].skin[:,4:] > .001).sum(1)>1))
        model = payload({}, scene)
        options = dict(stiff=12,loose=8,damping=.48,air=1,inertia=.2,weight=6,limit=.24)
        data = node("studio",dict(**model,physics=True,chest="Head",duration=.25,fps=24,
                                  velocity=[.8,0,0],gust=.25,
                                  swings=[dict(chains=["fanL"],**options),
                                          dict(chains=["fanR"],over=["fanL"],**options)]))
        self.assertEqual(len(data["tracks"]),4)
        rotations = np.array([track["values"] for track in data["tracks"]]).reshape(4,7,4)
        np.testing.assert_allclose(np.linalg.norm(rotations,axis=2),1,atol=1.e-6)
        self.assertGreater(np.max(np.ptp(rotations,axis=1)), 1.e-5)

    def test_ear_and_chest_relief(self):
        sources = [
            dict(kind="ear",id="pin",center_mm=[70,3,1510],side=1,
                 style={"pilot":{"role":"ear"}},bind="Head"),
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
        job = dict(**payload({},scene),sets=["turn"])
        meta, posed = decode(node("studio",job,True),{},None)
        self.assertEqual([s["turned"] for s in meta["shots"]],list(range(0,151,5)))
        for name in ("pin","sideL"):
            np.testing.assert_allclose(posed[0][name].v, scene[name].v, atol=.001)
            self.assertIsNotNone(posed[0][name].art)

    def test_folds_seams_zipper_and_binding(self):
        self.run_op(dict(op="create", **example("sewing")))
        base = self.db.scene(0)
        change = dict(op="reshape",part="shell",limit_mm=32,set={"span":[0,1,.08,.985]})
        rev = self.run_op(dict(op="propose",base=0,edits=[change]))["rev"]
        after = self.db.scene(rev)
        for name in ("shell","edge","dart","tape","teeth","pull"):
            self.assertGreater(np.linalg.norm(after[name].v-base[name].v), .1)
            self.assertEqual(after[name].origin["bind"],"inherit")
            np.testing.assert_allclose(after[name].skin[:,4:].sum(1),1,atol=1.e-6)
        self.assertFalse(np.allclose(after["teeth"].skin,base["teeth"].skin))
