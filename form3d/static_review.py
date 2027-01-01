"""Render static revisions and optionally record evidence for independent review."""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .camera import shared_cameras
from .review_layers import clay_columns, font, lineart
from .review_samples import difference, painted_eyes, reference, sample, selection
from .validation import require
from .view import MODES


def footprint(mask, rows):
    xs, ys = np.flatnonzero(mask.any(0)), np.flatnonzero(mask.any(1))
    spans = []
    for y in rows:
        line = mask[y]
        ends = np.flatnonzero(np.diff(np.r_[False, line, False])).reshape(-1, 2)
        spans.append(dict(y=y, runs_px=ends.tolist()))
    return dict(pixels=int(mask.sum()), bounds_px=(
        [int(xs[0]), int(ys[0]), int(xs[-1])+1, int(ys[-1])+1] if len(xs) else None),
        touches_frame=bool(len(xs) and (xs[0] == 0 or ys[0] == 0 or
                           xs[-1]+1 == mask.shape[1] or ys[-1]+1 == mask.shape[0])),
        sections=spans)


def blockers(full, isolated, hidden):
    flat = np.flatnonzero(hidden)
    ids = full.labels.ravel()[flat]
    order = np.argsort(ids, kind="stable")
    keys, counts = np.unique(ids, return_counts=True)
    middle = np.cumsum(counts) - (counts+1)//2
    result = []
    for number, count, at in sorted(zip(keys, counts, middle), key=lambda item: -item[1]):
        if not number:
            continue
        y, x = divmod(int(flat[order[at]]), hidden.shape[1])
        result.append(dict(part=full.names[number], pixels=int(count), pixel=[x,y],
                           covers=isolated.names[isolated.labels[y, x]],
                           depth_delta_mm=float(full.depth[y, x]-isolated.depth[y, x])))
    return result


def observe(renderer, parts, cam, focus, hide, rows, want_lines):
    full = renderer.surface(parts, cam)
    visible = full.mask(focus)
    alone = {n: p for n, p in parts.items() if n in focus}
    isolated = full if len(alone) == len(parts) else renderer.surface(alone, cam)
    projected = isolated.labels != 0
    hidden = projected & ~visible
    stats = dict(visible=footprint(visible, rows), isolated=footprint(projected, rows),
                 hidden_px=int(hidden.sum()), blockers=blockers(full, isolated, hidden),
                 missing=sorted(focus-parts.keys()))
    if hide:
        cut = {n: p for n, p in parts.items() if n not in hide}
        after = renderer.surface(cut, cam).mask(focus)
        stats["cutaway"] = dict(visible=footprint(after, rows), **difference(visible, after))
    return stats, full, visible, projected, full.lines() if want_lines else None


def overlay(ink, target, visible):
    pixels = np.array(ink)
    pixels[target & ~visible] = (211, 56, 74)
    pixels[visible & ~target] = (0, 144, 157)
    return Image.fromarray(pixels)


def eye_lines(ink, layers):
    from scipy.ndimage import binary_erosion
    pixels = np.array(ink)
    for name in ("opening", "iris"):
        region = layers[name]
        pixels[region & ~binary_erosion(region)] = 82
    pixels[layers["lashes"]] = 28
    return Image.fromarray(pixels)


def protected_parts(frames, names):
    """Keep depth-only edits and changes behind an occluder visible to reviewers."""
    from .editing import compare
    from .topology import same_topology
    changes = {}
    before, after = frames
    for name in sorted(names):
        item = changes[name] = {}
        if name not in before or name not in after:
            item["geometry"] = "added" if name in after else "removed"
            continue
        a, b = before[name], after[name]
        if a is b:
            continue
        if not same_topology(a, b):
            item["geometry"] = "rebuilt"
        elif not np.array_equal(a.v, b.v):
            item["geometry"] = compare(a, b)
        if (a.style != b.style or a.color != b.color or not np.array_equal(a.art, b.art) or
                any((a.origin or {}).get(k)!=(b.origin or {}).get(k)
                    for k in ("_maps","_color","_metal","_rough","_cutoff","alpha","single_sided"))):
            item["appearance_changed"] = True
    return changes


