"""Reusable, absolute wardrobe recipes for the Designer and the JSON interface."""

from dataclasses import replace
import math
import re

from .validation import require


def _range(key, label, lo, hi, default, unit="mm", step=1):
    return dict(id=key, label=label, type="range", min=lo, max=hi, default=default, unit=unit, step=step)


def _color(key, label, default):
    return dict(id=key, label=label, type="color", default=default)


def _choice(key, label, default, **options):
    return dict(
        id=key,
        label=label,
        type="choice",
        default=default,
        options=[dict(id=k, label=v) for k, v in options.items()],
    )


def _slot(key, label, group, frame, styles, *fields, move=False):
    return dict(
        id=key,
        label=label,
        group=group,
        frame=frame,
        move=move,
        controls=[_choice("style", "款式", next(iter(styles)), **styles), *fields],
    )


def _placement(horizontal, vertical, depth=12):
    return [
        _range("x", "水平位置", -horizontal, horizontal, 0),
        _range("z", "上下位置", -vertical, vertical, 0),
        _range("depth", "离开表面", 0, depth, 1),
        _range("size", "大小", 55, 165, 100, "%"),
        _range("angle", "旋转", -180, 180, 0, "°"),
    ]


def _slots(sick, portrait):
    slots = []
    fabric = lambda c: _color("color", "面料", c)
    trim = lambda c: _color("trim", "滚边", c)
    if sick or portrait:
        sleeve = []
        if sick:
            sleeve = [
                _range("length", "衣身长度", 0, 132, 33),
                _range("front", "前摆加长", 0, 50, 0),
                _range("back", "后摆加长", 0, 80, 0),
                _choice("sleeve", "袖型", "straight", straight="直筒", puff="灯笼", bell="喇叭"),
                _range("reach", "袖长", 0, 100, 94, "%"),
                _range("width", "袖子宽度", 0, 34, 9),
                _choice("cuff", "袖口", "band", none="素边", band="束口", scallop="荷叶袖", lace="蕾丝袖"),
                _range("cuffHeight", "袖口长度", 5, 28, 15),
            ]
        slots.append(
            _slot(
                "top",
                "上装",
                "衣服",
                "bust",
                dict(
                    source="原装",
                    blouse="衬衣",
                    knit="针织衫",
                    coat="礼服外套",
                    **(dict(corset="束身衣") if sick else {}),
                ),
                fabric("#38446a"),
                trim("#f4e5c3"),
                _range("ease", "松量", 1, 13, 5),
                *sleeve,
            )
        )
    if sick:
        slots.append(
            _slot(
                "skirt",
                "裙装",
                "衣服",
                "body",
                dict(source="原装", aline="伞裙", pleats="百褶裙", tiered="层叠裙", bell="钟形裙"),
                fabric("#454c78"),
                trim("#eac889"),
                _range("length", "裙长", 235, 750, 323),
                _range("front", "前摆", -280, 400, 0),
                _range("back", "后摆", -280, 520, 25),
                _range("left", "画面左摆", -280, 460, 0),
                _range("right", "画面右摆", -280, 460, 0),
                _range("flare", "裙摆展开", 0, 220, 43),
                _range("pleats", "褶数", 6, 30, 16, "道"),
                _range("fold", "褶深", 0, 21, 8),
                _range("ruffle", "荷叶边", 0, 53, 15),
            )
        )
        slots.append(
            _slot(
                "belt",
                "腰带",
                "衣服",
                "body",
                dict(none="无", silk="束带", buckle="扣带", chain="链饰腰封"),
                fabric("#893950"),
                trim("#eac889"),
                _range("height", "带宽", 12, 70, 26),
                _range("z", "上下位置", -53, 24, 0),
                _color("gem", "吊坠", "#bd1737"),
                _color("ribbon", "背结", "#372e40"),
            )
        )
        slots.append(
            _slot(
                "socks",
                "袜子",
                "鞋袜",
                "body",
                dict(source="原装", short="短袜", knee="及膝袜", high="长筒袜"),
                fabric("#363954"),
                trim("#e5c389"),
                _range("length", "袜口高低", -45, 44, 0),
                _range("stripe", "袜口条纹", 0, 28, 10),
                _choice("bands", "横条纹", "none", none="无", left="画面左", right="画面右", both="两侧"),
                _color("contrast", "条纹", "#eee7f3"),
                _range("bandCount", "条纹数", 2, 15, 8, "道"),
                _range("bandWidth", "条纹占比", 15, 83, 50, "%"),
                _choice("fastener", "袜扣", "none", none="无", ring="金属环", ribbon="丝带扣"),
                _color("metal", "扣饰", "#e5b161"),
            )
        )
        slots.append(
            _slot(
                "shoes",
                "鞋靴",
                "鞋袜",
                "body",
                dict(none="无", mary="搭扣鞋", boot="短靴", riding="高筒靴", platform="厚底鞋"),
                _color("color", "鞋面", "#493948"),
                _color("trim", "饰边", "#dcaf76"),
                _color("sole", "鞋底", "#312b3b"),
                _range("height", "靴筒高低", -38, 48, 0),
                _range("thickness", "鞋底厚度", 5, 46, 12),
                _color("gem", "宝石", "#203874"),
            )
        )
    if sick or portrait:
        slots.append(
            _slot(
                "cape",
                "披肩",
                "衣服",
                "bust",
                dict(
                    none="无",
                    mantle="短披肩",
                    sailor="水手领",
                    lace="波浪披肩",
                    **(dict(mantilla="斗篷披肩") if sick else {}),
                ),
                fabric("#772f51"),
                trim("#f7d697"),
                _range("length", "后摆长度", 64, 250 if sick else 96, 133 if sick else 84),
                _range("front", "前襟长度", 39, 215 if sick else 87, 77 if sick else 59),
                _range("opening", "开襟角度", 8, 75, 32, "°"),
                _range("width", "肩宽", 89, 120, 100, "%"),
            )
        )
        slots.append(
            _slot(
                "bow",
                "蝴蝶结",
                "配饰",
                "bust",
                dict(none="无", knot="蝴蝶结", ribbon="飘带结", folded="双层结"),
                _color("color", "缎带", "#bd5069"),
                _color("trim", "结心", "#efbd7f"),
                *_placement(38, 32 if sick else 19),
                _range("length", "飘带长度", 22, 128 if sick else 60, 74 if sick else 40),
                move=True,
            )
        )
        slots.append(
            _slot(
                "brooch",
                "胸针",
                "配饰",
                "bust",
                dict(none="无", gem="切面宝石", star="星芒", flower="花朵", ruby="日曜石"),
                _color("color", "宝石", "#489994"),
                _color("trim", "镶边", "#efbd7f"),
                *_placement(54 if sick else 65, 36 if sick else 17),
                move=True,
            )
        )
    slots.append(
        _slot(
            "ears",
            "兽耳",
            "配饰",
            "face",
            dict(none="无", cat="猫耳", fox="狐耳", bear="圆耳", tuft="绒毛猫耳"),
            _color("color", "外耳", "#49404f"),
            _color("inner", "内耳", "#e4a2a6"),
            _color("fur", "耳绒", "#eee9ff"),
            _range("size", "大小", 62, 154, 100, "%"),
            _range("spread", "间距", 78, 150, 119),
            _range("angle", "外倾", -9, 33, 9, "°"),
            _range("y", "前后位置", -40, 42, -8),
        )
    )
    slots.append(
        _slot(
            "pin",
            "发饰",
            "配饰",
            "face",
            dict(none="无", moon="弯月", star="星星", flower="山茶花", bow="发结", pendant="星月流苏"),
            _color("color", "主色", "#f6d18e"),
            _color("trim", "点缀", "#e48a97"),
            _choice("side", "佩戴侧", "right", left="画面左", right="画面右", both="双侧"),
            *_placement(22, 38),
            move=True,
        )
    )
    if sick:
        slots.append(
            _slot(
                "tail",
                "尾巴",
                "配饰",
                "body",
                dict(none="无", cat="猫尾", fox="狐尾", rabbit="绒球尾"),
                _color("color", "尾巴", "#4d4659"),
                _color("tip", "尾尖", "#f5ddc8"),
                _choice("side", "朝向", "right", left="左", right="右"),
                _range("length", "长度", 68, 145, 100, "%"),
                _range("width", "粗细", 60, 180, 100, "%"),
                _range("curl", "上翘", -44, 100, 36, "°"),
                _range("z", "上下位置", -40, 45, 0),
            )
        )
    if sick:
        for slot in slots:
            if slot["id"] not in ("top", "skirt", "cape"):
                continue
            key = slot["id"]
            slot["stack"] = True
            shared = [
                _choice("fabric", "材质", "plain", plain="棉布", velvet="丝绒", satin="绸缎", tulle="薄纱"),
                _choice(
                    "edging",
                    "饰边",
                    "plain",
                    plain="素边",
                    inset="镶线",
                    stars="星芒",
                    cross="十字",
                    night="星与十字",
                ),
                _range("trimWidth", "饰边宽度", 0, 15, 4),
                _color("accent", "花边", "#d5c4ed"),
                _range("ruffleCount", "花边层数", 1, 3, 1, "层"),
                _range("scallop", "波浪高度", 0, 33, 0),
                dict(id="sections", label="截面轮廓", type="profile", default=[]),
            ]
            if key == "cape":
                shared.extend(
                    [
                        _range("ruffle", "荷叶边", 0, 42, 0),
                        _choice("emblem", "背部图案", "none", none="无", grin="猫笑", cross="十字星"),
                    ]
                )
            if key == "top":
                shared.append(_range("ruffle", "下摆花边", 0, 36, 0))
            slot["controls"].extend(shared)
            extra = [dict(f) for f in slot["controls"]]
            style = extra[0]
            style["options"] = style["options"][1:]
            style["default"] = style["options"][0]["id"]
            if key == "skirt":
                style["options"].append(dict(id="train", label="敞前拖尾"))
                extra += [
                    _range("opening", "前襟开度", 0, 130, 44, "°"),
                    _range("cascade", "垂褶起伏", 0, 65, 24),
                ]
                next(f for f in extra if f["id"] == "length")["min"] = 65
            if key == "top":
                style["options"].append(dict(id="sleeves", label="独立袖"))
            extra.extend(
                [
                    _range("opacity", "不透明度", 5, 100, 100, "%"),
                    _range("trimOpacity", "饰边不透明度", 5, 100, 100, "%"),
                    _range("spacing", "层间余量", 1, 32, 5),
                ]
            )
            if key == "cape":
                slot["controls"].extend(extra[-3:-1])
            slot["layerControls"] = extra
    return slots


