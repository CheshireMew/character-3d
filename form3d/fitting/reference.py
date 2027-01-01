"""Compare registered art, generated ink and visible projected contours."""
import cv2
import numpy as np
from PIL import Image

from ..validation import require
from .report import grid, output


def load(spec, size=None, key="image"):
    with Image.open(spec[key]) as source:
        im=source.convert("RGBA")
    if "crop" in spec:
        x,y,u,v=spec["crop"]
        require(0<=x<u<=im.width and 0<=y<v<=im.height,"参考图裁切越界")
        im=im.crop((x,y,u,v))
    if size:
        require(abs(im.width*size[1]/(im.height*size[0])-1)<.015,"参考图和相机宽高比不匹配")
        im=im.resize(size,Image.Resampling.LANCZOS)
    bg=Image.new("RGB",im.size,"white")
    bg.paste(im,mask=im.getchannel("A"))
    return bg


def edge(a):
    return a & ~cv2.erode(a.astype("uint8"),np.ones((3,3),"uint8")).astype(bool)


def extract(im,mode="edges",colors=None):
    rgb=np.asarray(im)
    r,g,b=rgb.transpose(2,0,1).astype("int16")
    gray=cv2.cvtColor(rgb,cv2.COLOR_RGB2GRAY)
    if mode=="edges":
        return cv2.Canny(cv2.GaussianBlur(gray,(5,5),1.1),32,80)>0
    if mode=="ink":
        return gray<155
    if mode=="outline":
        m=cv2.morphologyEx((gray<225).astype("uint8"),cv2.MORPH_CLOSE,np.ones((3,3),"uint8"))
        cc=cv2.findContours(m.astype("uint8"),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)[0]
        return cv2.drawContours(np.zeros_like(gray),cc,-1,255,1)>0
    if mode=="iris":
        return (r>g*1.45)&(r>b*1.18)&(r>88)
    if mode=="gold":
        return (r>g*1.04)&(g>b*1.28)&(r>135)
    if mode=="lavender":
        return (b>r+15)&(b>g+18)&(r>75)
    if mode=="hem":
        return ((r<125)&(g>136)&(b>152))|((r>179)&(g<143)&(b<114))
    if mode=="color":
        require(colors,"缺少颜色范围")
        return np.logical_or.reduce([cv2.inRange(rgb,tuple(lo),tuple(hi))>0 for lo,hi in colors])
    raise ValueError("未知的提取方式 "+mode)


def distance(mask):
    return (cv2.distanceTransform((~mask).astype("uint8"),cv2.DIST_L2,cv2.DIST_MASK_PRECISE)
            if mask.any() else np.full(mask.shape,np.hypot(*mask.shape),np.float32))


def compare(a,b,tolerance):
    require(a.shape==b.shape and tolerance>0,"检查尺度或容差无效")
    da,db=distance(a),distance(b)
    missing=a&(db>tolerance)
    extra=b&(da>tolerance)
    out=np.full((*a.shape,3),248,"uint8")
    out[a|b]=[47,62,78]
    out[missing]=[221,49,65]
    out[extra]=[12,138,199]
    def loss(d,m):
        return float(np.mean(np.minimum(d[m],tolerance*5))) if m.any() else 5*tolerance
    result=dict(missing=float(missing.sum()/max(1,a.sum())),extra=float(extra.sum()/max(1,b.sum())),
                reference_px=int(a.sum()),test_px=int(b.sum()),
                to_test_px=loss(db,a),to_reference_px=loss(da,b))
    return result,Image.fromarray(out)


def describe(m,minimum=14):
    count,labels,stats,centers=cv2.connectedComponentsWithStats(m.astype("uint8"))
    ids=[i for i in range(1,count) if stats[i,4]>=minimum]
    ids.sort(key=lambda i:-stats[i,4])
    holes=cv2.findContours(m.astype("uint8"),cv2.RETR_CCOMP,cv2.CHAIN_APPROX_SIMPLE)
    nh=sum(1 for i,c in enumerate(holes[0]) if holes[1][0,i,3]>=0 and cv2.contourArea(c)>=minimum)
    return dict(pixels=int(m.sum()),islands=len(ids),holes=nh,
                regions=[dict(box=stats[i,:4].tolist(),center=centers[i].round(2).tolist(),
                              area=int(stats[i,4])) for i in ids[:12]])


def motifs(mask,zone):
    """Count wide details while discounting a thin chain or trim."""
    axis=zone["sequence"]
    require(axis in ("vertical","horizontal"),"排列方向无效")
    if axis=="horizontal":
        mask=mask.T
    occupied=np.flatnonzero(mask.sum(1)>=zone.get("cross_px",8))
    groups=np.split(occupied,np.flatnonzero(np.diff(occupied)>zone.get("bridge_px",3)+1)+1)
    marks=[]
    for g in groups:
        if len(g)<zone.get("min_run",4):
            continue
        y,x=np.where(mask[g[0]:g[-1]+1])
        a,b=int(x.min()),int(x.max())
        marks.append(dict(begin=int(g[0]),end=int(g[-1]),width=b-a+1,center=float((a+b)/2)))
    return marks


