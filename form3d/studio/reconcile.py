"""Check selected channels against their approved sources, every other channel against baseline."""
from contextlib import ExitStack

from ..validation import require
from . import compare, catalog as reg


def channel(key):
    if key.startswith('texture/') or key == 'material':
        return 'material'
    if key.startswith('TEXCOORD_'):
        return 'uv'
    if key.startswith('COLOR_'):
        return 'color'
    if key in ('position', 'NORMAL', 'TANGENT'):
        return 'shape'
    if key.startswith(('WEIGHTS_', 'JOINTS_')) or key == 'skeleton':
        return 'rig'
    return key


def requests(take):
    require(isinstance(take, list) and take, '请逐项指定来源版本、网格名和通道')
    rules = {}
    for row in take:
        require(isinstance(row, list) and len(row) == 3 and all(isinstance(s, str) and s for s in row),
                'take 每项为 [来源版本, 网格名, 通道]')
        version, mesh, group = row
        require(group in ('shape', 'uv', 'color', 'material', 'rig', 'morph', 'whole'),
                '通道可用 shape、uv、color、material、rig、morph 或 whole')
        plan = rules.setdefault(mesh, {})
        require(group not in plan and 'whole' not in plan and not (group == 'whole' and plan),
                f'{mesh} 重复指定或整件与分通道混用')
        plan[group] = version
    return rules


def present(asset, name, group):
    mesh = asset.meshes[name]
    if group in ('shape', 'whole'):
        return bool(mesh['primitives'])
    if group == 'rig':
        return any('skin' in asset.d['nodes'][i] for i in asset.instances[name])
    if group == 'morph':
        return any(p.get('targets') for p in mesh['primitives'])
    if group == 'material':
        return any('material' in p for p in mesh['primitives'])
    return any(channel(k) == group for p in mesh['primitives'] for k in p['attributes'])


def evaluate(base, candidate, sources, rules):
    delta = compare.compare(base, candidate)
    changed = {k: v['changes'] for k, v in delta['changed'].items()}
    extra, records, retest = {}, [], []
    for name, keys in changed.items():
        selected = rules.get(name, {})
        unplanned = [k for k in keys if channel(k) not in selected and 'whole' not in selected]
        if unplanned:
            extra[name] = unplanned
        if name in candidate.meshes and present(candidate, name, 'morph') and any(
                channel(k) in ('shape', 'topology', 'rig', 'morph', 'meshSettings', 'primitives') for k in keys):
            retest.append(name)

    # Compare each donor only for the meshes requested. A match on the chosen
    # layer never excuses changes to the rest of the candidate.
    cache = {}
    for name, plan in rules.items():
        for group, version in plan.items():
            donor = sources[version]
            require(name in donor.meshes and present(donor, name, group),
                    f'来源 {version} 缺少 {name} 的 {group}')
            require(all(p.get('mode', 4) == 4 and not p.get('extensions')
                        for p in donor.meshes[name]['primitives']), f'{version} 的 {name} 未提供普通三角图元')
            require(name in base.meshes or group == 'whole', f'基准缺少 {name}，新增网格须按 whole 核对')
            if (version, name) not in cache:
                cache[version, name] = [
                    compare.mesh_delta(other, donor, name, {}, {})['changes']
                    if name in other.meshes else ['absent'] for other in (base, candidate)]
            old, new = cache[version, name]

            def relevant(keys):
                return [k for k in keys if group == 'whole' or channel(k) == group]

            def labels(asset):
                return asset.meshes[name].get('extras', {}).get('targetNames')

            if name not in candidate.meshes:
                state = 'missing'
            elif group == 'morph' and labels(candidate) != labels(donor):
                state = 'incompatible'
            elif group != 'whole' and any(k in ('topology', 'primitives') for k in old + new):
                state = 'incompatible'
            elif not relevant(new):
                state = 'adopted' if relevant(old) else 'already_present'
            else:
                state = 'diverged' if relevant(changed.get(name, [])) else 'missing'
            records.append(dict(mesh=name, source=version, channel=group, state=state,
                                versus_source=new, base_versus_source=old))
    scene = [k for k in delta['scene'] if k.split('.')[-1] not in ('id', 'revision')]
    blockers = [f"{r['mesh']}.{r['channel']} {r['state']}" for r in records
                if r['state'] not in ('already_present', 'adopted')]
    blockers.extend(f"{n} 额外变化 {', '.join(keys)}" for n, keys in extra.items())
    if delta['clips']:
        blockers.append('内嵌动作变化')
    if scene:
        blockers.append('场景配置变化')
    return dict(passed=not blockers, checks=records, unexpected=extra, changed=changed,
                scene=delta['scene'], clips=delta['clips'], retest_expressions=retest, blockers=blockers)


def reconcile(against, version, take, character=None):
    require(all(isinstance(s, str) and s for s in (against, version)), '请指定基准和候选播放版本')
    rules = requests(take)
    require(all(row[0] != version for row in take), '请指定独立的来源版本，不能拿候选自己作来源')
    names = dict.fromkeys([against, version] + [row[0] for row in take])
    items = {}
    with ExitStack() as context:
        assets = {}
        for key in names:
            item = reg.selection(character, key)
            character = item['character']
            compare.readable(item)
            items[key] = item
            assets[key] = context.enter_context(compare.opened(item))
        result = evaluate(assets[against], assets[version], assets, rules)
    a, b = items[against], items[version]
    deps = [k for k in sorted((a['files'].keys() | b['files'].keys()) - {'master', 'runtime'})
            if a['files'].get(k) != b['files'].get(k)]
    if deps or a['adapter'] != b['adapter']:
        result['blockers'].append('播放适配器或外部依赖变化')
    compare.check_inputs(items.values())
    passed = not result['blockers']
    return dict(result, state='pass' if passed else 'fail', passed=passed, character=character, against=against,
                version=version, dependencies=deps, active=b['active'])
