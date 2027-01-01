"""Material stations shared by two flounces, gathered waist shaping, and circular hardware."""
import numpy as np
from .validation import fields, require, positive, vec
from .surface_grid import count, strip_faces


PAIR_SHARED = "edge line interval layer count phase_deg".split()
PAIR_OPTIONS = "width_mm height_mm turn_deg curl_deg lift_mm gap_mm gather_mm gather_ratio scallop_mm rows opacity fold_shade color locked style"


def expand_pair(row):
    """Independent parts on the same path. The two roots keep a common station grid."""
    fields(row, "kind id parent samples upper lower bind " + " ".join(PAIR_SHARED))
    name = row["id"]
    require(isinstance(name,str) and name, "双层褶边需要名称")
    waves = count(row.get("count", 24), 2, 1024)
    common = {k:row[k] for k in PAIR_SHARED + ["bind"] if k in row}
    common.update(kind="sewing", detail="ruffle", parent=row["parent"], count=waves,
                  samples=row.get("samples", waves*24))
    lower = dict(rows=18, height_mm=.30, turn_deg=7, curl_deg=23, gap_mm=.04,
                 gather_ratio=2, color="#e3d8f6")
    upper = dict(rows=16, height_mm=.26, turn_deg=24, curl_deg=25,
                 gather_ratio=3, color="#cbb8e6")
    for tier, data in (("lower",lower),("upper",upper)):
        patch=row[tier]
        fields(patch,PAIR_OPTIONS)
        data.update(patch)
        width=positive(data["width_mm"],"width_mm")
        data.setdefault("lift_mm",.19*width)
        data.setdefault("gather_mm",.029*width if tier=="upper" else .014*width)
    upper.setdefault("gap_mm",lower["gap_mm"]+lower["height_mm"]+.12)
    for tier, data in (("upper",upper),("lower",lower)):
        yield dict(common, **data, id=name+"."+tier, _pair=name)


def pair_members(scene, name):
    return [scene[name+"."+side] for side in ("upper","lower")]


