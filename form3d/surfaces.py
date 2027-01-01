"""Editable cross-sections and linked cloth.
Z up. From the front, u increases toward +X. Surface rows run bottom to top.
"""
from dataclasses import replace

import numpy as np
from scipy.interpolate import CubicHermiteSpline, PchipInterpolator

from .validation import fields, positive, require, vec
from .geometry import loft
from .surface_grid import count, layout, sample, strip_faces as strip_faces, solid_sheet

COLUMNS = ("z", "half", "front", "back", "cy", "power", "cx")
RIDGE = ("z", "lift", "half")


def table(rows, shape):
    a = np.array([vec(row, shape) for row in rows])
    require(len(a) >= 2 and (np.diff(a[:, 0]) > 0).all(), "至少两层截面，按高度递增")
    return a


def profile(spec):
    fields(spec, "kind id sections ridge steps sides color locked source bind _rig")
    steps = count(spec.get("steps", 4), 1, 128)
    sides = count(spec.get("sides", 64), 8, 2048)
    require(sides % 4 == 0, "截面点数需为 4 的倍数，以保留正侧面端点")
    rows = table([list(r)+[0] if len(r) == 6 else r for r in spec["sections"]], 7)
    require((rows[:, 1:4] > 0).all() and ((rows[:, 5] >= 1) & (rows[:, 5] <= 16)).all(),
            "宽度和深度需为正，前半截面指数范围 1 至 16")
    n = (len(rows)-1)*steps+1
    require(n*sides <= 2_000_000, "截面采样过密")
    z = np.interp(np.arange(n)/steps, np.arange(len(rows)), rows[:, 0])
    w, front, back, cy, power, cx = PchipInterpolator(rows[:, 0], rows[:, 1:])(z).T[:, :, None]
    # Signed-power parameterisation keeps cardinal extrema on lattice axes.
    # Interpolate the outline along the rows, then sculpt independent ridges.
    circle = np.exp(2j*np.pi*np.arange(sides)/sides)
    dx, dy = circle.imag.copy(), -circle.real
    dx[abs(dx)<1.e-12] = 0
    dy[abs(dy)<1.e-12] = 0
    exponent = np.where(dy < 0, 2./power, 1.)
    x = np.sign(dx)*np.power(np.abs(dx),exponent)*w
    y = np.sign(dy)*np.power(np.abs(dy),exponent)*np.where(dy < 0,front,back)
    if spec.get("ridge") is not None:
        ridge = table(spec["ridge"],3)
        start, stop = ridge[0,0], ridge[-1,0]
        require(start >= z[0] and stop <= z[-1] and np.all(ridge[:,2]>0), "面部局部控制超出截面")
        use = (z>=start)&(z<=stop)
        amount, radius = PchipInterpolator(ridge[:,0],ridge[:,1:])(z[use]).T
        require(np.all(radius<=w[use,0]) and np.all(front[use,0]+amount>0),"局部轮廓越过侧缘或中心面")
        d = np.minimum(1.,abs(x[use])/radius[:,None])
        influence = (1+np.cos(np.pi*d))*.5
        y[use] -= np.where(dy<0,amount[:,None]*influence,0.)
    grid = np.empty((len(z),sides,3))
    grid[:,:,0],grid[:,:,1],grid[:,:,2] = cx+x,cy+y,z[:,None]
    return loft(grid)


def drape(spec, parent):
    """Lay a flat design on the outward surface, retaining its relief in millimetres."""
    u0, u1, v0, v1 = vec(spec["span"], 4)
    require(0 <= v0 < v1 <= 1 and 0 < u1-u0 <= 1, "请检查平面饰件范围")
    gap = vec([spec.get("gap_mm", 0.)], 1)[0]
    x, y, height = np.asarray(spec["_uvh"]).T
    u, v = u0+x*(u1-u0), v0+y*(v1-v0)
    def at(a, b):
        return sample(parent, a, np.clip(b, 0, 1), paired=True)
    closed = layout(parent.origin)[2]
    if not closed:
        require(0 <= u0 and u1 <= 1, "饰件超出底面")
        u = np.clip(u, 0, 1)
    du, dv = 1.e-4, 1.e-4
    across = at(u+du if closed else np.minimum(1,u+du), v)-at(u-du if closed else np.maximum(0,u-du), v)
    normal = np.cross(across, at(u, v+dv)-at(u, v-dv))
    length = np.linalg.norm(normal, axis=1)
    require(length.min() > 1e-12, "贴合位置法线退化")
    return at(u, v)+normal*((height+gap)/length)[:, None]


