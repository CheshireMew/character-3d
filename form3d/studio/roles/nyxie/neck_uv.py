"""Lay Nyxie's F08 neck charts into the skin left inside the jaw on Face04."""

import numpy as np


def _islands(tri, marked):
    # At the weld, two UV vertices share a position and F08 attributes.
    # Keep the head side (including the little ear island) exactly as painted.
    touched = tri[marked[tri].any(axis=1)]
    patch = marked.copy()
    while True:
        connected = patch[touched]
        edge = connected.any(axis=1) & ~connected.all(axis=1)
        if not edge.any():
            return patch
        patch[touched[edge]] = False


def _layout(uv):
    # UV_Paint in the bridge mesh, after the V flip into glTF. The upper
    # annulus is planar. Its inner circle is 49.5 mm at 0.00312 UV/mm.
    # Unroll the strip back into that circle by its original arc lengths.
    rim = (uv[:, 1] < .42) & (uv[:, 0] < .36)
    wall = uv[:, 1] >= .42
    collar = ~(rim | wall)
    xy = np.empty_like(uv, dtype=np.float64)
    xy[rim] = ([.185, .228] - uv[rim]) / (.00312 * 49.5)
    u, v = uv[wall].T
    angle = ((u - .024) / .925 - .5) * (2 * np.pi)
    height = (v - .435) / .49
    inner = .25
    radial = 1 - (1 - inner) * height
    xy[wall] = np.column_stack((-np.sin(angle), np.cos(angle))) * radial[:, None]
    # Both subdivision levels have a separate planar collar ring. Invert
    # its radius so the bottom edge runs inward instead of folding back.
    u, v = uv[collar].T
    centre = np.where(u < .6761, .517, .834)
    dirs = np.column_stack((centre-u, v-.228))
    radius = np.linalg.norm(dirs, axis=1)
    if (
        not (rim.any() and wall.any() and collar.any())
        or np.any((radius < .10) | (radius > .20))
        or np.any((height < -.001) | (height > 1.001))
        or np.any((u < .36) | (u > 1.))
    ):
        raise ValueError("无法识别夜希 F08 颈部的 UV 分区")
    xy[collar] = dirs * (inner * radius.min() / radius**2)[:, None]
    return xy, rim, wall


def remap(pos, uv, triangles, throat):
    """Return ordinary TEXCOORD_0 values without touching face paint or splitting the rig."""
    marked = np.any(throat[:, :3] > 0, axis=1)
    patch = _islands(triangles, marked)
    ids = np.flatnonzero(patch)
    xy, rim, wall = _layout(uv[ids].astype(np.float64))

    # The bridge's split vertices are the same control points on each side.
    # Match them in bind space, without changing sharing or welding geometry.
    key = [tuple(row) for row in pos[ids]]
    head = {tuple(pos[i]): uv[i] for i in np.flatnonzero(marked & ~patch)}
    border = [k for k in np.flatnonzero(rim) if key[k] in head]
    dest = np.array([head[key[k]] for k in border]).reshape(-1, 2)
    # A few vertices also touch the separate ear paint. Use only the
    # underside of the jaw to fit the atlas and preserve its exact rim.
    valid = np.all(np.abs(dest - [.6875, .311]) < [.105, .11], axis=1)
    edge, painted = np.asarray(border, dtype=np.intp)[valid], dest[valid]
    if len(edge) < 8:
        raise ValueError("颈部未匹配到面部贴图的下颌边界")
    plane = np.column_stack((xy, np.ones(len(xy))))
    mapping, _, rank, _ = np.linalg.lstsq(plane[edge], painted, rcond=None)
    atlas = plane @ mapping
    if rank != 3 or not np.isfinite(atlas).all() or np.max(np.abs(atlas[edge] - painted)) > .007:
        raise ValueError("颈部与脸部贴图的下颌接合处偏差过大")
    atlas[edge] = painted
    strip = {key[i]: atlas[i] for i in np.flatnonzero(wall)}
    for i in np.flatnonzero(~wall):
        if key[i] in strip:
            atlas[i] = strip[key[i]]
    result = uv.copy()
    result[ids] = atlas
    return result


def prepare(gl, primitive):
    """Finalize both Blender exports and derivative GLBs at the same write boundary."""
    doc = gl.d
    scene = doc["scenes"][doc.get("scene", 0)]
    look = scene.get("extras", {}).get("nyxie", {}).get("look")
    if look is None:  # Standalone head export, without the player scene.
        look = primitive.setdefault("extras", {})
    if look.get("neckUV"):
        return
    attrs = primitive["attributes"]
    uv_id = attrs["TEXCOORD_0"]
    accessor = doc["accessors"][uv_id]
    if accessor["componentType"] != 5126 or "sparse" in accessor:
        raise ValueError("夜希面部 UV 必须是连续的浮点坐标")
    for i in (uv_id, attrs["POSITION"], attrs["_NXTHROAT"], primitive["indices"]):
        if doc["bufferViews"][doc["accessors"][i]["bufferView"]].get("byteStride"):
            raise ValueError("夜希颈部 UV 不支持交错的顶点数据")
    uv = gl.values(uv_id, 2)
    uv[:] = remap(
        gl.values(attrs["POSITION"], 3),
        uv,
        gl.values(primitive["indices"], 1).reshape(-1, 3),
        gl.values(attrs["_NXTHROAT"], 4),
    )
    if "min" in accessor or "max" in accessor:
        accessor.update(min=uv.min(0).tolist(), max=uv.max(0).tolist())
    look["neckUV"] = "Face04"
