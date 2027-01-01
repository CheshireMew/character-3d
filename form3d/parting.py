"""Rooted, continuous hair sweeps on a shared dome and flared bob surface."""

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .hair_reconstruction import canonical, chart, frame, surface
from .hair_solid import T, X, Y, solids
from .parting_surface import cap, crown, radius_at, style_lock, tint
from .strand_cards import arc, ease, unit
from .validation import require


def read(layout):
    spec = layout if isinstance(layout,dict) else json.loads(Path(layout).read_text(encoding="utf8"))
    # The endpoints fully determine the meridian. Assign consecutive, finite
    # portions of it to the side locks, sorted in their order around the head.
    ends = chart(np.array([spec["roots"][k] for k in ("fore", "rear")], float))[0]
    lo, hi = np.arctan2(ends[:, 1], ends[:, 2])
    require(
        lo < 0 < hi and np.allclose(ends[:, 0], 0) and np.all(ends[:, 2] > 0),
        "分缝应沿头顶中线从前到后",
    )
    # Each row specifies region, rim direction (degrees from the front),
    # layer, three half-widths on the dome, then the xyz/half-width curl.
    rows = spec["sections"]
    azimuths = sorted(r[2] for r in rows if r[1] == "seam")
    require(azimuths and len(set(azimuths)) == len(azimuths), "侧发需要不同的落点")
    flow = spec.get("flow", {})
    spread = float(flow.get("rear_spread", 0.0))
    require(np.isfinite(spread) and spread >= 0, "后发根分布范围需要非负值")
    arch = None
    if "side_arch" in flow:
        shape = np.array(flow["side_arch"], float)
        # Columns: position along the part, backward displacement in scalp
        # coordinates, and the fraction of the guide at maximum sweep.
        require(
            shape.ndim == 2
            and shape.shape[1] == 3
            and len(shape) >= 2
            and np.isfinite(shape).all()
            and shape[0, 0] == 0
            and shape[-1, 0] == 1
            and np.all(np.diff(shape[:, 0]) > 0)
            and np.all(shape[:, 1] >= 0)
            and np.all((shape[:, 2] > 0) & (shape[:, 2] < 1)),
            "侧发需要从分缝前端到后端排列的后拱幅度和转弯位置",
        )
        arch = PchipInterpolator(shape[:, 0], shape[:, 1:], axis=0)
    # The part is a continuous interval. Broad sections and narrow flyaways
    # take different shares without introducing gaps between adjacent roots.
    weights = flow.get("root_weights", {})
    overlays = flow.get("overlays", {})
    relief = float(flow.get("relief", 0.0))
    rotation = flow.get("crown_sweep")
    require(np.isfinite(relief) and relief >= 0, "发束起伏需要非负值")
    if rotation is not None:
        require(
            np.shape(rotation) == (2,) and np.isfinite(rotation).all(),
            "头顶需要中线和两侧的后转角度（弧度）",
        )
    sections = sorted((r for r in rows if r[1] == "seam"), key=lambda r: r[2])
    sizes = np.array([weights.get(r[0], 1.0) for r in sections], float)
    require(
        np.isfinite(sizes).all() and (sizes > 0).all(), "每束侧发的分缝占比必须大于零"
    )
    require(
        set(weights) <= {r[0] for r in sections}
        and set(overlays) <= {r[0] for r in rows},
        "发根权重或发束路径名称不存在",
    )
    edges = np.r_[0, np.cumsum(sizes)] / sum(sizes)
    edges_by_name = {
        r[0]: (start, stop) for r, start, stop in zip(sections, edges, edges[1:])
    }
    locks = []
    for name, region, yaw, level, widths, row in rows:
        require(
            region in ("fore", "rear", "seam") and 0 < yaw < 180, "发区或落点角度不正确"
        )
        if region == "seam":
            low, high = edges_by_name[name]
            at = (low + high) / 2.0
            half = 50 * (hi - lo) * (high - low)
        else:
            at = float(region == "rear")
            half = 0.0
        theta = lo + at * (hi - lo)
        root = np.array([0.0, np.sin(theta), np.cos(theta)]) * 100
        rim = 100 * np.array([np.sin(np.radians(yaw)), -np.cos(np.radians(yaw)), 0.0])
        if region == "fore":
            require(rim[1] < root[1], "刘海的落点需要在前发根之前")
        if region == "rear":
            require(rim[1] > root[1], "后发的落点需要在后发根之后")
            if spread:
                # Spread the fan over a small patch behind the part. Keep
                # the middle of the fan attached to its original endpoint.
                offset = spread * np.sin(np.radians(yaw))
                root = canonical(root + offset * unit(rim - root))
        tail = np.asarray(row, float)
        require(
            tail.shape[1] == 4
            and tail[-1, 3] == 0
            and np.all(tail[:-1, 3] > 0)
            and len(widths) == 3
            and min(widths) > 0,
            "需要三个头顶半宽和收尖的发尾",
        )
        bridge = overlays.get(name)
        if bridge is not None:
            controls = np.asarray(bridge, float)
            require(
                controls.ndim == 2
                and len(controls) > 0
                and controls.shape[1] == 4
                and np.isfinite(controls).all()
                and (controls[:, 3] > 0).all(),
                "上层发束控制点需要 xyz 和正半宽",
                lock=name,
            )
        for side in (-1, 1):
            locks.append(
                SimpleNamespace(
                    key="G%02d" % (len(locks) + 1),
                    region=region,
                    side=side,
                    name=name,
                    bridge=bridge,
                    relief=relief,
                    rotation=rotation,
                    at=at,
                    level=level,
                    root=root,
                    rim=rim,
                    tail=tail,
                    half=half,
                    widths=widths,
                    swept=arch is not None,
                    arch=arch(at) if region == "seam" and arch is not None else None,
                )
            )
    return locks, (lo, hi)


