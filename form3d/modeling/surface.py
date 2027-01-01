"""Paint, steer normals and inspect independent surface channels without moving the mesh."""

from dataclasses import replace
import numpy as np
import igl
from scipy import sparse
from ..validation import fields, require, vec, positive
from ..character import prepare
from .selectors import ids
from .deform import unit

OPTIONS = "part [reference material color flow zones]"
DIAG = "part [vertices light limit]"


def rgb(color):
    require(isinstance(color, str) and color.startswith("#") and len(color) == 7, "颜色应为 #rrggbb")
    return (np.array(list(bytes.fromhex(color[1:]))) / 255.0) ** 2.2


def paint_buffer(p):
    if p.art is not None:
        return p.art.copy()
    return np.c_[np.zeros((len(p.v), 2)), np.ones((len(p.v), 4))]


def strands(p, r):
    require(p.has_uv, "发流着色需要沿发长的 UV")
    art = p.art.copy()
    u, t = art[:, :2].T
    base = rgb(r.get("color", p.color))
    shade = rgb(r["shadow"]) if r.get("shadow") else base * 0.48
    highlight = rgb(r["highlight"]) if r.get("highlight") else 0.6 * base + 0.4
    lines = np.sin(47 * u + np.sin(5 * t)) * np.sin(28 * u + 1.6 * t)
    band = r.get("band", 0.42)
    width = positive(r.get("width", 0.086), "width")
    offset = np.sin(4 * u + t) * 0.035 + lines * 0.02
    shine = np.exp(-(((t - band + offset) / width) ** 2)) * (0.44 + 0.21 * lines)
    weight = np.clip(0.36 + 0.6 * np.sin(np.pi * t) + lines * r.get("contrast", 0.12), 0, 1)
    pigment = shade + (base - shade) * weight[:, None]
    art[:, 2:5] = np.clip(pigment + (highlight - pigment) * shine[:, None], 0, 1)
    return replace(p, art=art, color="#ffffff")


def palette(ref):
    from PIL import Image
    from ..file_info import stamp

    fields(ref, "image crop")
    source = stamp(ref["image"])
    with Image.open(source["path"]) as im:
        im = im.convert("RGBA")
        if "crop" in ref:
            a, b, c, d = ref["crop"]
            require(0 <= a < c <= im.width and 0 <= b < d <= im.height, "采样区域越界")
            im = im.crop((a, b, c, d))
        im.thumbnail((256, 256))
        a = np.asarray(im)
    pixels = a[a[:, :, 3] > 127, :3]
    require(len(pixels), "材质参考区域为空")
    s = pixels @ np.array([0.2126, 0.7152, 0.0722])
    order = np.argsort(s)
    result = {}
    for k, q in (("shadow", 0.12), ("color", 0.55), ("highlight", 0.94)):
        i = int(q * len(s))
        h = max(1, int(0.04 * len(s)))
        sample = pixels[order[max(0, i - h) : i + h]]
        result[k] = "#" + bytes(np.median(sample, 0).astype(np.uint8)).hex()
    return result, source


def smooth(p, normal, steps):
    a = (p.graph + p.graph.T).astype(float)
    a.data[:] = 1
    avg = sparse.diags(1 / np.maximum(1, np.asarray(a.sum(1)).ravel())) @ a
    for _ in range(steps):
        normal = unit(normal + avg @ normal)
    return normal


