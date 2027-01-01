"""Replay stored surface displacements and check mirror mappings against their source."""
import base64
import numpy as np
from scipy.spatial import cKDTree

from .validation import fields, positive, require
from .serialization import b64, store, unpack
from .topology import same_topology


def encode_layer(ids, delta):
    return b64(store(ids=ids, dv=delta))


def layers(stack, mirror=None):
    for layer in stack["layers"]:
        a = unpack(base64.b64decode(layer["_data"]))
        ids,d = a["ids"],a["dv"]
        if mirror is not None:
            match,axis = mirror
            ids = match[ids]
            d[:,axis] *= -1
        yield layer,ids,d


def mapping(scene,name,spec):
    fields(spec,"part axis offset_mm tolerance_mm")
    n = spec.get("part",name)
    require(n in scene and not scene[n].locked, "镜像部件不存在或已锁定")
    axis = spec.get("axis","x")
    require(axis in ("x","y","z"),"镜像轴用 x、y 或 z")
    a = "xyz".index(axis)
    v = scene[name].v.copy()
    v[:,a] = 2*float(spec.get("offset_mm",0))-v[:,a]
    d,ids = cKDTree(scene[n].v).query(v)
    return n,ids,a,d,positive(spec.get("tolerance_mm",.001),"tolerance_mm")


def sources(base,name,stack):
    yield name,None
    if stack["mirror"] is not None:
        n,ids,a,d,tol = mapping(base,name,stack["mirror"])
        used = np.unique(np.concatenate([i for _,i,_ in layers(stack)]))
        require(d[used].max()<=tol and len(np.unique(ids[used]))==len(used),
                "选区没有一一对应的镜像顶点","mapping",max_mm=float(d[used].max()))
        if n==name:
            require(not np.intersect1d(used,ids[used]).size,"同一网格镜像请只选一侧，保护中线")
        yield n,(ids,a)


def compose(base,name,stack):
    parts = {}
    for n,m in sources(base,name,stack):
        v = parts.setdefault(n,base[n].v.copy())
        for row,ids,d in layers(stack,m):
            if row["enabled"]:
                v[ids] += d*row["strength"]
    return parts


def consistent(original,scene,name,stack):
    for n,v in compose(original,name,stack).items():
        require(n in scene and same_topology(original[n],scene[n]) and np.allclose(scene[n].v,v,rtol=0,atol=1.e-8),
                "网格已被其他操作改变，请回到对应版本继续编辑","stale",part=n)


def public(stack):
    return dict(stack,layers=[{k:v for k,v in r.items() if k!="_data"} for r in stack["layers"]])
