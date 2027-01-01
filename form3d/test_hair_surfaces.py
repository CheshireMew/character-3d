"""Construction and edit invariants for shared, joined and independent hair."""
from dataclasses import replace
import json
from pathlib import Path
import unittest

import numpy as np

from . import fork
from .geometry import Problem
from .hair.engine import Design, document
from .hair.junction import web
from .hair.recipes import parent_path
from .hair.scene import collection
from .hair.workbench import wire
from .session import Session


def example(name):
    return json.loads((Path(__file__).parent/"examples"/"hair"/(name+".json")).read_text("utf8"))


class HairSurfaceTests(unittest.TestCase):
    def test_both_skins_meet_until_release(self):
        create,check=example("continuous-locks")
        row=create["sources"][0]
        with Session() as s:
            s.execute(create)
            left,right=s.execute(check)["parts"]
            for item in (left,right):
                self.assertTrue(item["closed_single"])
                self.assertEqual(item["self_intersections"],0)
                self.assertAlmostEqual(item["surface"]["min_thickness_mm"],1.2)
            scene=s.project.scene(0)
            a,b=scene["L"],scene["R"]
            x,y=[part.v.reshape(2,-1,9,3)[:,::-1] for part in (a,b)]
            joined=np.linspace(0,1,x.shape[1])<=row["edges"][1]["split"]
            np.testing.assert_allclose(x[:,joined,-1],y[:,joined,0],atol=1e-9)
            u=x[:,joined,-1]-x[:,joined,-2]
            v=y[:,joined,1]-y[:,joined,0]
            np.testing.assert_allclose(np.cross(u,v),0,atol=1e-9)
            self.assertTrue(np.all((u*v).sum(-1)>0))
            self.assertTrue(np.all(y[:,~joined,0,0]>x[:,~joined,-1,0]))
            self.assertEqual(len(wire(a)[1]),2*len(a.v)-4)
            # A change to the right lock alone must invalidate the left lock's seam.
            moved=b.v.copy()
            moved[-9,0]+=.03
            with self.assertRaisesRegex(Problem,"共边"):
                s.project.save(0,dict(scene,R=replace(b,v=moved)),dict(op="propose"))
            self.assertEqual(s.project.head,0)

    def test_physical_second_derivatives_on_and_between_rows(self):
        from .hair.curvature import sample_patch
        create,check=example("continuous-locks")
        with Session() as s:
            s.execute(create)
            scene=s.project.scene(0)
            a,b=scene["L"],scene["R"]
            ia,ib=np.asarray(a.origin["_shared_next"]["pairs"]).T
            derivatives=[]
            for p,ids,sign in ((a,ia,-1),(b,ib,1)):
                net=p.v[ids[:,None]+sign*np.arange(4)].reshape(2,-1,4,3).swapaxes(0,1)
                # Recover physical derivatives from four actual samples per
                # cubic. Include positions which are not mesh stations.
                stations=np.linspace(0,len(net)-1,3*len(net)-2)
                points=sample_patch(net,stations,np.arange(4)/3.)
                p0,p1,p2,p3=points.transpose(2,0,1,3)
                d=sign*(-11*p0+18*p1-9*p2+2*p3)/2
                dd=9*(2*p0-5*p1+4*p2-p3)
                speed=np.linalg.norm(d,axis=-1,keepdims=True)
                derivatives.append((p0,d/speed,dd/speed**2))
            np.testing.assert_allclose(derivatives[0],derivatives[1],atol=1.e-9,rtol=0.)
            self.assertGreater(np.linalg.norm(derivatives[0][2],axis=-1).max(),.01)
            self.assertLess(s.execute(check)["parts"][0]["surface"]["curvature_jump_per_mm"],1.e-8)
            # Keep the common position and first handles exactly in place.
            # An edit to the second handle on either skin alone must fail.
            for idx in (ib[3],ib[-4]):
                moved=b.v.copy()
                moved[idx+2,1]+=.01
                with self.assertRaisesRegex(Problem,"二阶"):
                    s.project.save(0,dict(scene,R=replace(b,v=moved)),dict(op="propose"))

    def test_neck_and_every_tip_on_the_assembled_mesh(self):
        row=example("nyxie-web")[0]["sources"][0]
        p=web(row)
        report=p.origin["surface"]
        self.assertLess(max(report["fork_deg"]),2)
        self.assertAlmostEqual(report["min_thickness_mm"],1.2)
        self.assertTrue(report["taper"])
        self.assertLess(report["curvature_jump_per_mm"],1.e-8)
        self.assertLess(report["second_jump_per_mm"],1.e-8)
        self.assertLess(report["speed_jump"],1.e-8)
        c=row["columns"]
        start=(row["steps"]+1)*2*(len(row["tips"])*c+1)
        stride=(row["tail_steps"]-1)*2*(c+1)+1
        np.testing.assert_allclose(p.v[start+stride-1::stride],[r["end_mm"] for r in row["tips"]])
        # Fit independent cubics from the stored shaft and individual blade
        # rows. Compare raw derivatives, including their nonzero acceleration.
        from scipy.interpolate import CubicSpline
        trunk=p.v[:start].reshape(row["steps"]+1,2,-1,3)
        x,y=np.asarray(p.origin["_neck_mm"])
        for j in range(len(row["tips"])):
            left=trunk[-4:,:,j*c:(j+1)*c+1]
            index=start+j*stride
            right=p.v[index:index+6*(c+1)].reshape(3,2,c+1,3)
            f=CubicSpline(x[::-1],left)
            g=CubicSpline(y,np.concatenate([left[-1:],right]))
            for order in (0,1,2):
                np.testing.assert_allclose(f(0.,order),g(0.,order),atol=1e-9,rtol=0.)
            self.assertGreater(np.linalg.norm(f(0.,2)),1.e-6)
        with self.assertRaisesRegex(Problem,"分叉入口"):
            web(dict(row,max_fork_deg=.03))
        with self.assertRaisesRegex(Problem,"弯折过急") as failure:
            web(dict(row,min_bend_radius_mm=20))
        self.assertTrue(failure.exception.details["location"]["zone"].startswith("tip-"))

    def test_thickness_and_inherited_track(self):
        spec=document(example("fork"))
        spec["recipe"]["sides"]=10
        spec["locks"]["tip.L"]["follow_range"]=[.15,.56]
        spec["rules"]=[dict(kind="thickness",lock="curl.L",mm=8,range=[.27,.72],adjust=True,limit_mm=4)]
        design=Design(spec)
        design.require_valid()
        self.assertAlmostEqual(design.rules[0]["measured_mm"],8.)
        base,child=design.locks["curl.L"],design.locks["tip.L"]
        t=np.linspace(0,1,len(child.points))
        path=parent_path(base,spec["locks"]["tip.L"],t)[0]
        np.testing.assert_allclose(child.points[t<=.15],path[t<=.15])
        np.testing.assert_allclose(child.points[-1]-path[-1],[-15,-13,-6])
        self.assertEqual(child.profile[-1,2],0.)
        with Session() as s:
            s.execute(dict(op="create",sources=[dict(kind="hair",recipe=spec)]))
            parts,_=collection(s.project.scene(0))
            p=parts["hair.curl.L"]
            row=dict(parent="curl.L",side=-1,at=.28,share=.47,follow_range=[.12,.5],
                     sweep=[[0,0,0,0,0],[.54,6,2,0,37],[1,11,3,4,-12]])
            cut,report=fork.split({p.name:p},{"wisp":row})
            self.assertLess(report["wisp"]["root_gap_mm"],.2)
            self.assertGreater(report["wisp"]["tip_gap_mm"],3.)
            self.assertEqual(cut["hair.wisp"].guide[-1,5],0.)
        spec["rules"][0]["limit_mm"]=0.
        with self.assertRaisesRegex(ValueError,"thickness"):
            Design(spec).require_valid()
        spec["rules"][0]["range"]=[.2,1]
        with self.assertRaisesRegex(ValueError,"尖端厚度"):
            Design(spec)
