"""In-memory checks for manual review, geometric cuts and proposal lifecycle."""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import base64
import unittest
import zlib

import numpy as np
from .geometry import Part, loft
from .hair.contact_slice import measure
from .hair.workbench import FORMAT, flow, pick, project_key, stroke, wire
from .session import Session


def box(name, x, half=2.0):
    ring = np.array([[-1,-1],[1,-1],[1,1],[-1,1]])*half+[x,0]
    v,f = loft([np.c_[ring,np.full(4,z)] for z in (0,5,10)])
    return Part(name,v,f)


def mark(part, tri):
    face=part.f[tri]
    return dict(part=part.name,triangle=tri,vertices=face.tolist(),
                barycentric=[1/3]*3,point_mm=part.v[face].mean(0).tolist())


class LockReviewTests(unittest.TestCase):
    def test_projected_overlap_is_not_contact(self):
        a=box("a",0)
        row=measure(a,box("b",7),2.5)
        self.assertEqual(row["state"],"apart")
        self.assertAlmostEqual(row["side_overlap_mm"],4.)
        self.assertAlmostEqual(row["front_overlap_mm"],0.)
        self.assertAlmostEqual(row["edge_distance_mm"],3.)
        for x,half,z,state in [(4,2,2,"touch_or_cross"),(1,1.5,3,"touch_or_cross"),
                               (0,1,3,"nested"),(0,1,-1,"miss")]:
            self.assertEqual(measure(a,box("b",x,half),z)["state"],state)

    def test_flow_and_original_edges(self):
        def packed(a):
            return base64.b64encode(zlib.compress(a.tobytes())).decode()
        p=box("a",0)
        p=replace(p,origin={"_wire":packed(np.array([[0,1],[1,2]],"<u4")),
                  "_flow":packed(np.asarray(p.v[:,2]/10,"<f4"))})
        self.assertEqual(wire(p)[1].tolist(),[[0,1],[1,2]])
        a=pick(p,mark(p,4))
        a["at"]=.5
        trial=dict(delta_mm=[0,1,0],radius=.8,preserve_front=True)
        new=stroke(p,a,trial)
        np.testing.assert_array_equal(new.v[:,[0,2]],p.v[:,[0,2]])
        np.testing.assert_array_equal(new.v[:4],p.v[:4])
        np.testing.assert_allclose(new.v[4:8,1],p.v[4:8,1]+1)
        with self.assertRaises(ValueError):
            stroke(p,a,dict(trial,delta_mm=[1,1,0]))

    def test_revision_and_anchor_round_trip(self):
        path=Path(__file__).parent/"examples/hair/fork.json"
        with Session() as s:
            s.execute(dict(op="create",sources=[dict(kind="hair",recipe=str(path))]))
            db=s.project
            scene=db.scene(0)
            a,b=scene["hair.curl.L"],scene["hair.tip.L"]
            ai=int(np.argmin(abs(flow(a)[a.f].mean(1)-.64)))
            cam=dict(center_mm=[0,0,0],height_mm=350,yaw_deg=-58.4,elevation_deg=-50.9)
            data=dict(format=FORMAT,project=project_key(db),base=0,
                      a=mark(a,ai),b=mark(b,66),family=[a.name,b.name],intent="follow",
                      note="发梢顺着主束逐渐分开",camera=cam,
                      display=dict(tab="slice",scope="all",clip=False,level_mm=0,leak=False,wire=True,plain=False))
            request=dict(op="hair_feedback",feedback=data)
            self.assertFalse(s.execute(request)["proposed"])
            self.assertFalse(s.call(dict(request,propose=True))["ok"])
            x=dict(data,exposed=dict(pick=mark(b,11),camera=cam))
            y=dict(data,exposed=dict(pick=mark(b,16),camera=dict(cam,yaw_deg=90)))
            compared=s.execute(dict(request,feedback=x,against=y))["comparison"]
            self.assertGreater(compared["distance_mm"],0.)
            self.assertFalse(compared["same_face"])
            invalid=deepcopy(data)
            invalid["a"]["point_mm"][1]+=1
            self.assertEqual(s.call(dict(request,feedback=invalid))["error"]["code"],"mapping")
            data["trial"]=dict(delta_mm=[.2,0,0],radius=.22,preserve_front=False,width_pct=3,depth_pct=5)
            self.assertEqual(s.call(dict(request,limit_mm=.01))["error"]["code"],"limit")
            self.assertFalse(s.call(dict(request,feedback=dict(data,intent="protect")))["ok"])
            result=s.execute(dict(request,propose=True))
            self.assertEqual(db.head,0)
            self.assertEqual(result["parts"],[a.name])
            new=db.scene(result["rev"])
            np.testing.assert_array_equal(new[b.name].v,b.v)
            np.testing.assert_array_equal(new[a.name].v[:6],a.v[:6])
            self.assertGreater(result["change"]["peak_mm"],.05)
            self.assertIn("section",result)
            s.execute(dict(op="apply",rev=result["rev"],if_rev=0))
            self.assertTrue(s.execute(request)["stale"])
            self.assertEqual(s.call(dict(request,propose=True))["error"]["code"],"stale")
