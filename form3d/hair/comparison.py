"""Side-by-side inspection. Reference images never enter the geometry job."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps

from ..validation import fields, require
from ..review_layers import font


VIEWS = {"front":"正面", "three":"斜前 42°", "side":"侧面 90°", "left":"侧面 −90°",
         "back":"背面", "top":"俯视", "rear-three":"斜后 138°",
         "three-left":"斜前 −42°", "rear-three-left":"斜后 −138°"}
ORIGINS = {"original":"原画", "generated":"生成参考"}


def references(views, refs):
    require(len(views)==len(set(views)), "对照图不能重复指定同一机位")
    require(set(refs)<=set(views), "参考图的机位需与 views 一致")
    checked={}
    for view, item in refs.items():
        fields(item,"image origin")
        require(item.get("origin") in ORIGINS, "请注明参考图来源 original 或 generated")
        require(isinstance(item.get("image"),str) and item["image"], "缺少参考图路径")
        path=Path(item["image"]).resolve(strict=True)
        with Image.open(path) as source:
            source.verify()
        checked[view]=dict(image=str(path),origin=item["origin"])
    return checked


def sheet(out, output, refs, rev, mode, size):
    tile=min(620,max(200,size))
    width=tile*(3 if refs else 2)
    row=tile+36
    board=Image.new("RGB",(width,row*len(output["views"])),"#f1f0f6")
    pen=ImageDraw.Draw(board)
    face=font()
    for i,view in enumerate(output["views"]):
        cells=[("灰模",output["clay_previews"][i]),
               (f"{mode}   r{rev}",output["previews"][i])]
        if refs:
            ref=refs.get(view)
            cells.insert(0,(ORIGINS[ref["origin"]],ref["image"]) if ref else ("无对应参考",None))
        for j,(label,path) in enumerate(cells):
            x,y=tile*j,row*i
            pen.text((x+tile//2,y+18),f"{VIEWS[view]}   {label}",font=face,
                     fill="#393449",anchor="mm")
            if path:
                with Image.open(path) as src:
                    pic=ImageOps.contain(ImageOps.exif_transpose(src).convert("RGBA"),
                                         (tile,tile),Image.Resampling.LANCZOS)
                    board.paste(pic,(x+(tile-pic.width)//2,y+36+(tile-pic.height)//2),pic)
    with out.open("xb") as f:
        board.save(f,"PNG")
