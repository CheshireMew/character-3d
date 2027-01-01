"""One lock at a time. Both picked surfaces remain tied to an immutable revision."""
import base64
import gzip
import json
import zlib
from dataclasses import replace
from pathlib import Path

import numpy as np

from ..editing import check_update
from ..geometry import basis
from ..serialization import b64, encode
from ..validation import fields, positive, require, vec
from .collections import collection, rebuild, styled, verify
from .geometry import arc, as_lock

ROOT = Path(__file__).parent
OPS = {
    "hair_workbench": "rev focus neighbor family only head accessories references camera title out three feedback",
    "hair_feedback": "feedback propose limit_mm against",
    "hair_contact": "rev parts z_mm",
}
INTENTS = {
    "inspect": "记录位置，暂不指定改法",
    "follow": "顺着邻束走，到标记处逐渐分叉",
    "cover": "本束压在邻束前面",
    "join": "接顺两侧发面，保留厚度",
    "separate": "保留两层之间的空隙",
    "smooth": "顺平这一段弧线",
    "protect": "保留这里不动",
}
FORMAT = "form3d.lock/1"


def unpack(part, key, dtype):
    text = (part.origin or {}).get("_"+key)
    if text:
        return np.frombuffer(zlib.decompress(base64.b64decode(text)), dtype=dtype)


def wire(part):
    if (part.origin or {}).get("kind") == "hairdeck":
        r = np.arange(len(part.v)).reshape(-1, 4)
        return "HairDeck 原生截面", np.vstack((np.c_[r.ravel(), np.roll(r, -1, axis=1).ravel()],
                                               np.c_[r[:-1].ravel(), r[1:].ravel()]))
    edges = unpack(part, "wire", "<u4")
    if edges is not None:
        require(len(edges)%2 == 0 and (edges < len(part.v)).all(), "快照原边编号无效")
        kind = (part.origin or {}).get("kind")
        return ("原始多边形" if kind in ("hair_web","lock_bank","hair_wall","hair_sweep","hair_ribbon") else "Blender 求值网格"), edges.reshape(-1, 2)
    if (part.origin or {}).get("kind")=="locks":
        r=np.arange(len(part.v)).reshape(2,-1,9)
        spans=((r[:,:,:-1],r[:,:,1:]),(r[:,:-1],r[:,1:]),
               (r[0,:,[0,-1]],r[1,:,[0,-1]]),(r[0,[0,-1],1:-1],r[1,[0,-1],1:-1]))
        return "内外两层布线",np.vstack([np.c_[a.ravel(),b.ravel()] for a,b in spans])
    if part.guide is None:
        return "三角网格", None
    sides = part.origin["sides"]
    r = np.arange(len(part.v)-2).reshape(-1, sides)
    edge = np.vstack((np.c_[r.ravel(), np.roll(r,-1,axis=1).ravel()],
                      np.c_[r[:-1].ravel(),r[1:].ravel()]))
    if len(r) < len(part.guide):
        edge = np.vstack((edge,np.c_[r[-1],np.full(sides,len(part.v)-1)]))
    return "发束环线", edge


def flow(part):
    if (part.origin or {}).get("kind") == "hairdeck":
        return arc(part.v.reshape(-1, 4, 3)[:, [0, 2]].mean(axis=1)).repeat(4)
    if part.guide is not None:
        t = arc(part.guide[:, :3])
        return t[stations(part)]
    t = unpack(part, "flow", "<f4")
    if t is not None:
        require(len(t)==len(part.v) and ((t>=0)&(t<=1)).all(), "快照发流数据无效")
        return t.astype(float)


def stations(part):
    ids = np.arange(len(part.v)) // part.origin["sides"]
    ids[-2:] = [0, len(part.guide)-1]
    return ids


def frame(part):
    # Constant material axes during a stroke. Native locks retain their editable
    # guide and profile. The HTML and the solver use identical displacements.
    lock = as_lock(part)
    w,n = lock.frames()
    center,dims = lock.sections(w,n)
    return lock,w,n,center,dims


def arrays(part, editable, *, normals=False):
    result = {}
    def add(name, a, typ="<f4"):
        result[name] = b64(np.ascontiguousarray(a, dtype=typ).tobytes())
    add("xyz", part.v)
    add("index", part.f, "<u4")
    if normals:
        add("shading", part.normals)
        if part.art is not None and np.any(part.art[:, 2:5] != 1.):
            add("rgb", part.art[:, 2:5])
    origin = part.origin or {}
    if origin.get("kind") == "hair_ribbon":
        result["owner"] = origin["owner"]
    if part.texture is not None and origin.get("_baked"):
        add("uv", part.art[:, :2])
        result["png"] = b64(part.texture)
        result["cutoff"] = 0.5 if origin.get("alpha") == "MASK" else 0.0
    kind,edges = wire(part)
    result["wire"] = kind
    if edges is not None:
        add("edges",edges,"<u4")
    t = flow(part)
    if t is not None:
        add("flow", t)
    if part.guide is not None and editable:
        lock,w,n,center,dims = frame(part)
        i = stations(part)
        add("width", w[i])
        add("normal", n[i])
        add("center", center[i])
    return result


