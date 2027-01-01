"""Editable locks shared by Designer's viewport, the JSON API and glTF delivery."""
from copy import deepcopy
from dataclasses import replace
import re

import numpy as np
from scipy.ndimage import gaussian_filter1d, minimum_filter1d

from .designer_hair import _shell, _smooth
from .designer_hair_frame import eye_regions as _eyes, head_frame as _head, iris_contact as _contact
from .designer_strands_presets import CAP, GROUP, KINDS, PROFILES, REGIONS, STRAND, STYLES, guides, preset, stamps
from . import designer_hair_surface as surface
from . import designer_hair_paint as paint
from . import designer_haircut as cut
from . import designer_hair_style as sheets
from .designer_strands_rig import bind, design as design  # Layer hook for designer_recipe.rebuild
from .geometry import Part, loft
from .validation import fields, require
from .hair.geometry import Lock, arc, basis, ease, interp, length, resample, surface_fit, unit
from .surfaces import strip_faces


GROUP_LIMITS = dict(layer=(-12, 28), width=(35, 185), length=(60, 165), twist=(-75, 75),
                    curl=(-100, 100), bones=(1, 7), stiffness=(.2, 8), drag=(.05, .97), gravity=(0, .6),
                    dyeStart=(0, 94), sheen=(0, 200), shineHeight=(-125, 125), smooth=(0, 100),
                    guideRadius=(12, 160), faceFit=(0, 100),
                    relief=(0, 100), ink=(0, 100), grain=(0, 100), shade=(0, 100),
                    broken=(0, 100), shineWidth=(2, 42))
LOCK_LIMITS = dict(layer=(-12, 35), width=(.8, 68), thickness=(.3, 26), length=(50, 180),
                   roll=(-90, 90), twist=(-110, 110), curl=(-100, 100), rootWidth=(4, 115),
                   tipWidth=(1, 100), taper=(12, 96), bend=(8, 55), highlight=(0, 100),
                   split=(0, 88), division=(12, 88), splay=(0, 125), stagger=(-75, 75), lift=(-18, 18))
CAP_LIMITS = dict(hem=(-185, 12), forehead=(16, 112), temple=(.12, 1.32), side=(1.03, 2.4), drop=(0, 15))
SIDES = 16
SAMPLES = 33


def catalog(scene):
    center, scale = _head(scene)
    return dict(format="form3d-strands/1", enabled=scale > 0, origin=center.tolist(), scale=scale,
                mesh=dict(samples=SAMPLES, sides=SIDES),
                sheets=sheets.catalog(),
                parametric=dict(config=cut.create({}), limits=cut.LIMITS, defaults=cut.DEFAULT, profiles=cut.PROFILES,
                                settings=cut.SETTINGS, options=cut.OPTIONS),
                presets=[dict(id=k, label=v, config=preset(k)) for k, v in STYLES.items()],
                stamps=stamps(), guides=guides(), regions=dict(REGIONS), profiles=dict(PROFILES), kinds=dict(KINDS),
                defaults=dict(group=dict(GROUP), strand=dict(STRAND), cap=dict(CAP)),
                sectionFields=surface.SECTION_FIELDS,
                edit=dict(patch=dict(groups={"<id>": {"illustrated": True, "relief": 16}},
                                     strands={"<id>": {"split": 66, "division": 32}})),
                limits=dict(group=dict(GROUP_LIMITS), strand=dict(LOCK_LIMITS),
                            cap=CAP_LIMITS, section=surface.SECTION_LIMITS))