def validate_pair(scene, name):
    above, below = pair_members(scene,name)
    a,b = above.origin,below.origin
    require(all(a.get(k)==b.get(k) for k in PAIR_SHARED+["parent","samples","_pair"]),
            "双层褶边的主褶和沿缝方向必须同步", "conflict", group=name)
    require(a["width_mm"]<b["width_mm"],"上层须比下层短")
    require(a["lift_mm"]>=0 and b["lift_mm"]>=0,"双层褶深不能反相")
    require(a["gap_mm"]>=b["gap_mm"]+b["height_mm"]-1.e-9 and b["gap_mm"]>=0,
            "上层根部与下层相交，请调整 gap_mm")
    def stations(part):
        s=part.origin
        return np.array(s["_on"][:len(part.v)//(2*(s["rows"]+1))])
    require(np.array_equal(stations(above),stations(below)), "两层缝线取点不一致", "conflict",group=name)


def paired_edits(scene,edit):
    """Changing a phase, support path or frequency moves both siblings atomically."""
    name=scene[edit["part"]].origin["_pair"]
    other, = [p for p in pair_members(scene,name) if p.name!=edit["part"]]
    sync={k:v for k,v in edit["set"].items() if k in PAIR_SHARED}
    if sync:
        yield dict(edit,part=other.name,set=sync)


def mirror_trim(db, q):
    """Reflect only the selected fabric across a local seam plane, then flare the copy."""
    from copy import deepcopy
    from .character_regions import group
    from .geometry import Part

    base, name, source = q["base"], q["id"], q["source"]
    scene, design = db.scene(base), db.design(base)
    require(name not in scene and name not in design.get("roles", {}), "新褶边必须有独立名称")
    selected = group(scene, design, source)
    require(len(selected) == 1, "请将小褶边定位到单个部件或其面区", "mapping")
    parent, faces = next(iter(selected.items()))
    p = scene[parent]
    require(not any((part.origin or {}).get("_runtime") for part in scene.values()),
            "保留播放版拓扑的工程不能新增网格，请在可编辑母版操作", "mapping")
    require(p.guide is None and p.morphs is None and
            not any(t["part"] == parent for t in design.get("targets", {}).values()),
            "请选择无形态键、无发束导向线的独立衣料", "mapping")
    center, axis = vec(q["center_mm"]), vec(q["axis"])
    axis = axis / positive(float(np.linalg.norm(axis)), "axis 长度")
    angle = q.get("flare_deg", 0)
    require(type(angle) in (int, float) and 0 <= angle < 90, "外翻角度需在 0 至 90 度之间，不含 90 度")
    sine, cosine = np.sin(np.radians(angle)), np.cos(np.radians(angle))
    # Reflection reverses winding. Reverse the corner attributes in the same order.
    indices, ids = np.unique(p.f[faces, ::-1], return_inverse=True)
    v = p.v[indices]
    height = ((center - v) @ axis)[:, None]
    require(height.min() >= -1e-6 and height.max() > 1e-6,
            "原褶应位于复制方向的反侧，请复核选面、缝面中心和轴向", "mapping")
    radial = v - center + height * axis
    radius = np.linalg.norm(radial, axis=1, keepdims=True)
    require(not angle or radius.min() > 1e-6, "选区经过中心轴，无法确定外翻方向")
    radial = radial / np.maximum(radius, 1e-6)
    # A band has width. Reflect first, then flare about the near edge of the reflected fabric.
    reach = height - height.min()
    points = v + 2 * height * axis + reach * ((cosine - 1) * axis + sine * radial)
    normals = p.normals[indices]
    if angle:
        nr = (normals * radial).sum(1, keepdims=True)
        nz = (normals @ axis)[:, None]
        tangent = normals - nr * radial - nz * axis
        normals = (nr * radial + tangent / (1 + reach * sine / radius)
                   - (nz + sine * nr) / cosine * axis)
    else:
        normals = normals - 2 * (normals @ axis)[:, None] * axis
    normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    origin = dict(kind="mirror_trim", source=source, parent=parent, revision=base,
                  center_mm=center.tolist(), axis=axis.tolist(), flare_deg=angle)
    for key in ("opacity", "fold_shade", "single_sided", "alpha", "_metal", "_rough", "_color_only"):
        if key in (p.origin or {}):
            origin[key] = p.origin[key]
    mirrored = Part(name, points, ids.reshape(-1, 3), color=p.color, origin=origin,
                    source_ids=indices, shading=normals, style=deepcopy(p.style), texture=p.texture,
                    art=None if p.art is None else p.art[indices],
                    skin=None if p.skin is None else p.skin[indices],
                    corners=None if p.corners is None else p.corners[faces, ::-1].copy())
    new = deepcopy(design)
    new.setdefault("roles", {})[name] = dict(parts=[name], region="ruffle", source=origin)
    if parent in design.get("materials", {}):
        new["materials"][name] = deepcopy(design["materials"][parent])
        for key, stamp in design.get("_files", {}).items():
            if key.startswith(f"materials/{parent}/"):
                new["_files"][f"materials/{name}/" + key.rsplit("/", 1)[1]] = stamp
    info = dict(op="mirror_trim", label=q.get("label", ""), reads=[parent], design=new, trim=origin)
    with db.limit_changes(dict(protect=list(scene))):
        saved = db.save(base, {**scene, name: mirrored}, info)
    return dict(**saved, source_part=parent, source=source, triangles=len(faces),
                flare_deg=angle, max_flare_mm=float(reach.max() * sine))


def waist(spec, nu, nv, closed):
    """Offset from the fitted cloth; heading and lower join have zero slope."""
    fields(spec,"width band peak fullness_mm pinch_mm count phase_deg")
    width, peak, fullness, pinch, phase = vec([spec.get("width",.45),spec.get("peak",.32),
        spec["fullness_mm"],spec["pinch_mm"],spec.get("phase_deg",0)],5)
    n = count(spec["count"],2,256)
    band=vec([spec.get("band",0)],1)[0]
    start=np.ceil(band*nv)+1
    end=np.floor(width*nv)-1
    require(0<=band<width<=1 and .15<=peak<=.75 and 0<=pinch<=fullness and
            end-start>=6 and nu>=8*n,"腰头需要足够采样、正的收褶区宽和不超过蓬量的褶深")
    u=np.linspace(0,1,nu+int(not closed),endpoint=not closed)[None,:]
    # Reserve a neighbour at either join. The offset shell uses finite
    # differences, so zero displacement alone does not pin its two faces.
    t=np.clip((np.arange(nv,-1,-1)[:,None]-start)/(end-start),0,1)
    def envelope(at):
        x=np.where(t<at,t/at,(1-t)/(1-at))
        return x*x*(3-2*x)
    # Fine valleys subside sooner than the broad fullness; no radial step at either end.
    angle=2*np.pi*n*u+np.deg2rad(phase)
    valley=(.5+.5*np.cos(angle))**3
    taper=1 if closed else np.sin(np.pi*np.minimum(1,np.minimum(u,1-u)*n)*.5)**2
    return (envelope(peak)*(fullness-pinch*(1-t)**2*valley)*taper)[...,None]


def rounded_returns(anchors,spec,steps):
    """Relax across each turn only. The two outer rails of an open panel never move."""
    from scipy.ndimage import gaussian_filter1d
    closed=spec.get("closed",False)
    mirror=spec.get("mirror",False)
    width=len(anchors)
    positions=np.arange(width)
    out=anchors.copy()
    weight=np.zeros(width)
    for turn in spec["returns"]:
        fields(turn,"rail span smooth tuck_mm")
        rail=count(turn["rail"],0 if closed else 1,len(spec["rails"])-1-int(not (closed or mirror)))
        span=positive(turn.get("span",.82),"span")*steps
        strength=vec([turn.get("smooth",1.)],1)[0]
        shift=vec(turn.get("tuck_mm",[0,0]),2)
        require(0<=strength<=1 and 3<=span<width/2,"回折需足够采样，smooth 在 0 到 1 之间")
        # All six coordinates are the waist and hem endpoints of a straight
        # generator. Keep its heights fixed even on a descending high-low train.
        delta=gaussian_filter1d(anchors,span*.34,axis=0,mode="wrap" if closed else "nearest")-anchors
        delta[:,[2,5]]=0
        primary=rail*steps
        opposite=(width-int(not closed)-primary)%width
        for i in sorted({primary,opposite} if mirror else {primary}):
            dist=abs(positions-i)
            if closed:
                dist=np.minimum(dist,width-dist)
            else:
                require(span<=min(i,width-1-i),"回折范围触及开放裁边，减小 span")
            taper=(.5+.5*np.cos(np.pi*np.minimum(dist/span,1)))**2
            weight+=taper
            dx,dy=shift
            if mirror and primary==opposite:
                require(dx==0,"镜像中线不能横移")
            if i!=primary:
                dx=-dx
            out+=taper[:,None]*(strength*delta+[dx,dy,0,dx,dy,0])
    require(weight.max()<=1+1e-8,"同一回折处不能叠加过大的位移")
    return out


def plane(spec):
    normal=vec(spec.get("normal",[0,-1,0]))
    up=vec(spec.get("up",[0,0,1]))
    require(np.linalg.norm(normal)>1e-8,"环面法线不能为零")
    normal = normal / np.linalg.norm(normal)
    right = np.cross(up,normal)
    require(np.linalg.norm(right)>1e-8,"环面上方向不能平行法线")
    right /= np.linalg.norm(right)
    return np.stack([right,np.cross(normal,right),normal])


def hoop(spec):
    fields(spec,"kind id center_mm radius_mm wire_mm normal up samples color locked bind _rig")
    center=vec(spec["center_mm"])
    radius=positive(spec["radius_mm"],"radius_mm")
    wire=positive(spec["wire_mm"],"wire_mm")/2
    require(radius>wire, "环丝直径必须小于中心线直径")
    n,m=spec.get("samples",[128,24])
    count(n,16,1024)
    count(m,8,128)
    require(n%4==m%4==0,"环向与截面采样需为四的倍数，保留四向测点")
    right,up,front=plane(spec)
    a=(2*np.pi/n)*np.arange(n)[:,None]
    t=(2*np.pi/m)*np.arange(m)[None,:,None]
    radial=(np.cos(a)*right+np.sin(a)*up)[:,None,:]
    vertices=center+(radius+wire*np.cos(t))*radial+wire*np.sin(t)*front
    # Columns follow the circumference, rows the section. Weld both closed seams.
    grid=np.arange(n*m).reshape(n,m).T
    faces=strip_faces(np.vstack([grid,grid[:1]]),True)
    return vertices.reshape(-1,3),faces