def compare_view(renderer, frames, cam, focus, hide, protect, rows, mask, draw, eye_layer, mask_layer):
    before = observe(renderer, frames[0], cam, focus, hide, rows, draw)
    after = (before if frames[0] is frames[1] else
             observe(renderer, frames[1], cam, focus, hide, rows, draw))
    a, prev, old, old_shape, old_lines = before
    b, curr, new, new_shape, new_lines = after
    lost = old & ~new & new_shape
    changes = dict(visible=difference(old, new), isolated=difference(old_shape, new_shape),
                   newly_obscured_px=int(lost.sum()), newly_obscured_at=sample(lost),
                   newly_exposed_px=int((new & ~old & old_shape).sum()))
    alerts = []
    for name, item in protect.items():
        diff = difference(prev.mask({name}), curr.mask({name}))
        if item or diff["lost_px"] or diff["gained_px"]:
            alerts.append(dict(part=name, **item, **diff))
    result = dict(camera=cam.as_dict(), base=a, candidate=b, changes=changes, protected_changes=alerts)
    if eye_layer:
        previous = painted_eyes(renderer, frames[0], cam)
        current = previous if before is after else painted_eyes(renderer, frames[1], cam)
        for entry, maps in ((a, previous), (b, current)):
            entry["eyes"] = {k: footprint(m, rows) for k, m in maps.items()}
        if hide:
            for entry, frame, maps in ((a, frames[0], previous), (b, frames[1], current)):
                cut = painted_eyes(renderer, {n:p for n,p in frame.items() if n not in hide}, cam)
                entry["cutaway"]["eyes"] = {k: difference(maps[k], m) for k,m in cut.items()}
        changes["eyes"] = {k: difference(previous[k], current[k]) for k in previous}
        old, new = previous[eye_layer], current[eye_layer]
        if draw:
            old_lines, new_lines = eye_lines(old_lines, previous), eye_lines(new_lines, current)
    if mask is not None:
        measured = (old_shape, new_shape) if mask_layer=="isolated" else (old, new)
        result["target"] = footprint(mask, rows)
        for entry, value in zip((a, b), measured):
            diff = difference(mask, value)
            entry["target_error"] = dict(missing_px=diff["lost_px"], extra_px=diff["gained_px"],
                                         missing_at=diff["lost_at"], extra_at=diff["gained_at"])
    images = {}
    if draw:
        images = dict(base_lines=old_lines, lines=new_lines, delta=overlay(new_lines, old, new))
        if mask is not None:
            images["error"] = overlay(new_lines, mask, measured[1])
    return result, images


def check_pairs(frames, pairs):
    """Report actual triangle contacts independently of projected overlap."""
    from igl.copyleft import cgal
    require(isinstance(pairs, list), "pairs 需要成对的部件 ID")
    results = []
    for pair in pairs:
        require(isinstance(pair, list) and len(pair)==2 and
                all(name in frame for frame in frames for name in pair),
                "检查相交需要两版都存在的部件对")
        row = dict(parts=pair)
        for key, parts in zip(("base", "candidate"), frames):
            a,b = (parts[n] for n in pair)
            if key == "candidate" and all(parts[n] is frames[0][n] for n in pair):
                row[key] = row["base"]
                continue
            if a is b:
                hits = cgal.remesh_self_intersections(a.v,a.f,detect_only=True)[2]
            else:
                hits = cgal.intersect_other(a.v,a.f,b.v,b.f,detect_only=True)[0]
            row[key] = dict(triangle_pairs=len(hits),
                            example=hits[0].tolist() if len(hits) else None)
        results.append(row)
    return results


