"""Edit guide documents and resolve parent-relative curves independently of storage."""

from copy import deepcopy

import numpy as np
from scipy.interpolate import CubicHermiteSpline

from .designer_axis_types import GROUPS, identifier, number, rows_by_id, vector
from .validation import fields, require


def patch(doc, q):
    """Upsert by stable ID. Removing a parent removes descendants unless reparented."""
    result = deepcopy(doc)
    if q.get("replace"):
        result.pop("bob", None)
        result.pop("layout", None)
        result.pop("cut", None)
        result["axes"] = []
    if "bob" in q:
        from .designer_bob import generate

        generate(result, q["bob"])
    if "bob" in result:
        require(
            not q.keys() & {"cut", "axes", "remove", "layout", "sections"},
            "bob 使用联动参数。要手动建模请用 replace=true 和 cut 切换模式",
        )
    if "cut" in q:
        from .designer_axis_cut import recut

        recut(result, q["cut"])
    if "layout" in q:
        from .designer_panel_layout import settings

        layout = deepcopy(q["layout"])
        old = result.get("layout", {})
        if isinstance(layout, dict) and "surface" in old and "panels" not in layout:
            for item in ("surface", "guard", "mantle"):
                if isinstance(layout.get(item), dict):
                    if item == "mantle":
                        for key in ("lining", "part", "balance", "silhouette"):
                            if isinstance(layout[item].get(key), dict):
                                previous = old.get(item, {}).get(key) or {}
                                layout[item][key] = {**previous, **layout[item][key]}
                    layout[item] = {**old.get(item, {}), **layout[item]}
            layout = {**old, **layout}
        settings(layout)
        result["layout"] = layout
    for key in ("frame", "backFrame", "sideFrame"):
        if key not in q:
            continue
        frame = q[key]
        fields(frame, "origin pixelsPerMm")
        s = frame.get("pixelsPerMm")
        require(
            vector(frame.get("origin"), 2) and number(s) and 0 < s <= 1000,
            "需要图像原点和每毫米像素数",
        )
        result[key] = deepcopy(frame)
    rows = rows_by_id(result["axes"])
    remove = q.get("remove", [])
    require(
        isinstance(remove, list) and all(identifier(k) and k in rows for k in remove),
        "移除的轴线不存在",
    )
    changed = rows_by_id(q.get("axes", []))
    dropped = set(remove)
    for k, update in changed.items():
        row = rows.setdefault(k, {})
        require(
            len(update.keys() & {"front", "back", "points"}) <= 1,
            "front、back、points 只能选一个",
        )
        if "node" in update and "at" not in update:
            row.pop("at", None)
        if "at" in update and "node" not in update:
            row.pop("node", None)
        if "front" in update or "back" in update:
            row.pop("points", None)
        if "parent" in update:
            if not update["parent"]:
                row.pop("at", None)
                row.pop("node", None)
            elif update["parent"] != row.get("parent"):
                row.pop("group", None)
                row.pop("mirror", None)
        if "flow" in update and "flow" in row:
            require(isinstance(update["flow"], dict), "flow 需要参数对象")
            flow = {**row["flow"], **update["flow"]}
            for kind in ("loop", "arc"):
                if kind in row["flow"] and isinstance(update["flow"].get(kind), dict):
                    flow[kind] = {**row["flow"][kind], **update["flow"][kind]}
            if isinstance(flow.get("forks"), dict):
                forks = row["flow"].get("forks", [])
                by_id = {f.get("id", f"{k}.{i + 1}"): f for i, f in enumerate(forks)}
                for branch, params in flow["forks"].items():
                    require(
                        branch in by_id and isinstance(params, dict) and "id" not in params,
                        f"找不到分叉或分叉参数无效 {branch}",
                    )
                    change = deepcopy(params)
                    if isinstance(change.get("arc"), dict) and "arc" in by_id[branch]:
                        change["arc"] = {**by_id[branch]["arc"], **change["arc"]}
                    by_id[branch].update(change)
                flow["forks"] = forks
            update = dict(update, flow=flow)
        row.update(deepcopy(update))
        if row.get("parent") == "":
            del row["parent"]
    for row in rows.values():
        require("parent" not in row or identifier(row["parent"]), "父轴编号无效")
    while True:
        children = {k for k, r in rows.items() if r.get("parent") in dropped}
        if children <= dropped:
            break
        dropped.update(children)
    require(not dropped.intersection(changed), "不能同时修改并移除同一条轴线或它的子树")
    if dropped and "layout" in result and "layout" not in q:
        for p in result["layout"].get("panels", []):
            if any(k.removesuffix("~") in dropped for k in p["roots"]):
                result.pop("layout")
                break
            p["cuts"] = {
                pair: cut
                for pair, cut in p.get("cuts", {}).items()
                if all(k.removesuffix("~") not in dropped for k in pair.split("/"))
            }
    result["axes"] = [row for k, row in rows.items() if k not in dropped]
    return result