def pick(part, data):
    fields(data,"part triangle vertices barycentric point_mm")
    i = data["triangle"]
    require(type(i) is int and 0<=i<len(part.f) and part.f[i].tolist()==data["vertices"],
            "标记的三角面已改变，请回到标记使用的版本", "mapping")
    w = vec(data["barycentric"])
    require(w.min()>=-1e-6 and w.max()<=1+1e-6 and abs(w.sum()-1)<1e-6, "面内坐标越界")
    verts = part.f[i]
    point = w @ part.v[verts]
    require(np.linalg.norm(point-vec(data["point_mm"])) < .002,
            "标记已不在原位置，未套用", "mapping", part=part.name)
    a = dict(data,point_mm=point.tolist(),object=(part.origin or {}).get("object",part.name))
    if part.source_ids is not None:
        a["source_vertices"] = part.source_ids[verts].tolist()
    t = flow(part)
    if t is not None:
        a["at"] = float(w @ t[verts])
    return a


def project_key(db):
    # Scope revision numbers to the actual project. Never export user directories.
    if db.path == ":memory:":
        return "memory"
    p = Path(db.path).resolve()
    return p.name + ":" + str(p.stat().st_ino)


def check_view(view):
    fields(view,"yaw_deg elevation_deg center_mm height_mm")
    basis(dict(yaw_deg=view["yaw_deg"],elevation_deg=view["elevation_deg"]))
    positive(view["height_mm"],"height_mm")
    vec(view["center_mm"])


def check(db, data):
    fields(data, "format project base a b family intent note camera trial display exposed")
    require(type(data["base"]) is int,"需要原始版本号")
    require(data["format"]==FORMAT and data["project"]==project_key(db),
            "请用导出检查页的工程读取意见", "mapping")
    scene = db.scene(data["base"])
    a = pick(scene[data["a"]["part"]],data["a"])
    b = data.get("b")
    if b is not None:
        b = pick(scene[b["part"]],b)
        require(a["part"] != b["part"], "两边需要不同部件")
    group = data.get("family", [])
    require(isinstance(group,list) and all(isinstance(k,str) and k in scene for k in group)
            and a["part"] in group and len(set(group))==len(group), "同束分支不存在或重复")
    require(data["intent"] in INTENTS and isinstance(data.get("note",""),str),"需要修改关系和文字说明")
    if data["intent"] in ("follow","cover","join","separate"):
        require(b is not None,"请在相邻发束上指定另一侧")
    check_view(data["camera"])
    view = data.get("display")
    if view is not None:
        fields(view,"scope tab wire leak clip plain level_mm")
        require(view["scope"] in ("all","pair","single") and view["tab"] in ("note","edit","slice")
                and all(type(view[k]) is bool for k in ("wire","leak","clip","plain")),"检查状态无效")
        vec([view["level_mm"]],1)
    exposed = data.get("exposed")
    if exposed is not None:
        fields(exposed,"pick camera")
        check_view(exposed["camera"])
        pin = exposed["pick"]
        exposed = dict(pick=pick(scene[pin["part"]],pin), camera=exposed["camera"])
    return a,b,exposed


def stroke(part, a, trial):
    fields(trial,"radius delta_mm preserve_front width_pct depth_pct")
    r = positive(trial["radius"],"radius")
    delta = vec(trial["delta_mm"])
    w,d = vec([trial.get("width_pct",0),trial.get("depth_pct",0)],2)/100
    require(.02<=r<=.85 and max(abs(w),abs(d))<=.5 and np.max(abs(delta))<=15,"范围、位移或截面变化超限")
    keep = trial.get("preserve_front",False)
    require(type(keep) is bool, "preserve_front 需要布尔值")
    require(not keep or (part.guide is None and delta[0]==delta[2]==w==d==0),
            "保正面时只能沿前后方向平移","constraint")
    require("at" in a and not part.locked, "此部件仅支持标记，试调需要发流属性或原生发束")
    # C2 blend at both ends. A separate root fade pins the root even if the
    # support is wide enough to reach it. At the terminal end do not pin tips.
    def weight(t):
        def smooth(x):
            x = np.clip(x,0,1)
            return x**3*(10+x*(-15+x*6))
        return smooth(1-abs(t-a["at"])/r) * smooth(t/.08)
    if part.guide is None:
        require(w==d==0,"快照请沿发流平移，截面缩放需要原生配方")
        v = part.v + weight(flow(part))[:,None]*delta
        return replace(part,v=v,shading=None)
    lock,wide,normal,_,dims = frame(part)
    k = weight(arc(lock.points))
    layer = np.zeros((len(k),5)) if lock.fit_layer is None else lock.fit_layer.copy()
    layer[:,0] += k*(wide@delta)
    layer[:,1] += k*(normal@delta)
    layer[:,2:] += dims*k[:,None]*[w,w,d]
    contour = None if lock.contour is None else lock.contour*(1+d*k[:,None])
    return rebuild(part, replace(lock,fit_layer=layer,contour=contour))


