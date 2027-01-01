"""Form3D hair operations. Only the project owns revisions and proposals."""

import base64
import io
import json
import os
import subprocess
from pathlib import Path

from ..serialization import b64

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "artifacts"


def leaf(value):
    import re

    if (
        not isinstance(value, str)
        or not re.fullmatch(r"[\w-][\w.\-]*", value)
        or value.endswith(".")
    ):
        raise ValueError("请指定单个名称，不带目录")
    return value


# The same contract drives command-line discovery and in-process requests.
ACTION_FIELDS = {
    "schema": "",
    "analyze-head": "blend head eye context",
    "trace-reference": "image guide out",
    "atlas": "image guide out",
    "create": "recipe blend head eye context independent",
    "bind": "lock npz blend object rows guide group radius head eye",
    "inspect": "revision plan lock full stage",
    "sheet": "revision plan lock out",
    "probe": "revision plan only mode views size pixel lock at",
    "edit": "revision change plan blend flow flank",
    "solve": "revision plan lock knots range preserve limit_mm allow_shorten strength max_peak_deg",
    "fit-head": "revision plan mode limit_mm",
    "check": "revision plan full lock",
    "apply": "plan revision",
    "history": "",
    "restore": "revision to",
    "build": "revision plan out mode only",
    "preview": "revision plan out mode views turntable size samples only stage clay compare references",
    "audit": "revision plan only mode",
}
ACTIONS = tuple(ACTION_FIELDS)
VIEWS = (
    "front",
    "three",
    "side",
    "back",
    "rear-three",
    "left",
    "top",
    "three-left",
    "rear-three-left",
)
MODES = ("solid", "cards", "fibers", "hybrid", "hairmesh")


def arguments(s):
    s.add_argument("action", choices=ACTIONS)
    s.add_argument("--design", default="main", type=leaf, help="发型文档名")
    s.add_argument("--recipe", help="配方或完整发型 JSON 文件")
    s.add_argument("--independent", action="store_true", help="从独立配方开始，不读取绑定、旧工程和导向线")
    s.add_argument("--change", help="JSON Merge Patch 文件或内联 JSON")
    s.add_argument(
        "--revision", type=int, help="读指定版本，写入时用于防止覆盖过期版本"
    )
    s.add_argument("--to", type=int, help="作为新版本恢复的历史版本")
    s.add_argument("--plan", type=leaf, help="提案名称或旧稿名")
    s.add_argument("--lock", help="发束 ID")
    s.add_argument(
        "--blend", help="头模或已有发束的 .blend 路径，edit 时读取面板修改的发型"
    )
    s.add_argument("--head", help="独立头部网格名")
    s.add_argument("--eye", action="append", default=[], help="眼睛对象，可重复")
    s.add_argument(
        "--context", action="append", help="要链接到新发型的头部和配饰集合，可重复"
    )
    s.add_argument("--object", help="绑定的 CURVES、CURVE 或 MESH 对象名")
    s.add_argument("--guide", help="绑定网格的导向线对象，或分析原画的 JSON 参数")
    s.add_argument("--image", help="发型参考图或 atlas 线稿目录")
    s.add_argument(
        "--flow",
        help="trace-reference 或 atlas 导出的走向文档。使用 atlas 时通过 --change 指定发束对应关系",
    )
    s.add_argument("--flank", help="配合 --flow 读取斜后方的侧发走向文档")
    s.add_argument("--group", help="网格绑定权重顶点组")
    s.add_argument("--radius", type=float, help="网格绑定空间影响半径 mm")
    s.add_argument("--npz", help="导入以发束名称为键、坐标为 mm 的 npz")
    s.add_argument("--rows", help="选择发丝行，零起点半开区间，例如 206:265,414:456")
    s.add_argument("--knots", type=int, nargs=2, help="首尾采样点编号，含两端")
    s.add_argument("--range", type=float, nargs=2, help="区段的起止弧长比例")
    s.add_argument("--preserve", choices=("front", "side", "top"), help="锁定正交投影")
    s.add_argument("--limit-mm", type=float, help="单次求解的最大位移")
    s.add_argument("--allow-shorten", action="store_true", help="解除区段平均长度约束")
    s.add_argument("--strength", type=float)
    s.add_argument("--max-peak-deg", type=float, help="三维最差局部折角硬上限")
    s.add_argument("--out", help="新输出路径")
    s.add_argument("--mode", choices=MODES, help="实体、发片、发丝、混合或本机 HairMesh 插件")
    s.add_argument("--clay", action="store_true", help="预览时仅将生成的发束换成灰模")
    s.add_argument("--compare", action="store_true", help="同一几何和相机输出上色、灰模及并排对比图")
    s.add_argument("--references", help="对照图的机位、图片与来源 JSON 文件或内联对象")
    s.add_argument(
        "--stage",
        choices=("cut", "straight", "styled", "primary"),
        help="直束裁片、头上顺垂、完成造型、主束检查",
    )
    s.add_argument("--views", nargs="+", choices=VIEWS)
    s.add_argument("--turntable", type=int, help="均匀环绕静帧数")
    s.add_argument("--size", type=int)
    s.add_argument("--pixel", type=int, nargs=2, help="预览像素坐标，左上为原点")
    s.add_argument(
        "--at", type=float, help="发根到发尾的弧长比例，与 --lock 一起投影定位"
    )
    s.add_argument("--samples", type=int)
    s.add_argument("--only", nargs="+", help="只输出选中的发束")
    s.add_argument(
        "--full", action="store_true", help="inspect 返回文档；check 返回逐束测量"
    )


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def read(path):
    return Path(path).read_bytes().decode("utf-8-sig")