def shade(ctx, r):
    fields(r, "kind part reference material color flow zones")
    p = ctx.part(r["part"])
    require(not p.locked, "部件已锁定", "locked")
    spec = {}
    report = {}
    if "reference" in r:
        spec, source = palette(r["reference"])
        report = dict(palette=spec, reference=source)
        ctx.state["recipes"]["palette." + p.name] = dict(kind="palette", part=p.name, **report)
    if r.get("flow") is not None:
        fields(r["flow"], "color shadow highlight width band contrast")
        p = strands(p, {**spec, **({"color": r["color"]} if "color" in r else {}), **r["flow"]})
    elif spec or "color" in r:
        p = replace(p, color=r.get("color", spec.get("color")))
    art = None
    normal = None
    zones = []
    for z in r.get("zones", []):
        fields(z, "vertices trace normal center_mm smooth blend shadow tint outline_mm")
        if "trace" in z:
            trace = ctx.state["traces"][z["trace"]]
            require(trace["part"] == p.name, "分区标记与部件不一致")
            z = dict(z, vertices=trace["vertices"])
        index = ids(z, len(p.v)) if "vertices" in z else np.arange(len(p.v))
        blend = z.get("blend", 1)
        require(0 <= blend <= 1, "混合权重超出范围")
        weight = np.full(len(index), blend)
        if "outline_mm" in z:
            from scipy.sparse.csgraph import dijkstra

            radius = positive(z["outline_mm"], "outline_mm")
            d = dijkstra(p.graph, indices=index, min_only=True, directed=False, limit=radius)
            index = np.flatnonzero(d < radius)
            weight = blend * (1 - d[index] / radius)
        if set(z) & {"normal", "center_mm", "smooth"}:
            if normal is None:
                normal = (
                    p.normals.copy()
                    if p.shading is None
                    else np.where(
                        np.linalg.norm(p.shading, axis=1)[:, None] > 0, p.shading, p.normals
                    ).copy()
                )
            if z.get("normal") == "reset":
                target = p.geometric_normals[index]
            elif "normal" in z:
                target = unit(vec(z["normal"]))
            elif "center_mm" in z:
                target = unit(p.v[index] - vec(z["center_mm"]))
            else:
                require(1 <= z["smooth"] <= 100, "法线平滑次数应为 1 到 100")
                target = smooth(p, normal, z["smooth"])[index]
            updated = unit(normal[index] + weight[:, None] * (target - normal[index]))
            require(np.all(np.linalg.norm(updated, axis=1) > 0.99), "法线不能为零")
            normal[index] = updated
        if set(z) & {"shadow", "tint", "outline_mm"}:
            if art is None:
                art = paint_buffer(p)
            shadow = z.get("shadow", 0.85 if "outline_mm" in z else 0)
            require(0 <= shadow <= 1, "阴影系数超出范围")
            factor = (1 - shadow) * rgb(z.get("tint", "#ffffff"))
            art[index, 2:5] *= 1 + weight[:, None] * (factor - 1)
        zones.append(len(index))
    if normal is not None:
        p = replace(p, shading=normal)
    if art is not None:
        o = dict(p.origin or {})
        if not p.has_uv:
            o["_color_only"] = True
        p = replace(p, art=art, origin=o)
    ctx.scene[p.name] = p
    mat = ctx.design.get("materials", {}).get(p.name, {}).copy()
    if "material" in r:
        for k, v in r["material"].items():
            if v is None:
                mat.pop(k, None)
            else:
                mat[k] = v
    if "flow" in r:
        mat.setdefault("finish", dict(kind="hair", strength=0.25, width=0.12))
    if ("color" in r or spec or "flow" in r) and "color" not in r.get("material", {}):
        mat["color"] = [*rgb(p.color).tolist(), 1.0]
    if mat or "material" in r:
        ctx.design = prepare(ctx.scene, dict(materials={p.name: mat or None}), ctx.design)
    return dict(part=p.name, zones=zones, material=mat, **report)


def diagnose(ctx, r):
    fields(r, "kind part vertices light limit")
    p = ctx.part(r["part"])
    index = ids(r, len(p.v)) if "vertices" in r else np.arange(len(p.v))
    n = p.geometric_normals
    count = r.get("limit", 8)
    require(type(count) is int and 1 <= count <= 128, "诊断数量超出范围")

    def peaks(values):
        i = index[np.argsort(values[index])[::-1][:count]]
        return [
            dict(vertex=int(k), at_mm=p.v[k].tolist(), value=float(values[k]))
            for k in i
            if values[k] > 1.0e-6
        ]

    def angle(a, b):
        return np.degrees(np.arccos(np.clip((a * b).sum(1), -1, 1)))

    a = (
        n
        if p.shading is None
        else np.where(np.linalg.norm(p.shading, axis=1)[:, None] > 0.01, unit(p.shading), n)
    )
    faces = p.v[p.f]
    fn = unit(np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]))
    curvature = np.zeros(len(p.v))
    np.maximum.at(curvature, p.f.ravel(), angle(n[p.f.ravel()], np.repeat(fn, 3, axis=0)))
    light = unit(vec(r.get("light", [1, -0.2, 0.2])))
    diff = abs(np.maximum(a @ light, 0) - np.maximum(n @ light, 0))
    material = ctx.design.get("materials", {}).get(p.name, {})
    uv = {}
    contrast = np.zeros(len(p.v))
    if p.has_uv:
        coords = p.corners if p.corners is not None else p.art[p.f, :2]
        u, v, w = coords.transpose(1, 0, 2)
        area = abs((v - u)[:, 0] * (w - u)[:, 1] - (v - u)[:, 1] * (w - u)[:, 0])
        density = np.sqrt(area / np.maximum(igl.doublearea(p.v, p.f), 1e-12))
        uv = dict(
            collapsed=int((area < 1e-12).sum()),
            density_per_mm=np.percentile(density, [5, 50, 95]).tolist(),
        )
    if p.art is not None:
        edges = igl.edges(p.f)
        i, j = edges.T
        delta = np.linalg.norm(p.art[i, 2:5] - p.art[j, 2:5], axis=1)
        for end in (i, j):
            np.maximum.at(contrast, end, delta)
    return dict(
        part=p.name,
        geometry_turn_deg=peaks(curvature),
        normal_override_deg=peaks(angle(n, a)),
        side_light_delta=peaks(diff),
        vertex_color_jump=peaks(contrast),
        uv=uv,
        texture_channels=[k for k in ("base", "normal", "orm", "emissive", "pattern") if k in material],
        embedded_texture=p.texture is not None,
        render_effects={
            k: material[k] for k in ("finish", "outline", "metallic", "roughness") if k in material
        },
    )
