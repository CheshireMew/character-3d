"""Versioned, project-local character references. Image generation stays with the caller."""
from html import escape
import json
import math
from pathlib import Path
import shutil
from uuid import uuid4

from commands import DependencyError


ROLES = {
    "body.front": (),
    "body.side": ("body.front",),
    "body.back": ("body.front",),
    "head.front": ("body.front",),
    "head.side": ("body.front", "head.front", "body.side"),
    "head.back": ("body.front", "head.front", "body.back"),
}
SOURCES = {"source": "角色原画", "head_source": "头部原画"}
BASE = "reference-set"


def title(role, side):
    if role in SOURCES:
        return SOURCES[role]
    part, angle = role.split(".")
    return ("全身" if part == "body" else "高清头部") + {
        "front": "正面", "side": "左侧面" if side == "left" else "右侧面", "back": "背面"
    }[angle]


def empty():
    return dict(revision=0, side="right", identity="", avoid="", sources={}, views={},
                rules={}, candidates={}, retired={}, seal="")


def load(folder, revision=None):
    root = folder / BASE
    path = root / "index.json"
    if revision is not None:
        path = root / "history" / f"{revision:05}.json"
    elif not path.exists():
        return empty()
    return json.loads(path.read_text(encoding="utf-8"))


def check_fields(obj, valid):
    if not isinstance(obj, dict):
        raise ValueError("需要 JSON 对象")
    if set(obj) - set(valid):
        raise ValueError(f"未知字段或图位 {sorted(set(obj) - set(valid))}")