def payload(src):
    obj = json.loads(src if src.lstrip().startswith("{") else read(src))
    if not isinstance(obj, dict):
        raise ValueError("需要 JSON 对象")
    return obj


def store(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as f:
        f.write(encode(value))


def bridge(blender, folder, job, source=None):
    exe = blender()
    tmp = WORK / ".temp"
    tmp.mkdir(exist_ok=True, parents=True)
    cmd = [
        str(exe),
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        "--python-exit-code",
        "1",
    ]
    if source:
        path = Path(source).resolve(strict=True)
        if path.suffix.lower() != ".blend":
            raise ValueError("需要 Blender 文件")
        cmd.append(str(path))
    cmd += ["--python", str(Path(__file__).with_name("bridge.py"))]
    env = dict(
        os.environ,
        TEMP=str(tmp),
        TMP=str(tmp),
        TMPDIR=str(tmp),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
    )
    proc = subprocess.run(
        cmd,
        input=encode(job).encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        cwd=folder if folder.is_dir() else ROOT,
        env=env,
    )
    output = proc.stdout.decode("utf-8", errors="replace")
    rows = [
        x.removeprefix("FORM3D_HAIR ")
        for x in output.splitlines()
        if x.startswith("FORM3D_HAIR ")
    ]
    if proc.returncode or len(rows) != 1:
        raise RuntimeError(output[-1800:])
    result = json.loads(rows[0])
    if "failure" in result:
        code = result["failure"]
        raise {
            "ValueError": ValueError,
            "FileExistsError": FileExistsError,
            "FileNotFoundError": FileNotFoundError,
        }.get(code, RuntimeError)(result["message"])
    return result


def selected(rows, n):
    if not rows:
        return list(range(n))
    out = []
    for token in rows.split(","):
        a, b = map(int, token.split(":"))
        if not 0 <= a < b <= n:
            raise ValueError(f"选择行越界 {a}:{b}，共有 {n} 条")
        out.extend(range(a, b))
    if len(set(out)) != len(out):
        raise ValueError("发丝选择范围重叠")
    return out


def options(a):
    # Reject accidental no-ops on the shared parser.
    if a.mode == "hairmesh" and a.action not in ("build", "preview", "audit"):
        raise ValueError("HairMesh 仅用于 build、preview 和 audit")
    if a.references and not a.compare:
        raise ValueError("references 需要同时指定 compare")
    if a.compare and (a.clay or a.turntable is not None):
        raise ValueError("compare 包含灰模，用 views 指定对照视角，不能与 clay 或 turntable 同用")
    valid = set("command project action design".split())
    valid.update(ACTION_FIELDS[a.action].split())
    unused = [
        k
        for k, v in vars(a).items()
        if k not in valid and v is not None and v is not False and v != []
    ]
    if unused:
        raise ValueError(f"{a.action} 不接受参数 {unused}")


def versions(home):
    return sorted(home.glob("r[0-9][0-9][0-9][0-9][0-9][0-9].json"))


def read_design(home, revision=None, plan=None):
    """Read an immutable version or a proposal without creating any files."""
    if revision is None:
        saved = versions(home)
        if not saved:
            raise FileNotFoundError(f"发型不存在 {home}")
        revision = int(saved[-1].stem[1:])
    if type(revision) != int or not 1 <= revision <= 999999:
        raise ValueError("请指定有效的版本号")
    spec = json.loads(read(home / f"r{revision:06d}.json"))["spec"]
    if plan is not None:
        candidate = json.loads(read(home / "plans" / (leaf(plan) + ".json")))
        if candidate["base"] != revision or candidate.get("design") != home.name:
            raise FileExistsError("提案和版本不对应")
        if any(spec.get(k) != candidate["spec"].get(k) for k in ("binding", "context")):
            raise ValueError("提案数据来源不匹配")
        spec = candidate["spec"]
    return with_samples(spec, home)


def with_samples(spec, home):
    # Old designs stored binding samples next to the revision on disk.
    if "binding" in spec and "samples_npz" not in spec["binding"]:
        data = (home / "source.npz").read_bytes()
        return dict(
            spec,
            binding=dict(
                spec["binding"], samples_npz=b64(data)
            ),
        )
    return spec


def assets(a, blender):
    """Operations on input assets that do not require a scene."""
    from .recipes import BANGS, DEFAULTS, OPTIONS, STYLES

    action = a.action
    home = Path.cwd()
    if action == "atlas":
        if not a.image or not a.guide or not a.out or not a.out.endswith(".json"):
            raise ValueError(
                "需要 --image 线稿目录 --guide 标注文件 --out 新文件名.json"
            )
        from .atlas import compile_atlas, render

        dst = home / a.out
        page = dst.with_suffix(".html")
        if page.exists():
            raise FileExistsError(page)
        data = compile_atlas(Path(a.image).resolve(), payload(a.guide), page.parent)
        html = render(data)
        store(dst, data)
        with page.open("x", encoding="utf8") as f:
            f.write(html)
        return dict(
            file=str(dst),
            page=str(page),
            matches=data.get("matches", {}),
            views=[
                dict(
                    view=v["name"],
                    paths=len(v["locks"]),
                    visible_runs=sum(len(lock["visible"]) for lock in v["locks"].values()),
                    root_not_seen=[k for k,lock in v["locks"].items() if not lock.get("root")],
                    contacts=len(v["contacts"]),
                    unresolved=sum(c["over"] is None for c in v["contacts"]),
                )
                for v in data["views"]
            ],
        )
    if action == "trace-reference":
        if not a.image or not a.guide or not a.out or not a.out.endswith(".json"):
            raise ValueError("需要 --image 参考图 --guide 分析参数 --out 新文件名.json")
        try:
            from .tracing import analyze
        except ModuleNotFoundError as exc:
            raise ValueError(f"读取原画需要 Pillow 和 SciPy。{exc}") from exc
        from .trace_view import render as trace_view

        dst = home / a.out
        page = dst.with_suffix(".html")
        if page.exists():
            raise FileExistsError(page)
        if "part_px" not in (guide := payload(a.guide)):
            raise ValueError("请在 --guide 中标记分发点 part_px")
        source = Path(a.image).resolve()
        data = analyze(source, guide)
        html = trace_view(source, page, data)
        data.pop("_outline", None)
        store(dst, data)
        with page.open("x", encoding="utf8") as f:
            f.write(html)
        return dict(
            file=str(dst),
            page=str(page),
            tracks=list(data["tracks"]),
            crossings=data["crossings"],
            bundles=list(data["bundles"]),
        )
    if action == "schema":
        from .dressing import DEFAULTS as DRESS
        from .layered import FINISH, PARAMS

        return dict(
            format=1,
            actions=ACTIONS,
            modes=MODES,
            views=VIEWS,
            recipe=DEFAULTS,
            styles=STYLES,
            bangs=BANGS,
            lock_fields=sorted(OPTIONS),
            layered=PARAMS,
            finish=FINISH,
            dress=DRESS,
            stages=["cut", "straight", "styled", "primary"],
            mount_fields=["x_mm", "z_mm", "gap_mm", "tilt_deg"],
            rules=["eye", "gap", "cover", "clearance"],
            units="mm",
            axis="Z up, -Y front",
            guide=str(Path(__file__).parents[1] / "HAIR.md"),
        )

    if action == "analyze-head":
        return prepare(a, blender)
    raise ValueError(action)


def prepare(a, blender):
    """Measure a head or assemble a new source, including any original samples."""
    import numpy as np

    from .engine import document, merge
    from .recipes import DEFAULTS

    folder = Path.cwd()
    action = a.action
    if (a.head or a.eye or a.context or action == "analyze-head") and not (
        a.blend and a.head
    ):
        raise ValueError("测量需要 --blend 和 --head")
    if a.blend and action == "create" and not a.head:
        raise ValueError("请用 --head 指定头部网格")
    source = str(Path(a.blend).resolve(strict=True)) if a.blend else None
    if action == "bind":
        if not a.lock or bool(source) == bool(a.npz):
            raise ValueError("bind 需要 --lock 和 --blend 或 --npz 二选一")
        if source and not a.object:
            raise ValueError("--blend 绑定需要 --object")
        if a.npz and any([a.object, a.guide, a.group, a.radius]):
            raise ValueError("npz 仅支持 --rows 选取发丝")
    info = {}
    if source:
        info = bridge(
            blender,
            folder,
            dict(
                action=action,
                head=a.head,
                eyes=a.eye,
                collection=a.context,
                object=a.object,
                guide=a.guide,
                group=a.group,
                radius=a.radius,
                rows=a.rows,
            ),
            source,
        )
        if action == "analyze-head":
            return info
    raw = payload(a.recipe) if a.recipe else {}
    if raw and set(raw) <= set(DEFAULTS):
        raw = {"recipe": raw}
    if "context" in raw or "binding" in raw:
        raise ValueError("请通过 --blend / bind 建立数据来源")
    spec = document(raw)
    if "head" in info:
        spec["head"] = merge(info["head"], raw.get("head", {}))
        spec["context"] = dict(
            source=source, object=a.head, collection=a.context, eyes=a.eye
        )
    data = None
    if action == "bind":
        spec["recipe"] = {"style": "custom"}
        if source:
            data = np.load(
                io.BytesIO(base64.b64decode(info["paths"])), allow_pickle=False
            )
            binding = dict(info["binding"], source=source)
        else:
            with np.load(a.npz, allow_pickle=False) as file:
                paths = file[a.lock]
                ids = selected(a.rows, len(paths))
                data = paths[ids].astype(float)
            binding = dict(kind="NPZ", source=str(Path(a.npz).resolve()), indices=ids)
        spec["binding"] = dict(binding, id=a.lock, has_head=bool(a.head))

    if data is not None:
        encoded = io.BytesIO()
        np.savez_compressed(encoded, paths=data)
        spec["binding"]["samples_npz"] = b64(encoded.getvalue())
    return spec


def revise(a, blender, original, rev):
    """Return a candidate recipe. The caller saves it with the scene revisions."""
    from .engine import edit_recipe, merge

    folder = Path.cwd()
    action = a.action
    fit = None
    if action == "fit-head":
        if not original.get("context") or original.get("binding") or a.mode == "fibers":
            raise ValueError("fit-head 需要关联头模的实体或发片设计")
        from .parameters import finite

        limit = finite(
            12.0 if a.limit_mm is None else a.limit_mm, "limit_mm", 0.01, 100
        )
        fit = bridge(
            blender,
            folder,
            dict(action=action, spec=original, limit=limit, mode=a.mode or "hybrid"),
        )
        if not fit["ok"]:
            return None, fit
        spec = merge(original, {"locks": fit["updates"]})
    elif action == "edit":
        if a.flank and not a.flow:
            raise ValueError("--flank 需要同时指定 --flow")
        if bool(a.change or a.flow) == bool(a.blend):
            raise ValueError(
                "edit 需要 --change、--flow 或 --blend，工程不能与前两者混用"
            )
        if a.blend:
            data = bridge(blender, folder, dict(action="read-document"), a.blend)
            if data["revision"] != rev or (
                data.get("design") and data["design"] != a.design
            ):
                raise FileExistsError("工程与当前发型文档或版本不对应")
            spec = data["spec"]
            if any(
                spec.get(k) != original.get(k) for k in ("format", "context", "binding")
            ):
                raise ValueError("文件绑定与发型来源不对应")
        else:
            change = payload(a.change) if a.change else {}
            base = original
            if a.flow:
                from .bundles import compile_flow

                source = payload(a.flow)
                base = merge(original, {"recipe": {"dress": {"flow": None}}})
                if source.get("format") == "hairlab.atlas.1":
                    from .atlas_flow import compile_atlas

                    if a.flank or "atlas" not in change:
                        raise ValueError(
                            "五视图需要 --change 中的 atlas 对应关系，无需另附 --flank"
                        )
                    base["recipe"]["dress"]["flow"] = compile_atlas(
                        source, change.pop("atlas")
                    )
                else:
                    base["recipe"]["dress"]["flow"] = compile_flow(
                        source, payload(a.flank) if a.flank else None
                    )
            if {"format", "binding", "context"} & set(change):
                raise ValueError("版本、原始绑定及来源不可变")
            spec = edit_recipe(base, change)
    elif action == "solve":
        if not a.lock:
            raise ValueError("solve 需要 --lock")
        op = {
            k: v
            for k, v in vars(a).items()
            if k
            in (
                "lock",
                "knots",
                "range",
                "preserve",
                "strength",
                "limit_mm",
                "max_peak_deg",
            )
            and v is not None
        }
        op["length"] = not a.allow_shorten
        spec = dict(original, solves=original["solves"] + [op])

    else:
        raise ValueError(action)
    return spec, fit


def evaluate(model, a, blender, rev, *, folder, home):
    """Inspect or render an in-memory design. No revision store is required."""
    import numpy as np

    action, spec = a.action, model.spec
    if a.stage in ("cut", "straight") and not model.cuts:
        raise ValueError("直束阶段需要 recipe.dress")
    if a.only and any(k not in model.locks for k in a.only):
        raise ValueError("--only 包含未找到的发束")
    if a.stage == "primary":
        if action != "preview" or a.only or not model.cfg["dress"].get("flow"):
            raise ValueError("primary 需要已读取走向的完整发型，仅供 preview 使用")
        result = dict(layer_checks=model.layer_checks)
    else:
        result = model.stage_summary(a.stage or "styled", a.only)
    if action == "inspect":
        result["locks"] = list(model.locks)
        result["recipe"] = model.cfg
        if a.full:
            result["spec"] = spec
        if a.lock:
            result["lock"] = model.unpack(a.lock, a.stage or "styled")
            if a.stage not in ("cut", "straight"):
                result["metrics"] = model.metrics[a.lock]
            result["controls"] = {
                k: v.tolist() if isinstance(v, np.ndarray) else v
                for k, v in model.definitions[a.lock].items()
                if k != "points"
            }
    elif action == "check":
        if a.full or a.lock:
            result = model.check(a.lock)
    elif action == "sheet":
        if not a.lock:
            raise ValueError("sheet 需要 --lock")
        result = model.unpack(a.lock)
        if a.out:
            from .sheet import write

            result = write(home / a.out, model, a.lock)
    elif action in ("build", "preview", "probe", "audit"):
        mode = a.mode or "hybrid"
        binding = spec.get("binding", {})
        if binding and (mode == "hairmesh" or a.clay or a.compare):
            raise ValueError("已有发丝绑定不支持 HairMesh 转换或灰模换色，请使用独立发束配方")
        if mode == "hairmesh" and a.stage not in (None, "styled"):
            raise ValueError("HairMesh 只转换最终造型，分层检查请用 only 选择发束")
        src = (
            binding.get("source")
            if binding.get("kind") in ("MESH", "CURVE", "CURVES")
            else None
        )
        if src and (a.mode or a.only):
            raise ValueError("绑定保留原模型及其材质，不能指定输出模式或部分输出")
        if action == "probe":
            if binding or mode == "fibers":
                raise ValueError("probe 支持由配方生成的实体、混合或发片")
            if not 64 <= (a.size if a.size is not None else 700) <= 4096:
                raise ValueError("size 64～4096")
            if a.pixel:
                if (
                    a.lock
                    or a.at is not None
                    or not all(0 <= x < (a.size or 700) for x in a.pixel)
                ):
                    raise ValueError(
                        "请使用有效的 --pixel 坐标，不与 --lock 和 --at 混用"
                    )
            else:
                if (
                    a.lock not in (a.only or model.locks)
                    or a.at is None
                    or not 0 <= a.at <= 1
                ):
                    raise ValueError("请提供 --pixel X Y，或 --lock ID --at 0.8")
        if action == "build":
            model.require_valid()
            if not a.out or Path(a.out).suffix.lower() != ".blend":
                raise ValueError("build 需要 --out 新文件名.blend")
        if action == "preview":
            if not a.out or Path(a.out).suffix.lower() != ".png":
                raise ValueError("preview 需要 --out 新文件名.png")
            if a.turntable is not None and (a.views or not 2 <= a.turntable <= 72):
                raise ValueError("指定 2～72 个环绕机位或 --views")
            if (
                not 64 <= (a.size if a.size is not None else 700) <= 4096
                or not 1 <= (a.samples if a.samples is not None else 8) <= 1024
            ):
                raise ValueError("size 64～4096，samples 1～1024")
        out = home / a.out if a.out else None
        if out and out.exists():
            raise FileExistsError(out)
        views = (
            [i * 360 / a.turntable for i in range(a.turntable)]
            if a.turntable
            else (a.views or ["front", "three", "side", "back"])
        )
        if a.stage == "cut" and not a.views and not a.turntable:
            views = ["front"]
        if a.compare:
            from .comparison import references, sheet
            refs = references(views, payload(a.references) if a.references else {})
        output = bridge(
            blender,
            folder,
            dict(
                action=action,
                spec=spec,
                revision=rev,
                design=a.design,
                mode=mode,
                clay=a.clay,
                compare=a.compare,
                stage=a.stage or "styled",
                only=a.only,
                views=views,
                pixel=a.pixel,
                lock=a.lock,
                at=a.at,
                out=str(out) if out else None,
                size=a.size or 700,
                samples=a.samples or 8,
            ),
            src,
        )
        if a.compare:
            sheet(out, output, refs, rev, mode, a.size or 700)
            output.update(comparison=str(out), references=refs)
        result.update(output)
    else:
        raise ValueError(f"不支持的发型检查或输出 {action}")
    return result
