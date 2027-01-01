"""Read-only full motion review for native scenes, project clips and playback."""
import json
import numpy as np
from .validation import fields, require, positive

SCHEMA = dict(
    drape="演播室连续 correct 配合 strain_mm。unfold_seams 展开已登记的缝合边。pairs 各项填 part、against、radius_mm、limit_mm。gap_mm 指定该对衣层的接触间隙，move 可选 part 或 against，side 可选 outside 或 inside。mesh.drape 汇总指定范围，sample_frames 可指定从 1 开始的帧号数组，返回修正后最大边长比。",
    bend="可选的关节贴合，需 strain_mm。support 为支撑网格，parts 为衣层。chains 每项 points_mm 为绑定空间 Y 向上三点，plane 可选 [nx,ny,nz,偏移毫米,渐变毫米]。参数 radius_mm、half_mm、fade_mm、anchor_mm、limit_mm，可指定 arc_deg、末端余量 clearance_mm。directions 可选 [外层,内层,inside/outside/nearest] 列表。mesh.bend 汇总相关碰撞。",
    max_bind_mm="仅跟踪首帧间距不超过此值的顶点，默认 5 毫米。活动关节、眼球等独立运动部件不宜作为刚性 links。",
    follow=".blend 随动数组，每项 part、against、limit_mm。surface/rigid/socket 需要 radius_mm、fade_mm。socket 固定分块锚点，stiffness 默认 0.5。tuck 按环状支撑内径收拢，需 clearance_mm，可指定 axis、cell_mm、inner 和 inner_gap_mm。只在内存中求解。",
    strain_mm="演播室连续 correct 可选的拉伸修复位移上限。以动作第一帧作参考，mesh.strain.raw 记录约束前相交总数。",
    source="指定 .blend 文件时逐帧检查当前场景。pairs 为碰撞部件名对数组。原有相交也计入总数，new_area 指超出首帧接触顶点邻域的相交。",
    rev="工程模式须完成当前版本静态复核，按 clips 中的动作名逐个采样全部关键时刻。skinning 为 linear 或 dual。",
    links="工程和 .blend 可指定 parts 或 exclude，links 为挂件与支撑件名称对数组。跟踪首帧最近的固定顶点对，tolerance_mm 是允许增加的间距，默认 2 毫米。",
    character="指定演播室 character 和可选 version，按 clips 逐帧运行已登记的动作、碰撞与接缝检查。mode 为 correct 或 detect，不写回。")


def names(items):
    return (isinstance(items, list) and items and all(isinstance(x, str) and x.strip() for x in items)
            and len(items) == len(set(items)))


