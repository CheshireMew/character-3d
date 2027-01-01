"""Whole-lock brush loads for the back view of a Form3D hair drawing."""
from dataclasses import dataclass,replace
from pathlib import Path
import json

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.ndimage import gaussian_filter1d

from .hair.geometry import arc, ease, length, unit
from .hair_boundaries import chain, PROFILE
from .validation import require
from . import rods
from .line_fitting import comb_neighbors, settle, follicle, line_contacts, shape_limits, line_check, prepare, viewer


@dataclass
class Stroke:
    key: str
    path: np.ndarray
    half: np.ndarray
    priority: int
    palette: str


def measure(spec):
    source = json.loads(Path(spec['source']).read_text(encoding='utf-8-sig'))
    require(source['format']==PROFILE,'需要原画的 Form3D 发束中心线和半宽表')
    return next(v['locks'] for v in source['views'] if v['id']=='B')


def assignments(spec,cuts):
    for i,c in enumerate(cuts):
        if c.group=='back':
            table = spec['crown'] if c.polar<5 else spec['mapping']
            yield i,table[c.name][int(c.mirror<0)]
        if c.group=='nape':
            ref = spec['nape'][int(c.name[6:])]
            if ref:
                yield i,ref


def trace(locks, key):
    """Trace the ancestry of a partially visible lock up to its parent."""
    row = locks[key]
    p = chain(row['d'])
    if row.get('parent'):
        up = chain(locks[row['parent']]['d'])
        index = length(up-p[0]).argmin()
        if length(up[index]-p[0])<14:
            return np.r_[up[:index],p], index
    return p,0


def lift(spec, locks, key, head, lock, cut):
    """Lift the original brush stroke around the fitted back of the head.
    Depth is not observable in a single drawing. Use the drawing's layer
    order, strand attachment and cut length to resolve that coordinate.
    """
    row = locks[key]
    path,join = trace(locks,key)
    u = arc(path)
    w = np.array(row['widths'])*row['width_scale']
    t = np.linspace(0.,1.,161)
    pos = np.stack([np.interp(t,u,p) for p in path.T],1)
    rel = (t-u[join])/(1.-u[join])
    half = PchipInterpolator(np.linspace(0,1,len(w)),w)(np.clip(rel,0.,1.))
    if join:
        half[rel<0] = 5.*ease(t[rel<0]/u[join])[:,None]
    # Pixel normals are [dy, -dx]. Preserve distinct left and right widths.
    norm = unit(np.gradient(pos,axis=0))[:,::-1]*[1.,-1.]
    scale = np.array(spec['px_per_mm'])
    half *= length(norm/scale)[:,None]
    x,z = ((np.array(spec['root_px'])-pos)/scale).T
    priority = row['priority']
    loft = np.interp(priority,[0,22,35,42,51,57,60],[5,11,20,23,28,33,42])
    rx,ry,rz = head['radii']
    # The hem rolls softly under. Above it the outer layer stands proud
    # of the skull, including the narrow flyaways near the silhouette.
    z = np.minimum(z,rz+4.)
    q = 1.-(x/(rx+loft+12.))**2-(np.maximum(z,0.)/(rz+10.))**2
    y = (ry+loft)*np.sqrt(.5*(q+np.hypot(q,.085))+.045)
    y -= ease((-z-63)/98)*np.minimum(48.,y*.45)
    # The long outward sweeps cross in front of the temple curls in
    # the original back view. Keep the sweep on their rear-facing side.
    if key in spec['over_side']:
        y = np.hypot(y, spec['over_side'][key]*ease((np.abs(x)-72.)/54.))
    p = np.stack([x,y,z],axis=1)
    pins = lock.points[:2]
    # Discard an invisible lead-in where the artist has extrapolated the
    # stroke all the way to a common centre beyond this hair's real root.
    start = int(length(p[:55]-pins[0]).argmin())
    # Hidden portions in the drawing can run back up to the common part.
    # Stop at the first outward section reachable from this follicle.
    if cut.polar>8:
        outward = np.flatnonzero((p[:75,0]*np.sign(pins[0,0])>=.93*abs(pins[0,0]))
                                 & (p[:75,2]<=pins[0,2]+2.))
        if len(outward):
            start = max(start,int(outward[0]))
    p,half = p[start:],half[start:]
    join_len = length(p[0]-pins[0])
    prefix = max(2,int(join_len/2.))
    q = np.linspace(0.,1.,prefix,endpoint=False)[:,None]
    neck = pins[:1] + (p[0]-pins[0])*q
    p = np.r_[neck,p]
    half = np.r_[q*half[:1],half]
    d = arc(p)
    v = np.linspace(0,1,145)
    def uniform(table):
        return np.stack([np.interp(v,d,column) for column in table.T],1)
    p, half = uniform(p),uniform(half)
    p = gaussian_filter1d(p,4.5,axis=0,mode='nearest')
    p += (pins[0]-p[0])*(1.-ease(v/.36))[:,None]
    # Scale available vertical drop instead of changing the strand length.
    # The remaining arc is solved with pinned rods and contact forces.
    spare = max(0.,cut.mm-length(np.diff(p,axis=0)).sum())
    # Take up excess travel in depth before adjusting the vertical drop.
    # This also keeps the nape gathered under the overlapping top layer.
    floor = 6.+ry*np.sqrt(np.maximum(0.,1.-(p[:,0]/rx)**2-(p[:,2]/rz)**2))
    p[:,1] += min(10.,spare*.20)*ease(v/.42)
    inward = min(85.,spare*1.24)*ease((v-.67)/.34)
    p[:,1] -= np.minimum(inward,np.maximum(0.,p[:,1]-floor))
    p[:,1] = gaussian_filter1d(p[:,1],3.,mode='nearest')
    p[:,1] += (pins[0,1]-p[0,1])*(1.-ease(v/.22))
    lo,hi=.55,1.55
    for _ in range(13):
        k = (lo+hi)/2.
        track = p.copy()
        track[:,2] += (k-1.)*(p[:,2]-p[0,2])
        track[:,1] += .21*(k-1.)*(p[:,1]-p[0,1])
        if length(np.diff(track,axis=0)).sum()>cut.mm:
            hi=k
        else:
            lo=k
    d = arc(track)
    s = np.linspace(0,1,len(lock.points))
    def sample(table):
        return np.stack([np.interp(s,d,column) for column in table.T],1)
    return Stroke(key,sample(track),sample(half),priority,row['palette'])