def ornaments(mask,params):
    """Compare the coloured shapes with the white shapes inside ink outlines.

    A thin diagonal hair strand and a chain link can cross the same scanline.
    Keep only the closed ornaments on the specified attachment axis.
    """
    im=mask.astype("uint8")
    if params.get("sequence")=="horizontal":
        im=im.T.copy()
    contours,tree=cv2.findContours(im,cv2.RETR_TREE,cv2.CHAIN_APPROX_SIMPLE)
    inside=params["shapes"]=="enclosed"
    require(params["shapes"] in ("filled","enclosed"),"选择实心色块或轮廓内区")
    marks=[]
    for i,c in enumerate(contours):
        parent=int(tree[0,i,3])
        depth=0
        while parent>=0:
            depth+=1
            parent=int(tree[0,parent,3])
        if (depth%2==1)!=inside:
            continue
        x,y,w,h=cv2.boundingRect(c)
        u=x+(w-1)*.5
        if min(w,h)<params.get("min_span_px",8) or abs(u-(im.shape[1]-1)*.5)>params.get("axis_px",im.shape[1]):
            continue
        hull=cv2.convexHull(c)
        if cv2.contourArea(hull)<=0:
            continue
        corners=cv2.approxPolyDP(hull,params.get("epsilon_px",.035*w),True)
        marks.append((dict(begin=y,end=y+h-1,width=w,center=u,
                           hull_corners=len(corners),fill=round(cv2.contourArea(c)/cv2.contourArea(hull),3)),c))
    marks.sort(key=lambda item:item[0]["begin"])
    shapes=np.zeros_like(im)
    for _,c in marks:
        cv2.drawContours(shapes,[c],0,1,-1)
    if params.get("sequence")=="horizontal":
        shapes=shapes.T
    return [item for item,_ in marks],edge(shapes.astype(bool))


def read(q):
    im=load(q)
    other=None
    if "drawing" in q:
        spec=q["drawing"]
        other=load(spec if isinstance(spec,dict) else dict(image=spec),im.size)
    zones=q.get("zones") or [dict(name="整图")]
    findings=[]
    rows=[]
    for zone in zones:
        box=zone.get("box",[0,0,*im.size])
        x,y,u,v=box
        require(0<=x<u<=im.width and 0<=y<v<=im.height,"局部区域越界")
        ref=im.crop(box)
        mode=zone.get("mode",q.get("mode","edges"))
        a=extract(ref,mode,zone.get("colors",q.get("colors")))
        minimum=zone.get("min_px",14)
        record=dict(name=zone["name"],box=box,mode=mode,source=describe(a,minimum),flags=[])
        def check(data,side):
            if not data["pixels"]:
                record["flags"].append(side+"没有足够线索，检查图层、取景或提取方式")
            for k in ("islands","holes"):
                if k in zone and data[k]!=zone[k]:
                    record["flags"].append(f"{side} {k} 预期 {zone[k]}，实测 {data[k]}")
        check(record["source"],"原画")
        if "shapes" in zone:
            record["source"]["motifs"],a=ornaments(a,zone)
            if not record["source"]["motifs"]:
                record["flags"].append("未识别出完整饰件，检查裁切和轮廓")
        elif "sequence" in zone:
            record["source"]["motifs"]=motifs(a,zone)
        row=[ref,Image.fromarray((~a).astype("uint8")*255).convert("RGB")]
        if other:
            b=extract(other.crop(box),zone.get("test_mode","ink"),zone.get("colors",q.get("colors")))
            record["drawing"]=describe(b,minimum)
            check(record["drawing"],"线稿")
            if "sequence" in zone or "shapes" in zone:
                original=record["source"]["motifs"]
                params=dict(zone,**zone.get("test",{}))
                if "shapes" in zone:
                    marks,b=ornaments(b,params)
                else:
                    marks=motifs(b,params)
                record["drawing"]["motifs"]=marks
                if not original or len(original)!=len(marks):
                    record["flags"].append(f"排列数量不同或无法识别，原画 {len(original)}，线稿 {len(marks)}")
                elif any(abs(u["begin"]-v["begin"])>zone.get("offset_px",12) or
                         abs(u["center"]-v["center"])>zone.get("offset_px",12) for u,v in zip(original,marks)):
                    record["flags"].append("排列位置偏移，检查吊坠间距、飘带起点或遮挡")
                if "shapes" in zone:
                    for i,(u,v) in enumerate(zip(original,marks),1):
                        if u["hull_corners"]!=v["hull_corners"] or abs(u["fill"]-v["fill"])>zone.get("fill_delta",.28):
                            record["flags"].append(f"第 {i} 件的外缘转角或凹入量不同，复核形状")
            score,diff=compare(a,b,zone.get("tolerance_px",max(2,min(ref.size)*.012)))
            record.update(score)
            for k,msg in [("missing","原图有线索，线稿缺失"),("extra","线稿多出线条")]:
                if score[k]>zone.get("max_"+k,.28):
                    record["flags"].append(msg+"，检查遮挡和生成错误")
            row.extend([other.crop(box),diff])
        findings.append(record)
        if "out" in q:
            from PIL.ImageOps import pad
            rows.append([pad(i,(360,330),color="white") for i in row])
    result=dict(zones=findings,flagged=[a["name"] for a in findings if a["flags"]],status="needs_review")
    if rows:
        columns=["原图","提取结果"]+(["线稿","红色为漏线，蓝色为多线"] if other else [])
        result["path"]=output(grid(rows,columns,[a["name"] for a in findings]),q["out"])
    return result