def studio(q):
    from .studio import invoke, registry
    fields(q, "op character version clips mode strain_mm bend drape")
    require(isinstance(q["character"], str) and q["character"], "需要已登记的角色名")
    mode = q.get("mode", "correct")
    require(mode in ("correct", "detect"), "mode 需要 correct 或 detect")
    selection = registry.selection(q["character"], q.get("version"))
    reports = []
    options = []
    if "strain_mm" in q:
        require(mode == "correct", "拉伸约束仅用于 correct")
        options = ["--strain-mm", str(positive(q["strain_mm"], "strain_mm"))]
    if "bend" in q:
        rule = q["bend"]
        fields(rule, "support parts chains radius_mm half_mm fade_mm anchor_mm limit_mm arc_deg directions clearance_mm")
        require(options and names(rule.get("parts")) and isinstance(rule.get("support"),str)
                and isinstance(rule.get("chains"),list) and rule["chains"], "关节贴合需要 strain_mm、支撑、衣层和关节链")
        for key in ("radius_mm","half_mm","fade_mm","anchor_mm","limit_mm"):
            positive(rule.get(key), key)
        if "clearance_mm" in rule:
            require(positive(rule["clearance_mm"], "clearance_mm")<=rule["limit_mm"],"端部余量超过上限")
        def vector(value, size):
            return (isinstance(value,list) and len(value)==size
                    and all(type(k) in (int,float) and np.isfinite(k) for k in value))
        arc = rule.get("arc_deg",30)
        require(type(arc) in (int,float) and 0<=arc<90,"关节保留角需要在 0 到 90 度之间")
        directions = rule.get("directions",[])
        require(isinstance(directions,list) and all(isinstance(d,list) and len(d)==3 and names(d[:2])
                and all(k in rule["parts"] for k in d[:2]) and d[2] in ("nearest","outside","inside")
                for d in directions) and len({tuple(d[:2]) for d in directions})==len(directions),
                "请为参与贴合的每对衣层指定唯一接触方向")
        for chain in rule["chains"]:
            fields(chain, "points_mm plane")
            pts = chain.get("points_mm")
            require(isinstance(pts,list) and len(pts)==3 and all(vector(p,3) for p in pts)
                    and len({tuple(p) for p in pts})==3,"关节链需三个不同的三维点")
            if "plane" in chain:
                plane = chain["plane"]
                require(vector(plane,5) and np.linalg.norm(plane[:3])>0 and plane[-1]>0,
                        "裁切面需要法向、偏移和正过渡距离")
        options += ["--bend",json.dumps(rule,allow_nan=False)]
    if "drape" in q:
        drape = q["drape"]
        fields(drape, "unfold_seams pairs sample_frames")
        sample = drape.get("sample_frames",[])
        require(isinstance(sample,list) and all(type(i) is int and 0<i<=2**53-1 for i in sample)
                and len(set(sample))==len(sample), "采样帧号需要不重复的正整数")
        seams, pairs = drape.get("unfold_seams",False), drape.get("pairs",[])
        require("strain_mm" in q and type(seams) is bool and isinstance(pairs,list) and (pairs or seams),
                "衣层贴合需要 strain_mm 和非空 pairs 或 unfold_seams")
        used = set()
        for pair in pairs:
            fields(pair,"part against radius_mm limit_mm gap_mm side move")
            key = [pair.get("part"),pair.get("against")]
            require(names(key) and tuple(key) not in used, "请指定不重复的衣层和支撑面")
            used.add(tuple(key))
            require(pair.get("move","part") in ("part","against") and
                    pair.get("side","outside") in ("outside","inside"), "无效的衣层移动侧或接触方向")
            for field in ("radius_mm","limit_mm"):
                positive(pair.get(field),field)
            if "gap_mm" in pair:
                positive(pair["gap_mm"],"gap_mm")
        options += ["--drape",json.dumps(drape,allow_nan=False)]
    for code in q["clips"]:
        z = invoke("check", selection, ["--continuous", "--action", code, "--mesh-contacts", mode, *options])
        report = z["motion"]
        mesh = report.get("mesh", {})
        require(report["frames"] > 0 and mesh.get("frames") == report["frames"] and mesh.get("checked")
                and mesh.get("mode") == mode and mesh.get("residualFrames") is not None
                and (not options or "strain" in mesh)
                and all(k not in q or mesh.get(k,{}).get("frames")==report["frames"] for k in ("bend","drape")),
                f"{code} 未完整执行逐帧网格检查")
        reports.append(dict(clip=code, **{k:v for k,v in report.items() if k != "rig"}))
    return dict(character=selection["character"], version=selection["version"], clips=reports,
                needs_review=any(r["needsReview"] for r in reports))


