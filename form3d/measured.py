"""Evaluate measured lofts and quadratic patches. No scene reader or executable recipes.

Surface evaluators adapted from the project's Fusion06 parameter reconstruction.
The coordinate frame of the data is millimetres with Y up and Z forward.
"""

import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.interpolate import CubicSpline

from .file_info import stamp
from .geometry import Part
from .glb_space import from_world
from .validation import fields, positive, require, vec

SOURCE_FIELDS = "path adapter controls only prefix density locked adjustments unwrap"


def unit(v):
    return v / np.maximum(1.0e-14, np.linalg.norm(v, axis=1, keepdims=True))


def normals(v, f):
    a, b, c = v[f].transpose(1, 0, 2)
    t = np.cross(b - a, c - a)
    n = len(v)
    return unit(
        np.stack(
            [sum(np.bincount(ix, weights=w, minlength=n) for ix in f.T) for w in t.T], 1
        )
    )


def frame_at(levels, y):
    return CubicSpline(
        np.array(levels)[:, 0], np.array(levels)[:, 1:], bc_type="natural"
    )(y)


def decode(ch, level):
    # Local coordinates are normalized radius, polar azimuth and height fraction
    # in a measured loft. Editing its meridians reshapes the fitted panels.
    angle, t, r = ch.T.astype(float)
    h = level[0][0] + (level[-1][0] - level[0][0]) * t
    x, z, rx, rz = frame_at(level, h).T
    return np.column_stack([x + rx * r * np.cos(angle), h, z + rz * r * np.sin(angle)])


def quadpatch(d, src, n):
    # Adjacent quadratic Bezier patches share the same three-dimensional edge.
    # The chart network describes incidence only. No display triangles stored.
    p = decode(src["poles"], d["loft"])
    e = src["arcs"].astype("i")
    loops = src["cells"].astype("i")
    bow = src["bow"].astype(float) * float(d.get("curvature", 1.0))
    f = e[abs(loops) - 1, (loops < 0).astype("i")]
    # Quadratic Bernstein basis. The midpoint deviation b sets P110=(P100+P010)/2+2*b.
    count = len(p)
    chunks = [p]
    t = np.arange(1, n) / n
    if len(t):
        side = (
            p[e[:, 0], None] * (1 - t[:, None])
            + p[e[:, 1], None] * t[:, None]
            + 4 * t[:, None] * (1 - t[:, None]) * bow[:, None]
        )
        chunks.append(side.reshape(-1, 3))
        count += len(e) * (n - 1)

    def edge(k, z):
        ed = loops[:, k]
        return len(p) + (abs(ed) - 1) * (n - 1) + np.where(ed > 0, z, n - z) - 1

    table = {}
    for i in range(n + 1):
        for j in range(n + 1 - i):
            if (i, j) == (0, 0):
                idx = f[:, 0]
            elif i == n:
                idx = f[:, 1]
            elif j == n:
                idx = f[:, 2]
            elif j == 0:
                idx = edge(0, i)
            elif i + j == n:
                idx = edge(1, j)
            elif i == 0:
                idx = edge(2, n - j)
            else:
                x, y, z = (n - i - j) / n, i / n, j / n
                at = abs(loops) - 1
                v = x * p[f[:, 0]] + y * p[f[:, 1]] + z * p[f[:, 2]]
                v += 4 * (
                    x * y * bow[at[:, 0]]
                    + y * z * bow[at[:, 1]]
                    + z * x * bow[at[:, 2]]
                )
                idx = np.arange(len(v), dtype="i") + count
                chunks.append(v)
                count += len(v)
            table[i, j] = idx
    tris = []
    for i in range(n):
        for j in range(n - i):
            tris.append(np.stack((table[i, j], table[i + 1, j], table[i, j + 1]), 1))
            if i + j < n - 1:
                tris.append(
                    np.stack((table[i + 1, j], table[i + 1, j + 1], table[i, j + 1]), 1)
                )
    return np.vstack(chunks), np.vstack(tris).astype("i")


def surface_grid(n, m, cycle, loop, flip):
    ids = np.arange(n * m, dtype="i").reshape(n, m)
    if cycle:
        ids = np.column_stack((ids, ids[:, 0]))
    if loop:
        ids = np.vstack((ids, ids[0]))
    a, b, c, d = [
        x.ravel() for x in (ids[:-1, :-1], ids[:-1, 1:], ids[1:, 1:], ids[1:, :-1])
    ]
    f = np.vstack([np.stack([a, b, c], 1), np.stack([a, c, d], 1)])
    return f[:, ::-1].copy() if flip else f


