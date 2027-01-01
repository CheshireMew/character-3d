import { copy, dist, cumulative } from './strand_geometry.mjs';

// Presets, outfit changes, reset and standalone JSON imports all go through
// the same merge. Never trust an incoming unlocked copy of a protected group.
export function protectGroups(current, incoming, catalog) {
  const value = incoming ?? {};
  if (!catalog?.enabled && !catalog?.presets?.length) return copy(value);
  const expand = obj => {
    const id = obj?.preset || 'original';
    const base = catalog.presets.find(p => p.id === id);
    if (!base) throw Error('不存在的发型预设 ' + id);
    return copy({ ...base.config, ...obj });
  };
  const old = expand(current);
  const held = old.groups.filter(g => g.locked);
  if (!held.length && !Object.keys(value).length) return {};
  const next = expand(value);
  if (!held.length) return next;
  if (Boolean(old.parametric) !== Boolean(next.parametric) ||
      (old.parametric?.version === 3) !== (next.parametric?.version === 3)) return old;
  if (old.parametric) next.parametric = copy(old.parametric);
  const fixed = new Set(held.map(g => g.id));
  const protectedLocks = old.strands.filter(s => fixed.has(s.group));
  const ids = new Set(protectedLocks.map(s => s.id));
  next.groups = [...held, ...next.groups.filter(g => !fixed.has(g.id))];
  next.strands = [...protectedLocks, ...next.strands.filter(s => !fixed.has(s.group) && !ids.has(s.id))];
  next.protectEyes = old.protectEyes;
  if (next.preset === 'original') {
    for (const g of held) {
      if (!protectedLocks.some(s => s.group === g.id)) continue;
      if (g.region === 'front') next.base.front = false;
      if (['back', 'side', 'tail'].includes(g.region)) next.base.back = false;
    }
  }
  if (next.groups.length > 32 || next.strands.length > 160)
    throw Error('保留已锁发组后超出 32 个发组或 160 条发束');
  return next;
}

