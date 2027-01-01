"""Version 3. Compact haircuts, stored as editable regions, never control points."""

import re

from . import designer_haircut as legacy
from .designer_hair_rails import validate as validate_rails
from .validation import fields, require

STYLES = {"short": "短发", "bob": "短波波头", "long": "长发", "twin": "双马尾"}
SETTINGS = {
    "part": (-36, 36),
    "start": (74, 108),
    "height": (4, 20),
    "volume": (4, 42),
    "depth": (4, 30),
    "opening": (27, 54),
    "tuck": (0, 52),
    "widest": (0, 92),
}
LIMITS = {
    "length": (16, 590),
    "width": (7, 86),
    "thickness": (2, 20),
    "angle": (-180, 180),
    "bend": (-110, 110),
    "curl": (-105, 105),
    "split": (25, 91),
    "taper": (12, 94),
    "puff": (0, 130),
    "order": (0, 7),
    "twist": (-45, 45),
    "root": (-85, 13),
    "turn": (0, 100),
    "profile": (-22, 22),
    "tipDepth": (-24, 24),
    "arch": (-12, 18),
    "underlap": (-18, 18),
    "fitStrength": (0, 100),
}
TIP = {"share": (1, 10), "length": (35, 156), "curl": (-54, 54), "fork": (0, 79)}
END = {"share": 3, "length": 100, "curl": 0, "fork": 0}
DEFAULT = {
    "length": 125,
    "width": 30,
    "thickness": 6,
    "angle": 0,
    "bend": 0,
    "curl": 0,
    "split": 66,
    "taper": 52,
    "puff": 0,
    "order": 0,
    "twist": 0,
    "root": 0,
    "turn": 0,
    "frontLock": False,
    "profile": 0,
    "tipDepth": 0,
    "arch": 0,
    "underlap": 0,
    "fitStrength": 90,
    "rails": None,
    "visible": True,
    "tips": [END],
}


def _ranges(row, limits):
    for k, (lo, hi) in limits.items():
        require(
            type(row.get(k)) in (float, int) and lo <= row[k] <= hi,
            f"{k} 需要在 {lo} 至 {hi} 之间",
        )


