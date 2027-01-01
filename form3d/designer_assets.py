"""Portable recipes use data URLs. The editor and revisions share image references."""
from copy import deepcopy
from hashlib import sha256

from .validation import fields, require

PREFIX = "form3d-image:"


def layers(recipe):
    materials = recipe.get("materials", {})
    require(isinstance(materials, dict) and isinstance(materials.get("parts", {}), dict), "材质需按部件指定")
    for part in materials.get("parts", {}).values():
        require(isinstance(part, dict) and isinstance(part.get("layers", []), list), "请提供材质图层列表")
        for layer in part.get("layers", []):
            require(isinstance(layer, dict), "材质图层无效")
            if layer.get("image"):
                require(isinstance(layer["image"], str), "贴图需要图片数据或工程引用")
                yield layer


def stage(db, image):
    require(isinstance(image, str) and image.startswith("data:image/"), "需要内嵌图片")
    ref = PREFIX + sha256(image.encode("ascii")).hexdigest()
    db.pending_images[ref] = image
    return ref


def fetch(db, ref):
    require(isinstance(ref, str) and ref.startswith(PREFIX), "贴图引用无效")
    if ref in db.pending_images:
        return db.pending_images[ref]
    sql = db.connect()
    if sql.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='designer_images'").fetchone():
        row = sql.execute("SELECT image FROM designer_images WHERE ref=?", (ref,)).fetchone()
        if row:
            return row[0]
    require(False, "找不到工程贴图，请重新导入", "mapping", image=ref)


def convert(db, recipe, *, compact):
    if not recipe.get("materials"):
        return recipe
    if not any(layer["image"].startswith(PREFIX) != compact for layer in layers(recipe)):
        return recipe
    result = dict(recipe, materials=deepcopy(recipe["materials"]))
    resolved = {}
    for layer in layers(result):
        raw = layer["image"]
        if raw.startswith(PREFIX) != compact:
            if raw not in resolved:
                resolved[raw] = stage(db, raw) if compact else fetch(db, raw)
            layer["image"] = resolved[raw]
    return result


def persist(db, sql, controls):
    recipe = controls["recipe"] = convert(db, controls["recipe"], compact=True)
    refs = {layer["image"] for layer in layers(recipe)}
    if refs:
        sql.execute("CREATE TABLE IF NOT EXISTS designer_images(ref TEXT PRIMARY KEY, image TEXT NOT NULL)")
        for ref in refs:
            if ref in db.pending_images:
                sql.execute("INSERT OR IGNORE INTO designer_images VALUES (?,?)", (ref, db.pending_images[ref]))
            else:
                require(sql.execute("SELECT 1 FROM designer_images WHERE ref=?", (ref,)).fetchone(),
                        "缺少引用的贴图", "mapping", image=ref)
    return refs


def apply_patch(recipe, patch):
    """Replace only edited parts. Integers reuse layers of the same immutable base part."""
    require(isinstance(patch, dict), "材质增量需要按部件指定")
    parts = dict(recipe.get("materials", {}).get("parts", {}))
    for name, spec in patch.items():
        if spec is None:
            parts.pop(name, None)
            continue
        fields(spec, "layers resolution gradient metallic roughness")
        row = dict(spec)
        if "layers" in row:
            old = parts.get(name, {}).get("layers", [])
            updated = []
            for item in row["layers"]:
                if type(item) is int:
                    require(0 <= item < len(old), "引用的材质图层不存在", "stale")
                    item = old[item]
                require(isinstance(item, dict), "材质图层无效")
                updated.append(item)
            row["layers"] = updated
        parts[name] = row
    return dict(parts=parts) if parts else {}
