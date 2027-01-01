"""Register a feature once and reproject the same surface anchors across cameras."""

from collections import Counter, defaultdict

import numpy as np

from ..validation import fields, require, positive, vec
from ..geometry import basis
from ..hair.drawing import project, camera
from ..hair.rays import pitch, foreground, _ray_frame
from ..file_info import stamp
from .selectors import ids, key_of
from . import deform


def sample(line, t):
    length = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))]
    require(len(line) == 1 or length[-1] > 0, "描线没有长度")
    return np.column_stack([np.interp(t * length[-1], length, axis) for axis in line.T])


def select(scene, part, row):
    from PIL import Image, ImageDraw

    fields(row, "camera points_px mode snap_px")
    cam = camera(row["camera"], scene)
    xy = np.asarray(row["points_px"], float)
    require(
        xy.ndim == 2
        and xy.shape[1] == 2
        and len(xy)
        and np.isfinite(xy).all()
        and ((xy >= 0) & (xy < cam.size)).all(),
        "拾取像素越界",
    )
    mode = row.get("mode", "line")
    if mode == "area":
        require(len(xy) >= 3, "圈选至少需要三点")
        mask = Image.new("1", cam.size)
        ImageDraw.Draw(mask).polygon(list(map(tuple, xy)), fill=1)
        at = project(cam, scene[part].v)
        loc = np.rint(at).astype(int)
        valid = ((loc >= 0) & (loc < cam.size)).all(1)
        ind = np.flatnonzero(valid)
        ind = ind[np.asarray(mask)[loc[ind, 1], loc[ind, 0]]]
        require(len(ind), "圈选没有包含顶点", "mapping")
        owners, tied = foreground(scene, *_ray_frame(cam, at[ind]))
        selected = ind[(owners == part) & ~tied]
        # Discard back-facing points of the same part, not only other objects.
        from ..hair.rays import first_depth

        if len(selected):
            ori, rays = _ray_frame(cam, at[selected])
            depth = first_depth(scene[part], ori, rays)
            expected = (ori - scene[part].v[selected]) @ cam.axes[2]
            selected = selected[np.isclose(depth, expected, atol=1.0e-4)]
        return selected.tolist()
    require(mode == "line", "拾取模式应为 line 或 area")
    if "snap_px" in row:
        from scipy.spatial import cKDTree
        from ..hair.rays import first_depth

        radius = positive(row["snap_px"], "snap_px")
        require(radius <= 48, "拾取搜索半径不能超过 48 px")
        p = scene[part]
        projected = project(cam, p.v)
        choices = cKDTree(projected).query_ball_point(xy, radius)
        ids0 = np.unique(np.concatenate([np.asarray(c, dtype=int) for c in choices]))
        require(len(ids0), "搜索范围内没有目标顶点", "mapping", part=part)
        starts, rays = _ray_frame(cam, projected[ids0])
        nearest = (starts - p.v[ids0]) @ cam.axes[2]
        hidden = first_depth(p, starts, rays) < nearest - 1.0e-4
        for other, mesh in scene.items():
            if other != part:
                hidden |= first_depth(mesh, starts, rays) <= nearest + 1.0e-5
        visible = np.zeros(len(p.v), bool)
        visible[ids0] = ~hidden
        chosen = []
        for at, candidates in zip(xy, choices):
            usable = [j for j in candidates if visible[j]]
            require(usable, "搜索范围内没有可见的对应点", "mapping", part=part, point_px=at.tolist())
            chosen.append(usable[int(np.argmin(np.linalg.norm(projected[usable] - at, axis=1)))])
        return list(dict.fromkeys(chosen))
    picked = []
    for point in xy:
        hit = cam.probe(scene, np.minimum(np.rint(point), np.asarray(cam.size) - 1).astype(int).tolist())[
            "first"
        ]
        require(
            hit and hit["part"] == part,
            "标记未命中指定部件或被遮挡",
            "mapping",
            point_px=point.tolist(),
            visible=hit and hit["part"],
        )
        picked.append(hit["vertices"][int(np.argmax(hit["barycentric"]))])
    return list(dict.fromkeys(picked))


