"""Scoped repairs using the public Form3D request interface, without user assets."""
import unittest

import numpy as np

from .session import Session
from .test_engine import sheet


class Refit(unittest.TestCase):
    def setUp(self):
        self.s = Session()
        self.addCleanup(self.s.project.close)

    def test_two_scales_and_unknown_height(self):
        mark = dict(sole_y=1000, chin_y=200, crown_y=40, hair_x=[100, 300], cheeks_x=[162, 238])
        model = dict(sole_y=500, chin_y=100, crown_y=12, hair_x=[45, 155], cheeks_x=[80, 120])
        q = dict(op="front_measure", reference=mark, model=model)
        result = self.s.execute(q)
        self.assertFalse(result["absolute_height"])
        self.assertNotIn("body", result["measurements"])
        self.assertAlmostEqual(result["measurements"]["hair_width"]["delta_pct"], 10.)
        mark["mm_per_px"] = 1
        self.assertFalse(self.s.call(q)["ok"])
        model["mm_per_px"] = 2
        r = self.s.execute(q)["measurements"]
        self.assertEqual(r["height"]["delta"], 16.)
        self.assertEqual(r["body"]["delta"], 0.)
        self.assertAlmostEqual(r["head"]["scale_to_reference"], 160/176)

    def test_translation_uses_first_top_and_cannot_reshape(self):
        a, b = sheet("bow", 0, 0), sheet("pin", 0, 2, 2)
        self.s.execute(dict(op="create", sources=[a, b, sheet("dress", 0, 4)]))
        job = dict(op="translate", base=0, parts=["bow", "pin"], top_mm=-2, limit_mm=3,
                   editable=["bow", "pin"], protect=["dress"])
        result = self.s.execute(job)
        self.assertEqual(result["head"], 0)
        self.assertEqual(result["delta_mm"], [0., 0., -3.])
        start, end = (self.s.project.scene(i) for i in (0, result["rev"]))
        for n in job["parts"]:
            np.testing.assert_allclose(end[n].v, start[n].v+[0,0,-3])
        self.assertIs(start["dress"], end["dress"])
        for bad in (dict(limit_mm=2), dict(delta_mm=[1,2,3]), dict(protect=["pin"]), dict(scale=.9)):
            self.assertFalse(self.s.call({**job, **bad})["ok"])
        self.assertEqual(self.s.project.head, 0)

    def test_disconnected_region_and_shared_edge(self):
        mesh = sheet("trim", 0, 0)
        mesh["vertices"] += sheet("other", 6, 0)["vertices"]
        mesh["triangles"] += [[4,5,6],[6,7,4]]
        roles = {name: dict(parts=[dict(part="trim", faces=[[0, stop]])])
                 for name, stop in (("one", 2), ("partial", 1))}
        self.s.execute(dict(op="create", sources=[mesh], design=dict(roles=roles)))
        job = dict(op="translate", base=0, limit_mm=1, delta_mm=[0,0,1])
        self.assertEqual(self.s.call(dict(job, parts=["partial"]))["error"]["code"], "connected")
        self.assertEqual(self.s.execute(dict(job, parts=["one"]))["moved"], {"trim":4})

    def test_translate_preserves_authored_shading_on_export(self):
        from dataclasses import replace
        from .delivery import decode
        from .rig import model
        from .studio.playback import assemble
        self.s.execute(dict(op="create", sources=[sheet("pin",0,0)]))
        p = self.s.project.scene(0)["pin"]
        authored = replace(p, shading=np.tile([.2,-.9798,0.],(4,1)), source_ids=np.arange(4),
                           origin=dict(mesh="pin", character="test", version="1", _runtime=True))
        source = dict(pin=authored)
        gl = decode(model(source))
        edit = dict(pin=authored.updated(authored.v+[0,0,3]))
        out = decode(assemble(gl,edit,source,{},1).build())
        before, after = [g.d["meshes"][0]["primitives"][0]["attributes"] for g in (gl,out)]
        self.assertNotEqual(before["POSITION"],after["POSITION"])
        self.assertEqual(before["NORMAL"],after["NORMAL"])

    def clothing(self):
        rig = [dict(name="hip", head_mm=[0,0,0]), dict(name="shin", parent="hip", head_mm=[0,0,1])]
        design = dict(wardrobe=dict(sock=dict(body="leg", cover="stocking", relation="fitted")),
                      poses=dict(stand={}, step=dict(translate=dict(shin=[0,1,0]))),
                      motions=dict(bend=dict(keys=[[0,"stand"],[.25,"step"],[.5,"stand"]])))
        self.s.execute(dict(op="create", sources=[dict(sheet("leg",0,0), bind="shin"),
                            dict(sheet("stocking",0,-.25), bind="hip")], design=design, rig=rig))
        return dict(op="garment_weights", base=0, wardrobe="sock", center_mm=[-1,-.25,-1],
                    radius_mm=1, core_mm=.2, max_distance_mm=.5, mix=.8, protect=["leg"])

    def test_transfer_only_moves_cloth_weights(self):
        job = self.clothing()
        self.assertEqual(self.s.call(dict(job, max_distance_mm=.1))["error"]["code"], "gap")
        r = self.s.execute(job)
        start, end = (self.s.project.scene(i) for i in (0, r["rev"]))
        self.assertIs(start["leg"], end["leg"])
        self.assertEqual(r["changed_weights"], 1)
        np.testing.assert_array_equal(start["stocking"].v, end["stocking"].v)
        np.testing.assert_allclose(end["stocking"].skin[0], [1,0,0,0,.8,.2,0,0])
        review = self.s.execute(dict(op="fit_review", rev=r["rev"], clips=[dict(name="bend", all_keys=True)],
                                     checks=dict(knee=dict(kind="pair", part="leg", against="stocking"))))
        self.assertEqual(review["coverage"][0]["samples"], 3)
        self.assertEqual(review["coverage"][0]["mode"], "all_key_times")

    def test_playback_weights_survive_export(self):
        from dataclasses import replace
        from .delivery import decode
        from .rig import model
        from .studio.playback import assemble, sample_scene, tracks, unpack
        job = self.clothing()
        source = self.s.project.scene(0)
        gl = decode(model(source, self.s.project.design(0)))
        p = source["stocking"]
        old = replace(p, skin=None, source_ids=np.arange(len(p.v)),
                      origin=dict(mesh=p.name, character="test", version="1", _runtime=True))
        new = replace(old, skin=self.s.project.scene(self.s.execute(job)["rev"])[p.name].skin)
        edits = {p.name:new}
        out = decode(assemble(gl, edits, {p.name:old}, {}, 1).build())
        self.assertEqual(gl.d["animations"], out.d["animations"])
        before, after = [next(m for m in g.d["meshes"] if m["name"] == p.name)
                         ["primitives"][0]["attributes"] for g in (gl, out)]
        self.assertEqual(before["POSITION"], after["POSITION"])
        for k, values in (("JOINTS_0",new.skin[:,:4]), ("WEIGHTS_0",new.skin[:,4:])):
            np.testing.assert_array_equal(unpack(out, after[k]), values)
        live = sample_scene(gl, edits, tracks(gl,"bend"), .25)[p.name]
        replay = sample_scene(out, {p.name:old}, tracks(out,"bend"), .25)[p.name]
        np.testing.assert_allclose(live.v, replay.v)
        self.assertAlmostEqual(live.v[0,1]-p.v[0,1], .8, places=5)

    def test_fitted_contact_and_batch_stop(self):
        from contextlib import redirect_stdout
        import io
        import json
        from .__main__ import run
        from .wardrobe import inspect
        design = dict(wardrobe=dict(sock=dict(body="leg", cover="stocking", relation="fitted")))
        self.s.execute(dict(op="create", sources=[sheet("leg",0,0),sheet("stocking",0,0)], design=design))
        report = inspect(None, self.s.project.scene(0), design, dict(stress=False))
        self.assertEqual(report["state"], "review")
        check = dict(op="fit_review", checks=dict(sock=dict(kind="pair",part="leg",against="stocking")))
        move = dict(op="translate", base=0, parts=["stocking"], delta_mm=[0,-1,0], limit_mm=2)
        with redirect_stdout(io.StringIO()) as out:
            self.assertFalse(run(self.s,json.dumps([check,move])))
        result = json.loads(out.getvalue())
        self.assertEqual((result["state"],result["remaining"]), ("review",1))
        self.assertEqual(self.s.execute(move)["rev"], 1)

    def test_real_boundaries_and_self_intersections(self):
        a = sheet("a", 0, 0)
        b = sheet("b", 0, .35)
        c = dict(kind="mesh", id="fold",
                 vertices=[[-1,-1,0],[1,-1,0],[0,1,0],[0,0,-1],[0,0,1],[0,1,.5]],
                 triangles=[[0,1,2],[3,4,5]])
        self.s.execute(dict(op="create", sources=[a,b,c]))
        q = dict(op="fit_review", checks=dict(join=dict(kind="seam", part="a", against="b",
                 tolerance_mm=.1), fold=dict(kind="self", part="fold")))
        result = self.s.execute(q)
        self.assertEqual(result["state"], "fail")
        self.assertEqual(result["checks"]["fold"]["bind"]["triangle_pairs"], 1)
        self.assertAlmostEqual(result["checks"]["join"]["bind"]["gap_mm"], .35)
        q["checks"]["join"]["bounds_mm"] = [[-.1,-1,-.1],[.1,1,.1]]
        self.assertEqual(self.s.call(q)["error"]["code"], "miss")

    def test_dual_preserves_radius_and_rejects_scale(self):
        from .studio.playback import dual_points
        mats = np.repeat(np.eye(4)[None], 2, axis=0)
        mats[1,:2,:2] = [[0,-1],[1,0]]
        mats[:,2,3] = 2
        def evaluate():
            return dual_points(np.array([[1.,0,0]]), np.array([[0,1,0,0]]),
                               np.array([[.5,.5,0,0]]), mats)
        np.testing.assert_allclose(evaluate(), [[.5**.5,.5**.5,2.]])
        mats[1,1,0] = 2
        self.assertRaises(ValueError, evaluate)

    def test_build_reports_failure_on_final_revision(self):
        check = dict(wrist=dict(kind="seam", part="arm", against="hand", tolerance_mm=.05))
        result = self.s.execute(dict(sources=[sheet("arm",0,0),sheet("hand",0,1)],
                                     fit_review=dict(checks=check), repair=False, preview=False))
        self.assertEqual(result["state"], "fail")
        self.assertEqual(result["checks"]["fit"]["rev"], result["rev"])
        self.assertTrue(any(r["code"] == "fit_review" for r in result["issues"]))
