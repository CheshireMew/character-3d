"""Drape lines over a fitted head, then connect neighbouring lines into open sheets.

The sketch supplies the two boundaries of each visible lock. The plan identifies
which boundaries go together and specifies the depth of the different layers.
All geometry is in millimetres, Z up and front -Y, as in Form3D.
"""
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d

from .geometry import Part, require


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def ease(x):
    x = np.clip(x, 0, 1)
    return x*x*(3-2*x)


def arc(a):
    return np.r_[0., np.cumsum(np.linalg.norm(np.diff(a, axis=0), axis=1))]


def resample(a, count):
    s = arc(a)
    require(s[-1] > 1e-6, "轮廓没有长度")
    return np.stack([np.interp(np.linspace(0, s[-1], count), s, x) for x in a.T], axis=1)


def head_geometry(path, texture=False):
    """Read just the static Nyxie head from the existing Studio GLB, in bind pose."""
    with Path(path).open('rb') as src:
        magic, ver, _, size, kind = struct.unpack('<4sIII4s', src.read(20))
        require((magic, ver, kind) == (b'glTF', 2, b'JSON'), '需要演播室的 GLB 播放版')
        doc = json.loads(src.read(size))
        start = src.tell() + 8

        def view(index):
            row = doc['bufferViews'][index]
            require(row['buffer'] == 0 and 'byteStride' not in row, '只支持连续排列的内置头模数据')
            src.seek(start + row.get('byteOffset', 0))
            return src.read(row['byteLength'])

        def attr(index):
            a = doc['accessors'][index]
            dtype = {5126: '<f4', 5125: '<u4', 5123: '<u2'}[a['componentType']]
            width = {'VEC3': 3, 'VEC2': 2, 'SCALAR': 1}[a['type']]
            return np.frombuffer(view(a['bufferView']), dtype=dtype,
                                 count=a['count'] * width, offset=a.get('byteOffset', 0)).reshape(-1, width)

        meshes = {m['name']: m for m in doc['meshes'] if 'name' in m}
        pieces = []
        for name, color in [('NX_Face', '#ffdbc9'), ('NX_Eyes', '#fff2ed'),
                            ('NX_Lids', '#40223b'), ('NX_Mouth', '#b75562')]:
            prim = meshes[name]['primitives'][0]
            attrs = prim['attributes']
            xyz = attr(attrs['POSITION'])[:, [0, 2, 1]] * [1000., -1000., 1000.]
            n = attr(attrs['NORMAL'])[:, [0, 2, 1]] * [1., -1., 1.]
            uv = attr(attrs['TEXCOORD_0'])
            faces = attr(prim['indices']).reshape(-1, 3)
            pieces.append(Part(name, xyz, faces, color, True, dict(kind='studio_head', source=str(path)),
                               shading=n, art=np.c_[uv, np.ones((len(uv), 4))]))
        if texture:
            face = meshes['NX_Face']['primitives'][0]
            tex = doc['materials'][face['material']]['pbrMetallicRoughness']['baseColorTexture']['index']
            bitmap = doc['images'][doc['textures'][tex]['source']]
            return pieces, bitmap['mimeType'], view(bitmap['bufferView'])
        return pieces


@dataclass
class Scalp:
    center: np.ndarray
    radii: np.ndarray

    @classmethod
    def fit(cls, face):
        # Exclude the jaw, nose and eye sockets from the surface fit.
        v = np.unique(face.v, axis=0)
        scale = np.ptp(v[:, 2])
        offset = (v.min(0)+v.max(0))*.5
        top = v[v[:, 2] > v[:, 2].max() - .44*scale] - offset
        x, y, z = top.T
        a = np.linalg.lstsq(np.c_[x*x, y*y, z*z, y, z], np.ones(len(x)), rcond=None)[0]
        require(np.all(a[:3] > 0), '头部上半区没有拟合出椭球')
        c = np.r_[0., -.5*a[3:]/a[1:3]]
        r = np.sqrt((1 + (c*c) @ a[:3])/a[:3])
        # Include a small root clearance. Use the upper envelope of the fitted
        # scalp so a line resting on it sits outside the actual cranium.
        k = np.max(np.linalg.norm((top-c)/r, axis=1))
        return cls(c + offset, r*k + .7)


