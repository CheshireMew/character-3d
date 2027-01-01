"""UV-space baking and headless inspection of the delivered Three.js material contracts."""
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import numpy as np
from numba import njit
from PIL import Image
from scipy.ndimage import distance_transform_edt

from .camera import Camera
from .validation import fields, require


@njit
def raster(uv,faces,rgba,size):
    image=np.zeros((size,size,4),np.float32)
    valid=np.zeros((size,size),np.bool_)
    conflict=0
    for f in faces:
        i,j,k=f
        a,b,c=uv[i]*size,uv[j]*size,uv[k]*size
        d,e=b-a,c-a
        det=d[0]*e[1]-d[1]*e[0]
        if abs(det)<1e-10:
            continue
        for y in range(max(0,int(min(a[1],b[1],c[1]))),min(size,1+int(max(a[1],b[1],c[1])))):
            for x in range(max(0,int(min(a[0],b[0],c[0]))),min(size,1+int(max(a[0],b[0],c[0])))):
                dx,dy=x+.5-a[0],y+.5-a[1]
                u=(dx*e[1]-dy*e[0])/det
                v=(d[0]*dy-d[1]*dx)/det
                if min(u,v,1-u-v)<-1e-6:
                    continue
                value=rgba[i]*(1-u-v)+rgba[j]*u+rgba[k]*v
                if valid[y,x] and np.max(np.abs(value-image[y,x]))>.004:
                    conflict+=1
                image[y,x]=value
                valid[y,x]=True
    return image,valid,conflict


