"""Render a registered, display-only drawing over a fixed orthographic clay view."""
import numpy as np
from PIL import Image, ImageFont

from .validation import require, vec


def paper(src):
    rgba = src.convert("RGBA")
    background = Image.new("RGB", rgba.size, "#f7f8fb")
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background


def align_image(src,cam,pairs):
    """Display the reference at the subject's scale, without warping or reposing it."""
    from .camera import project
    require(isinstance(pairs,list) and len(pairs)==2,"请指定两对原图像素和模型坐标")
    xy=np.array([vec(pixel,2) for pixel,xyz in pairs])
    uv=project(cam,np.array([vec(xyz) for pixel,xyz in pairs]))
    require((xy>=0).all() and (xy<src.size).all() and (uv>=0).all() and (uv<cam.size).all(),
            "锚点超出原图或机位画面")
    a,b=xy[1]-xy[0],uv[1]-uv[0]
    require(min(np.linalg.norm(a),np.linalg.norm(b))>=1 and a@b>0,
            "两个锚点需要分开，左右顺序一致")
    scale=np.linalg.norm(a)/np.linalg.norm(b)
    require(np.linalg.norm(a/scale-b)<=max(2.,.04*np.linalg.norm(b)),
            "原画与相机角度不符，请先匹配视角，或用 crop_px 仅作并排展示")
    x,y=xy.mean(0)+.5-scale*(uv.mean(0)+.5)
    return paper(src).transform(cam.size,Image.Transform.AFFINE,(scale,0,x,0,scale,y),
                                resample=Image.Resampling.BICUBIC,fillcolor="#f7f8fb")


def lineart(item, cam, spec):
    from .camera import project
    if not isinstance(item, dict) or "lineart" not in item:
        return None
    require({"size", "center_mm", "width_mm"} <= spec.keys(), "线稿叠图需要固定相机尺寸、中心和宽度")
    opacity = item.get("opacity", 1.)
    require(type(opacity) in (int,float) and 0 < opacity <= 1, "opacity 应在 (0,1] 内")
    with Image.open(item["lineart"]) as src:
        require("A" in src.getbands() or "transparency" in src.info, "线稿必须带透明背景")
        ink = src.convert("RGBA")
    low, high = ink.getchannel("A").getextrema()
    require(low == 0 and high > 0, "线稿需要透明背景与可见线条")
    if "anchors" in item:
        # Fit exactly one similarity transform for the whole sheet. Scaling X
        # and Y separately would hide the very width error under inspection.
        pairs = item["anchors"]
        require(isinstance(pairs,list) and len(pairs)==2, "需要两个 [原图像素, 模型毫米坐标] 锚点")
        xy = np.array([vec(pixel,2) for pixel, xyz in pairs])
        uv = project(cam, np.array([vec(xyz) for pixel, xyz in pairs]))
        require((xy>=0).all() and (xy<ink.size).all(), "线稿锚点超出原图")
        du,dv = uv[1]-uv[0]
        dx,dy = xy[1]-xy[0]
        require(np.hypot(du,dv)>=1 and np.hypot(dx,dy)>=1, "两个锚点必须在图上分开")
        a,b = (dx*du+dy*dv)/(du*du+dv*dv), (dy*du-dx*dv)/(du*du+dv*dv)
        inverse = np.array([[a,-b],[b,a]])
        origin = xy[0]+.5-inverse@(uv[0]+.5)
        ink = ink.transform(cam.size, Image.Transform.AFFINE,
                            np.column_stack([inverse,origin]).ravel().tolist(),
                            resample=Image.Resampling.BICUBIC)
    else:
        require(ink.size==cam.size, "未配准的线稿需要提供 anchors，不能自动拉伸")
    if opacity != 1:
        ink.putalpha(ink.getchannel("A").point(lambda v: round(v*opacity)))
    require(ink.getchannel("A").getbbox() is not None, "线稿未落在画面内")
    return ink


def clay_columns(renderer, frames, cam, hide, ink, wanted):
    outputs = {}
    for prefix, frame in (("base_", frames[0]), ("", frames[1])):
        for cut in (False, True):
            key = prefix + ("cut_" if cut else "")
            plain, drawn = key+"clay", key+"overlay"
            if plain not in wanted and (drawn not in wanted or ink is None):
                continue
            parts = {n:p for n,p in frame.items() if n not in hide} if cut else frame
            clay = renderer.image(parts, cam, "clay")
            if plain in wanted:
                outputs[plain] = clay
            if drawn in wanted and ink is not None:
                merged = clay.copy()
                merged.paste(ink, mask=ink.getchannel("A"))
                outputs[drawn] = merged
    return outputs


def font():
    for name in ("msyh.ttc", "NotoSansCJK-Regular.ttc", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, 16)
        except OSError:
            continue
    return ImageFont.load_default()