def protected_contacts(locks, indices, fixed):
    """Unedited hair participates in contact and cannot be displaced."""
    scene = fixed.copy()
    def probe(_,points,gap,stiffness=.0015):
        scene[indices] = points
        forces,stats = line_contacts(locks,scene,gap,stiffness)
        def react(q):
            scene[indices] = q
            cost,grad = forces(scene)
            return cost,grad[indices]
        return react,stats
    return probe


def mount(stroke,previous,cut,row,s):
    """Join a hidden stem to the visible brush stroke without a reversal."""
    curve = stroke.path.copy()
    if cut.group=='nape':
        # These strokes enter view below another layer. Retain their natural
        # depth, and measure the sideways return from the exposed part only.
        start = .40 if row['zone']=='nape' else .25
        weight = ease((s-start+.17)/.55)
        expose = ease((s-.38)/.55)
        delta = np.clip(previous[25,0]-curve[25,0],-17.,17.)
        curve[:,0] += delta*(1.-.54*expose)
        curve[:,1] = previous[:,1]+.35*(curve[:,1]-previous[:,1])
        curve[:,2] = previous[:,2]
        curve = previous + weight[:,None]*(curve-previous)
        if row['zone']=='nape':
            # The short blue hem sits under the long overhanging strokes.
            cover = ease((-curve[:,2]-4.)/94.)
            tuck = 20.*cover+15.*ease((s-.67)/.31)
            curve[:,1] -= np.minimum(tuck, np.maximum(0.,curve[:,1]-12.))
            # Edge pieces in the atlas emerge from under a much longer
            # adjoining curl. Turn back under the hem as it leaves view.
            outer = ease((abs(previous[26,0])-85.)/26.)
            finish = ease((s-.68)/.32)
            curve[:,0] += (previous[:,0]-curve[:,0])*.82*finish*outer
            curve[:,2] += (7.+13.*outer)*finish
            curve[:,1] -= (7.+5.*outer)*finish
            if stroke.key in ('B41','B62'):
                # These small undercurls sit behind the long temple curl.
                # Keep the part hidden by it close to the original fall.
                curve = previous+.24*(curve-previous)
    else:
        # Align the crest with the primary sweep rather than bending back
        # to a shared 2D part. Below it, keep the traced turns intact.
        crest = min(27,max(19,int(np.argmax(abs(curve[:31,0])))))
        x = curve[:,0]
        first = previous[0,0]
        dx = x[crest]-first
        v = s[:crest]/s[crest]
        tangent = (x[crest+1]-x[crest-1])*.5*crest
        end = np.sign(dx)*np.clip(np.sign(dx)*tangent,0.,abs(dx)*1.15)
        x[:crest] = first+dx*ease(v)+1.54*dx*v*(1-v)**2-end*v*v*(1-v)
        x[:] = gaussian_filter1d(x,1.3,mode='nearest')
        curve[:,1:] += (previous[:,1:]-curve[:,1:])*(.27+.53*(1.-ease(s/.48)))[:,None]
        # The central outer strokes continue across the lower locks in
        # the drawing. Avoid consuming their length inside the short hem.
        if row['zone']=='back':
            y = (117.+(stroke.priority-39)*1.85)*np.sqrt(np.maximum(0.,1.-(x/153.)**2))
            curve[:,1] += np.maximum(0.,y-curve[:,1])*ease((s-.46)/.28)
        # A continuous launch tangent prevents a reversal where the
        # direction at the skull differs from the painted part.
        j = 19
        start = previous[0]
        d = cut.mm*s[j]
        c1 = start+unit(previous[1]-start)*d*.37
        c2 = curve[j]-unit(curve[j+1]-curve[j-1])*d*.32
        a = (s[:j]/s[j])[:,None]
        curve[:j] = start*(1-a)**3 + 3*c1*a*(1-a)**2 + 3*c2*a*a*(1-a) + curve[j]*a**3
        curve = gaussian_filter1d(curve,1.05,axis=0,mode='nearest')
        curve[:,2] += (previous[:,2]-curve[:,2])*(1.-ease((s-.09)/.24))
        curve[:2] = previous[:2]
    return curve


