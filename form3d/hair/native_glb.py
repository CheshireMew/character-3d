"""Strict indexed mesh check for static HairDeck and InkDeck exports."""

import numpy as np

from ..validation import require
from ..glb_accessors import attribute, read_glb
from .native_cards import geometry_result, world


def compare(parts, path, by_name=False):
    glb = read_glb(path)
    doc = glb[0]
    mesh_ids = doc["scenes"][doc.get("scene", 0)]["nodes"]
    nodes = [doc["nodes"][k] for k in mesh_ids]
    require(
        all(
            "mesh" in node
            and not (
                {
                    "children",
                    "matrix",
                    "translation",
                    "rotation",
                    "scale",
                    "skin",
                    "weights",
                }
                & node.keys()
            )
            for node in nodes
        ),
        "只比较未变换的静态根节点，含骨架或变换的 GLB 请用交付回读检查",
    )
    meshes = [doc["meshes"][node["mesh"]] for node in nodes]

    def read(m):
        require(len(m["primitives"]) == 1, "要求每个发片网格为一个图元")
        prim = m["primitives"][0]
        require(
            prim.get("mode", 4) == 4 and "targets" not in prim and "indices" in prim,
            "需要有索引的静态三角网格",
        )
        pos = prim["attributes"]["POSITION"]
        idx = prim["indices"]
        for k in (pos, idx):
            a = doc["accessors"][k]
            require(
                "sparse" not in a
                and doc["bufferViews"][a["bufferView"]]["buffer"] == 0,
                "只支持内嵌非稀疏数据",
            )
        xyz = attribute(glb, pos).astype(float)
        f = attribute(glb, idx).reshape(-1, 3).astype(np.int64)
        require(
            xyz.shape[1] == 3
            and np.isfinite(xyz).all()
            and len(f)
            and f.min() >= 0
            and f.max() < len(xyz),
            "发片 GLB 顶点或面索引无效",
        )
        return world(xyz, "y-up-m", 0.0), f

    combined = [m for m in meshes if m.get("name") == "hair_cards"]
    if combined:
        require(len(combined) == 1, "存在多个同名 hair_cards")
        v, f = read(combined[0])
        require(len(v) == sum(len(p.v) for p in parts), "hair_cards 总顶点数不匹配")
        ends = np.cumsum([len(p.v) for p in parts])
        owner = np.searchsorted(ends, f, side="right")
        require(np.all(owner == owner[:, :1]), "存在跨发片的三角面")
        actual = [
            (v[a:b], f[owner[:, 0] == k] - a)
            for k, (a, b) in enumerate(zip(np.r_[0, ends[:-1]], ends))
        ]
    elif by_name:
        found = {m.get("name"): m for m in meshes}
        require(
            len(found) == len(meshes) and all(p.name in found for p in parts),
            "发片网格名称不唯一或缺失",
        )
        actual = [read(found[p.name]) for p in parts]
    else:
        # InkDeck emits one mesh per card, then the optional head.
        hair = [
            m
            for m, n in zip(meshes, nodes)
            if n.get("extras", {}).get("region") != "head"
        ]
        require(len(hair) == len(parts), "GLB 与 JSON 的发片数量不一致")
        actual = [read(m) for m in hair]
    results = {
        p.name: geometry_result(p.v, p.f, v, f, tolerance=0.00025)
        for p, (v, f) in zip(parts, actual)
    }
    review = [
        k
        for k, r in results.items()
        if r["omitted_flat_faces"]
        and r["max_error_mm"] is not None
        and r["max_error_mm"] <= 0.00025
    ]
    failed = [k for k, r in results.items() if not r["passed"] and k not in review]
    return {
        "path": str(path),
        "count": len(parts),
        "parts": results,
        "failed": failed,
        "review": review,
        "omitted_flat_faces": sum(r["omitted_flat_faces"] for r in results.values()),
        "state": "fail" if failed else "review" if review else "measured",
    }
