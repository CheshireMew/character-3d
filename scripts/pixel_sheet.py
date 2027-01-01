"""Static board and offline inspector for the same five native resolution plots."""
import base64
from io import BytesIO
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage as ndi

NAMES = ["原画", "模型", "半透明叠图", "轮廓偏差", "颜色偏差"]
FILES = ["01-reference.png", "02-model.png", "03-overlay.png", "04-edges.png", "05-color.png"]
RED, BLUE, MATCH = "#E44855", "#0081D3", "#394767"
INK, MUTED, RULE = "#18263E","#53647D","#DAE1EB"
HEAT = ["#102443","#1F6488","#16ABAB","#90D49F","#FFE16B","#FF853F","#E53353"]


def palette():
    colors = np.array([list(bytes.fromhex(c[1:])) for c in HEAT])
    return np.stack([np.interp(np.linspace(0,len(c)-1,256),np.arange(len(c)),c)
                     for c in colors.T],axis=1).round().astype("uint8")


def plots(a,b,ea,eb,da,db,valid,fa,fb,de,options):
    ref = Image.fromarray(a)
    model = Image.fromarray(b)
    yield ref
    yield model
    yield Image.blend(ref,model,.5)
    tol = options["edge_tolerance_px"]
    lines = np.full_like(b,[249,250,252])
    lines[valid & (fa|fb)] = [228,233,241]
    lines[ea|eb] = list(bytes.fromhex(MATCH[1:]))
    lines[ea & (db>tol)] = list(bytes.fromhex(RED[1:]))
    lines[eb & (da>tol)] = list(bytes.fromhex(BLUE[1:]))
    yield Image.fromarray(lines)
    heat = palette()[np.minimum(de*(255/options["heat_max"]),255).round().astype(np.uint8)]
    heat[~(valid & fa & fb)] = [232,236,242]
    yield Image.fromarray(heat)


