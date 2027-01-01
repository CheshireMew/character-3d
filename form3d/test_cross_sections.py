"""Local edits, independent contours and sewn edges in in-memory projects."""
from io import BytesIO
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from .session import Session
from .test_character import mark
from .test_engine import sheet


class SurfaceTests(unittest.TestCase):
    def test_puff_gathers_and_material_roundtrip(self):
        from .rig import model
        from .delivery import decode
        from .playcheck import verify
        arm = dict(kind="profile",id="arm",sides=48,
                   sections=[[0,18,18,18,0,2],[110,22,22,22,0,2]])
        balloon=dict(bulge_mm=12,peak=.3,count=6,pinch=.62,twist_deg=10)
        sleeve=dict(kind="wrap",id="sleeve",parent="arm",span=[0,1,0,1],
                    closed=True,samples=[96,24],gap_mm=2,thick_mm=.25,
                    puff=balloon,opacity=.36,fold_shade=.8)
        trim=dict(kind="sewing",id="lace",parent="sleeve",edge="bottom",detail="ruffle",
                  count=9,rows=10,width_mm=8,height_mm=.2,lift_mm=1.3,
                  gather_mm=.42,scallop_mm=.7,fold_shade=.75)
        self.op(dict(op="create",sources=[arm,sleeve,trim]))
        base=self.db.scene(0)
        def change(part,**settings):
            return dict(op="reshape",part=part,set=settings,limit_mm=5)
        edits=[change("sleeve",puff=dict(balloon,bulge_mm=14),opacity=.42),
               change("lace",gather_mm=.6,scallop_mm=.91)]
        rev=self.op(dict(op="propose",base=0,edits=edits))["rev"]
        scene=self.db.scene(rev)
        for name,rows,ends in (("sleeve",24,[0,-1]),("lace",10,[0])):
            rings=lambda p:p[name].v.reshape(2,rows+1,-1,3).mean(axis=0)
            np.testing.assert_allclose(rings(base)[ends],rings(scene)[ends],atol=1e-9)
            self.assertGreater(np.abs(rings(base)-rings(scene)).max(),.1)
        self.assertEqual(base["sleeve"].origin["opacity"],.36)
        gl=decode(model(scene,rev=rev))
        verify(gl,scene,scene,{}, {},rev)
        mat=next(m for m in gl.d["materials"] if m["name"]=="sleeve")
        self.assertEqual(mat["alphaMode"],"BLEND")
        self.assertAlmostEqual(mat["pbrMetallicRoughness"]["baseColorFactor"][3],.42)
        for edit in (change("sleeve",opacity=1.1),change("sleeve",puff=dict(balloon,count=50)),
                     change("lace",scallop_mm=8)):
            self.assertFalse(self.session.call(dict(op="propose",base=0,edits=[edit]))["ok"])

    def setUp(self):
        self.session = Session()
        self.addCleanup(self.session.__exit__,None,None,None)
        self.op = self.session.execute
        self.db = self.session.project

    def test_sections_inside_triangles_and_clipped_endpoints(self):
        face = dict(kind="loft",id="face",sides=4,sections=[[-4,0,0,2,2],[4,0,0,6,6]])
        self.op(dict(op="create",sources=[face]))
        q = dict(op="sections",role="face",z_mm=[-4,0,2,4,5])
        rows = self.op(q)["candidate"]
        self.assertEqual([round(r["width_mm"]) for r in rows[:-1]],[4,8,10,12])
        self.assertAlmostEqual(rows[1]["turn_deg"]["left"],0)
        self.assertEqual(rows[-1]["state"],"empty")
        limited = self.op(dict(q,axis="x",window_mm=[-10,-1]))["candidate"]
        np.testing.assert_allclose([r["width_mm"] for r in limited[:-1]],[2,6,8,10])
        empty = self.op(dict(q,axis="x",window_mm=[10,18]))["candidate"]
        self.assertTrue(all(r["state"]=="empty" for r in empty))
        self.assertFalse(self.session.call(dict(q,z_mm=[1,1]))["ok"])

    def test_local_edit_and_limits(self):
        face = dict(kind="loft",id="face",sides=32,sections=[[i,0,0,5,5] for i in range(-10,11)])
        self.op(dict(op="create",sources=[face]))
        edit = dict(op="section_fit",part="face",axis="x",bounds_mm=[-4,6],core_mm=[-2,2],
                    fade_mm=2,targets_mm=[[0,-4.5,4.5],[2,-4.8,4.8]],limit_mm=.6)
        proposal = self.op(dict(op="propose",base=0,edits=[edit]))
        rev = proposal["rev"]
        np.testing.assert_allclose(proposal["edits"][0]["residual_mm"],0,atol=1e-8)
        a,b = [self.db.scene(i)["face"].v for i in (0,rev)]
        frozen = (np.abs(a[:,0])<=2)|(a[:,2]<=-4)|(a[:,2]>=6)
        np.testing.assert_array_equal(a[frozen],b[frozen])
        np.testing.assert_array_equal(a[:,1:],b[:,1:])
        data = self.op(dict(op="sections",base=0,rev=rev,role="face",z_mm=[-5,0,2,6]))
        np.testing.assert_allclose([r["width_mm"] for r in data["changes"]],[0,-1,-.4,0])
        back = dict(edit,axis="y",targets_mm=[[0,None,4.7]],window_mm=[-3,3])
        candidate = self.op(dict(op="propose",base=0,edits=[back]))
        v = self.db.scene(candidate["rev"])["face"].v
        np.testing.assert_array_equal(a[a[:,1]<=2],v[a[:,1]<=2])
        self.assertAlmostEqual(float(v[a[:,2]==0,1].max()),4.7)
        rejected = self.session.call(dict(op="propose",base=0,edits=[dict(edit,limit_mm=.1)]))
        self.assertEqual(rejected["error"]["code"],"limit")
        self.assertEqual(self.db.head,0)

    def test_protected_region(self):
        face = dict(kind="loft",id="face",sections=[[i,0,0,6,6] for i in range(-4,5)])
        self.op(dict(op="create",sources=[face],design=dict(roles={"keep":dict(parts=["face"],protect=True)})))
        edit = dict(op="section_fit",part="face",axis="x",bounds_mm=[-3,3],core_mm=[-2,2],
                    fade_mm=1,targets_mm=[[0,-5,5]],limit_mm=1)
        self.assertFalse(self.session.call(dict(op="propose",base=0,edits=[edit]))["ok"])
        unprotect = dict(roles={"keep":None})
        rev = self.op(dict(op="propose",base=0,design=unprotect))["rev"]
        protect = dict(roles={"keep":dict(parts=["face"],protect=True)})
        self.assertFalse(self.session.call(dict(op="propose",base=rev,edits=[edit],design=protect))["ok"])

    def test_bounded_reference_edit(self):
        grid=[[x,0,z] for z in range(-4,5) for x in range(-2,3)]
        faces=[f for i in range(40) if i%5!=4 for f in ([i,i+1,i+6],[i,i+6,i+5])]
        ref=mark(landmarks={"cheek":dict(part="face",vertex=24,pixel=[64,49])})
        self.op(dict(op="create",sources=[dict(kind="mesh",id="face",vertices=grid,triangles=faces)],
                     design=dict(roles={"jaw":dict(parts=["face"])},references=dict(front=ref))))
        data=self.op(dict(op="fit_reference",part="face",base=0,limit_mm=.75,radius_mm=6,
                          bounds_mm=[-2,2],fade_mm=1))
        a,b=[self.db.scene(i)["face"].v for i in (0,data["rev"])]
        outside=abs(a[:,2])>=2
        np.testing.assert_array_equal(a[outside],b[outside])
        self.assertLess(b[24,0],a[24,0])

    def test_hidden_contour(self):
        refs = dict(alone=mark(layer="isolated"),full=mark(layer="visible"))
        self.op(dict(op="create",sources=[sheet("face",0,0),sheet("hair",0,-1,3)],
                     design=dict(roles={"jaw":{"parts":["face"]}},references=refs)))
        fit = dict(op="fit_reference",part="face",base=0,limit_mm=1,radius_mm=4,contour=True)
        self.assertFalse(self.session.call(dict(fit,references=["full"]))["ok"])
        proposal = self.op(dict(fit,references=["alone"]))
        self.assertGreater(proposal["equations"]["contour"],0)
        r = proposal["before"]["alone"]
        self.assertEqual(r["visible_px"],0)
        self.assertEqual(r["hidden_px"],r["measured_px"])
        self.assertGreater(proposal["candidate"]["alone"]["measured_px"],r["measured_px"])
        self.assertFalse(self.session.call(dict(fit,references=["alone"],bounds_mm=[2,4],fade_mm=.5))["ok"])
        self.assertEqual(self.db.head,0)

    def test_registered_ink(self):
        self.op(dict(op="create",sources=[sheet("face",0,0),sheet("hair",0,-1,3)]))
        def png(im):
            stream = BytesIO()
            im.save(stream,format="PNG")
            return stream
        mask = Image.new("L",(100,100))
        mask.paste(255,(40,40,60,60))
        ink = Image.new("RGBA",(50,50))
        ink.paste((245,0,0,255),(5,20,45,26))
        ref = dict(lineart=png(ink),mask=png(mask),anchors=[[[10,25],[-2,0,0]],[[40,25],[2,0,0]]])
        q = dict(op="static_review",views=["front"],focus=["face"],hide=["hair"],mask_layer="isolated",
                 columns=["candidate","clay","cut_overlay"],references=[ref],
                 camera=dict(size=[100,100],width_mm=10,center_mm=[0,0,0]))
        output = BytesIO()
        with patch("pathlib.Path.open",return_value=output),patch.object(output,"close"):
            report = self.op(dict(q,out="layers.png"))
            pixel = Image.open(output).getpixel((report["columns"]["cut_overlay"]+50,36+24+50))
        self.assertGreater(pixel[0],pixel[1]+100)
        self.assertEqual(report["rows"][0]["candidate"]["target_error"]["missing_px"],0)
        self.assertFalse(self.session.call(dict(q,references=[dict(lineart=png(mask))]))["ok"])
        self.assertFalse(self.session.call(dict(q,columns=["cut_overlay","cut_overlay"]))["ok"])

    def test_palette_excludes_transparency_and_occluders(self):
        from .registration import motif_stats
        from unittest.mock import Mock
        ref = Image.new("RGBA",(8,8),(0,0,255,0))
        ref.paste((60,56,64,255),(2,0,5,8))
        stream = BytesIO()
        ref.save(stream,format="PNG")
        renderer = Mock()
        renderer.image.return_value = Image.new("RGB",ref.size,(62,48,83))
        visible = np.ones((8,8),bool)
        visible[:,4:] = False
        data = dict(image=stream,motifs=dict(hair=dict(box=[0,0,8,8]),ear=dict(box=[5,0,8,8])))
        report = motif_stats(renderer,{},ref,data,np.ones_like(visible),visible)
        self.assertEqual(report["ear"]["state"],"no_target")
        self.assertEqual(report["hair"]["delta_rgb"],[2,-8,19])
        self.assertEqual(report["hair"]["pixels"],16)

    def test_tilted_camera(self):
        from .geometry import basis
        self.op(dict(op="create",sources=[sheet("face",0,0,3)]))
        view = dict(yaw_deg=30,elevation_deg=25)
        axes = basis(view)
        np.testing.assert_allclose(axes@axes.T,np.eye(3),atol=1e-12)
        np.testing.assert_allclose(basis(dict(yaw_deg=0,elevation_deg=90)),basis("top"))
        data = self.op(dict(op="static_review",views=[view],camera=dict(size=[101,101],center_mm=[0,0,0],width_mm=10)))
        cam = data["rows"][0]["camera"]
        self.assertEqual(cam["view"],view)
        self.assertEqual(self.op(dict(op="probe",camera=cam,pixel=[50,50]))["first"]["part"],"face")

    def test_gathered_hem(self):
        from scipy.sparse.csgraph import connected_components
        skirt = dict(kind="profile",id="skirt",sides=48,sections=[[0,32,32,32,0,2],[40,30,30,30,0,2]])
        hem = dict(kind="sewing",id="trim",parent="skirt",edge="bottom",detail="ruffle",
                   count=8,samples=96,rows=8,width_mm=8,height_mm=.2,turn_deg=18,curl_deg=24,lift_mm=2)
        self.op(dict(op="create",sources=[skirt,hem]))
        p = self.db.scene(0)["trim"]
        self.assertEqual(len(p.v),2*9*96)
        self.assertEqual(connected_components(p.graph,directed=False)[0],1)
        edges = np.sort(p.f[:,[[0,1],[1,2],[2,0]]].reshape(-1,2),axis=1)
        self.assertTrue((np.unique(edges,axis=0,return_counts=True)[1]==2).all())
        rings = p.v.reshape(2,9,96,3).mean(axis=0)
        self.assertTrue((rings[-1,:,2]<0).all())
        lengths = np.linalg.norm(rings-np.roll(rings,1,axis=1),axis=2).sum(axis=1)
        self.assertGreater(lengths[-1],lengths[0])
        edit = dict(op="reshape",part="trim",set=dict(phase_deg=35,curl_deg=45),limit_mm=4)
        rev = self.op(dict(op="propose",base=0,edits=[edit]))["rev"]
        changed = self.db.scene(rev)["trim"].v.reshape(2,9,96,3)
        np.testing.assert_allclose(p.v.reshape(2,9,96,3)[:,0],changed[:,0])
        self.assertFalse(np.allclose(rings[-1],changed.mean(axis=0)[-1]))
        edit = dict(op="reshape",part="skirt",row=0,set=dict(half=33),limit_mm=3)
        rev = self.op(dict(op="propose",base=0,edits=[edit]))["rev"]
        moved = self.db.scene(rev)["trim"].v.reshape(2,9,96,3).mean(axis=0)
        from .surfaces import sample
        at = np.asarray(p.origin["_on"][:96])
        distance = np.linalg.norm(moved[0]-sample(self.db.scene(rev)["skirt"],*at.T,paired=True),axis=1)
        np.testing.assert_allclose(distance,.1*np.cos(np.deg2rad(18)),atol=1e-10)
        self.assertGreater(moved[0,:,0].max(),rings[0,:,0].max())
        self.assertFalse(self.session.call(dict(op="propose",base=0,edits=[
            dict(op="reshape",part="trim",set=dict(interval=[0,.5]),limit_mm=100)]))["ok"])