export function readStyle(asset, catalog) {
  const check = (pass, message) => { if (!pass) throw Error(message); };
  const record = value => value && typeof value === 'object' && !Array.isArray(value);
  check(asset?.format === catalog.format && ['style', 'group'].includes(asset.kind) && record(asset.config),
    '请选择 Form3D 导出的发型或发组 JSON');
  const cfg = asset.config, whole = asset.kind === 'style';
  const sheets = cfg.parametric?.version === 3;
  const engine = sheets ? catalog.sheets : catalog.parametric;
  const allowed = whole ? ['preset', 'base', 'protectEyes', 'foundation', 'cap', 'groups', 'strands',
    'parametric','guard'] : ['groups', 'strands'];
  check(Object.keys(cfg).every(k => allowed.includes(k)), '发型有未知字段');
  if ('guard' in cfg) check(['off','visible','strict'].includes(cfg.guard), '发束检查模式无效');
  if ('parametric' in cfg) {
    const limits = engine?.settings;
    check(record(cfg.parametric) && limits && cfg.foundation && !cfg.base?.front && !cfg.base?.back &&
      [1,2,3].includes(cfg.parametric.version ?? 1) &&
      Object.keys(cfg.parametric).every(k => k === 'version' || Object.hasOwn(limits,k)) &&
      Object.entries(limits).every(([k,[lo,hi]]) => Number.isFinite(cfg.parametric[k]) &&
        cfg.parametric[k] >= lo && cfg.parametric[k] <= hi), '参数发型设置无效');
  }
  if (whole) {
    check(catalog.presets.some(p => p.id === cfg.preset) && record(cfg.base) &&
      Object.entries(cfg.base).every(([key, value]) => ['front', 'back'].includes(key) && typeof value === 'boolean') &&
      typeof cfg.protectEyes === 'boolean' && typeof cfg.foundation === 'boolean', '缺少发型预设或底发开关');
    if (cfg.cap !== undefined) {
      check(record(cfg.cap) && Object.entries(cfg.cap).every(([k, x]) => {
        const range = catalog.limits.cap?.[k];
        return range && Number.isFinite(x) && x >= range[0] && x <= range[1];
      }), '底发参数无效');
      const cap = {...catalog.presets.find(p => p.id === cfg.preset).config.cap, ...cfg.cap};
      check(cap.side > cap.temple + .04, '底发侧边应在鬓角之后');
    }
  }
  const groups = new Set();
  for (const type of ['group', 'strand']) {
    const rows = cfg[type + 's'], group = type === 'group';
    const simple = !group && cfg.parametric;
    const defaults = simple ? engine.defaults : catalog.defaults[type];
    const limits = simple ? engine.limits : catalog.limits[type];
    const ids = group ? groups : new Set();
    const fields = new Set(['id','name',...Object.keys(defaults),...(group ? [] :
      simple ? ['group'] : ['group','points','color','tipColor'])]);
    check(Array.isArray(rows) && rows.length <= (group ? 32 : 160), '发组或发束数量无效');
    if (group && !whole) check(rows.length === 1, '独立发组文件应只有一组');
    for (const row of rows) {
      check(record(row) && typeof row.id === 'string' && /^[a-z][a-z0-9_-]{0,47}$/i.test(row.id) &&
        !ids.has(row.id) && (!('name' in row) || (typeof row.name === 'string' && row.name.length <= 64)),
      '发组或发束编号、名称无效');
      ids.add(row.id);
      for (const [key, value] of Object.entries(row)) {
        check(fields.has(key), '不支持的发型参数 ' + key);
        if (key in limits) {
          const [a, b] = limits[key];
          check(Number.isFinite(value) && value >= a && value <= b &&
            (key !== 'bones' || Number.isInteger(value)), '超出范围的发型参数 ' + key);
        } else if (typeof defaults[key] === 'boolean') {
          check(typeof value === 'boolean', '无效的开关 ' + key);
        } else if (key.toLowerCase().endsWith('color')) {
          check(typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value), '无效发色');
        }
      }
      const item = { ...defaults, ...row };
      if (group) {
        check(typeof item.region === 'string' && Object.hasOwn(catalog.regions, item.region), '发区无效');
        if (item.guide != null) check(Array.isArray(item.guide) && item.guide.length === 7 &&
          item.guide.every(strip => Array.isArray(strip) && strip.length === 7 && strip.every(p =>
            Array.isArray(p) && p.length === 3 && p.every(x => Number.isFinite(x) && Math.abs(x) <= 1800))),
          '引导网格需要 7 行 7 列三维点');
      } else if (sheets) {
        check(groups.has(item.group) && Number.isInteger(item.order), '发组编号或层次无效');
        if (item.rails != null) check(record(item.rails) &&
          [['edges',3,16],['marks',4,256]].every(([k,n,max]) => Array.isArray(item.rails[k]) &&
            item.rails[k].length>=2 && item.rails[k].length<=max && item.rails[k].every(line =>
              Array.isArray(line) && line.length===n && line.every(Number.isFinite))), '发束描线数据无效');
        check(Array.isArray(item.tips) && item.tips.length > 0 && item.tips.length <= 24 &&
          item.tips.every(tip => record(tip) && Object.entries(tip).every(([k,v]) => {
            const range = engine.tipLimits[k];
            return range && Number.isFinite(v) && v >= range[0] && v <= range[1] &&
              (k !== 'fork' || !v || v >= 25);
          })), '发梢参数无效');
      } else if (simple) {
        if (item.profile) check(Object.hasOwn(catalog.parametric.profiles,item.profile),'发束截面类型无效');
        check(groups.has(item.group) && (!item.split || item.split >= 32), '发组编号或分叉起点无效');
      } else {
        for (const key of ['sections', 'spans']) {
          const data = item[key];
          if (data == null) continue;
          const ranges = key === 'sections' ? catalog.limits.section : [[0,100],[-300,300],[-300,300],[-300,300]];
          check(Array.isArray(data) && data.length >= 2 && data.length <= (key === 'sections' ? 32 : 64) &&
            data.every((v,i) => Array.isArray(v) && v.length === ranges.length &&
              v.every((x,j) => Number.isFinite(x) && x >= ranges[j][0] && x <= ranges[j][1]) &&
              (!i || (key === 'sections' ? v[0] - data[i-1][0] >= .1 - 1e-8 : v[0] > data[i-1][0])) &&
              (key !== 'spans' || i === data.length-1 || Math.hypot(...v.slice(1)) > .01)) &&
            data[0][0] === 0 && data.at(-1)[0] === 100, '截面或边线数据无效');
        }
        check(!item.split || item.split >= 25, '分叉应从 25% 之后开始');
        check(groups.has(item.group) && typeof item.profile === 'string' && Object.hasOwn(catalog.profiles, item.profile) &&
          typeof item.kind === 'string' && Object.hasOwn(catalog.kinds, item.kind), '发束所属组或截面无效');
        const pts = item.points;
        check(Array.isArray(pts) && pts.length >= 2 && pts.length <= 64 && pts.every((p, i) =>
          Array.isArray(p) && p.length === 3 && p.every(x => Number.isFinite(x) && Math.abs(x) <= 1800) &&
          (!i || dist(p, pts[i - 1]) > .05)) && cumulative(pts).at(-1) >= 3, '发束控制点无效');
      }
    }
  }
  if (sheets) check(['back','fringe'].every(id =>
    cfg.strands.some(s => s.id === id && s.group === 'back' && s.visible !== false)), '缺少相连的前后底层');
  return copy(cfg);
}