def _presets(sick, portrait):
    if not (sick or portrait):
        return []
    rows = []

    def look(key, name, swatches, **items):
        rows.append(dict(id=key, label=name, swatches=swatches, config=items))

    midnight = ["#2f3555", "#dfb974", "#994864"]
    garden = ["#f4ede0", "#4f776d", "#d7938a"]
    berry = ["#633755", "#b67b98", "#f2dbc7"]
    look(
        "midnight",
        "星夜礼服",
        midnight,
        top=dict(
            style="coat",
            color=midnight[0],
            trim=midnight[1],
            **(dict(length=52, sleeve="bell", width=22, cuff="band") if sick else {}),
        ),
        cape=dict(style="mantle", color=midnight[0], trim=midnight[1]),
        bow=dict(style="ribbon", color=midnight[2]),
        brooch=dict(style="gem", color="#4b988e"),
        pin=dict(style="moon", color=midnight[1]),
        **(
            dict(
                skirt=dict(style="tiered", color=midnight[0], length=385, back=65, ruffle=20),
                socks=dict(style="high"),
                shoes=dict(style="boot"),
                belt=dict(style="buckle"),
            )
            if sick
            else {}
        ),
    )
    look(
        "garden",
        "春日茶会",
        garden,
        top=dict(
            style="blouse",
            color=garden[0],
            trim=garden[1],
            **(dict(sleeve="puff", reach=41, width=17, cuff="scallop") if sick else {}),
        ),
        bow=dict(style="folded", color=garden[2]),
        pin=dict(style="flower", color=garden[2]),
        **(
            dict(
                skirt=dict(style="pleats", color=garden[1], length=314, ruffle=0, pleats=19),
                socks=dict(style="knee", color=garden[0], trim=garden[1]),
                shoes=dict(style="mary"),
                belt=dict(style="silk", color=garden[1]),
            )
            if sick
            else {}
        ),
    )
    look(
        "berry",
        "莓果猫咪",
        berry,
        top=dict(
            style="knit",
            color=berry[0],
            trim=berry[2],
            **(dict(sleeve="puff", width=22, reach=90) if sick else {}),
        ),
        ears=dict(style="cat", color=berry[0], inner=berry[1]),
        pin=dict(style="star"),
        cape=dict(style="lace", color=berry[1], trim=berry[2]),
        brooch=dict(style="star"),
        **(
            dict(
                skirt=dict(style="aline", color=berry[0], trim=berry[2], length=330, ruffle=29),
                socks=dict(style="high", color=berry[2]),
                shoes=dict(style="riding", color=berry[0]),
                tail=dict(style="cat", color=berry[0], tip=berry[2]),
            )
            if sick
            else {}
        ),
    )
    if sick:
        from .designer_wardrobe_patterns import nocturne

        rows.append(nocturne())
    return rows


