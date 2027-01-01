"""Resolve and verify an isolated turn comparison without touching the active version."""
import math
from pathlib import Path
import re
import subprocess

from . import clearance, registry as reg
from .style_library import LIVE_STYLES as STYLES, LAYERS as FIT_LAYERS
from ..validation import require

CEL_STYLES = ("anime-cel-hair", "anime-cel-fit")
DIAGNOSES = ("hair-gray", "hair-glint", "hair-shape", "face-shape", "face-color")
SOURCE_VIEWS = ("head-clay", "head-base-color", "head-glb", "clay", "base-color", "glb")
ILLUSTRATED = ("anime-illustration", *CEL_STYLES)


def omitted(style, value):
    if value is None:
        return []
    keys = value.split(",") if isinstance(value, str) else value
    require(isinstance(keys, list) and keys and all(k in FIT_LAYERS for k in keys)
            and len(set(keys)) == len(keys), "精修分项须从以下选项中选择且不能重复 " + ",".join(FIT_LAYERS))
    require(style == "anime-cel-fit", "只有发束线稿精修可以关闭精修分项")
    return keys


def arguments(p):
    p.description = "夜希转头。可比较两个版本，或同机位拆看网格、贴图、原材质和演播室效果。默认只查看计划。"
    p.add_argument("--version-home", help="指定候选版的独立登记目录，基准版仍从当前登记目录读取")
    one = p.add_mutually_exclusive_group()
    one.add_argument("--against", help="左侧基准版本。右侧为 --version，默认使用共同风格")
    p.add_argument("--left-style", choices=("default", *STYLES), help="配合 --against 单独指定左栏风格，右栏保留自身默认或 --style")
    p.add_argument("--white-border", nargs="?", const="right", choices=("left","right","both"), help="叠加外白边，默认仅最右栏或单栏")
    p.add_argument("--without-fit", help="最右栏或单栏关闭的精修分项，逗号分隔 " + ",".join(FIT_LAYERS))
    p.add_argument("--full-body", action="store_true", help="锁定全身机位，向两侧转头后回正，默认 6 秒")
    p.add_argument("--continuous", action="store_true", help="抽帧时从开头连续演算动作，保留惯性")
    one.add_argument("--compare-style", choices=STYLES, help="同一模型右侧使用的上色")
    one.add_argument("--diagnose", choices=DIAGNOSES, help="仅在右侧临时隔离一项效果")
    p.add_argument("--style", choices=STYLES, help="省略时使用当前模型的默认上色")
    p.add_argument("--layers", nargs="+", choices=(*SOURCE_VIEWS, "default", *STYLES),
                   help="同姿势按顺序看 1 至 4 栏。default 跟随版本，glb 使用文件原材质")
    p.add_argument("--head-study", action="store_true", help="固定中性脸和头发，只绕整头移动相机，再仰视和俯视")
    p.add_argument("--proportions", action="store_true", help="对比头部比例时额外核对头部尺寸确有变化")
    p.add_argument("--face-study", action="store_true", help="近景侧转、俯仰、眨眼与张嘴，各栏同步")
    p.add_argument("--size", type=int, nargs=2, metavar=("W", "H"), help="整张画幅，双栏默认 1920 1080")
    p.add_argument("--seconds", type=float, help="整段时长，默认 18 秒，全身模式默认 6 秒")
    p.add_argument("--background", help="背景 #RRGGBB")
    out = p.add_mutually_exclusive_group()
    out.add_argument("--plan", action="store_true", help="只看版本、尺寸、风格、观察角度与复审状态")
    out.add_argument("--frames", type=int, nargs="+", help="从 1 开始，独立抽取指定机位和姿势的 PNG")
    out.add_argument("--name", help="导出 60 fps 无声 MP4，指定不含扩展名的名称")
    p.add_argument("--out-dir", help="视频与动图的目标目录，省略时用演播室输出目录")
    p.add_argument("--flip", action="store_true", help="从双栏成片同一正面帧另存原位交替 GIF")


def can_refine(atelier):
    return atelier.get("fit") == "Fit02" and atelier.get("hair") == "HairFlow41" and not atelier.get("hd")


