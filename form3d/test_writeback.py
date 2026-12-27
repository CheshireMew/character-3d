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
                    "--python", str(root/"tests/pilot_fixture.py"), "--", str(source)], check=True)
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


if __name__ == "__main__":
    check_writeback(Path(sys.argv[1]).resolve())
