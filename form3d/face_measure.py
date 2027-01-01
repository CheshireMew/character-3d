"""Screen-space portrait metrology. Keep the calibration separate from observations."""
from dataclasses import dataclass
import json
import math
from pathlib import Path

import numpy as np

from .validation import fields, positive, require, vec

SIDES = ("left", "right")  # screen sides, never anatomical sides
POINTS = ("inner", "outer", "upper", "lower", "pupil")
EYE = "inner outer upper lower pupil pupil_size iris"
GUIDE_FIELDS = ["内眼角","外眼角","上睫下缘","下睑内缘","瞳心","旋正后黑瞳宽高","虹膜鼻侧","虹膜耳侧"]


def guide_source(ref, need_image):
    """Read landmarks attached to the active *source*, not a rescaled PDF crop."""
    fields(ref, "index id image label kind")
    source = Path(ref["index"])
    data = json.loads(source.read_text(encoding="utf-8-sig"))
    pages = data["pages"]
    matches = [(p, f) for p in pages for f in p["figures"] if f["id"] == ref["id"]]
    require(len(matches) == 1 and matches[0][1].get("status") == "生效", "图号缺失、重复或未生效", "mapping")
    page, fig = matches[0]
    role = fig.get("role","")
    require(not (("重绘" in role and ref["kind"]!="redraw") or
                 ("原图" in role and ref["kind"]!="original")), "图源类型与手册记录不符", "mapping")
    asset = Path(fig.get("asset") or fig["file"])
    key = asset.stem
    tables = [p["landmarks"] for p in pages if p.get("landmarks",{}).get("calibration") == page["id"]
              and key in p["landmarks"].get("samples",{})]
    require(tables and all(t == tables[0] for t in tables) and tables[0]["fields"] == GUIDE_FIELDS,
            "图号未带完整的正面校正与测点，或多个图位读数冲突", "mapping")
    rows = tables[0]["samples"][key]
    require(len(rows) == 2 and all(len(row)==8 for row in rows), "手册双眼取点不完整")
    marks = {side:dict(zip(POINTS, row[:5]),pupil_size=row[5],iris=row[6:])
             for side,row in zip(SIDES,rows)}
    out = dict(label=ref.get("label",fig["role"]), kind=ref["kind"], size=fig["native_size"],
               anchors=page["calibration"][key]["points"], eyes=marks,
               guide=dict(id=fig["id"],page=page["page"],edition=data["edition"],scope=fig["scope"]))
    if need_image or "image" in ref:
        require("image" in ref or asset.is_absolute(), "便携索引只含图源标识，出图需另给原文件 image")
        out["image"] = str(ref.get("image",asset))
    return out


def pair(value):
    require(isinstance(value,(list,tuple)) and len(value)==2, "需要两个 [x,y] 端点")
    return np.stack([vec(p,2) for p in value])


def validate_marks(src):
    eyes = src.get("eyes",{})
    fields(eyes, "left right")
    coords = []
    for row in eyes.values():
        fields(row,EYE)
        coords.extend(vec(row[k],2) for k in POINTS if k in row)
        for a,b in (("inner","outer"),("upper","lower")):
            require((a in row)==(b in row), f"{a}、{b} 必须成对给出")
        if "iris" in row:
            coords.extend(pair(row["iris"]))
        if "pupil_size" in row:
            require("pupil" in row and (vec(row["pupil_size"],2)>0).all(),"黑瞳需有中心与正的宽高")
    if all("pupil" in eyes.get(k,{}) for k in SIDES):
        require(float(eyes["left"]["pupil"][0]) < float(eyes["right"]["pupil"][0]), "左右按画面方向填写")
    if "anchors" in src:
        coords.extend(pair(src["anchors"]))
    for span in src.get("widths",{}).values():
        coords.extend(pair(span))
    coords.extend(vec(p,2) for p in src.get("points",{}).values())
    if "size" in src:
        size = vec(src["size"],2)
        require((size>0).all() and all(((pt>=0)&(pt<size)).all() for pt in coords), "取点超出原图范围")


@dataclass
class Frame:
    origin: np.ndarray
    matrix: np.ndarray
    scale: float
    roll: float
    anchors: np.ndarray

    @classmethod
    def fit(cls, src, span, anchor):
        pts = src.get("anchors")
        if pts is None:
            require(anchor=="pupils" and all("pupil" in src.get("eyes",{}).get(s,{}) for s in SIDES),
                    "请提供同一对固定标志 anchors，或完整的双瞳中心。遮挡处不要猜测")
            pts = [src["eyes"][s]["pupil"] for s in SIDES]
        a,b = pair(pts)
        x,y = b-a
        require(x>0, "定标点从画面左到右排列，不能重合或镜像")
        if anchor=="fixed" and all("pupil" in src.get("eyes",{}).get(s,{}) for s in SIDES):
            pupils = np.array([src["eyes"][s]["pupil"] for s in SIDES],float)
            require(not np.allclose(pts,pupils,atol=.01), "比较瞳距时不能用双瞳本身定标")
        length = math.hypot(x,y)
        scale = positive(span,"span")/length
        return cls((a+b)/2, np.array([[x,y],[-y,x]])*(scale/length),scale,
                   math.degrees(math.atan2(-y,x)), np.stack([a,b]))

    def xy(self, p):
        return self.matrix @ (np.asarray(p)-self.origin)

    def info(self):
        return dict(anchors=self.anchors.tolist(), clockwise_deg=self.roll, scale=self.scale,
                    midpoint=self.origin.tolist())


