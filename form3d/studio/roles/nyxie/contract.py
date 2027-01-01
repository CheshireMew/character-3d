"""Validate the index-sensitive Nyxie performance rig before making it active."""

import json
from pathlib import Path


def check_actor(g, home, clips):
    actor = g["scenes"][g.get("scene", 0)].get("extras", {}).get("nyxie", {})
    look = actor.get("look", {})
    if (
        not all(actor.get(k) for k in ("balls", "pairs", "pivots", "bones", "sims"))
        or len(look.get("relax", {})) != 30
    ):
        raise ValueError("此播放版缺少夜希的骨架、物理或手指数据，请使用专用播放版")
    bank = json.loads((home / "expressions.json").read_text(encoding="utf-8-sig"))
    index = json.loads((home / "gestures11.json").read_text(encoding="utf-8-sig"))
    if (
        actor["bones"] != index["bones"]
        or index["names"] != bank["names"]
        or set(bank["clips"]) != set(clips)
        or index["version"] != 11
    ):
        raise ValueError("表情通道、动作或骨架不匹配")
    meshes = {m["name"].removeprefix("NX_"): m["primitives"][0] for m in g["meshes"]}
    panels = actor.get("wardrobe")
    if panels is None:
        # Metadata-free recordings predate the named panel tags.
        counts = json.loads(Path(__file__).with_name("profile.json").read_text(encoding="utf8"))["compatibility"]["counts"]
    else:
        tags = dict(Train="_NXSEAM", Lining="_NXSEAM", Details="_NXTRIM",
                    Hosiery="_NXTRIM", Coat="_NXFACING")
        counts = dict(panels["counts"])
        if not 0 < panels["seams"] <= 65536:
            raise ValueError("折痕和接缝的控制点数量不匹配")
        for name, tag in tags.items():
            attr = meshes.get(name, {}).get("attributes", {})
            if tag not in attr or g["accessors"][attr[tag]]["count"] != counts.get(name):
                raise ValueError(f"{name} 的 {tag} 绑定不完整")
        counts.update(look.get("insets", {}))
    for part, count in counts.items():
        attr = meshes.get(part, {}).get("attributes", {})
        if "POSITION" not in attr or g["accessors"][attr["POSITION"]]["count"] != count:
            raise ValueError(f"{part} 拓扑已变，需重新生成接缝与碰撞数据")
    if "_NXMARGIN" not in meshes.get("Lids", {}).get("attributes", {}):
        raise ValueError("缺少眉毛与眼睑贴合数据")
    return dict(
        rig=look["id"],
        quality=look.get("quality", "standard"),
        faceChannels=len(bank["names"]),
        gestureClips=len(index["clips"]),
    )
