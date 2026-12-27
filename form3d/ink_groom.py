"""Pinned Form3D rods with a view-independent, tapered anime hair surface."""
from pathlib import Path
from dataclasses import replace
import json

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.interpolate import PchipInterpolator
from threadpoolctl import threadpool_limits

from scripts.hairlab.geometry import arc,ease,length,unit
from . import rods
from .geometry import require
from .line_groom import prepare,read_plan,follicle,settle,line_check,viewer
from .rear_lines import trace
from .hair_boundaries import PROFILE


def inputs(plan):
    spec = read_plan(plan)
    cfg,pattern,_,shape,head,cuts = prepare(spec['base'])
    raw = read_plan(spec['drawing'])
    require(raw['format']==PROFILE,'请提供 Form3D 发束宽度表')
    art = {v['id']:v['locks'] for v in raw['views']}
    with np.load(spec['source']) as src:
        motion = src['xyz_mm']
        old = motion[:,:,motion.shape[2]//2].copy()
        back = src['back_ids'].copy()
        require(str(src['head'])==pattern['head'] and np.allclose(src['radii_mm'],shape.radii)
                and np.allclose(src['origin_mm'],shape.center) and
                [f'{c.name}.{i}' for i,c in enumerate(cuts)]==src['guides'].tolist(),
                '发线和头模不对应')
    return spec,cfg,pattern,shape,head,cuts,art,old,back


def match(c,spec):
    if c.group=='fringe' and not c.name.startswith('base'):
        return spec['top' if c.polar<5 else 'bangs'][c.name]
    if c.group=='front' and c.name=='curtain' and c.polar>=5:
        return spec['curtains'][int(c.mirror<0)]


def ink_path(art,spec,key,head,combed,stop,previous=None):
    """Register a complete drawing stroke, including the parent of a split tip."""
    row = art[key[0]][key]
    p,join = trace(art[key[0]],key)
    u = arc(p)
    rx,ry,rz = head['radii']
    if key.startswith('F'):
        x,z = ((p-spec['center_px'])/spec['px_per_mm']*[1.,-1.]).T
        depth = spec['depth_mm'][key]
        y = -(ry+depth)*np.sqrt(np.maximum(.12,1.-(x/(rx+depth+12.))**2-
                                          (np.maximum(z,0)/(rz+9.))**2))
        y += (depth*.45+4.)*ease((14.-z)/50.)
    else:
        x,z = ((spec['rear_center_px']-p)/spec['rear_scale']).T
        # Retain the established return at the bottom of the rear curls.
        x += (previous[-1,0]-x[-1])*ease((u-.37)/.63)
        z += (previous[-1,2]-z[-1])*ease((u-.1)/.9)
        depth = np.interp(row['priority'],[30,45,51,55,60],[5,11,14,19,30])
        y = (ry+depth)*np.sqrt(np.maximum(.05,1.-(x/(rx+depth+20.))**2-
                                          (np.maximum(z,0)/(rz+9.))**2))
        y -= 10.*ease((-z-30.)/106.)
    line = np.column_stack([x,y,z])
    # Find the section that continues the last fixed tangent at the crown.
    a = stop-1
    start = np.argmin(length(line[:max(2,len(line)//2)]-combed[a]))
    line = line[start:]
    d = arc(line)
    v = np.linspace(0.,1.,len(combed)-a)
    body = np.stack([np.interp(v,d,col) for col in line.T],1)
    # Hermite join from the protected, already combed portion.
    reach = max(4,int(.34*len(body)))
    w = np.linspace(0.,1.,reach+1)[:,None]
    pa,pb = combed[a], body[reach]
    da = (combed[a]-combed[a-1])*reach
    db = (body[reach+1]-body[reach-1])*reach*.5
    body[:reach+1] = pa+(pb-pa)*ease(w)+da*w*(1-w)**2-db*w*w*(1-w)
    result = combed.copy()
    result[a:] = body
    station = np.interp(v,d,u[start:])
    frac = np.r_[np.linspace(0.,station[0],a,endpoint=False),station]
    return result,np.clip((frac-u[join])/(1-u[join]),0.,1.)


def register(c,spec,back):
    if c.group=='back' and back and int(back[1:])<=22:
        return back
    return match(c,spec)


def fit_cut(spec,head,cuts,art,old,back):
    """Measure the required material length before any of the three poses."""
    recut = np.zeros(len(cuts),bool)
    for i,c in enumerate(cuts):
        key = register(c,spec,back[i])
        if key:
            stop = int(np.clip((old[1,i,:,2]>=spec['crown_mm']).sum(),2,24))
            path,_ = ink_path(art,spec,key,head,old[1,i],stop,old[2,i])
            c.mm = float(length(np.diff(path,axis=0)).sum())
            recut[i] = True
    return recut


def recut_stages(bundle,old,head,gap,recut):
    """Re-settle the new lengths, including the adjacent rear layers."""
    rear = np.array([l.group in ('back','nape') for l in bundle.locks])
    rigid = np.where(recut|rear,2,bundle.size[1])
    straight = np.stack([x.points for x in bundle.locks])
    poses,contacts = [],[]
    for k in (0,1):
        start = old[k].copy()
        for i in np.where(recut)[0]:
            p = start[i]
            # Re-sample tangent by distance from root. An extension follows
            # the final tangent, and shortening removes just the excess.
            a = (np.arange(len(p)-1)+.5)
            u = a*bundle.ds[i,0]/length(p[1]-p[0])
            t = np.stack([np.interp(u,a,d) for d in np.diff(p,axis=0).T],1)
            t[0] = p[1]-p[0]
            p[1:] = p[:1]+np.cumsum(unit(t)*bundle.ds[i,:,None],axis=0)
        bundle.hold_crown(start,rigid)
        pull = ease(bundle.s/.20)/13.**4 if k else np.zeros_like(bundle.s)
        p,info = settle(bundle,start,straight,start,pull,head,gap)
        poses.append(p)
        contacts.append(info)
    return *poses,contacts


def solve(spec,cfg,head,cuts,art,old,back):
    recut = fit_cut(spec,head,cuts,art,old,back)
    locks,_ = follicle(head,cuts,cfg['samples'])
    bundle = rods.Bundle(locks,cfg['material'],cfg['gravity'])
    s = bundle.s
    natural,combed,contacts01 = recut_stages(bundle,old,head,cfg['spacing_mm'],recut)
    count = np.clip(np.sum(combed[:,:,2]>=spec['crown_mm'],axis=1),2,24)
    bundle.hold_crown(combed,count)
    first = (count[:,None]-1)/(s.shape[1]-1)
    fade = ease((s-first)/np.maximum(.2,.69-first))
    goal = combed+(old[2]-combed)*fade[...,None]
    # The lower curls already work. Stronger springs retain them and let
    # the still-flexible middle section absorb the change of boundary.
    span = 23.-16.*ease((s-.40)/.30)
    rows = {}
    for i,c in enumerate(cuts):
        key = register(c,spec,back[i])
        if key:
            path,frac = ink_path(art,spec,key,head,combed[i],count[i],old[2,i])
            goal[i] = path
            rows[i] = (key,frac)
            span[i] = 16.-8.*ease((s[i]-.47)/.44)
    spring = (.24+.76*ease((s-first)/.24))/span**4
    rest = gaussian_filter1d(goal,1.5,axis=1,mode='nearest')
    # No artificial localized rest kink at the two free ends.
    rest[:,0] = 2.*rest[:,1]-rest[:,2]
    rest[:,-1] = 2.*rest[:,-2]-rest[:,-3]
    q,contacts = settle(bundle,goal,rest,goal,spring,head,cfg['spacing_mm'],True,200)
    result = np.stack([natural,combed,q])
    check = line_check(head,result[:,:,None])
    check['crown_shift_mm'] = float(length(q-combed)[s<=first+1.e-9].max())
    check['curl_contacts'] = contacts
    check['initial_contacts'] = contacts01
    return result,rows,count,bundle,check



def section_profiles(spec,cuts,art,back,rows,b):
    """Asymmetric widths measured normal to the drawing's brush strokes."""
    half = np.zeros((*b.size,2))
    bias = np.zeros(b.size)
    palettes,front,shown = [],[],[]
    s = b.s[0]
    envelope = (.09+.91*ease(s/.36))*(1.-ease((s-.62)/.41))**.69
    envelope[-1] = 0.
    for i,c in enumerate(cuts):
        key,t = rows.get(i,('',s))
        if key.startswith('B'):
            key = ''
        front.append(key)
        # Multiple rods can support one broad shape. Give each unique
        # silhouette one outside contour, retaining the other lines as guides.
        visible = not c.name.startswith('base') or c.name=='base4'
        if c.group in ('front','side') and c.polar<5 and c.name!='curtain':
            visible = False
        if c.group=='fringe' and key in ('F12','F21') and c.polar<5:
            visible = False
        if back[i] in ('B06','B09') and c.polar<5:
            visible = False
        if c.group=='side' and c.name in ('temple','short','tip'):
            visible = False
        if back[i] in ('B14','B15'):
            visible = False
        shown.append(visible)
        default = dict(fringe=10.,front=17.,side=17.,back=18.,nape=18.)[c.group]
        width = dict(cheek=21.,inner=18.,hook=20.,wave=12.,fold=15.,fly=8.,long=21.,
                     ribbon=14.,lobe=15.,loop=12.,fall=21.).get(c.name,default)
        palette = 'blue' if c.group=='nape' else 'lilac'
        pair = np.column_stack((envelope,envelope))*width
        lift = 0.
        if key or back[i]:
            a = art['F'][key] if key else art['B'][back[i]]
            palette = a['palette']
            px = np.array(a['widths'])*a['width_scale']
            scale = spec['px_per_mm'][0] if key else spec['rear_scale'][0]
            measured = PchipInterpolator(np.linspace(0.,1.,len(px)),px)(t)/scale
            if key:
                boost = {'F14':1.17,'F15':1.16,'F08':1.55,'F09':1.63,
                         'F12':1.44,'F10':1.4,'F11':1.4,'F13':.59}.get(key,1.1)
                bridge = {'F13':1.2,'F14':13.,'F15':14.,'F08':21.,'F09':21.,
                          'F16':1.1,'F18':2.,'F20':1.1}.get(key,9.)
                lift = {'F14':5.,'F15':7.,'F08':6.,'F09':7.,'F13':11.,
                        'F10':2.,'F11':3.,'F12':.7,'F16':3.}.get(key,-1.)
            else:
                boost = 1.25 if c.group=='back' else .93
                bridge = min(16.,measured.max()*.85)
                lift = np.interp(a['priority'],[0,20,35,50,55,60],[-2.,0.,1.,2.,4.,8.])
                lift = spec['layer_mm'].get(back[i],lift)
            low = bridge*envelope*(1.-ease((s-.44)/.55))
            pair = np.maximum(measured*boost,low[:,None])
            if key=='F12':
                pair = np.maximum(pair,13.*envelope[:,None])
        elif c.group=='front':
            lift = dict(cheek=6.,inner=1.,hook=4.,wave=6.,fold=2.,curtain=-3.).get(c.name,0.)
        elif c.name.startswith('base'):
            pair *= 1.2
            lift = -11.
            palette = 'peach'
        if c.group=='nape':
            lining = 17.*(.18+.82*ease(s/.23))*np.minimum(1.,(1.-s)*3.65)
            pair = np.maximum(pair,lining[:,None])*(1.-.16*ease((s-.67)/.32))[:,None]
            lift -= 4.
        if c.group=='back' and c.name in ('broad','edge','fan','lower','lowright','flare') and back[i]!='B13':
            pair = np.maximum(pair,16.*envelope[:,None])
        if back[i] in ('B04','B05','B06','B07','B10'):
            pair = np.maximum(pair,17.*envelope[:,None])
        palettes.append(palette)
        half[i] = gaussian_filter1d(pair,1.25,axis=0,mode='nearest')
        bias[i] = lift*ease(s/(.45 if c.group=='back' else .49))
        if key=='F13' or back[i] in ('B12','B13'):
            bias[i] += 2.8*ease(s/.3)*(1.-ease((s-.49)/.21))
    half[:,[0,-1]] = 0.
    return half,bias,front,palettes,shown


def shape_locks(spec,head,cuts,art,back,rows,b,qs,count):
    """Sweep flattened convex sections in a material frame, in world space."""
    widths,lift,front,palette,shown = section_profiles(spec,cuts,art,back,rows,b)
    sections,rolls = [],[]
    s = b.s
    fixed = (count[:,None]-1.)/(s.shape[1]-1.)
    mask = s<=fixed+1e-9
    for k,p in enumerate(qs):
        t = unit(np.gradient(p,axis=1))
        radial = p/np.asarray(head['radii'])**2
        radial[:,:,2] = np.maximum(radial[:,:,2],0.)
        radial = unit(radial)
        view = np.asarray([[0,-1,0] if c.group in ('fringe','front') else [0,1,0]
                           for c in cuts])[:,None,:]
        blend = np.asarray([.91 if c.group=='fringe' else .82 if c.group=='back'
                           else .42 if c.group=='front' else 0. for c in cuts])[:,None]
        blend = (0.,.67,1.)[k]*blend*ease((s-.12)/.46)
        out = radial+(view-radial)*blend[...,None]
        ref = unit(np.cross(out,t))
        frames = np.stack([replace(l,points=q).frames() for l,q in zip(b.locks,p)])
        w,n = frames.transpose(1,0,2,3)
        angle = np.unwrap(np.arctan2((ref*n).sum(-1),(ref*w).sum(-1)),axis=1)
        phi = b.twist(np.degrees(angle)*ease(s/.22),18.) if k else np.zeros_like(s)
        if k==2:
            phi = rolls[1]+(phi-rolls[1])*ease((s-fixed)/.17)
        rolls.append(phi)
        a = np.radians(phi)[...,None]
        axis = w*np.cos(a)+n*np.sin(a)
        normal = n*np.cos(a)-w*np.sin(a)
        # The same offset bound as the vector outlines, applied separately
        # on the concave and convex side of each 3D bend.
        bend = (np.gradient(t,axis=1)*axis).sum(-1)/b.ds[:,0,None]
        limit = .79/np.maximum(np.stack([bend,-bend],axis=-1),.00001)
        h = s[...,None]*b.ds.sum(1)[:,None,None]*.66
        limit = np.minimum(np.minimum.accumulate(limit-h,axis=1)+h,
                           np.minimum.accumulate((limit+h)[:,::-1],axis=1)[:,::-1]-h)
        radius = np.minimum(widths,limit)
        height = np.mean(radius,axis=-1)*.37
        q = np.dstack([axis,normal,radius,height,lift])
        if k==2:
            fade = ease((s-fixed)/.15)[...,None]
            q = sections[1]+(q-sections[1])*fade
            q[:,:,:3] = unit(q[:,:,:3])
            q[:,:,3:6] = unit(q[:,:,3:6])
            q[mask] = sections[1][mask]
        sections.append(q)
    sections = np.asarray(sections)
    require(np.isfinite(sections).all() and np.all(sections[:,:,:,6:9]>=0.),
            '发束截面尺寸无效')
    return sections,np.asarray(rolls),front,palette,shown


def write(data,spec,pattern,shape,head,cuts,art,back,qs,rows,count,b,check):
    sections,rolls,front,palette,shown = shape_locks(spec,head,cuts,art,back,rows,b,qs,count)
    check['visible_locks'] = int(sum(shown))
    np.savez(data,xyz_mm=qs[:,:,None],origin_mm=shape.center,radii_mm=shape.radii,
             stages=['natural','combed','curled'],head=pattern['head'],
             guides=[f'{c.name}.{i}' for i,c in enumerate(cuts)],groups=[c.group for c in cuts],
             guide_roll_deg=rolls,sections=sections,draw_locks=shown,front_ids=front,
             back_ids=back,back_palette=palette,crown_count=count,checks=json.dumps(check),
             contacts=json.dumps([*check['initial_contacts'],check['curl_contacts']]))
    viewer(data,data.with_suffix('.html'),spec.get('reference'))


def run(q):
    data = Path(q['out'])
    require(data.suffix.lower()=='.npz' and not data.exists() and not data.with_suffix('.html').exists(),
            '请为发束和预览指定新的 .npz 文件名')
    spec,cfg,pattern,shape,head,cuts,art,old,back = inputs(q['plan'])
    data.parent.mkdir(parents=True,exist_ok=True)
    with threadpool_limits(limits=1):
        solved = solve(spec,cfg,head,cuts,art,old,back)
        write(data,spec,pattern,shape,head,cuts,art,back,*solved)
    return dict(data=str(data),preview=str(data.with_suffix('.html')),guides=len(cuts),checks=solved[-1])
