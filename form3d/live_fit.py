"""Compile action-independent Blender surface rules from a Form3D request."""
import json
import math
from pathlib import Path

from .blender_process import blender
from .geometry import basis
from .validation import fields, positive, require


def rules(entries):
    require(isinstance(entries, list) and entries, "follow 需要非空规则列表")
    result = {}
    options = {"clearance": "view gap_mm search_mm smooth radius_mm anchor rigid patch_mm",
               "normal": "gap_mm search_mm smooth cushion_mm", "attach": "max_bind_mm vertices"}
    for item in entries:
        require(isinstance(item, dict), "每条贴合规则应为对象")
        mode = item.get("method", "clearance")
        require(isinstance(mode, str) and mode in options, "method 需要 clearance、normal 或 attach")
        fields(item, "part against method material limit_mm strength group " + options[mode])
        r = dict(item, method=mode)
        for k in ("part", "against", "group"):
            if k != "group" or k in r:
                require(isinstance(r.get(k), str) and r[k].strip(), f"{k} 名称不能为空")
        name = r["part"]
        require(name not in result, "同一部件只能有一条实时规则", part=name)
        if "material" in r:
            require(type(r["material"]) is int and r["material"] >= 0, "material 应为非负材质槽索引")
        limit = positive(r.get("limit_mm"), "limit_mm")
        r["strength"] = positive(r.get("strength", 1.), "strength")
        require(r["strength"] <= 1., "strength 应在 (0, 1] 内")
        if mode == "attach":
            positive(r.get("max_bind_mm"), "max_bind_mm")
            if "vertices" in r:
                ids = r["vertices"]
                require(isinstance(ids, list) and ids and all(type(i) is int and i >= 0 for i in ids)
                        and len(set(ids)) == len(ids), "vertices 需要不重复的非负顶点编号")
        else:
            gap = r.get("gap_mm")
            require(type(gap) in (float, int) and math.isfinite(gap) and gap >= 0, "gap_mm 需要非负有限数值")
            r["search_mm"] = positive(r.get("search_mm", limit+gap), "search_mm")
            require(r["search_mm"] >= gap, "search_mm 不能小于所需间距")
            r.setdefault("smooth", 0)
            require(type(r["smooth"]) is int and 0 <= r["smooth"] <= 100, "smooth 应为 0 至 100 的整数")
            if "cushion_mm" in r:
                width = positive(r["cushion_mm"], "cushion_mm")
                require(width+gap <= r["search_mm"], "缓冲区超过搜索范围")
            if mode == "clearance":
                require(type(r.get("rigid", False)) is bool, "rigid 应为布尔值")
                if "patch_mm" in r:
                    positive(r["patch_mm"], "patch_mm")
                    require(not r.get("rigid"), "局部平移和整体平移只能选一种")
                require(not (r.get("rigid") or "patch_mm" in r) or not (r["smooth"] or "group" in r),
                        "整体或局部平移不能同时指定 smooth 或 group")
                frame = basis(r.get("view", "front"))
                r["axis"] = frame[2].tolist()
                if "radius_mm" in r:
                    positive(r["radius_mm"], "radius_mm")
                    r["right"] = frame[0].tolist()
                if "anchor" in r:
                    require(isinstance(r["anchor"], str) and r["anchor"].strip(), "anchor 需要物体名称")
        result[name] = r
    # Bind supports before their dependants, independent of input order.
    ordered = []
    while result:
        ready = [n for n, r in result.items() if r["against"] not in result]
        require(ready, "实时贴合不能循环引用", parts=list(result))
        ordered.extend(result.pop(n) for n in ready)
    return ordered


def install(q):
    if Path(q["source"]).suffix.lower() in (".glb", ".vrm"):
        from .playback_fit import install as playback_install
        return playback_install(q)
    require(not ({"checks", "modules", "protect", "fit_checks", "contacts", "contact_map"} & q.keys()),
            "checks、modules、protect、fit_checks 和衣层碰撞配置用于 GLB 和 VRM 播放端")
    follow = rules(q.get("follow"))
    if "out" in q:
        require(Path(q["out"]).suffix.lower() == ".blend", "实时贴合另存为新的 .blend")
    return blender(q, q["source"], "blender_live.py", json.dumps(follow).encode(), memory="out" not in q)
