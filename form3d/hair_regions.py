"""Find surface regions on an imported hair mesh, without cutting or moving it.

python -m form3d.hair_regions hair.npz --part hair --out regions.npz --compare back.png
Also accepts a hair-only OBJ, PLY, OFF or STL. Use consistent outward normals.
The label at index i refers to triangle i of the input Part, including on a
Blender snapshot. Zero denotes degenerate faces or sheets without a substantial seed.
A region can be a lock, part of a lock, or an unresolved group of locks.
"""
import argparse
import json
from pathlib import Path

import igl
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra

from .geometry import Part
from .validation import require


def _unit(a):
    return a / np.maximum(1e-12, np.linalg.norm(a, axis=1, keepdims=True))


def _dot(x, y):
    return np.einsum('ij,ij->i', x, y)


def _curvature(normals, offsets, row, col, starts):
    """Fit dn = S dx in each local tangent plane. Return both signed curvatures."""
    ref = np.zeros_like(normals)
    ref[np.arange(len(ref)), np.argmin(abs(normals), axis=1)] = 1
    t = _unit(np.cross(normals, ref))
    b = np.cross(normals, t)
    dn = normals[col] - normals[row]
    x, y = _dot(offsets, t[row]), _dot(offsets, b[row])
    dx, dy = _dot(dn, t[row]), _dot(dn, b[row])

    def total(z):
        return np.add.reduceat(z, starts)

    a, h, c = total(x*x), total(x*y), total(y*y)
    det = a*c - h*h
    det = np.where(det > 1e-7*(a+c)**2, det, np.inf)
    aa, ab, ba, bb = total(x*dx), total(y*dx), total(x*dy), total(y*dy)
    kx, ky = (aa*c-ab*h)/det, (bb*a-ba*h)/det
    kxy = .5*((ba*c-bb*h)+(ab*a-aa*h))/det
    mid = .5*(kx+ky)
    delta = np.hypot(.5*(kx-ky), kxy)
    return mid-delta, mid+delta


def _valleys(v, f):
    """Measure concavity on the mesh, never across a gap between nearby sheets."""
    normal = np.nan_to_num(igl.per_vertex_normals(v, f)).astype('f')
    g = igl.adjacency_matrix(f).tocsr().astype('f')
    degree = np.diff(g.indptr)
    require(np.all(degree > 0), "存在孤立顶点")
    g.data[:] = 1 / np.repeat(degree, degree)
    row, col = g.nonzero()
    u = (v[col]-v[row]).astype('f')
    starts = g.indptr[:-1]
    spacing = np.sqrt(np.add.reduceat(_dot(u, u)*g.data, starts))
    # Preserve narrow channels at the first scale. Broader support damps
    # triangulation noise. Strong convex bending counters false cuts at tips.
    score = np.zeros(len(v), dtype='f')
    for step in range(1, 8):
        normal = _unit(.38*normal + .62*(g @ normal))
        if step in (1, 7):
            lo, hi = _curvature(normal, u, row, col, starts)
            score -= .4*lo + .15*hi if step == 1 else .6*lo + .1*hi
    return score * np.sqrt(spacing)


