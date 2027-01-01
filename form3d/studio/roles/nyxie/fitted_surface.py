"""Preserve the evaluated jaw seam, its skin weights and dynamic face deltas."""
from pathlib import Path

import bpy
import numpy as np


def mark_sources(face, throat):
    # Only the transient Blender background scene receives these point IDs.
    for obj, key in [(face, "NX.SourceFace"), (throat, "NX.SourceThroat")]:
        mesh = obj.data
        layer = mesh.attributes.get(key) or mesh.attributes.new(key, "INT", "POINT")
        layer.data.foreach_set("value", np.arange(1, len(mesh.vertices)+1, dtype="i"))
        mesh.update()
        obj.update_tag()


def splice(face, patch, ids, arr):
    mesh = face.evaluated_get(bpy.context.evaluated_depsgraph_get()).data

    def field(name, width=1, kind="f"):
        return arr(mesh.attributes[name].data, "value" if width == 1 else "vector", width, kind)[ids]

    origin = field("NX.SourceFace", kind="i") - 1
    throat = field("NX.SourceThroat", kind="i") - 1
    ring = field("F08.Ring", kind="?")
    # Welded IDs can be averaged. The explicit ring address survives in
    # the patch input, so resolve these vertices from their positions.
    if ring.any():
        src = arr(face.data.vertices)
        boundary = np.flatnonzero(arr(face.data.attributes["F08.Ring"].data, "value", 1, "?"))
        pts = arr(mesh.vertices)[ids[ring]]
        dist = np.sum((pts[:, None, :] - src[boundary][None, :, :])**2, 2)
        origin[ring] = boundary[dist.argmin(1)]
        throat[ring] = -1
    use = throat >= 0
    if not use.any() or (origin[~use] < 0).any():
        raise ValueError("下颌与后颈接合处的来源丢失")
    bone = {patch.vertex_groups[k].index: i for i, k in enumerate(("Chest", "Neck", "Head"))}
    raw = np.zeros((len(patch.data.vertices), 3), "f")
    for v in patch.data.vertices:
        for g in v.groups:
            if g.group in bone:
                raw[v.index, bone[g.group]] = g.weight
    w = np.zeros((len(ids), 3), "f")
    w[:, 2] = 1.
    w[use] = raw[throat[use]]
    if not np.allclose(w.sum(1), 1., atol=1e-5):
        raise ValueError("过渡环缺少蒙皮权重")
    tone = field("F08.Warmth", 3) * field("F08.CollarShade", 3)
    return dict(origin=origin, throat=throat, weights=w,
                tone=np.column_stack([tone, field("F08.Transition")]))


def propagate(join, delta, patch, name, arr):
    out = delta[join["origin"]]
    use = join["throat"] >= 0
    key = patch.data.shape_keys.key_blocks.get(name)
    if key:
        out[use] = (arr(key.data) - arr(key.relative_key.data))[join["throat"][use]]
    else:
        out[use] = 0
    return out


def paint(obj):
    node = obj.data.materials[0].node_tree.nodes.get("NX.BaseColor")
    if not node or not node.image:
        raise ValueError("缺少 UV_Paint 底色 " + obj.name)
    path = Path(bpy.path.abspath(node.image.filepath))
    if path.suffix.lower() != ".png" or node.image.is_dirty:
        raise ValueError("请先保存角色的 PNG 底色贴图")
    return path.read_bytes()