def register(ctx, r):
    fields(r, "kind id part vertices pick views")
    name = key_of(r)
    require(name not in ctx.state["traces"], "请先解除旧标记", "conflict", trace=name)
    p = ctx.part(r["part"])
    require(("pick" in r) != ("vertices" in r), "对应线需要拾取或指定有序顶点")
    if "pick" in r:
        r = dict(r, vertices=select(ctx.scene, p.name, r["pick"]))
    indices = ids(r, len(p.v))
    require(isinstance(r["views"], dict) and r["views"], "请提供视图")
    area = r.get("pick", {}).get("mode") == "area"
    rule = dict(part=p.name, vertices=indices.tolist(), views={}, area=area)
    segment = p.v[indices]
    times = np.r_[0.0, np.linalg.norm(np.diff(segment, axis=0), axis=1).cumsum()]
    times /= max(times[-1], 1.0e-12)
    for label, s in r["views"].items():
        fields(
            s, "camera registered image crop points_px snap_px role usage weight priority delta_px span"
        )
        if "registered" in s:
            reg = ctx.design["references"][s["registered"]]
            require(reg.get("projection", "ortho") == "ortho", "仅正交图可用于拟合")
            s = {
                **{k: v for k, v in reg.items() if k in ("camera", "usage", "image", "crop", "weight")},
                **s,
            }
        cam = camera(s["camera"], ctx.scene)
        role = s.get("role", "auto" if "image" in s and "points_px" not in s else "outline")
        usage = s.get("usage", "fit")
        require(
            usage in ("fit", "holdout", "display")
            and role
            in (
                "auto",
                "outline",
                "seam",
                "groove",
                "shade",
                "decoration",
                "occlusion",
                "direction",
                "area",
            ),
            "标记类型或参考用途无效",
        )
        priority = s.get("priority", 0)
        require(type(priority) is int, "priority 需要整数")
        view = rule["views"][label] = dict(
            camera=cam.as_dict(),
            role=role,
            priority=priority,
            weight=positive(s.get("weight", 1), "weight"),
            usage=usage,
        )
        left, right = vec(s.get("span", [0, 1]), 2)
        require(0 <= left < right <= 1, "可见范围无效")
        pos = np.flatnonzero((times >= left) & (times <= right))
        require(len(pos), "标记范围内没有顶点")
        prior = project(cam, segment[pos])
        if role == "direction":
            target = prior + vec(s["delta_px"], 2)
        elif role in ("area", "decoration", "shade", "occlusion"):
            target = prior
            view["usage"] = "display"
        elif "points_px" in s:
            require(not area and role != "auto", "圈选只用于选区，精确描线需明确指定线条类型")
            line = np.asarray(s["points_px"], float)
            require(
                line.ndim == 2
                and len(line)
                and line.shape[1] == 2
                and ((line >= 0) & (line < cam.size)).all(),
                "目标像素无效",
            )
            target = line if len(line) == len(pos) else sample(line, (times[pos] - left) / (right - left))
        else:
            from ..relief.fit import detect
            from ..fitting.reference import load

            require(not area and len(pos) >= 2 and "image" in s, "自动寻边需要图像和有序边线")
            radius = positive(s.get("snap_px", 8), "snap_px")
            require(radius <= 48, "搜索半径不能超过 48 px")
            data = np.asarray(load(s, cam.size).convert("L"), float)
            view["source"] = stamp(s["image"])
            valid, _, obs, kinds = detect(cam, data, prior, radius, ctx.scene, p.name)
            view["classified"] = dict(Counter(kinds.tolist()))
            good = np.isin(kinds, ["outline", "seam"]) if role == "auto" else kinds != "hidden"
            pos, target = pos[valid[good]], obs[good]
        view.update(indices=pos.tolist(), target_px=target.tolist())
    ctx.state["traces"][name] = rule
    return dict(id=name, part=p.name, vertices=rule["vertices"], views=measure(ctx.scene, rule))