def catalog(scene):
    """Only expose compatible garments. A head-only model can still wear head accessories."""
    sick = {"body", "top", "skirt", "socks", "face"} <= scene.keys() and (
        (scene["body"].origin or {}).get("version") == "sick"
    )
    full = {"head", "body", "top", "skirt", "socks"} <= scene.keys() and (
        (scene["body"].origin or {}).get("kind") == "body"
    )
    portrait = (
        not full
        and {"head", "top", "top.collar", "body"} <= scene.keys()
        and ((scene["head"].origin or {}).get("kind") == "head")
    )
    supported = bool({"face", "head"} & scene.keys())
    template = "sick" if sick else "full" if full else "native" if portrait else "head"
    return dict(
        format="form3d-wardrobe/1",
        template=template,
        maxLayers=12,
        profile=dict(
            min=2,
            max=12,
            gap=2,
            size=[65, 180],
            offset=[-60, 60],
            radial=[-45, 80],
            axes=["前", "右前", "右", "右后", "后", "左后", "左", "左前"],
        ),
        slots=_slots(sick or full, portrait) if supported else [],
        presets=_presets(sick or full, portrait),
    )


def _default_choices():
    return {
        "top": dict(style="blouse", sleeve="puff", width=13, color="#f7eddf", trim="#9476ae", reach=76),
        "skirt": dict(style="pleats", color="#585385", trim="#ead19a", length=354, back=10, ruffle=0),
        "socks": dict(style="knee", color="#494361", trim="#ead19a"),
    }


