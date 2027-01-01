"""Designer controls, locks and revision protection shared by all interfaces."""
import math

from . import designer_recipe as layers
from .part_changes import enforce
from .validation import require


def describe(scene):
    from . import designer_face, designer_hair

    controls = designer_face.controls(scene) + designer_hair.controls(scene)
    source = {spec["id"]: (p.name, neg, pos) for spec, p, _, neg, pos, _ in designer_face._plan(scene)}
    for c in controls:
        if c["id"] in source:
            name, neg, pos = source[c["id"]]
            c.update(owner=name, generator="morph" if neg or pos else "procedural")
            if neg or pos:
                c["bindings"] = dict(negative=list(neg), positive=list(pos))
        elif c["group"] == "hair":
            c.update(
                generator="hair",
                owner="hair.front"
                if c["id"].startswith("hair.bangs")
                else "hair.back"
                if c["id"] in ("hair.backLength", "hair.tipCurl")
                else "hair",
            )
        else:
            c.update(
                generator="proportions",
                owner="body" if c["group"] == "body" else "face" if "face" in scene else "head",
            )
        c["linked"] = (
            ["skeleton", "clothing", "hair"]
            if c["group"] == "body"
            else ["facialExpressions"]
            if c["group"] in ("face", "eyes", "mouth")
            else []
        )
    require(len({c["id"] for c in controls}) == len(controls), "存在重复的造型参数")
    return controls


def source_info(scene):
    credits = {}
    for part in scene.values():
        meta = part.origin or {}
        if meta.get("kind") == "base":
            credits[meta.get("version") or part.name] = meta.get("credit", {})
    if (
        set(credits) == {"sick"}
        and all((p.origin or {}).get("kind") == "base" for p in scene.values())
        and set(scene) == {"face", "body", "hair.front", "hair.back", "scalp", "skirt", "socks", "top"}
    ):
        return "sick", credits
    if (
        not credits
        and "head" in scene
        and "body" in scene
        and "_portrait" in (scene["head"].origin or {})
        and ((scene["body"].origin or {}).get("kind") == "body")
    ):
        return "full", credits
    if (
        not credits
        and "head" in scene
        and "_portrait" in (scene["head"].origin or {})
        and ("scalp" in scene and "top" in scene)
    ):
        return "native", credits
    return "project", credits


def state(db, rev=None, *, compact=False):
    """Read absolute controls and the optional structural anchor of this revision."""
    rev = db.head if rev is None else rev
    _, info = db.version(rev)
    saved = info.get("designer") or {}
    from .designer_assets import convert
    base = saved.get("base", info["source"] if info["op"] == "restore" else rev)
    scene = db.scene(base)
    controls = describe(scene)
    template, credits = source_info(scene)
    values = {c["id"]: c["default"] for c in controls}
    require(set(saved.get("values", {})) <= values.keys(), "工程使用了当前版本不支持的造型参数", "mapping")
    values.update(saved.get("values", {}))
    return dict(
        format="form3d-parameters/1",
        rev=rev,
        base=base,
        **{k: saved[k] for k in ("anchors", "sources", "design_anchor") if k in saved},
        template=template,
        credits=credits,
        expressions=list(db.design(rev).get("expressions", {})),
        controls=controls,
        values=values,
        recipe=convert(db, saved.get("recipe", {}), compact=compact),
        locks=saved.get("locks", []),
        frozen=saved.get("frozen", []),
    )


def resolve(current, request):
    """Locks operate on control IDs or complete groups. Reset leaves locks untouched."""
    controls = {c["id"]: c for c in current["controls"]}
    groups = {c["group"] for c in controls.values()}
    targets = groups | set(controls) | set(layers.SECTIONS)

    def keys(name, extra=()):
        data = request.get(name, [])
        require(
            isinstance(data, list)
            and all(isinstance(k, str) and (k in targets or k in extra) for k in data),
            f"{name} 请使用参数名或分组名数组",
        )
        return set(data)

    add, remove, reset = keys("lock"), keys("unlock"), keys("reset", ("all",))
    require(not add & remove, "同一项不能同时锁定和解锁")
    relock = keys("relock")
    require(relock <= set(current["locks"]) - remove, "只能重新锁定本次已打开的锁")
    locked = set(current["locks"]) - remove - relock
    expected = request.get("expected", {})
    require(isinstance(expected, dict) and expected.keys() <= controls.keys(), "expected 包含未知参数")
    for k, v in expected.items():
        require(
            v == current["values"][k],
            "参数值已变化，请重新读取",
            "stale",
            control=k,
            expected=v,
            actual=current["values"][k],
        )
    explicit = request.get("values", {})
    require(
        isinstance(explicit, dict) and explicit.keys() <= controls.keys(),
        "存在未知参数，请读取 designer_state 获取当前工程的参数",
        "mapping",
    )
    changes = layers.variation(current, request["variation"], locked) if "variation" in request else {}
    changes.update(explicit)
    values = current["values"].copy()
    for key, c in controls.items():
        fixed = key in locked or c["group"] in locked
        if not fixed and reset & {"all", key, c["group"]}:
            values[key] = c["default"]
        if key not in changes:
            continue
        value = changes[key]
        require(
            type(value) in (int, float) and c["min"] <= value <= c["max"] and math.isfinite(value),
            f"{c['label']} 需要在 {c['min']} 到 {c['max']} 之间",
            "range",
            control=key,
            minimum=c["min"],
            maximum=c["max"],
        )
        require(not fixed or value == values[key], f"{c['label']} 已锁定", "locked", control=key)
        values[key] = value
    recipe = layers.resolve(current, request, locked, reset)
    freeze, release = (request.get(k, []) for k in ("freeze", "release"))
    require(
        all(isinstance(a, list) and all(isinstance(x, str) and x for x in a) for a in (freeze, release))
        and not set(freeze) & set(release),
        "冻结、释放请使用互不重复的部件名列表",
    )
    again = request.get("refreeze", [])
    require(
        isinstance(again, list) and all(x in current.get("frozen", []) and x not in release for x in again),
        "重新冻结的部件无效",
    )
    frozen = (set(current.get("frozen", [])) - set(release)) | set(freeze)
    return dict(
        current, values=values, recipe=recipe, locks=sorted(locked | add | relock), frozen=sorted(frozen)
    )


def guard_restore(db, rev, expected):
    """Changing the active revision cannot silently drop protected parameters or parts."""
    db.expect(expected)
    current, restored = state(db, compact=True), state(db, rev, compact=True)
    require(
        set(current["locks"]) <= set(restored["locks"])
        and set(current["frozen"]) <= set(restored["frozen"]),
        "历史版本缺少当前保护，请先明确解锁或释放对应部件",
        "locked",
    )
    held = [g for g in current["recipe"].get("strands", {}).get("groups", []) if g.get("locked")]
    if current["locks"] or held:
        require(current["base"] == restored["base"], "先解除保护再切换造型基准", "locked")
        candidate = resolve(
            current,
            dict(
                values=restored["values"],
                recipe={k: restored["recipe"].get(k, {}) for k in layers.SECTIONS},
            ),
        )
        require(candidate["recipe"] == restored["recipe"], "此版本会覆盖已锁发组，请先解锁", "locked")
    if current["frozen"]:
        enforce(
            db.scene(expected),
            db.scene(rev),
            db.design(expected),
            db.design(rev),
            {"protect": current["frozen"]},
        )
