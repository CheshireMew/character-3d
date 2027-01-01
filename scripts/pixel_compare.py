"""Compare two registered sRGB renders on the model's native pixel grid."""
from io import BytesIO
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageOps
from scipy import ndimage as ndi

if __package__:
    from .reference_overlay import registration
    from .pixel_sheet import write_report
else:
    from reference_overlay import registration
    from pixel_sheet import write_report


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(data, names):
    require(isinstance(data, dict), "需要 JSON 对象")
    unknown = data.keys() - set(names.split())
    require(not unknown, f"未知参数 {sorted(unknown)}")


def number(value, lo, hi, label):
    require(type(value) in (int, float) and lo <= value <= hi,
            f"{label} 应在 {lo} 至 {hi} 之间")
    return value


def read(path):
    with Image.open(path) as source:
        im = ImageOps.exif_transpose(source)
        if im.info.get("icc_profile"):
            icc = ImageCms.ImageCmsProfile(BytesIO(im.info["icc_profile"]))
            base = im if im.mode in ("RGB", "CMYK", "L") else im.convert("RGB")
            rgb = ImageCms.profileToProfile(base, icc, ImageCms.createProfile("sRGB"), outputMode="RGB")
        else:
            rgb = im.convert("RGB")
        return np.array(rgb), np.asarray(im.convert("RGBA").getchannel("A"))


def mask_spec(spec, rgb, alpha, base):
    """Foreground mask in its own image coordinates. Never guess a subject by default."""
    h,w = alpha.shape
    valid = alpha >= 128
    if spec is None:
        return valid, "alpha" if not valid.all() else "frame"
    if isinstance(spec, str):
        with Image.open(base / spec) as im:
            im = ImageOps.exif_transpose(im)
            require(im.size == (w,h), "蒙版须与所对应的图片同尺寸")
            return valid & (np.asarray(im.convert("L")) >= 128), "mask"
    fields(spec, "background distance sides")
    stops = np.asarray(spec.get("background"), float)
    require(stops.ndim == 2 and stops.shape[1] == 4 and len(stops) > 0 and
            np.all(np.diff(stops[:,0]) > 0) and np.all((stops[:,0]>=0) & (stops[:,0]<h)) and
            np.all((stops[:,1:]>=0) & (stops[:,1:]<=255)), "background 需要按行递增的 [y,R,G,B]")
    # Only a border-connected match is background. An enclosed highlight may
    # have exactly the colour of the paper.
    limit = number(spec.get("distance"),0,442,"distance")
    sq = np.zeros((h,w),np.float32)
    for c in range(3):
        bg = np.interp(np.arange(h),stops[:,0],stops[:,c+1]).astype(np.float32)
        sq += np.square(rgb[:,:,c]-bg[:,None])
    candidate = (sq <= limit**2) | ~valid
    sides = spec.get("sides",["top","bottom","left","right"])
    require(isinstance(sides,list) and sides and all(s in ("top","bottom","left","right") for s in sides),
            "sides 需要给定非空的背景入口边列表")
    seeds = np.zeros_like(candidate)
    for s in sides:
        if s=="top": seeds[0] = candidate[0]
        if s=="bottom": seeds[-1] = candidate[-1]
        if s=="left": seeds[:,0] = candidate[:,0]
        if s=="right": seeds[:,-1] = candidate[:,-1]
    require(seeds.any(), "指定的边没有匹配的背景色，请检查 background、distance 或 sides")
    return valid & ~ndi.binary_propagation(seeds, mask=candidate), "border_estimate"