def default_outfit(scene):
    """Dress a newly built or reshaped native full body, before user substitutions."""
    from .designer_wardrobe_geometry import Outfit
    from .designer_wardrobe_cloth import dress

    source = {n: p for n, p in scene.items() if not (p.origin or {}).get("_default_outfit")}
    choices = _resolve(dict(slots=_slots(True, False)), _default_choices())
    outfit = Outfit(source, choices, "full")
    dress(outfit)
    return {
        n: replace(p, origin=dict(p.origin, _default_outfit=True))
        for n, p in outfit.parts.items()
        if n not in source
    }


def _sections(control, value):
    """Section offsets are measured in the unscaled garment coordinate system."""

    def valid(x, key):
        return type(x) is int and control[key][0] <= x <= control[key][1]

    if value == []:
        return []
    require(
        isinstance(value, list) and control["min"] <= len(value) <= control["max"],
        "版型至少两个截面，最多十二个截面",
    )
    out = []
    for spec in value:
        require(
            isinstance(spec, dict) and spec.keys() <= {"at", "width", "depth", "x", "y", "radii"},
            "截面参数无效",
        )
        row = dict({"width": 100, "depth": 100, "x": 0, "y": 0, "radii": [0] * 8}, **spec)
        at = row.get("at")
        require(
            type(at) is int and 0 <= at <= 100 and (not out or at >= out[-1]["at"] + control["gap"]),
            "截面须由上至下排列，间距至少 2%",
        )
        require(
            valid(row["width"], "size")
            and valid(row["depth"], "size")
            and valid(row["x"], "offset")
            and valid(row["y"], "offset")
            and isinstance(row["radii"], list)
            and len(row["radii"]) == 8
            and all(valid(r, "radial") for r in row["radii"]),
            "截面宽度、偏移或轮廓不在范围内",
        )
        out.append(row)
    require(out[0]["at"] == 0 and out[-1]["at"] == 100, "首尾两个截面位置应为 0% 和 100%")
    return out


