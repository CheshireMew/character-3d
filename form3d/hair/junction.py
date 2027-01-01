"""Continuous, fluted locks and polygon banks in head-local millimetres."""
import zlib

import numpy as np
from scipy.interpolate import CubicHermiteSpline, CubicSpline, PchipInterpolator

from ..geometry import Part, basis
from ..serialization import b64
from ..validation import fields, positive, require, vec
from .curvature import fork_fit, fork_stations
from .surface_constraints import check_faces, web_report


def packed(a, dtype):
    raw = np.ascontiguousarray(a, dtype=dtype).tobytes()
    return b64(zlib.compress(raw, 2))


def polygon_part(name, v, indices, sizes, origin, color, locked, flow=None):
    """Triangulate for the solver but retain the original perimeter of every face."""
    i, s = np.asarray(indices), np.asarray(sizes)
    require(i.ndim == s.ndim == 1 and i.dtype.kind in 'ui' and s.dtype.kind in 'ui'
            and len(s) and s.min() >= 3 and s.sum() == len(i)
            and i.min() >= 0 and i.max() < len(v), f"{name} 多边形编号或面长无效")
    ends = s.cumsum(dtype=np.int64)
    starts = ends - s.astype(np.int64)
    triangles = np.vstack([i[starts[s > j+1, None] + [0,j,j+1]] for j in range(1,int(s.max())-1)])
    nxt = np.arange(len(i)) + 1
    nxt[ends-1] = starts
    edges = np.sort(np.column_stack((i, i[nxt])).astype('<u4'),axis=1)
    keys = np.ascontiguousarray(edges).view('<u8').ravel()
    edges = edges[np.unique(keys, return_index=True)[1]]
    origin.update(_wire=packed(edges, '<u4'), polygons=len(s), quads=int((s==4).sum()))
    if flow is not None:
        require(flow.shape == (len(v),) and np.all((flow >= 0) & (flow <= 1)), f"{name} 发流无效")
        origin["_flow"] = packed(flow, '<f4')
    return Part(name,v,triangles,color,locked,origin)


def loft_part(row, vertices, indices, sizes, origin, uv, *, color="#bac5df",
              orient=False, finish_grid=None):
    """Preserve wire and flow for editing while baking a padded UV chart for display."""
    from dataclasses import replace

    part = polygon_part(row["id"], vertices, indices, sizes, origin,
                        row.get("color", color), row.get("locked", False), uv[:, 1])
    if orient:
        part = oriented(part)
    check_faces(part)
    part = replace(part, art=np.c_[0.006 + 0.988 * uv, np.ones((len(uv), 4))])
    if finish_grid is not None and "finish" in row:
        from .fiber import finish
        part = finish(part, row["finish"], *finish_grid)
    return part


def oriented(part):
    from dataclasses import replace

    import igl
    # For closed orientable components, positive volume sets the outside.
    require(igl.is_edge_manifold(part.f)[0] and not len(igl.boundary_facets(part.f)[0]),
            f"{part.name} 需要闭合的二流形才能自动统一朝向")
    f,groups = igl.bfs_orient(part.f)
    a,b,c = part.v[f].transpose(1,0,2)
    vol = np.bincount(groups.ravel(),np.einsum("ij,ij->i",a,np.cross(b,c)))
    flip = vol[groups.ravel()]<0
    f[flip] = f[flip,::-1]
    changed = int((f!=part.f).any(1).sum())
    return replace(part,f=f,origin=dict(part.origin,reoriented=changed))


