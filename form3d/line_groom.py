"""Whole-head line groom. No hair mesh or posed input curves are required."""
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from scripts.hairlab.geometry import Lock, ease, length, scalp, unit
from . import rods
from .contacts import line_contacts
from .geometry import require
from .strand_cards import Drawing, Scalp, constrain, head_geometry, read_plan


@dataclass
class Cut:
    name: str
    group: str
    az: float
    polar: float
    mm: float
    spread: float
    mirror: int = 1


def haircut(cfg, pattern):
    """Cut lengths and root positions are inputs, independent of the final pose."""
    cuts = []
    for row in pattern['locks']:
        group, name = row['region'],row['name']
        az, polar, mm = cfg['cut'][group][name]
        width = 4.5 if row.get('lines',17)<14 else 9.
        cuts.append(Cut(name,group,az,polar,mm,width))
        if row.get('mirror', pattern['regions'][group].get('mirror',False)):
            cuts.append(Cut(name,group,-az,polar+.65,mm+1.3,width,-1))
    # Short layers grow below the crown. Vary the cut with the latitude
    # of the follicle so the nape ends sit close to the jaw.
    for i in range(36):
        az = 72+216*(i+.5)/36
        polar = 38+13*(i%3)+6*np.sin(2.40*i)
        mm = 360-2.*polar + 5*np.sin(i*1.57)
        cuts.append(Cut('lining%02d'%i,'nape',az,polar,mm,9))
    for i in range(9):
        az = (i-4)*10.2
        polar = 41+4*np.cos(2.4*i)
        cuts.append(Cut('base%d'%i,'fringe',az,polar,220-2*polar+3*np.cos(i),7.5))
    # At the whorl, roots sit close to the part, fanning into separate
    # long upper layers. They share brush cues with their lower layers.
    for i,(group,name,az,mm) in enumerate(cfg['crown']):
        side = -1 if group=='front' else 1
        polar = 2.4 + 1.5*(i%2)
        cuts.append(Cut(name,group,az,polar,mm,10,side))
        if group!='fringe':
            cuts.append(Cut(name,group,-az,polar+.34,mm+1.,10,-side))
    return cuts


def follicle(head, cuts, steps):
    theta = np.radians([c.az for c in cuts])
    polar = np.radians([c.polar for c in cuts])
    r = head['radii']
    a = np.stack([np.sin(theta),-np.cos(theta),np.zeros_like(theta)],1)
    up = np.array([0.,0.,1.])
    root = scalp(head,np.degrees(theta),np.degrees(polar),lift=.55)
    normal = unit(root/(r*r))
    tangent = unit(r*(a*np.cos(polar[:,None])-up*np.sin(polar[:,None])))
    axis = unit(np.cross(up,a))
    # Only the root and launch direction are fixed. Gravity is applied to
    # the rest of the chain in rods.Bundle; this sweep is its feasible seed.
    launch = unit(tangent+(.23+.04*np.cos(theta*5))[:,None]*normal)
    ds = np.array([c.mm for c in cuts])[:,None]/(steps-1)
    p = np.empty((len(cuts),steps,3))
    p[:,0],p[:,1] = root,root+launch*ds
    for j in range(2,steps):
        p[:,j] = constrain(p[:,j-1],-up,ds,r)
    straight = root[:,None]+launch[:,None]*ds[:,None]*np.arange(steps)[None,:,None]
    locks = [Lock(f'{c.group}.{c.name}.{i}',c.group,x,np.zeros((steps,4)),w)
             for i,(c,x,w) in enumerate(zip(cuts,straight,axis))]
    return locks,p


