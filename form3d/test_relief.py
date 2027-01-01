"""Regressions for local edits on an unstructured triangle mesh, independent of HairLab."""
import unittest
from dataclasses import replace
from unittest.mock import patch
import numpy as np
from PIL import Image
from .session import Session
from .designer_mcp import run_tool
from .geometry import Problem
from .relief.sculpt import BRUSHES
from .relief.fit import detect
from .hair.drawing import camera


def panel():
    x,z = np.meshgrid(np.linspace(-5,5,21),np.linspace(-9,9,37))
    v = np.c_[x.ravel(),(.01*x*x).ravel(),z.ravel()]
    i = np.arange(x.size).reshape(x.shape)[:-1,:-1].ravel()
    f = np.vstack((np.c_[i,i+1,i+22],np.c_[i,i+22,i+21]))
    return dict(kind="mesh",vertices=v.tolist(),triangles=f.tolist(),id="ceramic")


REGION = dict(axis=[0,0,1],across=[1,0,0])
CAM = dict(size=[241,241],width_mm=24.1,center_mm=[0,0,0],view="front")


def brush(kind="raise",x=0):
    return dict(kind=kind,bezier_mm=[[x,0,z] for z in (-7,-3,3,7)],width_mm=4,
                depth_mm=.15,direction=[0,-1,0],ends=[.15,.15])


