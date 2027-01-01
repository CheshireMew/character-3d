"""Layered groom recipes shared between the structural editor, workflow and MCP."""

from copy import deepcopy
from dataclasses import replace

import numpy as np
from scipy.spatial import cKDTree

from ..validation import fields, positive, require, vec
from .groom_layout import curves, layout, paths
from .groom_layout import infer as infer
from .groom_layout import overlay as overlay
from .groom_mesh import Guide, foundation
from .groom_mesh import avoid as avoid
from .groom_mesh import axes as axes
from .groom_mesh import bend_scale as bend_scale
from .groom_mesh import fine as fine
from .groom_mesh import forks as forks
from .groom_mesh import solid as solid
from .selectors import key_of, target_records

STAGES = ("flow", "panel", "branch", "fine", "finish")
OPTIONS = "id [stage groups layout parting_mm scalp obstacles clearance_mm spacing_mm seed samples columns patches lock unlock rebuild]"
GROUP = "id root_mm roots_mm root_vertices count flow_mm tips_mm paths_mm reconstruct across width_mm thickness_mm layer spread jitter length_jitter twist_deg forks section fines color shadow highlight fit_band_mm"


def remove_generated(ctx, name):
    require(not ctx.part(name).locked, "生成的部件已锁定", "locked", part=name)
    design = ctx.design
    for role, entry in list(design.get("roles", {}).items()):
        if name not in entry["parts"]:
            continue
        if entry.get("source") == "assembly":
            entry["parts"].remove(name)
            if not entry["parts"]:
                del design["roles"][role]
        elif (
            role == name
            and entry["parts"] == [name]
            and entry.get("source") in ("mesh", "axis_preview", "grown_lock", "hair_panel")
        ):
            del design["roles"][role]
    for k, item in list(design.get("contacts", {}).items()):
        if k.startswith("auto/") and name in (item["a"], item["b"]):
            del design["contacts"][k]
    design.get("materials", {}).pop(name, None)
    for k in list(design.get("_files", {})):
        if k.startswith("materials/" + name + "/"):
            del design["_files"][k]
    del ctx.scene[name]


def _recipe(ctx, r, prior, recipes, key):
    """Resolve layout, overrides and locks before any geometry changes."""
    source = deepcopy(prior.get("source", recipes.get("bundle." + key, {})))
    source.update({k: v for k, v in r.items() if k not in ("lock", "unlock", "patches", "rebuild")})
    if "layout" in r:
        previous = prior.get("source", {}).get("layout", {})
        source["layout"] = {
            "layers": 1 if previous else 2,
            "sweep_deg": 16,
            "curl_mm": float(np.ptp(ctx.part(source["scalp"]).v[:, 0]) * 0.055),
            "split_rate": 0.46,
            **previous,
            **source["layout"],
        }
    require(not ("groups" in r and "layout" in r), "请选择整头自动规划或自定义发组")
    if "groups" in r:
        source.pop("layout", None)
    old_groups = {g["id"]: g for g in prior.get("source", {}).get("groups", [])}
    locked = set(prior.get("locked", [])) - set(r.get("unlock", []))
    overrides = deepcopy(prior.get("overrides", {})) if "layout" in source else {}
    if "layout" in source and (
        "groups" not in source or r.get("rebuild") or set(r) & {"layout", "parting_mm", "scalp", "seed"}
    ):
        source["groups"] = layout(ctx, source)
        for item in source["groups"]:
            gid = item["id"]
            item.update(old_groups[gid] if gid in locked else overrides.get(gid, {}))
    stage = source.get("stage", "finish")
    require(stage in STAGES, "未知发型阶段")
    opts = source["groups"]
    groups = {key_of(g): g for g in opts}
    require(len(groups) == len(opts) > 0, "发组名称重复或没有发组")
    overrides = {k: v for k, v in overrides.items() if k in groups}
    for gid, patch in r.get("patches", {}).items():
        require(gid in groups and "id" not in patch, "找不到发组或不能修改编号")
        groups[gid].update(patch)
        if "layout" in source:
            overrides.setdefault(gid, {}).update(patch)
    require(
        locked <= groups.keys() and all(groups[g] == old_groups[g] for g in locked),
        "发组已锁定",
        "locked",
    )
    return source, old_groups, groups, locked, overrides


