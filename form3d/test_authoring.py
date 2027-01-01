"""In-memory contract checks for parameter recovery, clothing links and construction."""
import unittest

import numpy as np

from .session import Session


def torso():
    return dict(kind="profile", id="body", sides=32, steps=3,
                sections=[[0,12,10,8,2,2],[10,14,13,10,0,3],[20,11,10,9,2,2]],
                ridge=[[0,0,5],[10,2,4],[20,0,3]])


def layers():
    return [torso(), dict(kind="wrap", id="belt", parent="body", samples=[32,6],
                          span=[0,1,.3,.7], thick_mm=.7, gap_mm=.4, closed=True),
            dict(kind="wrap", id="plate", parent="belt", samples=[10,4],
                 span=[-.06,.06,.2,.8], thick_mm=.3, gap_mm=.02)]


def change(**values):
    return dict(op="reshape",part="body",row=1,limit_mm=4,set=values)


class AuthoringTests(unittest.TestCase):
    def setUp(self):
        self.engine = Session()
        self.addCleanup(self.engine.__exit__, None, None, None)
        self.run_op = self.engine.execute
        self.db = self.engine.project

    def propose(self, base, *edits):
        return self.run_op(dict(op="propose", base=base, edits=list(edits)))["rev"]

    def test_profile_roundtrip(self):
        self.run_op(dict(op="create",sources=[torso()]))
        original = self.db.scene(0)["body"]
        self.assertAlmostEqual(original.v[96,1], -15.)
        first = self.propose(0, change(power=5))
        new = self.db.scene(first)["body"]
        np.testing.assert_allclose(original.v[96::8],new.v[96::8],atol=1e-12)
        self.assertLess(new.v[100,1], original.v[100,1])
        self.db.cache.clear()
        self.assertEqual(self.db.scene(first)["body"].origin["sections"][1][5],5)
        second = self.propose(first,dict(op="reshape",part="body",ridge=1,set={"lift":3},limit_mm=2))
        self.assertAlmostEqual(self.db.scene(second)["body"].v[96,1], -16.)
        self.assertEqual(self.db.head,0)
        self.assertEqual(self.db.scene(0)["body"].origin["sections"][1][5],3)

    def test_layers_and_conflicts(self):
        self.run_op(dict(op="create",sources=layers()))
        for p in self.db.scene(0).values():
            edges = p.f[:, [[0,1],[1,2],[2,0]]].reshape(-1,2)
            self.assertEqual(set(map(tuple,edges)),set(map(tuple,edges[:,::-1])))
        first = self.propose(0,change(front=15))
        second = self.propose(0,dict(op="reshape",part="plate",set={"thick_mm":.45},limit_mm=1))
        self.assertEqual(self.db.version(first)[1]["parts"],["body","belt","plate"])
        self.assertEqual(self.engine.call(dict(op="merge",left=first,right=second))["error"]["code"],"conflict")
        self.db.apply(first,0)
        restored = self.db.restore(0, first)["head"]
        self.db.cache.clear()
        self.assertEqual(self.db.diff(0,restored)["changes"],[])

    def test_protected_link(self):
        parts = layers()
        parts[-1]["locked"] = True
        self.run_op(dict(op="create",sources=parts))
        rejected = self.engine.call(dict(op="propose",base=0,edits=[change(front=14)]))
        self.assertEqual(rejected["error"]["code"],"locked")
        self.assertEqual(len(self.db.history()["versions"]),1)
        # The same locked plate must allow an unrelated edit behind the belt.
        rev = self.propose(0,change(back=11))
        self.assertNotIn("plate",self.db.version(rev)[1]["parts"])

    def test_bent_badge_reloads_and_follows_parent(self):
        item = dict(kind="drape", id="badge", parent="plate", span=[.1,.9,.1,.9],
                    input=dict(kind="mesh", vertices=[[0,0,0],[3,0,0],[2,2,.3],[0,1,0]],
                               triangles=[[0,1,2],[2,3,0]]))
        self.run_op(dict(op="create",sources=layers()+[item]))
        first = self.propose(0,change(front=14))
        self.db.cache.clear()
        self.assertLess(self.db.scene(first)["badge"].v[1,1],self.db.scene(0)["badge"].v[1,1])
        second = self.propose(first,dict(op="reshape",part="badge",set={"gap_mm":.2},limit_mm=.4))
        motion = self.db.diff(first,second)["changes"]
        self.assertEqual(len(motion),1)
        self.assertAlmostEqual(motion[0]["peak_mm"],.2)

    def test_style_only_is_restorable(self):
        self.run_op(dict(op="create",sources=[torso()]))
        first = self.propose(0,dict(op="style",part="body",set={"face":[0,-5,10,6,.15],"eyes":{"tilt":3}}))
        second = self.propose(first,dict(op="style",part="body",set={"eyes":{"closed":1}}))
        self.db.cache.clear()
        self.assertEqual(self.db.scene(second)["body"].style["eyes"],dict(tilt=3,closed=1))
        self.assertEqual(self.db.diff(first,second)["changes"],[])
        self.assertEqual(self.db.diff(first,second)["styles"],["body"])
        self.db.apply(first,0)
        self.db.restore(0,first)
        self.db.cache.clear()
        self.assertIsNone(self.db.scene(self.db.head)["body"].style)

    def test_refined_cut(self):
        src = dict(kind="processed", id="trimmed", input=torso(),
                   refine=dict(edge_mm=2.4,center_mm=[0,-12,6],radius_mm=6),
                   trim=dict(point_mm=[0,0,5.5],normal=[0,0,1]))
        self.run_op(dict(op="create",sources=[src]))
        part = self.db.scene(0)["trimmed"]
        result = self.run_op(dict(op="rims",part="trimmed"))["rims"]
        self.assertEqual(len(result),1)
        self.assertTrue(result[0]["closed"])
        np.testing.assert_allclose(np.array(result[0]["points_mm"])[:,2],5.5)
        edges = part.f[:, [[0,1],[1,2],[2,0]]].reshape(-1,2)
        _,counts = np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
        self.assertEqual((counts==1).sum(),len(result[0]["vertices"])-1)

    def test_distance_field(self):
        src = dict(kind="field",id="joint",bounds_mm=[[-18,-18,-22],[18,18,17]],cell_mm=1.2,
                   shapes=[dict(center=[0,0,0],radii=[10,12,9]),
                           dict(start=[0,0,0],end=[0,0,-14],radius_mm=5,smooth_mm=3)])
        self.run_op(dict(op="create",sources=[src]))
        part = self.db.scene(0)["joint"]
        self.assertTrue(np.isfinite(part.normals).all())
        self.assertLess(part.bounds[0,2],-18.5)
        self.assertGreater(part.normals[part.v[:,2].argmax(),2],.8)