def envelope(q, roots):
    z = q[..., 2]
    theta = np.clip(np.arctan2(q[..., 1], np.maximum(z, 0.0)), *roots)
    nearest = 100 * np.stack([0 * theta, np.sin(theta), np.cos(theta)], axis=-1)
    d = np.linalg.norm(q - nearest, axis=-1)
    fan = (0.156 + 0.844 * ease(d / 62)) * (1 - 0.72 * ease((z - 20) / 70))
    return radius_at(q), fan


def arch_depth(start, end, amount, turn, progress):
    """Shared sagittal trajectory for scalp-relative and world-space guides."""
    peak = start + amount
    t = np.minimum(progress / turn, 1.0)
    s = np.maximum((progress - turn) / (1.0 - turn), 0.0)
    # Both halves meet with zero longitudinal velocity at the crest.
    rise = t * t * (3.0 - 2.0 * t + 1.85 * (1.0 - t) ** 2)
    drop = s * s * (2.2 - 2.5 * s + 1.3 * s * s)
    return start + amount * rise + (end - peak) * drop


def side_arch(q, a, progress):
    """Bend along the scalp before sweeping widths, so normals follow the arc."""
    y = arch_depth(q[0, 1], q[-1, 1], *a.arch, progress)
    # Keep more of the old curl around the cheeks and the lower lining.
    # The middle outer locks receive the full arch.
    influence = (0.12 + 0.88 * ease((a.at - 0.05) / 0.29)) * (
        1.0 - 0.81 * ease((a.at - 0.50) / 0.34)
    )
    if (a.level == 0 or (a.relief and a.level <= 1)) and a.at > 0.5:
        influence *= 1.0 - 0.6 * ease((progress - 0.31) / 0.34)
    influence *= 1.0 - ease((progress - 0.54) / 0.44) * (
        1.0 - ease((a.at - 0.36) / 0.23)
    )
    y = q[:, 1] + (y - q[:, 1]) * influence
    # Move around the local horizontal section without changing its height.
    radius2 = q[:, 0] ** 2 + q[:, 1] ** 2
    require(np.all(radius2 - y * y >= -1.0e-5), "后拱超出头部截面", lock=a.name)
    q[:, 0] = np.sqrt(np.maximum(0.0, radius2 - y * y))
    q[:, 1] = y
    return q


