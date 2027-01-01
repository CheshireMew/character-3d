"""Keep UV seams, normal attributes and folds in the realtime hair and ear meshes."""

from pathlib import Path
import numpy as np

if not __package__:
    # The Blender entry points import this file directly from the role directory.
    import sys
    root = str(Path(__file__).resolve().parents[4])
    if root not in sys.path:
        sys.path.insert(0, root)

from form3d.glb_accessors import unpack
from form3d.mesh_reduction import simplify


def playback_lod(gl, profile, setacc):
    """Reduce only allowlisted meshes. Keep seam vertices, skinning and all morph channels."""
    meshes = {m["name"].removeprefix("NX_"): m["primitives"][0] for m in gl.d["meshes"]}
    protected = {"Hair", "Ruby", "Slit", "Details", "Train", "Lining", "Coat", "Hosiery", "Lids"}
    counts = {}
    for name, (rate, error) in profile.items():
        if name in protected or not 0 < rate < 1 or error <= 0:
            raise ValueError("精度设置与保留部件冲突 " + name)
        p = meshes[name]
        attrs = p["attributes"]
        src = {key: unpack(gl, a) for key, a in attrs.items()}
        pos = src["POSITION"] * 1000
        tris = unpack(gl, p["indices"]).reshape(-1, 3)
        uv, normal = src["TEXCOORD_0"], src["NORMAL"]
        fields = np.column_stack([uv, normal, src["WEIGHTS_0"]])
        locks = np.zeros(len(pos), "B")
        # Lock UV boundaries, including cut edges, plus the full eye and mouth deformation region.
        edges = np.sort(np.vstack((tris[:, [0,1]], tris[:, [1,2]], tris[:, [2,0]])), axis=1)
        key, cnt = np.unique(edges[:, 0].astype("int64") * len(pos) + edges[:, 1], return_counts=True)
        rim = key[cnt != 2]
        locks[rim // len(pos)] = locks[rim % len(pos)] = 1
        if name == "Face":
            locks[(pos[:,2] > 56) & (pos[:,1] < 1564) & (np.abs(pos[:,0]) < 93)] = 1
        if name == "Hands":
            locks[pos[:,1] > 928] = 1
        faces, err = simplify(tris, pos, fields, [7.,7.,.32,.32,.32,.8,.8,.8,.8], locks, rate, error)
        sel, idx = np.unique(faces.ravel(), return_inverse=True)
        if not len(sel) or err > error * 1.001 or sel[-1] >= len(pos):
            raise ValueError("精度误差超出配置 " + name)
        for channel, aid in attrs.items():
            a = gl.d["accessors"][aid]
            data = src[channel][sel]
            setacc(aid, data, data.dtype.char, target=34962, limits=channel=="POSITION")
            if a.get("normalized"):
                gl.d["accessors"][aid]["normalized"] = True
        for target in p.get("targets", []):
            for channel, aid in target.items():
                delta = unpack(gl, aid)[sel]
                setacc(aid, delta, "f", target=34962, sparse=True, limits=channel=="POSITION")
        setacc(p["indices"], idx.ravel(), "H" if len(sel)<65535 else "I", target=34963)
        counts[name] = [len(tris), len(faces), round(err, 5)]
    return counts


def narrow_joint_indices(gl, setacc):
    """Keep 16-bit indices for large skeletons and meshes tied to the hair binding."""
    for mesh in gl.d["meshes"]:
        if mesh["name"] == "NX_Hair":
            continue
        p = mesh["primitives"][0]
        index = p["attributes"]["JOINTS_0"]
        joints = gl.values(index, 4).copy()
        if int(joints.max()) <= 255:
            setacc(index, joints, "B", target=34962)