def align(anchors, source, target, a, alpha, fg):
    w,h = target
    if anchors is None:
        require(source == target, "两图大小不同，请提供同机位 anchors。不会自动拉伸。")
        return a,alpha,fg,np.ones((h,w),bool),dict(mode="identity",scale=1.,degrees_clockwise=0.,
                                                  translation=[0.,0.],anchor_error_px={})
    project, meta = registration(anchors)
    for points in anchors.values():
        for (x,y),(width,height) in zip(points,(source,target)):
            require(0<=x<width and 0<=y<height, "配准锚点超出画幅")
    z = project(1)-project(0)
    # ndimage transforms [row,column] with an output-to-input matrix.
    inv = 1/z
    # With constant padding, even -3e-15 at the first row falls outside.
    # Snap only floating-point noise at integer transforms, never real subpixels.
    def snap(value):
        return round(value) if abs(value-round(value))<1e-10 else value
    matrix = [[snap(inv.real),snap(inv.imag)],[-snap(inv.imag),snap(inv.real)]]
    shift = -project(0)*inv
    def warp(arr, order=0):
        return ndi.affine_transform(arr, matrix, offset=(snap(shift.imag),snap(shift.real)),
                                    output_shape=(h,w), order=order, prefilter=False)
    area = warp(np.ones(alpha.shape, np.uint8)).astype(bool)
    require(area.any(), "配准后没有共同画幅")
    weight = warp(alpha.astype(np.float32),1)
    result = np.empty((h,w,3),np.uint8)
    for c in range(3):
        channel = warp(a[:,:,c].astype(np.float32)*alpha,1)
        result[:,:,c] = np.clip(np.rint(channel / np.maximum(weight,1e-6)),0,255)
    return result, weight.round().astype(np.uint8), warp(fg), area, dict(mode="similarity",**meta)


def matte(rgb,alpha):
    if np.all(alpha==255):
        return rgb
    image = Image.new("RGB",alpha.shape[::-1],"#F5F6F9")
    image.paste(Image.fromarray(rgb),mask=Image.fromarray(alpha))
    return np.asarray(image)


def zone(spec, shape):
    h,w = shape
    fields(spec, "box polygons reference_mask model_mask")
    keep = np.ones(shape, bool)
    if "box" in spec:
        box = spec["box"]
        require(isinstance(box,list) and len(box)==4 and all(type(n)==int for n in box)
                and 0<=box[0]<box[2]<=w and 0<=box[1]<box[3]<=h, "box 需要画幅内的 [左,上,右,下]")
        keep[:] = False
        keep[box[1]:box[3],box[0]:box[2]] = True
    if "polygons" in spec:
        im = Image.new("1",(w,h))
        polygons = spec["polygons"]
        require(isinstance(polygons,list) and polygons, "polygons 需要多边形列表")
        for polygon in polygons:
            pts = np.asarray(polygon)
            require(pts.ndim==2 and pts.shape[1]==2 and len(pts)>=3 and pts.dtype.kind in "iu"
                    and np.all((pts>=0)&(pts<[w,h])), "多边形需要至少三个画幅内整数点")
            ImageDraw.Draw(im).polygon([tuple(p) for p in pts.tolist()],fill=1)
        keep &= np.asarray(im)
    return keep


def lab(rgb):
    """sRGB, D65, CIELAB. Float conversion avoids clipping negative a* or b*."""
    v = rgb.astype(np.float32)/255
    v = np.where(v <= .04045, v/12.92, ((v+.055)/1.055)**2.4)
    matrix = np.array([[.4124564,.3575761,.1804375],[.2126729,.7151522,.072175],
                       [.0193339,.119192,.9503041]], np.float32)
    matrix /= np.array([.95047,1.,1.08883],np.float32)[:,None]
    t = v @ matrix.T
    f = np.where(t > (6/29)**3, np.cbrt(t), t*(841/108)+4/29)
    return np.stack((116*f[...,1]-16,500*(f[...,0]-f[...,1]),200*(f[...,1]-f[...,2])),axis=-1)


def delta_map(a,b):
    out = np.empty(a.shape[:2],np.float32)
    for i in range(0,len(a),128):
        sl = slice(i,i+128)
        out[sl] = np.linalg.norm(lab(b[sl])-lab(a[sl]),axis=-1)
    return out


