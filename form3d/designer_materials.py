"""Paint layers on UVs or directly on the projected model. Bake copies for preview and delivery."""

import base64
from dataclasses import replace
from functools import lru_cache
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageOps, ImageChops

from .eye import rgb
from .validation import require, fields


def catalog(scene):
    from .designer_masks import catalog as regions

    return dict(
        modes=["normal", "multiply", "screen", "dye"],
        regions=regions(scene),
        palettes=[
            dict(label="午夜蓝", colors=["#171525", "#263f85", "#715baa", "#f0c562", "#c63248", "#f2eafd"]),
            dict(label="春日", colors=["#401f36", "#784762", "#f69aa6", "#ffce99", "#93bb94", "#fff7e7"]),
            dict(label="海盐", colors=["#172941", "#387594", "#72c7cc", "#f7bd74", "#95acda", "#f1fbff"]),
            dict(label="雾灰", colors=["#171821", "#404659", "#68758d", "#aaa8be", "#d7d7e4", "#ffffff"]),
        ],
        resolution=[512, 1024, 2048],
    )


def fraction(x, label="不透明度"):
    require(type(x) in (float, int) and 0 <= x <= 1, label + "需在 0 到 1 之间")
    return x


def color(value):
    return tuple(round(v * 255) for v in rgb(value))


def projected(p):
    """Cylindrical unwrap, splitting only the UVs of triangles crossing the rear seam."""
    center = p.bounds.mean(0)
    x, y, z = (p.v - center).T
    art = np.ones((len(p.v), 6), dtype=np.float32) if p.art is None else p.art.copy()
    art[:, 0] = 0.5 + np.arctan2(x, -y) / (2 * np.pi)
    art[:, 1] = 0.5 - z / max(np.ptp(z), 0.001)
    corners = art[p.f, :2].copy()
    u = corners[:, :, 0]
    u[(np.ptp(u, axis=1) > 0.5)[:, None] & (u < 0.5)] += 1.0
    return art, corners


@lru_cache(maxsize=8)
def external(path, stamp, size):
    with Image.open(path) as src:
        src.thumbnail((size, size), Image.Resampling.LANCZOS)
        return src.convert("RGBA")


def background(p, style, resolution):
    image = style.get("base") or (p.origin or {}).get("image")
    if image:
        file = Path(image)
        base = external(str(file), file.stat().st_mtime_ns, resolution)
    elif p.texture is not None:
        with Image.open(BytesIO(p.texture.tobytes())) as src:
            src.thumbnail((resolution, resolution), Image.Resampling.LANCZOS)
            base = src.convert("RGBA")
    else:
        base = Image.new("RGBA", (resolution, resolution), "white")
    factor = color((p.style or {}).get("base", p.color))
    if "color" in style:
        factor = tuple(round(255 * a ** (1 / 2.2)) for a in style["color"][:3])
    return (
        base
        if factor == (255, 255, 255)
        else ImageChops.multiply(base, Image.new("RGBA", base.size, factor))
    )


def stamp_image(raw, size):
    require(
        isinstance(raw, str)
        and raw.startswith(
            ("data:image/png;base64,", "data:image/jpeg;base64,", "data:image/webp;base64,")
        ),
        "请提供 PNG、JPEG 或 WebP 贴图",
    )
    with Image.open(BytesIO(base64.b64decode(raw.split(",", 1)[1], validate=True))) as src:
        require(src.width * src.height <= 16800000, "导入的图片不能超过 1600 万像素")
        return src.convert("RGBA").resize(size, Image.Resampling.LANCZOS)


def placed_image(raw, size, placement):
    src = stamp_image(raw, size)
    fields(placement, "x y scale angle mirror")
    scale = placement.get("scale", 1)
    dx, dy = placement.get("x", 0), placement.get("y", 0)
    angle = placement.get("angle", 0)
    require(
        all(type(x) in (float, int) and np.isfinite(x) for x in (scale, dx, dy, angle))
        and 0.01 <= scale <= 4
        and max(abs(dx), abs(dy)) <= 1
        and abs(angle) <= 360,
        "贴图大小、角度或偏移超出范围",
    )
    require(type(placement.get("mirror", False)) is bool, "贴图镜像需要布尔值")
    if placement.get("mirror"):
        src = ImageOps.mirror(src)
    if (scale, dx, dy, angle) == (1, 0, 0, 0):
        return src
    # Inverse transform into a fixed canvas. Avoid allocating a huge rotated copy.
    w, h = size
    c, s = np.cos(np.deg2rad(angle)) / scale, np.sin(np.deg2rad(angle)) / scale
    x, y = w * (0.5 + dx), h * (0.5 + dy)
    return src.transform(
        size,
        Image.Transform.AFFINE,
        (c, s, w / 2 - c * x - s * y, -s, c, h / 2 + s * x - c * y),
        resample=Image.Resampling.BICUBIC,
    )