def review(db, q):
    if "source" not in q:
        require(names(q.get("clips")), "需要不重复的动作名数组 clips")
    if "character" in q:
        return studio(q)
    common = "op parts exclude links tolerance_mm max_bind_mm "
    fields(q, common + ("source blender pairs follow" if "source" in q else "rev clips skinning"))
    require(not ("parts" in q and "exclude" in q), "请指定 parts 或 exclude 其中一项")
    for k in ("parts", "exclude"):
        require(k not in q or names(q[k]), f"{k} 需要不重复的部件名数组")
    for k in ("pairs", "links"):
        values = q.get(k, [])
        require(isinstance(values, list) and all(names(pair) and len(pair)==2 for pair in values)
                and len(values) == len({tuple(pair) for pair in values}), f"{k} 需要不重复的部件名对数组")
    tolerance = positive(q.get("tolerance_mm", 2), "tolerance_mm")
    max_bind = positive(q.get("max_bind_mm", 5), "max_bind_mm")
    if "source" in q:
        from .blender_process import blender
        rules = q.get("follow", [])
        require(isinstance(rules, list), "follow 需要规则数组")
        for r in rules:
            method = r.get("method","surface")
            require(method in ("surface","rigid","socket","tuck"), "未知随动方式")
            common_fields = "part against method limit_mm "
            if method == "tuck":
                fields(r, common_fields+"clearance_mm axis cell_mm inner inner_gap_mm")
                require("inner" not in r or names([r.get("part"),r.get("against"),r["inner"]]),
                        "内侧支撑与衣层、外侧支撑必须不同")
                require("inner" in r or "inner_gap_mm" not in r, "请指定内侧支撑 inner")
                positive(r.get("inner_gap_mm",.35), "inner_gap_mm")
                axis = r.get("axis", [0,0,1])
                require(isinstance(axis,list) and len(axis)==3 and all(type(x) in (float,int)
                        and np.isfinite(x) for x in axis) and np.linalg.norm(axis)>1e-8, "axis 需要非零三维向量")
                positive(r.get("cell_mm",1.5), "cell_mm")
                required = ("limit_mm", "clearance_mm")
            else:
                fields(r, common_fields+"radius_mm fade_mm"+(" stiffness" if method=="socket" else ""))
                require(positive(r.get("stiffness",.5), "stiffness")<=1, "stiffness 不能超过 1")
                required = ("limit_mm","radius_mm","fade_mm")
            require(names([r.get("part"),r.get("against")]), "请指定不同的随动部件和承托面")
            for k in required:
                positive(r.get(k), k)
        moving = {r["part"] for r in rules}
        require(len(moving)==len(rules) and not moving.intersection(r["against"] for r in rules)
                and not moving.intersection(r.get("inner") for r in rules),
                "随动部件不能重复或兼作承托面")
        payload = json.dumps(dict(q, tolerance_mm=tolerance, max_bind_mm=max_bind)).encode()
        return blender(q, q["source"], "assembly_motion.py", payload, memory=True, timeout=1800)

    from .assembly_motion import Assembly
    from .studio.playback import runtime, tracks, sample_scene
    rev = q.get("rev", db.head)
    from .review import require_project
    require_project(db, rev)
    scene = db.scene(rev)
    keys = q.get("parts", [k for k in scene if k not in q.get("exclude", [])])
    require(keys and set(keys) <= scene.keys() and set(q.get("exclude", [])) <= scene.keys(), "检查部件缺失或为空")
    links = q.get("links", [])
    require(all(a in keys and b in keys for a,b in links), "连接部件不在检查范围内")
    parts = {k:scene[k] for k in keys}
    reports = []
    with runtime(scene, db.design(rev)) as gl:
        for clip in q["clips"]:
            channels = tracks(gl, clip)
            times = np.unique(np.concatenate([c[0] for c in channels.values()]))
            assembly = Assembly(links, tolerance, max_bind)
            for index, t in enumerate(times, 1):
                posed = sample_scene(gl, parts, channels, t, skinning=q.get("skinning", "linear"))
                assembly.visit(index, {k:p.v for k,p in posed.items()})
            reports.append(dict(clip=clip, key_times_s=times.tolist(), assembly=assembly.result()))
    return dict(rev=rev, clips=reports, needs_review=any(r["assembly"]["needs_review"] for r in reports))