def appearance(item):
    """Report file metadata separately from the selected player preset and sync status."""
    style = item["defaultStyle"]
    effects = item.get("defaultEffects", {})
    state = dict(style=style, whiteBorder=style=="anime-white" or effects.get("whiteBorder",False), hd=None, compatible=None)
    if "runtime" in item["changed"]:
        return dict(state, reason="播放文件缺失或已变化，无法核对默认效果")
    try:
        g = reg.glb(item["files"]["runtime"]["path"])
        role = g["scenes"][g.get("scene", 0)]["extras"]["nyxie"]
        atelier = role.get("atelier", {})
        available = can_refine(atelier)
        return dict(state, hd=atelier.get("hd"), hair=atelier.get("hair"), fit=atelier.get("fit"),
                    blenderColor=bool(role.get("blenderColor")), canRefine=available,
                    compatible=style in STYLES and (style!="anime-cel-fit" or available),
                    fitLayers=[k for k in FIT_LAYERS if k not in effects.get("withoutFit",[])]
                    if style=="anime-cel-fit" and available else [])
    except (OSError, KeyError, ValueError, IndexError, TypeError) as exc:
        return dict(state, reason=str(exc))


def describe(item, style, root):
    from .compare import opened
    reg.require_ready(item)
    require(item["adapter"] == "nyxie", "本转头动作需要夜希表演绑定，通用角色可用 studio compare")
    with opened(item) as asset:
        role = asset.scene["extras"]["nyxie"]
        look = role["look"]
        require(look["id"] == item["rig"], "已登记的角色标识与播放文件不符")
        sizes = {}
        for name in ("Hair", "Face", "Coat"):
            mesh = asset.meshes["NX_" + name]
            attrs = mesh["primitives"][0]["attributes"]
            points = asset.array(attrs["POSITION"])
            span = (points.max(axis=0) - points.min(axis=0)) * 1000
            sizes[name] = [round(float(n), 3) for n in span]
            if name == "Face":
                portrait = "_NXTHROAT" in attrs
        controls = dict(
            viewShape=["nose", "chin", "mouth", "contour"] if portrait else [],
            viewColor=["iris", "blush"] if portrait else [],
            glintProjection="hair" if style == "hand-drawn" else "view",
            neckUV=("baked" if look.get("neckUV") else "projected") if portrait else "original",
            pose=["fringe", "sway", "tuft", "earPull", "bounce", "curve"],
            foldedClearance=["lowlook", "spring"] if look.get("hairControls") else [],
            gazeTracking=False,
        )
        if role.get("blenderColor"):
            controls.update(baseColorSource="blender", viewColor=[],
                            glintProjection="baked" if role.get("atelier", {}).get("hair") else "off")
        atelier = role.get("atelier", {})
        return dict(version=item["version"], rig=look["id"], active=item["active"],
                    defaultStyle=item.get("defaultStyle", "standard"), hd=atelier.get("hd"),
                    canRefine=can_refine(atelier),
                    registry=str(reg.directory(item["character"], root=root)), followActive=item["followActive"],
                    runtime=item["files"]["runtime"]["path"], style=style, meshSpanMM=sizes,
                    frontFit=look.get("frontFit"), controls=controls,
                    staticReview=clearance.check(item, root=root))


