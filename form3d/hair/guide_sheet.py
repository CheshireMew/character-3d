"""Read stored guides without rebuilding cards, resimulating or loading the head."""

from html import escape
from pathlib import Path

import numpy as np

from ..geometry import basis
from ..validation import require, vec
from .native_cards import SPACES, STAGES, read_cards, sequence, world


def rails(v):
    sides = np.asarray(v)
    return {"center": sides.mean(1), "a": sides[:, 0], "b": sides[:, 1]}


def archive(path, want_edges, source):
    with np.load(path, allow_pickle=False) as saved:
        stages = saved["stages"].tolist()
        names = saved["guides" if "guides" in saved else "ids"].tolist()
        groups = (
            saved["groups"].tolist() if "groups" in saved else ["hair"] * len(names)
        )
        origin = vec(saved["origin_mm"])
        source["origin_mm"] = origin.tolist()
        if "head" in saved:
            source["head"] = str(saved["head"])
        xyz = saved["xyz_mm"]
        if xyz.ndim == 5:
            require(xyz.shape[2] % 2 == 1, "发线存档没有唯一的中间主线")
            xyz = xyz[:, :, xyz.shape[2] // 2]
        require(
            xyz.ndim == 4
            and xyz.shape[:2] == (len(stages), len(names))
            and xyz.shape[-1] == 3
            and len(groups) == len(names),
            "存档阶段、主线和分区数量不一致",
        )
        section = saved["sections"] if want_edges and "sections" in saved else None
        edges = saved["rails_mm"] if want_edges and "rails_mm" in saved else None
        for i, name in enumerate(names):
            data = {}
            for j, stage in enumerate(stages):
                p = xyz[j, i] + origin
                data[stage] = {"center": p}
                if edges is not None:
                    a, b = (edges[j, i] + origin).transpose(1, 0, 2)
                    data[stage].update(a=a, b=b)
                elif section is not None:
                    s = section[j, i]
                    mid = p + s[:, 3:6] * s[:, 9:10]
                    data[stage].update(
                        a=mid + s[:, :3] * s[:, 6:7], b=mid - s[:, :3] * s[:, 7:8]
                    )
            yield name, groups[i], data


def scene_guides(parts):
    for name, p in parts.items():
        meta = p.origin or {}
        if meta.get("kind") == "hairdeck":
            saved = meta.get("_stages", {})
            current = meta["stage"]
            data = {}
            for label in STAGES if saved else [current]:
                data[label] = rails(
                    p.v.reshape(-1, 4, 3)[:, [0, 2]]
                    if label == current
                    else saved[label]
                )
            yield name, meta["group"], data
        elif p.guide is not None:
            yield (
                name,
                meta.get("group", "hair"),
                {"current": {"center": p.guide[:, :3]}},
            )


def selected(raw, choices, label):
    if raw is None:
        return list(choices)
    require(
        isinstance(raw, list)
        and raw
        and all(isinstance(v, str) for v in raw)
        and len(set(raw)) == len(raw)
        and set(raw).issubset(choices),
        f"{label} 需为不重复的已有名称",
        available=list(choices),
    )
    return raw


def sheet(lines, groups, views, keys):
    w, h = 400, 430
    labels = {
        "front": "正面",
        "side": "侧面",
        "back": "背面",
        "left": "左侧",
        "top": "正顶",
        "three": "斜前",
        "natural": "自然垂落",
        "combed": "梳理",
        "curled": "卷曲",
        "source": "原始输入",
        "comb": "梳理",
        "curl": "卷曲",
        "current": "当前修订",
    }
    palette = ["#35294c", "#354e86", "#9b4056", "#287673", "#765080", "#805832"]
    colors = {
        g: palette[i % len(palette)]
        for i, g in enumerate(dict.fromkeys(groups.values()))
    }
    all_points = np.vstack(
        [item[k] for data in lines.values() for item in data.values() for k in keys]
    )
    center = (all_points.min(0) + all_points.max(0)) / 2
    axes = [basis(view)[:2] * [[1], [-1]] for view in views]
    scale = 178 / max(1e-6, max(np.max(abs((all_points - center) @ a.T)) for a in axes))
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w * len(lines)} {h * len(views)}">',
        '<rect width="100%" height="100%" fill="#faf9fc"/>',
    ]
    for j, (view, axis) in enumerate(zip(views, axes)):
        for i, (stage, data) in enumerate(lines.items()):
            svg.append(f'<g transform="translate({w * i + w // 2} {h * j + 230})">')
            title = labels.get(stage, stage) + " · " + labels.get(str(view), str(view))
            svg.append(
                '<text text-anchor="middle" y="-198" fill="#302741" '
                f'font-family="Microsoft YaHei,sans-serif" font-size="17">{escape(title)}</text>'
            )
            for name, item in data.items():
                for k in keys:
                    xy = ((item[k] - center) @ axis.T) * scale
                    points = " ".join(f"{x:.2f},{y:.2f}" for x, y in xy)
                    light = k == "center" and len(keys) > 1
                    stroke = (
                        'stroke-dasharray="3 4" opacity=".45"'
                        if light
                        else 'opacity=".88"'
                    )
                    svg.append(
                        f'<polyline fill="none" stroke="{colors[groups[name]]}" stroke-width="1.25" '
                        f'stroke-linejoin="round" {stroke} points="{points}">'
                        f"<title>{escape(name)} · {k}</title></polyline>"
                    )
            svg.append("</g>")
    return "\n".join(svg + ["</svg>"])