def measure(scene, rule):
    p = scene[rule["part"]]
    line = p.v[ids(rule, len(p.v))]
    results = {}
    for label, s in rule["views"].items():
        cam = camera(s["camera"], scene)
        at = project(cam, line[s["indices"]])
        metrics = results[label] = dict(
            samples=len(at), usage=s["usage"], role=s["role"], classified=s.get("classified", {})
        )
        if "source" in s:
            try:
                metrics["stale"] = stamp(s["source"]["path"]) != s["source"]
            except (OSError, ValueError):
                metrics["stale"] = True
        if len(at):
            from ..hair.rays import first_depth

            start, ray = _ray_frame(cam, at)
            first = first_depth(p, start, ray)
            target_depth = (start - line[s["indices"]]) @ cam.axes[2]
            blocked = first < target_depth - 1.0e-4
            # A ray exactly on an open rim may miss every incident face.
            # Its own anchor is already a known hit. Only nearer surfaces count.
            owners = np.full(len(at), p.name, dtype=object)
            depths = np.minimum(first, target_depth)
            tied = np.zeros(len(at), bool)
            for key, other in scene.items():
                if key == p.name:
                    continue
                d = first_depth(other, start, ray)
                closer = d < depths - 1.0e-5
                tied |= np.abs(d - depths) <= 1.0e-5
                tied[closer] = False
                owners[closer] = key
                depths = np.minimum(depths, d)
            delta = np.linalg.norm(at - np.asarray(s["target_px"]), axis=1)
            metrics.update(
                peak_px=float(delta.max()),
                mean_px=float(delta.mean()),
                visible=int(((owners == p.name) & ~tied & ~blocked).sum()),
                ambiguous=int(tied.sum()),
                self_occluded=int(blocked.sum()),
                occluders=dict(Counter(str(a) for a in owners if a and a != p.name)),
            )
    return results


def fit(ctx, r):
    fields(r, "kind traces tolerance_mm allow_conflicts strength " + deform.OPTIONS)
    p = ctx.part(r["part"])
    rules = {k: ctx.state["traces"][k] for k in r["traces"]}
    require(rules and all(row["part"] == p.name for row in rules.values()), "标记属于其他部件")
    before = {k: measure(ctx.scene, row) for k, row in rules.items()}
    grouped = defaultdict(list)
    for key, rule in rules.items():
        for label, s in rule["views"].items():
            if s["usage"] != "fit":
                continue
            require(not before[key][label].get("stale"), "参考图已变化，请重新标记", "stale", trace=key)
            cam = camera(s["camera"], ctx.scene)
            for i, xy in zip(s["indices"], s["target_px"]):
                index = rule["vertices"][i]
                delta = (np.asarray(xy) - project(cam, p.v[index])) * [1, -1] * pitch(cam)
                grouped[index].append(
                    (s["priority"], cam.axes[:2], delta, s["weight"], key + "/" + label)
                )
    require(grouped, "没有可参与拟合的可见标记", "mapping")
    strength = positive(r.get("strength", 1.0), "strength")
    require(strength <= 1, "强度应在 0 到 1 之间")
    tol = positive(r.get("tolerance_mm", 0.5), "tolerance_mm")
    targets, conflicts = {}, []
    for index, observations in grouped.items():
        # A lower priority side drawing can only consume the remaining degrees of freedom.
        delta = np.zeros(3)
        free = np.eye(3)
        if "preserve_view" in r:
            ray = basis(r["preserve_view"])[2]
            free = np.outer(ray, ray)
        for level in sorted({o[0] for o in observations}, reverse=True):
            subset = [o for o in observations if o[0] == level]
            A = np.vstack([a * np.sqrt(w) for _, a, d, w, label in subset])
            y = np.concatenate([d * np.sqrt(w) for _, a, d, w, label in subset])
            B = A @ free
            u, s, v = np.linalg.svd(B, full_matrices=False)
            keep = s > 1.0e-8
            v = v[keep]
            delta += v.T @ ((u[:, keep].T @ (y - A @ delta)) / s[keep])
            free -= v.T @ v
        for level, a, d, w, label in observations:
            error = float(np.linalg.norm(a @ delta - d))
            if error > tol:
                conflicts.append(dict(vertex=index, view=label, priority=level, residual_mm=error))
        targets[index] = p.v[index] + strength * delta
    require(
        not conflicts or r.get("allow_conflicts") is True, "参考图不一致", "conflict", conflicts=conflicts
    )
    stats = deform.edit(ctx, r, targets)
    return dict(
        **stats,
        conflicts=conflicts,
        before=before,
        after={k: measure(ctx.scene, row) for k, row in rules.items()},
    )