def overlay_guide(a):
    """Sweep a continuous arc over other locks, from the same part to the tip.
    The controls are projected onto the scalp chart. Depth is still set by
    the layer, so the wide and narrow locks share one collision envelope.
    """
    control = np.vstack([a.bridge, a.tail])
    path = np.vstack([a.root, chart(control[:, :3])[0]])
    station = arc(path)
    require(np.all(np.diff(station) > 0), "发束路径含重复控制点", lock=a.name)
    distance = T * station[-1]
    if a.region == "seam":
        distance[:4] *= [0.0, 0.065, 0.36, 0.76]
        bc = ((1, np.array([1.0, 0.0, 0.0])), "natural")
    else:
        bc = "natural"
    q = canonical(CubicSpline(station, path, bc_type=bc)(distance))
    q[:, 0] *= a.side
    width = PchipInterpolator(station, np.r_[a.half * 1.06, control[:, 3]])(distance)
    return q, width


def guide(a):
    if a.bridge:
        return overlay_guide(a)
    # One sweep from the part to the equator. The projection eases into
    # the vertical descent; the curl controls affect only the lower half.
    u = np.linspace(0.0, 1.0, 101)
    along = u * (2 - u)
    depth = along * along * (2 - along) if a.region == "seam" else along
    x = a.root[0] + along * (a.rim[0] - a.root[0])
    y = a.root[1] + depth * (a.rim[1] - a.root[1])
    z = np.sqrt(np.maximum(0.0, 10000 - x * x - y * y))
    top = np.c_[x, y, z]
    top[-1] = a.rim
    s = arc(top)
    tail = np.vstack([a.rim, chart(a.tail[:, :3])[0]])
    t = arc(tail)
    require(np.all(np.diff(t) > 0), "发尾控制点重复")
    distance = T * (s[-1] + t[-1])
    if a.region == "seam":
        # Keep the closed mesh tip on the seam and open to full root width
        # within the first millimetre, before the strands separate.
        distance[:4] *= [0.0, 0.065, 0.36, 0.76]
    q = PchipInterpolator(s, top)(np.minimum(distance, s[-1]))
    lower = distance > s[-1]
    q[lower] = CubicSpline(
        t, tail, bc_type=((1, np.array([0.0, 0.0, -1.0])), "natural")
    )(distance[lower] - s[-1])
    # Ease the bend into the hanging length over a fixed distance.
    smooth = gaussian_filter1d(
        q, 14 / (distance[-1] / (len(T) - 1)), axis=0, mode="nearest"
    )
    mix = ease((60.0 - abs(distance - s[-1])) / 40.0) * ease(
        (distance[-1] - distance) / 20
    )
    q += (smooth - q) * mix[:, None]
    if a.arch is not None and a.tail[-1, 1] < 0:
        q = side_arch(canonical(q), a, distance / distance[-1])
    q[:, 0] *= a.side
    width = PchipInterpolator(
        np.r_[s[-1] * np.array([0.0, 0.34, 0.7, 1.0]), s[-1] + t[1:]],
        np.r_[a.half * 1.06, a.widths, a.tail[:, 3]],
    )(distance)
    return canonical(q), width


