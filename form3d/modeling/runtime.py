"""Portable layer rules embedded in the exported glTF scene."""


from dataclasses import replace

from ..performance import skeleton as rig_of
from ..rig import attach, skeleton
from ..validation import fields, positive, require
from .runtime_export import embed as embed
from .selectors import ids


def bind(ctx, r):
    fields(r, "kind parts groom rule")
    require(("parts" in r) != ("groom" in r), "指定部件列表或整组发型")
    names = (
        r.get("parts") if "parts" in r else list(ctx.state["recipes"]["groom." + r["groom"]]["owners"])
    )
    require(isinstance(names, list) and names and len(set(names)) == len(names), "需要不重复的部件")
    rig = rig_of(ctx.scene)
    indices = skeleton(rig)
    rule = r["rule"]
    if isinstance(rule, dict) and "from" in rule:
        ctx.part(rule["from"])
    for name in names:
        p = ctx.part(name)
        require(not p.locked, "绑定部件已锁定", "locked", part=name)
        skin = attach(p, rule, rig, indices, ctx.scene)
        ctx.scene[name] = replace(p, skin=skin, origin=dict(p.origin or {}, bind=rule))
    return dict(parts=names, joints=len(rig))


def validate(scene, table):
    require(set(table) <= {"default"}, "播放设置只能使用 default")
    options = table.get("default", {})
    contact = options.get("contacts")
    if contact is not None and contact is not False:
        fields(
            contact,
            "layers solver backend self passes refinePasses gapMM limitMM mode exclude stitches watch verify",
        )
        require(contact.get("solver", "exact") in ("realtime", "exact"), "未知碰撞求解器")
        require(contact.get("backend", "auto") in ("auto", "cpu", "gpu"), "未知碰撞后端")
        require(contact.get("mode", "correct") in ("correct", "detect", "off"), "未知碰撞模式")
        require(
            positive(contact.get("limitMM", 6), "limitMM")
            >= positive(contact.get("gapMM", 0.12), "gapMM"),
            "间距超过修正上限",
        )
        require(
            type(contact.get("passes", 8)) is int and 1 <= contact.get("passes", 8) <= 64,
            "碰撞轮数为 1 至 64",
        )
        if "refinePasses" in contact:
            require(
                contact.get("solver") == "realtime" and 0 <= contact["refinePasses"] <= 64,
                "实时精修轮数无效",
            )
        layers = {}
        uses_self = contact.get("self", False)
        for i, layer in enumerate(contact["layers"]):
            entries = layer if isinstance(layer, list) else [layer]
            require(entries, "衣层不能为空")
            for entry in entries:
                row = dict(name=entry) if isinstance(entry, str) else entry
                name = row["name"]
                require(name in scene and name not in layers, "接触层重复或缺失", "mapping", part=name)
                if "pinned" in row:
                    ids(row, len(scene[name].v), "pinned")
                uses_self |= row.get("self", False)
                layers[name] = i
        require(len(set(layers.values())) >= 2 or layers and uses_self, "至少需要两个接触层或开启自碰撞")
        for a, b in contact.get("stitches", []):
            require(
                contact.get("solver", "exact") == "exact" and layers[a] > layers[b] > 0,
                "请指定从外到内两层可动衣料",
            )
        for a, b in contact.get("exclude", []):
            require(a in layers and b in layers, "碰撞例外没有对应衣层")
    ground = options.get("ground")
    if ground is not None and ground is not False:
        bones = {b["name"] for b in rig_of(scene)}
        require(ground["root"] in bones and ground["feet"], "地面约束缺少支撑骨骼")
        for row in ground["feet"].values():
            require((row if isinstance(row, str) else row["bone"]) in bones, "足部骨骼不存在")
