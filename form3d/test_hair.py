"""Form3D hair operations and compatible documents, without model or file writes."""
from dataclasses import replace
from pathlib import Path
import unittest

import numpy as np
from .hair.engine import Design
from .contacts import scan
from .geometry import Part, primitive
from .hair.scene import collection, styled
from .hair_check import review
from .session import Session


class HairTests(unittest.TestCase):
    def test_independent_hairmesh_source_and_controls(self):
        from .hair.api import source, document_request
        from .hair.hairmesh import rails, flow
        path = str(Path(__file__).parent/"examples/hair/fork.json")
        row = dict(kind="hair",recipe=path,independent=True)
        for bad in (dict(project="old"),dict(blend="old.blend"),dict(npz="old.npz"),
                    dict(head_from="old.json"),dict(recipe={"spec":{}}),
                    dict(recipe={"context":{"source":"old.blend"}}),
                    dict(recipe={"binding":{"id":"old"}}),dict(independent="yes")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                source(dict(row,**bad))
        with Session() as s:
            s.execute(dict(op="create",sources=[row]))
            rev=s.execute(dict(op="hair_recipe",base=0,change={"recipe":{"seed":12}}))["rev"]
            self.assertTrue(s.execute(dict(op="hair_inspect",rev=rev))["independent_source"])
            self.assertFalse(s.call(dict(op="hair_probe",mode="hairmesh",lock="curl.L",at=.5))["ok"])
            self.assertFalse(s.call(dict(op="hair_preview",compare=True,clay=True,out="invalid.png"))["ok"])
        _,args=document_request(["preview","--mode","hairmesh","--compare","--out","locks.png"])
        self.assertTrue(args["compare"])
        model=Design(source(row))
        lock=model.locks["curl.L"]
        sampled=rails(lock)
        self.assertEqual(sampled.shape[1:],(8,3))
        self.assertLess(len(sampled),len(lock.points))
        np.testing.assert_allclose(sampled[-1],np.broadcast_to(lock.points[-1],(8,3)))
        uv=flow(lock,lock.points[::-1])
        self.assertTrue(np.isfinite(uv).all())
        self.assertTrue((np.diff(uv[:,1])<0).all())

    def test_comparison_source_is_explicit(self):
        from .hair.comparison import references
        for ref in ({"back":{"image":"unused","origin":"generated"}},
                    {"front":{"image":"unused"}}):
            with self.assertRaises(ValueError):
                references(["front"],ref)

    def setUp(self):
        self.s = Session()
        self.addCleanup(self.s.__exit__, None, None, None)
        self.db = self.s.project
        path = Path(__file__).resolve().parent/"examples/hair/fork.json"
        self.s.execute(dict(op="create", sources=[dict(kind="hairlab", path=str(path))]))

    def test_native_hair_uses_scene_versions_and_shared_parameters(self):
        spec = self.s.execute(dict(op="hair_inspect", full=True))["spec"]
        with Session() as s:
            info = s.execute(dict(op="schema"))
            self.assertIn("hair",info["sources"])
            self.assertIn("hair_build",info["commands"])
            self.assertEqual(set(s.execute(dict(op="hair",action="schema"))["result"]["actions"]),
                             set(info["hair"]["actions"]))
            s.execute(dict(op="create",sources=[dict(kind="hair",recipe=spec)]))
            handle = dict(part="hair.curl.L",at=.45,twist_deg=3,limit_mm=6)
            new = s.execute(dict(op="hair_edit",base=0,edits=[handle]))["rev"]
            read = dict(op="hair_sheet",lock="curl.L")
            baseline = s.execute(read)["rows"]
            proposed = s.execute(dict(read,rev=new))["rows"]
            self.assertNotEqual(baseline,proposed)
            self.assertTrue(s.execute(dict(op="hair_check",rev=new))["passed"])
            s.execute(dict(op="apply",rev=new,if_rev=0))
            s.project.cache.clear()
            self.assertEqual(s.execute(read)["rows"],proposed)
            self.assertEqual(s.execute(dict(read,rev=0))["rows"],baseline)
            self.assertFalse(s.call(dict(op="hair_check",full="false"))["ok"])
            self.assertFalse(s.call(dict(op="hair",action="history",project="demo",mode="solid"))["ok"])

    def test_recipe_changes_share_character_history_and_restore_topology(self):
        from .test_engine import sheet

        with Session() as s:
            q = s.execute
            q(dict(op="create",sources=[sheet("face",0,0)]))
            spec = self.s.execute(dict(op="hair_inspect",full=True))["spec"]
            added = q(dict(op="hair_add",base=0,source=dict(recipe=spec)))
            q(dict(op="apply",rev=added["rev"],if_rev=0))
            edited = q(dict(op="hair_recipe",base=1,
                            change={"recipe":{"stations":53},"locks":{"tip.L":None,"tip.R":None}}))
            self.assertEqual(edited["head"],1)
            s.project.cache.clear()
            diff = q(dict(op="diff",base=1,rev=2))
            self.assertEqual(diff["removed"],["hair.tip.L","hair.tip.R"])
            self.assertEqual(diff["rebuilt"],["hair.curl.L","hair.curl.R"])
            self.assertEqual(q(dict(op="hair_check",rev=2))["count"],2)
            q(dict(op="apply",rev=2,if_rev=1))
            q(dict(op="restore",rev=1,if_rev=2))
            s.project.cache.clear()
            self.assertEqual(q(dict(op="hair_check"))["count"],4)
            self.assertEqual(q(dict(op="history"))["commits"],[0,1,2,3])
            self.assertEqual(q(dict(op="inspect",only=["face"]))["parts"],
                             q(dict(op="inspect",only=["face"],rev=0))["parts"])
            self.assertFalse(s.call(dict(op="hair",action="edit",project="old",
                                         revision=1,change={"recipe":{"sides":16}}))["ok"])

    def test_sampled_sections_keep_branch_and_station_correspondence(self):
        from .flow import hair_document

        parts, spec = collection(self.db.scene(0))
        doc = hair_document(parts, spec)
        model = Design(doc)
        model.require_valid()
        self.assertEqual(model.locks["tip.L"].parent, "curl.L")
        for part in parts.values():
            lock = model.locks[part.origin["lock"]]
            np.testing.assert_array_equal(np.c_[lock.points,lock.profile],part.guide[:,:7])
        doc["locks"]["tip.L"]["sampled"][2][3] = -1
        with self.assertRaises(ValueError):
            Design(doc)

    def test_fork_taper_roll_attachment_and_reload(self):
        from . import fork, flow
        from .hair.scene import edit

        parts, spec = collection(self.db.scene(0))
        original = parts["hair.curl.L"]
        # Isolate one real loft so that another pre-existing secondary lock cannot mask the split.
        row = {"parent":"curl.L", "side":-1, "at":.28, "share":.47,
               "sweep":[[0,0,0,0,0],[.54,6,2,0,37],[1,11,3,4,-12]]}
        cut, checks = fork.split({original.name:original}, {"wisp":row})
        child, parent = cut["hair.wisp"], cut[original.name]
        self.assertFalse(scan(cut,spec["head"]).peaks())
        self.assertGreater(checks["wisp"]["tip_gap_mm"], 3.)
        self.assertLess(checks["wisp"]["root_gap_mm"], .2)
        np.testing.assert_array_equal(parent.guide[:, :3],original.guide[:, :3])
        np.testing.assert_array_equal(parent.guide[:, 4],original.guide[:, 4])
        self.assertLess(parent.guide[51,3], original.guide[51,3])
        np.testing.assert_array_equal(child.guide[-1,3:6],np.zeros(3))
        spec = dict(spec,rules=[])
        model = Design(flow.hair_document(cut,spec))
        self.assertEqual(model.locks["wisp"].parent, "curl.L")
        np.testing.assert_allclose(model.locks["wisp"].profile,child.guide[:,3:7])
        updated, moves = edit(cut,spec["head"],dict(part=original.name,at=.28,twist_deg=2.,limit_mm=5.))
        self.assertEqual({m["role"] for m in moves},{"child","lock"})
        self.assertGreater(np.linalg.norm(updated[child.name].v-child.v),.1)
        fork.junction(updated[parent.name],updated[child.name])

    def test_fork_rejects_detachment_and_inconsistent_input(self):
        from . import fork

        parts, _ = collection(self.db.scene(0))
        parent = parts["hair.curl.L"]
        row = {"parent":"curl.L","at":.31,"side":1,"share":.5,"sweep":[[0,0,0,0,0],[1,15,0,0,25]]}
        for invalid in (dict(share=1), dict(side=0), dict(to=.2), dict(sweep=[[0,2,0,0,0],[1,1,1,0,0]])):
            with self.assertRaises(ValueError):
                fork.split(parts,{"new":dict(row,**invalid)})
        with self.assertRaises(ValueError):
            fork.junction(parent, replace(parent, v=parent.v+[1000,0,0]))

    def test_flow_fit_respects_an_isolated_contact_without_a_kink(self):
        from .flow import fitted

        distances = np.linspace(0., 100., 51)
        bound = np.zeros_like(distances)
        bound[25] = 4.
        shifts = fitted(distances, bound, 9.)
        self.assertTrue((shifts >= bound - 1.e-7).all())
        self.assertLess(abs(np.diff(shifts, n=2)).max(), .5)
        self.assertLess(shifts[0], .1)

    def test_flow_fill_keeps_outer_surface_edges_and_tip(self):
        from .flow import cushion
        from .hair.scene import as_lock

        part = self.db.scene(0)["hair.curl.L"]
        lock = as_lock(part)
        remote = replace(part, v=part.v + [0, 200, 0])
        rings = lock.rings(12)
        thick = cushion(lock, [remote], 12, 3., .71).rings(12)
        np.testing.assert_allclose(thick[:, :7], rings[:, :7], atol=1.e-9)
        np.testing.assert_allclose(thick[-1], rings[-1], atol=1.e-9)
        self.assertGreater(np.linalg.norm((thick - rings)[:, 9], axis=1).max(), .05)
        # No room to expand when the existing surface is itself the obstacle.
        blocked = cushion(lock, [part], part.origin["sides"], 3., .71)
        np.testing.assert_allclose(blocked.contour, 0., atol=1.e-9)

    def test_flow_order_and_visible_crossings(self):
        from .flow import crossing_checks, landmarks, layer_order

        view = {"contacts":[{"over":"left","under":"hidden","at":[0,0]},
                            {"over":None,"under":None}]}
        plan = {"map":{"hidden":"right"},"locks":{"left":{},"right":{}},
                "origin_px":[0,0],"px_per_mm":[1,1],"search_mm":3}
        marks = landmarks(view,plan)
        self.assertEqual(layer_order(plan,set(),marks),["right","left"])
        with self.assertRaises(ValueError):
            layer_order(plan,set(),marks+[("right","left",[0,0])])

        # Isolate a single real curl. Its translated copies are used as the
        # second layer and then as a third occluder in the same camera.
        part = self.db.scene(0)["hair.curl.L"]
        spec = {"head":{"center":part.guide[30,:3].tolist()}}
        items = {"hair.left":part,"hair.right":replace(part,v=part.v-[0,150,0])}
        result = crossing_checks(items,spec,marks,plan)[0]
        self.assertTrue(result["satisfied"] and result["visible"])
        inverted = crossing_checks(items,spec,[("right","left",[0,0])],plan)[0]
        self.assertFalse(inverted["satisfied"])
        items["hair.cover"] = replace(part,v=part.v+[0,150,0])
        self.assertFalse(crossing_checks(items,spec,marks,plan)[0]["visible"])

    def test_handle_follow_rebuild_and_restore(self):
        before = self.db.scene(0)
        part = before["hair.curl.L"]
        camera = dict(size=[100, 100], center_mm=part.guide[39, :3].tolist(), width_mm=20)
        hit = self.s.execute(dict(op="probe", camera=camera, pixel=[50,50]))["first"]
        self.assertEqual((hit["part"], hit["station"]), (part.name, 39))
        job = dict(part=part.name, station=hit["station"], delta_mm=[-4,0,0], twist_deg=12, limit_mm=15)
        r = self.s.execute(dict(op="hair_edit", base=0, edits=[job]))
        self.assertEqual(set(r["parts"]), {part.name, "hair.tip.L"})
        self.assertLess(r["max_edge_error_mm"], 1e-7)
        self.db.apply(1, 0)
        self.db.cache.clear()
        edited, spec = collection(self.db.scene(1))
        g = edited[part.name].guide
        np.testing.assert_allclose(g[39]-part.guide[39], [-4,0,0,0,0,0,12], atol=1e-8)
        np.testing.assert_array_equal(g[:2], part.guide[:2])
        doc = styled(edited, self.db.scene(0), spec)
        model = Design(doc)
        model.require_valid()
        np.testing.assert_array_equal(model.locks["tip.L"].points, edited["hair.tip.L"].guide[:, :3])
        doc["styled_guides"]["curl.L"]["source"][0][0] += .1
        with self.assertRaises(ValueError):
            Design(doc)
        self.db.restore(0, 1)
        self.db.cache.clear()
        np.testing.assert_array_equal(self.db.scene(2)[part.name].guide, part.guide)

    def test_hierarchy_and_invalid_edit_are_atomic(self):
        r = self.s.execute(dict(op="hair_edit", base=0, edits=[
            dict(scope="group", group="temple", spread_mm=4, limit_mm=12)]))
        self.assertEqual(len(r["parts"]), 4)
        r = self.s.execute(dict(op="hair_edit", base=0, edits=[
            dict(scope="detail", part="hair.tip.R", twist_deg=8, limit_mm=10)]))
        self.assertEqual(r["parts"], ["hair.tip.R"])
        bad = self.s.call(dict(op="hair_edit", base=0, edits=[
            dict(scope="all", spread_mm=2, limit_mm=8),
            dict(part="hair.tip.L", station=0, delta_mm=[1,0,0], limit_mm=5)]))
        self.assertFalse(bad["ok"])
        self.assertEqual(len(self.db.history()["versions"]), 3)
        self.assertEqual(self.db.head, 0)

    def test_new_curve_warning_is_localized(self):
        old = self.db.scene(0)["hair.tip.L"]
        g = old.guide.copy()
        g[30,0] += 5.
        g[37,6] += 40.
        g[-2,3] += 3.
        warnings = review(old, replace(old, guide=g))["warnings"]
        self.assertTrue({"turn_added_deg", "twist_added_deg_per_mm", "width_flare_mm"}
                        <= {w["kind"] for w in warnings})
        self.assertTrue(all(len(w["point_mm"]) == 3 for w in warnings))

    def test_contact_zones_and_fitted_hairlab_roundtrip(self):
        pair = ["hair.tip.L","hair.curl.L"]
        q = dict(op="hair_relations",only=pair)
        prior = self.s.execute(q)
        self.assertEqual([g["mode"] for g in prior["nearest_spans"]],["merge","fit","separate"])
        self.assertEqual(prior["conflicts"],1)
        rule = dict(part=pair[0],other=pair[1],range=[0,.25],mode="merge")
        custom = self.s.execute(dict(q,rules=[rule]))
        self.assertGreater(custom["nearest_spans"][0]["stations"][1],prior["nearest_spans"][0]["stations"][1])
        result = self.s.execute(dict(op="hair_groom",base=0))
        self.assertEqual(result["after"]["conflicts"],0)
        self.assertEqual(result["hairlab"]["connected_roots"],2)
        self.assertEqual(self.db.head,0)
        self.db.cache.clear()
        updated,spec = collection(self.db.scene(result["rev"]))
        old = self.db.scene(0)
        model = Design(styled(updated,old,spec))
        model.require_valid()
        for name in pair:
            p = updated[name]
            np.testing.assert_array_equal(p.guide[:,:7],old[name].guide)
            ring = model.locks[p.origin["lock"]].rings(p.origin["sides"])
            np.testing.assert_allclose(ring[:-1].reshape(-1,3),p.v[:-2],atol=1e-7)
        reply = self.s.execute(dict(op="hair_groom",base=result["rev"]))
        self.assertTrue(reply["unchanged"])

    def test_edged_crossing_with_no_inside_vertices(self):
        def bar(name, x, y, z):
            v, f = primitive(dict(kind="loft", id=name, sides=12,
                                  sections=[[z,0,0,x,y],[z+2,0,0,x,y]]))
            return Part(name, v, f, origin=dict(sides=12))
        a = bar("x", 10, .5, 0)
        b = bar("y", .5, 10, 0)
        # Translate the crossing away from both cap centres.
        b = b.updated(b.v+[4,4,.25])
        head = dict(center=[0,0,-100], radii=[1,1,1])
        result = scan({"x": a, "y": b}, head)
        self.assertFalse(result.inside)
        self.assertIn(("x","y"), result.edges)
        self.assertFalse(scan({"x": a, "y": b.updated(b.v+[0,0,5])}, head).peaks())


    def test_union_volume_and_coverage(self):
        from .canopy import Canopy
        sides = 24
        v,tri = primitive(dict(kind="loft", id="layer",sides=sides,
                               sections=[[106,0,0,22,16],[118,0,0,22,16]]))
        a = Part("layer",v,tri)
        b = replace(a,name="second",v=v+[0.,0.,6.])
        c = Canopy(dict(center=[0.,0.,0.],radii=[90.,90.,100.]),192)
        ref = c.sample({"first":a,"second":b})
        area = sides*.5*22.*16.*np.sin(2*np.pi/sides)
        self.assertAlmostEqual(ref["volume_mm3"]/(area*18.),1.,delta=.012)
        c.protect(ref,0.)
        moved = c.report(c.sample({"first":a.updated(v+[10.,0.,0.])}))
        self.assertGreater(moved["newly_bare_rays"],0)
        self.assertGreater(moved["crown_gap_mm2"],0)

    def test_shared_normals_follow_revisions_and_expire_on_rebuild(self):
        base = self.db.scene(0)
        parts,spec = collection(base)
        keys = ["hair.tip.L","hair.tip.R"]
        for key in keys:
            p = parts[key]
            field = np.zeros_like(p.v)
            field[11] = [0.,.6,.8]
            parts[key] = replace(p,shading=field)
        self.db.save(0,parts,dict(op="test"))
        self.db.cache.clear()
        old = self.db.scene(1)
        self.assertEqual(set(self.db.diff(0,1)["normals"]),set(keys))
        np.testing.assert_allclose(old[keys[0]].normals[11],[0.,.6,.8])
        doc = styled(old,self.db.scene(0),spec)
        model = Design(doc)
        np.testing.assert_allclose(model.locks["tip.L"].normals[11],[0.,.6,.8])
        doc["styled_guides"]["tip.L"]["normals"]["sides"] += 1
        with self.assertRaises(ValueError):
            Design(doc)
        self.s.execute(dict(op="hair_edit",base=1,edits=[
            dict(part=keys[0],scope="detail",twist_deg=3,limit_mm=6)]))
        self.db.cache.clear()
        self.assertIsNone(self.db.scene(2)[keys[0]].shading)
        self.assertIsNotNone(self.db.scene(2)[keys[1]].shading)

    def test_crown_separates_shading_from_geometry(self):
        from .crown import Dome,assess,normals
        from .geometry import loft
        from .hair.geometry import Lock
        parts = {}
        for side in (-1,1):
            name = "hair.band"+str(side)
            y = np.linspace(-42,42,35)
            points = np.c_[np.full(len(y),11.1*side),y,116.+side*1.8-y*y/220.]
            profile = np.tile([11.,11.,6.,0.],(len(y),1))
            lock = Lock(name,"band",points,profile,np.array([-1.,0.,0.]))
            v,tri = loft(lock.rings(16))
            parts[name] = Part(name,v,tri,guide=np.c_[points,profile],
                               origin=dict(sides=16,parent="",group="band"))
        dome = Dome(dict(center=[0.,0.,0.],radii=[88.,94.,101.]),parts,5.,n=112)
        shaded = normals(parts,dome)
        original = assess(parts,dome)
        final = assess(shaded,dome)
        self.assertGreater(original["mean_step_mm"],1.)
        self.assertEqual(final["mean_step_mm"],original["mean_step_mm"])
        self.assertLess(final["mean_normal_deg"],original["mean_normal_deg"])
        self.assertTrue(all(shaded[k].v is p.v for k,p in parts.items()))

    def test_contour_survives_edit_and_hairlab_roundtrip(self):
        from .hair.scene import as_lock, rebuild
        from .groom import Fitter
        base = self.db.scene(0)
        name = "hair.tip.L"
        lock = as_lock(base[name])
        sides = base[name].origin["sides"]
        heights = np.zeros((len(lock.points),sides))
        heights[8:19,1] = np.sin(np.linspace(0.,np.pi,11))*.07
        target = rebuild(base[name],replace(lock,contour=heights))
        self.db.save(0,{**base,name:target},dict(op="test"))
        result = self.s.execute(dict(op="hair_edit",base=1,edits=[
            dict(part=name,scope="detail",twist_deg=3,limit_mm=6)]))
        self.db.cache.clear()
        parts,spec = collection(self.db.scene(result["rev"]))
        doc = styled(parts,base,spec)
        model = Design(doc)
        model.require_valid()
        edited = model.locks["tip.L"]
        np.testing.assert_allclose(edited.contour,heights)
        self.assertFalse(np.array_equal(target.v,parts[name].v))
        np.testing.assert_allclose(edited.rings(sides)[:-1].reshape(-1,3),parts[name].v[:-2])
        f = Fitter(parts,spec)
        np.testing.assert_allclose(f.mesh(f.rest_fit)[f.ranges[f.index[name]]],edited.rings(sides))
        self.assertIsNone(as_lock(base[name]).contour)
        doc["styled_guides"]["tip.L"]["contour"]["mm"][0][1] = -100.
        with self.assertRaises(ValueError):
            Design(doc)

    def test_preserve_from_a_fitted_version(self):
        from .hair.scene import rebuild,as_lock
        base = self.db.scene(0)
        fitted = {}
        for name,p in base.items():
            lock = as_lock(p)
            layer = np.zeros((len(p.guide),5))
            layer[:,2:] = -.18*lock.profile[:,:3]
            fitted[name] = rebuild(p,replace(lock,fit_layer=layer))
        rev = self.db.save(0,fitted,dict(op="test"))["rev"]
        initial = self.s.execute(dict(op="hair_volume",rev=rev,reference=0))
        self.assertLess(initial["volume_ratio"],.8)
        result = self.s.execute(dict(op="hair_groom",base=rev,preserve=dict(reference=0)))
        self.assertEqual(result["after"]["conflicts"],0)
        self.assertEqual(self.db.head,0)
        start,end = (result["volume"][k] for k in ("separated","final"))
        self.assertLess(abs(1.-end["volume_ratio"]),abs(1.-start["volume_ratio"]))
        self.assertLessEqual(end["missed_rays"],start["missed_rays"])
        self.assertLessEqual(end["crown_gap_mm2"],start["crown_gap_mm2"])


if __name__ == "__main__":
    unittest.main()
