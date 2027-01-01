"""Infer and lay out guides for a groom recipe."""

import numpy as np
from scipy.cluster.hierarchy import fclusterdata
from scipy.interpolate import CubicSpline

from ..validation import fields, positive, require, vec
from .deform import unit
from .selectors import key_of
from .topology import closest
from .traces import sample


def curves(data, n):
    points = np.asarray(data, float)
    require(
        points.ndim == 2 and points.shape[1] == 3 and len(points) >= 2 and np.isfinite(points).all(),
        "需要三维引导线",
    )
    length = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(points, axis=0), axis=1))]
    require(np.all(np.diff(length) > 1e-7), "引导线含重合点")
    dense = CubicSpline(length / length[-1], points, bc_type="natural")(np.linspace(0, 1, 4 * n))
    return sample(dense, np.linspace(0, 1, n))


def infer(ctx, r):
    fields(r, "kind id paths_mm file distance_mm samples across")
    key = key_of(r)
    if "file" in r:
        import json
        from pathlib import Path

        file = Path(r["file"])
        paths = (
            np.load(file, allow_pickle=False)["paths_mm"]
            if file.suffix.lower() == ".npz"
            else json.loads(file.read_text(encoding="utf-8"))["paths_mm"]
        )
    else:
        paths = r["paths_mm"]
    require(len(paths) >= 2, "需要一组从根到梢的细线")
    sampled = np.stack([curves(line, r.get("samples", 20)) for line in paths])
    threshold = positive(r["distance_mm"], "distance_mm")
    # Cluster the whole sampled path including root and tip, not just a bounding box.
    labels = fclusterdata(
        sampled.reshape(len(sampled), -1) / np.sqrt(sampled.shape[1]),
        threshold,
        criterion="distance",
        method="average",
    )
    groups = []
    for index in np.unique(labels):
        bundle = sampled[labels == index]
        axis = np.median(bundle, axis=0)
        _, b, c = np.linalg.svd((bundle - axis).reshape(-1, 3), full_matrices=False)
        lateral = vec(r.get("across", c[0]))
        if abs(unit(axis[1] - axis[0]) @ unit(lateral)) > 0.98:
            lateral = c[1]
        width = max(0.1, float(np.quantile(np.abs((bundle - axis) @ lateral), 0.96) * 2))
        groups.append(
            dict(
                id="bundle" + str(int(index)),
                paths_mm=[axis.tolist()],
                across=lateral.tolist(),
                width_mm=width,
                thickness_mm=max(0.08, min(width, float(np.max(b) * 2 / np.sqrt(bundle.size)))),
                fines=min(12, len(bundle)),
            )
        )
    result = dict(kind="groom", id=key, groups=groups)
    ctx.state["recipes"]["bundle." + key] = result
    return dict(paths=len(sampled), recipe=result)


def paths(ctx, recipe, group, rng, n):
    if "paths_mm" in group:
        for path in group["paths_mm"]:
            yield curves(path, n)
        return
    roots = group.get("roots_mm", recipe.get("parting_mm"))
    if "root_vertices" in group:
        from .selectors import ids

        scalp = ctx.part(recipe["scalp"])
        roots = scalp.v[ids(group, len(scalp.v), "root_vertices")]
    if "root_mm" in group:
        roots = [group["root_mm"]]
    require(roots is not None and len(roots) > 0, "请指定发根区或分缝")
    num = group.get("count", len(roots))
    require(isinstance(num, int) and num >= 1, "发束数量需要正整数")
    jitter = group.get("jitter", 0.24)
    require(
        0 <= jitter < 0.95 and 0 <= group.get("length_jitter", 0.1) < 1,
        "随机变化超出范围",
    )
    cells = np.r_[0.0, np.cumsum(rng.uniform(1 - jitter, 1 + jitter, num))]
    ts = 0.5 * (cells[:-1] + cells[1:]) / cells[-1]
    roots = sample(np.asarray(roots, float), ts)
    if "scalp" in recipe:
        _, _, roots, _ = closest(ctx.part(recipe["scalp"]), roots)
    tips = sample(np.asarray(group["tips_mm"], float), ts) if "tips_mm" in group else None
    for i, (root, t) in enumerate(zip(roots, ts)):
        flow = np.asarray(group["flow_mm"], float)
        scale = group.get("length_jitter", 0.1)
        along = flow * rng.uniform(1 - scale, 1 + scale)
        end = along[-1]
        if tips is not None:
            end = tips[i] - root
        end = end + vec(group.get("spread", [0, 0, 0])) * (t - 0.5)
        p = np.vstack([np.zeros(3), along])
        p += np.linspace(0, 1, len(p))[:, None] ** 2 * (end - along[-1])
        yield root + curves(p, n)