def payload(value):
    return json.loads(Path(value).read_text("utf-8-sig")) if isinstance(value,str) else value


def feedback(db,q):
    data = payload(q["feedback"])
    a,b,exposed = check(db,data)
    base = data["base"]
    proposal = q.get("propose",False)
    require(type(proposal) is bool,"propose 需要布尔值")
    trial = data.get("trial")
    result = dict(revision=base, current=db.head, stale=base!=db.head,
                  a=a,b=b, family=data.get("family",[]), relation=INTENTS[data["intent"]],
                  note=data.get("note",""),camera=data["camera"],display=data.get("display"),
                  exposed=exposed,proposed=False)
    if "against" in q:
        prior = payload(q["against"])
        require(prior["base"]==base,"只能比较同一版本的露肤点","mapping")
        _,_,other = check(db,prior)
        require(exposed and other,"两份意见都要先点击红色记录头部位置")
        first,second = exposed["pick"],other["pick"]
        result["comparison"] = dict(
            distance_mm=float(np.linalg.norm(vec(first["point_mm"])-vec(second["point_mm"]))),
            same_face=(first["part"],first["triangle"])==(second["part"],second["triangle"]),
            other_point_mm=second["point_mm"],other_camera=other["camera"])
    if b and (data.get("display") or {}).get("tab")=="slice":
        from .contact_slice import measure
        scene = db.scene(base)
        z = data["display"]["level_mm"]
        result["section"] = {"before": measure(scene[a["part"]],scene[b["part"]],z)}
    if trial is None:
        require(not proposal,"这是一份定位意见，没有试调位移")
        return result
    require(data["intent"]!="protect","保留不动的标记不能附带试调")
    scene = db.scene(base)
    part = scene[a["part"]]
    moved = stroke(part,a,trial)
    limit = positive(q.get("limit_mm",20),"limit_mm")
    result["change"] = check_update(part,moved,limit)
    if "section" in result:
        result["section"]["after"] = measure(moved,scene[b["part"]],z)
    result["trial"] = trial
    result["target_mm"] = (vec(a["barycentric"]) @ moved.v[moved.f[a["triangle"]]]).tolist()
    if not proposal:
        return result
    db.expect(base)
    require(result["change"]["moved"]>0,"选区没有发生位移，未创建提案","unchanged")
    new = {**scene,part.name:moved}
    reads = set(result["family"])
    # A trial displacement is parameterized by flow, so the same field
    # applies on all open strips even when they have different sampling.
    origin = part.origin or {}
    core = scene[origin["owner"]] if origin.get("kind") == "hair_ribbon" else part
    if (core.origin or {}).get("layers") and core.origin.get("kind") == "hair_wall":
        for key in [core.name, *core.origin["layers"]]:
            if key != part.name:
                new[key] = stroke(scene[key], a, trial)
                check_update(scene[key], new[key], limit)
            reads.add(key)
    if b:
        reads.add(b["part"])
    if exposed:
        reads.add(exposed["pick"]["part"])
    if part.guide is not None:
        parts,spec = collection(new,part.origin["collection"])
        result["constraints"] = verify(styled(parts, db.scene(0), spec))
        reads.update(parts)
    info = dict(op="hair_feedback", feedback=data, reads=sorted(reads))
    result.update(db.save(base,new,info),proposed=True)
    return result


def reference(spec):
    fields(spec,"image outline")
    src = Path(spec["image"])
    mime = {".png":"png",".jpg":"jpeg",".jpeg":"jpeg",".webp":"webp"}.get(src.suffix.lower())
    require(mime,"线稿使用 PNG、JPG 或 WebP")
    path = spec.get("outline","")
    require(isinstance(path,str),"outline 需要原图像素坐标的 SVG 路径")
    return dict(src="data:image/"+mime+";base64,"+b64(src.read_bytes()),outline=path)


