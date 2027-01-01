"""Regressions for fixed portrait baselines, eye isolation and normal workflow."""
import math
import unittest

import numpy as np

from .project import encode
from .session import Session


class FaceReviewTests(unittest.TestCase):
    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.__exit__,None,None,None)
        self.run_op = self.session.execute
        self.head = dict(kind="head",id="hero",center_mm=[0,0,0],mouth=False)

    def test_tilt_mirror_and_independent_calibration(self):
        # Two mirrored eyes rotated together by 6 degrees. No per-eye rescaling.
        c,s = math.cos(math.radians(6)),math.sin(math.radians(6))
        def point(x,y):
            return [180+c*x-s*y,110+s*x+c*y]
        def eye(side):
            return dict(inner=point(20*side,0),outer=point(60*side,-4),
                        pupil=point(38*side,0),pupil_size=[6,8],
                        upper=point(38*side,-8),lower=point(38*side,12),
                        iris=[point(30*side,0),point(50*side,0)])
        both = dict(left=eye(-1),right=eye(1))
        base = dict(label="Start",size=[360,220],eyes=both,anchors=[point(-80,0),point(80,0)],
                    widths=dict(jaw=[point(-70,65),point(70,65)]))
        spec = dict(op="face_review",anchor="fixed",span=160,initial=base,
                    model=dict(label="Pass 3",size=[360,220],eyes=both,
                               widths=dict(jaw=[point(-69,76),point(69,76)])))
        r = self.run_op(spec)
        self.assertEqual(r["model"]["transform"],r["initial"]["transform"])
        self.assertAlmostEqual(r["model"]["transform"]["clockwise_deg"],-6)
        m = r["model"]["measurements"]
        self.assertAlmostEqual(m["pupil_distance"],76)
        self.assertEqual(r["vs_initial"]["different_heights"],["jaw"])
        for side in both:
            e = m["eyes"][side]
            self.assertAlmostEqual(e["tilt_deg"],5.71,places=2)
            self.assertEqual((e["from_inner_pct"],e["from_top_pct"],e["inward_pct"]),(45,40,10))
        self.assertFalse(self.session.call(dict(spec,model=dict(base,label="Pass 4")))["ok"])
        wrong = dict(base,anchors=[both["left"]["pupil"],both["right"]["pupil"]])
        self.assertFalse(self.session.call(dict(spec,initial=wrong))["ok"])
        self.assertFalse(self.session.call(dict(spec,model=dict(spec["model"],size=[720,440])))["ok"])

    def test_cumulative_and_single_layer(self):
        self.run_op(dict(op="create",sources=[self.head]))
        def propose(base,changes,allowed):
            return self.run_op(dict(op="propose",base=base,label="draft "+str(base+1),
                    editable=["hero."+n+".R" for n in allowed], protect=["hero","hero.brow.R"],
                    edits=[dict(op="eye_detail",part="hero."+n+".R",set=v,limit_mm=4)
                           for n,v in changes.items()]))
        a = propose(0,dict(pupil=dict(inward_pct=6,width_mm=5,height_mm=7),
                           sclera=dict(outer_lift_mm=-1)),["pupil","sclera","lashes"])
        front = self.run_op(dict(op="face_review",rev=a["rev"],base=0,head="hero",
                                 rows=dict(cheek=110),camera=dict(size=[800,800])))
        b = propose(a["rev"],dict(iris=dict(tones=["#351526","#c82838","#ef8674"]),
                                  lashes=dict(profile=[.5,1.1,1.3,.65])),["iris","lashes"])
        final = propose(b["rev"],dict(glint=dict(width_mm=2.2,height_mm=1.7,lean_mm=-.4)),["glint"])
        self.session.project.cache.clear()
        r = self.run_op(dict(front["repeat"],rev=final["rev"],show="current"))
        encode(r)
        self.assertEqual((r["active_rev"],r["base"],r["model"]["parent"],r["rev"]),(0,0,2,3))
        self.assertEqual(r["model"]["transform"],front["initial"]["transform"])
        self.assertEqual(set(r["last_step"]),{"hero.glint.R"})
        self.assertEqual(set(r["since_base"]),{"hero."+n+".R" for n in ("iris","lashes","glint","sclera","pupil")})
        self.assertEqual(r["vs_initial"]["sections"]["cheek"]["bare"],0)
        self.assertIn("vertex_color",r["since_base"]["hero.iris.R"])
        self.assertNotIn("uv",r["since_base"]["hero.iris.R"])
        self.assertNotIn("pupil_distance",r["model"]["measurements"])
        self.assertLess(r["vs_initial"]["eyes"]["left"]["tilt_deg"],-1)
        self.assertAlmostEqual(r["model"]["measurements"]["eyes"]["left"]["inward_pct"],6,delta=1.3)
        self.assertEqual(r["vs_initial"]["eyes"]["right"]["pupil_x"],0)
        self.assertEqual(front["model"]["measurements"],r["model"]["measurements"])
        # Local jaw work freezes the attachment triangles and all other meshes.
        jaw = dict(op="section_fit",part="hero",axis="x",bounds_mm=[-94,-50],
                   core_mm=[-30,30],fade_mm=10,targets_mm=[[-80,-47,47],[-65,-60,60]],limit_mm=3)
        changed = self.run_op(dict(op="propose",base=3,editable=["hero"],edits=[jaw]))
        self.assertEqual(changed["parts"],["hero"])
        next_rev = changed["rev"]
        a,b = [self.session.project.scene(v)["hero.pupil.R"] for v in (3,next_rev)]
        np.testing.assert_array_equal(a.v,b.v)
        # Whole-head parameter changes re-seat the eye in depth. Keep its local
        # dimensions, offsets and animation channels through regeneration.
        whole = self.run_op(dict(op="propose",base=next_rev,edits=[
            dict(op="anatomy",part="hero",set=dict(jaw=.71),limit_mm=4)]))
        b = self.session.project.scene(whole["rev"])["hero.pupil.R"]
        np.testing.assert_array_equal(a.v[:,[0,2]],b.v[:,[0,2]])
        self.assertEqual(a.origin["_eye_detail"],b.origin["_eye_detail"])
        self.assertEqual(set(a.origin["_shapes"]),set(b.origin["_shapes"]))

    def test_protection_and_missing_data(self):
        self.run_op(dict(op="create",sources=[self.head]))
        bad = dict(op="propose",base=0,protect=["hero.lashes.L"],edits=[
                   dict(op="eye_detail",part="hero.sclera.L",set=dict(outer_lift_mm=.45),limit_mm=2)])
        self.assertEqual(self.session.call(bad)["error"]["code"],"protected")
        bad["edits"][0].update(part="hero.pupil.R",set=dict(inward_pct=90))
        self.assertFalse(self.session.call(bad)["ok"])
        self.assertEqual(self.session.project.head,0)
        self.assertFalse(self.session.call(dict(op="face_review",show="series"))["ok"])
        self.assertFalse(self.session.call(dict(op="face_review",camera=dict(view="three")))["ok"])
        closed = self.run_op(dict(op="face_review",head="hero",expressions={"hero.blink":1},
                                  anchor="fixed",anchors=[[110,140],[210,140]],camera=dict(size=[320,320])))
        self.assertEqual(closed["state"],"partial")
        self.assertNotIn("pupil_distance",closed["model"]["measurements"])

    def test_build_on_final_revision(self):
        r = self.run_op(dict(sources=[self.head],repair=False,preview=False,
                             delivery=dict(atlas=False,appearance=False),
                             face_review=dict(head="hero",camera=dict(size=[480,480]))))
        report = r["checks"]["face"]
        self.assertEqual(report["rev"],r["rev"])
        self.assertEqual(report["state"],"measured")
        self.assertEqual(self.run_op(dict(op="build_status"))["checks"]["face"]["rev"],r["rev"])
        self.assertNotIn("face_review",r["options"])