def _settings(raw, group):
    defaults, limits = (GROUP, GROUP_LIMITS) if group else (STRAND, LOCK_LIMITS)
    allowed = "id name " + " ".join(defaults)
    fields(raw, allowed if group else allowed + " points group color tipColor")
    row = {**defaults, **raw}
    key = row.get("id")
    require(isinstance(key, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,47}", key),
            "发束与发组编号应为英文字母开头的字母、数字、横线或下划线")
    require(isinstance(row.get("name", key), str) and len(row.get("name", key)) <= 64, "发组或发束名称过长")
    for field, (low, high) in limits.items():
        x = row[field]
        require(type(x) in (int, float) and low <= x <= high,
                f"{field} 需要在 {low} 至 {high} 之间", "range", field=field)
    for field in ("visible", "locked", "mirror", "dynamic", "guideFollow", "illustrated", "sharedMotion"):
        if field in row:
            require(type(row[field]) is bool, f"{field} 需要布尔值")
    for field in ("color", "tipColor", "highlightColor", "sheenColor", "shadeColor"):
        if field in row:
            require(isinstance(row[field], str) and re.fullmatch("#[0-9a-fA-F]{6}", row[field]),
                    "发色应为 #RRGGBB")
    if group:
        require(isinstance(row["region"], str) and row["region"] in REGIONS and type(row["bones"]) is int,
                "发区或骨骼数无效")
        guide = row["guide"]
        if guide is not None:
            require(isinstance(guide, list) and len(guide) == 7 and all(
                isinstance(strip, list) and len(strip) == 7 and all(
                    isinstance(p, list) and len(p) == 3 and all(type(x) in (int, float)
                                                                and abs(x) <= 1800 for x in p)
                    for p in strip) for strip in guide), "绘制引导网格需要 7 行 7 列的三维控制点")
    else:
        require(isinstance(row["kind"], str) and row["kind"] in KINDS
                and isinstance(row["profile"], str) and row["profile"] in PROFILES, "发束种类或截面无效")
        pts = row.get("points")
        require(isinstance(pts, list) and 2 <= len(pts) <= 64 and all(
            isinstance(v, list) and len(v) == 3 and all(type(x) in (int, float) and abs(x) <= 1800
                                                        for x in v) for v in pts),
            "每束头发需要 2 至 64 个头部局部三维坐标点")
        require(length(np.diff(pts, axis=0)).min() > .05, "相邻发束控制点太近")
        surface.validate(row)
    return row


def _engine(cfg):
    p = cfg.get("parametric")
    return sheets if isinstance(p,dict) and p.get("version")==3 else cut


def _recipe(config):
    fields(config, "preset base foundation protectEyes cap groups strands parametric guard")
    base = preset(config.get("preset", "original"))
    cfg = {**base, **config}
    fields(cfg["cap"], " ".join(CAP))
    cfg["cap"] = {**base["cap"], **cfg["cap"]}
    for k, (lo, hi) in CAP_LIMITS.items():
        v = cfg["cap"][k]
        require(type(v) in (float, int) and lo <= v <= hi, f"底发 {k} 超出范围")
    require(cfg["cap"]["side"] > cfg["cap"]["temple"] + .04, "底发的侧边应在鬓角以后")
    fields(cfg["base"], "front back")
    require(all(type(x) is bool for x in [cfg["foundation"], cfg["protectEyes"], *cfg["base"].values()]),
            "底发开关和眼睛保护应为布尔值")
    require(isinstance(cfg["groups"], list) and len(cfg["groups"]) <= 32 and
            isinstance(cfg["strands"], list) and len(cfg["strands"]) <= 160,
            "单套发型最多支持 32 个发组、160 条主发束")
    groups = [_settings(row, True) for row in cfg["groups"]]
    require(cfg.get("guard","off") in ("off","visible","strict"), "发束检查模式无效")
    if "parametric" in cfg:
        engine = _engine(cfg)
        locks = [engine.lock(row) for row in cfg["strands"]]
        engine.validate({**cfg, "strands": locks})
    else:
        locks = [_settings(row, False) for row in cfg["strands"]]
    by_group = {row["id"]: row for row in groups}
    require(len(by_group) == len(groups) and len({row["id"] for row in locks}) == len(locks),
            "发组或发束编号重复", "mapping")
    require(all(isinstance(r.get("group"), str) and r["group"] in by_group for r in locks),
            "发束缺少有效的发组", "mapping")
    return cfg, by_group, locks


