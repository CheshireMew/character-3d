"""Align a donor model and blend selected channels onto an existing topology."""

from dataclasses import replace
from copy import deepcopy
import numpy as np
from ..validation import fields, require, positive, vec
from ..project_storage import ProjectStore
from ..performance import deltas, skeleton
from ..rig import pack
from .constraints import validate_channels
from .topology import closest, interp, transfer, rig_channels
from .deform import polar, unit
from .portrait_mask import mask

OPTIONS = "part donor channels max_distance_mm [project rev pairs scale vertices pins feather_mm strength bone_map expression_prefix limit_mm]"


def verify(p, v):
    def normal(vertices):
        a, b, c = vertices[p.f].transpose(1, 0, 2)
        return np.cross(b - a, c - a)

    a, b = normal(p.v), normal(v)
    flipped = np.flatnonzero(((a * b).sum(1) <= 0) & (np.linalg.norm(a, axis=1) > 1e-9))
    require(
        not len(flipped),
        "表面出现翻面或坍缩，请减小变化量或扩大过渡范围",
        "geometry",
        part=p.name,
        count=len(flipped),
        faces=flipped[:12].tolist(),
    )


def donor(ctx, r):
    if "project" not in r and "rev" not in r:
        return ctx.part(r["donor"]), ctx.design, skeleton(ctx.scene)
    db = ProjectStore(r["project"]) if "project" in r else ctx.db
    try:
        rev = r.get("rev", db.head)
        scene = db.scene(rev)
        return scene[r["donor"]], db.design(rev), skeleton(scene)
    finally:
        if db is not ctx.db:
            db.close()