def lock(raw):
    fields(raw, "id group name " + " ".join(DEFAULT))
    row = {**DEFAULT, **raw}
    key = row.get("id")
    require(
        isinstance(key, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", key),
        "发区编号无效",
    )
    require(
        isinstance(row.get("name", key), str) and len(row.get("name", key)) <= 64,
        "发区名称无效",
    )
    require(
        type(row["visible"]) is bool and type(row["order"]) is int,
        "显示应是开关，层次应是整数",
    )
    require("group" not in row or isinstance(row["group"], str), "发组编号无效")
    _ranges(row, LIMITS)
    validate_rails(row["rails"])
    require(type(row["frontLock"]) is bool, "锁定正面需要布尔值")
    tips = row["tips"]
    require(
        isinstance(tips, list) and 1 <= len(tips) <= 24, "每个发区需要 1 至 24 个发梢"
    )
    row["tips"] = []
    for tip in tips:
        fields(tip, " ".join(TIP))
        end = {**END, **tip}
        _ranges(end, TIP)
        require(
            not end["fork"] or end["fork"] >= 25,
            "二次分叉起点需要在 25 至 79 之间，0 表示关闭",
        )
        row["tips"].append(end)
    return row


def validate(cfg):
    p = cfg["parametric"]
    fields(p, "version " + " ".join(SETTINGS))
    _ranges(p, SETTINGS)
    require(
        cfg["foundation"]
        and cfg["base"] == {"front": False, "back": False}
        and not cfg["cap"]["drop"],
        "连续发面需要与头顶对齐的底发",
    )
    rows = {r["id"]: r for r in cfg["strands"]}
    regions = {g["id"]: g for g in cfg["groups"]}
    for k in ("fringe", "back"):
        require(
            k in rows
            and rows[k].get("group") == "back"
            and rows[k]["visible"]
            and "back" in regions
            and regions["back"]["region"] == "back"
            and regions["back"].get("visible", True),
            "必须保留相连的前后底层",
        )
    for r in rows.values():
        if regions.get(r.get("group"), {}).get("region") == "crown":
            require(
                len(r["tips"]) == 1 and not r["tips"][0]["fork"], "头顶翘发只支持单尖"
            )


def create(options, source=()):
    fields(options, "style locks layers tuft " + " ".join(SETTINGS))
    style = options["style"]
    require(
        isinstance(style, str) and style in STYLES, "请选择 short、bob、long 或 twin"
    )
    short = style == "short"
    long = style == "long"
    twin = style == "twin"
    size = {"short": 171, "bob": 215, "long": 397, "twin": 188}[style]
    p = {
        "version": 3,
        "part": -7 if long else 0,
        "start": 98,
        "height": 8,
        "volume": 10 if short else 17,
        "depth": 14,
        "opening": 39,
        "tuck": 8 if long else 36,
        "widest": 41,
    }
    p.update({k: options[k] for k in SETTINGS if k in options})
    _ranges(p, SETTINGS)
    cfg = legacy.create({}, source)
    cfg["parametric"] = p
    cfg["cap"].update(hem=-43 if short else -64, forehead=53, temple=0.77, side=1.64)
    cfg["groups"].append(
        dict(
            next(g for g in cfg["groups"] if g["id"] == "back"),
            id="tail",
            name="马尾",
            region="tail",
            bones=4,
        )
    )
    rows = []
    edits = options.get("locks", {})
    require(isinstance(edits, dict), "locks 需要按发区编号提供参数")
    keys = set()

    def add(key, group, label, **params):
        keys.add(key)
        values = edits.get(key, {})
        fields(values, " ".join(DEFAULT))
        rows.append(lock(dict(id=key, group=group, name=label, **{**params, **values})))

    def pair(key, group, label, **params):
        keys.add(key)
        shared = edits.get(key, {})
        fields(shared, " ".join(DEFAULT))
        right = lock(dict(id=key, **{**params, **shared}))
        values = {k: right[k] for k in DEFAULT}
        left = dict(values)
        for k in ("angle", "bend", "curl", "twist", "underlap"):
            left[k] = -left[k]
        left["tips"] = [dict(t, curl=-t["curl"]) for t in reversed(left["tips"])]
        add(key + "L", group, "左" + label, **left)
        add(key + "R", group, "右" + label, **values)

    # Width shares run from the viewer's left to right on the fringe and
    # clockwise from the right temple around the nape on the rear.
    add(
        "fringe",
        "back",
        "前额底层",
        length=95 if short else 101,
        thickness=8,
        split=67,
        tips=[
            {"share": w, "length": h, "curl": c}
            for w, h, c in [
                (4, 85, 3),
                (3, 83, 1),
                (4, 107, 6),
                (3, 110, -3),
                (4, 79, -5),
                (4, 85, -3),
            ]
        ],
    )
    half = [
        {"share": w, "length": h, "curl": c}
        for w, h, c in [
            (5, 82, -25),
            (3, 93, -19),
            (4, 104, -14),
            (2, 88, -10),
            (5, 105, -9),
            (3, 103, -6),
            (4, 108, 0),
        ]
    ]
    add(
        "back",
        "back",
        "后发与头顶",
        length=size,
        thickness=10,
        split=82 if long else 75,
        turn=0 if long else 84,
        tips=half + [dict(t, curl=-t["curl"]) for t in reversed(half)],
    )
    pair(
        "bang",
        "front",
        "刘海",
        angle=2,
        bend=12 if long else 10,
        curl=-10 if long else -13,
        width=32,
        thickness=5,
        length=99 if short or long else 112,
        split=62,
        tips=[{"share": 5, "curl": -2}, {"share": 2, "length": 75, "curl": 3}],
    )
    add(
        "sweep",
        "front",
        "斜刘海",
        angle=0,
        bend=5,
        curl=-24,
        length=87 if short else 96,
        width=24,
        thickness=4.5,
        order=1,
        visible=not long,
    )
    pair(
        "frame",
        "side",
        "贴脸鬓发",
        angle=1.4,
        bend=36,
        curl=-29,
        width=33,
        length=146 if short else 170,
        thickness=5,
        order=1,
        turn=88,
        root=3,
    )
    pair(
        "side",
        "side",
        "侧发",
        angle=7 if long else 2,
        bend=52 if long else 50,
        curl=-37 if not long else -2,
        width=41,
        length=size - 13,
        thickness=7,
        split=61,
        tips=[{"share": 4, "length": 82, "curl": -5}, {"share": 3, "curl": 2}],
        puff=1,
        turn=78 if not long else 0,
        root=8,
    )
    pair(
        "loose",
        "side",
        "外层弧线",
        angle=4,
        bend=70,
        curl=-26,
        width=13,
        length=size + 5,
        thickness=3,
        order=1,
        root=13,
        puff=9,
        turn=76 if not long else 0,
        visible=not twin,
    )
    pair(
        "tail",
        "tail",
        "马尾",
        angle=114,
        root=-49,
        width=82,
        thickness=20,
        length=314,
        split=72,
        tips=[{"length": 88, "curl": -9}, {"share": 5}, {"length": 70, "curl": 8}],
        puff=92,
        visible=twin,
    )
    tuft = options.get("tuft", 0)
    require(
        type(tuft) in (int, float) and (tuft == 0 or 16 <= tuft <= 95),
        "翘发高度为 0 或 16 至 95",
    )
    add(
        "tuft",
        "crown",
        "翘发",
        visible=bool(tuft),
        length=tuft or 43,
        width=16,
        bend=26,
        thickness=5,
    )
    layers = options.get("layers", [])
    require(
        isinstance(layers, list) and len(layers) <= 64, "附加发层需要数组，最多 64 项"
    )
    for layer in layers:
        fields(layer, "id name group pair " + " ".join(DEFAULT))
        k = layer.get("id")
        require(isinstance(k, str) and k and k not in keys, "附加发层需要独立编号")
        require(isinstance(layer.get("name", k), str), "附加发层名称无效")
        require(type(layer.get("pair", False)) is bool, "pair 必须是布尔值")
        maker = pair if layer.get("pair") else add
        maker(
            k,
            layer.get("group", "side"),
            layer.get("name", k),
            **{a: v for a, v in layer.items() if a in DEFAULT},
        )
    require(
        edits.keys() <= keys,
        "未知的发区编号 " + ", ".join(str(k) for k in edits.keys() - keys),
    )
    cfg["strands"] = rows
    validate(cfg)
    return cfg


def catalog():
    return {
        "settings": SETTINGS,
        "limits": LIMITS,
        "defaults": DEFAULT,
        "tipLimits": TIP,
        "presets": [
            {"id": k, "label": v, "config": create({"style": k})}
            for k, v in STYLES.items()
        ],
    }