def run(db, renderer, q):
    head = db.head
    rev = q.get("rev", head)
    base = q.get("base", rev)
    scenes = [db.visual(v) for v in (base, rev)]
    all_names = scenes[0].keys() | scenes[1].keys()
    only = selection(q, "only", all_names, all_names)
    frames = [{n: p for n, p in scene.items() if n in only} for scene in scenes]
    if base == rev:
        frames[1] = frames[0]
    focus = selection(q, "focus", only, only)
    hide = selection(q, "hide", only)
    protect = selection(q, "protect", only)
    require(focus and not hide & focus and all(f.keys()-hide for f in frames),
            "focus 不能为空，hide 不能移除目标或整个场景")
    spec = q.get("camera", {})
    cams = shared_cameras(frames, spec, q.get("views", ["front", 45, "side"]))
    w, h = cams[0].size
    rules = q.get("coverage",[])
    require(isinstance(rules,list),"coverage 需要遮挡规则列表")
    for rule in rules:
        require(isinstance(rule,dict) and (len(cams)==1 or "view_index" in rule)
                and type(rule.get("view_index",0)) is int and 0<=rule.get("view_index",0)<len(cams),
                "每条标线需指定对应的机位序号 view_index，从 0 开始")
        require({"size","center_mm","width_mm"}<=spec.keys(),"遮挡标线需要固定相机")
    rows = q.get("rows_px", [])
    require(isinstance(rows, list) and all(type(y) is int and 0 <= y < h for y in rows),
            "rows_px 应为画面内的行号")
    refs = q.get("references", [None]*len(cams))
    require(isinstance(refs, list) and len(refs) == len(cams), "每个机位需对应一项参考，无图填 null")
    mode = q.get("mode", "studio")
    require(mode in MODES, "未知预览模式")
    irises = q.get("without_iris", False)
    require(type(irises) is bool and (not irises or mode == "anime"), "without_iris 需要 anime 模式")
    eye_layer = q.get("eye_layer")
    layer = q.get("mask_layer","visible")
    require(layer in ("visible","isolated") and not (eye_layer and layer=="isolated"),
            "mask_layer 可选 visible 或 isolated，眼部色块仅支持 visible")
    eye_names = {"opening":"眼裂", "iris":"虹膜", "lashes":"上睫毛", "sclera":"眼白"}
    require(eye_layer is None or (eye_layer in eye_names and mode == "anime"),
            "eye_layer 需要 anime 模式，选择 opening、iris、sclera 或 lashes")
    line_title = "眼部叠线" if eye_layer else "投影"
    cols = {}
    if any(isinstance(r,str) or isinstance(r,dict) and ("image" in r or "mask" in r) for r in refs):
        cols["reference"] = ("原画 / 遮罩" if any(isinstance(r,dict) and "mask" in r for r in refs)
                             else "原画参考")
    if base != rev:
        cols.update(base=f"基准 r{base}", base_lines=f"{line_title} r{base}")
    cols.update(candidate=f"查看 r{rev}", lines=f"{line_title} r{rev}")
    if hide:
        cols["cutaway"] = {frozenset(("NX_Iris.L","NX_Iris.R")):"隐藏左右虹膜",
                           frozenset(("NX_Hair","NX_Ears","NX_Details")):"隐藏头发、猫耳与饰件",
                           frozenset(("NX_Details",)):"隐藏饰件组",
                           frozenset(("NX_Train",)):"隐藏外裙"}.get(frozenset(hide),"移除指定部件后")
    if irises:
        cols["no_iris"] = "隐藏程序虹膜"
    if rev != base:
        cols["delta"] = eye_names.get(eye_layer, "目标") + "  红减 · 青增"
    if any(isinstance(r, dict) and "mask" in r for r in refs):
        cols["error"] = ("独立轮廓" if layer=="isolated" else "可见区域") + "  红缺 · 青多"
    has_ink = any(isinstance(r, dict) and "lineart" in r for r in refs)
    options = dict(cols)
    if rules:
        options["coverage"]="青遮住 · 红漏出 · 橙多盖"
    options.update(unlit="无光照底色",diffuse="仅漫反射",normals="着色法线",raking="侧光材质")
    for prefix, title in (("", "白模"), ("base_", "基准白模")):
        if prefix and base == rev:
            continue
        for suffix, label in (("", title), ("cut_", title+" · "+cols.get("cutaway",""))):
            if suffix and not hide:
                continue
            key = prefix + suffix
            options[key+"clay"] = label
            if has_ink:
                options[key+"overlay"] = label+" + 线稿"
                if not prefix:
                    cols[key+"overlay"] = options[key+"overlay"]
    wanted = q.get("columns", list(cols))
    require(isinstance(wanted,list) and wanted and all(type(k) is str and k in options for k in wanted)
            and len(set(wanted))==len(wanted), "columns 需要不重复的可用列名", available=list(options))
    cols = {k:options[k] for k in wanted}
    versions = sorted({(p.origin["character"],p.origin["version"]) for f in frames for p in f.values()
                       if (p.origin or {}).get("kind")=="studio"})
    target = None
    require(w*h <= 6_000_000, "请减小单个机位的分辨率")
    if "out" in q:
        target = Path(q["out"])
        require(target.suffix.lower() == ".png" and not target.exists(), "请使用新的 PNG 路径")
        header = 64 if versions else 36
        size = (len(cols)*(w+4)-4, header+len(cams)*(h+28))
        require(size[0]*size[1] <= 60_000_000, "请减小拼图尺寸或机位数量")
        sheet = Image.new("RGB", size, "#212733")
        pen, face = ImageDraw.Draw(sheet), font()
        if versions:
            pen.text((4,3), "   /   ".join(f"{name}   {v}" for name,v in versions),
                     font=face,fill="#afcbe5")
        offsets = {key: i*(w+4) for i, key in enumerate(cols)}
        for key, label in cols.items():
            if pen.textlength(label, font=face) <= w-8:
                pen.text((offsets[key]+4, header-30), label, font=face, fill="white")
    result = dict(head=head, base=base, rev=rev, focus=sorted(focus), hide=sorted(hide),
                  protect=sorted(protect), mode=mode, target_layer=eye_layer or "geometry", mask_layer=layer, rows=[],
                  models=[dict(character=name,version=v) for name,v in versions])
    if "pairs" in q:
        result["intersections"] = check_pairs(frames, q["pairs"])
    if "registered" in q or db.design(rev).get("references"):
        from .reference_metrics import evaluate
        design = db.design(rev)
        result["registered"] = evaluate(renderer, scenes[1], design, q.get("registered"))
        from .fitting.agreement import compare, diagnose
        result["agreement"]=diagnose(result["registered"],design)
        if base != rev and db.design(base).get("references")==design.get("references") and db.design(base).get("roles")==design.get("roles"):
            result["registered_base"] = evaluate(renderer, scenes[0], design, q.get("registered"))
            result["agreement"]=compare(result["registered_base"],result["registered"],design)
    if irises or eye_layer:
        from .anime import check_iris
        result["procedural_eyes"] = check_iris(frames[1])
        if eye_layer:
            for frame in frames:
                require(set(check_iris(frame)) <= focus, "眼部检查需要把程序眼睛所在的脸加入 focus")
    protected = protected_parts(frames, protect)
    with renderer.batch(frames):
        for index, (cam, item) in enumerate(zip(cams, refs)):
            ref, mask = reference(item, cam, spec)
            ink = lineart(item,cam,spec)
            draw = bool(target and {"lines","base_lines","delta","error"} & cols.keys())
            report, images = compare_view(renderer, frames, cam, focus, hide, protected, rows, mask, draw, eye_layer, layer)
            report["lineart"] = ink is not None
            local=[rule for rule in rules if rule.get("view_index",0)==index]
            marks=None
            if local:
                from .detail_review import coverage
                if target and "coverage" in cols:
                    marks=np.zeros((h,w,4),dtype=np.uint8)
                for entry,parts in zip(("base","candidate"),frames):
                    if entry=="candidate" and frames[0] is frames[1]:
                        break
                    surface=renderer.surface(parts,cam)
                    paint=marks if parts is frames[1] else None
                    cache={}
                    report[entry]["coverage"]=[coverage(renderer,parts,cam,surface,rule,cache,paint) for rule in local]
            result["rows"].append(report)
            if target:
                y = report["y"] = header+24 + index*(h+28)
                view = cam.view
                if isinstance(view,dict):
                    title = f"水平 {view['yaw_deg']}°   仰角 {view['elevation_deg']}°"
                else:
                    title = {"front":"正面","side":"侧面","back":"背面","top":"顶视","left":"左侧","three":"45°"}.get(view,f"{view}°")
                pen.text((5, y-24), title, fill="#bfccdc", font=face)
                if ref is not None:
                    images["reference"] = ref
                if "base" in cols:
                    images["base"] = renderer.image(frames[0], cam, mode)
                if "candidate" in cols or marks is not None:
                    images["candidate"] = renderer.image(frames[1], cam, mode)
                if marks is not None:
                    images["coverage"]=Image.alpha_composite(images["candidate"].convert("RGBA"),
                                                            Image.fromarray(marks)).convert("RGB")
                if "normals" in cols:
                    images["normals"]=renderer.image(frames[1],cam,"normals")
                if "raking" in cols:
                    images["raking"]=renderer.material().image(frames[1],cam,light=1.32)
                for key in ("unlit","diffuse"):
                    if key in cols:
                        images[key]=renderer.material().image(frames[1],cam,
                            profiles={n:dict(diagnostic=key) for n in frames[1]})
                if "cutaway" in cols:
                    cut = {n: p for n, p in frames[1].items() if n not in hide}
                    images["cutaway"] = renderer.image(cut, cam, mode)
                if "no_iris" in cols:
                    images["no_iris"] = renderer.image(frames[1], cam, "anime_no_iris")
                images.update(clay_columns(renderer, frames, cam, hide, ink, cols))
                for key, x in offsets.items():
                    if key in images:
                        sheet.paste(images[key], (x, y))
                    elif key=="coverage":
                        pen.text((x+5,y+h//2),"该机位无标线",font=face,fill="#bfccdc")
                    elif key.endswith("overlay"):
                        pen.text((x+5, y+h//2), "该机位无对应线稿", font=face, fill="#bfccdc")
    if target:
        result.update(path=str(target.resolve()), columns=offsets)
        if "task" in q:
            from .review import preflight
            preflight(db,q,result)
        with target.open("xb") as stream:
            sheet.save(stream, format="PNG")
    return result


def submit(db, q, *, get_renderer=None, if_rev=None):
    """Render once, then record a task only after a successful review."""
    require(("task" in q) == ("authors" in q), "task 和 authors 必须一起提供")
    if get_renderer is None:
        from contextlib import closing

        from .view import Renderer

        with closing(Renderer()) as renderer:
            result = run(db, renderer, q)
    else:
        result = run(db, get_renderer(), q)
    if if_rev is not None:
        db.expect(if_rev)
    if "task" in q:
        from .review import update

        result["review"] = update(db, q, result)
    return result
