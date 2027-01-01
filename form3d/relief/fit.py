"""Fit measured mesh rails together, with per-ray visibility and an optional protected projection."""
from collections import Counter
import numpy as np
from scipy.interpolate import BSpline, PchipInterpolator
from scipy.ndimage import gaussian_filter1d, map_coordinates
from scipy.spatial import cKDTree

from ..geometry import basis
from ..art_reference import Artwork, allowed
from ..validation import fields, positive, require, vec
from ..fitting.reference import load
from ..hair.drawing import camera, project
from ..hair.rays import pitch, _ray_frame, foreground, first_depth
from ..hair.edge_fit import knots
from .patch import Patch, controls
from .sculpt import stroke


def detect(cam, image, prior, radius, scene, name, valid=None):
    """Search across the projected tangent. A dark line can have two edges but only one valley."""
    axis = np.gradient(prior, axis=0)
    normal = np.c_[-axis[:,1],axis[:,0]]
    speed = np.linalg.norm(normal,axis=1)
    normal /= np.maximum(speed[:,None],1e-9)
    off = np.arange(-radius-4, radius+4.01, .5)
    uv = prior[:,None] + normal[:,None]*off[None,:,None]
    gray = map_coordinates(image,uv[...,::-1].transpose(2,0,1),order=1,mode="nearest")
    gray = gaussian_filter1d(gray,1.55,axis=1)
    grad = abs(np.gradient(gray, .5, axis=1))
    valley = np.minimum(np.roll(gray,6,1),np.roll(gray,-6,1))-gray
    score = np.maximum(grad,valley*.75)
    score[:,abs(off)>radius] = 0
    if valid is not None:
        # Do not let a rejected highlight beat a valid edge or pull a hidden rail.
        score[~allowed(valid,uv.reshape(-1,2)).reshape(score.shape)] = 0
        score[~allowed(valid,prior)] = 0
    pick, delta, dark = [], [], []
    for i, row in enumerate(score):
        peaks = np.where((row>3.) & (row>=np.roll(row,1)) & (row>np.roll(row,-1)))[0]
        if speed[i] < 1.e-6 or not len(peaks):
            continue
        merit = np.minimum(row[peaks],32.) / (1.+(off[peaks]/(.64*radius))**2)
        ids = peaks[np.argsort(-merit)]
        k = ids[0]
        if len(ids)>1 and np.partition(merit,-2)[-2] > .9*merit.max() and abs(off[ids[1]]-off[k])>4:
            continue
        if (uv[i,k] < 0).any() or (uv[i,k] >= cam.size).any():
            continue
        pick.append(i)
        delta.append(off[k])
        dark.append(valley[i,k]>4. or np.max(valley[i,k-4:k+5])>8.)
    idx = np.array(pick,int)
    if not len(idx):
        return idx, normal[idx], prior[idx], np.array([],object)
    # Classify the baseline, not the yet unregistered pixels. Ignore covered samples.
    n = normal[idx]
    xy = prior[idx]+n*np.asarray(delta)[:,None]
    probe = (prior[idx,None]+n[:,None]*np.array([-2.,0.,2.])[None,:,None]).reshape(-1,2)
    owner, tied = foreground(scene,*_ray_frame(cam,probe))
    labels = []
    for (a,b,c),amb,sharp in zip(owner.reshape(-1,3),tied.reshape(-1,3),dark):
        if amb.any() or name not in (a,b,c):
            labels.append("hidden")
        elif a!=c:
            labels.append("outline" if None in (a,c) else "seam")
        elif b!=name:
            labels.append("hidden")
        else:
            labels.append("groove" if sharp else "shade")
    return idx,n,xy,np.asarray(labels,dtype=object)


