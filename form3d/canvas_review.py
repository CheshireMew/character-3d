"""MCP preview and self-contained registered review of the working surface."""
import json
import mimetypes
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image

from .canvas_geometry import components, project, section
from .serialization import b64
from .validation import fields, require


def png(im):
    buf=BytesIO()
    im.save(buf,"PNG")
    return b64(buf.getvalue())


def asset(file):
    path=Path(file)
    kind=mimetypes.guess_type(path.name)[0]
    require(kind in ("image/jpeg","image/png","image/webp"),"参考与效果图需要 PNG、JPG 或 WebP")
    return "data:"+kind+";base64,"+b64(path.read_bytes())


def mesh_data(part):
    v=np.ascontiguousarray(part.v,dtype="<f4")
    f=np.ascontiguousarray(part.f,dtype="<u4")
    return [b64(a) for a in (v,f)]


def inspect_views(q,renderer,cams,before,after,picks):
    out={}
    if "image" in q:
        opt=q["image"]
        fields(opt,"view mode out compare")
        cam=cams[opt["view"]]
        def preview(parts):
            return renderer.image(parts,cam,opt.get("mode","studio"))
        im=preview(after)
        if opt.get("compare"):
            w,h=im.size
            pair=Image.new("RGB",(w*2+2,h),"white")
            pair.paste(preview(before))
            pair.paste(im,(w+2,0))
            im=pair
        out["image"]=dict(size=list(im.size),view=opt["view"])
        if "out" in opt:
            p=Path(opt["out"]).resolve()
            require(p.suffix.lower()==".png" and not p.exists(),"请指定新 PNG")
            with p.open("xb") as file:
                im.save(file,"PNG")
            out["image"]["path"]=str(p)
        else:
            out["image"]["data"]=png(im)
    if "html" in q:
        target=Path(q["html"]).resolve()
        require(target.suffix.lower()==".html" and not target.exists(),"请指定新 HTML")
        data=dict(meshes={n:mesh_data(p) for n,p in after.items()},views={},assets=[])
        files={}
        def index(file):
            if file not in files:
                files[file]=len(data["assets"])
                data["assets"].append(asset(file))
            return files[file]
        def frame(parts,cam,mode):
            data["assets"].append("data:image/png;base64,"+png(renderer.image(parts,cam,mode)))
            return len(data["assets"])-1
        for name,cam in cams.items():
            spec=q["views"][name]
            images={k:index(spec[k]) for k in ("before","after","reference") if k in spec}
            images["base"]=frame(before,cam,"clay")
            images["clay"]=frame(after,cam,"clay")
            images["wire"]=frame(after,cam,"wireframe")
            profiles=[]
            for cut in q.get("sections",[]):
                for panel in components(after,[cut["part"]]).values():
                    lines=section(panel,["x","y","z"].index(cut["axis"]),cut["at_mm"])
                    profiles.extend(project(cam,lines).round(2).tolist())
            data["views"][name]=dict(size=cam.size,center=cam.center.tolist(),axes=cam.axes.tolist(),
                width=2*cam.half[0],images=images,rect=spec.get("rect"),profiles=profiles,
                guides=spec.get("guides",[]),picks=[dict(name=p["first"]["part"],xy=p["first"]["projections"][name])
                                                   for p in picks if p["first"]])
        encoded=json.dumps(data,ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
        template=Path(__file__).with_name("canvas_review.html").read_text("utf-8")
        with target.open("x",encoding="utf-8") as stream:
            stream.write(template.replace("<!--SCENE-->",encoded))
        out["html"]=str(target)
    return out