def fit(ctx, r):
    fields(
        r,
        "kind part donor channels max_distance_mm project rev pairs scale vertices pins feather_mm strength bone_map expression_prefix limit_mm",
    )
    p = ctx.part(r["part"])
    q, design, rig = donor(ctx, r)
    src = deepcopy(design)
    channels = validate_channels(r["channels"])
    require("whole" not in channels, "跨模型融合请明确选择通道")
    require(not p.locked and p.guide is None, "需要可编辑的目标网格", "locked")
    weight = mask(p, r, ctx.state) * positive(r.get("strength", 1), "strength")
    require(weight.max() <= 1 and weight.max() > 0, "融合强度需在 0 和 1 之间")
    select = np.flatnonzero(weight > 0)
    require(
        weight.min() == 1 or not {"material", "uv"} & set(channels),
        "材质和 UV 属于整件属性，局部融合请保留原材质",
    )
    limit = positive(r["max_distance_mm"], "max_distance_mm")
    scale = positive(r.get("scale", 1.0), "scale")
    R = np.eye(3)
    t = np.zeros(3)
    if "pairs" in r:

        def at(mesh, x):
            if isinstance(x, int):
                require(0 <= x < len(mesh.v), "对应点超出范围")
                return mesh.v[x]
            return vec(x)

        a, b = [np.array([at(mesh, pair[i]) for pair in r["pairs"]]) for i, mesh in enumerate((q, p))]
        x, y = a - a.mean(0), b - b.mean(0)
        require(
            min(np.linalg.matrix_rank(x), np.linalg.matrix_rank(y)) >= 2, "配准需要至少三对不共线的点"
        )
        R = polar((y.T @ x)[None])[0]
        if "scale" not in r:
            scale = float(np.sum(y * (x @ R.T)) / np.sum(x * x))
        t = b.mean(0) - scale * a.mean(0) @ R.T
    aligned = replace(q, v=scale * q.v @ R.T + t)
    hit, w, at, peak = closest(aligned, p.v[select], limit)
    tri = q.f[hit]
    attrs = {}
    influence = weight[select, None]
    if "shape" in channels:
        v = p.v.copy()
        v[select] += influence * (at - v[select])
        verify(p, v)
        attrs["v"] = v
        require(
            np.linalg.norm(v - p.v, axis=1).max() <= r.get("limit_mm", np.inf),
            "融合超出位移限制",
            "constraint",
        )
    if "normal" in channels:
        normal = p.normals.copy()
        normal[select] = unit(
            normal[select] * (1 - influence) + influence * (interp(q.normals, tri, w) @ R.T)
        )
        attrs["shading"] = normal
    if "rig" in channels:
        require(q.skin is not None and rig, "来源部件没有绑定")
        target = skeleton(ctx.scene) or rig
        names = {bone["name"]: i for i, bone in enumerate(target)}
        remap = np.array([names.get(r.get("bone_map", {}).get(b["name"], b["name"]), -1) for b in rig])
        mapped = rig_channels(q, tri, w)["skin"]
        joint = remap[mapped[:, :4].astype(int)]
        require(np.all((joint >= 0) | (mapped[:, 4:] == 0)), "来源骨骼未全部匹配", "mapping")
        if p.skin is not None:
            skin = p.skin.copy()
            skin[select] = pack(
                np.c_[skin[select, :4], np.maximum(joint, 0)],
                np.c_[skin[select, 4:] * (1 - influence), mapped[:, 4:] * influence],
            )
        else:
            require(weight.min() == 1, "无绑定的部件需要整体迁移权重")
            skin = np.c_[np.maximum(joint, 0), mapped[:, 4:]]
        attrs.update(skin=skin, origin=dict(p.origin or {}, _rig=target))
    if {"uv", "material"} & set(channels):
        data, _ = transfer(aligned, p, src, limit, build=True)
        origin = attrs.setdefault("origin", dict(p.origin or {}))
        if "uv" in channels:
            require(data.has_uv, "来源没有 UV")
            origin.pop("_color_only", None)
            attrs["corners"] = data.corners
        if "material" in channels:
            attrs.update(color=q.color, texture=q.texture, style=q.style)
            from ..character import prepare

            ctx.design = prepare(
                ctx.scene, dict(materials={p.name: src.get("materials", {}).get(q.name)}), ctx.design
            )
            for key in ("_baked", "image", "alpha", "single_sided"):
                origin.pop(key, None)
                if key in (q.origin or {}):
                    origin[key] = q.origin[key]
        uv = data if "uv" in channels else p
        paint = data if "material" in channels else p
        if uv.has_uv or paint.art is not None:
            art = np.ones((len(p.v), 6))
            if uv.has_uv:
                art[:, :2] = uv.art[:, :2]
            else:
                origin["_color_only"] = True
            if paint.art is not None:
                art[:, 2:] = paint.art[:, 2:]
            attrs["art"] = art
        else:
            attrs["art"] = None
    targets = {}
    if "expression" in channels:
        prefix = r.get("expression_prefix", p.name + ".")
        for key, d in deltas(q, src):
            delta = scale * (interp(d, tri, w) @ R.T) * influence
            active = np.flatnonzero(np.linalg.norm(delta, axis=1) > 1.0e-8)
            if not len(active):
                continue
            dest = prefix + key
            require(
                dest not in ctx.design.get("targets", {}),
                "形变重名，请使用其他前缀",
                "conflict",
                target=dest,
            )
            ctx.design.setdefault("targets", {})[dest] = dict(
                part=p.name, deltas={str(select[i]): delta[i].tolist() for i in active}
            )
            targets[key] = dest
        require(targets, "选区没有可迁移的表情")
        for key, entry in src.get("expressions", {}).items():
            bind = {targets[k]: v for k, v in entry["bind"].items() if k in targets}
            if bind:
                dest = prefix + key
                require(
                    dest not in ctx.design.get("expressions", {}),
                    "表情名称冲突",
                    "conflict",
                    expression=dest,
                )
                ctx.design.setdefault("expressions", {})[dest] = dict(bind=bind)
    ctx.scene[p.name] = replace(p, **attrs)
    return dict(
        part=p.name,
        source=q.name,
        scale=scale,
        rotation=R.tolist(),
        translation_mm=t.tolist(),
        samples=len(select),
        peak_mm=peak,
        channels=channels,
        targets=targets,
    )