class Drawing:
    """Sparse waypoints select an ink edge even when it crosses other strokes."""
    def __init__(self, cfg):
        source = cv2.imdecode(np.fromfile(cfg['drawing'], dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        require(source is not None, '无法读取拆分线稿')
        w, h = cfg['canvas']
        self.ink = cv2.GaussianBlur(1.-source.astype('f')/255, (5, 5), .95)
        self.scale = np.array(source.shape[::-1])/[w, h]
        self.edges = {}

    def trace(self, xy):
        key = tuple(xy)
        if key in self.edges:
            return self.edges[key]
        pts = np.asarray(xy, dtype=float).reshape(-1, 2)
        s = arc(pts)
        require(len(pts) >= 3 and np.diff(s).min() > 0, '边界至少要有三个不同的顺序标记点')
        path = CubicSpline(s, pts, bc_type='natural')
        q = np.linspace(0, s[-1], max(64, round(s[-1]/1.8)))
        p = path(q)
        normal = unit(path(q, 1)[:, ::-1]*[-1, 1])
        # Trace the closest continuous ink ridge inside a narrow search band.
        # When the line goes behind another lock, fall back to its continuation.
        d = np.linspace(-10, 10, 41)
        samples = (p[:, None]+normal[:, None]*d[None, :, None])*self.scale
        ink = cv2.remap(self.ink, samples.astype('f'), None, cv2.INTER_LINEAR)
        cost = 1. - ink + .004*d**2
        jump = .055*(d[:, None]-d)**2
        prev = np.zeros_like(cost, dtype=np.int32)
        for i in range(1, len(cost)):
            step = cost[i-1, :, None] + jump
            prev[i] = step.argmin(axis=0)
            cost[i] += step.min(axis=0)
        k = cost[-1].argmin()
        shift = np.zeros(len(p))
        for i in range(len(p)-1, -1, -1):
            shift[i] = d[k] * ink[i, k]
            k = prev[i, k]
        shift = gaussian_filter1d(shift, 4.3) * ease(np.minimum(q, s[-1]-q)/14.)
        edge = resample(p + normal*shift[:, None], 121)
        self.edges[key] = edge
        return edge


def constrain(previous, preferred, step, radii):
    """Advance one inextensible link. Limit its inward normal component on contact."""
    n = previous / (radii*radii)
    gap = ((previous*n).sum(axis=-1, keepdims=True)-1) / (2*np.linalg.norm(n, axis=-1, keepdims=True))
    n = unit(n)
    v = unit(preferred)
    cos = (v*n).sum(axis=-1, keepdims=True)
    bound = np.clip(-gap / step, -1., 0.)
    tangent = unit(v - n*cos)
    fixed = n*bound + tangent*np.sqrt(np.maximum(0., 1-bound*bound))
    return previous + step*np.where(cos < bound, fixed, v)


def drape(goal, radii, curl):
    """Static hanging chain. Gravity pulls each free link straight down.
    While in contact, use the downhill tangent in its combed meridian.
    Reintroduce the drawing as preferred bends, keeping each link's length.
    """
    nxt = np.empty_like(goal)
    nxt[:, 0] = goal[:, 0]
    edges = np.diff(goal, axis=1)
    lengths = np.linalg.norm(edges, axis=2, keepdims=True)
    require(lengths.min() > 1e-6, '发线存在重合采样点')
    gravity = np.broadcast_to([0., 0., -1.], goal[:, 0].shape)
    for i in range(1, goal.shape[1]):
        nxt[:, i] = constrain(nxt[:, i-1], gravity, lengths[:, i-1], radii)
    if curl:
        # Interpolate link angles instead of positions. The links keep the
        # same length even when the styled tip points almost straight up.
        straight = unit(np.diff(nxt, axis=1))
        styled = edges / lengths
        angle = np.arccos(np.clip((straight*styled).sum(-1, keepdims=True), -1, 1))
        angle = np.maximum(angle, 1e-6)
        directions = straight*np.sin(angle*(1.-curl)) + styled*np.sin(angle*curl)
        for i in range(1, goal.shape[1]):
            nxt[:, i] = constrain(nxt[:, i-1], directions[:, i-1], lengths[:, i-1], radii)
    return nxt


def roots(theta, polar, r):
    return r*np.stack([np.sin(theta)*np.sin(polar), -np.cos(theta)*np.sin(polar),
                       np.cos(polar)], axis=-1)


def wrap(sketch, region, desc, u, scalp):
    """Lift visible boundaries onto overlapping, open, curved patches about the head."""
    r = scalp.radii
    x, v = (sketch - region['origin']).transpose(2, 0, 1)
    x *= region['mm'][0]
    section = region['view']
    top = r[2] + region['rise']
    z = top - v*region['mm'][1]
    t = np.linspace(0, 1, z.shape[1])[None, :]
    end = ease((t-.72)/.28)
    if section == 'fringe':
        z += end*34*(x/88.)**2
    if section == 'front':
        x *= (1 + .23*np.exp(-(x/103)**2))
        z -= end*desc.get('drop', 0)
    x += desc.get('shift', 0)*ease(t/.38)
    if 'hook' in desc:
        # Let the last centimetres rise back past the low point of the curl.
        lift = desc['hook']
        z += lift*(ease((t-.91)/.09) - .48*np.exp(-((t-.90)/.059)**2))
    # A smooth transition into the free-hanging region instead of projecting
    # the whole piece onto the underside of the head.
    side = section == 'side'
    width = r[int(side)]+region['spread']
    depth = r[int(not side)]+region['loft']
    pad = desc.get('layer', 0)
    a = 1.-(x/width)**2 - (np.maximum(z, 0)/top)**2
    distance = (depth+pad)*np.sqrt(.5*(a+np.sqrt(a*a+.016)))
    distance += (desc.get('turn', 0)*end + (1.-u*u)*2.3*np.sin(np.pi*t))
    if section == 'front':
        # Sweep the curtains back around the cheek. An inflated crown radius
        # continued straight down would put the ends in front of the nose.
        a = 1.-(x/(r[0]*.978))**2
        temple = .85*r[1]*np.sqrt(.5*(a+np.sqrt(a*a+.022)))
        temple += 8.+.48*pad + desc.get('turn', 0)*.26*end
        distance += (temple-distance)*ease((.82*r[2]-z)/(.88*r[2]))
    if section == 'fringe':
        distance -= end*7
    if side:
        p = np.stack([distance, x, z], axis=-1)
    elif section == 'back':
        p = np.stack([-x, distance, z], axis=-1)
    else:
        p = np.stack([x, -distance, z], axis=-1)
    # Fan the roots over the crown instead of collapsing to a shared pole.
    contact = p[:, 58, :2] / r[:2]
    theta = np.unwrap(np.arctan2(contact[:, 0], -contact[:, 1]))
    polar = np.deg2rad(desc.get('root', region['root']) + u[:, 0]*1.6)
    start = roots(theta, polar, r)
    # Blend back to the scalp in the direction of the emerging strand.
    # A zero-slope ease at both ends would turn short roots back on themselves.
    k = 22
    f = (np.arange(k)/k)[None, :, None]
    delta = p[:, k] - start
    tangent = unit(delta - np.sum(delta*unit(start), -1, keepdims=True)*unit(start))
    v0 = (tangent+.32*unit(start))*np.linalg.norm(delta,axis=1,keepdims=True)
    v1 = (p[:, k+2]-p[:, k-2])*(k/4)
    p[:, :k] = (start[:, None]+ease(f)*delta[:, None]+f*(1-f)*(
        (1-f)*v0[:, None]-f*v1[:, None]))
    return p


def undercoat(cfg, drawing, scalp):
    """Fine supporting rows from the nape strokes, continued under the visible panels."""
    base = cfg['under']
    r = scalp.radii
    count = base['count']
    # The drawn hem defines the individual cuts. Sample it in back projection
    # and continue it around the sides; no solid cap or closed volume is added.
    _, y0 = cfg['regions']['back']['origin']
    hem = []
    for x in np.linspace(*base['hem_px'], count):
        column = drawing.ink[:, int(round(x*drawing.scale[0]))]
        where = np.flatnonzero(column > .45)
        require(len(where) and where[-1]/drawing.scale[1] > y0, '后发下缘缺少笔画')
        hem.append(where[-1]/drawing.scale[1]-y0)
    for i in range(count):
        # Measured back edge, with shorter strands as we approach the temples.
        f = (i+.5)/count
        theta0 = np.deg2rad(180 + (f-.5)*base['span'])
        trim = (max(abs(f-.5)-.35, 0)/.15)**2
        ztip = r[2]+cfg['regions']['back']['rise']-hem[i]*cfg['regions']['back']['mm'][1]+trim*18
        u = np.linspace(-1, 1, base['lines'])[:, None]
        t = np.linspace(0, 1, 121)[None, :]
        sweep = (1 if f < .5 else -1)
        phase = i*2.39996
        tip = ease((t-.75)/.25)
        theta = theta0+np.deg2rad(base['span']/count*.72)*u*(1-.88*ease((t-.94)/.06))
        theta = theta + .026*np.sin(t*4+phase)*t + sweep*.148*tip
        # The short, folded-under ends retreat from the outer contour near the neck.
        rad = np.deg2rad(.38 + .15*np.sin(phase)) + t*2.91
        hang = np.maximum(0., rad-np.pi/2)
        reach = np.sin(np.minimum(rad, np.pi/2))
        s = np.maximum(0., hang/hang[0, -1])
        extra = (base['loft']+3.5*np.cos(phase)+2.4*(1-u*u))*ease(t/.52)
        end = np.clip((s-.62)/.38, 0, 1)
        dip = np.sin(.71*np.pi*end)
        tuck = (1-np.cos(.6*np.pi*end))*(base['tuck']+4*np.sin(phase))
        x = np.sin(theta)*((r[0]+extra)*reach - tuck)
        y = -np.cos(theta)*((r[1]+extra)*reach - tuck)
        z = (r[2]+13*ease(t/.085))*np.cos(np.minimum(rad, np.pi/2)) + (
            ztip + 3*np.sin(phase)+4*u*u)*(np.minimum(s, .62)+.38*dip)
        yield 'nape.%02d' % i, np.stack([x, y, z], axis=2)
    # The front of the part needs short coverage underneath the fringe. These
    # lines end above the brows, leaving the centre crossing to the drawing.
    for i in range(10):
        u = np.linspace(-1, 1, 9)[:, None]
        t = np.linspace(0, 1, 121)[None, :]
        theta = np.deg2rad((i-4.5)*12+u*8.5) + .026*np.sin(4*t+i)
        polar = .002 + (1.40-.04*np.sin(i*4.2)+.025*u)*t
        q = roots(theta, polar, r + ease(t/.16)[..., None]*[7., 7., 13.])
        yield 'fringe.base%02d' % i, q


def strips(cfg, drawing, scalp):
    for desc in cfg['locks']:
        section = desc['region']
        region = cfg['regions'][section]
        left, right = (drawing.trace(edge) for edge in desc['edges'])
        num = desc.get('lines', cfg['lines'])
        u = np.linspace(-1, 1, num)[:, None]
        sketch = left[None] + (.5*u[..., None]+.5)*(right-left)[None]
        # A little overlap compensates for hidden edges and fills the ink width.
        mid = (left+right)*.5
        sketch = mid + (sketch-mid)*desc.get('width', 1.10)
        goal = wrap(sketch, region, desc, u, scalp)
        yield section+'.'+desc['name'], goal
        if desc.get('mirror', region.get('mirror', False)):
            yield section+'.'+desc['name']+'.other', goal[::-1]*[-1, 1, 1]
    yield from undercoat(cfg, drawing, scalp)


def grids(cfg, scalp, curl):
    require(0 <= curl <= 1, 'curl 需在 0 到 1 之间')
    drawing = Drawing(cfg)
    paths, sizes = {}, []
    for name, p in strips(cfg, drawing, scalp):
        require(name not in paths, '发片名称重复')
        p = gaussian_filter1d(p, 2.3, axis=1, mode='nearest')
        p[:, 0] = scalp.radii*unit(p[:, 0]/scalp.radii)
        p /= np.minimum(np.linalg.norm(p/scalp.radii, axis=-1, keepdims=True), 1.)
        paths[name] = np.stack([resample(line, cfg['samples']) for line in p])
        sizes.append(len(p))
    points = drape(np.concatenate(list(paths.values())), scalp.radii, curl)
    for name, xyz in zip(paths, np.split(points, np.cumsum(sizes)[:-1])):
        # Project revisions store vertex changes only. Keep winding and
        # vertex order independent of how far the strands have been curled.
        yield name, xyz, faces_for(paths[name])


def faces_for(grid):
    n, m = grid.shape[:2]
    a = np.arange(n*m).reshape(n, m)[:-1, :-1].ravel()
    triangles = np.vstack([np.c_[a, a+m, a+1], np.c_[a+1, a+m, a+m+1]])
    normal = np.cross(np.diff(grid, axis=0)[:, :-1], np.diff(grid, axis=1)[:-1])
    if np.sum(normal * grid[:-1, :-1]) < 0:
        triangles = triangles[:, ::-1]
    return triangles


def read_plan(plan):
    return json.loads(Path(plan).read_text(encoding='utf-8-sig'))


def cards(plan, curl):
    cfg = read_plan(plan)
    head = head_geometry(cfg['head'])
    scalp = Scalp.fit(head[0])
    yield from head
    for name, xyz, faces in grids(cfg, scalp, curl):
        group = name.split('.')[0]
        rows, samples = xyz.shape[:2]
        u, t = np.mgrid[0:1:rows*1j, 0:1:samples*1j]
        origin = dict(kind='strand_cards', group=group, lines=rows, samples=samples,
                      curl=curl, plan=str(plan), center_mm=scalp.center.tolist(), radii_mm=scalp.radii.tolist())
        yield Part('card.'+name, xyz.reshape(-1, 3)+scalp.center, faces,
                   cfg['palette'][group], False, origin, art=np.c_[u.ravel(), t.ravel(), np.ones((rows*samples, 4))])
