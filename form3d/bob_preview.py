"""Encode compact standalone hairstyle previews for the editor and local viewer."""

import json
import zlib

import numpy as np

from .hair.preview_page import encoded, page
from .serialization import b64
from .uv import split_corners
from .validation import require


def surface(p):
    level = (p.origin or {}).get("level",-2)
    if level == -2:
        p,_ = split_corners(p)
    require(len(p.v)<65536,"部件超过浏览器单组索引范围")
    return [level,encoded(p.v,"<f4"),encoded(p.f,"<u2"),
            encoded(np.rint(p.normals.clip(-1,1)*127),"i1"),
            encoded(p.art[:,:2],"<f4") if p.name=="face" else None]


def packet(model,guides,info,*,cages=None,low=None):
    obj = dict(report=info,parts=[surface(p) for p in model.values()],
               axes=[[model[k].origin["level"],encoded(line,"<f4"),j]
                     for k,lines in guides.items() for j,line in enumerate(lines)])
    if cages is not None:
        obj["cage"]=[]
        obj["axes"]=[]
        for k,net in cages.items():
            layer=model[k].origin["level"]
            key=k.removeprefix("hair.")
            edges=np.vstack([np.stack((poly,np.roll(poly,-1,axis=1)),axis=2).reshape(-1,2)
                             for poly in (net.quads,net.triangles)])
            edges=np.unique(np.sort(edges,axis=1),axis=0)
            coarse=surface(low[k])
            coarse[0]=layer
            obj["cage"].append([*coarse,encoded(edges,"<u2")])
            obj["axes"].extend([layer,encoded(line,"<f4"),0,key] for line in guides[k])
    raw = json.dumps(obj,separators=(",",":")).encode()
    return b64(zlib.compress(raw, 3))


def panel_page(model,guides,info,nets,low,head=True,*,reference):
    item=packet(model,guides,info,cages=nets,low=low)
    data=dict(head=head_data(reference()),items=[item],panels=True,showHead=head)
    return page("bob_viewer.html", data)


def head_data(h):
    from io import BytesIO

    from PIL import Image

    face = h["face"]
    image = face.origin.get("image")
    with Image.open(image or BytesIO(face.texture.tobytes())) as tex:
        tex = tex.convert("RGBA")
        tex.thumbnail((1024,1024))
        pixels = np.asarray(tex)
        lum = np.rint(pixels[:,:,:3] @ np.array([.37,.49,.14]))
        la = np.stack([lum,pixels[:,:,3]],axis=2)
        return dict(parts=[surface(p) for p in h.values()],size=tex.size,
                    pixels=b64(zlib.compress(la.astype('u1').tobytes())))