def board(data, pictures):
    w,h = data["size"]
    width = 522
    height = min(790,max(380,round(width*h/w)))
    margin, gap, cap, head = 34,18,49,107
    page = Image.new("RGB",(2*margin+3*width+2*gap, head+2*(cap+height)+gap+78),"#F9FAFC")
    draw = ImageDraw.Draw(page)
    def font(n,bold=False):
        for name in (("msyhbd.ttc" if bold else "msyh.ttc"), "simhei.ttf","NotoSansCJK-Regular.ttc",
                     "DejaVuSans.ttf"):
            try:
                return ImageFont.truetype(name,n)
            except OSError:
                pass
        return ImageFont.load_default(size=n)
    small, label, strong, body = font(16),font(21,True),font(31,True),font(18)
    def text(x,y,value,f=body,fill=INK,anchor="lm",maximum=None):
        s = str(value)
        if maximum and draw.textlength(s,font=f)>maximum:
            while s and draw.textlength(s+"…",font=f)>maximum:
                s=s[:-1]
            s+="…"
        draw.text((x,y),s,font=f,fill=fill,anchor=anchor)
    def line(x,y,to):
        draw.line((x,y,to,y),fill=RULE,width=1)
    s = data["settings"]
    text(margin,43,data["title"],strong,maximum=1100)
    text(margin,82,"原尺寸像素对照    /    "+("原位叠合" if data["registration"]["mode"]=="identity"
                                          else "锚点配准")+"    /    sRGB · D65",body,MUTED)
    text(page.width-margin,50,f"{w} × {h} px",label,MUTED,"rm")
    for i,(name,src) in enumerate(zip(NAMES,pictures)):
        x = margin+(i%3)*(width+gap)
        y = head+(i//3)*(cap+height+gap)
        text(x,y+cap//2,f"0{i+1}",body,MUTED)
        text(x+37,y+cap//2,name,label)
        if i==2:
            text(x+width,y+cap//2,"50%  /  50%",small,MUTED,"rm")
        if i==3:
            text(x+width,y+cap//2,f"容差  {s['edge_tolerance_px']:g} px",small,MUTED,"rm")
        if i==4:
            text(x+width,y+cap//2,"ΔE76",small,MUTED,"rm")
        ratio = min(width/w,height/h)
        size = (round(w*ratio),round(h*ratio))
        if i==3 and ratio<.85:
            # Make thin edge pixels legible only on the reduced overview.
            key = np.asarray(src)
            d = max(1,min(3,round(.55/ratio)))
            a = (key[...,0]==228)&(key[...,1]==72)
            b = key[...,0]==0
            grey = key[...,0]==57
            out = key.copy()
            for mask,c in [(grey,MATCH),(a,RED),(b,BLUE)]:
                out[ndi.binary_dilation(mask,iterations=d)] = list(bytes.fromhex(c[1:]))
            src = Image.fromarray(out)
        page.paste(src.resize(size, Image.Resampling.LANCZOS),(x+(width-size[0])//2,y+cap+(height-size[1])//2))
    x = margin+2*(width+gap)
    y = head+cap+height+gap
    text(x,y+cap//2,"分区测量",label)
    text(x+width,y+cap//2,"边缘与内部颜色",small,MUTED,"rm")
    y += cap
    def row(y,cols,f=small,color=INK):
        for i,(offset,val) in enumerate(zip([0,205,305,402,518],cols)):
            text(x+offset,y,val,f,color,"rm" if i else "lm",maximum=118 if not i else None)
    line(x,y,x+width)
    row(y+21,["区域","原画 P95","模型 P95","平均 ΔE","内部像素"],small,MUTED)
    line(x,y+42,x+width)
    rows = [("整体",data["overall"]),*data["regions"].items()]
    def fmt(v):
        return "—" if v is None else f"{v:.1f}"
    step = min(34,max(28,(height-164)//len(rows)))
    count = (height-164)//step
    for i,(name,entry) in enumerate(rows[:count]):
        row(y+61+i*step,[name,fmt(entry["reference_edges"]["p95_px"]),
                       fmt(entry["model_edges"]["p95_px"]),fmt(entry["interior"]["mean_de"]),
                       f"{entry['interior']['pixels']:,}"],small if i else body)
    y += height-115
    line(x,y,x+width)
    text(x,y+23,"P95 为该方向 95% 边缘点到对图最近边缘的距离（px）。",small,MUTED)
    text(x,y+51,f"内部色差跳过距离两图轮廓 {s['edge_margin_px']:g} px 以内的点。" if s["edge_margin_px"]
         else "颜色统计包括边缘。",small,MUTED)
    text(x,y+79,"热力图显示全部共同前景，浅灰处未比较。" if len(rows)<=count
         else "其余分区请打开同目录的 index.html。",small,MUTED)
    y = page.height-42
    for i,(name,c) in enumerate([("原画独有",RED),("模型独有",BLUE),("容差内",MATCH)]):
        x = margin+i*158
        draw.ellipse([x,y-6,x+12,y+6],fill=c)
        text(x+22,y,name,small,MUTED)
    x = margin+width+gap
    text(x,y,"0",small,MUTED)
    page.paste(Image.fromarray(palette()[None,:,:]).resize((width-100,12)),(x+25,y-6))
    text(x+width,y,f"{s['heat_max']:g}+",small,MUTED,"rm")
    text(page.width-margin,y,"同一位置的颜色差异也会包含明暗和错位。",small,MUTED,"rm")
    return page


def write_report(target,data,a,b,ea,eb,da,db,valid,fa,fb,de,flat,zone_masks):
    images = list(plots(a,b,ea,eb,da,db,valid,fa,fb,de,data["settings"]))
    overview = board(data,images)
    template = Path(__file__).with_name("pixel_view.html").read_text(encoding="utf-8")
    target.mkdir()
    for key,im in zip(FILES,images):
        im.save(target/key)
    overview.save(target/"overview.png")
    data["files"] = FILES
    report = json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)
    (target/"metrics.json").write_text(report,encoding="utf-8")
    # Embedded PNGs keep the inspector portable and pixel readback usable under file://.
    def url(buf):
        return "data:image/png;base64,"+base64.b64encode(buf).decode("ascii")
    mask = BytesIO()
    Image.fromarray(np.where(valid&fa&fb,np.where(flat,255,128),0).astype("uint8")).save(mask,format="PNG")
    payload = dict(report=data,images=[url((target/k).read_bytes()) for k in FILES],
                   mask=url(mask.getvalue()),names=list(data["regions"]),zones=list(map(url,zone_masks)),heat=HEAT)
    html = template.replace("__PIXEL_DATA__",json.dumps(payload,ensure_ascii=True,allow_nan=False).replace("<",r"\u003c"))
    (target/"index.html").write_text(html,encoding="utf-8")
    return dict(out=str(target),overview=str(target/"overview.png"),viewer=str(target/"index.html"),
                metrics=str(target/"metrics.json"),**data)