def overlay(groups, source, scalp, center, radius, layers):
    """Grow successively finer banks between lower guides. Keep their roots on the part."""
    config = source["layout"]
    gap = positive(config.get("layer_gap_mm", float(radius[0] * 0.059)), "layer_gap_mm")
    rng = np.random.default_rng([source.get("seed", 0), len(groups), 298])
    result = list(groups)
    for layer in range(1, layers):
        for i, base in enumerate(groups):
            neighbor = groups[(i + 1) % len(groups)]
            left, right = [curves(g["paths_mm"][0], 21) for g in (base, neighbor)]
            side = unit(np.array(base["across"]) + neighbor["across"])
            front = side[0] > 0.78
            u = np.linspace(0.0, 1.0, len(left))
            f = rng.uniform(0.27, 0.72) + 0.16 * np.sin(u * np.pi * 1.6 + layer) * (-1 if i % 2 else 1)
            # Use the same bank at the parting even when an angular sector
            # straddles it. The tips can cross the seam in projection.
            mixed = left + (right - left) * f[:, None]
            root = left[0] if f[0] < 0.5 else right[0]
            start = closest(scalp, (root * 0.64 + mixed[0] * 0.36)[None])[2][0]
            mixed += (start - mixed[0]) * (1 - u[:, None]) ** 3
            direction = unit((mixed - center) / radius**2)
            direction[:, 2] = np.maximum(direction[:, 2], 0)
            offset = layer * gap * (1 - (1 - u) ** 5)
            offset += gap * (0.65 + 0.35 * layer) * np.sin(u * np.pi) ** 2
            width = base["width_mm"] * rng.uniform(0.37, 0.72) * 0.88 ** (layer - 1)
            sweep = width * rng.uniform(0.32, 0.84) * (-1 if side[1] < 0 else 1)
            mixed += unit(direction) * offset[:, None] + side * (sweep * np.sin(u * np.pi) ** 2)[:, None]
            mixed[:, 2] += u**3 * radius[2] * (rng.uniform(-0.04, 0.10) if front else rng.uniform(0.07, 0.37))
            if not front:
                mixed += unit(direction) * (np.sin(np.pi * u**3) * gap * rng.uniform(-0.45, 1.5))[:, None]
            mixed += side * (width * rng.uniform(-0.65, 0.65) * u**3)[:, None]
            section = dict(
                curvature_mm=float(radius[:2].mean()),
                edge_power=1.45,
                asymmetry=rng.uniform(-0.45, 0.45),
                ridges=[
                    dict(
                        u=rng.uniform(-0.38, 0.38),
                        width=0.09,
                        gain=-0.21,
                        span=[0.21, 0.91],
                    )
                ],
            )
            result.append(
                dict(
                    id=f"layer{layer + 1}.{base['id']}",
                    paths_mm=[mixed.tolist()],
                    across=side.tolist(),
                    layer=layer,
                    width_mm=width,
                    thickness_mm=base["thickness_mm"] * 0.72**layer,
                    twist_deg=rng.uniform(-17.0, 17.0),
                    color=base["color"],
                    fines=config.get("fines", 1),
                    section=section,
                )
            )
    # Short guides cross the parting obliquely. Their tips tuck into the
    # adjacent bank instead of all long locks meeting at a visible pole.
    rows = max(2, min(6, len(groups) // 4))
    for bank in (-1, 1):
        for i in range(rows):
            s = (i + 0.5 + 0.15 * bank) / rows
            root = center + radius * np.array(
                [config.get("part_offset", 0.0) - 0.08 * bank, (s - 0.5) * 1.14, 1.0]
            )
            if source.get("parting_mm"):
                root = sample(np.asarray(source["parting_mm"], float), np.array([s]))[0]
            root = closest(scalp, root[None])[2][0]
            start = unit((root - center) / radius)
            t = np.linspace(0.0, 1.0, 11)
            theta = t * rng.uniform(0.84, 1.16)
            path = np.outer(np.cos(theta), start) + np.outer(np.sin(theta), [bank, (s - 0.5) * 0.64, 0.0])
            path[:, 1] += 0.18 * bank * np.sin(t * np.pi)
            lift = config.get("lift_mm", radius[0] * 0.09)
            height = (lift + gap * (layers - 0.92)) * (1 - (1 - t) ** 5) * (1 - 0.60 * t**3)
            line = center + unit(path) * (radius + height[:, None])
            line[0] = root
            result.append(
                dict(
                    id=f"part{1 if bank < 0 else 2}.{i + 1}",
                    paths_mm=[line.tolist()],
                    across=[0, bank, 0],
                    layer=layers - 1,
                    width_mm=float(radius[1] * 1.3 / rows),
                    thickness_mm=gap * 0.54,
                    color=groups[0]["color"],
                    fines=0,
                    fit_band_mm=gap * 0.55,
                    section=dict(curvature_mm=float(radius[1]), edge_power=1.15),
                    twist_deg=bank * rng.uniform(3.0, 13.0),
                )
            )
    return result


def layout(ctx, source):
    """Distribute uneven sectors from a common crown to fringe, sides and nape."""
    p = ctx.part(source["scalp"])
    config = source["layout"]
    fields(
        config,
        "count length_mm fringe_mm lift_mm thickness_mm fullness part_offset color fines sweep_deg curl_mm split_rate layers layer_gap_mm",
    )
    center = p.bounds.mean(0)
    radius = np.ptp(p.v, axis=0) * 0.5
    require(np.min(radius) > 0, "整头规划需要有体积的头部")
    count = config.get("count", 18)
    require(type(count) is int and 8 <= count <= 96, "整头规划需要 8 至 96 束")
    layers = config.get("layers", 1)
    require(type(layers) is int and 1 <= layers <= 4, "发束层数应为 1 至 4")
    rng = np.random.default_rng(source.get("seed", 0))
    cuts = np.r_[0.0, rng.uniform(0.75, 1.25, count).cumsum()]
    cuts = cuts / cuts[-1] * (2 * np.pi) - np.pi
    lift = positive(config.get("lift_mm", float(radius[0] * 0.09)), "lift_mm")
    lengths = positive(config.get("length_mm", float(radius[2] * 1.17)), "length_mm")
    fringe = positive(config.get("fringe_mm", float(radius[2] * 0.035)), "fringe_mm")
    sweep = np.deg2rad(config.get("sweep_deg", 0))
    curl = config.get("curl_mm", 0.0)
    split = config.get("split_rate", 0.0)
    require(
        abs(sweep) <= np.pi / 3 and abs(curl) <= radius[0] * 0.65 and 0 <= split <= 1,
        "偏转角、发尾内收量或分叉比例无效",
    )
    styled = bool(sweep or curl or split)
    style_rng = np.random.default_rng([source.get("seed", 0), count, 101])
    groups = []
    for i, (a, b) in enumerate(zip(cuts, cuts[1:])):
        angle = (a + b) * 0.5
        direction = np.array([np.sin(angle), -np.cos(angle), 0.0])
        width = float(
            positive(config.get("fullness", 1.12), "fullness")
            * np.linalg.norm(radius[:2] * direction[:2])
            * (b - a)
        )
        thickness = config.get("thickness_mm", min(0.17 * width, 5.0))
        dx = config.get("part_offset", 0.0)
        require(abs(dx) < 0.6, "分缝偏移为头部半宽的比例，绝对值需小于 .6")
        # Shared scalp chart. Guide roots sample the same parting, with small
        # offsets to the left and right so the two banks do not share a pole.
        root = center + radius * np.array([dx + 0.075 * np.sign(angle), direction[1] * 0.35, 1.0])
        if layers > 1:
            root = center + radius * np.array(
                [
                    dx + 0.04 * np.sign(angle) + 0.072 * np.sin(3 * angle),
                    direction[1] * 0.51,
                    1.0,
                ]
            )
        if source.get("parting_mm"):
            root = sample(
                np.asarray(source["parting_mm"], float),
                np.array([0.5 + 0.5 * direction[1]]),
            )[0]
        root = closest(p, root[None])[2][0]
        start = center + np.array([root[0] - center[0], root[1] - center[1], radius[2] + lift])
        arc = []
        bend = sweep * style_rng.uniform(0.65, 1.18) * (0.34 * np.cos(2 * angle) + 0.56 * np.sin(angle * 1.5))
        for t in (0.18, 0.36, 0.54, 0.72, 0.9, 1.0):
            phase = angle + bend * (1 - t) * (1.15 - 0.3 * np.cos(angle))
            offset = np.array([np.sin(phase), -np.cos(phase), 0.0]) * np.sin(t * np.pi / 2)
            offset[2] = np.cos(t * np.pi / 2)
            pos = center + offset * (radius + lift + thickness * 0.55)
            pos[:2] += (start - center)[:2] * (1 - t) ** 2
            if layers > 1:
                # Fan out along a curved parting instead of emanating from a pole.
                axis = unit((root - center) / radius)
                path = axis * np.cos(t * np.pi * 0.5) + direction * np.sin(t * np.pi * 0.5)
                swing = (bend + 0.22 * np.sign(angle)) * np.sin(np.pi * t)
                path[:2] += swing * np.array([np.cos(angle), np.sin(angle)]) * 0.58
                pos = center + unit(path) * (radius + (lift + thickness * 0.55) * (1 - (1 - t) ** 4))
            arc.append(pos)
        side = np.array([np.cos(angle), np.sin(angle), 0])
        length = (fringe if abs(angle) < 0.68 else lengths * (0.85 - 0.18 * np.cos(angle))) * rng.uniform(
            0.86, 1.14
        )
        if layers > 1 and abs(angle) >= 0.68:
            length *= 1.0 + 0.095 * np.sin(angle * 4 + 0.43) + 0.05 * np.cos(7 * angle)
        drift = side * rng.uniform(-0.17, 0.17) * length
        if abs(angle) < 0.68:
            drift += side * width * 0.20
        end = arc[-1]
        style = {}
        if styled:
            side_sign = 1 if angle > 0 else -1
            variation = style_rng.uniform(0.78, 1.18)
            if abs(angle) < 0.68:
                drift = side * width * (side_sign * 0.11 - 0.4 * np.sin(bend))
                length *= variation
                # A short fringe has little free length after it clears the brow.
                # Start its lateral sweep on the crown, not at the last station.
                for station, t in enumerate((0.18, 0.36, 0.54, 0.72, 0.9, 1.0)):
                    arc[station] = arc[station] + drift * t**2
                end = arc[-1]
                drift = drift * length / max(radius[2], length)
            else:
                drift += side * np.sin(bend) * length * 0.3
            style = dict(
                twist_deg=style_rng.uniform(-8, 8) - np.rad2deg(bend) * 0.24,
                section=dict(
                    asymmetry=style_rng.uniform(-0.32, 0.32),
                    edge_power=1.28,
                    curvature_mm=float(radius[:2].mean()),
                    ridges=[
                        dict(
                            u=-0.18 * side_sign,
                            width=0.09,
                            gain=-0.23,
                            span=[0.22, 0.94],
                        )
                    ],
                ),
            )
            if style_rng.random() < split and width > thickness * 3:
                style["forks"] = [
                    dict(
                        side=side_sign,
                        at=style_rng.uniform(0.57, 0.68),
                        share=style_rng.uniform(0.20, 0.32),
                        spread=0.065,
                        depth=0.012,
                    )
                ]
        for t in ((0.28, 0.58, 0.82, 1.0) if abs(angle) >= 0.68 else (1.0,)) if styled else (0.42, 1.0):
            turn = 0.0
            if styled and abs(angle) >= 0.68:
                turn = curl * variation * (0.54 * np.sin(np.pi * t) - 0.65 * t**3)
                if layers > 1:
                    turn *= 0.45 + 0.78 * np.sin(3 * angle + 0.3)
            arc.append(end + t * t * drift + [0, 0, -length * t] + direction * (lift * t * 0.45 + turn))
        groups.append(
            dict(
                id=f"sector{i + 1:02d}",
                paths_mm=[np.vstack([root, arc]).tolist()],
                across=side.tolist(),
                width_mm=width,
                thickness_mm=thickness,
                layer=0 if layers > 1 else i % 2,
                fines=0 if layers > 1 else config.get("fines", 1),
                color=config.get("color", "#786960"),
                **style,
            )
        )
    return overlay(groups, source, p, center, radius, layers) if layers > 1 else groups