def signals(cuts, cfg, pattern, head):
    """One comb direction, one tip heading and one twist cue per region.
    Never feed the traced curves or their arclength to the rod solver.
    """
    drawing = Drawing(pattern)
    entries = {(a['region'],a['name']):a for a in pattern['locks']}
    result = []
    for i, cut in enumerate(cuts):
        az = np.radians(cut.az)
        region = cut.group
        lift, span = cfg['brush'][region]
        desc = entries.get((region,cut.name))
        if desc is None:
            rad = np.radians(93+8*np.sin(i*2.4) if region=='nape' else 22)
            result.append((az,.24*np.sin(i*2.4),lift,rad,span,8*np.sin(i*2.4),.0))
            continue
        section = pattern['regions'][region]
        a,b = (drawing.trace(x) for x in desc['edges'])
        centre = (a+b)*.5
        x,y = ((centre-section['origin'])*section['mm']).T
        v = np.mean(x[52:79])
        # The root cut disambiguates projected left/right and near/far sides.
        sign = cut.mirror
        if region=='side':
            goal = np.pi/2+np.arcsin(np.clip(v/(head['radii'][1]+lift),-.92,.92))
        elif region=='back':
            goal = np.pi+np.arcsin(np.clip(v/(head['radii'][0]+lift),-.95,.95))
        else:
            goal = np.arcsin(np.clip(v/(head['radii'][0]+lift),-.97,.97))
        delta = np.arctan2(np.sin(sign*goal-az),np.cos(sign*goal-az))
        heading = az+.84*np.clip(delta,-.62,.62)
        dx,dy = np.mean(x[-4:])-np.mean(x[93:98]),np.mean(y[-4:])-np.mean(y[93:98])
        tilt = np.arctan2(dx, max(.1,dy))
        # Tangential turns sweep across the forehead. The back hem and
        # flanking loops have a larger inward component around the neck.
        sweep = sign*np.clip(tilt*1.03,-1.42,1.42)
        if region=='front' and cut.name in cfg['temple']:
            # The front drawing has no depth. Sweep the lock back toward
            # the temple so the curled tip turns beside the cheek.
            extra,turn,span_scale = cfg['temple'][cut.name]
            heading -= sign*np.radians(extra)
            sweep = sign*np.radians(turn)
            span *= span_scale
            lift -= 4.
        if region=='side' and cut.name in ('long','lobe','fall'):
            sweep = -.99*sign
        if region=='fringe':
            sweep = sign*np.sign(dx)*max(abs(sweep),1.05)
        angle = cfg['angles'][region][cut.name]
        bias = desc.get('layer',0)
        sweep_delta = np.clip((np.mean(x[86:95])-np.mean(x[50:60]))/95.,-.6,.6)*sign
        roll = sign*np.clip(.50*np.degrees(tilt),-31,31)
        # A long diagonal sweep starts higher than a short cheek hook.
        span *= np.clip(.72+abs(dx)*.008,.79,1.44)
        result.append((heading,sweep,lift+.51*bias,np.deg2rad(angle),span,roll,sweep_delta))
    return np.array(result).T


def sideways(angle):
    return np.stack([np.sin(angle),-np.cos(angle),np.zeros_like(angle)],axis=-1)


def shape_limits(bundle, curled):
    # No abrupt corners in the long part of a hair. Only the distal region
    # has a deliberately tighter turning radius in the last pass.
    s = bundle.s
    pad = .37+ease(s/.21)*.82
    radius = .022 + .012*(1.-ease(s/.15))
    if curled:
        radius += .042*ease((s-.59)/.25)
    return pad, radius


def settle(bundle, seed, rest, goal, spring, head, gap, curled=False, steps=140,
           contacts=line_contacts):
    pad,radius = shape_limits(bundle,curled)
    q = bundle.solve(seed,rest,goal,spring,head,pad,radius,iterations=steps)
    applied = 0
    # Leave a small working margin for the changing closest locations
    # on two rods, then re-evaluate against the actual spacing policy.
    for stiffness in (.0015,.003,.007,.015,.03,.03,.03,.03):
        contact,info = contacts(bundle.locks,q,gap+.14,stiffness)
        if info['shortfall_mm']<.065:
            break
        applied += info['active']
        q = bundle.solve(q,rest,goal,spring,head,pad,radius,contact,iterations=70)
    # Finish like a local rod edit. Refresh both witnesses after each
    # correction, preventing distant ends from sweeping into other locks.
    final = contacts(bundle.locks,q,gap)[1]
    for _ in range(8):
        if not final['active']:
            break
        applied += final['active']
        contact,_ = contacts(bundle.locks,q,gap+.15,.09)
        q = bundle.solve(q,q,q,np.full_like(bundle.s,1./9**4),head,pad,radius,
                         contact,iterations=100)
        final = contacts(bundle.locks,q,gap)[1]
    require(not final['active'], '发束间距尚未满足分区约束', 'constraint', **final)
    return q,dict(final, corrections=applied)