def sweep(a, roots):
    q, width = guide(a)
    width *= 1 - 0.22 * ease((-q[:, 2] - 60) / 54)
    n = frame(q)[0]
    tangent = unit(np.gradient(q, axis=0))
    across = unit(np.cross(n, tangent))
    # Bound each inner edge by its local turning radius. Preserve the
    # outer edge of the curl as the strand narrows.
    speed = np.maximum(np.linalg.norm(np.gradient(q, axis=0), axis=1), 0.02)
    curvature = np.sum(np.gradient(tangent, axis=0) * across, axis=1) / speed
    w = np.minimum(width[:, None], 0.66 / np.maximum(1e-6, curvature[:, None] * X))
    w[[0, -1]] = 0
    samples = canonical(q[:, None, :] + (w * X)[..., None] * across[:, None, :])
    base, fall = envelope(samples, roots)
    if a.swept:
        # Draw the inner and outer layers together at the bangs and nape.
        y, z = samples[..., 1], samples[..., 2]
        fall *= 1.0 - 0.48 * ease((y - 53) / 38) * ease((-z - 2) / 50)
        fall *= 1.0 - 0.62 * ease((-y - 82) / 15) * ease((-z + 3) / 26)
    if a.relief:
        fall *= 1 - 0.23 * ease((samples[..., 1] - 63) / 31) * ease(
            (65.0 - samples[..., 2]) / 48
        )
    lift = a.level + (0.65 if a.name in ("fringe", "spine") else 0.49) * (a.side > 0)
    thickness = np.minimum(0.27, 0.13 * width)[:, None]
    thickness *= 1.0 - 0.55 * ease((q[:, 2:] - 53) / 32)
    thickness[[0, -1]] = 0
    if a.name == "flare" and not a.bridge:
        lift -= 1.60 * ease((q[:, 2:] - 5) / 47)
    dist = base + fall * (0.6 + lift * 1.74 + thickness * Y)
    if a.relief:
        dome = (1 - X * X)[None, :] * ease(width[:, None] / 11.0)
        dist += a.relief * fall * dome * 0.13
    if a.name == "flare" and not a.bridge:
        height, peak, span = (12.8, 0.69, 0.16) if a.swept else (14.0, 0.75, 0.18)
        dist += height * np.exp(-(((T[:, None] - peak) / span) ** 2))
    a.points = surface(samples, dist)
    x, y, z = a.points.transpose(2, 0, 1)
    # Draw the bottom of the bob in toward the jaw without flattening the
    # wide sections that sit above it.
    x *= 1 - 0.094 * ease((-z - 68) / 70) * ease((abs(x) - 35) / 66)
    y *= 1 - 0.094 * ease((-z - 68) / 70) * ease((y - 10) / 70)
    if a.rotation is not None:
        crown(a.points, a.rotation)
    a.guide = (a.points[:, 4] + a.points[:, 12]) * 0.5


