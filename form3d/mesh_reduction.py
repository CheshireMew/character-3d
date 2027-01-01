"""Run meshoptimizer with per-vertex locks and weighted attribute errors."""

from .runtime_paths import ROOT, settings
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
    cfg = settings()
    default = Path(cfg.get("modules", ROOT)) / "node_modules/meshoptimizer/meshopt_simplifier.js"
    lib = Path(os.environ.get("FORM3D_MESHOPT") or os.environ.get("NYXIE_MESHOPT") or default)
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
            os.environ.get("FORM3D_NODE") or cfg.get("node") or shutil.which("node"),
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
