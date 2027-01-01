"""Small positive/negative probes for the character production path. No model files needed."""
from dataclasses import replace
import unittest
import numpy as np
from .session import Session
from .test_character import mark
from .test_engine import sheet
from .pose_review import face_gaps
from .performance import pose_scene


class IntegratedCharacter(unittest.TestCase):
    def setUp(self):
        self.s=Session()
        self.addCleanup(self.s.__exit__,None,None,None)
        self.run_op=self.s.execute

    def test_conflict_and_blind_camera(self):
        def view(pixel,usage="fit"):
            return mark(usage=usage,layer="isolated",landmarks={"a":dict(part="face",vertex=0,pixel=pixel)})
        refs=dict(a=view([35,59]),b=view([46,59]),hold=view([39,59],"holdout"))
        self.run_op(dict(op="create",sources=[sheet("face",0,0)],design=dict(
            roles={"jaw":dict(parts=["face"])},references=refs)))
        q=dict(op="fit_reference",base=0,part="face",radius_mm=2,limit_mm=1)
        self.assertEqual(self.s.call(q)["error"]["code"],"reference_conflict")
        report=self.run_op(dict(q,references=["a"]))
        self.assertEqual(report["agreement"]["recommendation"],"retain_base")
        self.assertEqual(self.s.project.head,0)
        self.assertLess(report["agreement"]["objective_after"],report["agreement"]["objective_before"])
        self.assertTrue(any(x["usage"]=="holdout" for x in report["agreement"]["regressions"]))

    def test_oral_seal_and_controls(self):
        self.run_op(dict(op="create",sources=[dict(kind="head",id="h",center_mm=[0]*3,bind="Head")],
                         rig=[dict(name="Head",head_mm=[0]*3)]))
        sc=self.s.project.scene(0)
        d=self.s.project.design(0)
        pose=dict(rotate=dict(Head=[1,-4,34]),expressions={"h.aa":1,"h.surprise":.8,"h.blink.L":.45})
        moved=pose_scene(sc,d,pose)
        gap=face_gaps(moved)["h/mouth"]
        self.assertGreater(gap["opening_mm"],11)
        self.assertEqual(gap["state"],"pass")
        p=moved["h.mouth"]
        moved["h.mouth"]=replace(p,v=p.v+[0,.5,0])
        self.assertEqual(face_gaps(moved)["h/mouth"]["state"],"fail")
        invalid=dict(poses=dict(look=dict(expressions={"h.lookLeft":1,"h.lookRight":1})))
        self.assertEqual(self.s.call(dict(op="propose",base=0,design=invalid))["error"]["code"],"expression_conflict")

    def test_body_joint_and_recovery(self):
        self.run_op(dict(op="create",sources=[dict(kind="body",id="actor"),
            dict(kind="head",id="face",center_mm=[0,0,1470],eyes=False,mouth=False,bind="actor_head")],
            design=dict(seams=dict(neck=dict(a="actor",b="face",rings=["neck","neck"])))))
        r=self.run_op(dict(op="propose",base=0,edits=[dict(op="anatomy",part="actor",set=dict(arm_mm=473),limit_mm=2)]))
        report=self.run_op(dict(op="character_review",rev=r["rev"],uv=False,stress=True))
        self.assertFalse(report["failures"])
        for name in ("stress/sit","stress/twist","stress/raiseLeft","stress/bendRight","pose/actor_Right.pinch"):
            row=report["cases"][name]
            self.assertEqual(row["shape"]["actor"]["pinched"],0)
            self.assertFalse(row["shape"]["actor"].get("reversed_triangles"))
            self.assertTrue(all(x["peak_mm"]<1.e-6 and not x["weight_mismatches"] for x in row["seams"].values()))
        self.s.project.apply(r["rev"],0)
        restored=self.s.project.restore(0,r["rev"])
        self.assertEqual(self.s.project.head,restored["rev"])
        self.assertGreater(restored["rev"],r["rev"])
        p=self.s.project.scene(restored["rev"])["actor"]
        self.assertFalse("arm_mm" in p.origin["_body"])

    def test_dynamic_trimming(self):
        def item(n,r,a,b,bind):
            return dict(kind="profile",id=n,sides=32,steps=6,sections=[[z,r,r,r,0,2] for z in (a,(a+b)*.5,b)],bind=bind)
        rule=dict(body="torso",cover="shirt",relation="layer",cut=True)
        self.run_op(dict(op="create",sources=[item("torso",40,-40,100,"body"),item("shirt",48,0,86,"seam")],
            rig=[dict(name="body",head_mm=[0]*3),dict(name="seam",head_mm=[0]*3,parent="body")],
            design=dict(poses=dict(rise=dict(translate=dict(seam=[0,0,25]))),wardrobe=dict(top=rule))))
        r=self.run_op(dict(op="rig_export",wardrobe=dict(resolution=160,views=[0,60,120,180,240,300])))
        trim=r["wardrobe"]["relations"]["top"]["parts"]["torso"]
        self.assertGreater(trim["safe_faces"],0)
        self.assertGreater(trim["exposed_in_motion"],0)
        self.assertFalse(r["wardrobe"]["holes"])
        self.assertEqual(len(self.s.project.scene(0)["torso"].f)-trim["safe_faces"],
                         r["verification"]["meshes"]["torso"]["triangles"])
        invalid=dict(materials=dict(shirt=dict(alpha="MASK")))
        self.assertFalse(self.s.call(dict(op="propose",design=invalid,base=0))["ok"])

    def test_bake_overlap_and_shading(self):
        from .baking import raster
        uv=np.array([[0,0],[1,0],[1,1],[0,1]],float)
        colors=np.array([[1.,.6,.41,1.],[.64,.7,.43,1.],[.82,.8,.55,1.],[.4,.3,.9,1.]])
        p=dict(sheet("silk",0,0),paint=dict(uv=uv.tolist(),rgba=colors.tolist()))
        self.run_op(dict(op="create",sources=[p]))
        r=self.run_op(dict(op="rig_export",bake=dict(parts=["silk"],resolution=64),appearance=dict(
            cameras=[dict(view="front",size=[96,96])])))
        self.assertEqual(r["verification"]["images"],1)
        self.assertNotIn("COLOR_0",r["verification"]["meshes"]["silk"]["channels"])
        self.assertFalse(r["verification"]["appearance"]["materials"]["silk"]["mismatch"])
        _,_,conflicts=raster(np.vstack([uv,uv]),np.array([[0,1,2],[4,5,6]]),np.vstack([colors,colors*.5]),32)
        self.assertGreater(conflicts,0)

    def test_quality_limit(self):
        self.run_op(dict(op="create",sources=[sheet("eye",0,0)],
                         design=dict(roles=dict(keep=dict(parts=["eye"],protect=True)))))
        r=self.run_op(dict(op="rig_export",budget=dict(triangles=1,changed_px=0)))
        self.assertEqual(r["budget"]["state"],"quality_limit")
        self.assertEqual(r["budget"]["after"],2)
        p=self.run_op(dict(op="character_profile",delivery=False))
        self.assertEqual(p["state"],"repeatable")

    def test_runtime_collision_and_gate(self):
        from .studio.inspection import check
        from .view import Renderer
        q=dict(op="create",sources=[dict(sheet("pin",0,0),bind="pinBone"),
                                      dict(sheet("coat",0,-1,2),bind="Chest")],
               rig=[dict(name="Chest",head_mm=[0]*3),dict(name="pinBone",head_mm=[0]*3,parent="Chest")],
               design=dict(poses=dict(a={},b=dict(rotate=dict(Chest=[0,0,22]))),
                  motions=dict(test=dict(keys=[[0,"a"],[.18,"b"]])),
                  contacts=dict(space=dict(a="pin",b="coat",mode="clear",gap_mm=2)),
                  drivers=dict(drop=dict(springs=[dict(node="pinBone",tail=[0,-.03,0],drag=.25,stiffness=.4)]))))
        self.run_op(q)
        self.assertEqual(self.s.call(dict(op="character_review",runtime=True,uv=False))["error"]["code"],"static_review")
        parts=self.s.project.scene(0)
        if self.s.renderer is None:
            self.s.renderer=Renderer()
        out=check(parts,self.s.project.design(0),self.s.renderer,True,parts,0)
        self.assertEqual(out["state"],"fail")
        self.assertEqual(out["physics"],"runtime")
        self.assertEqual(out["summary"]["first"]["id"],"space")
        self.assertEqual(len(out["frames"][0]["contacts"]["space"]["views"]),4)
        self.assertEqual([x["mode"] for x in out["frames"][-2:]],["rewind","seek"])

    def test_speech_and_fixed_framing(self):
        from pathlib import Path
        from .studio.inspection import check
        from .view import Renderer
        from .geometry import Problem
        track=str(Path(__file__).parent/"examples/speech.face.json")
        poses=dict(start={},end=dict(translate=dict(head=[4,0,0])))
        self.run_op(dict(op="create",sources=[dict(sheet("face",0,0,1),bind="head")],
             rig=[dict(name="head",head_mm=[0]*3)],design=dict(poses=poses,
             motions=dict(talk=dict(keys=[[0,"start"],[1,"end"]])),
             targets=dict(lid=dict(part="face",deltas={"2":[0,0,-1]}),lip=dict(part="face",deltas={"0":[0,-1,0]})),
             expressions=dict(blink=dict(bind={"lid":1}),aa=dict(bind={"lip":1})))))
        if self.s.renderer is None:
            self.s.renderer=Renderer()
        parts,d=self.s.project.scene(0),self.s.project.design(0)
        clip=dict(name="talk",face_track=track)
        req=dict(clips=[clip],framing=dict(close=dict(camera=dict(view="front",size=[100,100],width_mm=6),
                                                         parts=["face"],margin_px=1)))
        with self.assertRaises(Problem) as failure:
            check(parts,d,self.s.renderer,req,parts,0)
        self.assertEqual(failure.exception.details["missing"],["vowel"])
        clip["face_map"]={"vowel":"aa"}
        frames=check(parts,d,self.s.renderer,req,parts,0)["frames"]
        peak=next(x for x in frames if x["seconds"]==.25)
        self.assertAlmostEqual(peak["peak_vs_tracks_mm"]["face"],.7,places=5)
        self.assertEqual(frames[0]["framing"]["close/face"]["state"],"pass")
        self.assertLess(frames[-1]["framing"]["close/face"]["edges_px"]["right"],0)
        self.assertEqual(frames[-2]["framing"]["close/face"]["state"],"pass")
        # The body stops at 0.5 s. All speech samples continue on the 12 fps track.
        revised=self.run_op(dict(op="propose",base=0,design=dict(
            motions=dict(talk=dict(keys=[[0,"start"],[.5,"end"]])))))
        clip["tail"]="hold"
        check_tail=check(parts,self.s.project.design(revised["rev"]),self.s.renderer,req,parts,0)
        audit=check_tail["speech"]["talk"]
        self.assertEqual((audit["outside_clip"],audit["held_frames"],audit["unplayed_frames"]),(6,6,0))
        tail=[x for x in check_tail["frames"] if x["mode"]=="play" and x["seconds"]>.5]
        self.assertEqual(len(tail),6)
        self.assertTrue(all(abs(r["bodySeconds"]-.5)<1.e-6 for r in tail))
        self.assertAlmostEqual(tail[1]["faceControls"]["aa"],.69,places=5)

    def test_area_repair_and_morph_history(self):
        from .stabilize import expressions,area
        self.run_op(dict(op="create",sources=[sheet("face",0,0)]))
        part=self.s.project.scene(0)["face"]
        delta=np.zeros((1,len(part.v),3))
        delta[0,1]=part.v[0]-part.v[1]
        fixed=expressions(part.v,part.f,delta,np.ones((1,1)),.45)
        ratio=np.linalg.norm(area((part.v+fixed[0])[part.f]),axis=1)/np.linalg.norm(area(part.v[part.f]),axis=1)
        self.assertGreater(ratio.min(),.15)
        self.assertLessEqual(float(np.linalg.norm(fixed-delta,axis=2).max()),.45)
        rev=self.s.project.save(0,{"face":replace(part,morphs=fixed)},dict(op="propose"))["rev"]
        self.s.project.cache.pop(rev)
        self.assertTrue(np.array_equal(self.s.project.scene(rev)["face"].morphs,fixed))
        self.assertEqual(self.s.project.diff(0,rev)["morphs"],["face"])
        self.assertIsNone(self.s.project.scene(0)["face"].morphs)

    def test_hair_station_and_seam(self):
        from pathlib import Path
        from .hair_solid import T
        from .pose_review import seams
        path=Path(__file__).parent/"examples/nyxie-parting.json"
        self.run_op(dict(op="create",sources=[dict(kind="parted",id="hair",center_mm=[0,0,0],layout=str(path))]))
        part="hair.cascade.L"
        for side in ("L","R"):
            p=self.s.project.scene(0)["hair.cascade."+side]
            seam=p.origin["surface"]["hair.arc."+side]
            self.assertAlmostEqual(seam["min_thickness_mm"],.6)
            self.assertAlmostEqual(seam["gap_mm"],0.)
            self.assertLess(seam["tangent_deg"],1.e-5)
            self.assertLess(seam["curvature_jump_per_mm"],1.e-8)
            self.assertLess(seam["second_jump_per_mm"],1.e-8)
        changes=np.zeros((len(T),4))
        changes[:,3]=.05*np.sin(np.pi*T)
        request=dict(op="propose",base=0,edits=[dict(op="retrace",part=part,limit_mm=3,
                        set=dict(measured={"cascade.L":changes.tolist()}))])
        self.run_op(request)
        before=self.s.project.scene(0)
        after=self.s.project.scene(1)
        self.assertTrue(all(r["peak_mm"]<.00001 for r in seams(after,self.s.project.design(1)).values()))
        self.assertTrue(np.array_equal(before[part].v[-2],after[part].v[-2]))
        self.assertGreater(np.max(abs(before[part].v-after[part].v)),.03)
        request["edits"][0]["set"]["measured"]["cascade.L"][0][0]=2.
        self.assertFalse(self.s.call(request)["ok"])

    def test_unmeasured_visible_and_hidden(self):
        other=sheet("temple",0,-1)
        other["vertices"][0][1]=1
        rule=dict(a="bangs",b="temple",views=["front"],mode="internal")
        self.run_op(dict(op="create",sources=[sheet("bangs",0,0,2),other,sheet("accessory",4,-3,.1)],
                  design=dict(contacts=dict(outside=rule,through=dict(rule,mode="clear")))))
        report=self.run_op(dict(op="character_review",uv=False))
        checks=report["cases"]["rest"]["contacts"]
        self.assertEqual(checks["through"]["state"],"fail")
        self.assertEqual(checks["outside"]["state"],"review")
        self.assertEqual(report["coverage"]["untested_contacts"],["accessory"])

    def test_unverified_role_and_held_out_normals(self):
        self.run_op(dict(op="create",sources=[sheet("drape",0,0),sheet("pin",0,-1)],
              design=dict(roles=dict(jewels=dict(parts=["pin","drape"],region="accessory")))))
        result=self.run_op(dict(op="character"))
        self.assertTrue(any(r["part"]=="drape" for r in result["unconfirmed"]))
        from .fitting.agreement import compare
        r=dict(state="measured",camera=mark()["camera"],landmarks={},usage="holdout",normal_error_deg=5.)
        after=dict(r,normal_error_deg=7.)
        flags=compare(dict(v=r),dict(v=after),dict(references=dict(v=mark())))
        self.assertEqual(flags["recommendation"],"retain_base")
