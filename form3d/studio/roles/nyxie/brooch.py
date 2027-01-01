"""Keep the two thin, rigid, inset surfaces out of wardrobe simplification."""
import struct
import zlib

import numpy as np


PIECES = {"80 · Scarlet eye": "Ruby", "80 · Slit in the stone": "Slit"}


def front_uv(positions):
    # Use the plane of the bezel rather than the camera. Both parts follow Chest.
    xyz = positions - positions.mean(axis=0)
    normal = np.linalg.svd(xyz, full_matrices=False)[2][-1]
    if normal[2] < 0:
        normal *= -1
    right = np.cross([0., 1., 0.], normal)
    right /= np.linalg.norm(right)
    uv = xyz @ np.stack((right, np.cross(right, normal)), axis=1)
    return .02 + .96 * (uv - uv.min(axis=0)) / np.ptp(uv, axis=0), normal


def ruby_map(uv, faces, tint, size=384):
    """Bake the master stone's linear tint onto a dedicated cabochon UV disk."""
    tex = np.empty((size, size, 3), dtype=np.float32)
    tex[:] = [.07, .001, .006]
    p = uv * size - .5
    xyz = p[faces]
    ab, ac = xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0]
    area = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    lo = np.ceil(xyz.min(1)).astype(int)
    hi = np.floor(xyz.max(1)).astype(int)
    for i in np.flatnonzero((area < -1.e-8) & (hi >= lo).all(axis=1)):
        x, y = lo[i]
        u, v = hi[i] + 1
        a, b = np.ogrid[y:v, x:u]
        dx, dy = b - xyz[i, 0, 0], a - xyz[i, 0, 1]
        w = (dx * ac[i, 1] - dy * ac[i, 0]) / area[i]
        z = (dy * ab[i, 0] - dx * ab[i, 1]) / area[i]
        mask = (w >= -1.e-5) & (z >= -1.e-5) & (w + z <= 1.00001)
        c, d, e = tint[faces[i], :3]
        tex[y:v, x:u][mask] = c + w[mask, None] * (d - c) + z[mask, None] * (e - c)
    tex = np.clip(tex, 0., 1.)
    rgb = np.where(tex < .0031308, tex * 12.92, 1.055 * tex ** (1/2.4) - .055)
    data = np.rint(rgb * 255).astype(np.uint8)

    def chunk(tag, raw):
        return struct.pack(">I", len(raw)) + tag + raw + struct.pack(">I", zlib.crc32(tag + raw))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">2I5B", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + r.tobytes() for r in data)))
            + chunk(b"IEND", b""))


def separate(gl, mapping, source, setacc):
    d = gl.d
    scene = d["scenes"][d.get("scene", 0)]
    template = next(n for n in d["nodes"] if n["name"] == "NX_Details")
    part = d["meshes"][template["mesh"]]["primitives"][0]
    attrs = part["attributes"]
    names = mapping["Details.objects"].tolist()
    ids = mapping["Details.oid"]
    face = gl.values(part["indices"], 1).reshape(-1, 3).copy()
    drop = np.isin(ids, [names.index(n) for n in PIECES])
    if not drop.any() or not (~drop).any() or np.any(np.ptp(drop[face].astype(int), axis=1)):
        raise ValueError("胸针分件绑定已变化，请核对 Details")
    # Preserve the authored order of all other parts, including trim tags.
    keep = ~drop
    remap = keep.cumsum() - 1
    f = remap[face[keep[face[:, 0]]]]
    part["indices"] = setacc(part["indices"], f.ravel(), "H", target=34963)
    lengths = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    shared = {}
    for name, index in attrs.items():
        a = d["accessors"][index]
        buf = gl.values(index, lengths[a["type"]])[keep]
        if name in ("JOINTS_0", "WEIGHTS_0"):
            rigid = np.unique(gl.values(index, 4)[drop], axis=0)
            if len(rigid) != 1:
                raise ValueError("胸针应统一绑定胸骨")
            shared[name] = rigid[0]
        attrs[name] = setacc(index, buf, "H" if name == "JOINTS_0" else "f",
                              target=34962, limits=name == "POSITION")
    count = {}
    for original, name in PIECES.items():
        pts, normals, tri, tint = source[original]
        uv, normal = front_uv(pts)
        n = len(pts)
        count[name] = n
        if name == "Ruby":
            stone_normal = normal
            color = gl.texture("Brooch-Ruby", ruby_map(uv, tri, tint))
            mat = dict(pbrMetallicRoughness=dict(baseColorTexture=color, metallicFactor=.075,
                                                 roughnessFactor=.22),
                       emissiveTexture=color, emissiveFactor=[.3, .3, .3])
        else:
            # A small manufacturing clearance keeps the slit above the dome at
            # real-time depth precision, still embedded at the back.
            pts = pts + .000055 * stone_normal
            mat = dict(pbrMetallicRoughness=dict(baseColorFactor=[.0103, .0037, .0103, 1.],
                                                 metallicFactor=0., roughnessFactor=.64))
        mat.update(name="NX_" + name, doubleSided=True)
        stream = dict(POSITION=gl.acc(pts, target=34962, limits=True),
                      NORMAL=gl.acc(normals, target=34962), TEXCOORD_0=gl.acc(uv, target=34962))
        for k, row in shared.items():
            stream[k] = gl.acc(np.tile(row, (n, 1)), "H" if k == "JOINTS_0" else "f", target=34962)
        prim = dict(attributes=stream, indices=gl.acc(tri.ravel(), "H" if n < 65536 else "I",
                                                      target=34963), material=gl.add("materials", mat))
        mesh = gl.add("meshes", dict(name="NX_" + name, primitives=[prim]))
        scene["nodes"].append(gl.add("nodes", dict(name="NX_" + name, mesh=mesh,
                              skin=template["skin"], extras=dict(nyxiePart=name))))
    return count, keep