def ramp(size, first, gradient, region):
    fields(gradient, "color bias horizontal")
    x0, y0, x1, y1 = region.getbbox() if region is not None and region.getbbox() else (0, 0, *size)
    horizontal = gradient.get("horizontal", False)
    require(type(horizontal) is bool, "渐变方向需要布尔值")
    bias = fraction(gradient.get("bias", 0.5), "过渡位置")
    lower, upper, count = (x0, x1, size[0]) if horizontal else (y0, y1, size[1])
    t = np.interp(
        np.arange(count),
        [lower, lower + (upper - lower) * np.clip(bias, 0.001, 0.999), upper],
        [0.0, 0.5, 1.0],
    )
    t = (t * t * (3 - 2 * t))[:, None]
    rgb8 = np.rint(np.array(first) * (1.0 - t) + np.array(color(gradient["color"])) * t).astype("uint8")
    strip = rgb8[None, :, :] if horizontal else rgb8[:, None, :]
    return Image.fromarray(strip).resize(size, Image.Resampling.NEAREST).convert("RGBA")


def brush(canvas, stroke):
    from PIL import ImageFilter

    fields(stroke, "points color width erase opacity hardness mirror")
    points = np.asarray(stroke["points"], dtype=float)
    require(
        points.ndim == 2
        and points.shape[1] == 2
        and 0 < len(points) <= 32000
        and np.isfinite(points).all(),
        "笔触需要连续的 UV 点",
    )
    w, h = canvas.size
    require(
        type(stroke.get("mirror", False)) is bool and type(stroke.get("erase", False)) is bool,
        "镜像和橡皮需要布尔值",
    )
    diameter = max(1, round(fraction(stroke.get("width", 0.01), "笔刷尺寸") * min(w, h)))
    hardness = fraction(stroke.get("hardness", 1), "硬度")
    strength = fraction(stroke.get("opacity", 1), "笔刷浓度")
    if strength == 0:
        return
    pts = np.rint(np.clip(points, 0, 1) * [w - 1, h - 1]).astype(int)
    paths = [pts]
    if stroke.get("mirror"):
        mirrored = pts.copy()
        mirrored[:, 0] = w - 1 - mirrored[:, 0]
        paths.append(mirrored)
    extent = np.vstack(paths)
    left, top = np.maximum(0, extent.min(axis=0) - diameter - 1).tolist()
    right, bottom = np.minimum([w, h], extent.max(axis=0) + diameter + 2).tolist()
    rect = (left, top, right, bottom)
    coverage = Image.new("L", (right - left, bottom - top))
    draw = ImageDraw.Draw(coverage)
    width = max(1, round(diameter * (0.47 + 0.53 * hardness)))
    radius = (width - 1) / 2
    for path in paths:
        coords = list(map(tuple, (path - [left, top]).tolist()))
        if len(coords) > 1:
            draw.line(coords, fill=255, width=width, joint="curve")
        for x, y in (coords[0], coords[-1]):
            if width == 1:
                draw.point((x, y), fill=255)
            else:
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
    if hardness < 1:
        coverage = coverage.filter(ImageFilter.GaussianBlur(max(0.01, diameter * (1 - hardness) * 0.15)))
    if strength < 1:
        coverage = coverage.point(lambda v: round(v * strength))
    if stroke.get("erase"):
        old = canvas.crop(rect)
        old.putalpha(ImageChops.multiply(old.getchannel("A"), ImageOps.invert(coverage)))
        canvas.paste(old, (left, top))
    else:
        paint = Image.new("RGBA", coverage.size, color(stroke["color"]))
        paint.putalpha(coverage)
        canvas.alpha_composite(paint, (left, top))


def layer_image(layer, size, region=None):
    fields(
        layer,
        "id label visible opacity mode color image placement strokes fill sample tolerance region ramp",
    )
    if layer.get("image"):
        canvas = placed_image(layer["image"], size, layer.get("placement", {}))
    elif layer.get("fill") and layer.get("ramp"):
        canvas = ramp(size, color(layer["color"]), layer["ramp"], region)
    else:
        canvas = Image.new("RGBA", size, color(layer["color"]) if layer.get("fill") else (0, 0, 0, 0))
    for stroke in layer.get("strokes", []):
        brush(canvas, stroke)
    return canvas


