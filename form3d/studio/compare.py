"""Compare two registered playback assets without activating either of them."""
import mmap
from contextlib import contextmanager
from pathlib import Path

import numpy as np

from ..glb_accessors import BufferData
from ..validation import require
from . import catalog as reg
from .compare_inputs import check_inputs, readable


@contextmanager
def opened(item):
    path = Path(item['files']['runtime']['path'])
    with geometry_file(path) as raw:
        yield Asset(raw.d, raw.data, raw.offset)


@contextmanager
def geometry_file(path):
    """Read accessors without requiring the mesh names used for Studio correspondence."""
    doc, start = reg.playback_container(path)
    require(len(doc['buffers']) == 1 and 'uri' not in doc['buffers'][0], '需要单个内嵌 GLB 缓冲区')
    with path.open('rb') as fp, mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ) as buf:
        yield BufferData(doc, buf, start)


class Asset(BufferData):
    def __init__(self, doc, data, offset=0):
        super().__init__(doc, data, offset)
        self.scene = doc['scenes'][doc.get('scene', 0)]
        self.meshes = {}
        self.instances = {}
        self.parents = {}
        for i, mesh in enumerate(doc['meshes']):
            name = mesh.get('name')
            require(name and name not in self.meshes, '两版均需有唯一的网格名称，不能按排列顺序猜测')
            self.meshes[name] = mesh
            self.instances[i] = []
        for i, node in enumerate(doc['nodes']):
            if 'mesh' in node:
                self.instances[node['mesh']].append(i)
            for child in node.get('children', []):
                require(child not in self.parents, '节点存在多个父级')
                self.parents[child] = i
        self.instances = {name: self.instances[i] for i, name in enumerate(self.meshes)}
        self.rigs = {}
        # Resolve the legacy HairFlow41 metadata in memory only. The original
        # files stay playable and all other ranges still undergo strict checks.
        if 'NX_Shoes' in self.meshes and 'nyxie' in (self.scene.get('extras') or {}):
            from .roles.nyxie.shoe_ranges import repair_shoe_ranges
            for p in self.meshes['NX_Shoes']['primitives']:
                count = doc['accessors'][p['attributes']['POSITION']]['count']
                if count == 25116 and self.ranges(p):
                    repair_shoe_ranges(p, count, self.triangles(p))

    def image(self, index):
        im = self.d['images'][index]
        if 'uri' in im:
            return im['uri']
        start, v = self.view(im['bufferView'])
        return im.get('mimeType'), self.data[start:start+v['byteLength']]

    def material(self, prim):
        """Resolve references, so repacking alone does not change a material."""
        images = {}

        def resolve(value, path=''):
            if isinstance(value, list):
                return [resolve(v, f'{path}/{i}') for i, v in enumerate(value)]
            if not isinstance(value, dict):
                return value
            if path.lower().endswith('texture') and 'index' in value:
                tex = self.d['textures'][value['index']]
                require(not tex.get('extensions'), '暂不支持扩展纹理来源')
                images[path] = tex['source']
                sampler = self.d['samplers'][tex['sampler']] if 'sampler' in tex else {}
                return dict(value, index=path, sampling=sampler)
            return {k: resolve(v, f'{path}/{k}') for k, v in value.items() if k != 'name'}

        settings = resolve(self.d['materials'][prim['material']]) if 'material' in prim else {}
        return settings, images

    def lineage(self, index):
        chain = []
        while index is not None:
            require(len(chain) < len(self.d['nodes']), '节点存在循环')
            n = self.d['nodes'][index]
            chain.append({k: v for k, v in n.items() if k not in {'children', 'mesh', 'skin'}})
            parent = self.parents.get(index)
            if parent is None:
                chain.append(index in self.scene['nodes'])
            index = parent
        return chain

    def rig(self, index):
        if index is None:
            return None, None
        if index not in self.rigs:
            skin = self.d['skins'][index]
            joints = [self.lineage(i) for i in skin['joints']]
            root = self.lineage(skin.get('skeleton'))
            bind = self.array(skin['inverseBindMatrices']) if 'inverseBindMatrices' in skin else None
            self.rigs[index] = ((root, joints), bind)
        return self.rigs[index]

    def triangles(self, p):
        require(p.get('mode', 4) == 4 and not p.get('extensions'), '需要未压缩的三角图元')
        n = self.d['accessors'][p['attributes']['POSITION']]['count']
        indices = self.array(p['indices']).ravel() if 'indices' in p else np.arange(n)
        require(indices.size and indices.size % 3 == 0 and indices.dtype.kind in 'iu' and
                indices.min() >= 0 and indices.max() < n, '三角面索引无效')
        return indices.reshape(-1, 3).astype(np.int64, copy=False)

    @staticmethod
    def ranges(p):
        extra = p.get('extras') or {}
        return extra.get('partRanges', extra.get('atelierRanges', {})) if isinstance(extra, dict) else {}

    def groups(self, p):
        """Resolve authored half-open vertex ranges to faces. Never infer parts from their order."""
        ranges = self.ranges(p)
        require(isinstance(ranges, dict), 'partRanges 应为分组名到顶点区间的映射')
        if not ranges:
            return {}
        n = self.d['accessors'][p['attributes']['POSITION']]['count']
        owner = np.full(n, -1, dtype=int)
        labels = []
        for name, spans in ranges.items():
            require(isinstance(name, str) and name and isinstance(spans, list) and spans,
                    '网格分区名或区间为空')
            for span in spans:
                require(isinstance(span, list) and len(span) == 2 and all(type(i) is int for i in span)
                        and 0 <= span[0] < span[1] <= n, '网格分区越界', group=name)
                subset = owner[slice(*span)]
                require((subset == -1).all(), '网格分区重叠', group=name)
                subset[:] = len(labels)
                labels.append(name)
        faces = self.triangles(p)
        tags = owner[faces]
        a, b, c = faces.T
        ids = np.flatnonzero((tags[:, 0] >= 0) & (tags == tags[:, :1]).all(1)
                             & (a != b) & (b != c) & (a != c))
        keys = tags[ids, 0]
        ordered = faces[ids[np.argsort(keys, kind='stable')]]
        groups = {name: [] for name in ranges}
        offset = 0
        for name, count in zip(labels, np.bincount(keys, minlength=len(labels))):
            groups[name].append(ordered[offset:offset+count])
            offset += count
        return groups

    def totals(self):
        vertices = triangles = 0
        parts = {}
        for name, m in self.meshes.items():
            nv = nt = 0
            groups = {}
            for p in m['primitives']:
                i = p['attributes']['POSITION']
                nv += self.d['accessors'][i]['count']
                nt += self.d['accessors'][p.get('indices', i)]['count']//3
                for key, pieces in self.groups(p).items():
                    groups.setdefault(key, []).extend(len(f) for f in pieces)
            vertices += nv
            triangles += nt
            parts[name] = dict(vertices=nv, triangles=nt, groups=groups,
                               instances=sum(self.lineage(i)[-1] for i in self.instances[name]),
                               morphs=max((len(p.get('targets', [])) for p in m['primitives']), default=0))
        return dict(meshes=len(self.meshes), vertices=vertices, triangles=triangles,
                    clips=len(self.d.get('animations', [])), parts=parts)