def bank(row):
    fields(row,"kind paths only prefix color locked orient")
    require(type(row.get("orient",False)) is bool,"orient 需为布尔值")
    paths, only = row["paths"], row.get("only")
    require(isinstance(paths,list) and paths, "paths 需要按覆盖顺序列出网格文件")
    require(only is None or isinstance(only,list) and only and len(set(only)) == len(only),
            "only 需要非空且不重复的部件列表")
    picked = {}
    for path in paths:
        with np.load(path, allow_pickle=False) as a:
            for k in sorted(x[:-1] for x in a.files if x.endswith("P")):
                if only is not None and k not in only:
                    continue
                name = row.get("prefix","") + k
                meta = dict(kind="lock_bank", key=k, path=str(path))
                t = None
                if k+"a" in a:
                    attr = a[k+"a"]
                    t = attr[:,1]
                    if attr.shape[1]>=10 and np.any(attr[:,8]>attr[:,9]):
                        # These archives can stagger each blade's split station.
                        meta["_terminal"] = packed(np.clip(attr[:,8]-attr[:,9],0,2), "u1")
                if k+"c" in a:
                    count, split = vec(a[k+"c"],2)
                    require(count >= 1 and count == int(count) and 0 < split <= 1, f"{k} 分叉参数无效")
                    meta.update(tips=int(count),split=float(split))
                idx = k+"I" if k+"I" in a else k+"F"
                picked[k] = polygon_part(name,a[k+"P"],a[idx],a[k+"S"],meta,
                                         row.get("color","#bac5df"),row.get("locked",False),t)
    require(picked and (only is None or set(only)==picked.keys()), "网格库为空或缺少指定发束",
            missing=sorted(set(only or [])-picked.keys()))
    return [oriented(p) if row.get("orient") else p for p in picked.values()]


def unit(a):
    n = np.linalg.norm(a, axis=-1, keepdims=True)
    require((n > 1e-8).all(), "发流、宽轴或发尾切线退化，请检查相邻控制点")
    return a/n


def carve(v, centers, spec, refit=None):
    """Intersect orthographic silhouette cones on a local voxel grid.

    Probe both sides of each section independently. No vertex slides along
    the lock. An obscured or out-of-frame pixel casts no negative vote.
    """
    from PIL import Image
    from scipy.ndimage import gaussian_filter, map_coordinates
    fields(spec, "step_mm views")
    step = positive(spec["step_mm"],"step_mm")
    views = spec["views"]
    require(isinstance(views,list) and len(views)>=2, "请给出至少两个方向的已配准分束蒙版")
    cameras = []
    for obs in views:
        fields(obs,"view image center_mm width_mm")
        axes = basis(obs["view"])
        with Image.open(obs["image"]) as im:
            mask = np.asarray(im.convert("L"))
        cameras.append((axes,vec(obs["center_mm"]),mask,mask.shape[1]/positive(obs["width_mm"],"width_mm")))
    require(np.linalg.matrix_rank([x[0][2] for x in cameras])>=2, "体素约束需要非平行视角")
    lo = v.min(0)-2*step
    dims = np.ceil((v.max(0)-lo)/step)+3
    require(dims.prod() <= 12_000_000, "体素过密，请增大 step_mm")
    grid = np.ones(tuple(dims.astype(int)),np.float32)
    # Slice along the longest dimension to bound scratch space.
    axis = dims.argmax()
    slices = np.moveaxis(grid,axis,0)
    idx = np.zeros((slices[0].size,3))
    idx[:,np.arange(3)!=axis] = np.indices(slices.shape[1:]).reshape(2,-1).T
    for j,g in enumerate(slices):
        idx[:,axis] = j
        p = idx*step+lo
        for axes,center,mask,scale in cameras:
            h,w = mask.shape
            x,y = np.floor((p-center) @ axes[:2].T * [scale,-scale]+[w/2,h/2]).astype(int).T
            good = (x>=0)&(x<w)&(y>=0)&(y<h)
            outside = np.zeros(len(p),bool)
            outside[good] = mask[y[good],x[good]] < 64
            g[outside.reshape(g.shape)] = 0
    require(grid.any(), "蒙版交集为空，请检查方向、中心与比例")
    gaussian_filter(grid,.65,output=grid,mode="nearest")
    def inside(p):
        return map_coordinates(grid,((p-lo)/step).T,order=1,mode="nearest") >= .5
    valid = inside(centers)
    out = ~inside(v)
    active = valid & out
    a,b = np.zeros(active.sum()),np.ones(active.sum())
    start,delta = centers[active],v[active]-centers[active]
    for _ in range(10):
        t = (a+b)*.5
        keep = inside(start+t[:,None]*delta)
        a,b = np.where(keep,t,a),np.where(keep,b,t)
    # A silhouette cannot decide to sever a shared shaft or erase a tip.
    v[active] = start+np.maximum(a,.25)[:,None]*delta
    if refit is not None:
        # A cut changes the controls. Refit before the final mask check so
        # restoring continuity cannot push a solved point through a silhouette.
        prior=inside(v)
        refit()
        escaped=prior & ~inside(v)
        require(not escaped.any(),"分叉曲率与轮廓冲突，请调整分叉截面或遮挡区",
                "surface",vertices=np.flatnonzero(escaped)[:5].tolist())
    return dict(grid=list(grid.shape),step_mm=step,clipped=int(active.sum()),
                unresolved=int((~inside(v)).sum()),outside_center=int((~valid).sum()))


