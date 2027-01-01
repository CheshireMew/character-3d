"""Cross-module regressions exercise the public session with small authored meshes."""
import unittest
from unittest.mock import patch
from io import BytesIO
import numpy as np
from PIL import Image

from .session import Session
from .test_engine import sheet


def mark(view="front", **more):
    return dict(role="jaw",camera=dict(size=[100,100],view=view,width_mm=10,center_mm=[0,0,0]),
                polygon=[[30,30],[69,30],[69,69],[30,69]],**more)


class CharacterTests(unittest.TestCase):
    def setUp(self):
        self.s=Session()
        self.addCleanup(self.s.__exit__,None,None,None)
        self.run_op=self.s.execute

    def test_mapping(self):
        self.run_op(dict(op="create",sources=[sheet("face",0,0),sheet("hair",0,-1)]))
        design=dict(roles={"jaw":{"parts":[dict(part="face",faces=[[0,1]])]},
                           "head":{"parts":["face","hair"]}})
        self.run_op(dict(op="propose",base=0,design=design))
        hit=self.run_op(dict(op="character",rev=1,part="face",triangle=0))
        self.assertEqual(hit["roles"],["jaw","head"])
        self.assertEqual(self.run_op(dict(op="character",rev=1,part="face",triangle=1))["roles"],["head"])
        self.assertTrue(self.run_op(dict(op="diff",base=0,rev=1))["design_changed"])
        self.run_op(dict(op="apply",rev=1,if_rev=0))
        self.run_op(dict(op="restore",rev=0,if_rev=1))
        self.assertEqual(self.run_op(dict(op="character"))["design"],{})
        design["roles"]["jaw"]["parts"][0]["faces"]=[[0,4]]
        self.assertEqual(self.s.call(dict(op="propose",base=0,design=design))["error"]["code"],"mapping")

    def test_reference(self):
        ref=mark(landmarks={"chin":dict(part="face",vertex=0,pixel=[32,66])})
        self.run_op(dict(op="create",sources=[sheet("face",0,0),sheet("fringe",0,-1,.5)],
                         design=dict(roles={"jaw":{"parts":["face"]}},
                                     references=dict(primary=ref,check=mark(45,usage="holdout")))))
        report=self.run_op(dict(op="static_review",views=["front"],camera={"size":[64,64]}))
        r=report["registered"]["primary"]
        self.assertEqual(r["hidden_px"],100)
        self.assertAlmostEqual(r["bands"][0]["left"]["median_mm"],-1)
        request=dict(op="fit_reference",part="face",base=0,limit_mm=1,radius_mm=4,contour=True)
        self.assertFalse(self.s.call(dict(request,references=["check"]))["ok"])
        result=self.run_op(request)
        self.assertGreater(result["candidate"]["primary"]["visible_px"],r["visible_px"])
        self.assertEqual(result["candidate"]["check"]["usage"],"holdout")
        self.assertEqual(self.s.project.head,0)
        self.assertLessEqual(result["changes"][0]["peak_mm"],1.000001)

    def actor(self):
        bones=[dict(name="body",head_mm=[0,0,0]),dict(name="neck",head_mm=[0,0,10],parent="body")]
        d=dict(bones=dict(head="neck"),roles=dict(face_area=dict(parts=["face"],protect=True)),
               targets=dict(lid=dict(part="face",deltas={"1":[0,0,-1]}),lip=dict(part="lip",deltas={"3":[0,-1,0]})),
               expressions=dict(smile=dict(bind={"lid":.2,"lip":1}),blink=dict(bind={"lid":1})),
               poses=dict(rest={},talk=dict(expressions=dict(smile=.8),rotate={"neck":[30,10,5]},
                                             translate={"body":[0,2,0]})),
               motions=dict(hello=dict(keys=[[0,"rest"],[.5,"talk"],[1,"rest"]])))
        self.run_op(dict(op="create",rig=bones,sources=[dict(sheet("face",0,0,3),bind="neck"),
                         dict(sheet("lip",0,-.1),bind={"from":"face","bones":["neck"],"max_mm":1})],
                         design=d))

    def test_export(self):
        self.actor()
        result=self.run_op(dict(op="rig_export",atlas=dict(resolution=128),lod={"face":dict(ratio=.5,error_mm=1)}))
        self.assertLess(result["verification"]["animations"]["hello"]["peak_mm"],.001)
        self.assertEqual(result["verification"]["meshes"]["lip"]["targets"],["lip"])
        self.assertEqual(result["lod"]["face"]["state"],"protected")
        self.assertFalse(result["lod"]["face"]["reached"])
        self.assertIn("hello/1",result["verification"]["projections"])
        conflict=dict(poses=dict(invalid=dict(expressions=dict(blink=1,smile=1))))
        self.assertEqual(self.s.call(dict(op="propose",base=0,design=conflict))["error"]["code"],"expression_conflict")

    def test_skin_channels(self):
        from .delivery import skin_channels
        skin=np.array([[1,2,0,0,.8,.2,0,0],[2,1,0,0,.2,.8,0,0],[1,3,0,0,.8,.2,0,0]])
        locked=np.zeros(3,bool)
        channels=skin_channels(skin,2,locked)
        np.testing.assert_equal(locked,[False,False,True])
        np.testing.assert_allclose(channels,[[.8,.2],[.8,.2],[.8,0]])

    def test_lod(self):
        self.run_op(dict(op="create",sources=[dict(kind="loft",id="body",sides=32,
                      sections=[[i,0,0,5,5] for i in range(11)])],
                      design=dict(roles=dict(rim=dict(parts=[dict(part="body",faces=[[0,32]])],protect=True)))))
        result=self.run_op(dict(op="rig_export",lod={"body":dict(ratio=.75,error_mm=.5)}))
        self.assertLess(result["lod"]["body"]["after"],result["lod"]["body"]["before"])
        self.assertEqual(result["lod"]["body"]["reached"],
                         result["lod"]["body"]["after"]<=result["lod"]["body"]["target"])

    def test_pose(self):
        self.actor()
        self.run_op(dict(op="propose",base=0,design=dict(
            contacts={"touch":dict(a="lip",b="face",mode="clear",gap_mm=.15),
                      "near":dict(a="lip",b="face",mode="clear",gap_mm=.05)},
            seams={"corner":dict(a="face",b="lip",pairs=[[1,1]],tolerance_mm=3)})))
        result=self.run_op(dict(op="character_review",rev=1))
        self.assertEqual(result["cases"]["rest"]["contacts"]["touch"]["state"],"fail")
        self.assertEqual(result["cases"]["rest"]["contacts"]["near"]["state"],"pass")
        self.assertEqual(result["cases"]["rest"]["seams"]["corner"]["state"],"pass")
        self.assertEqual(result["cases"]["expression/blink"]["seams"]["corner"]["state"],"fail")
        self.assertGreater(result["cases"]["pose/talk"]["shape"]["face"]["peak_mm"],0)

    def test_hidden(self):
        p=sheet("bangs",0,0,2)
        other=sheet("temple",0,-1)
        other["vertices"][0][1]=1
        self.run_op(dict(op="create",sources=[p,other,sheet("outer",0,-3,3)],
                         design=dict(contacts={"root":dict(a="bangs",b="temple",mode="internal",views=["front"])})))
        check=self.run_op(dict(op="character_review"))
        self.assertEqual(check["cases"]["rest"]["contacts"]["root"]["state"],"hidden_samples")

    def test_uv(self):
        self.run_op(dict(op="create",sources=[dict(sheet("face",0,0,1),paint=dict(uv=[[0,0],[1,0],[1,1],[0,1]]))]))
        result=self.run_op(dict(op="character_review",resolution=64))
        self.assertEqual(result["uv"]["face"]["overlap_samples"],0)
        self.assertAlmostEqual(result["uv"]["face"]["stretch_p95"],1.)
        self.assertFalse(self.s.call(dict(op="rig_export",atlas=dict(parts=["face"])))["ok"])

    def test_split(self):
        shared=dict(shared=[[0,0,40],[0,-5,20]],split=.5,free=.8,left=[[-3,-4,0]],right=[[3,-4,0]])
        self.run_op(dict(op="create",sources=[dict(kind="locks",mode="fringe",steps=36,
                        edges=[dict(shared=[[-10,0,40],[-10,0,0]]),shared,dict(shared=[[10,0,40],[10,0,0]])],
                        spans=[dict(id="a",thick_mm=3),dict(id="b",thick_mm=1)])]))
        item=self.run_op(dict(op="character_review",uv=False))["cases"]["rest"]["seams"]["shared/a/b"]
        self.assertEqual(item["pairs"],38)
        self.assertEqual(item["peak_mm"],0)

    def test_anatomy(self):
        self.run_op(dict(op="create",sources=[dict(kind="head",id="head",center_mm=[0]*3),
            dict(kind="limb",id="arm",joints_mm=[[100,0,0],[115,0,-123],[120,-18,-256]],
                 radii_mm=[[28,24],[23,20],[17,14]]),
            dict(kind="hand",id="left",side=1,wrist_mm=[120,-18,-256],articulate=True),
            dict(kind="hand",id="right",side=-1,wrist_mm=[-120,-18,-256],articulate=True)]))
        proposal=self.run_op(dict(op="propose",base=0,edits=[
            dict(op="anatomy",part="head",set={"eyes":dict(tilt_deg=6)},limit_mm=3),
            dict(op="anatomy",part="left",set={"width_mm":73},limit_mm=4)]))
        self.s.project.cache.clear()
        review=self.run_op(dict(op="character_review",rev=proposal["rev"],uv=False))
        self.assertIn("expression/head.blink.L",review["cases"])
        self.assertEqual(review["failures"],[])
        self.assertGreater(review["cases"]["pose/left.point"]["shape"]["left"]["peak_mm"],10)
        self.assertEqual(len(self.s.project.scene(1)["arm"].origin["rings"]),5)
        self.assertEqual(self.s.project.scene(1)["head"].origin["_rig"][1]["head_mm"],
                         self.s.project.scene(1)["left"].origin["joints_mm"]["thumb"][0])
        self.assertEqual(len(review["cases"]["rest"]["shape"]["arm"]["section_ratios"]),5)
        swapped={"roles":{"leftEye":{"parts":["head.iris.R"],"side":"left"}}}
        self.assertEqual(self.s.call(dict(op="propose",base=1,design=swapped))["error"]["code"],"mapping")

    def test_reordered_faces_require_mapping(self):
        from dataclasses import replace
        from .geometry import Problem
        role=dict(parts=[dict(part="head",faces=[[0,1]])])
        self.run_op(dict(op="create",sources=[sheet("head",0,0)],design=dict(roles=dict(left=role))))
        p=self.s.project.scene(0)["head"]
        design=dict(self.s.project.design(0),materials={"head":dict(roughness=.3)})
        with self.assertRaises(Problem) as error:
            self.s.project.save(0,{"head":replace(p,f=p.f[::-1])},dict(op="propose",design=design))
        self.assertEqual(error.exception.code,"mapping")
        self.assertEqual(self.s.project.head,0)

    def test_eye_visibility(self):
        ref=dict(role="left",camera=dict(view="front",size=[160,120],width_mm=70,
                 center_mm=[33,-89,-21]),usage="holdout",layer="opening")
        left=dict(side="left",parts=["head."+n+".L" for n in ("sclera","pupil","iris","glint","lashes")])
        self.run_op(dict(op="create",sources=[dict(kind="head",id="head",center_mm=[0,0,0])],
                    design=dict(roles=dict(left=left),references=dict(close=ref),
                                poses=dict(half=dict(expressions={"head.blink.L":.5})))))
        out=self.run_op(dict(op="character_review",expressions=["head.blink.L","head.blink.R"],uv=False))
        rest=out["references"]["close"]
        self.assertGreater(rest["iris_visible_ratio"],.95)
        self.assertLess(rest["corners_px"]["inner"][0],rest["corners_px"]["outer"][0])
        blink=out["cases"]["expression/head.blink.L"]["eyes"]["close"]
        other=out["cases"]["expression/head.blink.R"]["eyes"]["close"]
        self.assertEqual(blink["visible_px"],0)
        self.assertEqual(other["visible_px"],rest["visible_px"])
        self.assertTrue(0<out["cases"]["pose/half"]["eyes"]["close"]["visible_px"]<rest["visible_px"])

    def test_registered_normal(self):
        grid=[[x,0,z] for z in range(-2,3) for x in range(-2,3)]
        faces=[face for i in range(20) if i%5!=4 for face in ([i,i+1,i+6],[i,i+6,i+5])]
        reference=mark(normals=__file__)
        self.run_op(dict(op="create",sources=[dict(kind="mesh",id="face",vertices=grid,triangles=faces)],
            design=dict(roles={"jaw":dict(parts=["face"])},references=dict(front=reference))))
        with patch("form3d.registration.Image.open",return_value=Image.new("RGBA",(100,100),(168,128,248,255))):
            out=self.run_op(dict(op="fit_reference",part="face",base=0,limit_mm=.5,radius_mm=3,normals=True))
        self.assertGreater(out["equations"]["normal"],0)
        self.assertGreater(out["changes"][0]["peak_mm"],0)
        a,b=[self.s.project.scene(i)["face"].v for i in (0,1)]
        self.assertTrue(np.array_equal(a[[0,4,20,24]],b[[0,4,20,24]]))

    def test_material_and_tamper(self):
        from .delivery import decode
        from .playcheck import verify
        from .geometry import Problem
        from .rig import model
        from .view import Renderer,Camera
        stream=BytesIO()
        Image.new("RGB",(8,8),(128,128,255)).save(stream,format="PNG")
        self.run_op(dict(op="create",sources=[dict(sheet("tab",0,0),paint=dict(
            uv=[[0,0],[1,0],[1,1],[0,1]],rgba=[.9,.6,.6,1]))],design=dict(materials=dict(
            tab=dict(base=__file__,normal=__file__,orm=__file__,emissive=__file__,alpha="MASK")))))
        parts=self.s.project.scene(0)
        design=self.s.project.design(0)
        with patch("pathlib.Path.read_bytes",return_value=stream.getvalue()):
            gl=decode(model(parts,design,rev=0))
            data=verify(gl,parts,parts,design,{},0)
            self.assertEqual(data["images"],1)
            self.assertIn("TANGENT",data["meshes"]["tab"]["channels"])
            gl.d["materials"][0]["alphaMode"]="BLEND"
            with self.assertRaises(Problem):
                verify(gl,parts,parts,design,{},0)
        self.s.renderer=Renderer()
        cam=Camera(dict(size=[64,64]),parts)
        for mode in ("checker","wireframe"):
            image=self.s.renderer.image(parts,cam,mode)
            self.assertGreater(len(image.getcolors(4096)),1)

    def test_hidden_and_ruffle(self):
        body=dict(kind="profile",id="torso",sections=[[0,65,56,48,0,2],[80,66,56,48,0,2]])
        skirt=dict(kind="wrap",id="cover",parent="torso",span=[0,1,0,1],samples=[48,12],
                   gap_mm=2,thick_mm=2,closed=True)
        trim=dict(kind="sewing",id="edge",parent="cover",detail="ruffle",edge="bottom",interval=[.3,.7],
                  count=5,turn_deg=23,layer="inner",width_mm=5,height_mm=.4)
        self.run_op(dict(op="create",sources=[body,skirt,trim],design=dict(
            roles=dict(under=dict(parts=["torso"],hidden=True),outer=dict(parts=["cover"],hidden=True)))))
        report=self.run_op(dict(op="character_review",views=["front"],uv=False))
        vis=report["cases"]["rest"]["visibility"]
        self.assertEqual(vis["under"]["state"],"hidden_samples")
        self.assertEqual(vis["outer"]["state"],"review")
        self.run_op(dict(op="propose",base=0,edits=[dict(op="reshape",part="edge",set=dict(phase_deg=30),limit_mm=3)]))
        a,b=[self.s.project.scene(i)["edge"].v for i in (0,1)]
        self.assertTrue(np.allclose(a[::4],b[::4]))
        self.assertFalse(np.allclose(a[1::4],b[1::4]))

    def test_clip_interpolation(self):
        from .studio.playback import runtime,tracks,sample_scene
        from .performance import pose_scene
        self.actor()
        p,d=self.s.project.scene(0),self.s.project.design(0)
        with runtime(p,d) as gl:
            channels=tracks(gl,"hello")
            half=sample_scene(gl,p,channels,.25)
            end=sample_scene(gl,p,channels,.5)
        target=pose_scene(p,d,d["poses"]["talk"])
        self.assertTrue(np.allclose(end["lip"].v,target["lip"].v,atol=.00001))
        self.assertFalse(np.allclose(half["face"].v,end["face"].v))
        self.assertFalse(np.allclose(half["face"].v,p["face"].v))

    def test_shared_uv_atlas(self):
        paint=dict(uv=[[.1,.1],[.9,.1],[.9,.9],[.1,.9]])
        self.run_op(dict(op="create",sources=[dict(sheet(k,0,y),paint=paint)
                                              for k,y in (("a",0),("b",2))]))
        cfg=dict(parts=["a","b"],pixels=[200,100],padding=3)
        report=self.run_op(dict(op="character_review",atlases=dict(skin=cfg)))
        atlas=report["atlases"]["skin"]
        self.assertEqual(atlas["overlap"],2)
        self.assertIn(dict(check="atlas",id="skin"),report["review"])
        self.assertAlmostEqual(atlas["parts"]["a"]["stretch_p95"],2.)
        self.assertAlmostEqual(atlas["texels_per_m"]["a"]["area_rms"],np.sqrt(3200)*1000,places=2)
        cfg["reuse"]=[["a#1","b#1"]]
        allowed=self.run_op(dict(op="character_review",atlases=dict(skin=cfg)))["atlases"]["skin"]
        # Two intersecting triangle pairs and two touching pairs inside the requested margin.
        self.assertEqual((allowed["state"],allowed["reuse"]),("measured",4))
        cfg["reuse"]=[["a","a#1"]]
        self.assertFalse(self.s.call(dict(op="character_review",atlases=dict(skin=cfg)))["ok"])

    def test_motion_seam_and_support(self):
        from .studio.playback import review
        self.actor()
        p,d=self.s.project.scene(0),self.s.project.design(0)
        timing=dict(root="body",loop="stationary",fps=8,tolerance_mm=.1,
                    supports=[dict(bone="body",start=.1,end=.9)])
        r=review(p,d,None,[dict(name="hello",times=[0,1],timing=timing)])["hello"]["timing"]
        self.assertAlmostEqual(r["root"]["distance_mm"],4,places=5)
        self.assertAlmostEqual(r["supports"][0]["peak_mm"],1.6,places=5)
        self.assertAlmostEqual(r["supports"][0]["worst"],.5)
        self.assertEqual(r["loop"]["peaks"]["translation_mm"]["error"],0)
        self.assertGreater(r["loop"]["peaks"]["translation_mm_step"]["error"],.5)
        self.assertEqual(r["state"],"fail")

    def test_joint_limits_and_unmoving_foot_above_floor(self):
        from types import SimpleNamespace
        from .studio.timing import measure
        nodes=[dict(name="knee",translation=[0,.512,0],children=[1]),
               dict(name="ankle",translation=[0,-.5,0],children=[2]),dict(name="toe")]
        gl=SimpleNamespace(d=dict(nodes=nodes))
        tracks={(2,"translation"):(np.array([0.,.43,1.]),
                 np.array([[0.,0.,.1],[0.,.1,.1],[0.,0.,.1]]),"LINEAR")}
        joint=dict(chain=["knee","ankle","toe"],axis=[-1,0,0],limits_deg=[76,110])
        foot=dict(bone="ankle",start=0,end=1,height_mm=0,tolerance_mm=1)
        r=measure(gl,tracks,dict(fps=1,bends=[joint],supports=[foot]))
        self.assertEqual({p["kind"] for p in r["failures"]},{"height","bend"})
        self.assertAlmostEqual(r["supports"][0]["gap_mm"],12)
        self.assertEqual(r["supports"][0]["peak_mm"],0)
        self.assertAlmostEqual(r["bends"][0]["maximum_deg"],135)
        self.assertEqual(r["bends"][0]["worst"],.43)
        # Reversing a local axis reverses the sign. Excluding the peak
        # and measuring at the actual sole should now pass both checks.
        reverse=dict(joint,axis=[1,0,0],limits_deg=[-108,-79],end=.1)
        r=measure(gl,tracks,dict(fps=1,bends=[reverse],supports=[dict(foot,offset_mm=[0,0,-12])]))
        self.assertEqual(r["state"],"pass")
        self.assertEqual(r["bends"][0]["samples"],2)
        self.assertAlmostEqual(r["bends"][0]["maximum_deg"],-90)
        self.assertEqual(measure(gl,tracks,dict(bends=[dict(chain=joint["chain"],limits_deg=[80,140])]))["state"],"pass")
        with self.assertRaises(ValueError):
            measure(gl,tracks,dict(bends=[dict(joint,axis=[0,0,1])]))

    def test_travel_loop(self):
        from .studio.timing import measure
        from .studio.playback import runtime
        self.actor()
        p,d=self.s.project.scene(0),self.s.project.design(0)
        channel=(np.array([0.,1.]),np.array([[0.,0.,0.],[.01,0.,0.]]),"LINEAR")
        rotation=(np.array([0.,1.]),np.array([[0.,0.,0.,1.],[0.,0.,0.,-1.]]),"LINEAR")
        with runtime(p,d) as gl:
            tracks={(0,"translation"):channel,(1,"rotation"):rotation}
            travel=measure(gl,tracks,dict(root="body",loop="travel"))
            self.assertEqual(travel["state"],"pass")
            self.assertAlmostEqual(travel["root"]["distance_mm"],10)
            self.assertEqual(measure(gl,tracks,dict(root="body",loop="stationary"))["state"],"fail")
            with self.assertRaises(ValueError):
                measure(gl,tracks,dict(root="absent",loop="travel"))

    def test_integrated_structure(self):
        self.run_op(dict(op="create",sources=[sheet("face",0,0)],
                         design=dict(roles={"jaw":{"parts":["face"]}},references=dict(primary=mark()),
                             structure=dict(profile=dict(registered="primary",regions=[dict(rect=[10,10,90,90],
                                 measure="width",select=["face"],key="jaw_mm")],targets={"jaw_mm":[1,1.5]},advice="narrow")))))
        result=self.run_op(dict(op="character_review"))
        self.assertEqual(result["structure"]["views"][0]["issues"][0]["actual"],2.)
        self.assertTrue(any(x["check"]=="structure" for x in result["review"]))