def bake_copy(parts,source,d,mapping,options):
    from .delivery_material import vertex_tint
    from .eye import rgb
    fields(options,"parts resolution padding")
    size=options.get("resolution",1024)
    pad=options.get("padding",6)
    names=options.get("parts",list(parts))
    require(type(size) is int and 32<=size<=4096 and type(pad) is int and 0<=pad<size//3,"烘焙尺寸无效")
    require(names and set(names)<=parts.keys() and len(names)==len(set(names)),"烘焙部件无效")
    result=dict(parts)
    report={}
    for n in names:
        p=parts[n]
        require(p.has_uv,"烘焙前请为新面片指定 atlas",part=n)
        uv=p.art[:,:2].astype(float)
        require(uv.min()>=-1.e-6 and uv.max()<=1.000001,"不重排已有平铺 UV，请保留原贴图",part=n)
        style=d.get("materials",{}).get(n,{})
        tone=style.get("color",[*np.power(rgb((p.style or {}).get("base",p.color)),2.2),p.origin.get("opacity",1.)])
        tint=vertex_tint(p,source,mapping)
        rgba=np.ones((len(p.v),4),np.float32)*tone
        if tint is not None:
            rgba*=tint
        data,valid,conflict=raster(uv,p.f,rgba,size)
        require(valid.any() and not conflict,"UV 重叠处颜色冲突或没有足够的有效采样，保留源绘制","uv_conflict",
                part=n,conflicting_samples=conflict)
        raw=style.get("base")
        if raw or p.texture is not None:
            with Image.open(raw if raw else BytesIO(p.texture.tobytes())) as src:
                tex=np.array(src.convert("RGBA").resize((size,size),Image.Resampling.LANCZOS),np.float32)/255
            tex[:,:,:3]=np.where(tex[:,:,:3]<=.04045,tex[:,:,:3]/12.92,((tex[:,:,:3]+.055)/1.055)**2.4)
            data*=tex
        if pad:
            distance,near=distance_transform_edt(~valid,return_indices=True)
            fill=(distance<=pad)&~valid
            data[fill]=data[near[0][fill],near[1][fill]]
        data=np.clip(data,0,1)
        linear=data[:,:,:3]
        data[:,:,:3]=np.where(linear<=.0031308,linear*12.92,1.055*linear**(1/2.4)-.055)
        buf=BytesIO()
        Image.fromarray(np.rint(data*255).astype("uint8")).save(buf,format="PNG")
        image=np.frombuffer(buf.getvalue(),dtype=np.uint8)
        origin=dict(p.origin,_baked=True,_color=[1.,1.,1.,1.],fold_shade=False)
        origin["opacity"]=1.
        if tone[3]<1:
            origin.setdefault("alpha","BLEND")
        result[n]=replace(p,art=np.c_[uv,np.ones_like(rgba)],texture=image,origin=origin)
        report[n]=dict(resolution=size,padding=pad,covered_px=int(valid.sum()),bytes=len(image),
                       baked=["baseColor","vertexColor","opacity"],color_space="sRGB",alpha="linear",
                       preserved=[k for k in ("normal","orm","emissive","outline") if k in style])
    return result,report


def channels(gl,names,meta):
    """Compare independent player decoding (including texture samples) with embedded image payloads."""
    docs=gl.d
    report={}
    for mesh in docs["meshes"]:
        n=mesh["name"]
        if n not in names:
            continue
        p=mesh["primitives"][0]
        mat=docs["materials"][p["material"]]
        pbr=mat.get("pbrMetallicRoughness",{})
        player=meta["materials"][n]
        mismatch=[]
        finish=mat.get("extras",{}).get("form3dFinish")
        if player["finish"]!=finish or (finish and player["effect"]!=
                {"skin":1,"hair":2,"metal":3,"cloth":4}.get(finish.get("kind"),-1)):
            mismatch.append("finish")
        lights=docs["scenes"][docs.get("scene",0)].get("extras",{}).get("form3d",{}).get("lighting",{})
        for slot,active in zip(("key","fill","rim"),meta["lights"]):
            if any(active[k]!=(v.lower() if k=="color" else v) for k,v in lights.get(slot,{}).items()):
                mismatch.append("lighting."+slot)
        checks=dict(unlit="KHR_materials_unlit" in mat.get("extensions",{}),
                    base=pbr.get("baseColorFactor",[1.]*4),doubleSided=mat.get("doubleSided",False),
                    vertexColors="COLOR_0" in p["attributes"],targets=len(p.get("targets",[])),
                    alphaTest=mat.get("alphaCutoff",.5) if mat.get("alphaMode")=="MASK" else 0,
                    blend=mat.get("alphaMode")=="BLEND")
        if not checks["unlit"]:
            checks.update(metal=pbr.get("metallicFactor",1),roughness=pbr.get("roughnessFactor",1),
                          emissive=mat.get("emissiveFactor",[0.,0.,0.]),
                          normalScale=mat.get("normalTexture",{}).get("scale",1),
                          aoStrength=mat.get("occlusionTexture",{}).get("strength",1))
        for k,value in checks.items():
            if k not in player or not np.allclose(player[k],value,atol=2e-5):
                mismatch.append(k)
        for key,parent,slot in (("map",pbr,"baseColorTexture"),("normalMap",mat,"normalTexture"),
                                ("metalnessMap",pbr,"metallicRoughnessTexture"),("roughnessMap",pbr,"metallicRoughnessTexture"),
                                ("aoMap",mat,"occlusionTexture"),("emissiveMap",mat,"emissiveTexture")):
            if slot not in parent:
                continue
            t=docs["textures"][parent[slot]["index"]]
            view=docs["bufferViews"][docs["images"][t["source"]]["bufferView"]]
            a=view.get("byteOffset",0)
            with Image.open(BytesIO(gl.bin[a:a+view["byteLength"]])) as image:
                w,h=image.size
                data=np.asarray(image.convert("RGBA")).reshape(-1,4)
                rows=data[[int((w*h-1)*x) for x in (0,.16,.38,.51,.76,.97)]]
            value=player["textures"].get(key)
            if not value or (value["width"],value["height"])!=(w,h) or not np.allclose(rows,value["samples"],atol=2) or (
                key in ("map","emissiveMap"))!=(value["space"]=="srgb"):
                mismatch.append(key)
        report[n]=dict(mismatch=mismatch,channels=list(player["textures"]),targets=player["targets"],
                       outline="studio_extension" if player["outline"] else "not_requested")
    return report


def compare(renderer,source,parts,d,raw,options):
    from .character_materials import painted
    from .glb import decode
    from .studio.three_player import read_player
    options={} if options is True else options
    fields(options,"cameras tolerance blender_out")
    tolerance=options.get("tolerance",3.)
    require(type(tolerance) in (float,int) and np.isfinite(tolerance) and tolerance>=0,
            "材质比较容差需为非负数")
    cameras=options.get("cameras",[dict(view=v,size=[320,320]) for v in ("front","three","side")])
    require(isinstance(cameras,list) and cameras,"材质比较至少需要一个机位")
    names=list(dict.fromkeys(p.origin["mesh"] if p.origin.get("_runtime") else n for n,p in parts.items()))
    meta,_=read_player(bytes(raw),names)
    gl=decode(raw)
    from .appearance import decoded_parts
    try:
        verify=channels(gl,names,meta)
        b=decoded_parts(gl,parts)
    finally:
        gl.bin.release()
    a=painted(source,d)
    outputs=[]
    material=renderer.material()
    for spec in cameras:
        cam=Camera(spec,source)
        visible=renderer.surface(a,cam)
        for title,light in (("front",[0,.18,1]),("side",[-1,.25,.08]),("back",[.55,.45,-1])):
            left=np.asarray(material.image(a,cam,light=light,samples=1),float)
            right=np.asarray(material.image(b,cam,light=light,samples=1),float)
            delta=abs(left-right)[:,:,:3].mean(2)
            per_part={}
            for i,n in enumerate(visible.names[1:],1):
                x=delta[visible.labels==i]
                if len(x):
                    per_part[n]=dict(mean=float(x.mean()),p95=float(np.percentile(x,95)),visible_px=len(x))
            outputs.append(dict(camera=cam.as_dict(),light=title,parts=per_part,
                        review=[n for n,x in per_part.items() if x["mean"]>tolerance]))
    return dict(state="fail" if any(v["mismatch"] for v in verify.values()) else
                "review" if any(v["review"] for v in outputs) else "measured",materials=verify,
                player="Three.js r"+meta["version"],images=outputs,tolerance=tolerance,
                scope="Three.js material decode + Form3D inspection of decoded GLB buffers. No Studio role or compositor.",
                readback="glb_buffers", lighting="inspection", runtime="not_rendered",
                checked_lights=meta["lights"],
                extensions="Form3D finishes, outlines and lighting presets require the Form3D player")


def blender_comparison(renderer,source,d,path,options):
    """Explicit output directory for actual independent renderer samples."""
    import json
    import os
    import subprocess

    from .blender_process import blender_path
    from .character_materials import painted
    from .review_samples import difference
    folder=Path(options["blender_out"]).resolve()
    require(folder.is_dir(),"请为跨渲染器对照指定已有任务目录")
    jobs=[]
    for i,spec in enumerate(options.get("cameras",[dict(view="three",size=[320,320])])):
        cam=Camera(spec,source)
        for key,light in (("front",[0,.18,1]),("side",[-1,.25,.08]),("back",[.55,.45,-1])):
            file=folder/(Path(path).stem+"-"+str(i)+"-"+key+".png")
            require(not file.exists(),"请使用新的渲染文件名","exists",path=str(file))
            jobs.append(dict(**cam.as_dict(),axes=cam.axes.tolist(),light=light,out=str(file),direction=key))
    script=Path(__file__).with_name("blender_appearance.py")
    args=[blender_path({}),"-b","--factory-startup","--disable-autoexec","--python-exit-code","1","--python",str(script)]
    run=subprocess.run(args,input=json.dumps(dict(jobs=jobs,path=str(Path(path).resolve()))).encode(),
                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=600,
                       env=dict(os.environ,TEMP=str(folder),TMP=str(folder),PYTHONDONTWRITEBYTECODE="1"))
    log=run.stdout.decode(errors="replace")
    reply=[x[7:] for x in log.splitlines() if x.startswith("FORM3D ")]
    require(not run.returncode and reply,log[-1300:],"blender")
    report=json.loads(reply[-1])
    report["images"]=[]
    scene=painted(source,d)
    for job in jobs:
        cam=Camera({k:job[k] for k in ("center_mm","size","view","width_mm")},source)
        original=np.asarray(renderer.material().image(scene,cam,light=job["light"]),float)
        layers=renderer.surface(scene,cam)
        with Image.open(job["out"]) as f:
            delivered=np.asarray(f.convert("RGBA"),float)
        overlap=(layers.labels>0)&(delivered[:,:,3]>127)
        change=difference(layers.labels>0,delivered[:,:,3]>127)
        delta=abs(delivered[:,:,:3]-original[:,:,:3]).mean(2)
        per_part={n:float(delta[overlap&(layers.labels==i)].mean()) for i,n in enumerate(layers.names)
                  if n and np.any(overlap&(layers.labels==i))}
        report["images"].append(dict(out=job["out"],light=job["direction"],camera=cam.as_dict(),**change,
              mean_rgb_delta=per_part,compared_px=int(overlap.sum())))
    report["state"]="review" if all(x["compared_px"] for x in report["images"]) else "not_run"
    return report