def interpolate(points, direction):
    """C1 centreline through the controls, parameterised by chord distance."""
    diff = np.diff(points, axis=0)
    widths = np.linalg.norm(diff, axis=1)
    require(widths.min() > 0.03, "相邻控制点过近")
    unit = diff / widths[:, None]
    dots = (unit[:-1] * unit[1:]).sum(1)
    require((dots > -0.995).all(), "相邻线段几乎原路折返，请在拐弯处增加控制点")
    tangent = np.vstack((unit[0], (unit[1:] + unit[:-1]) * 0.5, unit[-1]))
    if direction is not None:
        require(direction @ unit[0] > -0.95, "分叉不能从连接点原路折返")
        tangent[0] = direction
    knots = np.r_[0, widths.cumsum()]
    spline = CubicHermiteSpline(knots, points, tangent)
    t = np.r_[np.linspace(knots[:-1], knots[1:], 16, endpoint=False).T.ravel(), knots[-1]]
    curve = spline(t)
    length = np.r_[0, np.linalg.norm(np.diff(curve, axis=0), axis=1).cumsum()]
    return curve, t, length, spline


def resolve(doc):
    """Resolve every fork in dependency order, storing offsets only once on import."""
    rows = rows_by_id(doc["axes"])
    curves, stack, paths = {}, set(), {}
    surface = doc.get("layout", {}).get("surface")
    guided = [k for k, row in rows.items() if "flow" in row]
    if guided:
        from .designer_axis_flow import Surface
        from .designer_groom import flow_panels

        require(surface, "flow 需要 layout.surface")
        require(len(guided) <= 64, "最多 64 个曲面发束")
        ref = Surface(surface)
        inputs = {key: rows.pop(key) for key in guided}
        for row in inputs.values():
            fields(row, "id label flow")
        panels, _ = flow_panels(doc["layout"], inputs.values(), ref, bob=doc.get("bob"))
        for panel in panels:
            key = getattr(panel, "source", panel.name)
            label = inputs[key].get("label", key)
            require(isinstance(label, str) and 0 < len(label) <= 80, "发束名称无效")
            for curve in panel.guides(label):
                k = curve["id"]
                require(k not in curves and k not in rows, f"分叉编号重复 {k}")
                if panel.name != key:
                    curve.pop("flow", None)
                    curve["source"] = key
                curves[k] = curve
        require(len(curves) + len(rows) <= 512, "每个草稿最多 512 条轴线")
        require(
            all(row.get("parent") not in curves for row in rows.values()),
            "曲面分支用 flow.forks 声明",
        )

    def visit(k):
        if k in curves:
            return curves[k]
        require(k in rows, f"找不到父轴 {k}")
        require(k not in stack, f"中轴存在循环连接 {k}")
        require(len(stack) < 32, "分支嵌套过深")
        stack.add(k)
        row = rows[k]
        label = row.get("label", k)
        section = row.get("section", {})
        fields(section, "width thickness taper twist")
        limits = {
            "width": (0.01, 120),
            "thickness": (0.01, 120),
            "taper": (0.2, 0.85),
            "twist": (-120, 120),
        }
        require(
            all(number(v) and limits[key][0] <= v <= limits[key][1] for key, v in section.items())
            and section.get("thickness", 0) <= section.get("width", 120),
            f"{k} 截面参数无效",
        )
        visible = row.get("showFrom", {})
        fields(visible, "front back side left top three")
        require(
            all(number(v) and 0 <= v <= 1 for v in visible.values()),
            "可见起点应为 0 到 1 的弧长比例",
        )
        require(isinstance(label, str) and 0 < len(label) <= 80, f"{k} 名称无效")
        parent = row.get("parent")
        pos = np.zeros(3)
        direction = None
        if parent:
            base = visit(parent)
            require(base["level"] < 31, "分支嵌套过深")
            require(
                "group" not in row and "mirror" not in row,
                f"{k} 的分组和镜像继承自主干",
            )
            require(("node" in row) != ("at" in row), f"{k} 需要指定 node 或 at")
            _, t, distances, spline = paths[parent]
            if "node" in row:
                i = row["node"]
                require(
                    type(i) is int and 0 < i < len(base["controls"]) - 1,
                    f"{k} 需要父轴内部节点，根为 0",
                )
                parameter = spline.x[i]
                at = distances[16 * i] / distances[-1]
            else:
                at = row["at"]
                require(number(at) and 0 < at < 1, f"{k} 分叉位置应在 0 和 1 之间")
                parameter = np.interp(at * distances[-1], distances, t)
            pos = spline(parameter)
            direction = spline(parameter, 1)
            require(np.linalg.norm(direction) > 1e-6, f"{k} 的父轴在连接处没有方向")
            direction /= np.linalg.norm(direction)
            group, mirror, root = base["group"], base["mirror"], base["root"]
        else:
            require("node" not in row and "at" not in row, f"{k} 缺少父轴")
            group = row.setdefault("group", "front")
            mirror = row.get("mirror", False)
            require(group in GROUPS and type(mirror) is bool, f"{k} 分组或镜像设置错误")
            root = k
        view = "back" if "back" in row else "front"
        raw = row.get(view, row.get("points"))
        require(
            isinstance(raw, list)
            and (1 if parent else 2) <= len(raw) <= 64
            and all(vector(p, 3) for p in raw),
            f"{k} 需要有效的三维控制点",
        )
        points = np.asarray(raw, float)
        if view in row:
            frame = doc.get("backFrame" if view == "back" else "frame")
            require(frame, f"使用 {view} 需要提供对应标定")
            x, y = frame["origin"]
            u, v, d = points.T
            if "side" in row:
                sf = doc.get("sideFrame")
                side = row.pop("side")
                require(
                    sf
                    and isinstance(side, list)
                    and len(side) == len(points)
                    and all(vector(pt, 2) for pt in side),
                    "侧面需要 sideFrame 和逐点对应的二维坐标",
                )
                sx, sy = sf["origin"]
                su, sv = np.asarray(side).T
                require(
                    np.max(np.abs((sy - sv) / sf["pixelsPerMm"] - (y - v) / frame["pixelsPerMm"])) <= 4,
                    "正侧视图对应点的高度差超过 4 mm",
                )
                d = (su - sx) / sf["pixelsPerMm"]
            right = (x - u) if view == "back" else (u - x)
            points = np.column_stack((right / frame["pixelsPerMm"], d, (y - v) / frame["pixelsPerMm"]))
            # Branch controls never include the shared point. Keeping offsets
            # makes translation transitive across the entire descendant tree.
            row["points"] = (points - pos).round(6).tolist()
            del row[view]
        require("side" not in row, "side 需要和 front 或 back 一同输入")
        points = np.asarray(row["points"], float) + pos
        if parent:
            points = np.vstack((pos, points))
        require(np.abs(points).max() <= 5000, f"{k} 超出头部局部坐标范围")
        paths[k] = interpolate(points, direction)
        curve, _, distances, _ = paths[k]
        item = {
            "id": k,
            "label": label,
            "group": group,
            "mirror": mirror,
            "root": root,
            "showFrom": visible,
            "section": section,
            "parent": parent,
            "level": base["level"] + 1 if parent else 0,
            "length": round(float(distances[-1]), 3),
            "controls": points.round(5).tolist(),
            "samples": curve.round(5).tolist(),
        }
        if parent:
            item["at"] = round(float(at), 7)
        curves[k] = item
        stack.remove(k)
        return item

    for key in rows:
        visit(key)
    for key, row in list(curves.items()):
        if row["mirror"]:
            mirrored = dict(
                row,
                id=key + "~",
                root=row["root"] + "~",
                parent=row["parent"] + "~" if row["parent"] else None,
                source=key,
            )
            if "twist" in row["section"]:
                mirrored["section"] = dict(row["section"], twist=-row["section"]["twist"])
            for name in ("samples", "controls"):
                mirrored[name] = [[-x, y, z] for x, y, z in row[name]]
            curves[mirrored["id"]] = mirrored
    if "bob" in doc:
        from .designer_bob_shape import Shape

        Shape(doc["bob"]).guides(curves.values())
    return list(curves.values())