def _column(source, style, diagnosis=None, border=False, without=None):
    """Derive each column independently, even if another column uses a different shader."""
    skip = omitted(style, without)
    source = dict(source, whiteBorder=border or style=="anime-white", withoutFit=skip)
    if style in SOURCE_VIEWS:
        require(not border, "原始材质和灰模不叠加演播室白边")
        return dict(source, style=style, pipeline="gltf", controls=dict(
            viewShape=[], viewColor=[], viewHair=[], glintProjection="off", neckUV="file",
            skinning="gltf", pose="shared-bones-and-morphs", gazeTracking=False,
            visible=["Face", "Eyes", "Lids", "Mouth"] if style.startswith("head-") else "all",
            surface=style))
    c = dict(source["controls"])
    column = dict(source, style=style, pipeline="studio", controls=c)
    baked = c.get("baseColorSource") == "blender"
    if not baked:
        c["glintProjection"] = "hair" if style == "hand-drawn" else "view"
    if style in ("anime-portrait", "anime-partial", *ILLUSTRATED):
        c["viewHair"] = ["fringe", "temples", "hairpin"]
        if style == "anime-partial":
            c["viewShape"] = []
            c["viewColor"] = [v for v in c["viewColor"] if v != "iris"]
            c["outfit"] = "neutral"
        elif style in ILLUSTRATED:
            c["viewShape"] = ["nose", "chin", "mouth", "contour", "eyes", "lids", "brows"]
        else:
            c["viewShape"] = list(dict.fromkeys([*c["viewShape"], "eyes", "lids", "mouth"]))
        c["viewColor"] = (["jawShadow"] if baked else [*c["viewColor"], "jawShadow", "skin", "lips"])
    if style in ILLUSTRATED:
        c.update(outfit="neutral", hairResponse=["fringe", "temples", "tips"],
                 hairPaint="ink", browProjection=True, glintProjection="brush+base")
        if baked:
            c["viewColor"].append("cheek")
        if style in CEL_STYLES:
            c.update(hairPaint="cel+depth-lines", glintProjection="lock-mask")
        if style == "anime-cel-fit":
            require(source.get("canRefine"), "发束线稿精修需要夜希 Fit02，并关闭高清微距材质")
            c.update(fitLayers=[k for k in FIT_LAYERS if k not in skip],
                     outfit="+".join(text for k,text in (("cloth","cel"),("seams","seams")) if k not in skip) or "neutral",
                     glintProjection="lock-mask" if "glint" in skip else "lock-mask+sweep",
                     originalSheer=["Lining", "Chiffon"], finish="base" if "finish" in skip else "gold+gem+patent",
                     turnResponse=[] if "follow" in skip else ["tips", "ears", "hairChain"])
    if diagnosis:
        column["diagnose"] = diagnosis
        if diagnosis == "face-shape":
            require(c["viewShape"], "当前风格没有启用五官修形")
            c["viewShape"] = []
            if "browProjection" in c:
                c["browProjection"] = False
        elif diagnosis == "face-color":
            require(c["viewColor"], "当前风格没有启用随角度变化的脸部配色")
            c["fixedColorView"] = "front"
            c["viewColor"] = []
        elif diagnosis == "hair-shape":
            require(c.get("viewHair"), "当前风格没有启用发束修形")
            c["viewHair"] = ["hairpin"]
            c.pop("hairResponse", None)
            if "turnResponse" in c:
                c["turnResponse"] = ["ears", "hairChain"]
        elif diagnosis == "hair-glint":
            require(c["glintProjection"] == "view" and not baked, "这一版没有可单独固定的视角高光")
            c["glintProjection"] = "front"
        elif diagnosis == "hair-gray":
            c.update(glintProjection="off", hairPaint="gray")
    return column


def _head_views(count):
    # One-based stops are also used by the renderer. They remain exact after retiming.
    angles = [(a, 0) for a in range(0, 361, 45)] + [(360, -30), (360, -60), (360, 30), (360, 0)]
    return [dict(frame=min(count, 1+round(i*count/12)), yaw=yaw, elevation=pitch)
            for i, (yaw, pitch) in enumerate(angles)]


def _gif(video, *, full_body):
    # Both columns are cut from one decoded frame, without fitting each head separately.
    dest = video.with_name(video.stem + "-front.gif")
    vf = ("[0:v]trim=end_frame=1,loop=loop=1:size=1:start=0,setpts=N/TB,"
          "crop=w=iw/2:h=ih:x=ow*n:y=0,split=2[im][colors];"
          "[colors]palettegen=reserve_transparent=0[pal];[im][pal]paletteuse[out]")
    cmd = [reg.settings().get("ffmpeg") or "ffmpeg", "-nostdin", "-v", "error", "-n",
           *([] if full_body else ["-sseof", "-0.03"]), "-i", str(video), "-filter_complex", vf, "-map", "[out]",
           "-r", "1", "-frames:v", "2", "-loop", "0", "-final_delay", "100", "-an", str(dest)]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode or not dest.is_file() or not dest.stat().st_size:
        raise ValueError(f"视频已保存 {video}，正面动图未生成 " + result.stderr.decode("utf8","replace")[-450:])
    return str(dest)