def guides(spec,cfg,cuts,head,locks,old):
    rows = measure(spec)
    ids = list(assignments(spec,cuts))
    strokes = [lift(spec,rows,key,head,locks[i],cuts[i]) for i,key in ids]
    ix = np.array([i for i,key in ids])
    material = cfg['material']
    moving = [locks[i] for i in ix]
    b = rods.Bundle(moving,material,cfg['gravity'])
    s = b.s
    natural = old[0,ix]
    aim = np.stack([mount(stroke,old[2,i],cuts[i],rows[stroke.key],s[0])
                    for i,stroke in zip(ix,strokes)])
    rest = np.stack([l.points for l in moving])
    # Each broad original lock bends along its entire visible trajectory.
    # Transport the first comb stroke to neighbours in material frames.
    comb = natural + spec['comb']*(aim-natural)
    comb,linked = comb_neighbors(moving,natural,comb,material)
    pull = (.05+.95*ease(s/.21))/17.**4
    gap = cfg['spacing_mm']
    brushed,one = settle(b,natural,rest,comb,pull,head,gap,
                         contacts=protected_contacts(locks,ix,old[1]))
    one['neighbor_transfers'] = linked
    bend = (aim-comb)*ease((s-.18)/.24)[...,None]
    for n,i in enumerate(ix):
        if rows[strokes[n].key]['zone']=='nape':
            bend[n] += (old[2,i]-old[1,i])*(.7*ease((s[n]-.64)/.29))[:,None]
    full,two = settle(b,brushed,rest+bend,aim,(.06+.94*ease(s/.24))/14.0**4,head,gap,
                      True,200,contacts=protected_contacts(locks,ix,old[2]))
    return ix,strokes,b,np.stack([natural,brushed,full]),[one,two],bend