def different(a, b, left, right):
    return left.keys() != right.keys() or any(
        not np.array_equal(a.array(i), b.array(right[k])) for k, i in left.items())


def joint_delta(a, b, pair):
    l, x = a.rig(pair[0])
    r, y = b.rig(pair[1])
    if l is None or r is None:
        return {} if l == r else None
    if l[0] != r[0] or len(l[1]) != len(r[1]) or (x is None) != (y is None):
        return None
    return {i: new[0].get('name', f'#{i}') for i, (old, new) in enumerate(zip(l[1], r[1]))
            if old != new or (x is not None and not np.array_equal(x[i], y[i]))}


def influences(asset, mesh, changed):
    # A moved accessory joint on a shared skeleton does not move every mesh.
    hits = set()
    for p in mesh['primitives']:
        attrs = p['attributes']
        for k in attrs:
            if k.startswith('JOINTS_'):
                joints = asset.array(attrs[k])
                weights = asset.array(attrs[k.replace('JOINTS_', 'WEIGHTS_')])
                hits.update(np.unique(joints[weights > 0]).tolist())
    return {changed[i] for i in hits & changed.keys()}


def mesh_delta(a, b, name, textures, skins):
    old, new = a.meshes[name], b.meshes[name]
    issues = set()
    steps, joints = [], set()
    nodes, others = a.instances[name], b.instances[name]
    if len(nodes) != len(others):
        issues.add('instances')
    for i, j in zip(nodes, others):
        if a.lineage(i) != b.lineage(j):
            issues.add('node')
        pair = a.d['nodes'][i].get('skin'), b.d['nodes'][j].get('skin')
        if pair not in skins:
            skins[pair] = joint_delta(a, b, pair)
        if skins[pair] is None:
            issues.add('skeleton')
        elif skins[pair]:
            joints.update(influences(a, old, skins[pair]))
            joints.update(influences(b, new, skins[pair]))
    if any(old.get(k) != new.get(k) for k in ('extras', 'weights', 'extensions')):
        issues.add('meshSettings')
    if len(old['primitives']) != len(new['primitives']):
        issues.add('primitives')
    morphs = []
    for no, (p, q) in enumerate(zip(old['primitives'], new['primitives'])):
        if a.ranges(p) != b.ranges(q):
            issues.add('partRanges')
        x, y = p['attributes'], q['attributes']
        v, w = a.array(x['POSITION']), b.array(y['POSITION'])
        same = len(v) == len(w) and ('indices' in p) == ('indices' in q)
        if same and 'indices' in p:
            same = np.array_equal(a.array(p['indices']), b.array(q['indices']))
        if not same:
            issues.add('topology')
        if not np.array_equal(v, w):
            issues.add('position')
            record = dict(primitive=no, vertices=[len(v), len(w)], comparable=same)
            if same:
                moved = np.any(v != w, axis=1)
                delta = np.linalg.norm(w[moved].astype(float)-v[moved], axis=1)
                points = v[moved].astype(float)*1000
                record.update(moved=int(moved.sum()), max_mm=float(delta.max()*1000),
                              before_bounds_mm=[points.min(0).tolist(), points.max(0).tolist()])
            steps.append(record)
        for key in sorted((x.keys() | y.keys())-{'POSITION'}):
            if key not in x or key not in y or not np.array_equal(a.array(x[key]), b.array(y[key])):
                issues.add(key)
        left, right = p.get('targets', []), q.get('targets', [])
        labels = new.get('extras', {}).get('targetNames', [])
        for k in range(max(len(left), len(right))):
            if k >= min(len(left), len(right)) or different(a, b, left[k], right[k]):
                issues.add('morph')
                morphs.append(dict(primitive=no, index=k, name=labels[k] if k < len(labels) else None))
        mat1, refs1 = a.material(p)
        mat2, refs2 = b.material(q)
        if mat1 != mat2:
            issues.add('material')
        for slot in refs1.keys() | refs2.keys():
            pair = refs1.get(slot), refs2.get(slot)
            if pair not in textures:
                textures[pair] = None in pair or a.image(pair[0]) != b.image(pair[1])
            if textures[pair]:
                issues.add('texture'+slot)
    details = {}
    if joints:
        issues.add('skeleton')
        details['joints'] = sorted(joints)
    if steps:
        details['positions'] = steps
    if morphs:
        details['targets'] = morphs
    return dict(changes=sorted(issues), **details)


