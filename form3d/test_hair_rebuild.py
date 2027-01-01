"""Local checks for joined shafts, silhouettes, mounting and review history."""
import json
from io import BytesIO
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from .geometry import Part
from .hair.junction import web
from .hair.rebuild import inspect, anchor
from .hair.workbench import wire
from .session import Session


def source(groove=.15):
    return dict(kind="hair_web",id="lock",steps=12,columns=6,tail_steps=12,groove=groove,
                sections=[[0,0,z,4,0,0,2] for z in (6,0,-6)],
                tips=[dict(handle_mm=[x,0,-9],end_mm=[1.4*x,0,-13]) for x in (-2,2)])


def drawing_job():
    return json.loads((Path(__file__).parent / "examples/hair/visible-lock.json").read_text("utf8"))


class RebuildTests(unittest.TestCase):
    def test_crossings_separate_pair_nearby_and_actual_foreground(self):
        from .reconstruction_check import measure_order
        from .reconstruction_review import counts, summarize
        from .test_lock_review import box

        def block(name, depth):
            p = box(name, 0)
            return p.updated(p.v+[0,depth,0])

        scene = {"a":block("a",0), "b":block("b",5)}
        camera = {"F":[0,100,100,1]}
        mapping = {"F1":"a","F2":"b"}
        cross = dict(over="F1",under="F2",at=[100.,95.])
        marks = [cross,dict(cross,at=[105.,95.]),dict(cross,at=[180.,95.]),
                 dict(cross,over="F2",under="F1"),dict(cross,over="F3")]
        rows = measure_order(camera,mapping,marks,scene,np.zeros(3))
        self.assertEqual([r["at_mark"] for r in rows],
                         ["visible","no_overlap","no_overlap","reversed","unresolved"])
        result = counts(rows)
        self.assertEqual(result["pair"]["matched"],2)
        self.assertEqual(result["matched_at_mark"],1)
        self.assertEqual(result["matched_any_sample"],2)
        self.assertEqual(rows[-1]["foremost"], "a")
        self.assertIsNone(rows[2]["foremost"])
        for y, reason in ((-5,"hidden"),(0,"ambiguous")):
            scene["other"] = block("other", y)
            row = measure_order(camera,mapping,[cross],scene,np.zeros(3))[0]
            self.assertEqual(row["status"],"matched")
            self.assertEqual(row["at_mark"],reason)
            self.assertEqual(row["visible_samples"],0)
        report = summarize(dict(cameras=camera, unassigned=["F3"],
                                summary=dict(crown_rays=12,covered_by_locks=9,covered=12),
                                comparison=dict(views={"F":dict(median_px=[2,3])},
                                                per_lock={"a":dict(max_turn_deg=[15,12,34])})),rows)
        self.assertEqual(report["crown"]["base_only"],3)
        self.assertEqual(report["state"],"review")
        self.assertIn("guide_regression:F",report["issues"])
        self.assertIn("a",report["worse_peaks_deg"])

    def test_protected_projection_and_no_unrequested_fairing(self):
        from .hair.edge_fit import fit
        from .geometry import Problem, basis

        row = drawing_job()[0]["sources"][0]
        edges = np.array(row["edges_mm"], float)
        edges[:, 1:3, 1] = [-4, 3]
        camera = dict(view="side", center_mm=[0,0,0], size=[201,201], width_mm=40.2)
        spec = dict(views=dict(side=dict(camera=camera, tip_px=[100,175])))
        unchanged, _ = fit(spec, edges)
        np.testing.assert_allclose(unchanged, edges, atol=1e-10)
        spec["views"]["side"]["tip_px"] = [107,168]
        for view in ("front", dict(yaw_deg=25, elevation_deg=10)):
            protected = dict(spec, preserve_view=view)
            moved, report = fit(protected, edges)
            self.assertLess(report["after"]["side"]["rms_px"], report["before"]["side"]["rms_px"])
            np.testing.assert_allclose((moved-edges) @ basis(view)[:2].T, 0, atol=1e-10)
            np.testing.assert_allclose(moved[:,0], edges[:,0])
        with self.assertRaises(Problem):
            fit(dict(spec, preserve_view="side"), edges)
        with self.assertRaises(Problem):
            fit(dict(spec, preserve_view="front"), None)
        with Session() as s:
            s.execute(dict(op="create", sources=[dict(row, edge_fit=dict(spec, preserve_view="front"))]))
            data = s.execute(dict(op="hair_connectivity", only=["fringe"]))["parts"][0]
            self.assertEqual(data["construction"]["fit"]["protected_projection"]["peak_mm"], 0)

    def test_visible_checks_whole_scene_and_protects_unbroken_surface(self):
        create, edit, _ = drawing_job()
        row = create["sources"][0]
        edges = np.asarray(row["edges_mm"])
        back = dict(row, id="back", edges_mm=(edges+[0,5,0]).tolist())
        narrow = dict(row, id="strand", edges_mm=(edges*[.2,1,1]+[0,-5,0]).tolist(), depth_mm=1)
        face = dict(kind="visible", name="face", part="fringe", camera=edit["camera"],
                    path_px=[[87,100],[113,100]])
        pair = dict(face, name="pair", kind="front", against=["back"])
        runs = dict(face, name="sequence", then=["strand","fringe"])
        with Session() as s:
            s.execute(dict(create, sources=[row, back, narrow]))
            info = s.execute(dict(op="hair_connectivity", only=["fringe"], checks=[pair,face,runs]))
            self.assertEqual(info["failed"], ["face"])
            self.assertEqual(info["checks"]["face"]["other"], "strand")
            self.assertEqual(info["checks"]["face"]["actual"], ["fringe","strand","fringe"])
            self.assertEqual(len(info["checks"]["sequence"]["starts_px"]), 3)
            marks = info["checks"]["sequence"]["crossings_px"]
            check = dict(runs, crossings_px=marks, tolerance_px=.3, max_shift_px=.2)
            moved = dict(narrow, edges_mm=(np.array(narrow["edges_mm"])+[.9,0,0]).tolist())
            locked = s.call(dict(op="hair_rebuild", base=0, sources=[moved], checks=[check]))
            self.assertEqual(locked["error"]["code"], "hair_check")
            self.assertGreater(locked["error"]["checks"]["sequence"]["shift"]["peak_px"], .2)
            frozen = dict(runs, max_shift_px=.2)
            self.assertEqual(s.call(dict(op="hair_rebuild", base=0, sources=[moved], checks=[frozen]))
                             ["error"]["checks"]["sequence"]["reason"], "crossing_shift")
            offset = dict(runs, crossings_px=[[x+1, y] for x,y in marks], tolerance_px=.4)
            diff = s.execute(dict(op="hair_connectivity", only=["fringe"], checks=[offset]))
            data = diff["checks"]["sequence"]
            self.assertEqual(data["reason"], "crossing_offset")
            self.assertEqual(data["reference"]["failed"], 2)
            self.assertAlmostEqual(data["reference"]["peak_px"], 1)
            for bad in [check, dict(offset, crossings_px=marks[::-1]), dict(offset, tolerance_px=-1)]:
                self.assertFalse(s.call(dict(op="hair_connectivity", only=["fringe"], checks=[bad]))["ok"])
            failed = s.call(dict(op="hair_rebuild",base=0,sources=[row],checks=[face]))
            self.assertEqual(failed["error"]["code"], "hair_check")
            rebuilt = s.execute(dict(op="hair_rebuild",base=0,sources=[dict(row,depth_mm=3.1)],checks=[check]))
            self.assertEqual(rebuilt["rev"], 1)
            gap = dict(face, path_px=[[85,100],[50,100]])
            result = s.execute(dict(op="hair_connectivity",only=["fringe"],checks=[gap]))
            self.assertEqual(result["checks"]["face"]["reason"], "gap")
            missing = dict(runs,path_px=[[87,100],[89,100]])
            result = s.execute(dict(op="hair_connectivity",only=["fringe"],checks=[missing]))
            self.assertEqual(result["checks"]["sequence"]["reason"], "missing_transition")
        with Session() as s:
            s.execute(dict(create, sources=[row, dict(row,id="twin")]))
            checked = s.execute(dict(op="hair_connectivity",only=["fringe"],checks=[face]))
            self.assertEqual(checked["checks"]["face"]["reason"], "ambiguous")
        with Session() as s:
            result = s.execute(dict(sources=[row, back, narrow], preview=False,repair=False,
                                    delivery=dict(atlas=False,appearance=False),
                                    hair_review=dict(checks=[face])))
            self.assertEqual(result["checks"]["hair"]["face"]["other"],"strand")
            self.assertEqual(result["delivery"]["state"],"blocked")

    def test_local_strokes_on_evaluated_solid_and_protected_root(self):
        from .hair.workbench import flow

        create, edit, review = drawing_job()
        with Session() as s:
            s.execute(create)
            scene = s.project.scene(0)
            old = scene["fringe"]
            result = s.execute(edit)
            self.assertEqual(result["head"], 0)
            self.assertEqual(result["checks"]["upper"]["peak_mm"], 0)
            self.assertTrue(result["checks"]["backing"]["passed"])
            self.assertGreater(result["strokes"][0]["before_px"], 3)
            self.assertGreater(result["strokes"][1]["moved"], 0)
            s.project.cache.clear()
            p = s.project.scene(result["rev"])["fringe"]
            np.testing.assert_array_equal(old.f,p.f)
            np.testing.assert_array_equal(old.v[flow(old)<=.35],p.v[flow(p)<=.35])
            # The front recess leaves the camera-facing outline and backing intact.
            np.testing.assert_array_equal(old.v[old.v[:,1]>=0,1],p.v[old.v[:,1]>=0,1])
            self.assertLess(p.v[:,1].min(),-1)
            checked = s.execute(review)
            self.assertEqual(checked["failed"], [])
            self.assertFalse(checked["checks"]["outer"]["before"]["passed"])
            self.assertLess(checked["checks"]["outer"]["peak_px"], .4)
            self.assertEqual(checked["parts"][0]["construction"]["sculpts"][0]["kinds"],["outline","crease"])
            self.assertEqual(anchor(s.project,1),0)
            s.execute(dict(op="apply",if_rev=0,rev=1))
            s.execute(dict(op="restore",if_rev=1,rev=0))
            np.testing.assert_array_equal(s.project.scene(s.project.head)["fringe"].v,old.v)

    def test_failed_checks_are_atomic_and_identify_the_occluder(self):
        create, edit, _ = drawing_job()
        row = create["sources"][0]
        occluder = dict(row,id="bang",edges_mm=(np.array(row["edges_mm"])+[0,-5,0]).tolist())
        cover = edit["checks"][1]
        front = dict(cover,name="overlap",kind="front",against=["bang"])
        with Session() as s:
            s.execute(dict(create,sources=[row,occluder]))
            read = s.execute(dict(op="hair_connectivity",only=["fringe"],checks=[cover,front]))
            self.assertEqual(read["failed"],["overlap"])
            self.assertEqual(read["checks"]["overlap"]["other"],"bang")
            error = s.call(dict(edit,against=["bang"],strokes=edit["strokes"][1:]))["error"]
            self.assertEqual(error["other"],"bang")
            too_thick = dict(row,depth_mm=6)
            checks = [edit["checks"][0],dict(cover,max_mm=3)]
            fail = s.call(dict(op="hair_rebuild",base=0,sources=[too_thick],checks=checks))["error"]
            self.assertEqual(fail["code"],"hair_check")
            self.assertEqual(fail["failed"],["upper","backing"])
            self.assertGreater(fail["checks"]["upper"]["peak_mm"],1)
            self.assertFalse(s.call(dict(edit,checks=[dict(cover,kind="clear")]))["ok"])
            self.assertEqual(s.project.head,0)
            self.assertEqual(s.execute(edit)["rev"],1)

    def test_layers_only_do_not_grow_an_extra_tip_and_follow_local_edits(self):
        from .hair.workbench import flow

        create, edit, _ = drawing_job()
        row = create["sources"][0]
        row["layers"] = dict(inset_mm=.3,heights_mm=[0,.2,.4],fine=2,wisps=1)
        with Session() as s:
            s.execute(create)
            info = s.execute(dict(op="hair_connectivity",only=["fringe"]))["parts"][0]
            self.assertEqual((info["tip_islands"],info["expected_tips"]),(1,1))
            result = s.execute(edit)
            self.assertTrue(result["layers"]["fringe.under"]["moved"])
            s.project.cache.clear()
            after = s.project.scene(result["rev"])
            for name,p in s.project.scene(0).items():
                keep = flow(p) <= .35
                np.testing.assert_array_equal(after[name].v[keep],p.v[keep])

    def test_build_checks_the_requested_silhouette_before_delivery(self):
        create, edit, review = drawing_job()
        with Session() as s:
            schema = s.execute(dict(op="schema"))
            self.assertIn("hair_review",schema["commands"]["build"])
            self.assertIn("hair_sculpt",schema["commands"])
            opts = dict(preview=False,repair=False,delivery=dict(atlas=False,appearance=False),
                        hair_review=dict(checks=review["checks"]))
            rejected = s.execute(dict(opts,sources=create["sources"]))
            self.assertEqual(rejected["state"],"fail")
            self.assertEqual(rejected["delivery"]["state"],"blocked")
            self.assertEqual(rejected["hair"]["fringe"]["shape"],"single")
            self.assertIn("hair_check",[i["code"] for i in rejected["issues"]])
            rev = s.execute(dict(edit,base=rejected["rev"]))["rev"]
            s.execute(dict(op="apply",rev=rev,if_rev=rejected["rev"]))
            result = s.execute(dict(opts,if_rev=rev))
            self.assertNotEqual(result["state"],"fail")
            self.assertTrue(s.execute(dict(op="build_status"))["checks"]["hair"]["outer"]["passed"])

    def test_drawn_edges_rebuild_as_one_root_and_export_masked_layers(self):
        from .delivery import decode
        from .playcheck import verify
        from .rig import model

        job, check = json.loads((Path(__file__).parent / "examples/hair/drawn-lock.json").read_text("utf8"))
        row = job["sources"][0]
        plain = {k: v for k, v in row.items() if k not in ("tips", "split", "layers")}
        with Session() as s:
            schema = s.execute(dict(op="schema"))
            self.assertTrue({"edge_fit","layers"} <= set(schema["source_fields"]["hair_wall"]))
            s.execute(dict(op="create", sources=[plain]))
            base = s.project.scene(0)["fringe"]
            fit = base.origin["edge_fit"]
            self.assertLess(fit["after"]["three"]["rms_px"], 1)
            self.assertEqual(fit["edges_mm"][0][-1], fit["edges_mm"][1][-1])
            rev = s.execute(dict(op="hair_rebuild",base=0,sources=[row]))["rev"]
            s.project.cache.clear()
            scene = s.project.scene(rev)
            result = s.execute(dict(check, rev=rev))["parts"][0]
            fit_input = result["construction"]["fit"]
            self.assertTrue(fit_input["from_drawings"])
            self.assertEqual(fit_input["views"]["three"]["usage"],"holdout")
            self.assertTrue(fit_input["views"]["three"]["marked_tip"])
            self.assertTrue(result["closed_single"])
            self.assertEqual((result["tip_islands"],result["self_intersections"]),(2,0))
            self.assertEqual(set(result["layers"]), set(scene) - {"fringe"})
            self.assertEqual(len(result["layers"]), 5)
            self.assertGreater(np.ptp(scene["fringe.under"].v[:,0]),np.ptp(scene["fringe"].v[:,0]))
            design = s.project.design(rev)
            for key in result["layers"]:
                self.assertEqual(design["roles"][key]["parent"], "fringe")
                with Image.open(BytesIO(scene[key].texture.tobytes())) as png:
                    self.assertEqual(png.getchannel("A").getextrema(), (0,255))
            gl = decode(model(scene, design, rev=rev))
            self.assertEqual(verify(gl,scene,scene,design,{},rev)["state"], "verified")
            self.assertEqual(sum(m["alphaMode"]=="MASK" for m in gl.d["materials"]), 5)
            back = s.execute(dict(op="hair_rebuild",base=rev,sources=[plain]))["rev"]
            s.project.cache.clear()
            self.assertEqual(list(s.project.scene(back)), ["fringe"])
            self.assertEqual(len(s.project.scene(rev)), 6)
            self.assertEqual(s.project.head, 0)
            # A withheld view is diagnostic only, even if it contradicts all fit views.
            views = row["edge_fit"]["views"]
            views["three"]["tip_px"] = [25,25]
            other = s.execute(dict(op="hair_rebuild",base=0,sources=[plain]))["rev"]
            np.testing.assert_allclose(s.project.scene(other)["fringe"].v, base.v)
            views["side"]["usage"] = "holdout"
            bad = s.call(dict(op="hair_rebuild",base=0,sources=[plain]))
            self.assertEqual(bad["error"]["code"], "fit")

    def test_one_visible_stroke_fits_without_changing_depth_or_roots(self):
        from PIL import ImageDraw

        edges = [[[-6,0,24],[-6,-3,9],[-6,-5,-8],[0,-3,-21]],
                 [[6,0,24],[6,-3,9],[6,-5,-8],[0,-3,-21]]]
        im = Image.new("RGB",(129,129),"white")
        ImageDraw.Draw(im).line([(48,16),(48,42),(49,68),(51,81)],fill="black",width=2)
        ref = dict(image="ink",camera=dict(view="front",size=[129,129],center_mm=[0,0,0],
                                          width_mm=64.5), a_span=[0.14,0.67],snap_px=6)
        row = dict(kind="hair_wall",id="side",edges_mm=edges,depth_mm=2,
                   edge_fit=dict(views={"drawing":ref},limit_mm=3))
        with Session() as s, patch("form3d.fitting.reference.load",return_value=im):
            s.execute(dict(op="create",sources=[row]))
            info = s.project.scene(0)["side"].origin["edge_fit"]
            self.assertLess(info["after"]["drawing"]["ink_mae_px"], info["before"]["drawing"]["ink_mae_px"])
            self.assertLessEqual(info["peak_mm"],3.000001)
            points = np.array(info["edges_mm"])
            np.testing.assert_allclose(points[:,:,1], np.array(edges)[:,:,1])
            np.testing.assert_allclose(points[:,0], np.array(edges)[:,0])

    def test_ribbon_feedback_moves_its_whole_lock(self):
        from .hair.workbench import FORMAT, flow

        row = dict(kind="hair_wall",id="fan",depth_mm=2,steps=30,layers=dict(fine=1,wisps=0),
                   guides_mm=[[[x,0,z] for z in (24,0,-24)] for x in (-5,0,5)])
        with Session() as s:
            s.execute(dict(op="create",sources=[row]))
            scene = s.project.scene(0)
            p = scene["fan.flow"]
            idx = int(np.argmin(abs(flow(p)[p.f].mean(1) - 0.55)))
            face = p.f[idx]
            mark = dict(part=p.name,triangle=idx,vertices=face.tolist(),barycentric=[1/3]*3,
                        point_mm=p.v[face].mean(0).tolist())
            data = dict(format=FORMAT,project="memory",base=0,a=mark,family=[p.name],intent="smooth",
                        camera=dict(yaw_deg=0,elevation_deg=0,height_mm=60,center_mm=[0,0,0]),
                        trial=dict(radius=0.42,delta_mm=[0,0.2,0]))
            result = s.execute(dict(op="hair_feedback",feedback=data,propose=True))
            self.assertEqual(set(result["parts"]),set(scene))
            self.assertNotIn("fan.wisps",scene)

    def test_paired_cubic_edges_are_shared_by_both_skins_to_the_tip(self):
        edges = np.array([
            [[0,0,18], [2,0,14], [7,0,4], [0,0,0]],
            [[2,0,18], [8,0,14], [13,0,1], [0,0,0]],
        ])
        spec = dict(kind="hair_wall", id="curl", edges_mm=edges.tolist(),
                    depth_mm=[1,2,1,0], steps=24, columns=8)
        with Session() as s:
            s.execute(dict(op="create", sources=[spec]))
            p = s.project.scene(0)["curl"]
            self.assertTrue(inspect(p)["closed_single"])
            # A single cubic span is a Bezier. Check both seams on the actual
            # mesh, including the last ring, where a second taper would show.
            t = (p.art[:-1:16,1] - .006)/.988
            a = 1-t
            expected = np.c_[a**3,3*a*a*t,3*a*t*t,t**3] @ edges
            np.testing.assert_allclose(p.v[:-1:8].reshape(-1,2,3), expected.transpose(1,0,2), atol=1e-5)
            np.testing.assert_allclose(p.v[-1], edges[0,-1])
            edges[1,-1,0] = 3
            rejected = s.call(dict(op="hair_rebuild",base=0,sources=[dict(spec,edges_mm=edges.tolist())]))
            self.assertIn("error",rejected)

    def test_surface_groove_has_a_backing_all_the_way_to_the_notch(self):
        face = dict(face_mm=[[[x,0,z] for x in (-6,0,6)] for z in (12,6,0)],
                    back_mm=[[0,2,0]]*3, pitch_mm=.55,
                    rim_mm=[[[-5,0,-6],[-4,0,-9]], [[-1.5,0,-8],[0,0,-6]],
                            [[2,0,-9],[5,0,-10]], [[6,0,-5],[6,0,0]]],
                    strokes=[dict(rail=8,stop=1,path_mm=[[0,0,-3]],width_mm=1.6,depth_mm=.5)])
        row = dict(kind="hair_wall",id="curl",steps=14,columns=16,relief=face)
        def crossings(part, z):
            return sorted(h["point_mm"][1] for h in part.hits(np.array([.05,-4,z]),np.array([0.,1.,0.])))

        with Session() as s:
            s.execute(dict(op="create",sources=[row]))
            before = s.project.scene(0)["curl"]
            face["strokes"][0]["depth_mm"] = .8
            rev = s.execute(dict(op="hair_rebuild",base=0,sources=[row]))["rev"]
            s.project.cache.clear()
            after = s.project.scene(rev)["curl"]
            info = inspect(after,intersections=True)
            self.assertTrue(info["closed_single"])
            self.assertEqual(info["self_intersections"],0)
            # A deeper groove moves only the front. A ray reaches the
            # background only below the actual notch, between the two tips.
            for z in (-1.5,-4.5,-5.8):
                front,back = crossings(before,z)
                recessed,fixed = crossings(after,z)
                self.assertLess(front,recessed)
                self.assertLess(recessed,fixed)
                self.assertAlmostEqual(back,fixed,places=5)
            self.assertEqual(crossings(after,-7.5),[])

            # A lower stroke can run towards a shoulder close to the last
            # station. Without an explicit rail the upper strip stays fixed.
            tail = dict(stop=1,path_mm=[[-2,0,-3],[0,0,-.8],[2,0,-3]],
                        width_mm=2,depth_mm=.4)
            plain = dict(row,relief=dict(face,strokes=[]))
            local = dict(row,relief=dict(face,strokes=[tail]))
            r0 = s.execute(dict(op="hair_rebuild",base=rev,sources=[plain]))["rev"]
            result = s.execute(dict(op="hair_rebuild",base=r0,sources=[local]))
            p0,p1 = (s.project.scene(r)["curl"] for r in [r0,result["rev"]])
            self.assertEqual(result["construction"]["curl"]["after"]["tail_only"],1)
            self.assertEqual(result["construction"]["curl"]["after"]["rail_only"],0)
            np.testing.assert_array_equal(p0.v[:15*17],p1.v[:15*17])
            self.assertGreater(crossings(p1,-4.5)[0],crossings(p0,-4.5)[0])

    def test_staggered_forks_share_rows_at_different_heights(self):
        def tip(a, b, z, end):
            return dict(guides_mm=[[[x,0,z],[end,0,z-3]] for x in (a,b)],
                        depth_mm=[.6,0], steps=8)

        lower = dict(guides_mm=[[[.5,0,-2],[1,0,-5]],[[6,0,-2],[7,0,-5]]],
                     depth_mm=[1,1], steps=8, forks=[tip(1,3.6,-7,2),tip(4.5,7,-7,6)])
        row = dict(kind="hair_wall",id="fan",steps=12,columns=5,depth_mm=[1,1,1],
                   guides_mm=[[[x,0,z] for z in (9,4,0)] for x in (-6,6)],
                   forks=[tip(-7,-1,-2,-4),lower])
        with Session() as s:
            s.execute(dict(op="create",sources=[row]))
            s.project.cache.clear()
            p = s.project.scene(0)["fan"]
            info = inspect(p,intersections=True)
            self.assertTrue(info["closed_single"])
            self.assertEqual((info["shaft_islands"],info["tip_islands"],info["self_intersections"]),(1,3,0))
            np.testing.assert_allclose(p.v[p.origin["fork_vertices"],2], [0,-5])
            lower["forks"][1]["guides_mm"][1][-1][0] += 1
            self.assertIn("error", s.call(dict(op="hair_rebuild",base=0,sources=[row])))

    def test_middle_guides_shape_a_connected_fork_and_survive_reload(self):
        rails = [[[x, 0, z] for z in (12, 6, 0, -6)] for x in (-4, 0, 4)]
        spec = dict(kind="hair_wall", id="fan", guides_mm=rails, depth_mm=[1,2,2,1],
                    split=.6, tips=[dict(share=2),dict(share=1,length=.87)],
                    profiles=[[.1,1,.1],[.2,1,.2],[.1,.8,.1]], finish=dict(seed=4))
        with Session() as s:
            s.execute(dict(op="create", sources=[spec]))
            base = s.project.scene(0)["fan"]
            info = inspect(base)
            self.assertTrue(info["closed_single"])
            self.assertEqual(info["tip_islands"], 2)
            revised = json.loads(json.dumps(spec))
            revised["guides_mm"][1][1][1] = 1.3
            v = s.execute(dict(op="hair_rebuild",base=0,sources=[revised]))["rev"]
            changed = s.project.scene(v)["fan"]
            self.assertGreater(changed.v[:,1].max(),base.v[:,1].max()+.5)
            shaded = dict(revised, finish=dict(seed=32))
            nxt = s.execute(dict(op="hair_rebuild",base=v,sources=[shaded]))["rev"]
            expected = s.project.scene(nxt)["fan"]
            self.assertNotEqual(changed.texture.tobytes(),expected.texture.tobytes())
            s.project.cache.clear()
            self.assertEqual(s.project.scene(nxt)["fan"].texture.tobytes(),expected.texture.tobytes())
            self.assertEqual(s.project.head,0)

    def test_sweep_roll_and_directional_support(self):
        plane = dict(kind="mesh",id="face",vertices=[[-8,0,-9],[8,0,-9],[8,0,9],[-8,0,9]],
                     triangles=[[0,1,2],[0,2,3]])
        sweep = dict(kind="hair_sweep",id="arc",path_mm=[[0,0,8],[1,0,0],[0,0,-8]],across=[1,0,0],
                     width_mm=[1.2,3,1],depth_mm=.7,tilt_deg=[0,32,58],
                     support=dict(part="face",direction=[0,-1,0],gap_mm=.5))
        with Session() as s:
            s.execute(dict(op="create",sources=[plane,sweep]))
            p = s.project.scene(0)["arc"]
            self.assertTrue(inspect(p)["closed_single"])
            self.assertLessEqual(p.v[:,1].max(),-.49999)
            self.assertGreater(p.origin["support"]["peak_mm"],1.)
            tight = dict(sweep,support=dict(sweep["support"],limit_mm=.1))
            result = s.call(dict(op="hair_rebuild",base=0,sources=[tight]))
            self.assertEqual(result["error"]["code"],"surface")

    def test_shared_rows_and_true_edges(self):
        recipe=Path(__file__).parent/"examples/hair/nyxie-web.json"
        with Session() as s:
            create,check=json.loads(recipe.read_text("utf8"))
            s.execute(create)
            p=s.project.scene(0)["C04"]
            got=s.execute(check)["parts"][0]
            self.assertEqual((got["islands"],got["shaft_islands"],got["tip_islands"]),(1,1,6))
            self.assertTrue(got["closed_single"])
            self.assertEqual(got["self_intersections"],0)
            self.assertEqual(len(wire(p)[1]),len(p.v)+p.origin["polygons"]-2)
            doubled=Part("two",np.vstack([p.v,p.v]),np.vstack([p.f,p.f+len(p.v)]))
            self.assertEqual(inspect(doubled)["islands"],2)

    def test_unknown_mask_and_nonparallel_views(self):
        shape=source()
        base=web(shape)
        views=[dict(view=view,image=view,width_mm=32,center_mm=[0,0,0]) for view in ("front","side")]
        spec=dict(shape,volume=dict(views=views,step_mm=.25))
        mask=np.full((128,128),128,np.uint8)
        def read(key):
            return Image.fromarray(mask if key=="side" else np.full_like(mask,255))
        with patch("PIL.Image.open",side_effect=read):
            np.testing.assert_array_equal(web(spec).v,base.v)
            mask[:,69:]=0
            p=web(spec)
            self.assertGreater(p.origin["volume"]["clipped"],0)
            self.assertLess(p.v[:,1].max(),base.v[:,1].max())
            np.testing.assert_array_equal(p.f,base.f)
            self.assertTrue(inspect(p)["closed_single"])
            views[1]["view"]="back"
            with self.assertRaisesRegex(ValueError,"非平行"):
                web(spec)

    def test_compare_tracks_start_not_parent(self):
        with Session() as s:
            s.execute(dict(op="create",sources=[source()]))
            def rebuild(base,g,start=False):
                return s.execute(dict(op="hair_rebuild",base=base,sources=[source(g)],start=start))
            first=rebuild(0,.11)
            start=rebuild(first["rev"],.12,True)
            last=rebuild(start["rev"],.19)
            self.assertEqual((first["baseline"],start["baseline"],last["baseline"]),(0,1,1))
            self.assertEqual(s.project.head,0)
            self.assertEqual(anchor(s.project,last["rev"]),1)
            with patch("form3d.hair.workbench.page") as page:
                q=dict(op="hair_compare",rev=last["rev"],out="unused.html")
                self.assertEqual(s.execute(q)["baseline"],1)
                self.assertEqual(page.call_args.args[2]["view"],"back")
                s.execute(dict(q,view="top"))
                self.assertEqual(page.call_args.args[2]["views"]["top"]["elevation_deg"],90)
                self.assertEqual(page.call_args.args[2]["views"]["high"]["elevation_deg"],55)
                self.assertEqual(s.execute(dict(q,baseline=0))["baseline"],0)
                self.assertFalse(s.call(dict(q,rev=0))["ok"])
            self.assertFalse(s.call(dict(op="hair_rebuild",base=0,sources=[dict(source(),id="typo")]))["ok"])

    def test_mount_only_moves_accessory_and_respects_limits(self):
        plane=dict(kind="mesh",id="hair",vertices=[[-4,-4,0],[4,-4,0],[4,4,0],[-4,4,0]],
                   triangles=[[0,1,2],[0,2,3]])
        clip=dict(kind="mesh",id="clip",vertices=[[-1,-1,1],[1,-1,1],[0,1,1],[0,0,3]],
                  triangles=[[0,1,2],[0,2,3],[1,3,2],[0,3,1]])
        with Session() as s:
            s.execute(dict(op="create",sources=[plane,clip]))
            q=dict(op="hair_mount",base=0,accessory="clip",hair="hair",vertices=[0,1,2],
                   limit_mm=2,max_error_mm=.01,gap_mm=.15)
            self.assertEqual(s.call(dict(q,limit_mm=.2))["error"]["code"],"limit")
            result=s.execute(q)
            self.assertEqual(result["parts"],["clip"])
            old,new=s.project.scene(0),s.project.scene(result["rev"])
            self.assertIs(old["hair"],new["hair"])
            np.testing.assert_allclose(new["clip"].v,old["clip"].v-[0,0,.85],atol=1e-8)
            self.assertEqual(s.project.head,0)
