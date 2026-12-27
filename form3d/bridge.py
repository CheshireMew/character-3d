"""Transfer selected geometry only. All Blender work happens in a fresh background process."""
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess

import numpy as np

from .geometry import positive, require

HERE = Path(__file__).resolve().parent


def blender(q, source, script, payload):
    config = HERE.parent / "local.json"
    local = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
    exe = q.get("blender") or local.get("blender") or shutil.which("blender")
    require(exe and Path(exe).is_file(), "请在 local.json 或 blender 字段指定 Blender")
    source, out = Path(source).resolve(), Path(q["out"]).resolve()
    require(source.suffix.lower() == ".blend" and source.is_file(), "请指定已保存的 .blend")
    require(out.parent.is_dir() and not out.exists(), "请指定已有目录中的新文件名", "exists")
    tmp = HERE.parent / "artifacts" / ".temp"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    if tmp.is_dir():
        env.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    proc = subprocess.run([str(exe), "-b", "--factory-startup", "--disable-autoexec", str(source),
                           "--python-exit-code", "1", "--python", str(HERE/script), "--", str(out)],
                          input=payload, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env=env, timeout=300)
    text = proc.stdout.decode("utf-8", "replace")
    replies = [line[7:] for line in text.splitlines() if line.startswith("FORM3D ")]
    require(not proc.returncode and replies and out.is_file(), text[-1500:], "blender", output=str(out))
    return json.loads(replies[-1])


def capture(q):
    spec = {k: q[k] for k in ("parts", "frame", "anchor") if k in q}
    require(Path(q["out"]).suffix.lower() == ".npz", "快照输出应为 .npz")
    require(isinstance(spec.get("parts"), dict) and spec["parts"], "需要对象与部件名")
    return blender(q, q["source"], "blender_snapshot.py", json.dumps(spec).encode())


def writeback(db, q):
    rev, mode = q["rev"], q.get("mode", "key")
    require(mode in ("key", "mesh"), "mode 需要 key 或 mesh")
    tolerance = positive(q.get("tolerance_mm", .002), "tolerance_mm")
    require(tolerance <= .1, "重开误差容限过大")
    source, scene = db.scene(0), db.scene(rev)
    meta = dict(mode=mode, key=q.get("key", f"Form3D.{rev}"), parts=[], tolerance_mm=tolerance)
    arrays = {}
    for name, part in scene.items():
        base = source[name]
        if np.array_equal(base.v, part.v):
            continue
        spec = base.origin
        require(spec.get("file") and spec.get("binding") in ("static", "linear"),
                "该快照不可回写，请查看 inspect 中的原因或重新采样", "mapping", part=name)
        require(not base.locked, "不能回写锁定部件", "locked")
        for field in ("file", "frame", "anchor"):
            require(meta.setdefault(field, spec[field]) == spec[field], "不能混合不同来源或姿势")
        for other in source.values():
            if (other is not base and other.origin.get("file") == spec["file"] and
                    other.origin.get("object") == spec["object"]):
                require(not np.intersect1d(other.source_ids, base.source_ids).size,
                        "另一个快照部件共享源顶点", "mapping", part=other.name)
        i = len(meta["parts"])
        meta["parts"].append({k: spec[k] for k in ("object", "binding", "material")})
        arrays.update({f"ids{i}": base.source_ids, f"f{i}": base.f,
                       f"base{i}": base.v, f"new{i}": part.v})
    require(meta["parts"], "相对导入版没有几何变化", "unchanged")
    data = BytesIO()
    np.savez_compressed(data, meta=json.dumps(meta), **arrays)
    result = blender(q, meta["file"]["path"], "blender_bind.py", data.getvalue())
    return dict(rev=rev, geometry_only=True, **result)
