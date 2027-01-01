"""Add physical filaments between the saved rods without moving an existing one."""
from dataclasses import replace
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from threadpoolctl import threadpool_limits

from .hair.geometry import ease,length,scalp,unit
from .validation import require
from .line_fitting import read_plan, haircut, follicle, shape_limits, line_check, viewer
from .rods import Bundle


def whorl(plan,cuts,head,guides):
    """Fill angular gaps between neighbouring fans, following the same tips."""
    by_name = {f'{c.name}.{i}':i for i,c in enumerate(cuts)}
    station = np.linspace(0.,1.,guides.shape[-2])
    blend = 1.-ease((station-.27)/.30)
    targets,owners,roots = [],[],[]
    for first,last,total in plan.get('part_pairs',[]):
        a,b = by_name[first],by_name[last]
        for j in range(total):
            u = (j+.5)/total
            i = a if u<.5 else b
            c = cuts[i]
            p = guides[:,i].copy()
            # Compute the angle on the fitted head, not in the camera plane.
            v = guides[1,a,:,:2]/head['radii'][:2]
            w = guides[1,b,:,:2]/head['radii'][:2]
            angle = np.arctan2(v[:,0]*w[:,1]-v[:,1]*w[:,0],(v*w).sum(1))
            d = angle*blend*(u if i==a else u-1.)
            x,y = (p[:,:,:2]/head['radii'][:2]).transpose(2,0,1)
            p[:,:,0] = (x*np.cos(d)-y*np.sin(d))*head['radii'][0]
            p[:,:,1] = (y*np.cos(d)+x*np.sin(d))*head['radii'][1]
            root = replace(c,az=c.az+np.degrees(d[0]),polar=1.5+1.15*u)
            pin = scalp(head,root.az,root.polar,lift=.55)
            p += (pin-p[0,0])*blend[:,None]
            targets.append(p)
            roots.append(root)
            owners.append(i)
    return targets,owners,roots


def fill(plan,cfg,cuts,head,source,groom):
    base = source['xyz_mm']
    extra = source['extra_xyz_mm']
    owners = source['extra_owners']
    guides = base[:,:,base.shape[2]//2]
    require(np.array_equal(guides,groom['xyz_mm'][:,:,0]) and
            source['guides'].tolist()==[f'{c.name}.{i}' for i,c in enumerate(cuts)],
            '细线和主导线不匹配')
    axes = groom['sections'][2,:,:,:3]
    crown = groom['crown_count']
    n = base.shape[3]
    s = np.linspace(0.,1.,n)
    root_fade = (1.-ease(s/.43))[:,None]
    radii = head['radii']
    targets,add,roots = [],[],[]
    for i,cut in enumerate(cuts):
        data = np.concatenate([base[:,i],extra[:,owners==i]],axis=1)
        # Order by transverse displacement across the lock, not by storage order.
        u = ((data[2]-guides[2,i])*axes[i]).sum(-1)
        rank = np.argsort(u[:,n//3:2*n//3].mean(axis=1))
        gaps = np.diff(u[rank],axis=0)[:,n//4:3*n//4]
        fraction = plan['densify'][cut.group]
        count = int(round((len(rank)-1)*fraction))
        indices = np.argsort(-np.mean(gaps,axis=1))[:count]
        for j in indices:
            target = .5*(data[:,rank[j]]+data[:,rank[j+1]])
            direction = unit(target[0,0]/radii)
            polar = np.degrees(np.arccos(np.clip(direction[2],-1.,1.)))
            az = np.degrees(np.arctan2(direction[0],-direction[1]))
            targets.append(target)
            roots.append(replace(cut,az=az,polar=polar))
            add.append(i)
        if cut.polar<5.:
            # Give the finer roots their own pins nearer the whorl. Merge
            # gradually into the existing comb trajectory before the ends.
            for j in range(plan['part']):
                a = (j+.5)/plan['part']
                az = cut.az + 11.*(a-.5)
                polar = .6+1.25*a
                new_root = scalp(head,az,polar,lift=.55)
                path = data[:,rank[round(a*(len(rank)-1))]]
                targets.append(path+(new_root-path[0,0])*root_fade)
                roots.append(replace(cut,az=az,polar=polar))
                add.append(i)
    paths,ids,extra_roots = whorl(plan,cuts,head,guides)
    targets.extend(paths)
    roots.extend(extra_roots)
    add = np.asarray(add+ids,int)
    result,checks = settle_fine(plan,cfg,head,crown,targets,add,roots)
    return np.concatenate([extra,result],axis=1),np.r_[owners,add],checks


def settle_fine(plan,cfg,head,crown,targets,add,roots):
    targets = np.stack(targets,axis=1)
    n = targets.shape[2]
    s = np.linspace(0.,1.,n)
    result = np.empty_like(targets)
    drift = 0.
    for begin in range(0,len(add),192):
        ix = slice(begin,begin+192)
        paths = targets[:,ix]
        mm = length(np.diff(paths[2],axis=1)).sum(-1)
        locks,seed = follicle(head,[replace(c,mm=z) for c,z in zip(roots[ix],mm)],n)
        bundle = Bundle(locks,cfg['material'],cfg['gravity'])
        straight = np.stack([lock.points for lock in locks])
        for stage in range(3):
            goal = paths[stage]
            if stage:
                seed = goal.copy()
            rest = straight
            if stage==2:
                combed = result[1,ix]
                count = np.maximum(crown[add[ix]],(combed[:,:,2]>=plan['crown_mm']).sum(1))
                bundle.hold_crown(combed,count)
                fixed = (count[:,None]-1)/(n-1)
                goal = combed+(goal-combed)*ease((s-fixed)/.16)[...,None]
                seed = goal.copy()
                rest = gaussian_filter1d(goal,1.55,axis=1,mode='nearest')
                rest[:,0] = 2.*rest[:,1]-rest[:,2]
                rest[:,-1] = 2.*rest[:,-2]-rest[:,-3]
            spring = (.09+.91*ease(bundle.s/.24))/(22.,12.,9.)[stage]**4
            q = bundle.solve(seed,rest,goal,spring,head,*shape_limits(bundle,stage==2),iterations=88)
            result[stage,ix] = q
            if stage==2:
                drift = max(drift,float(length(q-combed)[s<=fixed+1e-9].max()))
    checks = line_check(head,result[:,:,None])
    checks.update(added=len(add),crown_shift_mm=drift)
    return result,checks


def run(q):
    plan = read_plan(q['plan'])
    cfg = read_plan(plan['base'])
    cuts = haircut(cfg,read_plan(cfg['pattern']))
    out = Path(q['out'])
    html = out.with_suffix('.html')
    require(out.suffix.lower()=='.npz' and not out.exists() and not html.exists(),
            '请为加密发线和预览指定新的文件名')
    with np.load(plan['source']) as source, np.load(plan['groom']) as groom, threadpool_limits(limits=1):
        head = dict(center=np.zeros(3),radii=source['radii_mm'])
        extras,owners,checks = fill(plan,cfg,cuts,head,source,groom)
        keep = {k:source[k] for k in source.files if k not in ('extra_xyz_mm','extra_owners','checks')}
        count = len(owners)+len(cuts)*keep['xyz_mm'].shape[2]
        out.parent.mkdir(parents=True,exist_ok=True)
        np.savez(out,**keep,extra_xyz_mm=extras,extra_owners=owners,
                 checks=json.dumps(dict(lines=count,source=plan['source'],new_lines=checks)))
    viewer(out,html)
    return dict(data=str(out),preview=str(html),lines=count,guides=len(cuts),checks=checks)