def _patch(previous, changes):
    """Expand sparse edits into the same absolute data used by the workbench and locks."""
    fields(changes, "groups strands cap parametric guard")
    original, groups, strands = _recipe(previous)
    cfg = deepcopy(original)
    cfg["groups"] = list(groups.values())
    cfg["strands"] = strands
    if "parametric" in changes:
        require("parametric" in cfg, "请先创建参数发型")
        fields(changes["parametric"], " ".join(_engine(cfg).SETTINGS))
        cfg["parametric"].update(changes["parametric"])
    if "guard" in changes:
        cfg["guard"] = changes["guard"]
    if "cap" in changes:
        fields(changes["cap"], " ".join(CAP))
        cfg["cap"].update(changes["cap"])
    for key in ("groups", "strands"):
        edits = changes.get(key, {})
        index = {s["id"]: s for s in cfg[key]}
        require(isinstance(edits, dict) and set(edits) <= index.keys(), f"{key} 中有未知编号", "mapping")
        for uid, patch in edits.items():
            require(isinstance(patch, dict) and "id" not in patch, "局部编辑不能替换编号")
            index[uid].update(patch)
    _recipe(cfg)
    return cfg


def resolve_groups(previous, incoming, unlocked):
    """Enforce saved group locks at the shared edit, preview and export boundary."""
    require(isinstance(unlocked, list) and all(isinstance(k, str) for k in unlocked)
            and len(set(unlocked)) == len(unlocked), "unlock_strand_groups 需要不重复的发组编号数组")
    trace = incoming.get("trace")
    if trace is not None:
        incoming = {k:v for k,v in incoming.items() if k != "trace"} or {"patch":{}}
    if "cut" in incoming:
        fields(incoming, "cut")
        engine = sheets if isinstance(incoming["cut"],dict) and "style" in incoming["cut"] else cut
        incoming = engine.create(incoming["cut"], _recipe(previous)[1].values() if previous else ())
    if "strand" in incoming:
        fields(incoming, "strand")
        change = incoming["strand"]
        require(previous and "parametric" in previous, "请先新建参数发型")
        engine = _engine(previous)
        fields(change, "id group name " + " ".join(engine.DEFAULT))
        key = change.get("id")
        require(isinstance(key, str) and key, "请选择发束编号")
        if any(r["id"] == key for r in previous["strands"]):
            patch = {k:v for k,v in change.items() if k != "id"}
            incoming = _patch(previous, {"strands":{key:patch}})
        else:
            require("group" in change, "未找到该发束。新建时请指定发组 group", "mapping")
            incoming = dict(previous, strands=[*previous["strands"],engine.lock(change)])
    if "patch" in incoming:
        fields(incoming, "patch")
        incoming = _patch(previous, incoming["patch"])
    if trace is not None:
        from .designer_hair_trace import fit
        require(_engine(incoming) is sheets, "请先建立连续发面")
        cfg, _, rows = _recipe(incoming)
        incoming = dict(cfg, strands=rows)
        fit(incoming, trace)
    if not previous:
        require(not unlocked, "没有可解锁的发组", "mapping")
        return incoming
    original, owners, strands = _recipe(previous)
    fixed = {k for k, g in owners.items() if g["locked"]}
    require(set(unlocked) <= fixed, "只能临时解锁当前已锁定的发组", "mapping",
            unknown=sorted(set(unlocked) - fixed))
    fixed.difference_update(unlocked)
    if not fixed or previous == incoming:
        return incoming
    require(original.get("parametric") == incoming.get("parametric"),
            "切换发型或移动分缝之前，请先解锁发组", "locked", section="strands")
    held = [g for k, g in owners.items() if k in fixed]
    members = [s for s in strands if s["group"] in fixed]
    # Compact preset selections and resets replace only editable groups. The
    # same merge is performed by protectGroups before displaying a UI draft.
    if not incoming or set(incoming) == {"preset"}:
        fresh = preset(incoming.get("preset", "original"))
        if fresh["preset"] == "original":
            for key, regions in (("front", {"front"}), ("back", {"back", "side", "tail"})):
                if any(g["region"] in regions and any(s["group"] == g["id"] for s in members) for g in held):
                    fresh["base"][key] = False
        ids = {s["id"] for s in members}
        fresh["groups"] = deepcopy(held) + [g for g in fresh["groups"] if g["id"] not in fixed]
        fresh["strands"] = deepcopy(members) + [s for s in fresh["strands"]
                                               if s["group"] not in fixed and s["id"] not in ids]
        fresh["protectEyes"] = original["protectEyes"]
        _recipe(fresh)
        return fresh
    # An explicit full recipe is an authoring request. Never accept a different
    # membership, replacement, or a cleared 'locked' flag as an implicit unlock.
    target, after, rows = _recipe(incoming)
    for key in sorted(fixed):
        name = owners[key].get("name", key)
        def canonical(row):
            return dict(row, name=row.get("name") or row["id"])

        def children(items):
            return [canonical(item) for item in items if item["group"] == key]

        require(key in after and canonical(owners[key]) == canonical(after[key])
                and children(strands) == children(rows) and target["protectEyes"] == original["protectEyes"],
                f"发组「{name}」已锁定，请先解锁", "locked", section="strands", group=key)
    return incoming