def turn(character=None, version=None, version_home=None, against=None, style=None,
         compare_style=None, diagnose=None, proportions=False, size=None, seconds=None,
         plan=False, frames=None, name=None, flip=False, background=None, out_dir=None, face_study=False,
         head_study=False, layers=None, full_body=False, continuous=False,
         white_border=None, without_fit=None, left_style=None):
    from .process import invoke
    require(all(type(v) is bool for v in (proportions, plan, flip, face_study, head_study, full_body, continuous)), "请使用布尔值")
    require(not full_body or not (face_study or head_study), "全身机位不能同时用于近景或整头检查")
    require(not continuous or (frames and not head_study), "连续演算仅用于动作抽帧")
    require(white_border in (None, "left", "right", "both"), "请选择叠加白边的栏位")
    require(left_style is None or (against and not layers and left_style in (*STYLES, "default")), "左栏风格只配合 --against 使用")
    require(not (diagnose or proportions) or not (left_style or without_fit or white_border in ("left","right")),
            "单项诊断或比例对比须保持两侧风格一致")
    if seconds is None:
        seconds = 6 if full_body else 18
    require(not head_study or not (face_study or proportions or flip), "整头检查只移动相机，不能同时选表情、比例或原位动图")
    if layers is not None:
        require(isinstance(layers, list) and 1 <= len(layers) <= 4 and
                all(x in (*SOURCE_VIEWS, "default", *STYLES) for x in layers), "请选择 1 至 4 栏有效的显示方式")
        require(style is None and compare_style is None and diagnose is None, "layers 已指定各栏，不要混用风格或诊断参数")
        require(not against or len(layers) == 1, "换模型时只选一种显示方式，两栏共用")
        require(not proportions or not layers[0].startswith("head-"), "比较头身比例需要保留身体和头发")
    require(not face_study or not (proportions or flip), "近景表情不与全身比例和原位动图混用")
    require(all(v is None or isinstance(v, str) and v.strip() for v in
                (character, version, version_home, against)), "请指定有效的角色、版本或登记目录")
    require(sum(v is not None for v in (against, compare_style, diagnose)) <= 1,
            "模型、风格和单项诊断须分开比较")
    require((style is None or style in STYLES) and (compare_style is None or compare_style in STYLES), "人物风格不可用")
    require(style is None or compare_style != style or without_fit is not None or white_border in ("left", "right"),
            "两边上色相同，请换一种风格或分项")
    require(diagnose is None or diagnose in DIAGNOSES, "未知诊断项")
    require(not (diagnose == "hair-glint" and style == "hand-drawn"), "手绘高光已经固定在发束上")
    require(not proportions or against, "比较头部比例须用 --against 指定修复前的模型")
    require(not version_home or version, "独立登记目录须明确指定 --version")
    require(int(plan) + (frames is not None) + (name is not None) <= 1, "计划、抽帧和视频只能选一项")
    kind = "model" if against else "style" if compare_style else "diagnosis" if diagnose else "single"
    if layers and not against:
        kind = "layers"
    ncols = len(layers) if kind == "layers" else (1 if kind == "single" else 2)
    require(not flip or (ncols == 2 and name), "原位动图需指定双栏视频的 --name")
    require(out_dir is None or name and isinstance(out_dir, str) and out_dir.strip(),
            "--out-dir 只适用于有 --name 的视频")
    require(name is None or isinstance(name, str) and re.fullmatch(r"[\w-]{1,74}", name), "视频名请用文字、数字或短横线")
    require(type(seconds) in (int, float) and math.isfinite(seconds) and 1 <= seconds <= 600,
            "转头时长应在 1 至 600 秒之间")
    count = round(seconds * 60)
    if frames is not None:
        require(isinstance(frames, list) and frames and all(type(n) is int and 1 <= n <= count for n in frames)
                and frames == sorted(set(frames)), f"请按递增顺序指定 1 到 {count} 的帧号")
    if size is None:
        size = [960 if ncols == 1 else 1920, 1080 if ncols <= 2 else (768 if ncols == 3 else 576)]
    require(isinstance(size, list) and len(size) == 2 and all(type(n) is int and n % 2 == 0 for n in size)
            and 320*ncols <= size[0] <= 1920 and 320 <= size[1] <= 1080
            and size[0] % (2*ncols) == 0, "每栏宽高应为偶数且至少 320，整张上限 1920×1080")
    if background is not None:
        require(isinstance(background, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", background), "背景格式为 #RRGGBB")

    root = Path(version_home).resolve(strict=True) if version_home else None
    target = reg.selection(character, version, root=root)
    default = target.get("defaultStyle", "standard")
    requested = layers or [style or "default"] + ([compare_style] if compare_style else [])
    resolved = [default if x == "default" else x for x in requested]
    require(all(x in (*STYLES, *SOURCE_VIEWS) for x in resolved), "模型默认风格不可用")
    require(not full_body or not any(x.startswith("head-") for x in resolved), "全身机位需要保留身体")
    require(white_border != "both" or ncols == 2, "双栏白边需要恰好两栏")
    style = resolved[0]
    base = reg.selection(target["character"], against) if against else target
    if against:
        require(not Path(base["files"]["runtime"]["path"]).samefile(target["files"]["runtime"]["path"]),
                "两边使用同一播放文件，无法比较模型")
        deps = (base["files"].keys() | target["files"].keys()) - {"runtime", "master"}
        mismatch = sorted(k for k in deps if base["files"].get(k) != target["files"].get(k))
        require(not mismatch, "两版表演或上色依赖不同，不能共用同一动作 " + ", ".join(mismatch))
    base_style = base.get("defaultStyle", "standard") if left_style == "default" else left_style or style
    require(base_style in (*STYLES,*SOURCE_VIEWS), "基准版本风格不可用")
    left = describe(base, base_style, None if against else root)
    note = None
    if against:
        right = describe(target, style, root)
        if not left_style and "default" in requested and style == "anime-cel-fit" and not left.get("canRefine"):
            base_style = style = "anime-cel-hair"
            note = "左版不支持 Fit02 精修，双栏共用发束线稿。要保留右栏精修，请指定 --left-style standard 或 default。"
        if proportions:
            require(any(left["meshSpanMM"][k] != right["meshSpanMM"][k] for k in ("Face", "Hair")),
                    "头部网格跨度未变，不能标为头部比例对比")
        pairs = [(left, base_style), (right, style)]
    else:
        pairs = [(left, v) for v in resolved]
        if diagnose:
            pairs.append((left, style))
    columns = []
    for i,(src,v) in enumerate(pairs):
        entry = base if against and not i else target
        choice = ((left_style or requested[0]) if against and not i else
                  requested[0 if against or diagnose else i])
        fx = entry.get("defaultEffects",{}) if choice=="default" and v==entry.get("defaultStyle") else {}
        border = white_border=="both" or (white_border=="left" and i==0) or (white_border=="right" and i==ncols-1)
        off = without_fit if i==ncols-1 and without_fit is not None else (fx.get("withoutFit") or None)
        columns.append(_column(src,v,diagnose if i==1 else None,border or fx.get("whiteBorder",False),off))
    signatures = {(c["version"], c["style"], c["whiteBorder"], tuple(c["withoutFit"]), c.get("diagnose")) for c in columns}
    require(against or len(signatures) == len(columns), "两边上色相同，请换一种风格或分项")
    if background is None:
        background = "#94cebe" if any(c["whiteBorder"] for c in columns) else "#f3f2fa"
    spec = dict(kind=kind, columns=columns, proportions=proportions, size=size, fps=60, count=count,
                background=background, seconds=count/60, stages=["front", "turn", "orbit"],
                orbitPose="held", orbitStartFrame=math.ceil(count*9.88/18)+1)
    if note:
        spec["styleNotice"] = note
    if continuous:
        spec["continuous"] = True
    if full_body:
        spec.update(fullBody=True, stages=["front", "turn-right", "turn-left", "front"],
                    orbitPose=None, orbitStartFrame=None)
    if face_study:
        spec.update(faceStudy=True, stages=["front", "turn", "nod", "mouth"], orbitPose=None,
                    orbitStartFrame=None)
    if head_study:
        spec.update(headStudy=True, stages=["orbit", "below", "above"], orbitStartFrame=1,
                    orbitPose="neutral", cameraStops=_head_views(count))
    if out_dir:
        dest = Path(out_dir).resolve()
        require(not dest.exists() or dest.is_dir(), "视频输出位置须为目录")
        spec["outputDir"] = str(dest)
    if name is None and frames is None:
        return dict(plan=spec, rendered=False)
    if against:
        clearance.require_motion(target, root=root)
    # The recorder needs a Studio style, but the turn worker draws the explicit
    # per-column pipelines. Never register a debug view as a production preset.
    recorder_style = next((c["style"] for c in columns if c["pipeline"] == "studio"), "standard")
    args = ["--size", "x".join(map(str, size)), "--background", background, "--style", recorder_style]
    args += (["--frames", ",".join(map(str,frames))] if frames else ["--format", "capture60", "--name", name])
    result = invoke("turn", base, args, turn=spec, other=target if against else None, root=root)
    if flip:
        result["flip"] = _gif(Path(result["encode"]["files"][0]["path"]), full_body=proportions or full_body)
    return dict(plan=spec, rendered=True, **result)