def _resolve(schema, config, *, layered=False):
    fields = {slot["id"]: {c["id"]: c for c in slot["controls"]} for slot in schema["slots"]}
    require(
        isinstance(config, dict) and config.keys() - {"layers"} <= fields.keys(),
        "该模板不支持所选衣物或饰品",
        "mapping",
    )
    result = {}
    for slot, raw in config.items():
        if slot == "layers":
            require(
                not layered and isinstance(raw, list) and len(raw) <= schema["maxLayers"], "最多可叠穿 12 层"
            )
            slots = {s["id"]: s["layerControls"] for s in schema["slots"] if s.get("stack")}
            used = set()
            for layer in raw:
                require(
                    isinstance(layer, dict) and isinstance(layer.get("slot"), str) and layer["slot"] in slots,
                    "该模板不支持这类衣层",
                )
                key, owner = layer.get("id"), layer["slot"]
                require(
                    isinstance(key, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,48}", key) and key not in used,
                    "衣层 ID 无效或重复",
                )
                used.add(key)
                require(
                    type(layer.get("enabled", True)) is bool
                    and isinstance(layer.get("label", ""), str)
                    and len(layer.get("label", "")) <= 48,
                    "衣层名称或可见性无效",
                )
                row = {k: v for k, v in layer.items() if k not in {"id", "label", "slot", "enabled"}}
                sub = dict(slots=[dict(id=owner, controls=slots[owner])], profile=schema["profile"])
                item = _resolve(sub, {owner: row}, layered=True)[owner]
                if layer.get("enabled", True):
                    result.setdefault("layers", []).append(dict(item, slot=owner, id=key))
            continue
        require(isinstance(raw, dict) and raw.keys() <= fields[slot].keys(), "服饰参数名称无效", slot=slot)
        item = {}
        for name, control in fields[slot].items():
            value = raw.get(name, control["default"])
            if control["type"] == "choice":
                valid = isinstance(value, str) and any(opt["id"] == value for opt in control["options"])
            elif control["type"] == "color":
                valid = isinstance(value, str) and re.fullmatch("#[0-9A-Fa-f]{6}", value)
            elif control["type"] == "profile":
                value = _sections(schema.get("profile", {}), value)
                valid = True
            else:
                valid = (
                    type(value) in (int, float)
                    and math.isfinite(value)
                    and control["min"] <= value <= control["max"]
                    and float(value).is_integer()
                )
                if valid:
                    value = int(value)
            require(valid, f"{control['label']} 的值无效", "range", slot=slot, field=name)
            item[name] = value
        if item["style"] not in ("none", "source"):
            result[slot] = item
    return result


def apply(scene, config):
    """Rebuild from the shaped, ungarnished scene. Never modify the input dictionary or Part."""
    if config == {}:
        return dict(scene)
    schema = catalog(scene)
    choices = _resolve(schema, config)
    if not choices:
        return dict(scene)
    from .designer_wardrobe_geometry import Outfit
    from .designer_wardrobe_cloth import dress
    from .designer_wardrobe_items import accessorize

    outfit = Outfit(scene, choices, schema["template"])
    # A custom cut supersedes its own default trim without disturbing the other layers.
    for name, part in scene.items():
        if (
            (part.origin or {}).get("_default_outfit")
            and name.startswith("wear.")
            and name.split(".")[1] in choices
        ):
            outfit.parts.pop(name)
    refit = None
    refit_skirt = "skirt" in choices or any(c["slot"] == "skirt" for c in choices.get("layers", []))
    if outfit.full and refit_skirt and "top" not in choices and scene["top"].origin.get("_default_outfit"):
        refit = _resolve(schema, {"top": _default_choices()["top"]})["top"]
    dress(outfit, refit=refit)
    if refit:
        for name in ("wear.top.hem", "wear.top.hem.trim"):
            p = outfit.parts[name]
            outfit.parts[name] = replace(p, origin=dict(p.origin, _default_outfit=True))
    accessorize(outfit)
    for name, old in scene.items():
        require(not old.locked or outfit.parts.get(name) is old, f"{name} 已锁定", "locked", part=name)
    return outfit.parts


def design(scene, config, design):
    """A new cut owns its fabric. Original material paths must not override its colours."""
    replaced = {
        n
        for n, p in scene.items()
        if (p.origin or {}).get("kind") == "designer_wear" and not p.origin.get("_default_outfit")
    }
    if not replaced:
        return design
    data = dict(design)
    if "materials" in data:
        data["materials"] = {n: m for n, m in design["materials"].items() if n not in replaced}
    return data
