"""Encode glTF texture references, surface parameters and vertex colors."""
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from .file_info import stamp
from .validation import require


def add_texture(buf,token,raw,cache):
    if token not in cache:
        d=buf.doc
        with Image.open(BytesIO(raw)) as image:
            require(image.format in ("JPEG","PNG"),"GLB 材质需要 PNG 或 JPEG")
            mime=Image.MIME[image.format]
            image.verify()
        view=buf.view(raw)
        imgs=d.setdefault("images",[])
        imgs.append(dict(bufferView=view,mimeType=mime))
        textures=d.setdefault("textures",[])
        textures.append(dict(source=len(imgs)-1))
        cache[token]=len(textures)-1
    return dict(index=cache[token])


def vertex_tint(p,source,mapping):
    """Combine authored colors with procedural fabric before writing COLOR_0."""
    tint=None
    if (p.origin or {}).get("fold_shade"):
        from .tailoring import cloth_colors
        tint=cloth_colors(source[p.name])
        if p.name in mapping:
            tint=tint[mapping[p.name]]
    if p.art is not None and (p.origin or {}).get("kind")!="studio" and not np.all(p.art[:,2:]==1):
        tint=p.art[:,2:] if tint is None else tint*p.art[:,2:]
    return tint


def material(buf,p,design,cache):
    from .eye import rgb
    style=design.get("materials",{}).get(p.name,{})
    meta=p.origin or {}
    if meta.get("_baked"):
        style={k:v for k,v in style.items() if k not in ("base","color")}
        style["color"]=[1.,1.,1.,1.]
    source=meta.get("_material",{})
    old=source.get("pbrMetallicRoughness",{})
    color=[*(np.array(rgb((p.style or {}).get("base",p.color)))**2.2),meta.get("opacity",1.)]
    pbr=dict(baseColorFactor=style.get("color",old.get("baseColorFactor",color)),
             metallicFactor=style.get("metallic",meta.get("_metal",0.)),
             roughnessFactor=style.get("roughness",meta.get("_rough",.75)))
    result=dict(name=p.name,pbrMetallicRoughness=pbr,
                doubleSided=style.get("double_sided",not meta.get("single_sided",False)),
                alphaMode=style.get("alpha",meta.get("alpha","BLEND" if pbr["baseColorFactor"][3]<1 else "OPAQUE")))
    if result["alphaMode"]=="MASK":
        result["alphaCutoff"]=style.get("cutoff",source.get("alphaCutoff",.5))
    if "outline" in style:
        result["extras"]=dict(form3dOutline=style["outline"])
    if "finish" in style:
        result.setdefault("extras",{})["form3dFinish"]=style["finish"]
    generated={}
    if "pattern" in style:
        from .patterns_pbr import maps
        generated=maps(style["pattern"])
    for kind,attr,root,tag in (("base","_albedo",pbr,"baseColorTexture"),
                                ("normal","_normal",result,"normalTexture"),
                                ("orm","_mr",pbr,"metallicRoughnessTexture"),
                                ("orm","_occlusion",result,"occlusionTexture"),
                                ("emissive","_emissive",result,"emissiveTexture")):
        if attr in generated:
            data=generated[attr]
            ref=add_texture(buf,("pattern",data),data,cache)
        elif kind in style:
            path=style[kind]
            data=Path(path).read_bytes() if path not in cache else None
            ref=add_texture(buf,path,data,cache)
        elif kind=="base" and p.texture is not None:
            ref=add_texture(buf,("embedded",p.name),p.texture.tobytes(),cache)
        elif attr in meta:
            src=meta["_runtime"]
            require(stamp(src["path"])==src,"原始播放版已变化","stale")
            a,b=meta[attr]
            token=(src["path"],a,b)
            data=None
            if token not in cache:
                with open(src["path"],"rb") as fp:
                    fp.seek(a)
                    data=fp.read(b)
            ref=add_texture(buf,token,data,cache)
            for prop in ("scale","strength"):
                if prop in source.get(tag,{}):
                    ref[prop]=source[tag][prop]
        else:
            continue
        require(p.has_uv,"贴图需要 UV，请指定 atlas 或提供 paint",part=p.name)
        root[tag]=ref
    if "normal_scale" in style:
        result["normalTexture"]["scale"]=style["normal_scale"]
    if "occlusion_strength" in style:
        result["occlusionTexture"]["strength"]=style["occlusion_strength"]
    if "emissiveTexture" in result or "emissiveFactor" in source or "emissive_factor" in style:
        result["emissiveFactor"]=style.get("emissive_factor",source.get("emissiveFactor",
            [1.,1.,1.] if "emissive" in style else [0.,0.,0.]))
    return result
