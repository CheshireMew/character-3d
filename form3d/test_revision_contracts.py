"""Checks that span CLI, project history, review evidence and Studio publication."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from unittest.mock import patch

from . import designer_mcp as mcp, designer_review, review, workflow
from .__main__ import run
from .geometry import Problem
from .session import Session
from .studio import catalog, clearance, registry
from .studio.publication import PerformanceFiles
from .test_engine import sheet


BODY = dict(kind="loft", id="body", sections=[[0,0,0,6,6],[20,0,0,5,5]])
CREATE = dict(op="create", sources=[BODY])
MOTION = dict(sources=[dict(BODY, bind="hip")], rig=[dict(name="hip", head_mm=[0,0,0])],
              design=dict(poses=dict(rest={}, step=dict(translate=dict(hip=[0,1,0]))),
                          motions=dict(walk=dict(keys=[[0,"rest"],[.25,"step"],[.5,"rest"]]))))


def advance(db):
    rev = db.head
    part = db.scene(rev)["body"]
    return db.save(rev, {"body":replace(part, v=part.v + [0.,.1,0.])},
                   dict(op="test_move"), activate=True)["rev"]


def verdict(s, number, round_, result="accept"):
    return s.execute(dict(op="review_verdict", task=number, rev=s.project.head, round=round_,
                          reviewer="B", verdict=result, note="Test verdict"))


def rpc(s, name, **args):
    return mcp.rpc(s, dict(jsonrpc="2.0", id=1, method="tools/call",
                          params=dict(name="form3d_"+name, arguments=args)))["result"]["structuredContent"]


class Contracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.s = Session(str(self.folder/"project.f3d"))
        self.addCleanup(self.s.__exit__, None, None, None)
        self.db = self.s.project

    def test_cli_and_session(self):
        def cli(args, data=None):
            return subprocess.run([sys.executable,"-B","-X","utf8","-m","form3d",*args],
                                  input=data, capture_output=True, text=True, encoding="utf8", timeout=60)
        query = dict(op="history")
        lines = [query,CREATE,CREATE,query]
        session = cli(["--serve"],"".join(json.dumps(x)+"\n" for x in lines))
        before,created,duplicate,after = map(json.loads,session.stdout.splitlines())
        self.assertEqual(before["error"]["code"],"not_found")
        self.assertEqual(created["head"],0)
        self.assertEqual(duplicate["error"]["code"],"exists")
        self.assertEqual(after["head"],0)
        request = self.folder/"request.json"
        request.write_bytes(b"\xff\xfe")
        bad = cli(["--file",str(request)])
        self.assertEqual(bad.returncode,2)
        self.assertEqual(json.loads(bad.stdout)["error"]["code"],"input")
        self.assertNotIn("Traceback",bad.stderr)
        for codec in ("utf-8","utf-8-sig"):
            request.write_text(json.dumps(CREATE),encoding=codec)
            response = cli(["--file",str(request)])
            self.assertEqual(response.returncode,0,response.stderr)
            self.assertEqual(json.loads(response.stdout)["head"],0)
        create = dict(op="create",sources=[sheet("a",0,0),sheet("b",0,.1)],
                      design=dict(contacts=dict(touch=dict(a="a",b="b",mode="clear",gap_mm=.2))))
        batch = cli([],json.dumps([create,dict(op="character_review",uv=False),query]))
        self.assertEqual(batch.returncode,1,batch.stderr)
        r = json.loads(batch.stdout)
        self.assertEqual((r["state"],r["remaining"],len(r["steps"])),("fail",1,2))
        with patch("form3d.studio.avatar_check.inspect",return_value=dict(passed=False,report={})), \
             redirect_stdout(io.StringIO()) as stdout:
            self.assertFalse(run(self.s,json.dumps([dict(op="vrm_check",path="test.vrm"),CREATE])))
        result = json.loads(stdout.getvalue())
        self.assertTrue(result["ok"],result)
        self.assertEqual((result["state"],result["remaining"]),("fail",1))
        self.assertIsNone(self.db.db)

    def test_review_must_show_candidate(self):
        self.s.execute(CREATE)
        advance(self.db)
        for i, column in enumerate(("base","lines","candidate"), 1):
            self.s.execute(dict(op="review_open", parts=["body"], title=column))
            self.s.execute(dict(op="static_review", base=0, rev=1, task=i, authors=["A"],
                                views=["front","side","back"], mode="material", camera=dict(size=[96,96]),
                                columns=[column], out=str(self.folder/(column+".png"))))
            verdict(self.s, i, 1)
            self.assertEqual(designer_review.status(self.db)["ready"], column == "candidate")

    def test_legacy_review_after_switching_renderers(self):
        self.s.execute(CREATE)
        rev = advance(self.db)
        self.s.execute(dict(op="review_open",parts=["body"],title="角色整体静态复审"))
        self.s.execute(dict(op="static_review",task=1,base=0,rev=rev,authors=["A"],
                            mode="material",columns=["base","candidate"],views=["front",45,"side","back"],
                            camera=dict(size=[90,100],width_mm=32,center_mm=[0,0,10]),
                            out=str(self.folder/"first.png")))
        verdict(self.s,1,1,"revise")
        with Session() as other:
            other.execute(CREATE)
            other.execute(dict(op="render",mode="material",camera=dict(size=[80,80]),
                               out=str(self.folder/"other.png")))
        again = advance(self.db)
        workflow.preview(self.s,dict(authors=["A"]),again,rev,True)
        a,b = review.queue(self.db)["tasks"][0]["rounds"]
        for key in ("cameras","base","columns","mode"):
            self.assertEqual(a[key],b[key])
        self.assertEqual(b["rev"],again)

    def test_replace_invalid_evidence_at_same_revision(self):
        self.s.execute(CREATE)
        submit = lambda: designer_review.submit(self.db, dict(if_rev=0, authors=["A"]))["tasks"][0]
        one = submit()
        Path(one["path"]).rename(self.folder/"old.png")
        two = submit()
        self.assertEqual(two["round"], 2)
        with self.assertRaisesRegex(Problem, "轮次"):
            verdict(self.s, 1, 1)
        verdict(self.s, 1, 2)
        clearance.require_project(self.db, 0)
        self.assertEqual(submit()["round"], 2)
        with Path(two["path"]).open("ab") as image:
            image.write(b"changed")
        self.assertFalse(designer_review.status(self.db)["ready"])
        three = submit()
        self.assertEqual((three["round"],three["state"]), (3,"pending"))
        rows = review.queue(self.db)["tasks"][0]["rounds"]
        self.assertEqual([row.get("superseded_by_round") for row in rows], [2,3,None])
        self.assertEqual(rows[1]["verdict"], "accept")
        with self.assertRaises(Problem):
            clearance.require_project(self.db, 0)
        verdict(self.s, 1, 3)
        clearance.require_project(self.db, 0)

    def test_build_rounds_and_diagnostic(self):
        spec = dict(authors=["A"], repair=False)
        first = self.s.execute(dict(**MOTION, **spec))
        self.assertEqual(first["state"], "pending", first.get("issues"))
        self.assertEqual(first["preview"]["review"]["round"], 1)
        motion = dict(op="motion_review", clips=["walk"])
        fit = dict(op="fit_review", clips=[dict(name="walk",all_keys=True)],
                   checks=dict(surface=dict(part="body",kind="self")))
        for job in (motion,fit):
            self.assertEqual(self.s.call(job)["error"]["code"], "static_review")
        self.assertTrue(self.s.execute(dict(fit, diagnostic=True))["diagnostic"])
        verdict(self.s, 1, 1, "revise")
        current = advance(self.db)
        again = self.s.execute(dict(if_rev=current, **spec))
        self.assertEqual(again["preview"]["review"]["round"], 2)
        a,b = review.queue(self.db)["tasks"][0]["rounds"]
        self.assertEqual([(c["view"], c["size"]) for c in a["cameras"]],
                         [(c["view"], c["size"]) for c in b["cameras"]])
        self.assertEqual(a["columns"], b["columns"])
        verdict(self.s, 1, 2)
        self.assertFalse(self.s.execute(fit)["diagnostic"])
        self.assertEqual(len(self.s.execute(motion)["clips"][0]["key_times_s"]), 3)

    def test_build_recovery_and_concurrent_writer(self):
        with patch.object(workflow, "preview", side_effect=OSError("no preview")):
            result = self.s.execute(dict(sources=[BODY], delivery=dict(atlas=False,appearance=False)))
        self.assertEqual(result["state"], "fail")
        status = self.s.execute(dict(op="build_status", run=result["run"]))
        self.assertTrue(status["current"])
        resumed = self.s.execute(status["preview"]["resume"])
        self.assertEqual(resumed["preview"]["state"], "measured")
        self.assertEqual(resumed["rev"], result["rev"])
        real = workflow.status
        def concurrent(db):
            response = real(db)
            with Session(db.path) as writer:
                advance(writer.project)
            return response
        with patch.object(workflow, "status", concurrent):
            stale = self.s.call(dict(if_rev=resumed["rev"], preview=False))
        self.assertEqual(stale["error"]["code"], "stale")
        self.assertEqual(self.db.head, resumed["rev"]+1)

    def test_partial_build_reports_committed_revision_and_resume_scope(self):
        self.s.execute(CREATE)
        request = dict(if_rev=0, design=dict(poses=dict(neutral={})), modeling=[dict(kind="invalid")],
                       protect=["body"], repair=False, delivery=dict(atlas=False, appearance=False))
        error = self.s.call(request)["error"]
        self.assertEqual((error["stage"], error["rev"], error["head"]), ("modeling", 1, 1))
        self.assertTrue(error["partial"])
        self.db.close()
        status = self.s.execute(dict(op="build_status", run=error["run"]))
        self.assertEqual(status["state"], "fail")
        self.assertEqual(status["commits"], [dict(stage="design", rev=1)])
        self.assertTrue(status["current"])
        self.assertIn("neutral", self.db.design(1)["poses"])
        with patch.object(workflow, "preview", side_effect=OSError("preview failed")):
            result = self.s.execute(status["resume"])
        resume = result["preview"]["resume"]
        self.assertEqual(resume["protect"], ["body"])
        self.assertFalse(resume["repair"])
        self.assertNotIn("design", resume)
        self.assertNotIn("modeling", resume)
        with patch.object(workflow.auto_repair, "repair") as repair:
            completed = self.s.execute(resume)
        repair.assert_not_called()
        self.assertEqual(completed["rev"], 1)
        self.assertEqual(completed["preview"]["state"], "measured")

    def test_axes_structure_copy_and_normals_preview(self):
        from .designer_web import Workspace
        from .delivery import decode
        work = Workspace(template="native", home=self.folder)
        self.addCleanup(work.close)
        model = work.handle("/api/model")
        start = dict(session=model["session"], if_rev=0)
        work.handle("/api/edit_hair_axes", dict(start, if_axes_rev=0, axes=[
            dict(id="main", points=[[1,1,84],[3,1,55],[4,1,16]])]))
        self.assertEqual(work.handle("/api/head")["axes_rev"], 1)
        self.assertEqual(work.handle("/api/model")["rev"], 0)
        with self.assertRaises(Problem):
            work.handle("/api/new", dict(start, template="native", if_axes_rev=0))
        draft = dict(steps=[dict(kind="shade", part="top", zones=[dict(normal=[1,0,0])])], label="法线")
        result = work.handle("/api/structure", dict(start, action="preview", **draft))
        self.assertIn("top", result["packet"]["normals"])
        blob = work.handle("/api/export", dict(start, structure=draft))
        self.assertIsNone(decode(blob).d["scenes"][0]["extras"]["form3d"]["revision"])
        self.assertEqual(work.db.head, 0)
        copy = work.handle("/api/save", dict(start, name="copy", if_axes_rev=1, structure=draft))
        self.assertEqual((copy["rev"], copy["axes_rev"]), (1, 1))
        self.assertNotEqual(copy["session"], start["session"])
        actual = next(row for row in copy["parts"] if row["name"] == "top")
        self.assertEqual(copy["normals"].get("top", actual["normals"]), result["packet"]["normals"]["top"])
        self.assertEqual(work.db.version(1)[1]["label"], draft["label"])

    def test_material_references_are_portable_and_preview_is_read_only(self):
        import base64
        from PIL import Image
        from .designer_web import Workspace
        from .designer_api import state
        work = Workspace(template="native", home=self.folder)
        self.addCleanup(work.close)
        model = work.handle("/api/model")
        sql = work.db.connect()
        initial = sql.total_changes
        args = dict(session=model["session"], if_rev=0)
        png = io.BytesIO()
        Image.new("RGB", (2, 2), "red").save(png, "PNG")
        image = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
        ref = work.handle("/api/image", dict(args, image=image))["ref"]
        layer = dict(id="a", image=ref)
        args["material_patch"] = dict(top=dict(resolution=512, layers=[layer]))
        work.handle("/api/preview", args)
        self.assertEqual(initial, sql.total_changes)
        work.handle("/api/apply", args)
        args.update(if_rev=1, material_patch=dict(top=dict(resolution=512, layers=[0, dict(layer,id="b",opacity=.4)])))
        work.handle("/api/apply", args)
        self.assertEqual(sql.execute("SELECT count(*) FROM designer_images").fetchone()[0], 1)
        self.assertNotIn(image, work.db.version(2)[1]["designer"]["recipe"]["materials"]["parts"]["top"]["layers"][0]["image"])
        self.assertEqual(state(work.db)["recipe"]["materials"]["parts"]["top"]["layers"][1]["image"], image)
        work.handle("/api/look_save", dict(session=model["session"], if_rev=2, name="portable"))
        self.assertIn(image, work.library.path("portable").read_text(encoding="utf8"))
        copy = work.handle("/api/save", dict(session=model["session"], if_rev=2, name="portable"))
        work.db.pending_images.clear()
        self.assertEqual(work.handle("/api/image", dict(session=copy["session"], if_rev=2, ref=ref))["image"], image)
        self.assertEqual(work.handle("/api/history")["history"][0]["recipe"], copy["recipe"])
        # A pose-only preview should reuse the painted mesh without reading the image again.
        preview = dict(session=copy["session"], if_rev=2, values={"face.width": 8})
        work.handle("/api/preview", preview)
        reads = []
        work.db.connect().set_trace_callback(reads.append)
        work.handle("/api/preview", dict(preview, recipe=dict(motion=dict(poses={"check":{}}))))
        self.assertFalse(any("SELECT image FROM designer_images" in text for text in reads))

    def test_legacy_inline_material_without_image_table(self):
        import base64
        from PIL import Image
        from .designer_web import Workspace
        from .designer_api import state
        from .project import encode
        from .designer_materials import png
        self.s.execute(dict(op="designer_create", template="native"))
        image = "data:image/png;base64," + base64.b64encode(png(Image.new("RGB", (2,2), "blue"))).decode()
        recipe = dict(materials=dict(parts=dict(top=dict(resolution=512, layers=[dict(image=image)]))))
        with patch("form3d.designer_assets.persist", return_value=()):
            self.s.execute(dict(op="designer_edit", if_rev=0, recipe=recipe))
        legacy = encode(self.db.version(1)[1])
        self.assertIn(image, legacy)
        work = Workspace(path=self.db.path, home=self.folder)
        self.addCleanup(work.close)
        model = work.handle("/api/model")
        self.assertNotIn(image, encode(model["recipe"]))
        self.assertEqual(work.db.connect().total_changes, 0)
        work.handle("/api/apply", dict(session=model["session"], if_rev=1, values={"face.width":10}))
        self.assertEqual(encode(self.db.version(1)[1]), legacy)
        self.assertEqual(state(self.db)["recipe"], recipe)
        self.assertNotIn(image, encode(self.db.version(2)[1]))

    def test_designer_release_and_download_readback(self):
        from .designer_web import build_glb
        self.s.execute(dict(op="designer_create", template="native"))
        path = self.folder/"actor.glb"
        export = self.s.execute(dict(op="designer_export", if_rev=0, out=str(path)))
        self.assertEqual(self.db.releases(0)[0]["id"], export["release"])
        self.assertEqual(self.s.execute(dict(op="rig_check", path=str(path)))["verification"]["state"], "verified")
        web = self.folder/"download.glb"
        web.write_bytes(build_glb(self.db, 0, self.db.scene(0)))
        master = self.folder/"source.txt"
        master.write_text("test")
        with patch.object(catalog, "DATA", self.folder):
            result = registry.publish("tester", "download", master, web, project=self.db.path)
        self.assertTrue(result["synchronized"])
        self.assertEqual(result["project"]["release"], self.db.releases(0)[-1]["id"])

    def test_designer_vrm_round_trip(self):
        self.s.execute(dict(op="designer_create", template="full"))
        path = self.folder/"actor.vrm"
        self.s.execute(dict(op="designer_export", if_rev=0, out=str(path),
                            meta=dict(name="test", authors=["tester"])))
        self.db.close()
        result = self.s.execute(dict(op="rig_check", path=str(path)))
        self.assertEqual(result["verification"]["scope"], "vrm")
        self.assertTrue(self.db.releases(0)[0]["current"])

    def test_legacy_designer_download_and_draft(self):
        from . import delivery, rig
        from .designer_web import build_glb
        self.s.execute(CREATE)
        scene, design = self.db.scene(0), self.db.design(0)
        parts, mapping, _ = delivery.prepare(scene, design, {}, None)
        path = self.folder/"legacy.glb"
        path.write_bytes(rig.model(parts, design, source=scene, mapping=mapping, rev=0))
        draft = self.folder/"draft.glb"
        draft.write_bytes(build_glb(self.db, 0, scene, draft=True))
        with patch.object(catalog, "DATA", self.folder):
            pair = dict(character="tester", master=self.db.path, project=self.db.path)
            item = registry.publish(version="old", runtime=path, **pair)
            self.assertTrue(item["synchronized"])
            with self.assertRaisesRegex(ValueError, "草稿"):
                registry.publish(version="draft", runtime=draft, **pair)
        self.assertEqual(len(self.db.releases(0)), 1)

    def test_designer_animation_after_review(self):
        self.s.execute(dict(op="designer_create", template="full"))
        pose = dict(translate={"body_head": [0,0,4]})
        motion = dict(poses={"a": {}, "b": pose}, clips={"nod": dict(keys=[[0,"a"],[1,"b"]])})
        self.s.execute(dict(op="designer_edit", if_rev=0, recipe=dict(motion=motion)))
        review.update(self.db, dict(op="review_open", title="all", parts=list(self.db.scene(1)), assembly=True))
        self.s.execute(dict(op="static_review", task=1, authors=["A"], mode="material",
                            camera=dict(size=[144,152]), views=["front","side","back"],
                            columns=["candidate"], out=str(self.folder/"assembly.png")))
        verdict(self.s, 1, 1)
        out = self.folder/"animation.glb"
        self.s.execute(dict(op="designer_export", if_rev=1, animation=True, out=str(out)))
        result = self.s.execute(dict(op="rig_check", path=str(out)))
        self.assertIn("nod", result["verification"]["animations"])

    def test_conflict_while_committing_build_step(self):
        self.s.execute(CREATE)
        commit = self.db._commit
        def concurrent(*args):
            with Session(self.db.path) as writer:
                advance(writer.project)
            return commit(*args)
        with patch.object(self.db, "_commit", concurrent):
            result = self.s.call(dict(if_rev=0,design=dict(poses=dict(neutral={})),preview=False))
        self.assertEqual(result["error"]["code"],"stale",result)
        self.assertEqual(self.db.head,1)
        self.assertEqual(len(self.db.history()["versions"]),2)

    def test_read_only_mcp_and_explicit_report(self):
        self.s.execute(dict(op="create",sources=[sheet("face",0,0)]))
        view = dict(name="front",only=["face"],camera=dict(view=0,size=[80,80],width_mm=50,center_mm=[0,0,0]),
                    regions=[dict(key="span",measure="coverage",select=["face"],rect=[0,0,80,80])],
                    targets=dict(span=[.97,1]),advice="Check the frame")
        query = dict(config=dict(views=[view]))
        changes = self.db.connect().total_changes
        out = self.folder/"structure.png"
        for field in (dict(enqueue=True),dict(out=str(out))):
            error = rpc(self.s,"model_inspect",operation="structure_audit",query=dict(query,**field))
            self.assertEqual(error["code"],"read_only")
        nested = rpc(self.s,"model_inspect",operation="rig_check",query=dict(appearance=dict(blender_out="test")))
        self.assertEqual(nested["code"], "read_only")
        self.assertNotIn("code",rpc(self.s,"model_inspect",operation="structure_audit",query=query))
        self.assertEqual(self.db.connect().total_changes,changes)
        self.assertFalse(out.exists())
        self.assertEqual(review.queue(self.db)["tasks"],[])
        for t in mcp.TOOLS:
            if "out" in t["inputSchema"]["properties"] or t["name"] == "form3d_model_report":
                self.assertFalse(t["annotations"]["readOnlyHint"],t["name"])
        submitted = rpc(self.s,"model_report",operation="structure_audit",query=dict(query,enqueue=True,out=str(out)))
        self.assertEqual(submitted.get("task_ids"),[1],submitted)
        self.assertTrue(out.is_file())

    def test_delivery_state(self):
        self.s.execute(CREATE)
        file = self.folder/"good.glb"
        bad = self.folder/"bad.glb"
        self.s.execute(dict(op="rig_export",out=str(file)))
        job = dict(op="rig_export",appearance=dict(tolerance=1),out=str(bad))
        with patch("form3d.baking.compare",return_value={"state":"fail"}):
            for result in [self.s.execute(job),self.s.execute(dict(op="rig_check", path=str(file),appearance=True)),
                           rpc(self.s,"model_export",out=str(bad),appearance=job["appearance"])]:
                self.assertEqual(result["state"],"fail")
                self.assertEqual(result["verification"]["state"],"fail")
                self.assertNotIn("out",result)
            with redirect_stdout(io.StringIO()) as stdout:
                self.assertFalse(run(self.s,json.dumps(job)))
            self.assertEqual(json.loads(stdout.getvalue())["state"],"fail")
            build = self.s.execute(dict(if_rev=0,preview=False,out=str(bad),
                                        delivery=dict(atlas=False,appearance=job["appearance"])))
            self.assertEqual((build["state"],build["delivery"]["state"]),("fail","fail"))
        self.assertFalse(bad.exists())
        self.assertEqual(len(self.db.releases(self.db.head)),1)
        with patch("form3d.baking.compare",return_value={"state":"review"}):
            self.assertEqual(self.s.execute(job)["state"],"review")

    def test_pages_and_release_lookup(self):
        spec = dict(sources=[BODY], preview=False, delivery=dict(atlas=False,appearance=False))
        run_ = self.s.execute(dict(spec, out=str(self.folder/"delivery.glb")))
        self.s.execute(dict(op="rig_export",out=str(self.folder/"other.glb")))
        with patch("form3d.project_releases.stamp", wraps=registry.stamp) as stamp:
            self.assertTrue(workflow.status(self.db,run_["run"])["current"])
            self.assertEqual(stamp.call_count,1)
        for i in range(4):
            advance(self.db)
        sql = []
        self.db.connect().set_trace_callback(sql.append)
        page = rpc(self.s,"history",limit=1,offset=2)
        self.assertEqual([r["rev"] for r in page["rows"]], [self.db.head-2])
        self.assertEqual(page["nextOffset"],3)
        self.assertTrue(any("LIMIT 1 OFFSET 2" in row for row in sql))

    def test_publication_conflicts_and_retry(self):
        wav = self.folder/"input.wav"
        wav.write_bytes(b"recording")
        source = self.folder/"source"
        source.mkdir()
        for i in range(4):
            files = PerformanceFiles(self.folder,source,"take"+str(i))
            existing = [*files.targets,files.source][i]
            existing.write_bytes(b"keep")
            with self.assertRaises(ValueError):
                files.publish(wav,"new",{})
            self.assertEqual(existing.read_bytes(),b"keep")
        files = PerformanceFiles(self.folder,source,"final")
        link = os.link
        def interrupt(src,dst):
            if dst.suffix == ".wav":
                raise OSError("interrupted")
            link(src,dst)
        with patch.object(os,"link",interrupt),self.assertRaises(OSError):
            files.publish(wav,"words",{})
        self.assertFalse(any(p.exists() for p in files.targets))
        # Recreate an interruption between the first and second link.
        files.stage.mkdir()
        files.owner.write_text(files.targets[-1].name,encoding="utf8")
        staged = files.stage/files.targets[0].name
        staged.write_bytes(b"partial")
        os.link(staged,files.targets[0])
        files.publish(wav,"words",dict(id="ok"))
        self.assertEqual(files.targets[1].read_bytes(),wav.read_bytes())
        self.assertEqual(json.loads(files.targets[-1].read_bytes()),dict(id="ok"))

    def test_activation_rechecks_after_comparison(self):
        self.s.execute(CREATE)
        file = self.folder/"model.glb"
        self.s.execute(dict(op="rig_export",out=str(file)))
        with patch.object(catalog,"DATA",self.folder):
            for version in ("a","b","c"):
                registry.publish("test",version,self.db.path,file,use=version=="a")
            barrier = Barrier(2,timeout=8)
            def compare(*args,**kw):
                barrier.wait()
                return dict(passed=True)
            def activate(version):
                try:
                    registry.activate("test",version,against="a",materials_only=True)
                    return True
                except ValueError:
                    return False
            with patch("form3d.studio.compare.versions",compare),ThreadPoolExecutor(2) as pool:
                self.assertEqual(sum(pool.map(activate,["b","c"])),1)
            active = registry.active("test")
            self.assertIn(active,("b","c"))
            def changed(*args,**kw):
                with file.open("ab") as fp:
                    fp.write(b"changed")
                return dict(passed=True)
            with patch("form3d.studio.compare.versions",changed),self.assertRaises(ValueError):
                registry.activate("test","a",against=active,materials_only=True)
            self.assertEqual(registry.active("test"),active)
