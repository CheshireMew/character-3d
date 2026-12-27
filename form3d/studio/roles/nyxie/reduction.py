"""Keep UV seams, normal attributes and folds in the realtime hair and ear meshes."""

import os
from pathlib import Path
import numpy as np
import subprocess, shutil, struct

NODE = r"""
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
const {MeshoptSimplifier:M}=await import(pathToFileURL(process.argv[1]));
await M.ready;
const file=fs.readFileSync(0);
let offset=0;
function read(kind,n){
 const r=new kind(file.buffer,file.byteOffset+offset,n);
 offset+=kind.BYTES_PER_ELEMENT*n;
 return r;
}
let [np,nt,na,target]=read(Uint32Array,4);
let maxerr=read(Float32Array,1)[0];
const weights=Array.from(read(Float32Array,na));
const tris=read(Uint32Array,nt*3);
const p=read(Float32Array,np*3);
const attrs=read(Float32Array,np*na);
const locks=read(Uint8Array,np);
const [tr,e]=M.simplifyWithAttributes(tris,p,3,attrs,na,weights,locks,target*3,maxerr,['ErrorAbsolute','RegularizeLight','PreserveFolds']);
process.stdout.write(Buffer.from(new Float32Array([e]).buffer));
process.stdout.write(Buffer.from(tr.buffer,tr.byteOffset,tr.byteLength));
"""


def simplify(tri, xyz, attr, weights, locked, pct, error):
    lib = Path(os.environ.get("NYXIE_MESHOPT", ""))
    if not lib.is_file():
        raise FileNotFoundError(lib)
    n = len(xyz)
    header = struct.pack(
        "<IIIIf", n, len(tri), len(weights), round(pct * len(tri)), error
    )
    stream = b"".join(
        [
            header,
            np.asarray(weights, "f").tobytes(),
            tri.astype("<u4", copy=False).tobytes(),
            np.asarray(xyz, "f").tobytes(),
            np.asarray(attr, "f").tobytes(),
            np.asarray(locked, "B").tobytes(),
        ]
    )
    proc = subprocess.run(
        [
            os.environ.get("FORM3D_NODE") or shutil.which("node"),
            "--input-type=module",
            "-e",
            NODE,
            str(lib),
        ],
        input=stream,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf8", "replace")[-1100:])
    return np.frombuffer(proc.stdout, dtype="i", offset=4).reshape(
        -1, 3
    ), struct.unpack_from("<f", proc.stdout)[0]


def unpack(gl, index):
    """Read one complete attribute, including glTF's sparse expression deltas."""
    a = gl.d["accessors"][index]
    cols = {"VEC2": 2, "VEC3": 3, "VEC4": 4, "SCALAR": 1}[a["type"]]
    dtype = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}
    def view(v, t, n):
        bv = gl.d["bufferViews"][v["bufferView"]]
        if bv.get("byteStride"):
            raise ValueError("不能按连续数组读取交错数据")
        return np.frombuffer(gl.bin, dtype=dtype[t], count=n,
                             offset=bv.get("byteOffset", 0) + v.get("byteOffset", 0)).copy()
    data = np.zeros((a["count"], cols), dtype=dtype[a["componentType"]])
    if "bufferView" in a:
        data[:] = view(a, a["componentType"], data.size).reshape(data.shape)
    if "sparse" in a:
        sparse = a["sparse"]
        ii = sparse["indices"]
        sel = view(ii, ii["componentType"], sparse["count"])
        data[sel] = view(sparse["values"], a["componentType"], len(sel)*cols).reshape(-1, cols)
    return data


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
