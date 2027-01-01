"""Coordinated character presets built from the current template's own geometry."""
from copy import deepcopy

# shape, hairstyle, outfit, hair root, ends, iris, fabric, trim, accent
_STYLES = [
    ("stargazer", "long", "midnight", "#292640", "#6368bb", "#5695dc", "#272847", "#edc685", "#9a3c71"),
    ("archer", "pony", "garden", "#955643", "#dfa47b", "#348079", "#467260", "#e2d0a4", "#803e31"),
    ("ranger", "crop", "midnight", "#475875", "#a8c5cf", "#8eafdf", "#373952", "#c6ccda", "#244883"),
    ("familiar", "softBob", "berry", "#302942", "#565ba3", "#c42b43", "#30283f", "#ceacd3", "#c78755"),
    ("poet", "princess", "midnight", "#605281", "#c6acd2", "#a64977", "#502547", "#eeb791", "#a24b6f"),
    ("gardener", "twin", "garden", "#bb7382", "#ffcaaa", "#71ab93", "#f7e2ca", "#cd9199", "#567e79"),
    ("keeper", "softBob", "garden", "#4a342f", "#9d5652", "#c08138", "#714539", "#edcb99", "#9b614f"),
]


def nocturne_paint(sick):
    """Editable ruby eyes and soft cheek and lip tints in the stock atlas."""

    def tint(region, label, color, opacity=1.0, *, end=None, mode="normal", bias=0.5):
        layer = dict(
            id="style." + region,
            label=label,
            color=color,
            opacity=opacity,
            fill=True,
            visible=True,
            mode=mode,
        )
        if sick:
            layer["region"] = region
        if end:
            layer["ramp"] = dict(color=end, bias=bias)
        return layer

    iris = tint("iris", "赤晶虹膜", "#370b28", 0.95, end="#ff4257", bias=0.52, mode="dye")
    if sick:
        return {
            "face": dict(
                resolution=2048,
                layers=[
                    tint("skin", "暖瓷肤色", "#fff5f0", 0.24),
                    tint("blush", "柔粉腮红", "#f88b98", 0.34),
                    tint("lips", "唇线", "#de737a", 0.16, mode="dye"),
                    tint("brows", "冷棕眉", "#482736", 0.82),
                    tint("lashes", "深色眼线", "#331522", 0.83),
                    iris,
                    tint("pupil", "竖瞳", "#270717", 0.9, end="#79132a"),
                    tint("glint", "眼中亮斑", "#fffafa", 0.82, mode="screen"),
                ],
            )
        }
    return {key: dict(resolution=512, layers=[deepcopy(iris)]) for key in ("head.iris.L", "head.iris.R")}


def looks(catalog):
    shapes = {p["id"]: p for p in catalog["presets"]}
    hair = {p["id"]: p["config"] for p in catalog.get("strands", {}).get("presets", [])}
    outfits = {p["id"]: p["config"] for p in catalog.get("wardrobe", {}).get("presets", [])}
    areas = catalog.get("materials", {}).get("regions", {})
    result = []
    if "nocturne" in shapes and "nocturne" in hair and "nocturne" in outfits:
        components = dict(
            strands=deepcopy(hair["nocturne"]),
            wardrobe=deepcopy(outfits["nocturne"]),
            materials=dict(parts=nocturne_paint("face" in areas)),
        )
        result.append(
            dict(
                id="nocturne",
                label="夜曲",
                swatches=["#211c2e", "#3b508a", "#c51b36", "#252332", "#a997d9"],
                values=shapes["nocturne"]["values"],
                recipe=components,
            )
        )
    for name, style, outfit, root, tip, iris, fabric, trim, accent in _STYLES:
        if name not in shapes or style not in hair or outfit not in outfits:
            continue
        groups = [dict(g, color=root, tipColor=tip) for g in hair[style]["groups"]]
        wardrobe = deepcopy(outfits[outfit])
        for part, row in wardrobe.items():
            if part in ("top", "skirt", "cape"):
                row.update(color=fabric, trim=trim)
            elif part in ("bow", "brooch", "belt", "pin"):
                row.update(color=accent if part != "pin" else trim, trim=trim)
            elif part in ("ears", "tail"):
                row.update(color=root)
        layer = dict(
            id="style.iris", label="虹膜颜色", mode="dye", color=iris, fill=True, visible=True, opacity=0.92
        )
        if "face" in areas:
            tints = {"face": dict(layers=[dict(layer, region="iris")])}
        else:
            tints = {k: dict(resolution=512, layers=[dict(layer)]) for k in ("head.iris.L", "head.iris.R")}
        recipe = dict(
            strands=dict(preset=style, groups=groups), wardrobe=wardrobe, materials=dict(parts=tints)
        )
        result.append(
            dict(
                id=name,
                label=shapes[name]["label"],
                swatches=[root, tip, iris, fabric, trim],
                values=shapes[name]["values"],
                recipe=recipe,
            )
        )
    return result