def brush_frames(head,b,phases):
    """Transport the drawing's width direction with gradual material twist."""
    axes = []
    rolls = []
    for k,p in enumerate(phases):
        t = unit(np.gradient(p,axis=1))
        # Surface frame at the crown, original projected normal lower down.
        radial = unit(p/(np.array(head['radii'])**2))
        blend = (.0,.47,.84)[k]*ease(b.s/.53)
        out = radial*(1-blend[...,None])+np.array([0.,1.,0.])*blend[...,None]
        ref = unit(np.cross(out,t))
        bases = [replace(l,points=q).frames() for l,q in zip(b.locks,p)]
        w,n = np.stack(bases).transpose(1,0,2,3)
        angle = np.unwrap(np.arctan2((ref*n).sum(-1),(ref*w).sum(-1)),axis=-1)
        phi = b.twist(np.degrees(angle)*ease(b.s/.24),19.) if k else np.zeros_like(b.s)
        co,si = np.cos(np.radians(phi))[...,None],np.sin(np.radians(phi))[...,None]
        axes.append(np.stack([w*co+n*si,n*co-w*si,t],axis=1))
        rolls.append(phi)
    return np.array(axes),np.array(rolls)


def fill(cfg,head,cuts,old,ix,strokes,b,phases,bend):
    """Keep all established roots. Add extra rods across broad locks only."""
    from collections import Counter
    frames,roll = brush_frames(head,b,phases)
    rng = np.random.default_rng(327)
    samples = cfg['samples']
    radius = old.shape[2]//2
    main = old.copy()
    main[:,ix,radius] = phases
    if not radius:
        return main, np.empty((3,0,samples,3)), np.empty(0,dtype=int), roll
    multiplicity = Counter(st.key for st in strokes)
    work,details,extra_owners = [],[],[]
    for i,(owner,stroke) in enumerate(zip(ix,strokes)):
        cut = cuts[owner]
        width = np.max(stroke.half.sum(1))
        spacing = .68 if stroke.priority>=38 else 1.24
        step = max(1,int(np.round(width/(2*radius*spacing*multiplicity[stroke.key]))))
        for lane in range(-radius*step,radius*step+1):
            if not lane:
                continue
            u = lane/(radius*step)
            if lane%step==0:
                slot = radius + lane//step
                old_p = old[0,owner,slot]
                mm = length(np.diff(old_p,axis=0)).sum()
                line = old_p[0]+np.arange(samples)[:,None]*(old_p[1]-old_p[0])
                child = replace(b.locks[i],points=line)
                extra = -1
            else:
                slot = -1
                extra = len(extra_owners)
                extra_owners.append(owner)
                mm = cut.mm - 4*u*u + rng.uniform(-3.,3.)
                root = replace(cut,az=cut.az+np.degrees(u*cut.spread/112.),
                               polar=cut.polar+rng.uniform(-1.6,1.6),mm=mm)
                pieces,seed = follicle(head,[root],samples)
                child,old_p = pieces[0],seed[0]
            work.append((child,old_p))
            details.append((i,slot,extra,u,rng.uniform(-1.55,1.55),mm-cut.mm))
    extras = np.empty((3,len(extra_owners),samples,3))
    half = np.stack([a.half for a in strokes])
    # The end of each original stroke stays pointed even for the broadest
    # locks. The fall stage is independent of the final silhouette.
    for first in range(0,len(work),192):
        subset = slice(first,first+192)
        part = work[subset]
        i,slot,ext,u,dz,delta = np.asarray(details[subset]).T
        i,slot,ext = i.astype(int),slot.astype(int),ext.astype(int)
        added = ext>=0
        bundle = rods.Bundle([e[0] for e in part],cfg['material'],cfg['gravity'])
        rest = np.stack([a[0].points for a in part])
        s = bundle.s
        seed = np.stack([e[1] for e in part])
        neutral = np.array([cuts[j].spread for j in ix[i]])[:,None]*(.25+.75*ease(s/.32))
        measured = half[i,:,(u<0).astype(int)]
        measured = np.maximum(measured,neutral*(1.-ease((s-.33)/.42)))
        ratio = bundle.ds.sum(1)/b.ds[i].sum(1)
        for k in range(3):
            center = phases[k,i]
            w,n,t = frames[k,i].transpose(1,0,2,3)
            mix = (0.,.56,1.)[k]*ease(s/.20)
            width = (1.-mix)*neutral+mix*measured
            # A shallow convex cross section places the middle filaments
            # above the edges, while all remain individual line rods.
            bulge = dz[:,None]+mix*width*.15*(1.-u[:,None]**2)
            goal = center + w*(width*u[:,None])[...,None]+n*bulge[...,None]
            goal += t*(s*delta[:,None])[...,None]
            if k:
                seed = seed + center-phases[k-1,i]
            natural = rest if k<2 else rest + bend[i]*ratio[:,None,None]
            kcomb = (.10+.90*ease(s/.23))/(21.,14.,10.5)[k]**4
            q = bundle.solve(seed,natural,goal,kcomb,head,*shape_limits(bundle,k==2),iterations=95)
            if k==0:
                q[~added] = seed[~added]
            main[k,ix[i[~added]],slot[~added]] = q[~added]
            extras[k,ext[added]] = q[added]
            seed = q
    return main,extras,np.array(extra_owners,dtype=int),roll


