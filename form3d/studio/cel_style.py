"""Shared ink, glint and three-tone surface rules. No character or skeleton IDs."""

import math
import re

ROLES = ("keep", "paint", "cloth", "skin", "hair", "metal", "gem", "flat")
BASE = {
    "angle": 0.0,
    "elevation": 0.0,
    "lens": 0.0,
    "fit": 0.93,
    "paper": "F2F2F3",
    "ink": "19172B",
    "line": 1.0,
    "seams": 0.72,
    "hairLines": 0.13,
    "featureLines": 0.0,
    "respectCulling": True,
    "glint": 0.65,
    "finish": 0.68,
    "shade": 1.0,
    "samples": 12,
    "faceMask": "",
    "exposure": 0.0,
    "shadow": None,
    "projection": [0.26, 0.049, 0.025],
    "exclude": [],
    "rules": [],
    "palettes": {},
}


def validate(profile):
    if not isinstance(profile, dict) or profile.keys() - BASE.keys():
        raise ValueError("请检查插画预设字段")
    cfg = {**BASE, **profile}
    if type(cfg["respectCulling"]) is not bool:
        raise ValueError("respectCulling 需要布尔值")

    def colour(x):
        return isinstance(x, str) and re.fullmatch("[0-9a-fA-F]{6}", x)

    if not colour(cfg["paper"]) or not colour(cfg["ink"]):
        raise ValueError("paper 和 ink 需要六位十六进制色值")
    for name in (
        "angle",
        "elevation",
        "lens",
        "fit",
        "line",
        "seams",
        "hairLines",
        "featureLines",
        "glint",
        "finish",
        "shade",
        "samples",
    ):
        if type(cfg[name]) not in (int, float) or not math.isfinite(cfg[name]):
            raise ValueError("预设数值不合法 " + name)
    if not (
        0 < cfg["fit"] <= 1
        and -89 < cfg["elevation"] < 89
        and (cfg["lens"] == 0 or cfg["lens"] >= 10)
        and 0 <= cfg["line"] <= 4
        and all(
            0 <= cfg[x] <= 1 for x in ("seams", "hairLines", "featureLines", "glint", "finish", "shade")
        )
        and type(cfg["samples"]) is int
        and cfg["samples"] >= 1
    ):
        raise ValueError("请检查机位、采样数和效果强度")
    if not isinstance(cfg["faceMask"], str):
        raise ValueError("faceMask 需要顶点属性名")
    if cfg["shadow"] is not None and not colour(cfg["shadow"]):
        raise ValueError("shadow 需要六位十六进制色值")
    if not (
        isinstance(cfg["projection"], list)
        and len(cfg["projection"]) == 3
        and all(type(v) in (int, float) and -2 <= v <= 2 for v in cfg["projection"])
        and cfg["projection"][1] > 0
    ):
        raise ValueError("projection 需要水平偏移、正高度、倾斜度")
    if not (type(cfg["exposure"]) in (int, float) and -10 <= cfg["exposure"] <= 10):
        raise ValueError("原材质曝光范围为 -10 到 10")
    if not (
        isinstance(cfg["palettes"], dict)
        and isinstance(cfg["rules"], list)
        and isinstance(cfg["exclude"], list)
    ):
        raise ValueError("palettes 需要字典，rules 和 exclude 需要列表")
    for name, cols in cfg["palettes"].items():
        if (
            not isinstance(cols, list)
            or len(cols) != 3
            or not all(colour(c) for c in cols)
        ):
            raise ValueError("每套色板需要暗、中、亮三色 " + name)

    def pattern(value):
        if not isinstance(value, str):
            raise ValueError("部件匹配规则必须是字符串")
        try:
            re.compile(value, re.I)
        except re.error as exc:
            raise ValueError("部件匹配表达式无效 " + value) from exc

    for item in cfg["exclude"]:
        pattern(item)
    for rule in cfg["rules"]:
        if (
            not isinstance(rule, dict)
            or rule.keys() - {"material", "object", "role", "palette"}
            or rule.get("role") not in ROLES
            or ("palette" in rule and rule["palette"] not in cfg["palettes"])
        ):
            raise ValueError("部件映射无效 " + str(rule))
        for field in ("object", "material"):
            pattern(rule.get(field, ""))
    return cfg


def classify(name, part, cfg):
    for rule in cfg["rules"]:
        if re.search(rule.get("material", ""), name, re.I) and re.search(
            rule.get("object", ""), part, re.I
        ):
            return rule["role"], rule.get("palette")
    # Dedicated facial geometry sometimes shares the skin's material. Respect
    # explicit profile rules first, and leave multi-material heads alone.
    if re.search(r"eyelash|eyebrow|eyeliner|eyeiris|pupil|睫毛|眼线|瞳孔|虹膜|眉毛|唇线", part, re.I):
        return "keep", None
    for text in (name, part):
        for pattern, mode in [
            (
                r"lash|brow|iris|eye|pupil|teeth|tongue|mouth|(?<!c)lip|睫|眉|瞳|虹膜|眼|牙|唇|口腔",
                "keep",
            ),
            (
                r"metal|steel|(?:silver|gold(?:en)?)(?![ _-]*hair)|brass|armou?r|hair[ _-]?(?:clip|pin)|钢|盔甲|金属|金饰|发夹|发卡",
                "metal",
            ),
            (r"jewel|ruby|crystal|宝石|水晶", "gem"),
            (
                r"(?<!c)hair|bangs|fringe|ponytail|头发|银发|白发|黑发|长发|短发|前发|后发|刘海|发束|鬓|髪",
                "hair",
            ),
            (
                r"skin|(?<!sur)face(?!t)|hand(?!le)|^body$|皮肤|肤色|肌肤|素体|脸部",
                "skin",
            ),
            (r"skirt|cloth|jacket|dress|shirt|tunic|bow|衣|布|裙|织物", "cloth"),
        ]:
            if re.search(pattern, text, re.I):
                return mode, None
    return "paint", None