def compose(base, layers, part=None):
    canvas = base.convert("RGB")
    for layer in layers:
        if not layer.get("visible", True):
            continue
        if layer.get("region") and (not part or (part.origin or {}).get("kind") != "base"):
            continue
        region = None
        if layer.get("region"):
            from .designer_masks import mask as region_mask

            region = region_mask(part, layer["region"], base.size)
        ink = layer_image(layer, base.size, region)
        amount = fraction(layer.get("opacity", 1))
        mask = ink.getchannel("A").point(lambda x: x * amount)
        if region is not None:
            mask = ImageChops.multiply(mask, region)
        sample = layer.get("sample")
        if sample:
            delta = ImageChops.difference(base.convert("RGB"), Image.new("RGB", base.size, color(sample)))
            r, g, b = delta.split()
            high = ImageChops.lighter(ImageChops.lighter(r, g), b)
            threshold = max(1.0, fraction(layer.get("tolerance", 0.2)) * 255.0)
            mask = ImageChops.multiply(mask, high.point(lambda x: min(255, max(0, (threshold - x) * 8))))
        mode = layer.get("mode", "normal")
        source = ink.convert("RGB")
        if mode == "dye":
            # Preserve folds and highlights in dark or light areas when recolouring.
            luma = ImageOps.grayscale(canvas)
            coverage = np.asarray(mask.resize((180, 180))) > 8
            bright = np.asarray(luma.resize((180, 180)))[coverage]
            median = max(8, int(np.median(bright))) if bright.size else 128
            shade = luma.point(lambda a: min(255.0, (a + 25.0) / (median + 25.0) * 192))
            source = ImageChops.multiply(source, Image.merge("RGB", (shade, shade, shade)))
        elif mode == "multiply":
            source = ImageChops.multiply(canvas, source)
        elif mode == "screen":
            source = ImageChops.screen(canvas, source)
        else:
            require(mode == "normal", "不支持的图层混合模式")
        canvas.paste(source, mask=mask)
    canvas.putalpha(base.getchannel("A"))
    return canvas


def png(image):
    out = BytesIO()
    image.save(out, "PNG", compress_level=2)
    return np.frombuffer(out.getvalue(), dtype=np.uint8)


def paint(scene, config, design, baseline=()):
    fields(config, "parts")
    output = dict(scene)
    require(isinstance(config.get("parts", {}), dict), "材质需按部件指定")
    for name, spec in config.get("parts", {}).items():
        # A wearable can be stored, then temporarily removed while its paint stays in the recipe.
        if name not in scene:
            require(
                name in baseline
                or name.startswith(("wear.", "hair.strand."))
                or name
                in (
                    "hair.front",
                    "hair.back",
                    "hair.foundation",
                    "top",
                    "skirt",
                    "socks",
                    "top.clasp",
                    "top.gem",
                ),
                "找不到要绘制的部件",
                part=name,
            )
            continue
        fields(spec, "layers resolution gradient metallic roughness")
        p = scene[name]
        require(not p.locked, "部件已锁定", "locked", part=name)
        style = design.setdefault("materials", {}).setdefault(name, {})
        for k in ("metallic", "roughness"):
            if k in spec:
                style[k] = fraction(spec[k], "材质值")
        art, corners, origin = p.art, p.corners, dict(p.origin or {})
        layers = spec.get("layers", [])
        require(isinstance(layers, list) and len(layers) <= 64, "最多支持 64 层")
        if layers:
            res = spec.get("resolution", 1024)
            require(res in (512, 1024, 2048), "贴图尺寸可选 512、1024 或 2048")
            if not p.has_uv:
                art, corners = projected(p)
                origin.pop("_color_only", None)
            tex = compose(background(p, style, res), layers, p)
            # The packed PNG identifies this revision even on procedural surfaces
            # without a source file. Otherwise the render cache can reuse the old dye.
            origin.update(_baked=True, _color=[1.0, 1.0, 1.0, 1.0])
            opacity = style.get("color", [1, 1, 1, origin.get("opacity", 1.0)])[3]
            if opacity < 1:
                tex.putalpha(tex.getchannel("A").point(lambda a: a * opacity))
                origin["opacity"] = 1.0
                if "alpha" not in style:
                    style["alpha"] = "BLEND"
            design.get("_files", {}).pop("materials/" + name + "/base", None)
            for k in ("color", "pattern", "base"):
                style.pop(k, None)
            origin.pop("image", None)
            # Keep alpha test from the source so a paint stroke never fills discarded fabric.
            p = replace(
                p,
                color="#ffffff",
                texture=png(tex),
                style=dict(p.style, base="#ffffff") if p.style else None,
            )
        gradient = spec.get("gradient")
        if gradient:
            fields(gradient, "color start end amount")
            low = fraction(gradient.get("start", 0.5))
            high = fraction(gradient.get("end", 1.0))
            require(low < high, "渐变起点须小于终点")
            tone = np.array(rgb(gradient["color"])) ** 2.2
            t = (p.bounds[1, 2] - p.v[:, 2]) / max(0.001, np.ptp(p.v[:, 2]))
            mix = np.clip((t - low) / (high - low), 0, 1)[:, None]
            mix = mix * mix * (3 - 2 * mix) * fraction(gradient.get("amount", 1))
            if art is None:
                art = np.ones((len(p.v), 6), dtype="f")
                art[:, :2] = 0
                origin["_color_only"] = True
            else:
                art = art.copy()
            art[:, 2:5] *= (1 - mix) + mix * tone
        output[name] = replace(p, art=art, corners=corners, origin=origin)
    return output, design