def wave(d, src, n):
    # Each ring is a Fourier series or a clamped spline. Loft the measured
    # rings with natural cubic splines and generate fresh topology at any density.
    s = src["section"].astype("d")
    rows, cols = d["res"]
    rows = max(3, round(rows * n / 3))
    cols = max(4, round(cols * n / 3))
    ring = d["ring"]
    loop = d.get("loop", False)
    if ring:
        a = s[:, :, 0] + 1j * s[:, :, 1]
        p = np.fft.irfft(a, n=cols, axis=1, norm="forward")
    else:
        p = CubicSpline(np.linspace(0, 1, s.shape[1]), s, axis=1)(
            np.linspace(0, 1, cols)
        )
    if loop:
        p = CubicSpline(
            np.linspace(0, 1, len(p) + 1),
            np.concatenate([p, p[:1]], 0),
            bc_type="periodic",
        )(np.arange(rows) / rows)
    else:
        p = CubicSpline(np.linspace(0, 1, len(p)), p)(np.linspace(0, 1, rows))
    center = p.mean(1, keepdims=True)
    p = center + (p - center) * d.get("span", 1)
    v = p.reshape(-1, 3)
    f = surface_grid(rows, cols, ring, loop, d["flip"])
    if d.get("pole"):
        pole = len(v)
        v = np.vstack([v, np.array(d["pole"])])
        ix = np.arange(cols, dtype="i") + (rows - 1) * cols
        g = np.column_stack((ix, np.roll(ix, -1), np.full(cols, pole, "i")))
        f = np.vstack((f, g[:, ::-1] if d["flip"] else g))
    if d.get("cap"):
        edge = np.arange(cols, dtype="i")
        for end in [0, 1]:
            ix = edge + end * (rows - 1) * cols
            g = np.column_stack((ix, np.roll(ix, -1), np.full(cols, len(v), "i")))
            v = np.vstack((v, v[ix].mean(0)))
            f = np.vstack((f, g[:, ::-1] if d["flip"] != (end == 0) else g))
    if d.get("wall", 0) > 0:
        N = len(v)
        no = normals(v, f)
        v = np.vstack((v + no * d["wall"] * 0.5, v - no * d["wall"] * 0.5))
        f = np.vstack((f, f[:, ::-1] + N))
        ids = np.arange(N, dtype="i").reshape(rows, cols)
        bd = [ids[0], ids[-1, ::-1]]
        if not ring:
            bd.extend([ids[:, 0][::-1], ids[:, -1]])
        for ix in bd:
            if ring:
                ix = np.r_[ix, ix[:1]]
            if d["flip"]:
                ix = ix[::-1]
            a, b = ix[:-1], ix[1:]
            f = np.vstack(
                (f, np.stack((b, a, a + N), 1), np.stack((a + N, b + N, b), 1))
            )
    return v, f