def arrange(locks, flow, center):
    """Place measured cross sections and join only explicitly adjacent surface rails."""
    from .geometry import basis
    from .patterns import separation
    from .validation import fields, positive, vec
    by_name={a.name+(".L" if a.side<0 else ".R"):a for a in locks}
    require(len(by_name)==len(locks),"发束名称重复")
    for a in locks:
        a.connections=[]
    for name,items in flow.get("anchors",{}).items():
        a=by_name[name]
        shapes={}
        for item in items:
            fields(item,"at camera pixel half_mm weight source")
            require("half_mm" in item or "pixel" in item,"发束锚点需要像素位置或半宽")
            t=float(item["at"])
            require(0<t<=1,"发根由分缝控制，锚点需位于其后")
            xyz=np.array([np.interp(t,T,column) for column in a.guide.T])+center
            measure=shapes.setdefault(t,dict(axes=[],delta=[],width=None))
            if "pixel" in item:
                c=item["camera"]
                axes=basis(c["view"])[:2]
                w,h=vec(c["size"],2)
                dst=(vec(item["pixel"],2)+.5-[w/2,h/2])*[1,-1]*positive(c["width_mm"],"width_mm")/w
                weight=np.sqrt(positive(item.get("weight",1),"weight"))
                measure["axes"].extend(axes*weight)
                measure["delta"].extend((dst-axes@(xyz-vec(c["center_mm"])))*weight)
            if "half_mm" in item:
                require(t<1,"末端保持收尖")
                measure["width"]=positive(item["half_mm"],"half_mm")
        changes={0.:np.zeros(3)}
        scales={0.:1.,1.:1.}
        widths=np.linalg.norm(a.points[:,0]-a.points[:,8],axis=1)*.5
        for t,r in shapes.items():
            if r["axes"]:
                changes[t]=np.linalg.lstsq(r["axes"],r["delta"],rcond=None)[0]
            if r["width"] is not None:
                scales[t]=r["width"]/max(1e-6,np.interp(t,T,widths))
        changes.setdefault(1.,np.zeros(3))
        def curve(values):
            return PchipInterpolator(sorted(values),[values[t] for t in sorted(values)])(T)
        radius=(a.points[:,0]-a.points[:,8])*.5
        a.points+=curve(changes)[:,None,:]+(curve(scales)-1)[:,None,None]*X[None,:,None]*radius[:,None]
    # Paired offsets use outward / rear / up axes, with a fractional change in half-width.
    # Apply before measured refinements, so subsequent fits and shared edges still work.
    for name,rows in flow.get("profiles",{}).items():
        profile=np.asarray(rows,float)
        require(profile.ndim==2 and profile.shape[1]==5 and len(profile)>0 and
                np.isfinite(profile).all() and profile[0,0]>0 and profile[-1,0]<=1 and
                np.all(np.diff(profile[:,0])>0) and np.all(abs(profile[:,4])<=.6),
                "截面调整需要按发根至发尖的顺序填写位置、外移、后移、抬高和宽度增量",lock=name)
        curve=np.vstack(([0.]*5,profile))
        if curve[-1,0]<1:
            curve=np.vstack((curve,[1,0,0,0,0]))
        fit=PchipInterpolator(curve[:,0],curve[:,1:],axis=0)(T)
        for suffix,side in ((".L",-1),(".R",1)):
            require(name+suffix in by_name,"找不到对应的左右发束",lock=name)
            lock=by_name[name+suffix]
            radius=(lock.points[:,0]-lock.points[:,8])*.5
            shift=fit[:,:3]*[side,1,1]
            lock.points+=shift[:,None,:]+fit[:,None,3:]*X[None,:,None]*radius[:,None]
    for name,rows in flow.get("measured",{}).items():
        lock=by_name[name]
        fit=np.asarray(rows,float)
        require(fit.shape==(len(T),4) and np.isfinite(fit).all() and not fit[0].any()
                and np.max(abs(fit[:,3]))<=.65,"测量截面无效",part=name)
        radius=(lock.points[:,0]-lock.points[:,8])*.5
        lock.points+=fit[:,None,:3]+fit[:,None,3:]*X[None,:,None]*radius[:,None]
    used=set()
    walls=[]
    # Accumulate both edge adjustments from the same pre-join geometry.
    original={k:a.points.copy() for k,a in by_name.items()}
    for rule in flow.get("joins",[]):
        fields(rule,"a b edges split free min_thickness_mm")
        ka,kb=rule["a"],rule["b"]
        x,y=rule["edges"]
        require(x in (0,8) and y in (0,8) and ka!=kb,"选择两束发片的边 0 或 8")
        require(not used.intersection({(ka,x),(kb,y)}),"发束边不能重复连接")
        used.update({(ka,x),(kb,y)})
        a,b=by_name[ka],by_name[kb]
        require(a.region==b.region,"跨发区不能共用同一条根部边界")
        split=rule["split"]
        require(T[1]<=split<1,"共边至少需要一排，发尾要独立")
        weight=1-separation(T,split,rule.get("free",1))
        # Individual root poles may have different heights. Join these
        # only when the two locks really grow from the same position.
        if np.linalg.norm(original[ka][0,0]-original[kb][0,0])>.001:
            weight[0]=0.
        mid=.5*(original[ka][:,x]+original[kb][:,y])
        for k,edge in ((ka,x),(kb,y)):
            shift=weight[:,None]*(mid-original[k][:,edge])
            profile=(1+X*(1 if edge==0 else -1))*.5
            by_name[k].points+=shift[:,None]*profile[None,:,None]
            by_name[k].points[0]=original[k][0,0]+shift[0]
            by_name[k].points[:,edge]=original[k][:,edge]+shift
        rows=np.flatnonzero(weight[1:-1]==1)
        a.points[rows+1,x]=b.points[rows+1,y]=mid[rows+1]
        pairs=np.c_[rows*16+x,rows*16+y].tolist()
        if weight[0]:
            pole=(len(T)-2)*16
            pairs.append([pole,pole])
        # A declared join always has two continuous skins. Without a floor
        # retain the natural depth profile rather than reducing it to a line.
        floor=positive(rule["min_thickness_mm"],"min_thickness_mm") if "min_thickness_mm" in rule else 0.
        seam=dict(part=kb,pairs=pairs,edges=[x,y],min_thickness_mm=floor,order=2)
        walls.append((a,b,seam,weight))
        a.connections.append(seam)
    if walls:
        from .hair.surface_constraints import deepen, join_rings
        # Both edges can be engaged. Apply the stronger floor just once.
        floors={}
        for a,b,seam,weight in walls:
            for p in (a,b):
                floors[id(p)]=np.maximum(floors.get(id(p),0.),weight*seam["min_thickness_mm"])
        for a in locks:
            if id(a) in floors and np.any(floors[id(a)]):
                deepen(a.points,floors[id(a)])
        for a,b,seam,weight in walls:
            level=np.maximum(floors[id(a)],floors[id(b)])
            wall=join_rings(a.points,b.points,seam["edges"],weight,level)
            seam["pairs"].extend(wall.tolist())
    for a in locks:
        a.guide=(a.points[:,4]+a.points[:,12])*.5


