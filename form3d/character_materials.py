"""Resolve material channels for preview and delivery without modifying the source."""

from dataclasses import replace

from .validation import require


def painted(scene, design):
    """Resolve the same channels for material review and delivery without editing the source."""
    from .uv import split_corners

    result = {}
    for name, part in scene.items():
        p = split_corners(part)[0]
        if p.texture is not None:
            p = replace(p, origin=dict(p.origin, _png=p.texture, _albedo=[0, len(p.texture)]))
        result[name] = p
    for n, style in design.get("materials", {}).items():
        if n not in scene:
            continue
        p = result[n]
        info = dict(p.origin or {})
        if info.get("_baked"):
            style = {k: v for k, v in style.items() if k not in ("base", "color")}
        maps = {}
        for k, key in (("base", "_albedo"), ("normal", "_normal"), ("orm", "_mr"), ("emissive", "_emissive")):
            if k in style:
                require(p.has_uv, "材质预览需要部件含 UV", part=n)
                if k == "base":
                    info.pop("_png", None)
                entry = design["_files"][f"materials/{n}/{k}"]
                info[key] = [0, entry["size"]]
                maps[key] = entry
        if "pattern" in style:
            from .patterns_pbr import maps as make_maps

            require(p.has_uv, "程序纹理需要已展开的 UV", part=n)
            info["_decoded"] = make_maps(style["pattern"])
            for key, payload in info["_decoded"].items():
                info[key] = [0, len(payload)]
        if "orm" in style:
            info["_occlusion"] = info["_mr"]
            maps["_occlusion"] = maps["_mr"]
        if "color" in style:
            info.pop("opacity", None)
            if style["color"][3] < 1:
                info.setdefault("alpha", "BLEND")
        info["_maps"] = maps
        for k, attr in (
            ("alpha", "alpha"),
            ("cutoff", "_cutoff"),
            ("roughness", "_rough"),
            ("metallic", "_metal"),
            ("color", "_color"),
            ("finish", "_finish"),
            ("normal_scale", "_normal_scale"),
            ("occlusion_strength", "_occlusion_strength"),
            ("emissive_factor", "_emissive_factor"),
        ):
            if k in style:
                info[attr] = style[k]
        if "double_sided" in style:
            info["single_sided"] = not style["double_sided"]
        result[n] = replace(p, origin=info)
    return result