def note(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("请填写非空文字说明")
    return value.strip()


def stamp(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def intact(root, item):
    path = root / item["path"]
    return path.is_file() and stamp(path) == item["stamp"]


def inspect_image(path):
    try:
        from PIL import Image
    except ImportError as exc:
        raise DependencyError("首次登记图片需要宿主 Python 的 Pillow") from exc
    try:
        with Image.open(path) as image:
            if image.format not in {"PNG", "JPEG", "WEBP"} or getattr(image, "is_animated", False):
                raise ValueError("请提供单张 PNG、JPEG 或 WebP 原图")
            size, ext = list(image.size), image.format.lower()
            image.verify()
            return size, ext
    except (OSError, SyntaxError) as exc:
        raise ValueError(f"无法读取原图 {path}") from exc


def prepare(root, data, copies, role, filename):
    src = Path(note(filename)).expanduser()
    if not src.is_absolute():
        raise ValueError(f"请使用原图绝对路径 {src}")
    src = src.resolve(strict=True)
    if src.parent == root / "images":
        # Restoring a versioned file must preserve its path, origin and original inputs.
        for path in sorted((root / "history").glob("*.json"), reverse=True):
            old = json.loads(path.read_text(encoding="utf-8"))
            for group in ("views", "sources", "candidates"):
                for key, item in old[group].items():
                    if root / item["path"] != src:
                        continue
                    if not intact(root, item):
                        raise ValueError("历史图片在登记后有变动，请从原始来源恢复")
                    if key in ROLES and role in ROLES:
                        if key != role:
                            raise ValueError(f"不能把 {key} 的历史文件当成 {role} 使用")
                        return {k: v for k, v in item.items() if k not in ("review", "reviewed", "stale", "against")}
                    return {k: item[k] for k in ("path", "size", "stamp", "from")}
        raise ValueError("未找到图片的历史清单，请从原始来源登记")
    size, ext = inspect_image(src)
    n = list(ROLES).index(role) + 1 if role in ROLES else 0
    name = f'{n:02}_{title(role, data["side"])}_v{data["revision"]:05}.{ext}'
    rel = f"images/{name}"
    if (root / rel).exists():
        rel = f"images/{uuid4().hex[:8]}_{name}"
    image = {"path": rel, "size": size, "stamp": stamp(src), "from": str(src)}
    copies.append((src, image))
    return image


def marks(values, height, body):
    check_fields(values, ["crown", "chin", "eyes", "mouth", "ears"] +
                 (["sole", "shoulder", "waist", "knee"] if body else []))
    if not values:
        return {}
    if any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= height for v in values.values()):
        raise ValueError("标志点须为图内从上往下量的 y 像素坐标")
    if not ("crown" in values and "chin" in values and values["crown"] < values["chin"]):
        raise ValueError("测量需要同一口径的头顶 crown 和下巴 chin")
    for key in ("eyes", "mouth", "ears"):
        if key in values and not values["crown"] < values[key] < values["chin"]:
            raise ValueError(f"{key} 应在头顶和下巴之间")
    seq = [values[k] for k in ("chin", "shoulder", "waist", "knee", "sole") if k in values]
    if any(a >= b for a, b in zip(seq, seq[1:])):
        raise ValueError("请核对身体标志点的次序")
    return values


def compare(views):
    """Measure only shared, observed landmarks. No invented coordinates for occluded features."""
    checks = []
    for role, row in views.items():
        cur = row.get("marks", {})
        if not cur:
            continue
        part, angle = role.split(".")
        targets = []
        if angle != "front":
            targets.append(part + ".front")
        if part == "head":
            targets.append("body." + angle)
        for other in targets:
            ref = views.get(other, {}).get("marks", {})
            if not ref:
                continue
            for end, keys, limit in (("sole", ("chin", "shoulder", "waist", "knee"), .02),
                                      ("chin", ("eyes", "mouth", "ears"), .035)):
                if end not in ref or end not in cur:
                    continue
                for key in keys:
                    if key not in ref or key not in cur:
                        continue
                    def ratio(m):
                        return (m[key] - m["crown"]) / (m[end] - m["crown"])
                    delta = ratio(cur) - ratio(ref)
                    checks.append(dict(view=role, against=other, feature=key, unit=end,
                                       delta=round(delta, 5), flag=abs(delta) > limit, limit=limit))
    return checks


def inputs(data, role):
    refs = {}
    for k, item in data["sources"].items():
        if k == "source" or role.startswith("head."):
            refs[k] = item["path"]
    for k in ROLES[role]:
        if k in data["views"]:
            refs[k] = data["views"][k]["path"]
    return refs


def prompt(data, role):
    what = title(role, data["side"])
    if role.endswith(".side"):
        what += "，从角色自身这一侧观察，严格 90°"
    framing = ("头部占满画幅，保留完整发顶、饰件、下巴及一小段颈部，长发自然延出画外。"
               "保留脸型、五官间距、眼神、发缝和发饰落点。"
               if role.startswith("head.") else
               "自然直立，保持同一站姿、头身比、服装层次和发长，手指、鞋底与所有配件完整入画。")
    base = "按原画和已选参考保持同一角色。" if inputs(data, role) else ""
    rules = " ".join(data["rules"][key] for key in (*ROLES[role], role) if key in data["rules"])
    return (f"{base}只画一张{what}，正交平视，纯浅灰背景，均匀柔光，无文字。"
            f"{framing}左右按角色自身，保留真实遮挡。{data['identity']}"
            + (" 避免" + data["avoid"] if data["avoid"] else "")
            + (" 按以下更正处理可见部位。" + rules if rules else ""))


def status(folder, data):
    root = folder / BASE
    src = {k: dict(item, file=str(root / item["path"]), intact=intact(root, item))
           for k, item in data["sources"].items()}
    views, jobs, accepted = {}, [], {}
    for role, deps in ROLES.items():
        item = data["views"].get(role)
        candidate = data["candidates"].get(role)
        refs = inputs(data, role)
        blocked = [k for k in deps if k not in accepted] + [k for k in src if k in refs and not src[k]["intact"]]
        why = ""
        if item:
            if not intact(root, item):
                why = "文件缺失或在登记后发生变化"
            elif item.get("stale") or item["against"] != refs:
                why = item.get("stale") or "依据已变"
            elif blocked:
                why = "上游图位待复查"
            else:
                accepted[role] = item
        label = title(role, data["side"])
        record = dict(label=label, state=("stale" if why else "selected" if item else "missing"),
                      reason=why, blocked=blocked)
        if item:
            record.update(item, file=str(root / item["path"]))
        if candidate:
            record["candidate"] = dict(candidate, file=str(root / candidate["path"]), intact=intact(root, candidate))
        views[role] = record
        if blocked or (role in accepted and not candidate):
            continue
        task = "review" if candidate else "recheck" if why else "prepare"
        if not refs and not data["identity"] and not item and not candidate:
            task = "identify"
        jobs.append(dict(view=role, action=task, label=label, prompt=prompt(data, role),
                         inputs={k: str(root / p) for k, p in refs.items()}))
    checks = compare(accepted)
    complete = len(accepted) == len(ROLES)
    ready = complete and bool(data["seal"])
    return dict(revision=data["revision"], manifest=str(root / "index.json"), board=str(root / "index.html"),
                rules=data["rules"], historical=False,
                side=data["side"], identity=data["identity"], avoid=data["avoid"], sources=src,
                views=views, jobs=jobs, checks=checks, complete=complete, ready=ready,
                seal=data["seal"], exceptions=data.get("exceptions", ""), retired=data["retired"],
                files={k: views[k]["file"] for k in ROLES} if ready else {})


def invalidate(data, role, reason):
    for key, item in data["views"].items():
        if key == role or role in ROLES[key]:
            item["stale"] = reason


def update(folder, change, *, initial=False):
    check_fields(change, ["revision", "side", "identity", "avoid", *SOURCES, "views", "rules",
                          "invalidate", "reject", "seal", "exceptions"])
    root = folder / BASE
    data = load(folder)
    old = data["revision"]
    if not initial and (type(change.get("revision")) is not int or change["revision"] != old):
        raise FileExistsError(f"请先读 refs，按当前 revision {old} 更新")
    if initial and change.get("revision", 0) != 0:
        raise ValueError("初次登记请使用 revision 0")
    if not initial and not set(change) - {"revision"}:
        raise ValueError("没有指定变更")
    for key in ("views", "invalidate", "reject", "rules"):
        check_fields(change.get(key, {}), ROLES)
    data["revision"] = 0 if initial and not change else old + 1
    copies = []
    changed = False
    for key in ("identity", "avoid", "side"):
        if key not in change or change[key] == data[key]:
            continue
        if key == "side" and change[key] not in ("left", "right"):
            raise ValueError("side 使用角色自身的 left 或 right")
        data[key] = note(change[key]) if change[key] != "" else ""
        changed = True
        if key == "side":
            invalidate(data, "body.side", "指定侧面已变，请核对朝向")
        else:
            invalidate(data, "body.front", "角色设定或排除项已变")
    for key in SOURCES:
        if key in change:
            if change[key] is None:
                data["sources"].pop(key, None)
            else:
                front = "head.front" if key == "head_source" else "body.front"
                edit = change.get("views", {}).get(front)
                shared = isinstance(edit, dict) and edit.get("file") == change[key]
                data["sources"][key] = prepare(root, data, copies, front if shared else key, change[key])
            invalidate(data, "body.front" if key == "source" else "head.front", title(key, "") + "已变")
            changed = True
    for role, rule in change.get("rules", {}).items():
        if rule == data["rules"].get(role):
            continue
        if rule is None:
            data["rules"].pop(role, None)
        else:
            data["rules"][role] = note(rule)
        invalidate(data, role, f"{role} 的局部要求已变")
        changed = True
    for role, reason in change.get("invalidate", {}).items():
        if role not in data["views"]:
            raise ValueError(f"{role} 尚未选用")
        invalidate(data, role, note(reason))
        changed = True
    for role, reason in change.get("reject", {}).items():
        if role not in data["candidates"]:
            raise ValueError(f"{role} 没有待审候选")
        data["retired"][role] = dict(path=data["candidates"].pop(role)["path"], reason=note(reason))

    for role in ROLES:
        if role not in change.get("views", {}):
            continue
        edit = change["views"][role]
        check_fields(edit, ["file", "origin", "review", "marks", "inferred", "resolution_note"])
        active = data["views"].get(role)
        if "file" in edit:
            if role in data["candidates"]:
                raise ValueError(f"{role} 仍有候选，请先复核或用 reject 记录不用的原因")
            if edit.get("origin") not in ("original", "crop", "generated"):
                raise ValueError(f"{role} 请注明 origin 为 original、crop 或 generated")
            source = {"body.front": "source", "head.front": "head_source"}.get(role)
            if source and source in change and change[source] == edit["file"] and change[source]:
                shared = data["sources"][source]
                item = {k: shared[k] for k in ("path", "size", "stamp", "from")}
            else:
                item = prepare(root, data, copies, role, edit["file"])
            if "origin" in item:
                if item["origin"] != edit["origin"]:
                    raise ValueError(f"{role} 请保留历史文件的原始来源 {item['origin']}")
            else:
                item.update(origin=edit["origin"], registered=data["revision"], context=inputs(data, role),
                            side=data["side"] if role.endswith(".side") else None)
            data["candidates"][role] = item
        else:
            item = data["candidates"].get(role) or active
            if not item or not intact(root, item):
                raise ValueError(f"{role} 需要提供有效图片")
            if "origin" in edit or "review" not in edit:
                raise ValueError(f"{role} 复核已有图需要 review，不能改写来源")
        for key in ("inferred", "resolution_note"):
            if key in edit:
                item[key] = note(edit[key])
        if "marks" in edit:
            item["marks"] = marks(edit["marks"], item["size"][1], role.startswith("body."))
        if "review" not in edit:
            continue
        if item.get("side") and item["side"] != data["side"]:
            raise ValueError(f"{role} 与当前指定侧面不符，请换图")
        if role.startswith("head.") and max(item["size"]) < 1024 and not item.get("resolution_note"):
            raise ValueError(f"{role} 长边不足 1024，请换高清近景，指定使用原尺寸时说明 resolution_note")
        refs = inputs(data, role)
        for key in ROLES[role]:
            if key not in data["views"] or data["views"][key].get("stale"):
                raise ValueError(f"{role} 请先核对 {key}")
        for key in refs:
            parent = data["sources"].get(key) or data["views"][key]
            if not any(i["path"] == parent["path"] for _, i in copies) and not intact(root, parent):
                raise ValueError(f"{key} 已缺失或变动，请重新登记")
        for key, other in data["views"].items():
            if key != role and (item["path"] == other["path"] or
                                (item["from"], item["stamp"]) == (other["from"], other["stamp"])):
                raise ValueError(f"{role} 与 {key} 重复，请分别提供独立角度")
        if active and active["path"] != item["path"]:
            invalidate(data, role, f"{role} 换图，请按当前原件复核")
        item.pop("stale", None)
        item.update(review=note(edit["review"]), against=refs, reviewed=data["revision"])
        data["views"][role] = item
        data["candidates"].pop(role, None)
        changed = True

    if changed:
        data["seal"] = ""
        data.pop("exceptions", None)
    if "exceptions" in change and "seal" not in change:
        raise ValueError("exceptions 需与本次整组复核 seal 一起提交")
    if "seal" in change:
        for key in ROLES:
            item = data["views"].get(key)
            if not item or item.get("stale") or item["against"] != inputs(data, key):
                raise ValueError(f"{key} 缺图或尚待复核")
        for key, item in {**data["sources"], **data["views"]}.items():
            if not any(i["path"] == item["path"] for _, i in copies) and not intact(root, item):
                raise ValueError(f"{key} 文件缺失或变动，不能启用")
        if any(row["flag"] for row in compare(data["views"])) and "exceptions" not in change:
            raise ValueError("比例有偏差，请先查看 refs 的 checks，纠正后再启用，确有依据的例外记入 exceptions")
        if "exceptions" in change:
            data["exceptions"] = note(change["exceptions"])
        data["seal"] = note(change["seal"])

    # New file names and snapshots are exclusive. Publish the index only after all copies succeed.
    (root / "history").mkdir(parents=True, exist_ok=True)
    (root / "images").mkdir(exist_ok=True)
    for src, item in copies:
        dest = root / item["path"]
        with src.open("rb") as reader, dest.open("xb") as writer:
            shutil.copyfileobj(reader, writer)
        if stamp(src) != item["stamp"]:
            raise FileExistsError(f"登记期间原图发生变化，请重新登记 {src}")
        shutil.copystat(src, dest)
        item["stamp"][:] = stamp(dest)
    result = status(folder, data)
    if "seal" in change and not result["ready"]:
        raise FileExistsError("登记时图片已变动，未启用")
    body = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    page = board(folder.name, result)
    if load(folder)["revision"] != old:
        raise FileExistsError("参考版本已变化，请读取当前版本")
    snapshot = root / "history" / f'{data["revision"]:05}.json'
    with snapshot.open("x", encoding="utf-8") as out:
        out.write(body)
    for name, text in (("index.json", body), ("index.html", page)):
        tmp = root / f".{uuid4().hex}.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(root / name)
    return result


def board(name, result):
    labels = {"stale": "待复核", "missing": "待补", "selected": "已选"}
    def thumb(item, alt):
        path = escape(item["path"])
        return f'<a href="{path}"><img src="{path}" alt="{escape(alt)}"></a>'

    def card(row):
        item, state = row.get("candidate"), row["state"]
        detail = row.get("reason") or row.get("review", "")
        img = thumb(row, row["label"]) if "path" in row else "<div class=empty>—</div>"
        if item:
            img += f'<details open><summary>待审候选</summary>{thumb(item, "待审候选")}</details>'
        text = [detail, row.get("inferred", ""), row.get("resolution_note", "")]
        caption = " · ".join(escape(s) for s in text if s)
        return (f'<article class="{state}"><h3>{row["label"]}<small>{labels[state]}</small></h3>'
                f'{img}<p>{caption}</p></article>')

    links = "　".join(f'<a href="{escape(obj["path"])}">{SOURCES[key]}</a>'
                     for key, obj in result["sources"].items())
    intro = "".join(f"<p>{escape(v)}</p>" for v in [result["identity"],
                    "排除 · " + result["avoid"] if result["avoid"] else "",
                    *(result["views"][key]["label"] + " · " + rule for key, rule in result["rules"].items()),
                    result["exceptions"]] if v)
    alerts = "".join(f'<p>{result["views"][c["view"]]["label"]} / {c["feature"]} · {c["delta"]:+.1%}</p>'
                     for c in result["checks"] if c["flag"])
    state = "已启用" if result["ready"] else "待整组核对" if result["complete"] else "准备中"
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(name)} · 角色参考</title>
<style>
body{{margin:auto;padding:1.5vh 3vw;max-width:1500px;background:#f6f7fa;color:#202c42;font:16px/1.5 system-ui,sans-serif}}
header,h3{{display:flex;align-items:center;justify-content:space-between;gap:1em;flex-wrap:wrap}}
h1,h3,p{{margin:.4em 0}}a,small{{color:#17655b}}small{{font-size:13px}}
main{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:1em}}
article{{background:white;border:1px solid #dce0e8;padding:0 14px 10px;border-radius:12px}}
img,.empty{{display:block;background:#eef0f5;width:100%;height:clamp(240px,35vh,610px);object-fit:contain}}
article:nth-child(n+4) img,article:nth-child(n+4) .empty{{height:clamp(200px,29vh,480px)}}
.empty{{display:grid;place-items:center;color:#8795a8}}summary,.stale small,.missing small{{color:#995112}}
p{{color:#46546a;overflow-wrap:anywhere}}article p{{font-size:14px}}summary{{cursor:pointer}}@media(max-width:680px){{main{{grid-template-columns:1fr}}article img,article:nth-child(n+4) img{{height:auto}}}}
</style><header><h1>{escape(name)} · 角色参考</h1><b>v{result['revision']} · {state}</b>{links}</header>
{intro}{alerts}<main>{''.join(card(v) for v in result['views'].values())}</main><p>{escape(result['seal'])}</p></html>"""


def build_refs(folder, explicit, revision=None):
    data = load(folder)
    if revision is not None and revision != data["revision"]:
        raise FileExistsError("指定的参考版本已变化，请核对当前 refs")
    if not data["revision"] and revision is None:
        return explicit, None
    record = status(folder, data)
    if explicit:
        for p in explicit:
            if Path(p).is_relative_to(folder / BASE) and p not in record["files"].values():
                raise ValueError("指定了未启用的参考集图片，请核对 refs")
        if not all(p in record["files"].values() for p in explicit):
            if revision is not None:
                raise ValueError("--ref-version 只接受该版已启用的图位")
            return explicit, None
    if not record["ready"]:
        raise ValueError("参考集尚未启用或文件已变动，请先查看 refs。独立任务仍可用 --ref 指定外部原图")
    return explicit or list(record["files"].values()), {
        "revision": data["revision"],
        "snapshot": str(folder / BASE / "history" / f'{data["revision"]:05}.json'),
    }