def write(data,source,ix,strokes,counts,main,extras,owners,roll,check):
    angles = source['guide_roll_deg'].copy()
    angles[:,ix] = roll
    labels = np.full(main.shape[1],'',dtype='U4')
    labels[ix] = [s.key for s in strokes]
    palette = np.full(main.shape[1],'',dtype='U8')
    palette[ix] = [s.palette for s in strokes]
    contacts = [json.loads(str(source['contacts']))[0],*counts]
    same = {k:source[k] for k in ('stages','head','origin_mm','radii_mm','guides','groups')}
    np.savez(data,**same,xyz_mm=main,extra_xyz_mm=extras,extra_owners=owners,
             guide_roll_deg=angles,back_ids=labels,back_palette=palette,contacts=json.dumps(contacts),
             checks=json.dumps(check),view_deg=180)
    viewer(data,data.with_suffix('.html'))


def run(q):
    from threadpoolctl import threadpool_limits
    from .strand_cards import read_plan
    task = read_plan(q['plan'])
    data = Path(q['out'])
    require(data.suffix.lower()=='.npz' and not data.exists() and not data.with_suffix('.html').exists(),
            '请为修改后的发线数据和预览指定新的 .npz 文件名')
    cfg,pattern,_,shape,head,cuts = prepare(task['plan'])
    locks,_ = follicle(head,cuts,cfg['samples'])
    with np.load(task['source']) as source, threadpool_limits(limits=1):
        old = source['xyz_mm']
        expected = [f'{c.name}.{i}' for i,c in enumerate(cuts)]
        require(expected==source['guides'].tolist() and str(source['head'])==pattern['head']
                and np.allclose(source['radii_mm'],shape.radii)
                and np.allclose(source['origin_mm'],shape.center),'头模或发束与原方案不符')
        mid = old.shape[2]//2
        require(old.shape==(3,len(cuts),cfg.get('bristles',1),cfg['samples'],3)
                and np.allclose(old[0,:,mid,:2],np.stack([l.points[:2] for l in locks])),
                '请使用同一份原始发根和发长')
        ix,strokes,b,phases,counts,bend = guides(task['rear'],cfg,cuts,head,locks,old[:,:,mid])
        main,extras,owners,roll = fill(cfg,head,cuts,old,ix,strokes,b,phases,bend)
        combined = np.concatenate([main.reshape(3,-1,cfg['samples'],3),extras],axis=1)
        check = line_check(head,combined[:,:,None])
        data.parent.mkdir(parents=True,exist_ok=True)
        write(data,source,ix,strokes,counts,main,extras,owners,roll,check)
    return dict(data=str(data),preview=str(data.with_suffix('.html')),guides=len(cuts),
                lines=combined.shape[1],edited=len(ix),checks=check,guide_contacts=counts)
