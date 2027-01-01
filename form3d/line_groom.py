"""Whole-head line groom. No hair mesh or posed input curves are required."""
from dataclasses import replace
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

from .hair.geometry import ease, length, unit
from . import rods

from .validation import require
from .strand_cards import Drawing, read_plan
from .line_fitting import Cut as Cut, haircut as haircut, follicle, shape_limits, settle, comb_neighbors, prepare, line_check, preview_points as preview_points, viewer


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
    # The root stiffness zone ends at .30. Never feed the curling pass's
    # global solve back into the already brushed crown.
    fixed = cfg.get('protect_through', .30)
    require(type(fixed) in (int,float) and 0 <= fixed < 1,
            'protect_through 需要 [0,1) 内的弧长比例')
    b.hold_crown(brushed,np.maximum(2,(s<=fixed+1.e-9).sum(1)))
    curled,h2 = settle(b, brushed, rest+offset, goal, k, head, gap, True, 200)
    roll2 = b.twist(roll1+roll[:,None]*ease((s-.48)/.48),32.)
    roll2 = roll1+(roll2-roll1)*ease((s-fixed)/.18)
    return b,[natural,brushed,curled],[np.zeros_like(s),roll1,roll2],[h0,h1,h2],offset


def fiber_pass(cfg, head, cuts, b, stages, rolls, offset):
    """Each secondary hair has a distinct pin, length and elastic solve.
    The main guides carry inter-lock contacts. Intra-lock filaments receive
    soft cohesion in their parent's transported frame and clear the scalp.
    """
    total, samples = b.size
    lanes = cfg.get('bristles',1)
    require(type(lanes) is int and lanes >= 1 and lanes % 2 == 1, '每束需要奇数根发线，中心为主导线')
    if lanes == 1:
        return np.asarray(stages)[:,:,None]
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
                if b.fixed_count is not None:
                    bundle.hold_crown(coords[1,idx,lane], b.fixed_count[idx])
                natural = rest + offset[idx]*ratio[:,None,None]
            seed = bundle.solve(seed,natural,goal,stiffness,head,
                                *shape_limits(bundle,k==2),iterations=85)
            coords[k,idx,lane] = seed
    return coords


def save_lines(out, pattern, shape, cuts, coords, rolls, contacts, check, crown_count):
    import json
    np.savez(out, xyz_mm=coords, origin_mm=shape.center, radii_mm=shape.radii,
             stages=['natural','combed','curled'], head=pattern['head'],
             guides=[f'{c.name}.{i}' for i,c in enumerate(cuts)],
             groups=[c.group for c in cuts], guide_roll_deg=rolls,
             contacts=json.dumps(contacts), checks=json.dumps(check), crown_count=crown_count)


def run(q):
    plan = read_plan(q['plan'])
    if 'densify' in plan:
        from .fine_lines import run as densify
        return densify(q)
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
    fixed = np.arange(xyz.shape[-2])[None,:] < b.fixed_count[:,None]
    drift = length(xyz[2]-xyz[1])
    check['crown_shift_mm'] = float(np.max(np.where(fixed[:,None,:], drift, 0.)))
    require(check['crown_shift_mm'] < 1e-5,'卷曲时发线的受保护段发生漂移','constraint')
    data.parent.mkdir(parents=True,exist_ok=True)
    save_lines(data,pattern,shape,cuts,xyz,rolls,contacts,check,b.fixed_count)
    viewer(data,html)
    return dict(data=str(data),preview=str(html),guides=len(cuts),lines=len(cuts)*xyz.shape[2],
                checks=check,guide_contacts=contacts)
