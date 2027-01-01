"""Small in-memory cases for independent revisions, paired sewing and directional coverage."""
import unittest
import numpy as np

from .session import Session
from .test_engine import sheet


def reshape(name, **changes):
    return dict(op="reshape",part=name,set=changes,limit_mm=4)


def pair(locked=False):
    return [
        dict(kind="profile",id="block",sides=80,steps=7,
             sections=[[0,57,50,50,0,2],[40,44,40,40,0,2],[75,32,30,30,0,2]]),
        dict(kind="wrap",id="skirt",parent="block",samples=[96,24],closed=True,
             span=[0,1,0,1],gap_mm=1,thick_mm=.6,
             waist=dict(width=.5,count=12,fullness_mm=2,pinch_mm=1)),
        dict(kind="ruffle_pair",id="lace",parent="skirt",edge="bottom",count=8,
             upper=dict(width_mm=8),lower=dict(width_mm=13,locked=locked))
    ]


class RefinementTests(unittest.TestCase):
    def setUp(self):
        self.s=Session()
        self.addCleanup(self.s.__exit__,None,None,None)
        self.db=self.s.project

    def ask(self,op,**args):
        return self.s.execute(dict(op=op,**args))

    def test_drape_length_and_boundary(self):
        from .rail_surface import surface
        from .fabric import arc
        piece=dict(name="sample",steps=[80,18],rows=[[[-40,0,30],[40,0,30]],
                   [[-40,0,-30],[40,0,-30]]])
        drape=dict(stations=[[0,1,0,0],[.5,1.12,1,.01],[1,1.23,3,.03]],
                   count=6,limit_mm=8,hem=[[0,1],[.52,-.5],[1,2]],hang_phase=.25)
        base=surface(piece,{})[0].reshape(19,81,3)
        result=surface(dict(piece,drape=drape),{})[0].reshape(base.shape)
        np.testing.assert_allclose(result[0],base[0])
        np.testing.assert_allclose(result[:,[0,-1]],base[:,[0,-1]])
        np.testing.assert_allclose((arc(result,False)/arc(base,False))[[0,9,18]],[1,1.12,1.23],atol=.001)
        with self.assertRaisesRegex(ValueError,"褶深不足"):
            surface(dict(piece,drape=dict(drape,limit_mm=.05)),{})

    def test_solid_split_gap(self):
        from .rail_surface import surface
        from .plates import fabricate
        piece=dict(name="plate",material="m",thickness_mm=2,steps=[16,12],
                   rows=[[[-12,0,8],[12,0,8]],[[-12,0,-8],[12,0,-8]]])
        split=dict(path=[[.5,0],[.5,1]],gap_mm=.8)
        plate=dict(axis="u",splits=[split],bevel_mm=.8,bevel_depth_mm=.3,
                   panels=[dict(outward=[-.4,-1,0]),dict(outward=[.4,-1,0])])
        base=surface(piece,{})
        a,b=fabricate(dict(piece,plate=plate),*base)
        self.assertAlmostEqual(b[2][:,0].min()-a[2][:,0].max(),.8)
        for _,style,v,f,tone in [a,b]:
            edges=np.stack([f,np.roll(f,-1,axis=1)],axis=-1).reshape(-1,2)
            _,counts=np.unique(np.sort(edges,axis=1),axis=0,return_counts=True)
            self.assertTrue(np.all(counts==2))
            self.assertGreater(len(f),2*style["front"])
        cam=dict(view="front",width_mm=32,center_mm=[0,0,0],size=[161,161])
        design=dict(pieces=[piece],materials=dict(m=dict(color="#fefefe")))
        action=dict(part="plate",kind="plate",spec=plate)
        q=self.ask("model_canvas",design=design,views=dict(v=dict(camera=cam)),
                   actions=[action],picks=[dict(view="v",pixel=[x,80]) for x in (60,80,100)])
        self.assertEqual([p["first"] and p["first"]["part"] for p in q["picks"]],
                         ["plate",None,"plate.panel2"])
        with self.assertRaisesRegex(ValueError,"交叉"):
            list(fabricate(dict(piece,plate=dict(plate,splits=[split,split],panels=[{},{},{}])),*base))

    def test_canvas_pick_paint_and_propose(self):
        panel=sheet("panel",0,-.1)
        back=sheet("back",0,.1)
        panel["vertices"]+=back["vertices"]
        panel["triangles"]+= (np.array(back["triangles"])+4).tolist()
        self.ask("create",sources=[panel])
        camera=dict(center_mm=[0,0,0],width_mm=4,size=[101,101])
        views={k:dict(camera=dict(camera,view=k)) for k in ("front","side")}
        action=dict(id="test",kind="drag",part="panel",path_px=[[47,51]],to_px=[[56,51]],
                    view="front",pins=[0],radius_mm=4,limit_mm=1)
        result=self.ask("model_canvas",rev=0,views=views,picks=[dict(view="front",pixel=[47,51])],
                        actions=[action],sections=[dict(part="panel",axis="z",at_mm=0)])
        self.assertEqual(len(result["picks"][0]["layers"]),2)
        self.assertTrue(result["sections"][0]["count"])
        self.ask("model_edit",**result["model_edit"])
        self.assertEqual(self.db.head,0)
        self.ask("model_edit",**dict(result["model_edit"],preview=False))
        delta=self.db.scene(1)["panel"].v-self.db.scene(0)["panel"].v
        np.testing.assert_array_equal(delta[[0,4,5,6,7]],0)
        self.assertGreater(delta[1,0],0)

    def test_canvas_grid_replay(self):
        from .rail_surface import surface
        from .model_canvas import piece_mesh
        piece=dict(name="tile",donor="mesh",material="m",mirror_x_mm=5,
                   rows=[[[-2,0,2],[2,0,2]],[[-2,0,-2],[2,0,-2]]],steps=[8,8])
        design=dict(materials=dict(m=dict(color="#ffeedd")),pieces=[piece])
        cam=dict(center_mm=[0,0,0],width_mm=6,size=[121,121],view="front")
        stroke=dict(kind="inflate",id="rise",part="tile",view="a",path_px=[[49,59]],
                    radius_mm=1.7,amount_mm=.26,limit_mm=.4,pair_axis="x",preserve_view="a")
        actions=[stroke,dict(kind="reface",id="fill",part="tile",rect=[2,2,6,6],limit_mm=1),
                 dict(kind="cut",id="hole",part="tile",rect=[1,1,3,3]),
                 dict(kind="detail",part="tile",level=1),
                 dict(kind="stud",id="button",part="tile",view="a",pixel=[60,60],radius_mm=.2,
                      height_mm=.15,material="m")]
        ans=self.ask("model_canvas",design=design,views=dict(a=dict(camera=cam)),actions=actions,
                     picks=[dict(view="a",pixel=xy) for xy in ([60,60],[40,40])],
                     checks=[dict(view="a",parts=["tile"],samples=[[60,20,100]],max_regress_px=0)])
        self.assertTrue(ans["passed"])
        self.assertEqual(ans["picks"][0]["first"]["part"],"tile.stud1")
        self.assertIsNone(ans["picks"][1]["first"])
        self.assertEqual(ans["grids"]["tile"]["columns"],17)
        self.assertNotIn("brushes",piece)
        changed=dict(piece,detail=1,brushes=[{k:v for k,v in actions[2].items() if k!="part"}])
        _,faces,_=surface(changed,{})
        self.assertEqual(len(faces),16*16-4*4)
        self.assertEqual(len(piece_mesh(changed,design)[0]),2)
        bad=self.ask("model_canvas",design=design,views=dict(a=dict(camera=cam)),
                     checks=[dict(view="a",parts=["tile"],samples=[[60,22,95]],tolerance_px=1)],
                     out="unreachable.invalid")
        self.assertFalse(bad["passed"])
        self.assertNotIn("out",bad)

    def test_profile_sculpt_revision(self):
        self.ask("create",sources=[sheet("panel",0,-2)])
        edit=dict(op="profile_sculpt",part="panel",limit_mm=1,
                  sections=[dict(center_mm=[0,0,-3]),dict(center_mm=[0,0,-1],scale=[1.35,1]),
                            dict(center_mm=[0,0,1],scale=[1.35,1]),dict(center_mm=[0,0,3])])
        self.ask("propose",base=0,edits=[edit])
        np.testing.assert_allclose(self.db.scene(1)["panel"].v,
                                   self.db.scene(0)["panel"].v*[1.35,1,1])
        with self.assertRaisesRegex(ValueError,"上限"):
            self.ask("propose",base=0,edits=[dict(edit,limit_mm=.2)])

    def test_registered_panel_and_side_seam(self):
        from .rail_surface import instances,trim
        d=dict(origin_px=[20,40],origin_mm=[0,0,0],px_per_mm=2,side_px=80,side_scale=-4)
        piece=dict(name="tile",donor="rig",drawing="view",side=True,mirror_x_mm=0,
                   rows=[[[22,36,84],[26,36,88]],[[22,44,84],[26,44,88]]],steps=[2,2])
        (_,_,v,f,_),(_,_,mv,mf,_)=instances(piece,dict(view=d))
        np.testing.assert_allclose(v[[0,-1]],[[1,-1,2],[3,-2,-2]])
        np.testing.assert_allclose(mv,v*[-1,1,1])
        np.testing.assert_array_equal(mf,f[:,::-1])
        strip,_=trim(piece,v,dict(path=[[.5,0],[.5,1]],width_mm=.25,lift_mm=0))
        np.testing.assert_allclose(strip[:2].mean(0),[2,-1.5,2])

    def test_calibrated_loft_span_and_limit(self):
        from .rail_surface import surface,span
        drawing=dict(origin_px=[100,100],origin_mm=[0,0,0],px_per_mm=1)
        config=dict(drawing="front",stations=[[94,87,113],[106,87,113]],limit_mm=4,fade_mm=3)
        loft=dict(rings=[[0,0,12,10,9,0,0,0,0],[0,0,-12,10,9,0,0,0,0]],
                  steps=[24,12],contours=[config])
        v,f,_=surface(loft,dict(front=drawing))
        result=span([(v,f[:,[0,1]])],dict(y_px=99,drawing="front",span_px=[87,113]),dict(front=drawing))
        self.assertEqual(result["delta_px"],[0.,0.])
        config["limit_mm"]=1
        with self.assertRaisesRegex(ValueError,"超过限制"):
            surface(loft,dict(front=drawing))

    def test_profile_sculpt_mirrored_ridge_and_falloff(self):
        from .shape_field import Profile
        args=dict(limit_mm=3,mirror_x_mm=0,radius_mm=[12,18],
                  sections=[dict(center_mm=[20,0,-10]),dict(center_mm=[20,0,0],relief=1),
                            dict(center_mm=[20,0,10])],
                  ribs=[dict(angle_deg=0,width_deg=30,height_mm=2,shift_mm=-1,shape="edge")])
        points=[[20,-10,0],[-20,-10,0],[20,-15,0],[20,-20,0],[20,-10,10],[30,0,0]]
        np.testing.assert_allclose(Profile(args).transform(points),
                                   [[0,-2,-1],[0,-2,-1],[0,-1,-.5],[0,0,0],[0,0,0],[0,0,0]])
        with self.assertRaisesRegex(ValueError,"递增"):
            Profile(dict(args,sections=args["sections"][::-1]))

    def test_section_and_contact_distinguish_floating_span_from_anchor(self):
        band=sheet("band",0,-.2)
        for point in band["vertices"]:
            if point[0]>0:
                point[1]=-3
        self.ask("create",sources=[sheet("skin",0,0,4),band])
        pair=dict(part="band",against="skin",outside=True)
        result=self.ask("detail_check",sections=[dict(part="band",axis="z",at_mm=0)],
                        contacts=[dict(pair,anchor_mm=.3),dict(pair,max_gap_mm=1)])["candidate"]
        section=result["sections"][0]
        self.assertEqual((section["segments"],section["open_ends"],section["branches"]),(2,2,0))
        self.assertAlmostEqual(section["max_turn_deg"],0)
        anchor,span=result["contacts"]
        self.assertTrue(anchor["passed"])
        self.assertEqual(span["pairs"],0)
        self.assertEqual(span["issues"],["max_gap_mm"])
        self.assertAlmostEqual(span["max_mm"],3)
        self.assertAlmostEqual(span["min_mm"],.2)
        with self.assertRaisesRegex(ValueError,"分别检查"):
            self.ask("detail_check",contacts=[dict(pair,anchor_mm=.5,max_gap_mm=1)])

    def test_failed_contact_stops_batch_before_next_request(self):
        from contextlib import redirect_stdout
        from .__main__ import run
        import io,json
        self.ask("create",sources=[sheet("skin",0,0,4),sheet("band",0,-3)])
        query=dict(op="detail_check",contacts=[dict(part="band",against="skin",max_gap_mm=.5)])
        with redirect_stdout(io.StringIO()) as out:
            self.assertFalse(run(self.s,json.dumps([query,dict(op="history")])))
        result=json.loads(out.getvalue())
        self.assertTrue(result["ok"])
        self.assertEqual((result["state"],result["remaining"]),("fail",1))

    def test_overlap_and_inverted_contact_are_separate_faults(self):
        band=sheet("band",0,-.2)
        band["vertices"][0][1]=.3
        self.ask("create",sources=[sheet("skin",0,0,4),band,sheet("inside",0,.2)])
        rules=[dict(part=part,against="skin",max_gap_mm=.5,outside=True) for part in ("band","inside")]
        cut,inside=self.ask("detail_check",contacts=rules)["candidate"]["contacts"]
        self.assertIn("intersection",cut["issues"])
        self.assertEqual(inside["pairs"],0)
        self.assertEqual(inside["issues"],["behind"])

    def test_sync_and_dependency_restore(self):
        self.ask("create",sources=pair())
        a,b="lace.upper","lace.lower"
        self.ask("propose",base=0,edits=[reshape(a,width_mm=7.5,phase_deg=9)])
        scene=self.db.scene(1)
        upper,lower=scene[a].origin,scene[b].origin
        self.assertEqual((upper["phase_deg"],lower["phase_deg"]),(9,9))
        self.assertEqual((upper["width_mm"],lower["width_mm"]),(7.5,13))
        self.assertGreater(upper["gather_ratio"],lower["gather_ratio"])
        self.assertFalse(self.s.call(dict(op="propose",base=1,edits=[reshape(a,width_mm=14)]))["ok"])
        take=lambda name: dict(part=name,rev=0,geometry=True)
        self.assertFalse(self.s.call(dict(op="compose",base=1,picks=[take(a)]))["ok"])
        out=self.ask("compose",base=1,picks=[take(a),take(b)])
        self.db.cache.clear()
        for name in (a,b):
            np.testing.assert_array_equal(self.db.scene(0)[name].v,self.db.scene(out["rev"])[name].v)
        self.assertEqual(self.db.head,0)

    def test_lock_either_layer(self):
        self.ask("create",sources=pair(True))
        fail=self.s.call(dict(op="propose",base=0,edits=[reshape("lace.upper",phase_deg=4)]))
        self.assertEqual(fail["error"]["code"],"locked")
        self.assertEqual(self.db.head,0)

    def test_waist_locality(self):
        self.ask("create",sources=pair())
        self.ask("propose",base=0,edits=[reshape("skirt",waist=dict(width=.5,count=12,
                                                                 fullness_mm=2.4,pinch_mm=1.2))])
        grid=lambda r: self.db.scene(r)["skirt"].v.reshape(2,25,96,3)
        delta=grid(1)-grid(0)
        np.testing.assert_allclose(delta[:,[0,-1]],0,atol=1e-10)
        self.assertGreater(np.linalg.norm(delta[:,19]),.1)
        for name in ("lace.upper","lace.lower"):
            np.testing.assert_allclose(self.db.scene(0)[name].v,self.db.scene(1)[name].v,atol=1e-9)

    def test_return_keeps_cut_edges_and_straight_generators(self):
        rails=[[30,-19,50,50,-25,0],[42,-15,50,65,-22,0],[37,-4,50,56,0,0],[0,12,50,0,24,0]]
        self.ask("create",sources=[dict(kind="panel",id="outer",rails=rails,mirror=True,
                                       thick_mm=.4,samples=[14,18])])
        turn=dict(rail=1,span=.8,tuck_mm=[-.6,.4],smooth=.8)
        self.ask("propose",base=0,edits=[reshape("outer",returns=[turn])])
        grid=lambda r: self.db.scene(r)["outer"].v.reshape(2,19,-1,3).mean(0)
        old,new=grid(0),grid(1)
        np.testing.assert_allclose(new[:,[0,-1]],old[:,[0,-1]],atol=1e-10)
        np.testing.assert_allclose(new,new[:,::-1]*[-1,1,1],atol=1e-10)
        np.testing.assert_allclose(np.diff(new,n=2,axis=0),0,atol=1e-10)
        self.assertGreater(np.linalg.norm(new-old),1)

    def test_hoop_measure_and_restore_only_palette(self):
        a=dict(kind="hoop",id="ring",center_mm=[6,17,23],normal=[-.5,-.7,.5],radius_mm=13,wire_mm=2)
        mat=lambda v:dict(materials={"ring":dict(metallic=.91,roughness=v)})
        self.ask("create",sources=[a],design=mat(.32))
        self.ask("propose",base=0,edits=[reshape("ring",wire_mm=2.4)],design=mat(.14))
        pick=dict(part="ring",rev=0,material=["roughness"])
        for options in (dict(protect=["ring"]),dict(picks=[pick,pick])):
            self.assertFalse(self.s.call(dict(dict(op="compose",base=1,picks=[pick]),**options))["ok"])
        result=self.ask("compose",base=1,picks=[pick])
        self.assertEqual(result["changes"]["materials"],{"ring":["roughness"]})
        self.db.cache.clear()
        self.assertEqual(self.db.design(2),mat(.32))
        self.assertEqual(self.db.head,0)
        spec=[dict(part="ring")]
        info=self.ask("detail_check",rev=2,hoops=spec,surfaces=spec)["candidate"]
        ring=info["hoops"][0]
        self.assertLess(max(ring["radius_spread_mm"],ring["wire_spread_mm"]),1e-8)
        self.assertAlmostEqual(ring["sections"]["bottom"]["wire_mm"],2.4)
        self.assertAlmostEqual(ring["sections"]["top"]["radius_mm"],13.)
        self.assertEqual(info["surfaces"][0]["degenerate"],0)
        # Geometry rollback leaves the newer material untouched.
        self.ask("compose",base=1,picks=[dict(part="ring",rev=0,geometry=True)])
        self.assertEqual(self.db.design(3),mat(.14))
        self.assertEqual(self.db.scene(3)["ring"].origin["wire_mm"],2)

    def test_guides_check_both_sides_and_real_blocker(self):
        self.ask("create",sources=[sheet("purple",0,0,3),sheet("right",2.5,-1,1.5),
                                    sheet("left",-2.5,-1,1.5),sheet("behind",2.5,2,1.5)])
        def mark(name,x,side):
            return dict(cover=[name],target=["purple"],line_px=[[x,37],[x,63]],side=side,band_px=8)
        rules=[mark("right",60,"right"),mark("left",40,"left"),mark("right",56,"right"),
               mark("left",36,"left"),mark("behind",60,"right")]
        result=self.ask("static_review",focus=["purple"],views=["front"],coverage=rules,
                        camera=dict(center_mm=[0,0,0],size=[100,100],width_mm=10))
        a,b,leak,over,wrong=result["rows"][0]["candidate"]["coverage"]
        for r in (a,b):
            self.assertEqual(r["state"],"measured")
            self.assertGreater(r["covered_px"],0)
            self.assertEqual(r["leak_px"]+r["overcovered_px"],0)
        self.assertGreater(leak["leak_px"],0)
        self.assertGreater(over["overcovered_px"],0)
        self.assertEqual(wrong["state"],"insufficient")
        self.assertEqual(wrong["covered_px"],0)
        self.assertGreater(wrong["other_blocked_px"],0)

    def test_merged_import_does_not_count_clasp_or_opposite_ring(self):
        from .trims import hoop
        spec=dict(center_mm=[-30,0,0],radius_mm=12,wire_mm=2,samples=[48,16])
        v,f=hoop(spec)
        # A separate solid plate covers the aperture. Split vertices at all seams.
        block=sheet("clasp",-30,-3,14)
        pts=v[f].reshape(-1,3)
        xyz=np.vstack([pts,pts+[60,0,0],block["vertices"]])
        faces=np.vstack([np.arange(2*len(pts)).reshape(-1,3),np.array(block["triangles"])+2*len(pts)])
        self.ask("create",sources=[dict(kind="mesh",id="metal",vertices=xyz.tolist(),triangles=faces.tolist())])
        result=self.ask("detail_check",hoops=[dict(part="metal",seed_mm=[-30,0,-13])])
        data=result["candidate"]["hoops"][0]
        self.assertEqual(data["faces"],len(f))
        np.testing.assert_allclose(data["center_mm"],spec["center_mm"],atol=1e-8)
        self.assertAlmostEqual(data["sections"]["top"]["wire_mm"],2.)
        self.assertFalse(self.s.call(dict(op="detail_check",
            hoops=[dict(part="metal",seed_mm=[-30,-3,0])]))["ok"])

    def test_display_reference_has_one_scale_and_does_not_rotate_pose(self):
        from io import BytesIO
        from PIL import Image
        picture=BytesIO()
        Image.new("RGB",(160,160),"white").save(picture,"PNG")
        self.ask("create",sources=[sheet("face",0,0,3)])
        item=dict(image=picture,image_anchors=[[[60,80],[-1,0,0]],[[100,80],[1,0,0]]])
        req=dict(op="static_review",views=["front"],references=[item],columns=["reference","candidate"],
                 camera=dict(center_mm=[0,0,0],size=[100,100],width_mm=10))
        self.assertNotIn("target",self.s.execute(req)["rows"][0])
        item["image_anchors"][0][0]=[60,50]
        self.assertFalse(self.s.call(req)["ok"])

    def test_eye_curvature_without_changing_iris_or_mouth(self):
        self.ask("create",sources=[sheet("face",0,-2,60),sheet("mouth",0,1)])
        def style(**opts):
            return dict(op="style",part="face",set=dict(face=[0,0,0,27,1],eyes=opts))
        self.ask("propose",base=0,edits=[style(roundness=0,opening=1,iris=.8)])
        self.ask("propose",base=1,edits=[style(roundness=.4,opening=1.1)])
        self.ask("compose",base=2,protect=["mouth"],picks=[dict(part="face",rev=1,style=["eyes.opening"])])
        self.assertEqual(self.db.scene(3)["face"].style["eyes"],dict(roundness=.4,opening=1,iris=.8))
        result=self.ask("static_review",base=1,rev=3,views=["front"],mode="anime",
                        focus=["face"],protect=["mouth"],eye_layer="opening",
                        camera=dict(size=[320,160],center_mm=[0,0,0],width_mm=130))
        row=result["rows"][0]
        old,new=[row[k]["eyes"]["opening"] for k in ("base","candidate")]
        self.assertGreater(new["pixels"],old["pixels"])
        self.assertEqual(new["bounds_px"][::2],old["bounds_px"][::2])
        self.assertFalse(row["protected_changes"])