def names(seq, keys):
    require(isinstance(seq,list) and all(isinstance(n,str) and n in keys for n in seq)
            and len(seq)==len(set(seq)),"部件列表包含重复或不存在的编号")
    return seq


def workbench(db,q):
    rev = q.get("rev",db.head)
    scene = db.scene(rev)
    keys = names(q.get("only",list(scene)),scene)
    face = names(q.get("head",[]),keys)
    extras = names(q.get("accessories",[]),keys)
    require(not set(face)&set(extras), "头部和配饰不能重复")
    locks = [k for k in keys if k not in face+extras]
    focus = q["focus"]
    family = names(q.get("family",[focus]), locks)
    require(focus in family and q.get("neighbor",focus) in locks, "未找到目标发束或邻束")
    require(q.get("neighbor")!=focus, "两侧发束不能相同")
    refs = q.get("references",{})
    fields(refs,"front side back")
    cam = q.get("camera",{})
    fields(cam,"center_mm height_mm yaw_deg elevation_deg")
    bounds = np.array([scene[k].bounds for k in locks])
    lo,hi = bounds[:,0].min(0),bounds[:,1].max(0)
    camera = dict(center_mm=vec(cam.get("center_mm",(lo+hi)/2)).tolist(),
                  height_mm=positive(cam.get("height_mm",float((hi-lo).max()*1.15)),"height_mm"),
                  yaw_deg=cam.get("yaw_deg",30),elevation_deg=cam.get("elevation_deg",6))
    basis({k:camera[k] for k in ("yaw_deg","elevation_deg")})
    mark = None
    if "feedback" in q:
        mark = payload(q["feedback"])
        a,b,spot = check(db,mark)
        require(not spot or spot["pick"]["part"] in face, "露肤点不在本次展示的头部上")
        require(rev==mark["base"] and a["part"] in locks and (not b or b["part"] in locks)
                and set(mark.get("family",[]))<=set(locks),"意见与展示范围或版本不匹配")
        if mark.get("trial") is not None:
            require(mark["intent"]!="protect","保留不动的标记不能附带试调")
            target = scene[a["part"]]
            require(target.guide is None or not collection(scene,target.origin["collection"])[1].get("binding"),
                    "绑定发丝请通过原配方调整")
            stroke(target,a,mark["trial"])
    meta = dict(base=rev,format=FORMAT,project=project_key(db),title=q.get("title","发束检查"),
                family=family,focus=focus,neighbor=q.get("neighbor"),camera=camera,mark=mark,
                intents=INTENTS,refs={k:reference(v) for k,v in refs.items()})
    items = []
    for k in keys:
        p = scene[k]
        role = "head" if k in face else "extra" if k in extras else "lock"
        editable = role=="lock" and not p.locked and flow(p) is not None
        if p.guide is not None and collection(scene,p.origin["collection"])[1].get("binding"):
            editable=False
        items.append(dict(name=k,role=role,color=p.color,editable=editable,
                          **arrays(p,editable)))
    out = page("workbench",items,meta,q)
    return dict(path=str(out.resolve()),rev=rev,focus=focus,locks=len(locks),
                adjustable=sum(m["editable"] for m in items),family=family)


def page_html(template,items,meta,q):
    config = ROOT.parents[1]/"local.json"
    local = json.loads(config.read_text("utf-8-sig")) if config.exists() else {}
    three = Path(q.get("three") or local.get("three") or "node_modules/three/build/three.cjs")
    require(three.is_file() and three.suffix==".cjs","请在 three 中指定 Three.js 的 three.cjs")
    source = three.read_text("utf8")
    license_file = three.parent.parent/"LICENSE"
    if license_file.is_file():
        source = "/*"+license_file.read_text("utf8")+"*/\n"+source
    html = (ROOT/(template+".html")).read_text("utf8")
    gzip64 = b64(gzip.compress(encode(items).encode(), compresslevel=3))
    html = (html.replace("/*THREE*/",source.replace("</script","<\\/script"))
            .replace("/*APP*/",(ROOT/(template+".js")).read_text("utf8"))
            .replace("__MESH__",gzip64)
            .replace("__META__",encode(meta).replace("<","\\u003c")))
    return html


def page(template,items,meta,q):
    html = page_html(template,items,meta,q)
    out = Path(q["out"])
    require(out.suffix.lower()==".html","检查页请使用 .html")
    with out.open("x",encoding="utf8") as f:
        f.write(html)
    return out


def run(db,q):
    if q["op"]=="hair_workbench":
        return workbench(db,q)
    if q["op"]=="hair_feedback":
        return feedback(db,q)
    from .contact_slice import contact
    return contact(db,q)