def linked_vertices(spec, parent):
    if spec["kind"] == "sewing":
        from .tailoring import sewing
        return sewing(spec, parent)[0]
    return drape(spec, parent) if spec["kind"] == "drape" else wrap(spec, parent)[0]


def wrap(spec, parent):
    """Two-sided offset sheet. Each hem, loop or trim can use this sheet as its parent."""
    from .tailoring import validate_opacity, folds, puff
    fields(spec, "kind id parent span gap_mm thick_mm closed samples color locked source folds bind _rig puff opacity fold_shade waist")
    validate_opacity(spec)
    nu, nv = spec["samples"]
    count(nu, 2, 2048)
    count(nv, 1, 1024)
    closed = spec.get("closed", False)
    require(type(closed) is bool and nu*nv <= 500000, "检查 closed 和贴片采样数")
    u0, u1, v0, v1 = vec(spec["span"], 4)
    require(0 <= v0 < v1 <= 1 and 0 < u1-u0 <= 1+1e-12, "贴片纵向超界或区间不递增")
    require(not closed or (layout(parent.origin)[2] and abs(u1-u0-1) < 1e-10 and nu >= 4),
            "闭合贴片应绕闭合底面完整一圈")
    gap = vec([spec.get("gap_mm", 0)], 1)[0]
    thick = positive(spec["thick_mm"], "thick_mm")
    u = np.linspace(u0, u1, nu+int(not closed), endpoint=not closed)
    xyz = sample(parent, u, np.linspace(v0, v1, nv+1))
    across = np.roll(xyz, -1, 1)-np.roll(xyz, 1, 1) if closed else np.gradient(xyz, axis=1)
    normal = np.cross(across, np.gradient(xyz, axis=0))
    norm = np.linalg.norm(normal, axis=2, keepdims=True)
    require(norm.min() > 1e-10, "底面切线退化")
    normal /= norm
    if spec.get("folds") or "puff" in spec or "waist" in spec:
        if "waist" in spec:
            from .trims import waist
            xyz += normal*waist(spec["waist"],nu,nv,closed)
        if spec.get("folds"):
            xyz += normal*folds(spec["folds"],nu,nv,closed)
        if "puff" in spec:
            xyz += normal*puff(spec["puff"],nu,nv,closed)
        across = np.roll(xyz,-1,1)-np.roll(xyz,1,1) if closed else np.gradient(xyz,axis=1)
        normal = np.cross(across,np.gradient(xyz,axis=0))
        length = np.linalg.norm(normal,axis=2,keepdims=True)
        require(length.min()>1e-10,"褶皱切线退化")
        normal /= length
        if "puff" in spec:
            # The next row is sampled when a trim is sewn to this boundary.
            # Use the seam's tangent for the thickness of its allowance.
            normal[[1,-2]]=normal[[0,-1]]
    return solid_sheet(xyz, normal, closed, gap, thick)