def _forehead(scene, center, scale):
    """Measure the face just above the eyes in local head coordinates."""
    part = scene.get("face") or scene.get("head")
    if not part:
        return 0.
    x, y, z = ((part.v - center) / scale).T
    brow = -y[(abs(x) < 14.) & (abs(z + 16.) < 11.)]
    return float(np.clip(96. - brow.max(), 0., 23.)) if len(brow) else 0.


def _path(row, group, forehead=0.):
    control = np.asarray(row["points"], float)
    # Reparameterise after fitting so the brush falloff, width and roll depend
    # on distance, independently of how quickly the stroke was drawn.
    path = interp(np.linspace(0., 1., SAMPLES * 3), np.column_stack((arc(control), control)))
    path = resample(path, SAMPLES)
    t = np.linspace(0., 1., SAMPLES)
    if group["smooth"]:
        softened = gaussian_filter1d(path, 2.6, axis=0, mode="nearest")
        weight = _smooth(t, 0., .13) * _smooth(1. - t, 0., .11) * group["smooth"] * .01
        path += (softened - path) * weight[:, None]
    delta = np.diff(path, axis=0)
    require(length(delta).sum() >= 3., "发束长度至少为 3 毫米")
    scale = np.clip(row["length"] * group["length"] / 10000., .45, 2.4)
    fixed = .38 if group["region"] in ("front", "side", "back") else .08
    free = ease((t[1:] - fixed) / .25)
    delta *= (1. + (scale - 1.) * free)[:, None]
    curl = np.clip(row["curl"] + group["curl"], -100, 100)
    if curl:
        # Only bend the terminal arc. Rotate its tangents without stretching.
        radial = unit(np.r_[path[-1, :2], 0.])
        axis = unit(np.cross(unit(delta), radial))
        a = np.deg2rad(curl * .30) * ease((t[1:] - .60) / .34)
        delta = (delta * np.cos(a[:, None]) + np.cross(axis, delta) * np.sin(a[:, None])
                 + axis * (axis * delta).sum(1)[:, None] * (1. - np.cos(a[:, None])))
    path[1:] = path[0] + np.cumsum(delta, axis=0)
    away = unit(np.column_stack((path[:, :2], np.maximum(path[:, 2], 0.))))
    path += away * (ease(t / .30) * (row["layer"] + group["layer"]))[:, None]
    head = dict(center=[0., 0., 3.], radii=[87., 98., 109.])
    gap = ease(t / .24) * (2.2 + row["thickness"] * .5)
    fixed_root = path[0].copy()
    path = surface_fit(head, path, gap)
    if forehead and group["faceFit"]:
        # Tuck the free arc below the fringe towards the actual forehead.
        # Preserve the spacing of overlapping locks and the shared crown.
        fall = _smooth(-path[:, 2], -62., 24.) * _smooth(-path[:, 1], 43., 90.)
        path[:, 1] += forehead * group["faceFit"] * .01 * fall * ease(t / .4)
    path[0] = fixed_root
    # Diffuse isolated corners, keeping both user endpoints. Reject actual
    # reversals instead of silently generating a folded, self-overlapping strip.
    min_dot = np.cos(np.deg2rad(row["bend"]))
    for _ in range(80):
        d = unit(np.diff(path, axis=0))
        dot = np.sum(d[1:] * d[:-1], axis=1)
        bad = np.flatnonzero(dot < min_dot) + 1
        if not len(bad):
            break
        region = np.unique((bad[:, None] + np.arange(-2, 3)).clip(1, len(path) - 2))
        path[region] += .34 * (path[region - 1] + path[region + 1] - 2. * path[region])
    d = np.diff(path, axis=0)
    require(length(d).min() > 1.e-4 and np.all((unit(d[1:]) * unit(d[:-1])).sum(1) >= min_dot),
            "发束折返过急，请拉开弯折处的控制点", "surface")
    return path