def clip_delta(a, b):
    def clips(asset):
        result = {}
        for i, clip in enumerate(asset.d.get('animations', [])):
            key = clip.get('name') or f'#{i}'
            require(key not in result, '动作重名，无法确定两版的对应关系')
            result[key] = clip
        return result

    def changed(x, y):
        if len(x['channels']) != len(y['channels']):
            return True
        seen = set()
        for c, d in zip(x['channels'], y['channels']):
            if c['target'] != d['target']:
                return True
            i = c['target'].get('node')
            if i is not None and a.d['nodes'][i].get('name') != b.d['nodes'][i].get('name'):
                return True
            s, t = x['samplers'][c['sampler']], y['samplers'][d['sampler']]
            if s.get('interpolation', 'LINEAR') != t.get('interpolation', 'LINEAR'):
                return True
            for field in ('input', 'output'):
                pair = s[field], t[field]
                if pair not in seen and not np.array_equal(a.array(pair[0]), b.array(pair[1])):
                    return True
                seen.add(pair)
        return False

    left, right = clips(a), clips(b)
    return sorted(n for n in left.keys() | right.keys() if n not in left or n not in right or changed(left[n], right[n]))


def rgb_only(a, b, name):
    for p, q in zip(a.meshes[name]['primitives'], b.meshes[name]['primitives']):
        x, y = (r['attributes'].get('COLOR_0') for r in (p, q))
        if x is None or y is None:
            if x != y:
                return False
            continue
        c, d = a.array(x), b.array(y)
        if c.shape != d.shape or c.shape[1] not in (3, 4) or not np.array_equal(c[:, 3:], d[:, 3:]):
            return False
    return True