def _bind_part(ctx, p, owners):
    """Preserve skin and morphs or transfer them when the topology changes."""
    require(
        p.name not in ctx.scene or p.name in owners,
        "名称与现有物体冲突",
        "conflict",
        part=p.name,
    )
    if p.name in ctx.scene:
        before = ctx.part(p.name)
        require(not before.locked, "部件已锁定", "locked")
        from ..topology import same_topology

        if same_topology(before, p):
            p = replace(
                p,
                skin=before.skin,
                morphs=before.morphs,
                origin={**before.origin, **p.origin},
            )
        elif before.skin is not None or before.morphs is not None or target_records(ctx.design, p.name):
            from .topology import transfer

            mapped, ctx.design = transfer(before, p, ctx.design, None, build=True)
            ctx.rebound.extend(["targets", k] for k in target_records(ctx.design, p.name))
            p = replace(
                p,
                skin=mapped.skin,
                morphs=mapped.morphs,
                origin={**mapped.origin, **p.origin},
            )
    return p


def _group_paths(ctx, source, spec, rng, n):
    reconstruction = None
    if "reconstruct" in spec:
        from .triangulate import Reconstruction

        require(
            not set(spec) & set("paths_mm root_mm roots_mm root_vertices flow_mm tips_mm count".split()),
            "多视图重建与已有发流不能混用",
        )
        reconstruction = Reconstruction(ctx, spec["reconstruct"])
        lines = [curves(reconstruction.path(), n)]
    else:
        lines = list(paths(ctx, source, spec, rng, n))
    require(lines, "发组缺少发流")
    return lines, reconstruction


def groom(ctx, r):
    fields(
        r,
        "kind id stage groups layout parting_mm scalp obstacles clearance_mm spacing_mm seed samples columns patches lock unlock rebuild",
    )
    key = key_of(r)
    recipes = ctx.state["recipes"]
    prior = recipes.get("groom." + key, {})
    source, old_groups, groups, locked, overrides = _recipe(ctx, r, prior, recipes, key)
    stage = source.get("stage", "finish")
    level = STAGES.index(stage)

    def options(obj):
        return {k: v for k, v in obj.items() if k != "groups"}

    full = options(source) != options(prior.get("source", {})) or bool(r.get("rebuild"))
    n = source.get("samples", 65)
    cols = source.get("columns", 12)
    require(12 <= n <= 300 and 4 <= cols <= 80, "采样数量超出范围")
    spacing, gap = source.get("spacing_mm", 0.3), source.get("clearance_mm", 0.35)
    require(spacing >= 0 and gap >= 0, "间距不能为负")
    settings = dict(source, samples=n, columns=cols, spacing_mm=spacing, clearance_mm=gap)
    support_names = list(
        dict.fromkeys(([source["scalp"]] if "scalp" in source else []) + source.get("obstacles", []))
    )
    supports = [ctx.part(name) for name in support_names]
    owners = prior.get("owners", {})
    old = prior.get("axes", {})
    removed = set(owners)
    axes_out = {}
    owned = {}
    regenerated = []
    changed = set()
    previous = {}

    def put(p, group):
        p = _bind_part(ctx, p, owners)
        ctx.scene[p.name] = p
        owned[p.name] = group
        removed.discard(p.name)
        regenerated.append(p.name)

    if level and "layout" in source:
        base_name = key + ".foundation"
        if full or base_name not in owners:
            put(
                foundation(base_name, ctx.part(source["scalp"]), source["layout"], level == 4),
                "foundation",
            )
        else:
            owned[base_name] = "foundation"
            removed.discard(base_name)
    changed.update(name for name, info in old.items() if info["group"] not in groups)
    for g in sorted(groups, key=lambda k: (k not in locked, groups[k].get("layer", 0), k)):
        spec = groups[g]
        fields(spec, GROUP)
        rng = np.random.default_rng([source.get("seed", 0), *g.encode("utf-8")])
        lines, reconstruction = _group_paths(ctx, source, spec, rng, n)
        for i, line in enumerate(lines):
            name = f"{key}.{g}.{i}"
            data = old.get(name, {})
            width = positive(spec.get("width_mm", 16), "width_mm") * rng.uniform(0.88, 1.12)
            thick = positive(spec.get("thickness_mm", width * 0.18), "thickness_mm")
            guide = Guide(settings, spec, width, thick)
            dirty = (
                full
                or reconstruction is not None
                or spec != old_groups.get(g)
                or data.get("stage") != stage
                or bool(changed.intersection(data.get("neighbors", [])))
            )
            if not dirty:
                dirty = any(
                    np.min(previous[k][-1].query(line)[0]) < width + previous[k][1] + spacing
                    for k in changed
                    if k in previous
                )
            if g in locked or not dirty:
                require(data, "锁定的发束缺少原始轴线", "locked")
                line = np.array(data["path_mm"])
                width = data["width_mm"]
                thick = data["thickness_mm"]
                w, h = guide.frame(line)
                for part in (name, name + ".fine"):
                    if part in owners:
                        ctx.part(part)
                        owned[part] = g
                        removed.discard(part)
            else:
                line, neighbors, moved = guide.fit(line, previous, supports)
                data = dict(
                    path_mm=line.tolist(),
                    group=g,
                    width_mm=width,
                    thickness_mm=thick,
                    neighbors=neighbors,
                    adjustment_mm=moved,
                    stage=stage,
                )
                w, h = guide.frame(line)
                meshes = guide.mesh(name, line, w, h, level, rng, reconstruction, data)
                for p in meshes:
                    if level == 4:
                        from .surface import strands

                        p = strands(p, spec)
                    p = replace(p, origin=dict(p.origin, region="hair"))
                    put(p, g)
                changed.add(name)
            previous[name] = (line, width, thick, w, h, cKDTree(line))
            axes_out[name] = data
    for name in removed:
        p = ctx.part(name)
        require(not p.locked and owners[name] not in locked, "发组已锁定", "locked")
        remove_generated(ctx, name)
    locked.update(r.get("lock", []))
    require(locked <= groups.keys(), "锁定了未知发组")
    recipes["groom." + key] = dict(
        kind="groom",
        source=source,
        owners=owned,
        axes=axes_out,
        locked=sorted(locked),
        stage=stage,
        overrides=overrides,
    )
    return dict(
        id=key,
        stage=stage,
        groups=list(groups),
        projected_px={k: v["projected_px"] for k, v in axes_out.items() if "projected_px" in v},
        layers={g: spec.get("layer", 0) for g, spec in groups.items()},
        locked=sorted(locked),
        rebuilt=regenerated,
        retained=sorted(set(owned) - set(regenerated)),
        removed=sorted(removed),
        tapered={k: min(v["section_scale"]) for k, v in axes_out.items() if "section_scale" in v},
        peak_adjustment_mm=max(x["adjustment_mm"] for x in axes_out.values()),
    )