def build(layout, center):
    spec=layout if isinstance(layout,dict) else json.loads(Path(layout).read_text(encoding="utf8"))
    locks, roots = read(spec)
    result = []
    for a in locks:
        sweep(a, roots)
    arrange(locks,spec.get("flow",{}),center)
    for a in locks:
        m = solids(a, center)
        m.key = a.name + (".L" if a.side < 0 else ".R")
        tint(m, center, a.level)
        if a.relief:
            style_lock(m, center, a)
        contrast=spec.get("flow",{}).get("edge_shade",0.)
        require(0<=contrast<=1,"边缘阴影强度应为 0 到 1")
        if contrast:
            u,t=m.uv.T
            border=ease((abs(u)-.42)/.58)
            root=ease(t/.18)
            glint=np.exp(-((t-.39+.022*np.sin(5*u+m.phase))/.045)**2)
            m.color*=1+contrast*(root*(.26-.91*border+.41*glint*(1-border))-.18)[:,None]
        m.shared=a.connections
        result.append(m)
    meshes={m.key:m for m in result}
    for m in result:
        for seam in m.shared:
            peer=meshes[seam["part"]]
            ia,ib=np.asarray(seam["pairs"]).T
            common=unit(m.normal[ia]+peer.normal[ib])
            m.normal[ia]=peer.normal[ib]=common
    return locks, result