def run(db, q):
    mode = q.get("mode", "center")
    choices = {"center": ("center",), "edges": ("a", "b"), "both": ("center", "a", "b")}
    require(mode in choices, "mode 需要 center、edges 或 both")
    keys = choices[mode]
    require("path" not in q or "rev" not in q, "请选存档或修订其中一种来源")
    source = {}
    path = Path(q["path"]) if "path" in q else None
    if path is not None and path.suffix.lower() == ".json":
        center = vec(q.get("center_mm", [0, 0, 0]))
        space = q.get("space", SPACES[0])
        rows = [
            (
                f"card.{i:03d}",
                "hair",
                {"source": {"center": world(sequence(x)[:, :3], space, center)}},
            )
            for i, x in enumerate(read_cards(path))
        ]
        source.update(path=str(path), space=space)
    else:
        require(not {"space", "center_mm"} & q.keys(), "仅原始 JSON 需要声明坐标转换")
        if path is not None:
            require(
                path.suffix.lower() == ".npz", "需要 .npz 发线存档或 HairDeck .json"
            )
            rows = list(archive(path, mode != "center", source))
            source["path"] = str(path)
        else:
            rev = q.get("rev", db.head)
            rows = list(scene_guides(db.scene(rev)))
            source["rev"] = rev
    lookup = {name: (group, data) for name, group, data in rows}
    require(lookup and len(lookup) == len(rows), "没有已保存的主发线，或主发线名称重复")
    names = selected(q.get("only"), lookup, "only")
    shared = [s for s in lookup[names[0]][1] if all(s in lookup[n][1] for n in names)]
    require(shared, "不同来源没有共同阶段，请用 only 分开查看")
    stages = selected(q.get("stages"), shared, "stages")
    groups = {n: lookup[n][0] for n in names}
    lines = {s: {n: lookup[n][1][s] for n in names} for s in stages}
    for items in lines.values():
        for n, item in items.items():
            require(
                all(k in item for k in keys),
                f"{n} 没有保存双边数据，请改用 center 或读取已有发片工程",
            )
            require(all(np.isfinite(item[k]).all() for k in keys), "发线包含无效坐标")
    result = dict(
        **source,
        count=len(names),
        groups=groups,
        stages=stages,
        mode=mode,
        solved=False,
    )
    if "out" in q:
        path = Path(q["out"])
        require(path.suffix.lower() == ".svg", "发线预览需要新的 .svg 路径")
        views = q.get("views", ["front", "side", "back"])
        require(isinstance(views, list) and views, "views 需要非空视角列表")
        content = sheet(lines, groups, views, keys)
        with path.open("x", encoding="utf-8") as out:
            out.write(content)
        result.update(out=str(path.resolve()), views=views)
    else:
        require("views" not in q, "views 仅用于 SVG 预览")
        result["lines_mm"] = {
            s: {n: {k: item[k].tolist() for k in keys} for n, item in data.items()}
            for s, data in lines.items()
        }
    return result
