"""Build editable hair parts, recover the source collection and validate guide changes."""

from dataclasses import replace

import numpy as np

from ..geometry import Part, loft
from ..validation import require
from .engine import Design
from .geometry import guide_data


def parts_from_design(model, row, collection_id=None):
    model.require_valid()
    names = row.get("only", list(model.locks))
    require(isinstance(names, list) and names, "only 应为非空发束列表")
    mirrors = {item["mirror"]: k for k, item in model.definitions.items() if "mirror" in item}
    for key in names:
        lock = model.locks[key]
        rings = lock.rings(model.cfg["sides"])
        point = np.max(lock.profile[-1, :3]) < 1e-8
        v, f = loft(rings[:-1], rings[-1, 0]) if point else loft(rings)
        item = model.definitions[key]
        parent = item.get("parent", "")
        if "mirror" in item:
            item = model.definitions[item["mirror"]]
            parent = mirrors.get(item.get("parent"), "")
        origin = dict(
            kind="hair",
            lock=key,
            group=lock.group,
            sides=model.cfg["sides"],
            axis=lock.axis.tolist(),
            parent=parent,
            at=item.get("at", 0.72) if parent else None,
            collection=collection_id or "hair." + names[0],
        )
        if row.get("independent"):
            origin["independent"] = True
        if key == names[0]:
            origin["_spec"] = model.spec
        guide = guide_data(lock)
        # Regenerated recipes can differ from scene 0, including station count.
        if not model.spec.get("binding"):
            origin["_rest"] = guide[:, [0, 1, 2, 6]].tolist()
        shading = None if lock.normals is None else np.vstack([lock.normals, np.zeros((2, 3))])
        yield Part(
            "hair." + key,
            v,
            f,
            row.get("color", "#584e75"),
            row.get("locked", False),
            origin,
            guide=guide,
            shading=shading,
        )


def collection(scene, name=None):
    items = {k: p for k, p in scene.items() if p.guide is not None}
    require(items, "缺少发束导向线，旧静态工程请用原 HairLab 文档重新创建", "guide")
    choices = {p.origin["collection"] for p in items.values()}
    if name is None:
        require(len(choices) == 1, "有多个发型，请指定 collection", choices=sorted(choices))
        name = next(iter(choices))
    require(name in choices, "未找到该发型", choices=sorted(choices))
    selected = {k: p for k, p in items.items() if p.origin["collection"] == name}
    owner = next(p for p in selected.values() if "_spec" in p.origin)
    return selected, owner.origin["_spec"]


def rebuild(part, lock):
    rings = lock.rings(part.origin["sides"])
    v, f = loft(rings[:-1], rings[-1, 0]) if lock.profile[-1, :3].max() < 1e-8 else loft(rings)
    require(np.array_equal(f, part.f), "造型改变了截面拓扑", "topology")
    return replace(part, v=v, guide=guide_data(lock), shading=None)


def styled(parts, initial, spec):
    """Keep the original recipe, add the changed *final* rods only, never bake a second offset."""
    if spec.get("binding"):
        # The proxy represents a whole group of fibers. Its path comes from the
        # binding solver; applying a single guide offset again would change it.
        model = Design(spec)
        for part in parts.values():
            reference = guide_data(model.locks[part.origin["lock"]])
            require(
                np.array_equal(reference, part.guide),
                "绑定发丝请用 hair_solve 或 hair_recipe 修改原始采样",
            )
        return spec
    rows = dict(spec.get("styled_guides", {}))
    for name, part in parts.items():
        key = part.origin["lock"]
        source = rows.get(key, {}).get("source")
        if source is None:
            source = None if parts is initial else part.origin.get("_rest")
            if source is None:
                source = initial[name].guide[:, [0, 1, 2, 6]]
        target = part.guide[:, [0, 1, 2, 6]]
        if np.array_equal(source, target) and part.guide.shape[1] == 7 and part.shading is None:
            rows.pop(key, None)
        else:
            rows[key] = dict(source=np.asarray(source).tolist(), result=target.tolist())
            if part.guide.shape[1] >= 12:
                rows[key].update(
                    fit_layer=part.guide[:, 7:12].tolist(),
                    rest_section=[part.origin["axis"], *part.guide[:, 3:6].tolist()],
                )
            if part.guide.shape[1] > 12:
                contour = part.guide[:, 12:]
                ids = np.flatnonzero(np.any(contour != 0.0, axis=1))
                if len(ids):
                    rows[key]["contour"] = dict(
                        sides=part.origin["sides"],
                        stations=ids.tolist(),
                        mm=contour[ids].tolist(),
                    )
            if part.shading is not None:
                ids = np.flatnonzero(np.any(part.shading[:-2] != 0.0, axis=1))
                rows[key]["normals"] = dict(
                    sides=part.origin["sides"],
                    vertices=ids.tolist(),
                    values=part.shading[ids].astype(float).round(7).tolist(),
                )
    return dict(spec, styled_guides=rows)


def verify(spec):
    model = Design(spec)
    require(not model.issues, "发型硬约束未满足，未保存", "hairlab", issues=model.issues)
    report = model.summary()
    return dict(
        locks=len(model.locks),
        crossings=len(model.crossings),
        rules=len(model.rules),
        layer_checks=len(model.layer_checks),
        min_scalp_mm=report["min_scalp_mm"],
        min_profile_mm=report["min_profile_mm"],
        eye_hits=report["eye_hits"],
    )
