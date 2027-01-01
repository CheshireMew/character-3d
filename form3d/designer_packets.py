"""Mesh packets and texture lifetimes for Designer's incremental viewport."""
from collections import OrderedDict
from io import BytesIO
from pathlib import Path
import secrets

import numpy as np
from PIL import Image

from .designer_recipe import catalog
from .serialization import b64
from .validation import require


def buffer(a, dtype="<f4"):
    return b64(np.ascontiguousarray(a, dtype=dtype))


def texture_png(file):
    # Keep the editable source and the export at their original resolution.
    with Image.open(file) as im:
        im.thumbnail((2048, 2048), Image.Resampling.LANCZOS)
        stream = BytesIO()
        im.convert("RGBA").save(stream, format="PNG", compress_level=1)
        return stream.getvalue()


class MeshPack:
    """Keep the baseline geometry. A frame can replace layers and remove or add whole pieces."""

    def __init__(self, db, base):
        self.base = base
        self.baseline = db.scene(base)
        self.design = db.design(base)
        self.index, self.images, self.urls = {}, {}, OrderedDict()
        self.parts = []
        for name, part in self.baseline.items():
            row, ix = self.row(name, part, self.baseline, self.design)
            self.parts.append(row)
            if ix is not None:
                self.index[name] = ix
        self.fixed = set(self.urls)
        self.catalog = catalog(self.baseline, self.design)
        self.preview_cache, self.last_rows, self.frame_id = {}, {}, None

    def image_url(self, path, texture):
        token = path or texture.tobytes()
        if token not in self.urls:
            url = "/texture/" + secrets.token_hex(10) + ".png"
            self.images[url] = Path(path) if path else token
            self.urls[token] = url
        else:
            self.urls.move_to_end(token)
        return self.urls[token]

    def retain_textures(self, saved):
        # A fully painted hairstyle may use more than 64 images in one frame.
        # Let the browser finish fetching both the new frame and its predecessor.
        limit = len(self.fixed) + 64
        if len(self.urls) <= limit:
            return
        active = {row[2] for rows in (self.last_rows, saved) for row in rows.values() if row[2]}
        for token, url in list(self.urls.items()):
            if len(self.urls) <= limit:
                break
            if token not in self.fixed and url not in active:
                self.urls.pop(token)
                self.images.pop(url)

    def row(self, name, part, scene, design):
        from .uv import split_corners
        from .delivery import vertex_tint

        p, ix = split_corners(part)
        style = design.get("materials", {}).get(name, {})
        origin = p.origin or {}
        color = (p.style or {}).get("base", p.color)
        opacity = origin.get("opacity", 1)
        if "color" in style:
            rgb = np.clip(style["color"][:3], 0, 1) ** (1 / 2.2)
            color = "#" + bytes(np.rint(rgb * 255).astype("u1")).hex()
            opacity = style["color"][3]
        row = dict(
            name=name,
            region=origin.get("region") or origin.get("kind", ""),
            originalSurface=origin.get("kind") == "base",
            color=color,
            positions=buffer(p.v),
            indices=buffer(p.f, "<u4"),
            normals=buffer(p.normals),
            bounds=part.bounds.tolist(),
            vertices=len(part.v),
            triangles=len(part.f),
            alpha=style.get("alpha", origin.get("alpha", "OPAQUE")),
            cutoff=style.get("cutoff", 0.5),
            opacity=opacity,
            metallic=style.get("metallic", origin.get("_metal", 0)),
            roughness=style.get("roughness", origin.get("_rough", 0.75)),
        )
        if "_wardrobe" in origin:
            row["wardrobe"] = origin["_wardrobe"]
        if ix is not None:
            row["sourceIds"] = buffer(ix, "<u4")
            if part.eye_rim is not None:
                row["eyeRim"] = part.eye_rim[0].tolist()
        if p.has_uv:
            row["uv"] = buffer(p.art[:, :2])
        tint = vertex_tint(p, scene, {name: ix} if ix is not None else {})
        if tint is not None:
            row["colors"] = buffer(tint)
        file = style.get("base") or origin.get("image")
        if p.has_uv and (file or p.texture is not None):
            row["texture"] = self.image_url(file, p.texture)
        return row, ix

    def image(self, path):
        require(path in self.images, "贴图已过期，请刷新工程", "not_found")
        data = self.images[path]
        if isinstance(data, Path):
            self.images[path] = data = texture_png(data)
        return data

    def packet(self, scene, design, expression=None, pose=None, previous=None, *, modeling=None):
        from .designer_hair_frame import head_frame as _head

        center, scale = _head(scene)
        if expression or pose:
            from .performance import pose_scene
            from .designer_motion import validate_pose

            request = pose or dict(expressions={expression: 1})
            validate_pose(scene, design, request)
            if modeling and modeling.get("links"):
                from .modeling.motion import posed
                scene = posed(scene,design,request,modeling)
            else:
                scene = pose_scene(scene, design, request)
        positions, normals, pieces, bounds = {}, {}, [], {}
        prior = self.last_rows if previous and previous == self.frame_id else {}
        saved, retained = {}, []
        for n, p in scene.items():
            old = self.baseline.get(n)
            style = design.get("materials", {}).get(n, {})
            last = prior.get(n)
            if last and p is last[0] and style == last[1] and (not last[2] or last[2] in self.images):
                retained.append(n)
                saved[n] = last
                continue
            if (
                old is None
                or p.color != old.color
                or p.v.shape != old.v.shape
                or style != self.design.get("materials", {}).get(n, {})
                or p.style != old.style
                or any(
                    (p.origin or {}).get(k) != (old.origin or {}).get(k)
                    for k in ("_metal", "_rough", "opacity", "alpha", "image", "_color_only", "_wardrobe")
                )
                or any(
                    getattr(p, k) is not getattr(old, k)
                    and not np.array_equal(getattr(p, k), getattr(old, k))
                    for k in ("art", "corners", "texture", "f")
                )
            ):
                row, ix = self.row(n, p, scene, design)
                pieces.append(row)
                saved[n] = (p, style, row.get("texture"))
            elif p.v is not old.v or not np.array_equal(p.shading, old.shading):
                positions[n] = buffer(p.v[self.index[n]] if n in self.index else p.v)
                if p.shading is not None or old.shading is not None:
                    normals[n] = buffer(p.normals[self.index[n]] if n in self.index else p.normals)
                bounds[n] = p.bounds.tolist()
        self.retain_textures(saved)
        self.last_rows = saved
        self.frame_id = secrets.token_hex(10)
        return dict(
            positions=positions,
            normals=normals,
            replacements=pieces,
            bounds=bounds,
            frameId=self.frame_id,
            retained=retained,
            headAnchor=dict(origin=center.tolist(), scale=scale),
            removed=sorted(self.baseline.keys() - scene.keys()),
            expressions=list(design.get("expressions", {})),
        )