def measure_eye(row, side, frame):
    points = {k:frame.xy(row[k]) for k in POINTS if k in row}
    sign = 1 if side=="left" else -1
    data = {}
    if "pupil" in points:
        x,y = points["pupil"]
        data.update(pupil_x=x,pupil_y=y)
    if "inner" in points:
        a,b = points["inner"],points["outer"]
        width = (a[0]-b[0])*sign
        require(width>0,"内眼角在鼻侧，外眼角在耳侧，请检查画面左右与取点")
        data.update(width=width, tilt_deg=math.degrees(math.atan2(a[1]-b[1],width)),
                    one_px_deg=math.degrees(math.atan2(frame.scale,width)))
        if "pupil" in points:
            require(min(a[0],b[0])<x<max(a[0],b[0]),"瞳心横坐标在两眼角之外")
            data["from_inner_pct"] = (a[0]-x)*sign/width*100
    if "upper" in points:
        t,d = points["upper"],points["lower"]
        require(d[1]>t[1], "开口高度需从上睫下缘量到下睑内缘")
        data["height"] = d[1]-t[1]
        if "pupil" in points:
            require(t[1]<y<d[1],"瞳心超出上下睑，请检查取点或省略被遮挡项")
            require(max(abs(t[0]-x),abs(d[0]-x)) <= max(1.5*frame.scale,.05*data["height"]),
                    "请沿旋正后通过瞳心的同一列量上、下缘")
            data["from_top_pct"] = (y-t[1])/data["height"]*100
    if "pupil_size" in row:
        data["pupil_width"],data["pupil_height"] = vec(row["pupil_size"],2)*frame.scale
    if "iris" in row:
        l,r = [frame.xy(p) for p in row["iris"]]
        dia = abs(r[0]-l[0])
        require(dia>0, "虹膜横宽不能为零")
        data["iris_width"] = dia
        if "pupil" in points:
            require(min(l[0],r[0])<x<max(l[0],r[0]),"瞳心超出虹膜，请检查取点")
            require(max(abs(l[1]-y),abs(r[1]-y))<=max(1.5*frame.scale,.05*dia),
                    "请沿旋正后通过瞳心的同一行量虹膜")
            data["inward_pct"] = sign*(x-(l[0]+r[0])/2)*100/dia
    return {k:round(float(v),4) for k,v in data.items()}


def metrics(src, frame, anchor):
    eyes = {s:measure_eye(row,s,frame) for s,row in src.get("eyes",{}).items()}
    widths = {}
    for key,pts in src.get("widths",{}).items():
        a,b = [frame.xy(p) for p in pts]
        require(b[0]>a[0] and abs(a[1]-b[1])<=max(frame.scale*1.5,(b[0]-a[0])*.025),
                "脸宽在旋正后同高取点，按画面左到右填写", span=key)
        widths[key] = dict(width=float(b[0]-a[0]), at_y=float((a[1]+b[1])/2))
    points = {k:dict(zip(("x","y"),map(float,frame.xy(pt)))) for k,pt in src.get("points",{}).items()}
    out = dict(eyes=eyes,widths=widths,points=points)
    if anchor=="fixed" and all("pupil_x" in eyes.get(s,{}) for s in SIDES):
        a,b = [eyes[s] for s in SIDES]
        out["pupil_distance"] = math.hypot(b["pupil_x"]-a["pupil_x"],b["pupil_y"]-a["pupil_y"])
    return out


def difference(model, ref, tolerance):
    """Only subtract comparable readings. A missing or hidden point is not zero."""
    def delta(m,r):
        return {k:round(v-r[k],4) for k,v in m.items() if k in r and k!="one_px_deg"}
    out = {}
    for section in ("eyes","points"):
        out[section] = {k:delta(row,ref[section][k]) for k,row in model[section].items()
                        if k in ref[section]}
    if "pupil_distance" in model and "pupil_distance" in ref:
        out["pupil_distance"] = round(model["pupil_distance"]-ref["pupil_distance"],4)
    out["widths"] = {}
    for k,row in model["widths"].items():
        other = ref["widths"].get(k)
        if other:
            if abs(row["at_y"]-other["at_y"])<=tolerance:
                out["widths"][k] = round(row["width"]-other["width"],4)
            else:
                out.setdefault("different_heights",[]).append(k)
    return out