def panel(spec):
    """A gathered sheet. Paired anchors describe the real order around a fold,
    including the return behind it. V=1 is the fixed waist, V=0 the free edge.
    """
    fields(spec, "kind id rails samples closed mirror sag_mm thick_mm color locked source bind _rig cut returns")
    closed, mirror = spec.get("closed", False), spec.get("mirror", False)
    require(type(closed) is bool and type(mirror) is bool, "closed 和 mirror 需为布尔值")
    steps, nv = spec.get("samples", [6, 24])
    count(steps, 1, 128)
    count(nv, 2, 1024)
    rows, cols, _ = layout(spec)
    require(rows*cols <= 500000, "衣片采样过密")
    thick = positive(spec["thick_mm"], "thick_mm")
    if "cut" in spec:
        require("returns" not in spec,"局部回折只适用于空间褶线裁片")
        from .fitting.pattern import cut
        return cut(spec,rows,cols)
    rails = np.array([vec(r, 6) for r in spec["rails"]])
    require(len(rails) >= (3 if closed else 2), "开放片至少两条褶线，闭合片至少三条")
    sag = spec.get("sag_mm", 0.)
    require(type(sag) in (int, float) and 0 <= 4*sag < np.min(rails[:, 2]-rails[:, 5]),
            "腰点必须高于对应下摆，垂量不能使纵向折返")
    if mirror:
        require(np.all(rails[:, [0, 3]] >= 0) and (rails[-1, [0, 3]] == 0).all(),
                "镜像需要右半片，最后一条褶线位于 X=0")
        if closed:
            require((rails[0, [0, 3]] == 0).all(), "闭合镜像需要从 X=0 开始")
        other = rails[-2::-1] * [-1, 1, 1, -1, 1, 1]
        rails = np.vstack((rails, other[:-1] if closed else other))
    # Treat the waist and hem as two spatial paths. Use the shorter chord
    # for the tangent so a narrow turn does not acquire an oversized loop.
    n = len(rails)
    if closed:
        rails = np.vstack((rails[-1:], rails, rails[:2]))
    chords = np.diff(rails.reshape(-1,2,3), axis=0)
    lengths = np.linalg.norm(chords,axis=2,keepdims=True)
    require(lengths.min()>1e-7, "相邻褶线端点重合")
    rays = chords/lengths
    middle = (rays[:-1]+rays[1:])*.5
    middle /= np.maximum(.08,np.linalg.norm(middle,axis=2,keepdims=True))
    mid = middle*np.minimum(lengths[:-1],lengths[1:])*.55
    tangent = np.vstack((chords[:1],mid,chords[-1:])).reshape(-1,6)
    curve = CubicHermiteSpline(np.arange(len(rails))-int(closed), rails, tangent)
    anchors = curve(np.linspace(0, n-int(not closed), cols, endpoint=not closed))
    if "returns" in spec:
        from .trims import rounded_returns
        anchors = rounded_returns(anchors,spec,steps)
    t = np.linspace(1., 0., rows)[:, None, None]
    xyz = anchors[None, :, :3]*(1-t) + anchors[None, :, 3:]*t
    xyz[..., 2] -= (4*sag*t*(1-t))[..., 0]
    require(np.all(np.diff(xyz[..., 2], axis=0)>0), "插值后的衣片存在纵向折返")
    across = np.roll(xyz,-1,1)-np.roll(xyz,1,1) if closed else np.gradient(xyz,axis=1)
    normal = np.cross(across, np.gradient(xyz, axis=0))
    length = np.linalg.norm(normal, axis=2, keepdims=True)
    require(length.min()>1e-9, "衣片褶线重合或切线退化")
    v, f = solid_sheet(xyz, normal/length, closed, -thick/2, thick)
    a, b, c = v[f].transpose(1,0,2)
    require(np.linalg.norm(np.cross(b-a, c-a), axis=1).min()>1e-10, "衣片存在退化三角形")
    return v, f


def changed(part, delta, spec=None):
    vertices = part.v + delta
    return replace(part, v=vertices, origin=spec or part.origin)