def edges(rgb, fg, area, threshold):
    """Thin ridges in the strongest colour channel plus any explicit silhouette."""
    mag = np.zeros(fg.shape,np.float32)
    angle = np.zeros(fg.shape,np.uint8)
    for c in range(3):
        img = ndi.gaussian_filter(rgb[:,:,c].astype(np.float32),1.)
        x,y = ndi.sobel(img,axis=1)/8, ndi.sobel(img,axis=0)/8
        v = np.hypot(x,y)
        better = v > mag
        angle[better] = np.rint(np.arctan2(y[better],x[better])*(4/math.pi)).astype(np.int8)%4
        np.maximum(mag,v,out=mag)
    peak = np.zeros_like(fg)
    for i,axis in enumerate(((0,1),(1,1),(1,0),(1,-1))):
        prev = np.roll(mag,axis,axis=(0,1))
        nxt = np.roll(mag,(-axis[0],-axis[1]),axis=(0,1))
        peak |= (angle==i) & (mag>prev) & (mag>=nxt)
    interior = ndi.binary_erosion(fg,border_value=1)
    line = (fg & ~interior) | (peak & (mag>=threshold) & interior)
    line[[0,-1],:] = False
    line[:,[0,-1]] = False
    if not area.all():
        line &= ndi.binary_erosion(area,iterations=3)
    return line


def distances(line):
    # No opposite edge is different from an exact match.
    if not line.any():
        return np.full(line.shape, np.inf, np.float32)
    return ndi.distance_transform_edt(~line).astype(np.float32)


def rounded(x):
    return round(float(x), 4)


def worst(values, mask):
    idx = np.argmax(np.where(mask,values,-1))
    y,x = np.unravel_index(idx,mask.shape)
    return [int(x),int(y)]


def edge_stats(line, dist, tol):
    n = int(line.sum())
    row = dict(samples=n, over_px=int((line & (dist>tol)).sum()))
    if not n or not np.isfinite(dist[line]).all():
        return dict(row, mean_px=None,p95_px=None,max_px=None,worst_xy=None)
    d = dist[line]
    return dict(row,mean_px=rounded(d.mean(dtype=float)),p95_px=rounded(np.percentile(d,95)),
                max_px=rounded(d.max()),worst_xy=worst(dist,line) if d.max()>0 else None)


def color_stats(a,b,de,mask,tol):
    count = int(mask.sum())
    if not count:
        return dict(pixels=0,mean_de=None,mean_rgb_delta=None)
    value = de[mask]
    total = np.zeros(3, np.float64)
    absolute = total.copy()
    for i in range(0,len(mask),128):
        sl = slice(i,i+128)
        d = b[sl][mask[sl]].astype(np.int16)-a[sl][mask[sl]]
        total += d.sum(axis=0, dtype=np.int64)
        absolute += np.abs(d).sum(axis=0, dtype=np.int64)
    return dict(pixels=count,mean_de=rounded(value.mean(dtype=float)),median_de=rounded(np.median(value)),
                p95_de=rounded(np.percentile(value,95)),max_de=rounded(value.max()),
                worst_xy=worst(de,mask) if value.max()>0 else None, over_px=int((value>tol).sum()),
                identical_px=int((value==0).sum()),mean_rgb_delta=(total/count).round(3).tolist(),
                mean_abs_rgb_delta=(absolute/count).round(3).tolist())


