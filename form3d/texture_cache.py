"""Load and cache embedded GLB and baked textures for rendering."""

from io import BytesIO
from pathlib import Path

from .validation import require


def texture(ctx, cache, info, key):
    """Read only the requested embedded image. Never mix revisions."""
    from PIL import Image

    embedded = info.get("_png") if key == "_albedo" else None
    payload = info.get("_decoded", {}).get(key)
    if payload is not None:
        token = ("glb", payload, key)
    elif embedded is not None:
        token = (
            ("baked", embedded.tobytes())
            if info.get("_baked") or not info.get("file")
            else ("embedded", info["file"]["path"], info["file"]["modified_ns"], info["object"])
        )
    else:
        runtime = info["_maps"][key] if key in info.get("_maps", {}) else info["_runtime"]
        path = Path(runtime["path"])
        stamp = path.stat()
        require(
            stamp.st_size == runtime["size"] and str(stamp.st_mtime_ns) == str(runtime["mtime"]),
            "播放版已变化，请从已登记版本重新创建检查场景",
            "stale",
        )
        start, count = info[key]
        # Colour and emissive can use the exact same source. The latter only
        # reads RGB, so retain alpha for either bind order.
        slot = "_albedo" if key == "_emissive" else key
        token = (path, stamp.st_mtime_ns, start, count, slot)
    if token not in cache:
        if payload is not None:
            stream = BytesIO(payload)
        elif embedded is not None:
            stream = BytesIO(embedded.tobytes())
        else:
            with path.open("rb") as f:
                f.seek(start)
                stream = BytesIO(f.read(count))
        with Image.open(stream) as im:
            im.thumbnail((2048, 2048))
            alpha = key in ("_albedo", "_emissive") and ("A" in im.getbands() or "transparency" in im.info)
            # Bound by actual base-level bytes. A fixed 16-entry eviction
            # loop re-decoded the entire costume for every camera.
            limit = (224 << 20) - im.width * im.height * (4 if alpha else 3)
            used = sum(t.width * t.height * t.components for t in cache.values())
            while cache and (used > limit or len(cache) >= (16 if embedded is not None else 64)):
                old = cache.pop(next(iter(cache)))
                used -= old.width * old.height * old.components
                old.release()
            tex = ctx.texture(
                im.size, 4 if alpha else 3, im.convert("RGBA" if alpha else "RGB").tobytes(), alignment=1
            )
            tex.build_mipmaps()
            cache[token] = tex
    cache[token] = cache.pop(token)
    return cache[token]
