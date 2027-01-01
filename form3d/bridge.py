"""Transfer selected geometry only. All Blender work happens in a fresh background process."""
import json
from io import BytesIO
from pathlib import Path

import numpy as np

from .blender_process import HERE as HERE
from .blender_process import blender
from .blender_process import blender_path as blender_path
from .validation import fields, positive, require


def capture(q):
    spec = {k: q[k] for k in ("parts", "frame", "frames", "anchor", "uv") if k in q}
    require(type(spec.get("uv",False)) is bool,"uv 需要布尔值")
    require(Path(q["out"]).suffix.lower() == ".npz", "快照输出应为 .npz")
    require(isinstance(spec.get("parts"), dict) and spec["parts"], "需要对象与部件名")
    for part in spec["parts"].values():
        fields(part, "object material color locked edges flow")
        require(type(part.get("edges",False)) is bool, "edges 需要布尔值")
        require("flow" not in part or isinstance(part["flow"],str) and part["flow"], "flow 需要发流属性名")
        require(isinstance(part.get("object"),str) and part["object"],"请指定 Blender 对象名")
        require(part.get("material") is None or type(part["material"]) is int and part["material"]>=0,
                "材质槽应为非负整数")
    if "frame" in spec:
        require(type(spec["frame"]) is int, "frame 需要整数")
    if "frames" in spec:
        frames = spec["frames"]
        require(isinstance(frames,list) and frames and all(type(f) is int for f in frames),
                "frames 需要采样帧号数组")
        spec.setdefault("frame", min(frames))
        spec["frames"] = sorted(set(frames + [spec["frame"]]))
        require(len(spec["frames"])>1, "多姿势采样需要至少两个不同帧")
    return blender(q, q["source"], "blender_snapshot.py", json.dumps(spec).encode())


def writeback(db, q):
    rev, mode = q["rev"], q.get("mode", "key")
    require(mode in ("key", "mesh"), "mode 需要 key 或 mesh")
    tolerance = positive(q.get("tolerance_mm", .002), "tolerance_mm")
    require(tolerance <= .1, "重开误差容限过大")
    source, scene = db.scene(0), db.scene(rev)
    require(set(source)==set(scene),"回写只支持已有部件的几何改动，增删部件请用完整场景导出","mapping")
    meta = dict(mode=mode, key=q.get("key", f"Form3D.{rev}"), parts=[], tolerance_mm=tolerance)
    if "follow" in q:
        from .follow import write
        require(mode=="key", "随动修正需要独立的形态键")
        return write(db, q, meta)
    arrays = {}
    for name, part in scene.items():
        base = source[name]
        require(base.v.shape==part.v.shape and np.array_equal(base.f,part.f)
                and np.array_equal(base.source_ids,part.source_ids),"回写需要保留源拓扑和顶点对应","mapping",part=name)
        if np.array_equal(base.v, part.v):
            continue
        spec = base.origin or {}
        require(spec.get("file") and spec.get("binding") in ("static", "linear"),
                "该快照不可回写，请查看 inspect 中的原因或重新采样", "mapping", part=name)
        require(not base.locked, "不能回写锁定部件", "locked")
        for field in ("file", "frame", "anchor"):
            require(meta.setdefault(field, spec[field]) == spec[field], "不能混合不同来源或姿势","mapping")
        for other in source.values():
            if (other is not base and (other.origin or {}).get("file") == spec["file"] and
                    other.origin.get("object") == spec["object"]):
                require(not np.intersect1d(other.source_ids, base.source_ids).size,
                        "另一个快照部件共享源顶点", "mapping", part=other.name)
        i = len(meta["parts"])
        meta["parts"].append({k: spec[k] for k in ("object", "binding", "material")})
        # A base can be placed in project coordinates. Write only the edit,
        # expressed in the original master's frame and millimetres.
        offset, scale = spec.get("offset_mm", 0), spec.get("scale", 1.)
        arrays.update({f"ids{i}": base.source_ids, f"f{i}": base.f,
                       f"base{i}": (base.v-offset)/scale, f"new{i}": (part.v-offset)/scale})
    require(meta["parts"], "相对导入版没有几何变化", "unchanged")
    data = BytesIO()
    np.savez_compressed(data, meta=json.dumps(meta), **arrays)
    result = blender(q, meta["file"]["path"], "blender_bind.py", data.getvalue())
    return dict(rev=rev, geometry_only=True, master=meta["file"]["path"], **result)