class ReliefTests(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.addCleanup(self.s.__exit__,None,None,None)
        self.s.execute(dict(op="create",sources=[panel()]))
        self.db = self.s.project
        self.p = self.db.scene(0)["ceramic"]

    def edit(self,rows,**opts):
        q = dict(base=0,part="ceramic",layers=rows,limit_mm=2.)
        q.update(opts)
        return run_tool(self.s,"form3d_surface_sculpt",q)

    def test_brush_and_scope(self):
        for mode in BRUSHES:
            with self.subTest(mode):
                report = self.edit([dict(id="A",tool=brush(mode))],preview=True)
                self.assertGreater(report["delta"]["ceramic"]["peak_mm"],.001)
        self.assertEqual(self.db.head,0)
        r = dict(seed_mm=[0,0,0],radius_mm=4,border_mm=1)
        m = len(self.p.v)//2
        with self.assertRaisesRegex(Problem,"太远"):
            self.edit([dict(id="A",tool=brush())],region=r)
        local = dict(brush(),bezier_mm=[[0,0,z] for z in (-3,-1,1,3)])
        v = self.edit([dict(id="A",tool=local)],region=r,protect=dict(vertices=[m]))
        after = self.db.scene(v["rev"])["ceramic"]
        self.assertTrue(np.array_equal(after.v[m],self.p.v[m]))
        self.assertLess(after.v[m+1,1],self.p.v[m+1,1])
        far = np.linalg.norm(self.p.v,axis=1)>3.99
        np.testing.assert_array_equal(after.v[far],self.p.v[far])
        with self.assertRaises(Problem):
            self.edit([dict(id="B",tool=brush())],limit_mm=.005)

    def test_independent_layers_and_reedit(self):
        a,b = dict(id="凹",tool=brush("groove")),dict(id="凸",tool=brush("raise",.5))
        first = self.edit([a,b],activate=True)["rev"]
        second = self.edit([dict(id="凹",enabled=False)],base=first)["rev"]
        only = self.edit([b])["rev"]
        def v(r):
            return self.db.scene(r)["ceramic"].v
        np.testing.assert_array_equal(v(only),v(second))
        self.db.cache.clear()
        off = self.edit([dict(id="凸",enabled=False)],base=second)["rev"]
        np.testing.assert_array_equal(v(off),v(0))
        changed = self.edit([dict(a,tool=brush("groove",-1),enabled=True,strength=.5)],base=off)["rev"]
        self.assertGreater(np.linalg.norm(v(changed)-v(first)),.01)
        stack = run_tool(self.s,"form3d_surface_layers",dict(part="ceramic",rev=changed))
        self.assertEqual(len(stack["layers"]),2)
        self.assertNotIn("_data",stack["layers"][0])
        with self.assertRaises(Problem):
            self.edit([a],activate=True)

    def test_extracted_curves_and_custom_sections(self):
        g = run_tool(self.s,"form3d_surface_guides",dict(part="ceramic",region=REGION,steps=7,samples=65))
        self.assertFalse(g["closed"])
        c = g["bezier_mm"]["lower"]
        c[len(c)//2][0] -= .3
        tool = dict(kind="reshape",rail="lower",bezier_mm=c)
        rev = self.edit([dict(id="edge",tool=tool)],region=REGION)["rev"]
        p = self.db.scene(rev)["ceramic"]
        self.assertAlmostEqual(p.v[18*21,0],-5.3)
        np.testing.assert_array_equal(p.v[20::21],self.p.v[20::21])
        profile = g["sections"][3]["profile_mm"]
        for x in profile:
            x[1] -= .2*(1-(x[0]/5)**2)
        stations = [dict(t=0),g["sections"][3],
                    dict(t=.8,bezier_mm=[[-5,.125],[-2,-.3],[2,-.3],[5,.125]]),dict(t=1)]
        rev = self.edit([dict(id="S",tool=dict(kind="section",stations=stations))],region=REGION)["rev"]
        p = self.db.scene(rev)["ceramic"]
        self.assertLess(p.v[len(p.v)//2,1],-.19)
        np.testing.assert_allclose(p.v[:21],self.p.v[:21],atol=1e-7)

    def test_mirror_on_single_mesh_and_refuse_fold(self):
        rev = self.edit([dict(id="r",tool=dict(brush("raise",-2.5),width_mm=2.5))],mirror={})["rev"]
        y = self.db.scene(rev)["ceramic"].v[:,1].reshape(-1,21)
        np.testing.assert_allclose(y,y[:,::-1])
        with self.assertRaisesRegex(Problem,"翻转"):
            self.edit([dict(id="fold",tool=dict(brush("bend"),direction=[1,0,0],depth_mm=5))],limit_mm=6)

    def test_fit_front_locked_and_holdout(self):
        def view(label,x,y):
            return dict(camera=dict(CAM,view=label),traces=[dict(rail="center",marks_px=[[.5,x,y]])])
        views = dict(front=view("front",125,120),side=view("side",127,120),
                     top=dict(view("top",171,120),usage="holdout"))
        tool = dict(kind="fit",views=views,preserve_view="front",pin_ends=[True,True])
        r = self.edit([dict(id="fit",tool=tool)],region=REGION)
        v = self.db.scene(r["rev"])["ceramic"].v
        np.testing.assert_array_equal(v[:,[0,2]],self.p.v[:,[0,2]])
        self.assertGreater(v[len(v)//2,1],.3)
        self.assertLess(r["layers"]["fit"]["after"]["side"]["mean_px"],1.)
        self.assertIn("top",r["layers"]["fit"]["after"])

    def test_view_limits_follow_stack_not_previous_step(self):
        limit={"face":dict(camera=CAM,max_px=2.1,box_px=[103,95,143,141])}
        move=dict(brush("bend"),direction=[1,0,0])
        r=self.edit([dict(id="a",tool=move)],view_limits=limit,activate=True)
        self.assertTrue(r["view_limits"]["face"]["passed"])
        rev=r["rev"]
        layers=[dict(id="b",tool=move)]
        preview=self.edit(layers,base=rev,preview=True)["view_limits"]["face"]
        self.assertFalse(preview["passed"])
        self.assertEqual(preview["rev"],0)
        self.assertGreater(preview["peak_px"],2.1)
        with self.assertRaisesRegex(Problem,"投影上限"):
            self.edit(layers,base=rev,activate=True)
        self.assertEqual(self.db.head,rev)
        r=self.edit([dict(id="depth",tool=brush())],base=rev,preview=True)
        self.assertTrue(r["view_limits"]["face"]["passed"])

    def test_excluded_marks_do_not_drive_surface(self):
        marks=[[.25,128,165],[.5,115,120],[.75,128,75]]
        view=dict(image="art",camera=CAM,guide={"exclude":{"bad":[104,100,140,140]}},
                  traces=[dict(rail="center",marks_px=marks)])
        layer=dict(id="align",tool=dict(kind="fit",views=dict(front=view)))
        with patch("form3d.relief.fit.load",return_value=Image.new("RGB",(241,241))):
            report=self.edit([layer],region=REGION,preview=True)["layers"]["align"]
        self.assertEqual(report["views"]["front"]["classes"]["excluded"],1)
        self.assertEqual(report["current"]["front"]["samples"],2)
        self.assertEqual(report["after"]["front"]["worst"]["rail"],"center")

    def test_exclusion_splits_automatic_groove(self):
        im=Image.new("L",(241,241),180)
        im.paste(45,(119,0,122,241))
        view=dict(image="art",camera=CAM,guide={"exclude":{"clip":[105,96,146,142]}},
                  traces=[dict(rail="valley",groove_mm=.05,width_mm=2.)])
        layer=dict(id="ink",tool=dict(kind="fit",views=dict(front=view)))
        with patch("form3d.relief.fit.load",return_value=im):
            r=self.edit([layer],region=REGION)
        self.assertEqual(r["layers"]["ink"]["grooves"],2)
        self.assertGreater(r["layers"]["ink"]["views"]["front"]["classes"]["excluded"],0)
        self.assertEqual(self.db.scene(r["rev"])["ceramic"].v[len(self.p.v)//2,1],0.)

    def test_auto_roles_and_occlusion(self):
        im = np.full((241,241),227.)
        im[:,72:170]=180
        im[:,119:122]=45
        cam = camera(CAM,self.db.scene(0))
        def labels(x,scene):
            q = np.c_[np.full(31,x),np.linspace(50,175,31)]
            return set(detect(cam,im,q,6,scene,"ceramic")[-1])
        self.assertEqual(labels(70,self.db.scene(0)),{"outline"})
        self.assertEqual(labels(120,self.db.scene(0)),{"groove"})
        occluded = dict(ceramic=self.p,cover=replace(self.p,name="cover",v=self.p.v-[0,1,0]))
        self.assertEqual(labels(120,occluded),{"hidden"})
        ref = dict(camera=CAM,image="demo",traces=[dict(rail="lower"),dict(rail="valley",role="shade")])
        with patch("form3d.relief.fit.load",return_value=Image.fromarray(im.astype("uint8"))):
            tool = dict(kind="fit",views=dict(front=ref))
            r = self.edit([dict(id="fit",tool=tool)],region=REGION)
            info = r["layers"]["fit"]
            self.assertGreater(info["views"]["front"]["classes"]["shade"],0)
            self.assertLess(info["after"]["front"]["mean_px"],info["before"]["front"]["mean_px"])
            ref["traces"] = [dict(rail="valley",groove_mm=.05,width_mm=2.)]
            r = self.edit([dict(id="line",tool=tool)],region=REGION)
            self.assertEqual(r["layers"]["line"]["grooves"],1)
            self.assertGreater(self.db.scene(r["rev"])["ceramic"].v[len(self.p.v)//2,1],0.)