def observations(patch,spec,scene,name):
    """A target may be a sparse annotation or an automatically traced image interval."""
    refs = spec["views"]
    require(isinstance(refs,dict) and refs, "请指定有名称的正交视图")
    records, stats, grooves = [], {}, []
    for label,ref in refs.items():
        fields(ref,"camera image crop traces usage weight snap_px guide")
        cam = camera(ref["camera"],scene)
        usage = ref.get("usage","fit")
        require(usage in ("fit","holdout"),"usage 取 fit 或 holdout")
        weight = positive(ref.get("weight",1.),"weight")
        art,valid,im=None,None,None
        if "guide" in ref:
            require("image" in ref,"带 guide 的视图需要原图")
            art=Artwork(load(ref),cam.size,ref["guide"])
            valid=art.interior(6)
            im=np.asarray(art.image.convert("L"),float)
        elif "image" in ref:
            im=np.asarray(load(ref,cam.size).convert("L"),float)
        counts = Counter()
        for trace in ref["traces"]:
            fields(trace,"rail span marks_px role groove_mm width_mm")
            rail = trace["rail"]
            guide = patch.guide(rail)
            role = trace.get("role","auto")
            require(role in ("auto","outline","seam","groove","shade"),"无法识别线条类型")
            if "marks_px" in trace:
                m = np.asarray(trace["marks_px"],float)
                require(m.ndim==2 and m.shape[1]==3 and 1<=len(m)<=512 and np.isfinite(m).all()
                        and np.all((m[:,0]>=0)&(m[:,0]<=1)) and np.all(np.diff(m[:,0])>0)
                        and np.all((m[:,1:]>=0)&(m[:,1:]<cam.size)),"标记应为有序的 [t,x,y]")
                require(role not in ("groove","shade"),"标记用于三维位置约束，压纹请使用曲线")
                if art is not None:
                    use=allowed(art.valid,m[:,1:])
                    counts["excluded"]+=int((~use).sum())
                    m=m[use]
                    if not len(m):
                        continue
                records.append((label,cam,rail,m[:,0],m[:,1:],None,weight,usage))
                counts["marks"] += len(m)
                continue
            require(im is not None,"自动对齐需要参考图")
            a,b = vec(trace.get("span",[0,1]),2)
            require(0<=a<b<=1,"可见区间有误")
            t = np.linspace(a,b,max(9,round((b-a)*113)))
            xy = project(cam,PchipInterpolator(patch.steps,guide)(t))
            radius = positive(ref.get("snap_px",6),"snap_px")
            require(1<=radius<=48,"搜索范围为 1 到 48 像素")
            idx,n,obs,kind = detect(cam,im,xy,radius,scene,name,valid)
            excluded=int((~allowed(valid,xy)).sum()) if valid is not None else 0
            counts["excluded"]+=excluded
            counts["unmatched"] += len(t)-len(idx)-excluded
            if role!="auto":
                kind[kind!="hidden"]=role
            counts.update(kind.tolist())
            use = np.isin(kind,["outline","seam"])
            if use.any():
                records.append((label,cam,rail,t[idx[use]],obs[use],n[use],weight,usage))
            if "groove_mm" in trace:
                # Only a continuous, visible run can become a crease. Never join across an occluder.
                sel = np.flatnonzero(kind=="groove")
                for run in np.split(sel,np.flatnonzero(np.diff(idx[sel])>1)+1):
                    if len(run)<4:
                        continue
                    src,ray = _ray_frame(cam,obs[run])
                    dist = first_depth(scene[name],src,ray)
                    if np.isfinite(dist).all():
                        path = src + dist[:,None]*ray
                        pen = dict(kind="groove", width_mm=trace["width_mm"],depth_mm=trace["groove_mm"],
                                   bezier_mm=controls(path,t[idx[run]]).tolist())
                        if usage=="fit":
                            grooves.append(pen)
        stats[label] = dict(usage=usage,classes=dict(counts))
        if art is not None:
            stats[label]["registration"]=art.info
    return records,stats,grooves


def measurement(patch, records):
    groups,worst = {},{}
    for label,cam,rail,t,obs,n,_,usage in records:
        predicted = project(cam,PchipInterpolator(patch.steps,patch.guide(rail))(t))
        d = predicted-obs
        err = np.linalg.norm(d,axis=1) if n is None else abs((d*n).sum(1))
        groups.setdefault(label,[]).extend(err)
        i=int(np.argmax(err))
        if label not in worst or err[i]>worst[label]["error_px"]:
            worst[label]=dict(rail=rail,t=float(t[i]),error_px=float(err[i]),
                              model_px=predicted[i].tolist(),target_px=obs[i].tolist(),
                              mode="point" if n is None else "normal",usage=usage)
    return {k:dict(samples=len(v),mean_px=float(np.mean(v)),max_px=float(np.max(v)),
                   worst=worst[k]) for k,v in groups.items()}


