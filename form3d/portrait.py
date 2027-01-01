"""Static parts from the local Studio registry. Keep authored UVs and the bind shape."""

import mmap
from pathlib import Path

import igl
import numpy as np

from .geometry import Part
from .glb_accessors import image_range as _image
from .glb_space import from_world
from .glb_space import world as world
from .texture_cache import texture as texture
from .validation import fields, require


def _islands(part, split, version):
    if part != "NX_Eyes" or not split:
        return None
    require(version == "Fusion10-Lite-R1", "虹膜拆分只校准过夜希 Fusion10-Lite-R1，其他版本请先确认眼球拓扑")
    return (7870, 5948, 6909)


def pieces(name, mesh, split, version):
    cuts = _islands(name, split, version)
    if not cuts:
        yield name, slice(None), mesh.f
        return
    size, right, left = cuts
    require(len(mesh.v)==size, "当前眼球与已校准的顶点数不符")
    _, components, sizes = igl.connected_components(igl.adjacency_matrix(mesh.f))
    for label, a, b in (("NX_Eyes",0,right), ("NX_Iris.R",right,left), ("NX_Iris.L",left,size)):
        if a:
            group = components[a]
            require(sizes[group] == b-a and np.all(components[a:b]==group)
                    and (np.all(mesh.v[a:b,0] < 0) if a==right else np.all(mesh.v[a:b,0] > 0)),
                    "虹膜分区已变更，拒绝使用旧范围")
        inside = (mesh.f>=a) & (mesh.f<b)
        require(np.array_equal(inside.all(1),inside.any(1)), "虹膜与眼白存在跨区面")
        yield label, slice(a,b), mesh.f[inside.all(1)]-a


def studio_parts(row, *, historical_view=False):
    from .appearance import vertex_art
    from .glb import GLB
    from .glb_accessors import unpack
    from .glb_container import container
    from .studio import catalog as registry
    from .studio.layers import _surface

    fields(row,"kind character version meshes split_iris locked")
    character = row["character"]
    item = registry.status(character, row.get("version"))
    if not (historical_view and row.get("version") and item["changed"] == ["revision"]):
        registry.require_ready(item)
    runtime = item["files"]["runtime"]
    path = Path(runtime["path"])
    doc, offset = container(path)
    names = [m["name"] for m in doc["meshes"]]
    selected = row.get("meshes", names)
    require(isinstance(selected,list) and selected and len(set(selected))==len(selected)
            and set(selected)<=set(names), "请从已登记模型中选择网格", available=names)
    split = row.get("split_iris",False)
    require(type(split) is bool and (not split or (character=="nyxie" and "NX_Eyes" in selected)),
            "split_iris 需要夜希的 NX_Eyes")
    require(len(doc["buffers"])==1 and "uri" not in doc["buffers"][0], "只支持内嵌 GLB")
    with path.open("rb") as f, mmap.mmap(f.fileno(),0,access=mmap.ACCESS_READ) as buf, memoryview(buf)[offset:] as data:
        gl = GLB(doc,data)
        for name in selected:
            mesh, _ = _surface(gl,name)
            prim = doc["meshes"][names.index(name)]["primitives"][0]
            attrs = prim["attributes"]
            v = from_world(mesh.v)
            normals = None
            if "NORMAL" in attrs:
                normals = from_world(unpack(gl, attrs['NORMAL']))
            mat = doc["materials"][prim["material"]] if "material" in prim else {}
            pbr = mat.get("pbrMetallicRoughness",{})
            base = pbr.get("baseColorFactor",[1.,1.,1.,1.])
            color = "#" + bytes(np.round(np.array(base[:3])**(1/2.2)*255).astype("u1")).hex()
            info = dict(kind="studio", character=character, version=item["version"], mesh=name,
                        single_sided=not mat.get("doubleSided",False),
                        _runtime=runtime, alpha=mat.get("alphaMode","OPAQUE"),
                        _metal=pbr.get("metallicFactor",1.), _rough=pbr.get("roughnessFactor",1.))
            info.update(_material=mat,_color=base,_color_only="TEXCOORD_0" not in attrs,
                        _vertex_colors="COLOR_0" in attrs)
            art = vertex_art(gl,attrs,len(v))
            if "TEXCOORD_0" in attrs:
                if "COLOR_0" not in attrs:
                    art[:,2:]=base
                for prop, key in (("baseColorTexture","_albedo"),("metallicRoughnessTexture","_mr")):
                    if prop in pbr:
                        info[key] = _image(doc,offset,pbr[prop])
                for prop,key in (("normalTexture","_normal"),("occlusionTexture","_occlusion"),
                                 ("emissiveTexture","_emissive")):
                    if prop in mat and not mat[prop].get("extensions") and not mat[prop].get("texCoord"):
                        info[key] = _image(doc,offset,mat[prop])
            info["_targets"]=len(prim.get("targets",[]))
            for field,label in (("_NXTRIM","trim"),("_NXFACING","facing")):
                if field not in attrs or not item["adapter"]=="nyxie":
                    continue
                tags=unpack(gl,attrs[field]).ravel()[mesh.f]
                for value in np.unique(tags):
                    if not value:
                        continue
                    sel=(tags==value).all(1)
                    if sel.any():
                        runs=np.flatnonzero(np.diff(np.r_[False,sel,False])).reshape(-1,2)
                        info.setdefault("_regions",{})[label+"."+str(int(value))]=runs.tolist()
            for label, ix, faces in pieces(name, mesh, split, item["version"]):
                piece=dict(info)
                if split and name=="NX_Eyes":
                    if label==name:
                        piece.update(region="sclera",side="both")
                    else:
                        piece.update(region="iris",side="left" if (v[ix,0]>0).all() else "right")
                yield Part(label,v[ix],faces,color,row.get("locked",False),piece,
                           source_ids=np.arange(len(v))[ix], art=None if art is None else art[ix],
                           shading=None if normals is None else normals[ix])
