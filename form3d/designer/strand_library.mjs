import { copy } from './strand_geometry.mjs';
import { element, svg, button, row, check, select } from './strand_widgets.mjs';
import { readStyle, protectGroups } from './strand_styles.mjs';

function styleIcon(config) {
  // A tiny front projection of the actual preset guides.
  const icon = svg('svg', { viewBox: '-197 -177 394 416', 'aria-hidden': 'true' });
  const locks = [...config.strands].sort((a, b) => b.points[3]?.[1] - a.points[3]?.[1]);
  function draw(lock) {
    const group = config.groups.find(g => g.id === lock.group);
    for (const sign of lock.mirror ? [1, -1] : [1]) {
      const pts = lock.points.map(([x, , z]) => [sign * x, -z]);
      const d = pts.map(([x, y], i) => (i ? 'L' : 'M') + x + ',' + y).join(' ');
      icon.append(svg('path', { d, fill: 'none', stroke: lock.color || group.color,
        'stroke-width': Math.max(lock.width * 1.15, 8), 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
    }
  }
  const rear = l => ['back', 'tails'].includes(config.groups.find(g => g.id===l.group)?.region) || l.group==='tails';
  locks.filter(rear).forEach(draw);
  icon.append(svg('ellipse', { cx: 0, cy: -7, rx: 97, ry: 121, fill: config.groups[0].color }),
    svg('ellipse', { cx: 0, cy: 24, rx: 73, ry: 82, fill: '#ffdfcd' }));
  for (const cx of [-32, 32]) icon.append(svg('circle', { cx, cy: 28, r: 8, fill: '#4e3445' }));
  locks.filter(l => !rear(l)).forEach(draw);
  return icon;
}

export function createLibrary(ctx, model, { block, slider }) {
  const { catalog, panel } = ctx;
  const { group, members, uid, load, save, preset } = model;
  function exportStyle(one) {
    const config = one ? { groups: [group()], strands: members() } : model.recipe;
    const asset = { format: catalog.format, template: ctx.template, kind: one ? 'group' : 'style', config };
    const title = one ? group().name : '发型';
    ctx.download(new Blob([JSON.stringify(asset, null, 2)], { type: 'application/json' }),
      'Form3D-' + title.replace(/[<>:"/\\|?*]/g, '-') + '.json');
  }
  async function importStyle(file) {
    if (!file) return;
    try {
      const data = JSON.parse((await file.text()).replace(/^\uFEFF/, ''));
      if (model.disposed) return;
      const config = readStyle(data, catalog);
      if (data.kind === 'group') {
        if (model.recipe.parametric) throw Error('当前为参数发型，请选择完整发型文件');
        if (model.recipe.groups.length >= 32 || model.recipe.strands.length + config.strands.length > 160)
          throw Error('合并后超出 32 个发组或 160 条发束');
        const id = uid('G');
        model.recipe.groups.push({ ...config.groups[0], id });
        for (const row of config.strands) model.recipe.strands.push({ ...row, id: uid('L'), group: id });
        model.ownerId = id;
        load(model.recipe);
      } else {
        const next = protectGroups(model.recipe, config, catalog);
        model.ownerId = model.selectedId = null;
        load(next);
      }
      model.scope = 'group';
      model.mode = 'select';
      save();
      ctx.frame('hair');
      ctx.toast(data.kind === 'group' ? '已添加发组' : '已载入发型');
    } catch (e) {
      ctx.toast(e instanceof SyntaxError ? '无法读取发型 JSON' : e.message, true);
    }
  }
  function files(parent) {
    const upload = element('input');
    upload.type = 'file';
    upload.accept = '.json,application/json';
    upload.hidden = true;
    upload.onchange = () => importStyle(upload.files[0]);
    const groupFile = button('存发组', () => exportStyle(true), '导出当前发组 JSON');
    groupFile.disabled = Boolean(model.recipe.parametric) || !group() || !members().length;
    row(parent, button('载入发型', () => { upload.value = ''; upload.click(); }, '载入发型或发组 JSON'),
      groupFile, button('存发型', () => exportStyle(false), '导出整套发型 JSON'), upload);
  }

  return function drawLibrary() {
    row(panel, button('生成短发', async () => {
      try {
        const { openBob } = await import('./hair_axes.mjs');
        await openBob(ctx.axisRequest);
      } catch (e) { ctx.toast(e.message, true); }
    }), button('中轴与分叉', async () => {
      try {
        const { openAxes } = await import('./hair_axes.mjs');
        await openAxes(ctx.axisRequest);
      } catch (e) { ctx.toast(e.message, true); }
    }));
    const library = block('发型库');
    if (catalog.parametric) {
      const start = config => {
        const next = copy(config);
        for (const g of next.groups) {
          const source = model.recipe.groups.find(s => s.region === g.region);
          if (source) for (const k of ['color','tipColor','shadeColor','sheenColor','dyeStart',
            'sheen','shineHeight','shineWidth','grain','ink','relief','shade','broken']) g[k] = source[k];
        }
        model.ownerId = 'front';
        model.selectedId = next.parametric.version === 3 ? 'sweep' : 'F0';
        model.expanded.delete('发型库');
        load(next);
        save();
      };
      const create = button('新建立体发束', () => start(catalog.parametric.config));
      create.disabled = model.recipe.groups.some(g => g.locked);
      if (catalog.sheets) {
        const list = row(library,element('span','fill','连续发面'));
        for (const item of catalog.sheets.presets) {
          const b = button(item.label, () => start(item.config));
          b.disabled = create.disabled;
          list.append(b);
        }
      }
      row(library, create);
    }
    const styles = element('div', 'styles');
    for (const option of catalog.presets.slice(1)) {
      const b = button(option.label, () => preset(option.id), option.label, model.recipe.preset === option.id);
      b.prepend(styleIcon(option.config));
      styles.append(b);
    }
    library.append(styles);
    files(library);
    const eyes = check('避开双眼', model.recipe.protectEyes, value => { model.recipe.protectEyes = value; save(); });
    eyes.firstChild.disabled = model.recipe.groups.some(g => g.locked);
    if (eyes.firstChild.disabled) eyes.title = '先解锁发组，再更改全局护眼设置';
    row(library, button('还原原发型', () => preset('original')), eyes);
    const audit = button('检查发束', async () => {
      audit.disabled = true;
      try {
        const { hair: h } = await ctx.checkHair();
        ctx.toast([h.locks + ' 束', '悬空 ' + h.detached.length, '反复弯折 ' + h.waves.length,
          ...(h.coverageChecked ? ['发根缺口 '+h.gaps.length, '过薄 '+h.flat.length] : []),
          '自交 ' + h.foldedLocks, '可见相交 ' + h.exposedPairs + ' 对', '内层相交 ' + h.hiddenPairs + ' 对',
          ...h.flat.slice(0,2).map(p => p.id), ...h.gaps.slice(0,1).map(p => '缺口方向 '+p.angle+'°'),
          ...h.detached.slice(0,2), ...h.waves.slice(0,2).map(w => w.id),
          ...h.crossings.slice(0,2).map(p => p.a+' / '+p.b)].join(' · '), !h.passed);
      } catch(e) { ctx.toast(e.message, true); }
      finally { audit.disabled = false; }
    });
    if (!model.recipe.parametric) row(library, audit, select([['off','手动检查'],['visible','拦截可见穿插'],
      ['strict','含内层检查']], model.recipe.guard || 'off', '发束检查模式', v => { model.recipe.guard = v; save(); }));
    if (!model.recipe.parametric) row(library, check('原刘海', model.recipe.base.front !== false, v => { model.recipe.base.front = v; save(); }),
      check('原后发', model.recipe.base.back !== false, v => { model.recipe.base.back = v; save(); }),
      check('底发', model.recipe.foundation, v => { model.recipe.foundation = v; save(); }));
    if (!model.recipe.parametric && model.recipe.foundation) {
      const cap = block('底发轮廓');
      for (const [k, label, step] of [['hem', '后颈高度', 1], ['forehead','前额高度',1], ['drop','头顶内收',.1],
        ['temple','鬓角起点',.01], ['side','鬓角终点',.01]]) {
        const limits = [...catalog.limits.cap[k]];
        if (k === 'temple') limits[1] = Math.min(limits[1], model.recipe.cap.side - .05);
        if (k === 'side') limits[0] = Math.max(limits[0], model.recipe.cap.temple + .05);
        slider(cap, model.recipe.cap, k, label, limits, step, step === .01 ? 'rad' : 'mm');
      }
    }
    return audit;
  };
}
