"""Local detail controls for Form3D's layered, parametric mesh eyes."""
from dataclasses import replace

import numpy as np


from .validation import fields, positive, require
from .eye_layers import recipes, profile as profile, disc as disc, iris_color

CONTROLS = {
    "sclera":"outer_lift_mm",
    "pupil":"width_mm height_mm inward_pct drop_mm",
    "lashes":"profile",
    "iris":"tones",
    "glint":"width_mm height_mm offset_mm lean_mm profile",
}


def edit(scene, item, check, design):
    from .anatomy import head
    fields(item,"op part set limit_mm")
    name = item["part"]
    obj = scene[name]
    origin = obj.origin or {}
    kind = origin.get("region")
    require(origin.get("kind")=="eye" and kind in CONTROLS,"eye_detail 只支持原生分层眼睛的指定部件")
    fields(item["set"],CONTROLS[kind])
    require(item["set"],"请给出本次要调的眼部参数")
    owner = origin["parent"]
    root = scene[owner]
    source = root.origin["_anatomy"]
    prior = recipes(scene,owner)
    details = dict(prior)
    details[name] = {**prior.get(name,{}),**item["set"]}
    require(details!=prior,"本次眼部参数没有变化","unchanged")
    if kind=="iris":
        require(not ({"base","color"} & design.get("materials",{}).get(name,{}).keys()),
                "虹膜已绑定独立底色，请在对应材质调整")
        updated = iris_color(obj,details[name]["tones"])
        scene[name] = replace(updated,origin=dict(updated.origin,_eye_detail=details[name]))
        return dict(op="eye_detail",part=name,region=kind,linked=[],painted=True)
    limit = positive(item["limit_mm"],"limit_mm")
    names = {name}
    if kind=="sclera":
        names.update(n for n,p in scene.items() if (p.origin or {}).get("parent")==owner
                     and p.origin.get("side")==origin["side"] and p.origin.get("region")=="lashes")
    # Reconstruct only the source geometry. Carry forward sculpted deltas, skin and UVs.
    def pieces(settings):
        return {p.name:p for p in head(source,details=settings,eyes_only=True) if p.name in names}
    before,after = pieces(prior),pieces(details)
    require(set(before)==names==set(after),"眼部命名已变化，请检查来源与映射","mapping")
    changes = []
    for n in sorted(names):
        a,b,now = before[n],after[n],scene[n]
        require(not now.locked,"关联眼部件已锁定","locked",part=n)
        require(np.array_equal(now.f,b.f),"眼部拓扑与来源不一致","mapping",part=n)
        revised = replace(now,v=now.v+(b.v-a.v),origin=dict(now.origin,**b.origin))
        changes.append(check(now,revised,limit))
        scene[n] = revised
    return dict(op="eye_detail",part=name,region=kind,linked=changes)
