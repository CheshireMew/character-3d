"""Read-only coverage of a control mesh over one or more render surfaces, in mm."""
import igl
import numpy as np

from .validation import fields, positive, require


def _mesh(parts, spec):
    if isinstance(spec, str):
        part = parts[spec]
        v, f = part.v, part.f
    else:
        fields(spec, 'npz')
        with np.load(spec['npz'], allow_pickle=False) as a:
            v = a['v']
            if 'f' in a:
                f = a['f']
            elif 'q' in a:
                f = a['q']
            else:
                loops, tri = a['l'], a['i']
                require(tri.dtype.kind in 'iu' and tri.size and tri.min() >= 0 and
                        tri.max() < len(loops), '三角面角点越界')
                f = loops[tri]
    require(v.ndim == 2 and v.shape[1] == 3 and v.dtype.kind in 'iuf' and np.isfinite(v).all()
            and f.ndim == 2 and len(f) and f.shape[1] in (3, 4) and f.dtype.kind in 'iu'
            and f.min() >= 0 and f.max() < len(v), '需要有效的三角或四边网格，坐标单位为毫米')
    if f.shape[1] == 4:
        f = f[:, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3)
    return np.ascontiguousarray(v, dtype=float), np.ascontiguousarray(f, dtype=np.int64)


def _regions(v, f, mask):
    """Largest problem areas by physical size. Return original triangle IDs."""
    ix = np.flatnonzero(mask)
    if not len(ix):
        return dict(triangles=0, regions=0, largest=[])
    triangles = f[ix]
    count, labels = igl.facet_components(triangles)
    a, b, c = (v[col] for col in triangles.T)
    areas = np.bincount(labels, weights=np.linalg.norm(np.cross(b-a, c-a), axis=1)/2)
    largest = []
    for i in np.argsort(-areas)[:5]:
        selected = labels == i
        points = v[triangles[selected].ravel()]
        largest.append(dict(area_mm2=float(areas[i]), triangles=int(selected.sum()),
                            example_triangles=ix[selected][:6].tolist(),
                            bounds_mm=[points.min(0).tolist(), points.max(0).tolist()]))
    return dict(triangles=len(ix), regions=int(count), largest=largest)


def _errors(distance, ids, tolerance):
    worst = int(np.argmax(distance))
    return dict(count=len(ids), over=int((distance > tolerance).sum()),
                p95_mm=float(np.percentile(distance, 95)), max_mm=float(distance[worst]),
                worst_id=int(ids[worst]))


def _binding(path, cage, v, f, used, tolerance):
    with np.load(path, allow_pickle=False) as data:
        ix, w = data['ix'], data['w']
    require(ix.shape == w.shape and ix.ndim == 2 and ix.shape[0] == len(v) and ix.shape[1]
            and ix.dtype.kind in 'iu' and w.dtype.kind in 'iuf', '绑定需要每个显示顶点对应一行 ix 和 w')
    valid = (np.isfinite(w) & (w >= 0) & ((w == 0) | ((ix >= 0) & (ix < len(cage))))).all(1)
    valid &= np.abs(w.astype(float).sum(1) - 1) <= 1e-5
    active = valid[:, None] & (w > 0)
    used[ix[active]] = True
    invalid = np.flatnonzero(~valid)
    good = np.flatnonzero(valid)
    error = None
    if len(good):
        points = cage[np.where(active[good], ix[good], 0)]
        projected = np.einsum('ij,ijk->ik', w[good], points)
        error = _errors(np.linalg.norm(projected - v[good], axis=1), good, tolerance)
    return dict(invalid_vertices=len(invalid), examples=invalid[:10].tolist(),
                fully_unbound=_regions(v, f, ~valid[f].any(1)),
                partly_unbound=int((valid[f].any(1) & ~valid[f].all(1)).sum()),
                mapped_distance=error)


def audit(parts, control, surfaces, tolerance_mm, expected_components=None):
    positive(tolerance_mm, 'tolerance_mm')
    require(isinstance(surfaces, dict) and surfaces, '请指定要检查的显示网格')
    require(expected_components is None or type(expected_components) is int and expected_components > 0,
            'expected_components 需要正整数')
    cage, faces = _mesh(parts, control)
    require(np.all(igl.doublearea(cage, faces) > 0), '控制网有退化三角面，请先检查源数据')
    components = int(igl.facet_components(faces)[0])
    edges, counts = np.unique(np.sort(np.vstack([faces[:, [j-1, j]] for j in range(3)]), 1),
                              axis=0, return_counts=True)
    topology = dict(components=components, boundary_edges=int((counts == 1).sum()),
                    nonmanifold_edges=int((counts > 2).sum()), vertices=len(cage),
                    example_boundary=edges[counts == 1][:5].tolist())
    issues, unknown, reports = [], [], {}
    if expected_components is not None and components != expected_components:
        issues.append('component_count')
    if topology['nonmanifold_edges']:
        issues.append('nonmanifold_edges')
    used = np.zeros(len(cage), dtype=bool)
    for name, spec in surfaces.items():
        fields(spec, 'mesh binding')
        v, f = _mesh(parts, spec['mesh'])
        centers = v[f].mean(1)
        sq = igl.point_mesh_squared_distance(np.vstack((v, centers)), cage, faces)[0]
        dv, dc = np.split(np.sqrt(np.maximum(sq, 0)), [len(v)])
        far = (dc > tolerance_mm) | (dv[f] > tolerance_mm).any(1)
        report = dict(vertices=_errors(dv, np.arange(len(v)), tolerance_mm),
                      centers=_errors(dc, np.arange(len(f)), tolerance_mm),
                      gaps=_regions(v, f, far), binding=None)
        if far.any():
            issues.append(f'{name}.distance')
        if 'binding' in spec:
            bind = report['binding'] = _binding(spec['binding'], cage, v, f, used, tolerance_mm)
            if bind['invalid_vertices']:
                issues.append(f'{name}.binding')
            if bind['mapped_distance'] and bind['mapped_distance']['over']:
                issues.append(f'{name}.mapped_distance')
        else:
            unknown.append(name)
        reports[name] = report
    if not unknown:
        topology.update(unused_vertices=int((~used).sum()), example_unused=np.flatnonzero(~used)[:10].tolist(),
                        unused_regions=_regions(cage, faces, ~used[faces].any(1)))
        if not used.all():
            issues.append('unused_controls')
    return dict(state='review' if issues else 'geometry_only' if unknown else 'measured',
                control=topology, surfaces=reports, missing_bindings=unknown, issues=issues,
                tolerance_mm=tolerance_mm)