def panels(ctx, r):
    """Commit an existing Designer shared surface or a tree of axes into the project."""
    from .. import (
        designer_axis_solid,
    )
    from .. import (
        designer_hair_axes as guides,
    )
    from .. import (
        designer_panel_build as panels,
    )
    from ..designer_hair_frame import head_frame as _head
    from ..topology import same_topology

    fields(r, "kind id axes_rev document sections center_mm scale supports color")
    key = key_of(r)
    require(("axes_rev" in r) != ("document" in r), "请指定已有中轴版本或完整中轴方案")
    if "axes_rev" in r:
        require(
            r["axes_rev"] in {i["axes_rev"] for i in guides.history(ctx.db.connect())},
            "找不到所选中轴版本",
            "revision",
        )
        doc = guides.read(ctx.db.connect(), r["axes_rev"])
    else:
        doc = guides.patch(deepcopy(guides.EMPTY), r["document"])
    curves = guides.resolve(doc)
    center, scale = _head(ctx.scene)
    center = vec(r.get("center_mm", center))
    scale = positive(r.get("scale", scale or 1.0), "scale")
    head = {
        name: replace(ctx.part(name), v=(ctx.scene[name].v - center) / scale) for name in r.get("supports", [])
    }
    if "layout" in doc:
        meshes, _, report = panels.make(curves, doc["layout"], r.get("sections", {}), head, bob=doc.get("bob"))
    else:
        require(not head, "独立中轴树需要 layout 才能检测头部接触")
        meshes = {}
        for c in curves:
            if c["parent"]:
                continue
            names = {k["id"] for k in curves if k["root"] == c["id"]}
            sections = {k: v for k, v in r.get("sections", {}).items() if k in names}
            meshes[c["id"]] = designer_axis_solid.build(curves, c["id"], sections)[0]
        report = dict(trees=list(meshes))
    require(meshes, "草稿中没有可建模的轴线")
    recipes = ctx.state["recipes"]
    prior = recipes.get("panels." + key, {})
    existing = set(prior.get("parts", []))
    parts = []
    for k, p in meshes.items():
        name = key + "." + k.removeprefix("hair.")
        v = p.v * scale + center
        new = replace(
            p,
            name=name,
            v=v,
            color=r.get("color", p.color),
            origin=dict(p.origin or {}, region="hair"),
        )
        if name in ctx.scene:
            old = ctx.part(name)
            require(
                name in existing and not old.locked,
                "发面与已有部件重名或已锁定",
                "conflict",
                part=name,
            )
            if old.skin is not None or old.morphs is not None:
                require(
                    same_topology(old, new),
                    "拓扑已变化，需要先迁移绑定",
                    "mapping",
                    part=name,
                )
                new = replace(
                    new,
                    skin=old.skin,
                    morphs=old.morphs,
                    origin={**old.origin, **new.origin},
                )
        ctx.scene[name] = new
        parts.append(name)
    for name in existing - set(parts):
        require(not ctx.part(name).locked, "发面已锁定", "locked")
        remove_generated(ctx, name)
    recipes["panels." + key] = dict(source=r, parts=parts)
    return dict(id=key, parts=parts, geometry=report)