def reshape(part, edit, scene):
    fields(edit, "op part row ridge set limit_mm")
    spec = dict(part.origin)
    values = edit["set"]
    require(isinstance(values, dict) and values, "set 需要指明新参数")
    if spec.get("kind") == "hoop":
        from .trims import hoop
        require("row" not in edit and "ridge" not in edit,"圆环没有裁片行号")
        fields(values,"center_mm normal up radius_mm wire_mm")
        spec.update(values)
        before, after = hoop(part.origin)[0], hoop(spec)[0]
    elif spec.get("kind") == "panel":
        require("ridge" not in edit, "衣片的单条褶线用 row 选择")
        if "cut" in spec and "row" in edit:
            i=count(edit["row"],0,len(spec["rails"])-1)
            fields(values,"angle_deg height_mm depth_mm")
            row=list(spec["rails"][i])
            for j,key in enumerate(("angle_deg","height_mm","depth_mm")):
                if key in values:
                    row[j]=values[key]
            spec["rails"]=list(spec["rails"])
            spec["rails"][i]=row
        elif "row" in edit:
            i = count(edit["row"], 0, len(spec["rails"])-1)
            fields(values, "waist_mm hem_mm")
            row = list(spec["rails"][i])
            if "waist_mm" in values:
                row[:3] = vec(values["waist_mm"]).tolist()
            if "hem_mm" in values:
                row[3:] = vec(values["hem_mm"]).tolist()
            spec["rails"] = list(spec["rails"])
            spec["rails"][i] = row
        else:
            fields(values, "thick_mm sag_mm returns")
            spec.update(values)
        before, after = panel(part.origin)[0], panel(spec)[0]
    elif spec.get("kind") == "profile":
        require(("row" in edit) != ("ridge" in edit), "请选择一行截面 row 或侧面轮廓 ridge")
        i, key, columns = ((edit["row"], "sections", COLUMNS) if "row" in edit
                           else (edit["ridge"], "ridge", RIDGE))
        rows = list(spec[key])
        require(type(i) is int and 0 <= i < len(rows), "截面下标越界")
        fields(values, " ".join(columns))
        row = list(rows[i])
        if len(row) == 6 and "cx" in values:
            row.append(0)
        for k, val in values.items():
            row[columns.index(k)] = val
        rows[i] = row
        spec[key] = rows
        before, after = profile(part.origin)[0], profile(spec)[0]
    else:
        require(spec.get("kind") in ("wrap", "drape","sewing") and "row" not in edit and "ridge" not in edit,
                "reshape 需要截面、衣片、饰件或缝制细节")
        fields(values, {"wrap":"span gap_mm thick_mm folds puff opacity fold_shade waist", "drape":"span gap_mm",
                        "sewing":"line edge interval layer width_mm height_mm gap_mm slider phase_deg turn_deg lift_mm curl_deg gather_mm scallop_mm opacity fold_shade gather_ratio" + (" count" if "_pair" in spec else "")}[spec["kind"]])
        renew = {"line","edge","interval","slider","width_mm"} if "_pair" not in spec else {"line","edge","interval","layer"}
        if spec["kind"] == "sewing" and set(values).intersection(renew):
            spec.pop("_on",None)
            if "edge" in values:
                spec.pop("line",None)
            if "line" in values:
                spec.pop("edge",None)
                spec.pop("interval",None)
        spec.update(values)
        parent = scene[spec["parent"]]
        before, after = linked_vertices(part.origin, parent), linked_vertices(spec, parent)
        require(before.shape==after.shape,"开口与闭环的顶点数不同，请新建褶边")
    # Preserve independent strokes on top of the underlying parametric model.
    return changed(part, after-before, spec), dict(parameters=values)


def propagate(scene, old, limit, check):
    """Parents precede children in sources. Walk all downstream layers once."""
    affected, results = {old.name: old}, []
    for child in scene.values():
        spec = child.origin
        if spec.get("kind") not in ("wrap", "drape","sewing") or spec["parent"] not in affected:
            continue
        parent = spec["parent"]
        delta = linked_vertices(spec, scene[parent])-linked_vertices(spec, affected[parent])
        if not np.any(delta):
            continue
        require(not child.locked, "修改会带动锁定的附属部件", "locked", part=child.name)
        revised = changed(child, delta)
        results.append(dict(parent=parent, **check(child, revised, limit)))
        scene[child.name] = revised
        affected[child.name] = child
    return results
