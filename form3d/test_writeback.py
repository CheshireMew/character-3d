"""Integration check. Pass a new task directory to python -m form3d.test_writeback."""
import json
from pathlib import Path
import subprocess
import sys

from .session import Session


def check_writeback(folder):
    root = Path(__file__).resolve().parents[1]
    blender = json.loads((root/"local.json").read_text(encoding="utf-8-sig"))["blender"]
    source = folder/"rig.blend"
    snapshot = folder/"rig.npz"
    subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
                    "--python", str(Path(__file__).with_name("blender_fixture.py")), "--", str(source)], check=True)
    with Session() as session:
        def run(**kw):
            return session.execute(kw)
        capture = run(op="capture", source=str(source), out=str(snapshot), frame=12,
                      parts={k: dict(object=k) for k in ("Cuff", "Trim", "Unsupported")})
        assert [part["binding"] for part in capture["mapping"]] == ["linear", "static", "readonly"]
        run(op="create", sources=[dict(kind="snapshot", path=str(snapshot))])
        def move(part):
            return dict(part=part, op="brush", vertex=2, radius_mm=55, delta_mm=[.1, .8, 1], limit_mm=2)
        bad = run(op="propose", base=0, edits=[move("Unsupported")])
        rejected = session.call(dict(op="writeback", rev=bad["rev"], out=str(folder/"rejected.blend")))
        assert rejected["error"]["code"] == "mapping" and not (folder/"rejected.blend").exists()
        changes = run(op="propose", base=0, edits=[move("Trim"), move("Cuff")])
        result = run(op="writeback", rev=changes["rev"], out=str(folder/"edited.blend"))
        assert result["verified"] and len(result["objects"]) == 2
        print(json.dumps(result, ensure_ascii=False))
    sequence=folder/"poses.npz"
    database=folder/"poses.f3d"
    rules=[dict(part="Trim",against="Support",gap_mm=96,limit_mm=5),
           dict(part="Cuff",against="Support",method="attach",max_bind_mm=200,limit_mm=10)]
    with Session(database) as s:
        sample=s.execute(dict(op="capture",source=str(source),out=str(sequence),frame=1,frames=[12,6,1,6],uv=True,
                         parts={n:dict(object=n,locked=n=="Support") for n in ("Trim","Cuff","Support")}))
        assert sample["frames"]==[1,6,12]
        s.execute(dict(op="create",sources=[dict(kind="snapshot",path=str(sequence))]))
        assert s.call(dict(op="pose_scan",follow=rules))["error"]["code"]=="static_review"
        task=s.execute(dict(op="review_open",title="Fixture only",parts=list(s.project.scene(0))))["task"]
        s.execute(dict(op="static_review",task=task,authors=["test-author"],mode="studio",
                       views=["front","side","back"],camera=dict(size=[160,160]),out=str(folder/"fixture.png")))
        s.execute(dict(op="review_verdict",task=task,round=1,rev=0,reviewer="test-reviewer",
                       verdict="accept",note="Synthetic fixture for the writeback test only"))
    with Session(database) as s:
        scan=s.execute(dict(op="pose_scan",follow=rules))
        p=s.project.scene(0)["Cuff"]
        assert p.corners.shape==(len(p.f),3,2) and p.art.shape==(len(p.v),6)
        assert scan["within_limit"] and all(r["worst"]==6 for r in scan["rules"])
        assert abs(scan["rules"][0]["peak_mm"]-2.5)<1e-4
        assert scan["rules"][0]["frames"][1]["after"]["min_mm"]>=95.99999
        target=folder/"follow.blend"
        request=dict(op="writeback",rev=0,follow=rules,out=str(target))
        bad=s.call(dict(request,follow=[dict(rules[0],limit_mm=.2)]))
        assert bad["error"]["code"]=="limit" and not target.exists()
        result=s.execute(request)
        assert result["verified"] and len(result["frames"])==3
        assert max(r["disabled_error_mm"] for r in result["frames"])<.002
        assert not s.call(request)["ok"]
        print(json.dumps(result["frames"]))


if __name__ == "__main__":
    check_writeback(Path(sys.argv[1]).resolve())