def _neighbors(f):
    """Pair faces only across two-sided edges. A point contact is not a bridge."""
    a, b = f.ravel(), np.roll(f, -1, axis=1).ravel()
    key = np.minimum(a,b)*(int(f.max())+1) + np.maximum(a,b)
    order = np.argsort(key, kind='stable')
    keys = key[order]
    start = np.flatnonzero(np.r_[True, keys[1:] != keys[:-1], True])
    pairs = start[:-1][np.diff(start) == 2]
    i, j = order[pairs], order[pairs+1]
    return tuple(x.astype('i') for x in (i//3, j//3, a[i], b[i]))


def analyze(part, threshold=.30, min_area_ratio=.0006, weld=False, flip=False):
    """Return triangle labels, proposed seams and their local geometric evidence.

    Higher threshold joins across shallower grooves. min_area_ratio is measured
    relative to the square of the longest bounding-box side. The valley score
    is a relative measure, not a calibrated probability.
    """
    require(np.isfinite(threshold) and threshold > 0, "threshold 需为正数")
    require(0 < min_area_ratio <= 1, "min_area_ratio 应在 (0, 1] 内")
    v, f = part.v, part.f
    if weld:
        v, rev = np.unique(v, axis=0, return_inverse=True)
        f = rev.ravel()[f]
    # Collapsed triangles occur even on evaluated meshes. Leave their IDs
    # unassigned and preserve the original face order for downstream consumers.
    area = .5 * igl.doublearea(v, f).ravel()
    keep = np.flatnonzero(area > 0)
    require(len(keep), "没有有效三角面")
    area, f = area[keep], f[keep]
    used = np.flatnonzero(np.bincount(f.ravel()))
    dense = np.empty(len(v), dtype=np.int64)
    dense[used] = np.arange(len(used))
    f = dense[f]
    if flip:
        f = f[:, ::-1].copy()
    v = v[used]
    span = np.ptp(v, axis=0).max()
    v = (v - v.mean(0)) / span
    score = _valleys(v, f)
    left, right, a, b = _neighbors(f)

    def graph(mask, cost):
        return coo_matrix((cost, (left[mask], right[mask])), shape=(len(f), len(f))).tocsr()

    # A triangle belongs to the core if any corner is away from the valley.
    # Accumulate barycentric area to keep tiny, noisy cores from becoming seeds.
    inner = np.minimum(score[a], score[b]) < threshold
    _, cc = connected_components(graph(inner, np.ones(inner.sum(), 'B')), directed=False)
    core_area = np.bincount(cc, weights=area*(score[f] < threshold).mean(axis=1)/span**2)
    valid = np.flatnonzero(core_area >= min_area_ratio)
    lut = np.zeros(len(core_area), np.int32)
    lut[valid[np.argsort(-core_area[valid], kind='stable')]] = np.arange(1, len(valid)+1)
    labels = lut[cc]

    # Multi-source distance on the dual graph. Crossing a deep groove costs
    # more than travelling along it. Only the frontier needs to start a search.
    strength = .5*(score[a]+score[b])
    need = (labels[left] == 0) | (labels[right] == 0)
    seeds = np.unique(np.r_[left[need], right[need]])
    seeds = seeds[labels[seeds] > 0]
    if len(seeds):
        center = v[f].mean(axis=1)
        distance = np.linalg.norm(center[left[need]]-center[right[need]], axis=1)
        cost = 1 + np.clip((strength[need]-.2)*1.1, 0, 24)**2
        _, _, root = dijkstra(graph(need, distance*cost), directed=False, indices=seeds,
                              min_only=True, return_predecessors=True)
        take = (labels == 0) & (root >= 0)
        labels[take] = labels[root[take]]
    cut = labels[left] != labels[right]
    result = np.zeros(len(part.f), dtype=np.int32)
    result[keep] = labels
    return dict(labels=result, seam_faces=keep[np.column_stack([left[cut], right[cut]])],
                seam_strength=strength[cut], area_mm2=np.bincount(labels, weights=area))


PALETTE = ('#b1b6c7', '#5ac5c4', '#ef9874', '#9b8bdf', '#e1bf66', '#78ade4',
           '#e888a6', '#99c675', '#c885c7', '#64c5ea', '#f4ad55', '#7d8dcf',
           '#80d3ae', '#d57c7b')


def region_colors(result):
    """Use different swatches on adjacent regions. Colors repeat elsewhere."""
    labels = result['labels']
    left, right = result['seam_faces'].T
    n = int(labels.max()) + 1
    adj = coo_matrix((np.ones(len(left)), (labels[left], labels[right])), shape=(n,n)).tocsr()
    adj = adj + adj.T
    lut = np.zeros(n, int)
    choices = len(PALETTE) - 1
    for i in range(1, n):
        edges = slice(adj.indptr[i], adj.indptr[i+1])
        cost = np.bincount(lut[adj.indices[edges]], weights=adj.data[edges], minlength=choices+1)
        order = (np.arange(choices) + i*5) % choices + 1
        lut[i] = order[cost[order].argmin()]
    return lut


def colored_parts(part, result, highlight=()):
    labels = result['labels']
    if highlight:
        require(all(0 < i <= labels.max() for i in highlight), "高亮编号超出范围")
        lut = np.zeros(int(labels.max())+1, int)
        lut[list(highlight)] = np.arange(len(highlight)) % (len(PALETTE)-1) + 1
    else:
        lut = region_colors(result)
    swatch = lut[labels]
    parts = {}
    for color in np.unique(swatch):
        ids, faces = np.unique(part.f[swatch == color], return_inverse=True)
        name = f'color.{color}'
        parts[name] = Part(name, part.v[ids], faces.reshape(-1, 3), PALETTE[color],
                           shading=part.normals[ids])
    return parts


def compare(part, result, path, view='back', highlight=()):
    from .view import Renderer
    from .camera import Camera
    base = {'base': Part('base', part.v, part.f, '#c1c4d3', shading=part.normals)}
    cam = Camera(dict(view=view, size=[900, 900]), base)
    renderer = Renderer()
    try:
        renderer.render(colored_parts(part, result, highlight), cam, 'studio', path, previous=base)
    finally:
        renderer.close()


def read_part(source, name=None, scale_mm=1.):
    from .sources import build, snapshot
    if source.suffix.lower() == '.npz':
        parts = [p for p in snapshot(source) if name is None or p.name == name]
        require(len(parts) == 1, "请用 --part 指定快照中唯一的头发部件名")
        return parts[0]
    return build([dict(kind='file', path=str(source), id='hair', scale_mm=scale_mm)])['hair']


def main():
    cli = argparse.ArgumentParser(description='给现有头发网格标记候选区域，保留原模型')
    cli.add_argument('source', type=Path, help='Form3D 快照或单独的头发网格')
    cli.add_argument('--part', help='快照中的头发部件名')
    cli.add_argument('--scale-mm', type=float, default=1., help='普通网格每单位的毫米数')
    cli.add_argument('--threshold', type=float, default=.30, help='增大时合并较浅的凹槽')
    cli.add_argument('--min-area-ratio', type=float, default=.0006, help='最小核心面积占最长边平方的比例')
    cli.add_argument('--weld', action='store_true', help='分析时合并完全重合的顶点')
    cli.add_argument('--flip', action='store_true', help='输入法线朝内时反转面序')
    cli.add_argument('--out', required=True, type=Path, help='保存三角面编号对应的区域标签和边界')
    cli.add_argument('--compare', type=Path, help='另存同机位对比 PNG')
    cli.add_argument('--view', choices=('front', 'three', 'side', 'back', 'left', 'top'), default='back')
    cli.add_argument('--highlight', nargs='+', type=int, help='只给这些区域上色')
    args = cli.parse_args()
    try:
        require(args.out.suffix.lower() == '.npz' and not args.out.exists(), "请指定新的 .npz 文件")
        if args.compare:
            require(args.compare.suffix.lower() == '.png' and not args.compare.exists(), "请指定新的 .png 文件")
        part = read_part(args.source, args.part, args.scale_mm)
        result = analyze(part, args.threshold, args.min_area_ratio, args.weld, args.flip)
        labels = result['labels']
        meta = dict(format='form3d.hair-regions.1', source=str(args.source.resolve()), part=part.name,
                    triangles=len(labels), regions=int(labels.max()), unassigned=int((labels == 0).sum()),
                    threshold=args.threshold, min_area_ratio=args.min_area_ratio, weld=args.weld, flip=args.flip,
                    scale_mm=1. if args.source.suffix.lower() == '.npz' else args.scale_mm)
        if args.highlight:
            require(all(0 < i <= meta['regions'] for i in args.highlight), "高亮编号超出范围")
        with args.out.open('xb') as stream:
            np.savez_compressed(stream, meta=json.dumps(meta, ensure_ascii=False), **result)
        if args.compare:
            compare(part, result, args.compare, args.view, args.highlight)
        print(json.dumps(dict(ok=True, out=str(args.out), **meta), ensure_ascii=False))
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False))
        raise SystemExit(1)


if __name__ == '__main__':
    main()
