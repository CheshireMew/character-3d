"""Orthographic XY cuts through the loft triangles, including their cap fans."""
from pathlib import Path

import numpy as np
from PIL import Image
from .validation import positive, require, vec


def mask(part, center, width, size):
    """Even-odd scan conversion of the plane intersection, with half-open shared edges."""
    w, h = size
    a = part.v[part.f] - center
    b = np.roll(a, 1, axis=1)
    cuts = (a[:, :, 2] > 0) != (b[:, :, 2] > 0)
    p, e = a[cuts], b[cuts]-a[cuts]
    segments = (p[:, :2]-e[:, :2]*(p[:, 2]/e[:, 2])[:, None]).reshape(-1, 2, 2)
    segments = segments*[w/width, -w/width]+[w*.5, h*.5]
    l, r = segments[:, 0], segments[:, 1]
    rows = np.arange(h)+.5
    ys, ids = np.nonzero((l[:, 1] > rows[:, None]) != (r[:, 1] > rows[:, None]))
    d = r[ids]-l[ids]
    xs = l[ids, 0]+(rows[ys]-l[ids, 1])*d[:, 0]/d[:, 1]
    # Crossings to the left of the frame still determine the initial inside state.
    pixels = np.zeros((h, w+1), dtype=np.uint8)
    np.bitwise_xor.at(pixels, (ys, np.clip(np.ceil(xs-.5).astype(int), 0, w)), 1)
    return np.bitwise_xor.accumulate(pixels[:, :-1], axis=1).astype(bool)


def head_mask(head, center, width, size):
    """Shared HairLab radial head under the three hair sections."""
    from .hair.geometry import clearance
    w,h = size
    x = (np.arange(w)+.5-w*.5)*(width/w)+center[0]
    y = (h*.5-np.arange(h)-.5)*(width/w)+center[1]
    out = np.zeros((h,w),bool)
    for a in range(0,h,64):
        block = out[a:a+64]
        p = np.empty((*block.shape,3))
        p[:,:,0],p[:,:,1],p[:,:,2] = x,y[a:a+64,None],center[2]
        block[:] = clearance(head,p)[0]<0
    return out


def section(before, after, q, middle=None):
    from .hair.collections import collection
    ids = q.get("only")
    if "only" in q:
        require(isinstance(ids, list) and len(ids) == 2 and ids[0] != ids[1] and
                all(after[k].guide is not None for k in ids), "横截面需要两个不同的发束 ID")
    center = vec(q["center_mm"])
    width = positive(q["width_mm"], "width_mm")
    w, h = q.get("size", [600, 360])
    require(all(type(d) is int and 32 <= d <= 2048 for d in (w,h)), "截面边长需为 32 到 2048")
    out = Path(q["out"])
    require(out.suffix.lower() == ".png", "截面图请使用 PNG")
    scenes = (before,after) if middle is None else (before,middle,after)
    result = Image.new("RGB", (len(scenes)*(w+4)-4, h), "white")
    if ids is None:
        hair,spec = collection(after,q.get("collection"))
        colors = ["#f5f4f7","#69588f","#e74553","#d8d3de"]
        legend = ["hair","intersection","head"]
        size = (2*w,2*h)
        head = head_mask(spec["head"],center,width,size)
    else:
        colors = ["#f1f0f4", "#69588f", "#dda451", "#de3647"]
        legend = [*ids,"intersection"]
        size = (3*w,3*h)
    palette = np.array([list(bytes.fromhex(c[1:])) for c in colors], np.uint8)
    for i, scene in enumerate(scenes):
        if ids is None:
            filled = np.zeros(head.shape,np.uint16)
            for k in hair:
                part = scene[k]
                if part.bounds[0,2]<=center[2]<=part.bounds[1,2]:
                    filled += mask(part,center,width,size)
            pixels = palette[np.where(head & (filled==0),3,np.minimum(filled,2))]
        else:
            first, second = (mask(scene[k], center, width, size) for k in ids)
            pixels = palette[first.astype(np.uint8)+2*second.astype(np.uint8)]
        pane = Image.fromarray(pixels).resize((w, h), Image.Resampling.LANCZOS)
        result.paste(pane, (i*(w+4), 0))
    with out.open("xb") as stream:
        result.save(stream, format="PNG")
    return dict(path=str(out.resolve()), left=q["base"], right=q["rev"], plane_z_mm=float(center[2]),
                colors=dict(zip(legend,colors[1:])),**({"middle":q["middle"]} if middle is not None else {}))
