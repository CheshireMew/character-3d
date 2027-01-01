"""Tables of actual render passes and registered reference data."""
from pathlib import Path
from PIL import Image,ImageDraw
from ..validation import require
from ..review_layers import font


def grid(rows,columns,headers):
    w,h=rows[0][0].size
    dx=4
    dest=Image.new("RGB",((w+dx)*len(columns)-dx,30+(h+34)*len(rows)),"#18212d")
    pen=ImageDraw.Draw(dest)
    f=font()
    for i,s in enumerate(columns):
        pen.text((i*(w+dx)+8,4),str(s),font=f,fill="#ecf3f9")
    for j,(row,title) in enumerate(zip(rows,headers)):
        y=30+(h+34)*j
        pen.text((8,y+4),str(title),font=f,fill="#84d6d2")
        for i,picture in enumerate(row):
            dest.paste(picture,(i*(w+dx),y+30))
    return dest


def output(image,out):
    path=Path(out).resolve()
    require(path.suffix.lower()==".png","请指定 PNG 路径")
    with path.open("xb") as f:
        image.save(f,format="PNG")
    return str(path)