def compare(a, b, protect=(), materials_only=False, appearance_only=False):
    require(not (materials_only and appearance_only), '严格材质检查和外观检查只能选择一个')
    for asset in (a, b):
        for m in asset.meshes.values():
            require(all(p.get('mode', 4) == 4 and not p.get('extensions') for p in m['primitives']),
                    '对比仅支持未压缩、无扩展的三角图元')
    left, right = a.meshes.keys(), b.meshes.keys()
    require(set(protect) <= left, '基准版缺少要保护的网格 ' + ', '.join(sorted(set(protect)-left)))
    changes = {n: dict(changes=['removed']) for n in sorted(left-right)}
    changes.update({n: dict(changes=['added']) for n in sorted(right-left)})
    textures, skins = {}, {}
    for name in sorted(left & right):
        part = mesh_delta(a, b, name, textures, skins)
        if part['changes']:
            changes[name] = part
    blocked = {}
    for name, change in changes.items():
        changed = change['changes']
        if name in protect:
            blocked[name] = list(changed)
        elif materials_only or appearance_only:
            other = [k for k in changed if k != 'material' and not k.startswith('texture/')]
            if appearance_only and other == ['COLOR_0'] and rgb_only(a, b, name):
                other = []
            if other:
                blocked[name] = other
    x, y = a.scene.get('extras', {}), b.scene.get('extras', {})
    scene = list(metadata(x, y))
    if 'nyxie.look.goldFinish' in scene:
        for name in set(protect) & {'NX_Details', 'NX_Shoes'}:
            blocked.setdefault(name, []).append('nyxie.look.goldFinish')
    clips = clip_delta(a, b)
    return dict(changed=changes, unchanged=sorted((left & right) - changes.keys()),
                clips=clips, scene=scene, violations=blocked)


def metadata(x, y, prefix=''):
    for field in sorted(x.keys() | y.keys()):
        if field in x and field in y and x[field] == y[field]:
            continue
        path = prefix + field
        if isinstance(x.get(field), dict) and isinstance(y.get(field), dict):
            yield from metadata(x[field], y[field], path+'.')
        else:
            yield path