def compare(reference, model, out, profile=None):
    target = Path(out).resolve()
    if target.exists():
        raise FileExistsError(target)
    if not target.parent.is_dir():
        raise FileNotFoundError(target.parent)
    base = Path.cwd()
    if isinstance(profile,(str,Path)):
        base = Path(profile).resolve().parent
        profile = json.loads(Path(profile).read_text(encoding="utf-8-sig"))
    cfg = {} if profile is None else profile
    fields(cfg, "anchors reference_mask model_mask regions ignore edge_threshold edge_tolerance_px "
                "edge_margin_px color_tolerance heat_max title")
    require(isinstance(cfg.get("title",""),str), "title 应为字符串")
    params = dict(edge_threshold=number(cfg.get("edge_threshold",6),.01,255,"edge_threshold"),
                  edge_tolerance_px=number(cfg.get("edge_tolerance_px",2),0,1000,"edge_tolerance_px"),
                  edge_margin_px=number(cfg.get("edge_margin_px",3),0,256,"edge_margin_px"),
                  color_tolerance=number(cfg.get("color_tolerance",5),0,400,"color_tolerance"),
                  heat_max=number(cfg.get("heat_max",25),.01,400,"heat_max"))
    regions = cfg.get("regions",{})
    require(isinstance(regions,dict) and len(regions)<=128 and
            all(isinstance(k,str) and k.strip() for k in regions), "regions 需要最多 128 个具名区域")
    a0,aa0 = read(reference)
    b,ba = read(model)
    h,w = ba.shape
    require(min(h,w,*aa0.shape)>=5, "图像最短边至少 5 像素")
    fa0,ma = mask_spec(cfg.get("reference_mask"),a0,aa0,base)
    fb,mb = mask_spec(cfg.get("model_mask"),b,ba,base)
    a,aa,fa,area,reg = align(cfg.get("anchors"),aa0.shape[::-1],(w,h),a0,aa0,fa0)
    # Use exactly the same pixel values for reporting and interactive inspection.
    original_b = b
    a,b = matte(a,aa),matte(b,ba)
    ignore = zone(dict(polygons=cfg["ignore"]),ba.shape) if "ignore" in cfg else np.zeros_like(fb)
    valid = area & ~ignore
    require(valid.any(), "没有可比较画幅")
    ea = edges(a,fa,area,params["edge_threshold"]) & valid
    eb = edges(b,fb,area,params["edge_threshold"]) & valid
    da,db = distances(ea),distances(eb)
    de = delta_map(a,b)
    margin = params["edge_margin_px"]
    tol = params["edge_tolerance_px"]
    flat = (da>margin)&(db>margin) if margin else np.ones_like(area)
    def summarize(region, left, right):
        use = region & valid
        common = use & left & right
        # Boundary distances use the full frame, not the artificial crop border.
        return dict(area_px=int(region.sum()),valid_px=int(use.sum()),
                    reference_only_px=int((use & left & ~right).sum()),
                    model_only_px=int((use & right & ~left).sum()),
                    reference_edges=edge_stats(ea & use & left,db,tol),
                    model_edges=edge_stats(eb & use & right,da,tol),
                    color=color_stats(a,b,de,common,params["color_tolerance"]),
                    interior=color_stats(a,b,de,common & flat,params["color_tolerance"]))
    warnings = []
    if "frame" in (ma,mb):
        warnings.append("不透明图未指定前景蒙版，统计可能含背景。")
    if "border_estimate" in (ma,mb):
        warnings.append("前景按边界连通背景估计，浅色细边可能漏分。")
    if reg.get("two_points_only"):
        warnings.append("仅两对锚点，无法用配准残差验证其余位置。")
    if not area.all():
        warnings.append("原画投影未覆盖的画幅不计入。")
    if not (fa&fb&valid).any():
        warnings.append("没有共同前景，不计算色差。")
    data = dict(title=cfg.get("title","原画与模型"), size=[w,h],reference=Path(reference).name,
                model=Path(model).name,registration=reg,settings=params,foreground=[ma,mb],
                warnings=warnings,regions={},overall=summarize(np.ones_like(area),fa,fb))
    zone_masks = []
    for name, spec in regions.items():
        region = zone(spec,ba.shape)
        left,right = fa,fb
        if "reference_mask" in spec:
            extra,_ = mask_spec(spec["reference_mask"],a0,aa0,base)
            left = fa & align(cfg.get("anchors"),aa0.shape[::-1],(w,h),a0,aa0,extra)[2]
        if "model_mask" in spec:
            right = fb & mask_spec(spec["model_mask"],original_b,ba,base)[0]
        row = summarize(region,left,right)
        # Compact, lossless viewer mask so a polygon or material ID is not shown
        # as if the entire bounding rectangle had been sampled.
        buf = BytesIO()
        Image.fromarray(np.where(region & valid & left & right,255,
                                np.where(region & valid,128,0)).astype("uint8")).save(buf,format="PNG")
        zone_masks.append(buf.getvalue())
        yy,xx = np.nonzero(region & (left|right) & valid)
        if len(xx):
            row["box"] = [int(xx.min()),int(yy.min()),int(xx.max()+1),int(yy.max()+1)]
        if not row["interior"]["pixels"]:
            warnings.append(f"{name} 没有可用于内部颜色统计的像素。")
        elif row["interior"]["pixels"] < 32:
            warnings.append(f"{name} 内部少于 32 个像素，请检查取样范围。")
        data["regions"][name] = row
    return write_report(target,data,a,b,ea,eb,da,db,valid,fa,fb,de,flat,zone_masks)