def split_edges(p, f, select):
    # Colour-controlled tessellation along narrow garment trims. Both sides of
    # each edge use the same new node. No spatial samples are stored here.
    edge = f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    k = np.minimum(*edge.T).astype("int64") * len(p) + np.maximum(*edge.T)
    edges, index = np.unique(k, return_inverse=True)
    mid = edges[select]
    offsets = np.full(len(edges), -1, "i")
    offsets[select] = len(p) + np.arange(len(mid), dtype="i")
    n = np.column_stack((f, offsets[index.ravel()].reshape(-1, 3)))
    code = (n[:, 3:] >= 0) @ np.array([1, 2, 4])
    out = [n[code == 0, :3]]

    def patch(which, faces):
        rows = n[which]
        for ind in faces:
            out.append(rows[:, list(ind)])

    for a in range(3):
        b = (a + 1) % 3
        c = (a + 2) % 3
        patch(code == (1 << a), [(a, a + 3, c), (a + 3, b, c)])
        patch(
            code == (7 - (1 << b)),
            [(a, a + 3, c + 3), (a + 3, b, c), (c, c + 3, a + 3)],
        )
    patch(code == 7, [(0, 3, 5), (3, 1, 4), (5, 4, 2), (3, 4, 5)])
    return np.vstack([p, (p[mid // len(p)] + p[mid % len(p)]) * 0.5]), np.vstack(out)


def parts(d, src, n):
    p, f = (wave if d["type"] == "loft" else quadpatch)(d, src, n)
    if n == d["n"]:
        for j in range(d.get("embroidery", 0)):
            p, f = split_edges(p, f, src["split" + str(j)])
    return p, f


def generate(row):
    fields(row, "kind " + SOURCE_FIELDS)
    folder = Path(row["path"])
    config, data = folder / "measurements.json", folder / "surfaces.npz"
    inputs = [stamp(config), stamp(data)]
    spec = json.loads(config.read_text("utf8"))
    require(spec["units"] == "mm" and spec["parts"], "测量表需要毫米单位和非空部件列表")
    adapter = row.get("adapter", "generic")
    require(adapter in ("generic", "nyxie_fusion06"), "未知的参数适配器")
    if adapter == "nyxie_fusion06":
        from .studio.roles.nyxie.measured import controls, design, material

        control = controls(spec, row)
    else:
        require(
            not spec.get("controls") and not row.get("controls"),
            "带角色专有控制的测量表需要匹配的 adapter",
        )
        control = {}
    keys = [d["key"] for d in spec["parts"]]
    only = row.get("only", keys)
    require(
        isinstance(only, list)
        and only
        and len(keys) == len(set(keys))
        and len(set(only)) == len(only)
        and set(only) <= set(keys),
        "测量表部件缺失或重复",
        "mapping",
    )
    selected = set(only)
    adjustments = row.get("adjustments", {})
    require(
        isinstance(adjustments, dict) and adjustments.keys() <= selected,
        "调整对象不在本次选取范围内",
    )
    prefix = row.get("prefix", "")
    unwrap = row.get("unwrap", {})
    require(
        isinstance(unwrap, dict) and unwrap.keys() <= selected, "展开对象不在选取范围"
    )
    for options in unwrap.values():
        fields(options, "resolution padding")
    require(isinstance(prefix, str), "prefix 需要字符串")
    with np.load(data, allow_pickle=False) as ar:
        available = set(ar.files)
        for desc in spec["parts"]:
            key = desc["key"]
            if key not in selected:
                continue
            require(
                desc["type"] in ("loft", "quadratic"), "未知的测量曲面类型", part=key
            )
            n = row.get("density", desc["n"])
            require(
                all(type(x) is int and 1 <= x <= 5 for x in (n, desc["n"])),
                "density 需要 1 至 5 的整数",
            )
            loft = desc["type"] == "loft"
            names = ["section"] if loft else ["arcs", "poles", "cells", "bow"]
            names += ["split" + str(i) for i in range(desc.get("embroidery", 0))]
            base = {k: ar[key + "_" + k] for k in names}
            change = adjustments.get(key, {})
            prop = "span" if loft else "curvature"
            fields(change, "offset_mm " + prop)
            if prop in change:
                desc = dict(desc, **{prop: positive(change[prop], prop)})
            v, f = parts(desc, base, n)
            colors = ar[key + "_color"] if key + "_color" in available else None
            uv = ar[key + "_uv"] if key + "_uv" in available else None
            if uv is not None:
                require(
                    n == desc["n"] and uv.shape == (len(v), 2),
                    "有手绘 UV 时须保留拟合密度和对应顶点",
                    part=key,
                )
            if colors is not None:
                require(
                    colors.dtype == np.uint8
                    and colors.ndim == 2
                    and colors.shape[1] == 3,
                    "需要 8 位 sRGB 颜色",
                    part=key,
                )
                if n != desc["n"] and len(colors) > 1:
                    from scipy.spatial import cKDTree

                    original = parts(desc, base, desc["n"])[0]
                    require(len(original) == len(colors), "拟合着色数量不符", part=key)
                    colors = colors[cKDTree(original).query(v)[1]]
                require(len(colors) in (1, len(v)), "顶点颜色数量不符", part=key)
            art = None
            if colors is not None or uv is not None:
                art = np.ones((len(v), 6), np.float32)
                art[:, :2] = 0 if uv is None else uv
                if colors is not None:
                    rgb = colors.astype(float) / 255.0
                    art[:, 2:5] = np.where(
                        rgb < 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4
                    )
            info = {
                "kind": "measured",
                "group": desc.get("group", "unknown"),
                "surface": desc["type"],
                "key": key,
                "region": desc.get("region", desc.get("group", "unknown")),
                "adapter": adapter,
                "density": n,
                "fit_density": desc["n"],
                "measured_source": spec.get("source"),
                "available": len(keys),
                "_inputs": inputs,
                "_color_only": uv is None,
                "controls": control,
                "adjustment": change,
                "prefix": prefix,
            }
            if adapter == "nyxie_fusion06":
                v = design(v, desc["id"], control)
                info.update(material(desc))
            v = from_world(v) + vec(
                change.get("offset_mm", [0, 0, 0]), 3
            )
            part = Part(
                prefix + key,
                v,
                f,
                "#ffffff",
                row.get("locked", False),
                info,
                art=art,
                shading=normals(v, f),
            )
            if key in unwrap:
                from .uv import layout

                projected, _, _ = layout({part.name: part}, unwrap[key])
                part = projected[part.name]
            yield part
    require(inputs == [stamp(config), stamp(data)], "重建期间测量文件改变", "stale")


def summary(scene):
    sources = {}
    for p in scene.values():
        info = p.origin or {}
        if info.get("kind") != "measured":
            continue
        key = (info["_inputs"][0]["path"], info["prefix"])
        if key not in sources:
            sources[key] = {
                "inputs": info["_inputs"],
                "source": info["measured_source"],
                "prefix": info["prefix"],
                "adapter": info["adapter"],
                "controls": info["controls"],
                "available": info["available"],
                "selected": 0,
                "groups": Counter(),
                "surfaces": Counter(),
                "uv": 0,
                "colors": 0,
                "changed_density": [],
                "adjustments": {},
            }
        record = sources[key]
        record["selected"] += 1
        record["groups"][info["group"]] += 1
        record["surfaces"][info["surface"]] += 1
        record["uv"] += int(p.has_uv)
        record["colors"] += int(p.art is not None and not np.all(p.art[:, 2:] == 1))
        if info["density"] != info["fit_density"]:
            record["changed_density"].append(p.name)
        if info["adjustment"]:
            record["adjustments"][p.name] = info["adjustment"]
        record["selection"] = (
            "all_in_manifest" if record["selected"] == record["available"] else "subset"
        )
    return list(sources.values())