def fit(patch,spec,scene,name,limit):
    fields(spec,"kind views controls smooth preserve_view pin_ends")
    patch.frame().sample(65)
    rec,stats,grooves = observations(patch,spec,scene,name)
    m = spec.get("controls",10)
    require(type(m) is int and 4<=m<=48,"控制数需为 4 到 48")
    smooth = positive(spec.get("smooth",.045),"smooth")
    spline = BSpline(knots(m),np.eye(m),3)
    pins = spec.get("pin_ends",[False,False])
    require(isinstance(pins,list) and len(pins)==2 and all(type(x) is bool for x in pins),
            "pin_ends 需要两个布尔值")
    axes = [cam.axes[:2] for _,cam,_,_,_,_,_,usage in rec if usage=="fit"]
    require(axes or grooves,"没有匹配到可移动的轮廓或压纹", "fit",views=stats)
    if "preserve_view" in spec:
        free = basis(spec["preserve_view"])[2:]
    elif axes:
        _,s,v = np.linalg.svd(np.vstack(axes),full_matrices=True)
        free = v[:(s>1.e-7).sum()]
    else:
        free = np.eye(3)
    width = patch.upper[:,0]-patch.lower[:,0]
    require(width.min()>1.e-8,"截面宽度过小，请调整 across")
    def across(rail,t):
        z = (getattr(patch,rail)[:,0]-patch.lower[:,0])/width
        return PchipInterpolator(patch.steps,z)(t)
    def weights(t,x):
        w = spline(t)
        return np.hstack([(1-x[:,None])*w,x[:,None]*w])
    blocks, goals = [], []
    for _,cam,rail,t,obs,n,w,usage in rec:
        if usage!="fit":
            continue
        pred = project(cam,PchipInterpolator(patch.steps,patch.guide(rail))(t))
        ax = cam.axes[:2] * [[1],[-1]] @ free.T
        design = weights(t,across(rail,t))
        if n is None:
            rows = np.kron(design,ax)
            target = (obs-pred).ravel()
        else:
            rows = (design[:,:,None]*(n@ax)[:,None,:]).reshape(len(t),-1)
            target = ((obs-pred)*n).sum(1)
        blocks.append(rows*np.sqrt(w))
        goals.append(target*pitch(cam)*np.sqrt(w))
    delta = np.zeros_like(patch.v)
    if blocks:
        a = np.vstack(blocks)
        b = np.concatenate(goals)
        require(np.linalg.norm(a)>1.e-8,"该视角与保护投影冲突","fit")
        reg = np.kron(np.eye(2),np.diff(np.eye(m),2,axis=0))*np.sqrt(smooth)*(m/6)**1.5
        # Do not let the global return-to-rest term overpower a handful of landmarks.
        active = np.count_nonzero(np.linalg.norm(a,axis=1)>1.e-8)
        rest = .035*np.clip(active/(2*m),.10,1.)
        lhs = np.kron(reg.T@reg+rest*np.eye(2*m),np.eye(len(free)))
        keep = np.ones((2,m,len(free)),bool)
        if pins[0]:
            keep[:,0] = False
        if pins[1]:
            keep[:,-1] = False
        keep = keep.ravel()
        lhs,a = lhs[np.ix_(keep,keep)],a[:,keep]
        # Robust residuals suppress occasional jumps to adjacent drawn strokes.
        coef = np.zeros(a.shape[1])
        for _ in range(5):
            w = np.minimum(1., .75/np.maximum(abs(a@coef-b),1.e-9))
            coef = np.linalg.solve(lhs+(a.T*w)@a, a.T@(w*b))
        t = np.clip(patch.t,0,1)
        low = PchipInterpolator(patch.steps,patch.lower[:,0])(t)
        x = np.clip((patch.local[:,0]-low)/PchipInterpolator(patch.steps,width)(t),0,1)
        full = np.zeros(len(keep))
        full[keep] = coef
        delta = weights(t,x) @ full.reshape(-1,len(free)) @ free
    for pen in grooves:
        d,_ = stroke(patch,pen)
        if "preserve_view" in spec:
            d = d@free.T@free
        delta += d
    if grooves:
        for end,pin in zip((patch.t,1.-patch.t),pins):
            if pin:
                delta[end<=1.e-8] = 0.
    delta *= min(1.,limit/max(1.e-8,np.linalg.norm(delta,axis=1).max()))
    return delta,dict(views=stats,before=measurement(patch,rec),grooves=len(grooves)),rec


def evaluate(part,region,records):
    return measurement(Patch(part,region).frame().sample(65),records)
