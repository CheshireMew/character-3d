"""Evaluate each layer against the immutable patch so controls can be toggled independently."""
import igl
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
from scipy.spatial import cKDTree

from .patch import bezier, controls, resample, smooth, unit
from ..validation import fields, positive, require, vec

BRUSHES = ("raise", "groove", "flatten", "narrow", "sharpen", "bend")


def envelope(t, span, fades):
    lo, hi = vec(span, 2)
    a, b = vec(fades, 2)
    require(0 <= lo < hi <= 1 and min(a,b) >= 0 and a+b <= hi-lo+1e-9,
            "范围或两端渐变长度无效")
    w = ((t>=lo) & (t<=hi)).astype(float)
    if a:
        w *= smooth((t-lo)/a)
    if b:
        w *= smooth((hi-t)/b)
    return w


def progress(p):
    length = np.r_[0., np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    require(length[-1] > 1.e-7, "笔触长度为零")
    return length/length[-1], length[-1]


def stroke(patch, spec):
    fields(spec, "kind bezier_mm width_mm depth_mm direction ends snap_mm")
    kind = spec["kind"]
    require(kind in BRUSHES, "未知雕刻模式")
    radius = positive(spec["width_mm"], "width_mm")*.5
    depth = positive(spec["depth_mm"], "depth_mm")
    controls = np.asarray(spec["bezier_mm"], float)
    require(controls.ndim==2 and controls.shape[1]==3, "需要三维贝塞尔控制点")
    curve = bezier(controls, max(97, 8*len(controls)))
    t, length = progress(curve)
    n = int(np.clip(np.ceil(length*10/radius), 97, 4097))
    curve = np.column_stack([np.interp(np.linspace(0,1,n), t, c) for c in curve.T])
    v, f = patch.v, patch.f
    gap2, faces, path = igl.point_mesh_squared_distance(curve, v, f)
    snap = positive(spec.get("snap_mm",radius),"snap_mm")
    require(gap2.max() <= snap**2, "控制线离表面太远", "snap", max_gap_mm=float(np.sqrt(gap2.max())))
    t, length = progress(path)
    # Use a virtual source and surface paths so a neighbouring fold cannot catch the brush.
    tri = f[faces]
    starts = np.unique(tri)
    cost = np.full(len(v), np.inf)
    np.minimum.at(cost, tri, np.linalg.norm(v[tri]-path[:, None], axis=2))
    edges = patch.graph.tocoo()
    g = csr_matrix((np.r_[edges.data, cost[starts]],
                    (np.r_[edges.row, np.full(len(starts),len(v))], np.r_[edges.col, starts])),
                   (len(v)+1,)*2)
    dist = dijkstra(g, indices=len(v), limit=radius)[:-1]
    use = np.flatnonzero(dist < radius)
    require(len(use), "作用宽度内没有顶点，请加宽或先细分", "resolution")
    # Closest point on an adjacent curve segment, rather than the nearest sample.
    near = cKDTree(path).query(v[use])[1]
    k = np.clip(near[:,None]+[-1,0], 0, n-2)
    ab = path[k+1]-path[k]
    ap = v[use,None]-path[k]
    u = np.clip((ap*ab).sum(2)/np.maximum(1e-14,(ab*ab).sum(2)),0.,1.)
    dif = ap-u[:,:,None]*ab
    best = (np.arange(len(use)), np.argmin((dif*dif).sum(2),axis=1))
    offset = dif[best]
    k, u = k[best], u[best]
    at = t[k]+(t[k+1]-t[k])*u
    normals = igl.per_vertex_normals(v,f)
    ns = normals[tri].mean(axis=1)
    normal = unit(ns[k]*(1-u[:,None])+ns[k+1]*u[:,None])
    direction = normal if "direction" not in spec else np.broadcast_to(unit(vec(spec["direction"])),normal.shape)
    # Refine graph distances on the same side only. Never unlock the back side through thin surfaces.
    direct = np.linalg.norm(offset,axis=1)
    s = np.minimum(1.,np.maximum(direct, dist[use]-.3*radius)/radius)
    weight = smooth(1.-s)*envelope(at,[0,1],spec.get("ends",[.12,.12]))
    dot = (offset*direction).sum(1)[:,None]
    if kind in ("raise","groove","bend"):
        require(kind!="bend" or "direction" in spec, "弯曲需要三维方向")
        delta = (-depth if kind=="groove" else depth)*direction
    elif kind=="flatten":
        delta = -np.clip(dot, -depth, depth)*direction
    else:
        lateral = offset-dot*direction
        delta = -lateral*min(.95,depth/radius)
        if kind=="sharpen":
            delta += direction*(depth*np.exp(-12*s*s))[:,None]
    result = np.zeros_like(v)
    result[use] = delta*weight[:,None]
    return result, dict(length_mm=length, max_gap_mm=float(np.sqrt(gap2.max())), samples=n)


def reshape(patch,spec):
    """Transfer edits of a recovered curve to the original mesh, preserving residual detail."""
    fields(spec,"kind rail bezier_mm steps")
    rail = spec["rail"]
    points = np.asarray(spec["bezier_mm"],float)
    target = bezier(points,769)
    require(target.shape[1]==3,"轮廓需要三维控制点")
    steps = spec.get("steps",min(193,max(3,(len(points)-1)//3+1)))
    patch.frame().sample(steps)
    prior = controls(patch.guide(rail),patch.steps)
    diff = target-bezier(prior,769)
    t = np.clip(patch.t,0,1)
    d = PchipInterpolator(np.linspace(0,1,len(diff)),diff)(t)
    # Edge edits fade to zero on the opposite rail. The centre carries an entire section.
    if rail!="center":
        dim = int(rail in ("ridge","valley"))
        lo,hi = (patch.valley,patch.ridge) if dim else (patch.lower,patch.upper)
        bounds = PchipInterpolator(patch.steps,np.c_[lo[:,dim],hi[:,dim]])(t)
        span = bounds[:,1]-bounds[:,0]
        require(span.max()>1.e-7,"选区在该方向没有厚度，请选 center 或另一条边")
        x = (patch.local[:,dim]-bounds[:,0])/np.maximum(span,1.e-7)
        d *= smooth(1-x if rail in ("lower","valley") else x)[:,None]
    return d,dict(rail=rail,steps=steps)


def stations(rows):
    require(isinstance(rows,list) and 2 <= len(rows) <= 129, "需要 2 到 129 个截面")
    t = vec([r["t"] for r in rows],len(rows))
    require(0 <= t[0] < t[-1] <= 1 and np.all(np.diff(t)>0), "截面位置从 0 到 1 严格递增")
    return t


def section(patch, spec):
    fields(spec, "kind stations")
    rows = spec["stations"]
    ts = stations(rows)
    patch.frame().sample(49,97)
    # A boundary correspondence is parameterized by arc length from the leftmost point.
    # The first side advances toward +depth. This also handles a flat, open patch.
    deltas, scales, shifts, angles = [], [], [], []
    for row, at in zip(rows,ts):
        fields(row, "t center_mm profile_mm bezier_mm scale offset_mm twist_deg")
        scale = vec(row.get("scale",[1,1]),2)
        require((scale>0).all(), "截面宽度和厚度比例必须为正")
        scales.append(scale)
        shifts.append(vec(row.get("offset_mm",[0,0]),2))
        angles.append(float(row.get("twist_deg",0.)))
        contour, closed = patch.cut(at)
        require(closed == patch.closed, "截面开闭状态不一致")
        mid = (contour.min(0)+contour.max(0))*.5
        if "center_mm" in row:
            shift = vec(row["center_mm"]) @ patch.axes.T-mid
            require(abs(shift[2])<1.e-5, "截面中心必须落在该切面上，沿轴弯曲请用 reshape")
            shifts[-1] += shift[:2]
        old = resample(contour[:,:2],97,closed)
        target = old
        if "profile_mm" in row or "bezier_mm" in row:
            require(not ("profile_mm" in row and "bezier_mm" in row), "每站仅指定一种截面")
            points = row["profile_mm"] if "profile_mm" in row else bezier(row["bezier_mm"],513)
            target = resample(points,97,closed)
            require(target.shape==old.shape, "截面使用二维坐标")
            target += mid[:2]
            if "center_mm" in row and "profile_mm" in row:
                # Keep residuals that are finer than the recovered editable profile.
                original = resample(contour[:,:2],len(points),closed)
                target += old-resample(original,97,closed)
        deltas.append(target-old)
    u = np.clip(patch.t,0,1)
    center = PchipInterpolator(patch.steps,patch.center[:,:2])(u)
    xy = patch.local[:,:2]-center
    pos = np.clip(u,ts[0],ts[-1])
    if np.any(deltas):
        # Find each vertex's coordinate on the interpolated reference section in bounded batches.
        station = PchipInterpolator(patch.steps,patch.contours[:,:,:2])
        draw = PchipInterpolator(ts,deltas)
        for i in range(0,len(u),2048):
            b = slice(i,i+2048)
            profile = station(u[b])
            seg = np.diff(profile,axis=1)
            d = patch.local[b,None,:2]-profile[:,:-1]
            frac = np.clip((seg*d).sum(2)/np.maximum((seg*seg).sum(2),1e-14),0,1)
            nearest = d-frac[:,:,None]*seg
            k = np.argmin((nearest*nearest).sum(2),axis=1)
            j = np.arange(len(k))
            delta = draw(pos[b])
            xy[b] += delta[j,k]+(delta[j,k+1]-delta[j,k])*frac[j,k,None]
    xy *= PchipInterpolator(ts,scales)(pos)
    angle = np.radians(PchipInterpolator(ts,angles)(pos))
    co, si = np.cos(angle), np.sin(angle)
    a,b = xy.T
    moved = np.c_[a*co-b*si,a*si+b*co]+PchipInterpolator(ts,shifts)(pos)
    return (moved+center-patch.local[:,:2]) @ patch.axes[:2], dict(stations=len(ts),closed=patch.closed)