def _rings(row, group, path):
    t = arc(path)
    tangent = unit(np.gradient(path, axis=0))
    outward = unit(np.r_[path[0, :2], max(0., path[0, 2])])
    axis = np.cross(outward, tangent[0])
    if length(axis) < .15:
        axis = np.cross(unit(np.r_[path[len(path) // 2, :2], 0.]), tangent[0])
    if surface.enabled(row, group):
        return surface.cross_sections(row, group, path, axis, SIDES)
    angle = np.deg2rad(row["roll"] + np.clip(row["twist"] + group["twist"], -110, 110) * ease(t))
    w, n = basis(path, axis, angle)
    root = row["rootWidth"] / 100.
    rise = min(.4, 81. / max(1., float(length(np.diff(path, axis=0)).sum())))
    envelope = root + (1. - root) * _smooth(t, 0., rise)
    taper = row["taper"] / 100.
    u = np.maximum(0., (t - taper) / (1. - taper))
    tip = row["tipWidth"] / 100.
    envelope *= tip + (1. - tip) * np.maximum(0., 1. - u**1.65)**.82
    width = .5 * row["width"] * (group["width"] / 100.) * envelope
    thickness = .5 * row["thickness"] * np.sqrt(envelope)
    profile = row["profile"]
    if profile == "round":
        thickness = np.sqrt(thickness * width)
    elif profile == "ribbon":
        thickness *= .45
    # Keep the inside of a bend narrower than its local radius of curvature.
    ds = np.maximum(1.e-5, length(np.gradient(path, axis=0)))
    turn = np.gradient(tangent, axis=0) / ds[:, None]
    load = np.abs((turn * w).sum(1)) * width + np.abs((turn * n).sum(1)) * thickness
    safe = minimum_filter1d(np.minimum(1., .67 / np.maximum(load, 1.e-6)), 3)
    safe = np.minimum(safe, gaussian_filter1d(safe, 1.1))
    width *= safe
    thickness *= safe
    station = np.column_stack((width, width, 2. * thickness, np.degrees(angle)))
    lock = Lock(row["id"], group["id"], path, station, axis)
    if profile != "round":
        q = np.cos(np.arange(SIDES) * (2. * np.pi / SIDES))
        shape = (1. - q**2) * (.50 if profile == "leaf" else .18)
        if profile == "ridge":
            shape = .54 * np.sin(np.pi * q)**2
        lock.contour = thickness[:, None] * shape
    return lock.rings(SIDES), t


def _mesh(row, group, center, scale, eyes, forehead=0.):
    path = _path(row, group, forehead)
    if row["mirror"] and eyes:
        # Test both edited eyes before reflecting a finished lock. The irises
        # need not remain perfectly symmetric after a sculpt pass.
        eyes = eyes + [(np.array([2. * center[0] - eye[0], eye[1]]), radius) for eye, radius in eyes]
    for attempt in range(4):
        rings, t = _rings(row, group, path)
        # Trim the whole free end before it reaches the iris. Leave the upper
        # path intact and regenerate its taper instead of flattening selected vertices.
        if not eyes or rings[:, :, 1].min() >= -45.:
            break
        stop = _contact(rings, center, scale, eyes)
        if stop is None:
            break
        require(stop >= 4 and attempt < 3, "发束覆盖眼睛，请上移控制点或关闭眼睛保护", "surface")
        # A whole station is 5–10 mm on a typical fringe. Refine the swept
        # section to keep a smooth tip as the user moves the guide past an eye.
        swept = np.linspace(rings[stop - 1], rings[stop], 33)
        near = _contact(swept, center, scale, eyes)
        segment = path[stop] - path[stop - 1]
        fraction = max(0., ((near or 1) - 1) / 32. - .35 / length(segment))
        short = path[:stop]
        if fraction > 1.e-4:
            short = np.vstack((short, short[-1] + segment * fraction))
        path = resample(short, SAMPLES)
    if row["split"]:
        v, f, uv = surface.fork(row, path, rings, t)
        if eyes:
            # The outer lip can extend beyond the uncut tip tested above.
            for eye, radius in eyes:
                d = (v[:, [0, 2]] * scale + center[[0, 2]] - eye) / radius
                require(not ((v[:, 1] < -45.) & (length(d) < 1)).any(),
                        "分叉遮挡眼睛，请调整发尾或减小张开幅度", "surface", lock=row["id"])
    else:
        v, f = loft(rings)
        x = .5 + .5 * np.cos(np.arange(SIDES) * (2 * np.pi / SIDES))
        uv = np.vstack((np.c_[np.tile(x, len(t)), np.repeat(t, SIDES)], [.5, 0.], [.5, 1.]))
    v = v * scale + center
    origin = dict(kind="designer_strand", region="hair", group=group["id"], lock=row["id"],
                  sides=SIDES, mirror=False, width=row["width"] * group["width"] / 100.,
                  label=row.get("name", row["id"]), strand_kind=row["kind"])
    name = "hair.strand." + row["id"]
    if group["illustrated"] or row["split"]:
        if row["split"]:
            origin["connected"] = True
        part = paint.paint(Part(name, v, f, origin=origin), uv, row, group, path, rings)
        part = paint.lighting(part, center, scale, group, path * scale + center, uv[:, 1])
    else:
        color, art = _paint(row, group, t, path)
        part = Part(name, v, f, color, origin=origin, art=art)
    path = path * scale + center
    yield part, path, group
    if row["mirror"]:
        require(np.ptp(v[:, 0]) > .05 and np.max(abs(path[:, 0] - center[0])) > .1,
                "居中的发束与镜像重合，请先向一侧移动")
        reflected = v.copy()
        reflected[:, 0] = 2. * center[0] - reflected[:, 0]
        other = path.copy()
        other[:, 0] = 2. * center[0] - other[:, 0]
        yield replace(part, name=part.name + ".mirror", v=reflected, f=f[:, ::-1],
                      origin=dict(part.origin, mirror=True),
                      shading=None if part.shading is None else part.shading * [-1, 1, 1]), other, group


def _linear(hex_color):
    return (np.array(list(bytes.fromhex(hex_color[1:])), float) / 255.)**2.2


def _colors(rgb, uv):
    flat = rgb.reshape(-1, 3)
    # Factor out the brightest tone for clients which show only baseColor.
    base = np.maximum(1, np.ceil(flat.max(0)**(1. / 2.2) * 255.)).clip(1, 255).astype("u1")
    tint = np.clip(flat / (base / 255.)**2.2, 0., 1.)
    return "#" + base.tobytes().hex(), np.column_stack((uv, tint, np.ones(len(uv))))


def _paint(row, group, t, path):
    a = np.arange(SIDES)[None, :] * (2. * np.pi / SIDES)
    x, out = np.cos(a), np.sin(a)
    u = t[:, None]
    root, tip = [_linear(row.get(k, group[k])) for k in ("color", "tipColor")]
    rgb = root + (tip - root) * _smooth(u, group["dyeStart"] * .01, 1.)[..., None]
    ridge = np.maximum(0., out)
    light = .25 + .73 * ridge**.48
    # Align the sheen across neighbouring locks of unequal lengths. Vary its
    # edge and intensity across the section, with a thinner secondary streak.
    phase = np.sin(.057 * path[-1, 0] + .021 * path[-1, 2])
    h = path[:, 2:3] - (group["shineHeight"] + 4.5 * phase + 3.5 * x)
    band = np.exp(-(h / 10.)**2) * (.44 + .56 * np.exp(-((x - .25 * phase) / .4)**2))
    glint = np.exp(-((h - 10.) / 5.)**2 - ((x + .37) / .17)**2)
    groove = np.exp(-((x + .55 + .04 * phase) / .16)**2)
    rgb = rgb * (light * (1. - .25 * groove))[..., None]
    sheen = _linear(group["sheenColor"]) * group["sheen"] * .01
    rgb += (.085 + .24 * rgb) * ((band + .48 * glint) * ridge)[..., None] * sheen
    streak = np.exp(-((x - .38) / .22)**2) * ease(u / .22) * (row["highlight"] / 100.)
    rgb += (_linear(row["highlightColor"]) - rgb) * streak[..., None]
    uv = np.stack(np.broadcast_arrays((x + 1.) / 2., 1. - u), -1)
    return _colors(np.vstack((rgb.reshape(-1, 3), rgb[0].mean(0), rgb[-1].mean(0))),
                   np.vstack((uv.reshape(-1, 2), [.5, 1.], [.5, 0.])))


def _foundation(center, scale, group, cap):
    # An uninterrupted underlayer behind parted locks. It terminates above
    # the cut line, so users can thin or move individual outer layers.
    a = np.linspace(-np.pi, np.pi, 104, endpoint=False)[None, :]
    t = np.linspace(0., 1., 35)[:, None]
    end, forehead = cap["hem"], cap["forehead"]
    begin, finish = cap["temple"], cap["side"]
    hem = forehead + (end - forehead) * _smooth(abs(a), begin, finish) + 3.5 * np.cos(13. * a)
    z = hem + (123.8 - hem) * np.sin(t * np.pi * .5)
    theta = np.broadcast_to(a, z.shape)
    points = _shell(theta, z, -6.5 * (1. - _smooth(z, 72., 124.)))
    drop = cap["drop"]
    points[..., 2] -= drop * _smooth(z, 82., 124.)
    v = points.reshape(-1, 3)
    grid = np.arange(len(v)).reshape(z.shape)
    pole = np.column_stack((grid[-1], np.roll(grid[-1], -1), np.full(grid.shape[1], len(v))))
    v = np.vstack((v, [0., 0., 124. - drop])) * scale + center
    f = np.vstack((strip_faces(grid, True), pole))
    root, tip = _linear(group["color"]), _linear(group["tipColor"])
    inner = root + (tip - root) * (.39 * _smooth(-z, -30., 102.))[..., None]
    rgb = inner * (.42 + .105 * np.cos((theta + .02 * t) * 17.)**2)[..., None]
    uv = np.stack(np.broadcast_arrays((a + np.pi) / (2. * np.pi), t), axis=-1)
    color, art = _colors(np.vstack((rgb.reshape(-1, 3), rgb[-1].mean(0))),
                         np.vstack((uv.reshape(-1, 2), [.5, 1.])))
    part = Part("hair.foundation", v, f, color, art=art,
                origin=dict(kind="designer_strand", region="hair", group=group["id"], label="底发"))
    if group["illustrated"]:
        part = paint.foundation(part, rgb, z.shape)
        part = paint.lighting(part, center, scale, group, None, None)
    return part


def apply(scene, config):
    """Build a complete scene from a fixed baseline and an absolute JSON recipe."""
    result = dict(scene)
    if config == {}:
        return result
    center, scale = _head(scene)
    require(scale > 0, "模型需要独立的头部或头皮")
    cfg, groups, locks = _recipe(config)
    for region in ("front", "back"):
        name = "hair." + region
        if name in scene and not cfg["base"].get(region, True):
            require(not scene[name].locked, "原发型已锁定", "locked", part=name)
            result.pop(name)
    additions = []
    if cfg["foundation"]:
        base = next((g for g in groups.values() if g["region"] == "back"), GROUP)
        additions.append((_foundation(center, scale, base, cfg["cap"]), None, base))
    eyes = list(_eyes(scene)) if cfg["protectEyes"] else []
    forehead = _forehead(scene, center, scale) if any(g["faceFit"] for g in groups.values()) else 0.
    if "parametric" in cfg:
        if _engine(cfg) is sheets:
            from .designer_hair_sheets import build
        else:
            build = cut.build
        additions.extend(build(cfg, groups, locks, center, scale, eyes, forehead))
    else:
        for row in locks:
            g = groups[row["group"]]
            if g["visible"] and row["visible"]:
                additions.extend(_mesh(row, g, center, scale, eyes, forehead))
    require(not any(p.name in scene for p, _, _ in additions), "发型编号与工程中已有部件冲突", "mapping")
    if additions:
        bind(result, additions, center, scale)
    if "parametric" in cfg or cfg.get("guard", "off") != "off":
        from .designer_hair_guard import enforce
        enforce(result, strict="parametric" in cfg or cfg.get("guard") == "strict")
    return result