def shoulder(s, values, h):
    # Stop changing the section at the fork. The pose keeps turning with
    # the centreline, while each terminal width and depth can start tapering.
    curve=PchipInterpolator(s,values)
    slopes=curve(s,1)
    slopes[-1]=0
    return CubicHermiteSpline(s,values,slopes)(h)


def web(row):
    fields(row,"kind id sections tips split columns steps tail_steps groove color locked volume follow min_thickness_mm max_fork_deg min_bend_radius_mm")
    sections = np.asarray(row["sections"],float)
    require(sections.ndim==2 and sections.shape[1]==7 and len(sections)>=3
            and np.isfinite(sections).all() and np.all(sections[:,6]>0),
            "至少三个截面，每行依次填写中心 XYZ、半宽向量 XYZ、半厚度")
    tips = row["tips"]
    require(isinstance(tips,list) and 1<=len(tips)<=32,"需要 1 至 32 个发尾")
    for tip in tips:
        fields(tip,"share handle_mm end_mm")
    split = row.get("split",.7)
    groove = row.get("groove",.12)
    follow = positive(row.get("follow",.28),"follow")
    require(follow<=1,"follow 的取值需大于 0 且不超过 1")
    floor = positive(row["min_thickness_mm"],"min_thickness_mm") if "min_thickness_mm" in row else 0.
    limit = positive(row.get("max_fork_deg",180),"max_fork_deg")
    require(limit<=180,"max_fork_deg 超过角度范围")
    require(0<split<1 and 0<=groove<=.35,"分叉进度应在 0 和 1 之间，缝深比例应在 0 至 0.35")
    cols,n,m = (row.get(k,d) for k,d in (("columns",8),("steps",48),("tail_steps",22)))
    require(all(type(x) is int and 3<=x<=limit for x,limit in [(cols,32),(n,256),(m,128)]),
            "每尾横向至少 3 格，至多 32 格，主段及发尾分别使用 3 至 256、3 至 128 段")
    widths = np.array([positive(x.get("share",1),"share") for x in tips])
    knots = np.r_[0,widths.cumsum()/widths.sum()]
    u = np.interp(np.arange(len(tips)*cols+1)/cols,np.arange(len(knots)),knots)*2-1
    s = np.r_[0,np.linalg.norm(np.diff(sections[:,:3],axis=0),axis=1).cumsum()]
    require((np.diff(s)>1e-6).all(),"相邻截面中心不能重复")
    curve = CubicSpline(s,sections[:,:3],bc_type="natural")
    # Concentrate a few of the existing rows near the release line.
    fraction=np.linspace(0.,1.,n+1)
    h = s[-1]*(fraction+.85*fraction**3*(1-fraction))
    tangent = unit(curve(h,1))
    wide = shoulder(s,sections[:,3:6],h)
    normal = unit(np.cross(wide,tangent))
    require(np.all((normal[:-1]*normal[1:]).sum(1)>0),"相邻截面翻转，请调整半宽方向")
    # Keep the artist's full width vector. Its longitudinal component lets
    # the two edges reach the fork at different heights in a side drawing.
    require((np.abs((unit(wide)*tangent).sum(1))<.98).all(),"半宽轴接近发流方向，请调整截面")
    thick = shoulder(s,sections[:,6],h)
    seam = np.zeros_like(u)
    for j in range(1,len(tips)):
        seam += np.exp(-((np.arange(len(u))/cols-j)/.16)**2)
    points,mid,faces,progress = [],[],[],[]
    def ring(a,b,t):
        start = len(points)
        points.extend(a)
        points.extend(b)
        mid.extend((a+b)/2)
        mid.extend((a+b)/2)
        progress.extend([t]*(len(a)*2))
        return np.arange(start,len(points)).reshape(2,-1)
    def connect(before,after):
        for side in (0,1):
            for i,j,k,l in zip(before[side,:-1],before[side,1:],after[side,1:],after[side,:-1]):
                f = [i,j,k,l] if k!=l else [i,j,k]
                faces.append(f[::-1] if side else f)
        for i in (0,-1):
            f = [before[0,i],after[0,i],after[1,i],before[1,i]]
            if f[1]==f[2]:
                f.pop(2)
            faces.append(f[::-1] if i else f)
    previous = None
    for j,c in enumerate(curve(h)):
        t = h[j]/s[-1]
        center = c+u[:,None]*wide[j]
        radius = thick[j]*np.sqrt(1-.94*u*u)
        depth = normal[j]*radius[:,None]
        a = center+depth*(1-groove*t*t*(3-2*t)*seam[:,None])
        b = center-depth
        if floor:
            # Thicken to the inside. Keep the visible silhouette and groove.
            b-=normal[j]*np.maximum(0.,floor-np.linalg.norm(a-b,axis=1))[:,None]
        current = ring(a,b,split*t)
        if previous is not None:
            connect(previous,current)
        else:
            for i in range(len(u)-1):
                faces.append([current[0,i+1],current[0,i],current[1,i],current[1,i+1]])
        previous = current
    # The fork inherits identical vertex IDs on both sides. Adjacent blades
    # traverse the shared vertical junction edge in opposite directions.
    shaft = np.asarray(points)
    roots = [shaft[current[:,j*cols:(j+1)*cols+1]].mean(axis=(0,1)) for j in range(len(tips))]
    lengths = np.linalg.norm([vec(tip["end_mm"])-r for tip,r in zip(tips,roots)],axis=1)
    require(np.all(lengths>1e-5),"发尖与分叉起点重合")
    # All blade roots use one displacement along the last shaft tangent.
    # Their end controls do not affect the angle at which the web releases.
    incoming = unit(curve(s[-1],1))
    speed = np.median(lengths)
    for j,tip in enumerate(tips):
        ids = current[:,j*cols:(j+1)*cols+1]
        skin = shaft[ids]
        root = (skin[0]+skin[1]).mean(0)/2
        end,handle = vec(tip["end_mm"]),vec(tip["handle_mm"])
        first = root+incoming*speed/3
        path = np.array([root,first,handle,end])
        start = skin-root
        offsets = start.copy()
        last_dir = incoming
        for i in range(1,m):
            t = i/m
            c = np.array([(1-t)**3,3*t*(1-t)**2,3*t*t*(1-t),t**3]) @ path
            direction = unit(np.array([(1-t)**2,2*t*(1-t),t*t]) @ np.diff(path,axis=0))
            # Zero derivative at both ends. Preserve the outgoing Bézier
            # handle, without an abrupt catch-up in the middle of the tail.
            blend=t*t/(t*t+follow**2*(1-t)**2)
            direction=unit(incoming+(direction-incoming)*blend)
            cross = np.cross(last_dir,direction)
            dot = last_dir@direction
            require(dot>-.98, "发尾方向回折，请调整控制点")
            offsets += np.cross(cross,offsets)+np.cross(cross,np.cross(cross,offsets))/(1+dot)
            last_dir = direction
            taper=1-t*t*(2-t)
            lead=root+incoming*speed*t
            center=lead+(c-lead)*blend
            a,b=center+offsets*taper
            after = ring(a,b,split+(1-split)*t)
            connect(ids,after)
            ids = after
        connect(ids,np.full_like(ids,len(points)))
        points.append(end)
        mid.append(end)
        progress.append(1.)
    v = np.asarray(points)
    meta = dict(kind="hair_web",split=split,tips=len(tips),recipe=row)
    stations=fork_stations(h,speed,m)
    # The natural spline has zero endpoint acceleration. Estimate its last
    # arc's actual bending so the new branches inherit the incoming turn.
    delta=curve(h[-4])-curve(h[-1])
    bend=2*(delta-incoming*(delta@incoming))/(stations[0,3]**2)
    def refit():
        fork_fit(v,n,cols,len(tips),m,stations,incoming,bend)
    if "volume" in row:
        meta["volume"] = carve(v,np.asarray(mid),row["volume"],refit)
    else:
        refit()
    meta["_neck_mm"]=stations.tolist()
    part = polygon_part(row["id"],v,np.concatenate(faces),np.array(list(map(len,faces))),
                        meta,row.get("color","#bac5df"),row.get("locked",False),np.array(progress))
    meta["surface"]=web_report(part)
    check_faces(part)
    return part


def generate(row):
    return bank(row) if row["kind"]=="lock_bank" else [web(row)]