def group_checks(parts, expected):
    for name, labels in expected.items():
        part = parts.get(name, {})
        for label, count in labels.items():
            faces = part.get('groups', {}).get(label, [])
            instances = part.get('instances', 0)
            issue = None
            if not instances:
                issue = '网格未装入默认场景'
            elif not faces:
                issue = '找不到该分区的记录'
            elif len(faces) != count:
                issue = f'要求 {count} 段，实际 {len(faces)} 段'
            elif not all(faces):
                issue = f'第 {faces.index(0)+1} 段缺少完整三角面'
            yield dict(mesh=name, group=label, expected=count, triangles=faces, instances=instances,
                       passed=issue is None, issue=issue)


def versions(against, character=None, version=None, protect=None, materials_only=False,
             appearance_only=False, expect_groups=None, **pictures):
    require(isinstance(against, str) and against, '请指定基准版本')
    protect = [] if protect is None else protect
    require(isinstance(protect, list) and all(isinstance(n, str) and n for n in protect)
            and type(materials_only) is bool and type(appearance_only) is bool, '请核对保护的网格名称和材质选项')
    if expect_groups is not None:
        require(isinstance(expect_groups, dict) and expect_groups and
                all(isinstance(n, str) and n and isinstance(labels, dict) and labels and
                    all(isinstance(k, str) and k and type(count) is int and count > 0
                        for k, count in labels.items()) for n, labels in expect_groups.items()),
                'expect_groups 需要按网格、分区名给出正整数数量')
    base = reg.selection(character, against)
    target = reg.selection(base['character'], version)
    items = [base, target]
    for item in items:
        readable(item)
    with opened(base) as a, opened(target) as b:
        result = compare(a, b, protect, materials_only, appearance_only)
        finish_change = 'nyxie.look.goldFinish' in result['scene'] and all(
            asset.scene['extras']['nyxie']['look'].get('goldFinish') in (None, 'polished')
            for asset in (a, b))
        for k, item, asset in zip(('before', 'after'), items, (a, b)):
            result[k] = dict(version=item['version'], active=item['active'], origin=item.get('origin'),
                             runtime=item['files']['runtime']['path'], project=item.get('project'),
                             currentHead=item['currentHead'], synchronized=item['synchronized'], **asset.totals())
    deps = sorted(k for k in (base['files'].keys() | target['files'].keys()) - {'master', 'runtime'}
                  if base['files'].get(k) != target['files'].get(k))
    external = base['adapter'] != target['adapter'] or bool(deps)
    result.update(character=base['character'], dependencies=deps, adapterChanged=base['adapter'] != target['adapter'],
                  protected=protect, materialsOnly=materials_only, appearanceOnly=appearance_only)
    reasons = []
    style_guard = materials_only or appearance_only
    if expect_groups:
        result['groups'] = list(group_checks(result['after']['parts'], expect_groups))
        for row in result['groups']:
            if not row['passed']:
                reasons.append(f"{row['mesh']} / {row['group']} {row['issue']}")
    if result['violations']:
        reasons.append('网格 ' + ', '.join(result['violations']))
    if (protect or style_guard) and external:
        reasons.append('演播室适配器或外部依赖变化')
    if style_guard and result['clips']:
        reasons.append('内嵌动作变化')
    if style_guard and any(k.split('.')[-1] not in ('id', 'revision') and
                           not (appearance_only and finish_change and k == 'nyxie.look.goldFinish') for k in result['scene']):
        reasons.append('场景配置变化')
    result.update(blockers=reasons, passed=not reasons if protect or style_guard or expect_groups else None)
    if result['passed'] is not None:
        result['state'] = 'pass' if result['passed'] else 'fail'
    if any(v is not None and v is not False for v in pictures.values()):
        from .compare_views import sheet
        result['preview'] = sheet(items, **pictures)
    check_inputs(items)
    return result