def project_parts(row):
    from .geometry import Part
    from .validation import fields, vec
    fields(row,"kind id layout center_mm color locked cap")
    center=vec(row["center_mm"])
    layout=row["layout"]
    if isinstance(layout,str):
        layout=json.loads(Path(layout).read_text(encoding="utf-8-sig"))
    locks,meshes=build(layout,center)
    root=row["id"]
    parts={}
    for i,(a,m) in enumerate(zip(locks,meshes)):
        origin=dict(kind="parted",collection=root,lock=m.key,region=a.region,level=a.level,
                    seam_fraction=a.at,center_mm=row["center_mm"],_guide=a.guide.tolist(),
                    _shared=[dict(r,part=root+"."+r["part"]) for r in m.shared])
        if not i:
            origin["_layout"]=layout
        art=np.c_[m.uv[:,0]*.5+.5,m.uv[:,1],np.clip(m.color,0,1),np.ones(len(m.v))]
        part=Part(root+"."+m.key,m.v,m.f,row.get("color","#ffffff"),row.get("locked",False),
                  origin,shading=m.normal,art=art)
        parts[part.name]=part
    checked=set()
    for part in parts.values():
        for seam in part.origin["_shared"]:
            if "min_thickness_mm" in seam:
                from .hair.surface_constraints import check_faces, ring_report
                neighbor=parts[seam["part"]]
                for p in (part,neighbor):
                    if p.name not in checked:
                        check_faces(p)
                        checked.add(p.name)
                part.origin.setdefault("surface",{})[neighbor.name]=ring_report(part,neighbor,seam)
    yield from parts.values()
    if row.get("cap",True):
        m=cap(center,locks[0].rotation)
        yield Part(root+".cap",m.v,m.f,row.get("color","#252035"),row.get("locked",False),
                   dict(kind="parted",collection=root,region="cap"),shading=m.normal)


def retrace(scene,edit,check,design):
    """Revise one parting recipe in place, preserving hand edits and bone ownership."""
    from copy import deepcopy
    from dataclasses import replace

    from .validation import fields, positive
    fields(edit,"op part set limit_mm")
    fields(edit["set"],"anchors joins rear_spread root_weights side_arch overlays relief crown_sweep measured profiles edge_shade")
    limit=positive(edit["limit_mm"],"limit_mm")
    part=scene[edit["part"]]
    root=part.origin["collection"]
    members={n:p for n,p in scene.items() if p.origin.get("kind")=="parted" and p.origin["collection"]==root}
    owner=next(p for p in members.values() if "_layout" in p.origin)
    row=dict(kind="parted",id=root,layout=owner.origin["_layout"],center_mm=owner.origin["center_mm"],
             cap=root+".cap" in members)
    spec=deepcopy(row["layout"])
    flow=spec.setdefault("flow",{})
    for key,val in deepcopy(edit["set"]).items():
        if key=="anchors":
            lock=part.origin.get("lock")
            require(lock and isinstance(val,list),"请指定一束发片及其锚点列表")
            for entry in val:
                if "registered" in entry:
                    ref=entry.pop("registered")
                    view=design["references"][ref]
                    require(view.get("usage","fit")=="fit" and "camera" not in entry,"不可用留出机位或双重相机修形")
                    entry.update(camera=view["camera"],source=ref)
            flow.setdefault("anchors",{})[lock]=val
        elif key in ("root_weights","overlays","profiles"):
            flow.setdefault(key,{}).update(val)
        else:
            flow[key]=val
    old={p.name:p for p in project_parts(row)}
    linked=[]
    for fresh in project_parts(dict(row,layout=spec)):
        n=fresh.name
        p=members[n]
        a=old[n]
        require(np.array_equal(p.f,fresh.f) and np.array_equal(p.f,a.f),"发束拓扑已变化","mapping",part=n)
        if a.origin==fresh.origin and all(np.array_equal(getattr(a,k),getattr(fresh,k)) for k in ("v","art","shading")):
            continue
        require(not p.locked,"相邻发束已锁定","locked",part=n)
        meta=dict(p.origin,**fresh.origin)
        if "surface" not in fresh.origin:
            meta.pop("surface",None)
        new=replace(p,v=fresh.v+(p.v-a.v),origin=meta,
                    art=fresh.art if a.art is not None else p.art,shading=fresh.shading)
        linked.append(check(p,new,limit))
        scene[n]=new
    return dict(op="retrace",part=part.name,linked=linked)