def comb_neighbors(locks, natural, comb, material):
    """Transfer a fraction of the brush stroke across adjacent locks.
    Form3D follow uses the local material frame and the fixed-length
    rod equilibrium. Only the target load is changed, never the root.
    """
    result = comb.copy()
    old = [replace(lock,points=p) for lock,p in zip(locks,natural)]
    n = len(old)
    dist = length(natural[:,None,15:31]-natural[None,:,15:31]).mean(2)
    groups = np.array([l.group for l in old])
    dist[groups[:,None]!=groups[None,:]] = np.inf
    dist[np.arange(n),np.arange(n)] = np.inf
    used = 0
    for j,i in enumerate(np.argmin(dist,axis=1)):
        weight = .31*np.exp(-.5*(dist[j,i]/24.)**2)
        if weight<.06:
            continue
        driver = replace(old[i],points=comb[i])
        follower = rods.follow(old[j],old[i],driver,weight,None,material)
        result[j] += follower.points-natural[j]-weight*(comb[j]-natural[j])
        used += 1
    return result,used


def guide_pass(cfg, pattern, head, cuts):
    locks,seed = follicle(head,cuts,cfg['samples'])
    b = rods.Bundle(locks,cfg['material'],cfg['gravity'])
    s = b.s
    gap = cfg['spacing_mm']
    rest = np.stack([l.points for l in locks])
    natural,h0 = settle(b, seed, rest, rest, np.zeros_like(s), head, gap)
    # The reference drawing is first read *after* natural equilibrium.
    az,sweep,loft,ang,span,roll,shift = signals(cuts,cfg,pattern,head)
    initial = np.radians([c.az for c in cuts])[:,None]
    angle = initial + (az[:,None]-initial)*ease((s-.04)/.53)
    angle += .37*shift[:,None]*ease((s-.44)/.45)
    out = sideways(angle)
    radius = length(natural[:,:,:2]) + loft[:,None]*ease(s/.63)
    comb = out * radius[...,None]
    comb[:,:,2] = natural[:,:,2] + loft[:,None]*(.68+.30*s)*ease(s/.29)
    comb,neighbors = comb_neighbors(locks,natural,comb,cfg['material'])
    # Distributed brush springs. Release the free ends to gravity.
    pull = ease(s/.24)*(1.-.98*ease((s-.74)/.25))/26.**4
    brushed,h1 = settle(b, natural, rest, comb, pull, head, gap)
    h1['neighbor_transfers'] = neighbors
    roll1 = b.twist(.52*roll[:,None]*ease(s/.80), 42.)
    # Prescribe an intrinsic bend over the end interval only. The rest
    # shape remains straight through the long free section of each lock.
    cut = b.ds.sum(1)
    u = np.clip(1.-(1.-.5*(s[:,1:]+s[:,:-1]))*cut[:,None]/span[:,None],0.,1.)
    amount = ang[:,None]*(.52*ease(u)+.48*u)
    inward = -sideways(angle[:,-1])
    across = sideways(angle[:,-1]+np.pi/2)
    direction = np.cos(sweep[:,None])*inward+np.sin(sweep[:,None])*across
    target = direction[:,None]*np.sin(amount)[...,None]
    target[:,:,2] = -np.cos(amount)
    offset = np.zeros_like(rest)
    offset[:,1:] = np.cumsum((target+[0.,0.,1.])*b.ds[...,None],axis=1)
    # A curling brush holds the lower section as it is turned. Preserve
    # the previous sweep higher up rather than reinterpreting every ink edge.
    tail = ease((s-.54)/.32)
    k = pull*(1.-tail)+tail/21.**4
    goal = comb*(1.-tail[...,None])+(brushed+offset)*tail[...,None]
    curled,h2 = settle(b, brushed, rest+offset, goal, k, head, gap, True, 200)
    roll2 = b.twist(roll1+roll[:,None]*ease((s-.48)/.48),32.)
    return b,[natural,brushed,curled],[np.zeros_like(s),roll1,roll2],[h0,h1,h2],offset


def prepare(plan):
    cfg = read_plan(plan)
    pattern = read_plan(cfg['pattern'])
    pattern['head'] = cfg.get('head',pattern['head'])
    face = head_geometry(pattern['head'])[0]
    shape = Scalp.fit(face)
    head = dict(center=np.zeros(3),radii=shape.radii)
    return cfg,pattern,face,shape,head,haircut(cfg,pattern)


