"""Form3D portrait contact sheets. Each column shares one map across all crops."""
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

from .validation import fields, require, vec
from .review_layers import font

LABELS = dict(original="原图",redraw="高清重绘",initial="初始建模",model="当前建模")


def caption(src):
    tag = LABELS[src["kind"]]
    label = src.get("label","")
    return "  ·  ".join([tag] + (["r"+str(src["rev"])] if "rev" in src else [])
                         + ([label] if label and label!=tag else []))


def panel(view, frame_box, scale, width, height, guides):
    src,frame,pic = view
    # From output pixel to native source. Do not re-fit to an individual eye or crop.
    inv = np.linalg.inv(frame.matrix)
    coeff = np.column_stack((inv/scale,frame.origin+inv@frame_box[:2]))
    pane = pic.transform((width,height),Image.Transform.AFFINE,tuple(coeff.ravel()),
                         resample=Image.Resampling.BICUBIC,fillcolor="white")
    if pane.mode=="RGBA":
        rgb = Image.new("RGB",pane.size,"white")
        rgb.paste(pane,mask=pane.getchannel("A"))
        pane = rgb
    if not guides:
        return pane
    draw = ImageDraw.Draw(pane)
    def pixel(pt):
        return tuple((frame.xy(pt)-frame_box[:2])*scale)
    def line(a,b,color):
        draw.line((a,b),fill="#28233b",width=4)
        draw.line((a,b),fill=color,width=2)
        for point in (a,b):
            draw.ellipse([point[0]-3,point[1]-3,point[0]+3,point[1]+3],fill=color,outline="#28233b")
    for row in src.get("eyes",{}).values():
        if "inner" in row:
            a,b = pixel(row["inner"]),pixel(row["outer"])
            draw.line([a,(b[0],a[1])],fill="#9785ce",width=2)
            line(a,b,"#57f2df")
        if "upper" in row:
            line(pixel(row["upper"]),pixel(row["lower"]),"#ff85ae")
        if "iris" in row:
            a,b = [pixel(p) for p in row["iris"]]
            x,y = (a[0]+b[0])/2,(a[1]+b[1])/2
            draw.line((x,y-16,x,y+16),fill="#50deff",width=2)
            for u,v in (a,b):
                draw.line((u,v-6,u,v+6),fill="#50deff",width=2)
        if "pupil" in row:
            x,y = pixel(row["pupil"])
            draw.ellipse([x-4,y-4,x+4,y+4],fill="#ffdb6c",outline="#28233b")
            if "pupil_size" in row:
                w,h = np.asarray(row["pupil_size"])*frame.scale*scale/2
                draw.ellipse([x-w,y-h,x+w,y+h],outline="#ffdb6c",width=2)
    return pane


def write(q, refs, models, span, show):
    rows = [[ref] for ref in refs] if refs and show!="changes" else [[]]
    for row in rows:
        if show!="current":
            row.append(models["initial"])
        row.append(models["model"])
    labels = [[caption(src) for src,_,_ in row] for row in rows]
    paths = {k:Path(v).resolve() for k,v in q["out"].items()}
    require(len(set(paths.values()))==len(paths),"各对照图请使用不同路径")
    for p in paths.values():
        require(p.suffix.lower()==".png" and p.parent.is_dir(),"请选择现有目录中的新 PNG 路径")
        require(not p.exists(),"对照图已存在，请使用新文件名","exists",path=str(p))
    boxes = q.get("boxes",{})
    fields(boxes,"eyes head")
    defaults = dict(eyes=[-1.24,-.49,1.24,.49],head=[-2.62,-3.54,2.62,1.36])
    crops,sheets = {},{}
    for kind,path in paths.items():
        name = "eyes" if kind=="marks" else kind
        box = vec(boxes[name],4) if name in boxes else np.asarray(defaults[name])*span
        width = 760 if name=="eyes" else 820
        require(box[2]>box[0] and box[3]>box[1],"裁框需从左上到右下")
        scale = width/(box[2]-box[0])
        height = round(scale*(box[3]-box[1]))
        require(1<=height<=4096 and (width+4)*len(rows[0])*(height+60)*len(rows)<=32_000_000,
                "请缩小对照页范围或分批查看参考图")
        crops[name] = box.tolist()
        page = Image.new("RGB", ((width+4)*len(rows[0])-4,(height+60)*len(rows)-4),"#eeeeF3")
        pen,face = ImageDraw.Draw(page),font()
        for i,row in enumerate(rows):
            for j,view in enumerate(row):
                x,y = j*(width+4),i*(height+60)
                text = labels[i][j]
                f = face.font_variant(size=23) if hasattr(face,"font_variant") else face
                require(pen.textlength(text,font=f)<=width-20,"请缩短版本名")
                pen.rectangle([x,y,x+width-1,y+55],fill="#29253c")
                pen.text((x+width//2,y+27),text,anchor="mm",font=f,fill="white")
                page.paste(panel(view,box,scale,width,height,kind=="marks"),(x,y+56))
        sheets[path] = page
    for path,page in sheets.items():
        with path.open("xb") as stream:
            page.save(stream,format="PNG")
    return dict(paths={k:str(v) for k,v in paths.items()},columns=labels,boxes=crops)