def validate(q, hair, obstacles, cameras):
    from igl.copyleft import cgal

    from .hair_overlap import exposed
    from .hair_solid import FACES, collision
    from .reconstruction_check import merged

    mode = q.get("overlap", "internal")
    require(mode in ("strict", "internal"), "overlap 需要 internal 或 strict")
    model = SimpleNamespace(
        overlap=mode, cameras=cameras, ordered=np.zeros((len(hair), len(hair)), bool)
    )
    vertices, faces = merged(hair)
    # Only weld the declared rail in the contact query. The GLB retains
    # separate indices for UVs, edits and independent motion at the tips.
    offsets={m.key:i*len(m.v) for i,m in enumerate(hair)}
    remap=np.arange(len(vertices))
    for m in hair:
        for seam in getattr(m,"shared",[]):
            for u,v in seam["pairs"]:
                i,j=offsets[m.key]+u,offsets[seam["part"]]+v
                require(np.linalg.norm(vertices[i]-vertices[j])<1.e-6,"指定的接缝已张开")
                remap[j]=remap[i]
    if np.any(remap!=np.arange(len(vertices))):
        faces=remap[faces]
        hits=cgal.remesh_self_intersections(vertices,faces,detect_only=True)[2]
    else:
        hits = collision(hair)
    blocked = exposed(vertices, faces, hits, len(FACES), model)
    other = cgal.intersect_other(vertices, faces, *merged(obstacles), detect_only=True)[
        0
    ]
    stats = {
        "strands": len(hair),
        "hidden_triangle_intersections": int((~blocked).sum()),
        "blocked_intersections": int(blocked.sum()),
        "obstacle_triangle_intersections": len(other),
    }
    require(
        not blocked.any() and not len(other),
        "发束存在可见穿插、折叠或穿入头模",
        **stats,
    )
    return stats


def reconstruct(q, out):
    from .parting_views import CAMERAS, CHEEK, study
    from .reconstruction_glb import asset, register
    from .reconstruction_view import studio
    from .strand_cards import Scalp

    parts, textures = studio(q["head"])
    parts = [m for m in parts if m.key != "NX_Ears"]
    textures = {m.texture: textures[m.texture] for m in parts}
    c = Scalp.fit(next(m for m in parts if m.key == "NX_Face")).center
    locks, hair = build(q["layout"], c)
    base = cap(c, locks[0].rotation)
    register(parts + [base] + hair)
    stats = validate(q, hair, parts + [base], {**CAMERAS, "cheek": CHEEK})
    records = {}
    for a, m in zip(locks, hair):
        require(m.key not in records, "发束名称重复")
        records[m.key] = {
            "zone": a.region,
            "parent": None,
            "reflected": a.side < 0,
            "views": [],
            "seam_fraction": a.at,
            "shared": a.connections,
            "level": a.level,
            "guide_mm": (a.guide + c).round(4).tolist(),
            "width_axis_mm": (a.points[:, 0] - a.points[:, 8]).round(4).tolist(),
            "depth_axis_mm": (a.points[:, 4] - a.points[:, 12]).round(4).tolist(),
        }
    info = {
        "format": "form3d.parted-hair.2",
        "space": "mm, Z up, front -Y",
        "head_center_mm": c.tolist(),
        "cameras": CAMERAS,
        "layout": json.loads(Path(q["layout"]).read_text(encoding="utf8")),
        "summary": stats,
        "locks": records,
    }
    previews, gallery = study(q, parts, textures, c, base, hair, locks)
    bust = asset(parts + [base] + hair, textures, records)
    style = asset([base] + hair, {}, records)
    out.mkdir(parents=True, exist_ok=True)
    (out / "Nyxie.glb").write_bytes(bust)
    (out / "Hair.glb").write_bytes(style)
    (out / "Nyxie-3D.json").write_text(
        json.dumps(info, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf8",
    )
    for name, image in previews.items():
        image.save(out / (name + ".png"), compress_level=4)
    (out / "index.html").write_text(gallery, encoding="utf8")
    return {"out": str(out), **stats}