def fiber_pass(cfg, head, cuts, b, stages, rolls, offset):
    """Each secondary hair has a distinct pin, length and elastic solve.
    The main guides carry inter-lock contacts. Intra-lock filaments receive
    soft cohesion in their parent's transported frame and clear the scalp.
    """
    total, samples = b.size
    lanes = cfg['bristles']
    require(lanes >= 3 and lanes % 2 == 1, '每束需要奇数根发线，中心为主导线')
    mid = lanes//2
    coords = np.empty((3,total,lanes,samples,3))
    coords[:,:,mid] = np.asarray(stages)
    frames = np.empty((3,total,3,samples,3))
    for k,(x,angles) in enumerate(zip(stages,rolls)):
        for i,(parent,points,roll) in enumerate(zip(b.locks,x,angles)):
            profile = parent.profile.copy()
            profile[:,3] = roll
            w,n = replace(parent,points=points,profile=profile).frames()
            frames[k,i] = w,n,unit(np.gradient(points,axis=0))

    rng = np.random.default_rng(712)
    fine, meta = [], []
    for i,c in enumerate(cuts):
        lean = rng.uniform(-3.,3.)
        for lane in range(lanes):
            if lane == mid:
                continue
            u = (lane-mid+rng.uniform(-.15,.15))/mid
            depth = rng.uniform(-1.,1.)
            az = c.az + np.degrees(u*c.spread/112.)
            polar = c.polar + depth*1.65
            delta = lean*u + rng.normal(0.,2.7) - 5.5*u**2
            fine.append(replace(c,az=az,polar=polar,mm=c.mm+delta))
            meta.append((i,lane,u*c.spread,depth*2.8,delta))

    for first in range(0,len(fine),192):
        subset = slice(first,first+192)
        idx,lane,width,thick,delta = np.array(meta[subset]).T
        idx,lane = idx.astype(int),lane.astype(int)
        locks,seed = follicle(head,fine[subset],samples)
        bundle = rods.Bundle(locks,cfg['material'],cfg['gravity'])
        rest = np.stack([l.points for l in locks])
        s = bundle.s
        ratio = bundle.ds.sum(1)/b.ds[idx].sum(1)
        lining = np.array([cuts[i].group=='nape' for i in idx])[:,None]
        for k in range(3):
            w,n,t = frames[k,idx].transpose(1,0,2,3)
            center = stages[k][idx]
            # Transport across the scalp, open at the shoulder of the
            # lock and gather into soft points at the curled ends.
            squeeze = np.where(lining,(.05,.22,.36)[k],(.05,.43,.80)[k])
            spread = 1.-squeeze*ease((s-.49)/.50)
            spread *= .26+.74*ease(s/.31)
            if k:
                spread *= 1.+.15*ease(s/.25)*(1.-ease((s-.42)/.49))
            cross = width[:,None,None]*w + thick[:,None,None]*n
            goal = center + cross*spread[...,None] + (s*delta[:,None])[...,None]*t
            stiffness = (.07+.93*ease(s/.26))/(21.,15.,13.)[k]**4
            natural = rest
            if k:
                seed = seed + center - stages[k-1][idx]
            if k == 2:
                natural = rest + offset[idx]*ratio[:,None,None]
            seed = bundle.solve(seed,natural,goal,stiffness,head,
                                *shape_limits(bundle,k==2),iterations=85)
            coords[k,idx,lane] = seed
    return coords


def line_check(head, xyz):
    """Closest point over the full length of every span, including between knots."""
    p = (xyz-head['center'])/head['radii']
    a = p[...,:-1,:]
    d = np.diff(p,axis=-2)
    u = np.clip(-np.sum(a*d,axis=-1)/np.sum(d*d,axis=-1),0.,1.)
    nearest = length(a+u[...,None]*d)
    gap = float((nearest.min()-1.)*min(head['radii']))
    links = np.diff(xyz,axis=-2)
    ds = length(links)
    drift = length(xyz[...,0,:]-xyz[:1,...,0,:]).max()
    stretch = np.max(np.abs(ds.sum(-1)-ds[:1].sum(-1)))
    angle = np.degrees(2.*np.arcsin(np.clip(.5*length(np.diff(unit(links),axis=-2)),0.,1.)))
    require(gap>=0 and np.isfinite(xyz).all(), '发线穿入头皮或含有无效坐标')
    require(drift<1e-5 and stretch<1e-4, '发根或发长在阶段之间发生了漂移')
    return dict(min_scalp_gap_mm=gap,root_shift_mm=float(drift),length_change_mm=float(stretch),
                max_turn_deg=angle.max(axis=(1,2,3)).tolist())


