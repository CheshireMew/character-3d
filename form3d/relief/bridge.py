"""Keep evaluated point displacements separate from edit-mode mesh and rig deltas."""
from pathlib import Path
import numpy as np

from ..blender_process import blender
from ..validation import require
from ..serialization import store, encode
from ..topology import same_topology
from ..surface_layers import consistent, sources, layers


def import_glb(q):
    require(Path(q["out"]).suffix.lower()==".blend","请提供新的 .blend 输出路径")
    source = str(Path(q["source"]).resolve())
    return blender(q,source,"blender_relief.py",store(meta=encode(dict(glb=source))),import_glb=True)


def export(db,q):
    require(Path(q["out"]).suffix.lower()==".blend","请提供新的 .blend 输出路径")
    rev = q.get("rev",db.head)
    scene,original = db.scene(rev),db.scene(0)
    require(scene.keys()==original.keys(),"仅支持原场景内的曲面调整","mapping")
    arrays,meta,seen = {},dict(objects=[]),set()
    for name,part in scene.items():
        stack = (part.origin or {}).get("_surface_stack")
        if not stack:
            continue
        root = db.scene(stack["base"])
        consistent(root,scene,name,stack)
        grouped = {}
        for n,mapping in sources(root,name,stack):
            rows = grouped.setdefault(n,{})
            for row,ids,d in layers(stack,mapping):
                rows.setdefault(row["id"],(row,[]))[1].append((ids,d))
        for n,rows in grouped.items():
            p = original[n]
            spec = p.origin or {}
            require(spec.get("file") and p.source_ids is not None and not p.locked and not scene[n].locked,
                    "只能将可编辑的 Blender 快照分层写回","mapping",part=n)
            require(same_topology(p,root[n]) and np.array_equal(p.v,root[n].v)
                    and np.array_equal(p.source_ids,scene[n].source_ids),"原始顶点或拓扑已改变","mapping",part=n)
            for k in ("file","frame","anchor"):
                require(meta.setdefault(k,spec[k])==spec[k],"不能混合多个来源或姿势","mapping")
            require(not any(obj["object"]==spec["object"] for obj in meta["objects"]),
                    "同一物体请整体捕获，用选区分别雕刻","mapping")
            seen.add(n)
            for other in original.values():
                o = other.origin or {}
                if other is not p and o.get("file")==spec["file"] and o.get("object")==spec["object"]:
                    require(not np.intersect1d(p.source_ids,other.source_ids).size,"快照共享顶点","mapping")
            i = len(meta["objects"])
            item = dict(object=spec["object"],material=spec["material"],layers=[])
            meta["objects"].append(item)
            scale,off = spec.get("scale",1.),spec.get("offset_mm",0)
            arrays.update({f"ids{i}":p.source_ids,f"f{i}":p.f,f"base{i}":(p.v-off)/scale,
                           f"final{i}":(scene[n].v-off)/scale})
            for j,(row,pieces) in enumerate(rows.values()):
                item["layers"].append({k:row[k] for k in ("id","enabled","strength")})
                d = np.zeros_like(p.v)
                for ids,v in pieces:
                    d[ids] = v/scale
                arrays[f"d{i}_{j}"] = d
    require(seen,"没有可回写的曲面图层")
    for n,p in scene.items():
        if n not in seen:
            require(same_topology(p,original[n]) and np.array_equal(p.v,original[n].v),
                    "场景包含图层外的几何变化，不能直接回写","mapping",part=n)
    result = blender(q,meta["file"]["path"],"blender_relief.py",store(meta=encode(meta),**arrays))
    return dict(rev=rev,geometry_only=True,frame=meta["frame"],**result)
