"""Transfer the shared Blender paint layer onto the indexed playback UVs."""
import json
import tempfile
from pathlib import Path

import bpy
import numpy as np


def pixels(image):
    data = np.empty(image.size[0] * image.size[1] * 4, 'f')
    image.pixels.foreach_get(data)
    return data.reshape(image.size[1], image.size[0], 4)


def paint_atlas(gl, name, image, overlay):
    tag = image["Form3D.Layer"]
    remap = Path(bpy.path.abspath(image["Form3D.Lookup"]))
    with np.load(remap, allow_pickle=False) as lookup:
        table = lookup["xy"]
    entry = next(im for im in gl.d["images"] if im.get("name") == name)
    view = gl.d["bufferViews"][entry["bufferView"]]
    start = view.get("byteOffset", 0)
    # The indexed rig supplies the unpainted atlas every time. Do not compound edits.
    path = Path(tempfile.gettempdir()) / ("paint-" + tag + ".png")
    path.write_bytes(gl.bin[start:start + view["byteLength"]])
    base = bpy.data.images.load(str(path), check_existing=False)
    data = pixels(base)
    if data.shape[:2] != table.shape[:2]:
        raise ValueError("实时贴图尺寸和母版映射不匹配 " + tag)
    scale = np.array(overlay.shape[1::-1], "f")
    for y in range(0, len(data), 96):
        uv = table[y:y + 96]
        xy = np.clip(uv.astype('f') * (scale / 65535) - .5, 0, scale - 1)
        ij = xy.astype('i')
        dr = xy - ij
        colour = np.zeros((*ij.shape[:2], 4), 'f')
        for dx in (0, 1):
            for dy in (0, 1):
                samp = overlay[np.minimum(ij[..., 1]+dy, overlay.shape[0]-1),
                               np.minimum(ij[..., 0]+dx, overlay.shape[1]-1)]
                alpha = samp[..., 3] * (1 - abs(dr[..., 0]-dx)) * (1 - abs(dr[..., 1]-dy))
                colour[..., :3] += samp[..., :3] * alpha[..., None]
                colour[..., 3] += alpha
        valid = uv.any(axis=-1)
        tile = data[y:y+96, :, :3]
        tile[valid] = (tile * (1-colour[..., 3:]) + colour[..., :3])[valid]
    base.pixels.foreach_set(data.ravel())
    base.file_format = 'PNG'
    base.save()
    entry.update(bufferView=gl.view(path.read_bytes()), mimeType="image/png")


def sync(gl, materials):
    params = {}
    for im in list(bpy.data.images):
        if not im.get("Form3D.Layer"):
            continue
        group = bpy.data.node_groups[im["Form3D.Group"]]
        tint = list(group.nodes["Form3D.Tint"].outputs[0].default_value)[:3]
        roughness = float(group.nodes["Form3D.Roughness"].outputs[0].default_value)
        names = json.loads(im["Form3D.Parts"])
        pixels4 = pixels(im)
        painted = bool(np.any(pixels4[..., 3] > 0.))
        if painted:
            paint_atlas(gl, im["Form3D.Layer"] + "-C", im, pixels4)
        del pixels4
        for name in names:
            if name not in materials or name in params or name == 'Hair':
                raise ValueError("共用材质绑定不一致 " + name)
            params[name] = dict(tint=tint, roughness=roughness, painted=painted)
            pbr = materials[name]['pbrMetallicRoughness']
            rgba = pbr.get('baseColorFactor', [1., 1., 1., 1.])
            pbr['baseColorFactor'] = [min(1., max(0., c * m)) for c, m in zip(rgba, tint)] + [rgba[3]]
            pbr['roughnessFactor'] = min(1., max(0., pbr.get('roughnessFactor', 1.) * roughness))
    return params