def save_lines(out, pattern, shape, cuts, coords, rolls, contacts, check):
    import json
    np.savez(out, xyz_mm=coords, origin_mm=shape.center, radii_mm=shape.radii,
             stages=['natural','combed','curled'], head=pattern['head'],
             guides=[f'{c.name}.{i}' for i,c in enumerate(cuts)],
             groups=[c.group for c in cuts], guide_roll_deg=rolls,
             contacts=json.dumps(contacts), checks=json.dumps(check))


def viewer(data, html, reference=None):
    """Embed the three independent line states and the current head, offline."""
    import json
    from .strand_preview import b64
    with np.load(data) as saved:
        path = str(saved['head'])
        parts, mime, bitmap = head_geometry(path,texture=True)
        center = saved['origin_mm']
        curves = saved['xyz_mm']
        lanes = curves.shape[2]
        extra = saved['extra_owners'] if 'extra_owners' in saved else np.empty(0,int)
        if len(extra):
            curves = np.concatenate([curves.reshape(3,-1,curves.shape[3],3),
                                     saved['extra_xyz_mm']],axis=1)
        model = dict(head=[], texture='data:'+mime+';base64,'+b64(bitmap),
                     version=Path(path).stem, radii=saved['radii_mm'].tolist(),
                     samples=curves.shape[-2], lanes=lanes, extra=extra.tolist(),
                     rear=saved['back_ids'].tolist() if 'back_ids' in saved else [],
                     palette=saved['back_palette'].tolist() if 'back_palette' in saved else [],
                     yaw=int(saved['view_deg']) if 'view_deg' in saved else 0,
                     groups=saved['groups'].tolist(),
                     stages=[b64(p.astype('<f4')) for p in curves])
        if 'sections' in saved:
            model['sections'] = [b64(p.astype('<f4')) for p in saved['sections']]
            model['drawLocks'] = saved['draw_locks'].tolist()
            model['front'] = saved['front_ids'].tolist()
            if reference:
                model['sheets'] = ['data:image/png;base64,'+b64((Path(reference)/name).read_bytes())
                                   for name in ('F.png','B.png')]
        for p in parts:
            data = np.c_[p.v-center,p.shading,p.art[:,:2]]
            model['head'].append(dict(data=b64(data.astype('<f4')),faces=b64(p.f.astype('<u4'))))
    template = Path(__file__).with_name('line_view.html').read_text(encoding='utf-8')
    if 'sections' in model:
        js = Path(__file__).with_name('ink_view.js').read_text(encoding='utf-8')
        template = template.replace('/*LOCK_SHADER*/',js)
    content = json.dumps(model,separators=(',',':')).replace('</','<\\/')
    html.write_text(template.replace('/*MODEL*/',content), encoding='utf-8')


def run(q):
    plan = read_plan(q['plan'])
    if 'bangs' in plan:
        from .ink_groom import run as ink
        return ink(q)
    if 'rear' in plan:
        from .rear_lines import run as revise
        return revise(q)
    data = Path(q['out'])
    require(data.suffix.lower()=='.npz','请指定发线数据文件 .npz')
    html = data.with_suffix('.html')
    require(not data.exists() and not html.exists(),'请为新发线与预览指定未使用的文件名')
    cfg,pattern,_,shape,head,cuts = prepare(q['plan'])
    with threadpool_limits(limits=1):
        b,phases,rolls,contacts,offset = guide_pass(cfg,pattern,head,cuts)
        xyz = fiber_pass(cfg,head,cuts,b,phases,rolls,offset)
    check = line_check(head,xyz)
    data.parent.mkdir(parents=True,exist_ok=True)
    save_lines(data,pattern,shape,cuts,xyz,rolls,contacts,check)
    viewer(data,html)
    return dict(data=str(data),preview=str(html),guides=len(cuts),lines=len(cuts)*cfg['bristles'],
                checks=check,guide_contacts=contacts)
