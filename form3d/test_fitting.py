"""Public command boundaries and rejection cases. In-memory fixtures only."""
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path
from io import BytesIO
import numpy as np
from PIL import Image

from .session import Session
from .studio import clearance,invoke
from .geometry import Problem
from .fitting.reference import read
from .fitting.guard import guarded
from .fitting.settle import solve
from .test_engine import sheet


class FitTests(TestCase):
    def setUp(self):
        self.s=Session()
        self.addCleanup(self.s.__exit__,None,None,None)
        self.db=self.s.project
        self.cmd=self.s.execute

    def test_missing_second_ribbon(self):
        def photo(two):
            im=Image.new("RGB",(130,90),"white")
            im.paste("black",(12,10,44,70))
            if two:
                im.paste("black",(86,10,118,70))
            buf=BytesIO()
            im.save(buf,"PNG")
            buf.seek(0)
            return buf
        for two in (True,False):
            result=read(dict(image=photo(True),drawing=photo(two),mode="ink",zones=[
                dict(name="ribbons",sequence="horizontal",islands=2)]))
            self.assertEqual(bool(result["flagged"]),not two)
            self.assertEqual(len(result["zones"][0]["drawing"]["motifs"]),1+int(two))
        self.cmd(dict(op="create",sources=[sheet("face",0,0)]))
        ref=dict(image=photo(False),generated=True,source_art=dict(image=photo(True),mode="ink",
                 zones=[dict(name="ribbons",sequence="horizontal",islands=2)]))
        blocked=self.s.call(dict(op="structure_fit",config=dict(views=[dict(name="bad",reference=ref)])))
        self.assertEqual(blocked["error"]["code"],"drawing_mismatch")
        self.assertEqual(self.db.head,0)

    def test_star_instead_of_cross(self):
        from PIL import ImageDraw
        def shape(n,filled):
            im=Image.new("RGB",(120,120),"white")
            t=np.arange(2*n)*np.pi/n
            r=np.tile([46,18],n)
            pts=list(zip(60+r*np.sin(t),60-r*np.cos(t)))
            ImageDraw.Draw(im).polygon(pts,fill="black" if filled else None,outline="black",width=2)
            buf=BytesIO()
            im.save(buf,"PNG")
            buf.seek(0)
            return buf
        z=dict(name="pendant",shapes="filled",test=dict(shapes="enclosed"),min_span_px=30)
        for sides in (4,5):
            r=read(dict(image=shape(4,True),drawing=shape(sides,False),mode="ink",zones=[z]))
            self.assertEqual(r["zones"][0]["drawing"]["motifs"][0]["hull_corners"],sides)
            self.assertEqual(bool(r["flagged"]),sides==5)

    def test_gravity_holds_seams(self):
        sources=[]
        for name,x in (("left",-1),("right",0)):
            sources.append(dict(kind="mesh",id=name,
               vertices=[[x*10,0,10],[(x+1)*10,0,10],[(x+1)*10,4,0],[x*10,4,0]],
               triangles=[[0,1,2],[2,3,0]]))
        self.cmd(dict(op="create",sources=sources))
        scene=self.db.scene(0)
        d,r=solve(scene,dict(type="drape",parts=list(scene),steps=10,pin_z=dict(left=9,right=9)))
        self.assertEqual(r["common_seam_points"],2)
        np.testing.assert_allclose(d["left"][:2],0)
        self.assertLess(d["left"][2,2],0)
        np.testing.assert_allclose(d["left"][2],d["right"][3])
        _,status=guarded(scene,d,.8)
        self.assertEqual(status["flipped"],0)

    def test_guides_and_eye(self):
        self.cmd(dict(op="create",sources=[sheet("face",0,0)]))
        scene=self.db.scene(0)
        d,r=solve(scene,dict(type="eye",parts=["face"],center_mm=[2,0,0],radius_mm=[20]*3,tilt=.08))
        np.testing.assert_allclose(d["face"][:,[0,2]],0)
        self.assertGreater(r["max_depth_mm"],0)
        d,r=solve(scene,dict(type="locks",parts=["face"],guides_mm=[[[0,0,20],[0,0,15],[1,0,10],[4,0,5],[4,0,0]]]))
        self.assertEqual(r["root_motion_mm"],0)
        self.assertGreater(r["vertices"],0)

    def test_visible_rim_and_original_seam(self):
        from .fitting.study import rim_error
        from .fitting.join import bind
        y,x=np.mgrid[-50:51,-50:51]
        iris=(x/24)**2+(y/36)**2<=1
        notch=iris & ~((x>10)&(abs(y)<5))
        self.assertLess(rim_error(iris),.02)
        self.assertGreater(rim_error(notch),.06)
        sources=[sheet("face",0,0,10),dict(kind="mesh",id="lids",
            vertices=[[-2,-1,3],[3,-1,4],[1,1,3]],triangles=[[0,1,2]])]
        self.cmd(dict(op="create",sources=sources))
        scene=self.db.scene(0)
        d={n:np.zeros_like(p.v) for n,p in scene.items()}
        d["lids"][:,1]=1.
        r=bind(scene,d,"lids","face")
        self.assertGreaterEqual(r["points"],2)
        self.assertLess(r["residual_mm"],r["initial_mm"])
        self.assertAlmostEqual(bind(scene,d,"lids","face",measure=True),r["residual_mm"])

    def test_plies_retest_after_correction(self):
        from .fitting.plies import conflicts,reconcile
        self.cmd(dict(op="create",sources=[sheet("front",0,0,5),sheet("back",0,.3,5)]))
        scene=self.db.scene(0)
        names=list(scene)
        base=conflicts(scene,names)
        d={n:np.zeros_like(p.v) for n,p in scene.items()}
        d["front"][:,1]=[.1,.5,.1,.1]
        trial,_=guarded(scene,d,1.)
        self.assertTrue(any(conflicts(trial,names).values()))
        result,stats=reconcile(scene,trial,names,base)
        self.assertFalse(any(conflicts(result,names).values()))
        self.assertGreater(stats["correction_mm"],0.)
        np.testing.assert_allclose(result["back"].v,scene["back"].v)

    def test_fit_includes_unseen_angle_in_review(self):
        self.cmd(dict(op="create",sources=[sheet("face",0,0,6)]))
        def view(angle,name):
            return dict(name=name,only=["face"],camera=dict(view=angle,size=[80,80],width_mm=50,
                center_mm=[0,0,0]),regions=[dict(key="span",measure="coverage",select=["face"],
                rect=[0,0,80,80])],targets={"span":[0,1]})
        action=dict(parts=["face"],type="eye",center_mm=[1,0,0],radius_mm=[20]*3,tilt=.1)
        views=[view(0,"front"),view(360,"duplicate"),
               dict(view(70,"unseen"),usage="holdout",targets={"span":[.9,1]})]
        q=dict(op="structure_fit",config=dict(views=views),actions=[action],enqueue=True)
        with self.assertRaisesRegex(Problem,"角度"):
            self.cmd(q)
        views[1]=view(32,"second")
        initial=self.cmd(dict(q,enqueue=False))
        self.assertEqual(initial["rev"],0)
        self.assertEqual(initial["actions"][0]["reason"],"within_targets")
        views[1]["regions"][0]["rect"]=[40,0,80,80]
        views[1]["targets"]["span"]=[.058,1]
        action["tilt"]=.5
        r=self.cmd(q)
        self.assertEqual((r["rev"],self.db.head),(1,0))
        self.assertEqual(len(r["actions"][0]["before"]),2)
        self.assertEqual(len(r["audit"]["views"]),3)
        self.assertEqual(r["audit"]["task_ids"],[1])
        self.assertEqual(self.cmd(dict(op="review_queue"))["tasks"][0]["rev"],1)

    def test_issue_is_not_closed_by_new_scan(self):
        self.cmd(dict(op="create",sources=[sheet("face",0,0)]))
        view=dict(name="front",only=["face"],camera=dict(view=0,size=[80,80],width_mm=50,center_mm=[0,0,0]),
                  regions=[dict(key="span",measure="coverage",select=["face"],rect=[0,0,80,80])],
                  targets=dict(span=[.97,1]),advice="Check the frame")
        q=dict(op="structure_audit",config=dict(views=[view]),enqueue=True)
        self.assertEqual(self.cmd(q)["task_ids"],[1])
        self.assertEqual(self.cmd(q)["task_ids"],[1])
        view["targets"]["span"]=[0,1]
        self.assertEqual(self.cmd(q)["task_ids"],[])
        self.assertEqual(self.cmd(dict(op="review_queue"))["open_ids"],[1])
        action=dict(parts=["face"],type="eye",center_mm=[1,0,0],radius_mm=[20]*3,tilt=.1)
        with self.assertRaisesRegex(Problem,"角度"):
            self.cmd(dict(op="structure_fit",config=q["config"],actions=[action]))

    def test_editable_cut(self):
        p=dict(kind="panel",id="outer",mirror=True,thick_mm=.3,samples=[4,14],
               cut=dict(center_y_mm=1,stations=[[0,70,1,25],[50,55,.8,10],[100,20,.1,0]]),
               rails=[[25,90,2],[66,57,-2],[95,12,3],[150,31,-4],[180,19,4]])
        self.cmd(dict(op="create",sources=[p]))
        edit=dict(op="reshape",part="outer",row=2,set=dict(height_mm=9),limit_mm=10)
        rev=self.cmd(dict(op="propose",edits=[edit],base=0))["rev"]
        self.assertEqual(self.db.scene(rev)["outer"].origin["rails"][2],[95,9,3])
        self.assertEqual(self.db.head,0)
        with self.assertRaises(Problem):
            self.cmd(dict(op="propose",base=0,edits=[dict(edit,set=dict(angle_deg=190))]))

    def test_gate_and_evidence(self):
        item=dict(changed=[],character="test",version="v",files={})
        with patch.object(clearance.reg,"status",return_value=item),patch.object(clearance,"check",return_value=dict(approved=False,reason="absent")):
            for cmd in ("serve","render","arrange","plan","check","compose"):
                with self.subTest(cmd=cmd),self.assertRaisesRegex(ValueError,"absent"):
                    invoke(cmd,item,[])
        self.cmd(dict(op="create",sources=[dict(kind="loft",id="body",sections=[[0,0,0,6,6],[20,0,0,5,5]])]))
        with self.assertRaises(Problem):
            clearance.require_project(self.db,0)
        with self.assertRaises(Problem):
            self.cmd(dict(op="character_review",uv=False,clips=["walk"]))
        with self.assertRaisesRegex(Problem,"独立复审"):
            self.cmd(dict(op="render",clip="walk",seconds=.3))
        with self.assertRaisesRegex(Problem,"独立复审"):
            self.cmd(dict(op="pose_scan",follow=[]))
        with self.assertRaisesRegex(Problem,"独立复审"):
            self.cmd(dict(op="writeback",rev=0,follow=[],out="never.blend"))
        self.assertEqual(clearance._angles([{"view":{"yaw_deg":-90,"elevation_deg":0}},
                                          {"view":{"yaw_deg":0,"elevation_deg":15}}]),{270})
        self.cmd(dict(op="review_open",parts=["body"],title="body"))
        with patch.object(Path,"open",side_effect=lambda *a,**k:BytesIO()),patch.object(Path,"is_file",return_value=True):
            self.cmd(dict(op="static_review",task=1,authors=["A"],views=["front","side","back"],camera=dict(size=[80,80]),out="memory.png",mode="studio"))
            self.cmd(dict(op="review_verdict",task=1,round=1,rev=0,reviewer="B",verdict="accept",note="fixture"))
            # Pure memory images cannot release motion. A matching file is required.
            with self.assertRaises(Problem):
                clearance.require_project(self.db,0)
            from .review import queue
            status=queue(self.db)
            status["tasks"][0]["rounds"][0]["file"]={"size":2}
            with patch("form3d.review.queue",return_value=status),patch("form3d.file_info.stamp",return_value={"size":2}):
                clearance.require_project(self.db,0)
                with self.assertRaises(Problem):
                    clearance.require_project(self.db,1)
                status["tasks"][0]["rounds"][0]["file"]["size"]=3
                with self.assertRaises(Problem):
                    clearance.require_project(self.db,0)
