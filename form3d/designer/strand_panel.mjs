import { copy, mirror, plus } from './strand_geometry.mjs';
import { createFields, element, button, row, select, check, number } from './strand_widgets.mjs';
import { createSections } from './strand_sections.mjs';
import { createLibrary } from './strand_library.mjs';

export function createStrandPanel(ctx, model, render) {
  const { catalog, panel } = ctx;
  const { brush, selected, group, members, uid, add, choose, synchronise, save, stop, fillGuide } = model;
  const fields = createFields(panel, model.expanded, save);
  const { block, slider } = fields;
  const drawLibrary = createLibrary(ctx, model, fields);
  const { parametricPanel, surfacePanel, strandPanel, groupPanel, inkPanel, dynamicsPanel } =
    createSections(ctx, model, fields, panelView);

  function guidePanel(tools, g) {
    const guide = button('引导网格', () => {
      stop();
      model.scope = 'group';
      model.mode = model.mode === 'guide' ? 'select' : 'guide';
      if (model.mode === 'guide' && !g.guide) {
        g.guide = copy(catalog.guides[g.region]);
        save();
      } else panelView();
    }, '编辑当前发组的绘制曲面', model.mode === 'guide');
    guide.disabled = !g.visible;
    const line = row(tools, guide);
    if (g.guide && model.mode !== 'guide') line.append(check('贴网绘制', brush.drawGuide, v => { brush.drawGuide = v; panelView(); }));
    if (model.mode !== 'guide' || !g.guide) return;
    line.append(button('沿网绘制', () => { model.mode = 'draw'; brush.drawGuide = true; panelView(); }));
    row(tools, select([['point','拖动单点'],['row','拖动整行'],['column','拖动整列']],
      brush.guideScope, '网格编辑范围', v => { brush.guideScope = v; }),
    check('带动发束', g.guideFollow, v => { g.guideFollow = v; save(); }));
    if (g.guideFollow) slider(tools, g, 'guideRadius', '联动范围', catalog.limits.group.guideRadius, 1, 'mm');
    const count = number('沿网生成数量', brush.guideCount, 1, 20, 1, n => { brush.guideCount = Math.round(n); panelView(); });
    row(tools, count, check('镜像', brush.mirrorDraw, v => { brush.mirrorDraw = v; }),
      button('沿网生成', () => fillGuide(g)));
    row(tools, button('翻转网格', () => { g.guide = g.guide.map(r => r.map(mirror)); save(); }),
      button('重建', () => { g.guide = copy(catalog.guides[g.region]); save(); }),
      button('移除', () => { g.guide = null; model.mode = 'select'; save(); }));
  }

  function panelView() {
    const top = panel.scrollTop;
    panel.replaceChildren();
    const audit = drawLibrary();
    const tools = block('发束工具');
    const g = group();
    const s = selected();
    const pickGroup = select(model.recipe.groups.map(o => [o.id, o.name + ' · ' +
      model.recipe.strands.filter(l => l.group === o.id).length]), model.ownerId, '选择发组', id => {
        model.ownerId = id;
        model.selectedId = members()[0]?.id;
        model.mode = 'select';
        synchronise();
        panelView();
      });
    const plusGroup = button('＋', () => {
      const id = uid('G');
      model.recipe.groups.push({ ...catalog.defaults.group, id, name: '新发组 ' + model.serial, region: 'side', illustrated: true });
      model.ownerId = id;
      model.scope = 'group';
      save();
    }, '新建发组');
    plusGroup.disabled = model.recipe.groups.length >= 32;
    row(tools, pickGroup, model.recipe.parametric ? audit : plusGroup);
    if (!g) { render(); return; }
    const visible = check('显示发组', g.visible, value => { g.visible = value; save(); });
    visible.firstChild.disabled = g.locked || (model.recipe.parametric?.version === 3 && g.id === 'back');
    row(tools, visible, check('锁定发组', g.locked, value => {
      if (g.locked && !value) ctx.unlockStrandGroup(g.id);
      g.locked = value;
      save();
    }));
    if (g.locked) { render(); return; }
    if (model.recipe.parametric) {
      parametricPanel(tools,g,s);
      panel.scrollTop = top;
      render();
      return;
    }
    const modes = row(tools);
    modes.classList.add('strand-modes');
    for (const [id, title] of [['select', '选取'], ['draw', '绘制'], ['edit', '控点'],
      ['comb', '梳理'], ['flow', '主发流'], ['outline', '整组轮廓']]) {
      const b = button(title, () => {
        stop();
        model.mode = id;
        if (id === 'edit') model.scope = 'strand';
        if (['flow', 'outline'].includes(id)) model.scope = 'group';
        panelView();
      }, title, model.mode === id);
      b.disabled = !g.visible || (id === 'edit' && !s?.visible) ||
        (['flow', 'outline', 'comb'].includes(id) && !members().some(q => q.visible));
      modes.append(b);
    }
    guidePanel(tools, g);
    if (model.mode === 'flow' || model.mode === 'outline') {
      const range = element('input', 'range');
      Object.assign(range, { type: 'range', min: 25, max: 100, value: brush.influence * 100 });
      range.setAttribute('aria-label', '沿发束影响范围');
      const output = element('span', 'value', Math.round(brush.influence * 100) + '%');
      range.oninput = () => { brush.influence = range.valueAsNumber / 100; output.textContent = range.value + '%'; };
      row(tools, element('span', '', '范围'), range, output);
      tools.append(element('p', 'hint', model.mode === 'flow'
        ? '拖圆点改变整组走向。按住 Shift 带动整束。' : '拖菱形点调整外沿。旋转视角可改纵深。'));
    }
    if (model.mode === 'draw' || model.mode === 'redraw' || model.mode === 'edit') {
      const line = row(tools);
      if (model.mode === 'draw') line.append(check('同步镜像', brush.mirrorDraw, v => { brush.mirrorDraw = v; }));
      if (s?.visible) line.append(button('重描当前束', () => {
        model.mode = model.mode === 'redraw' ? 'edit' : 'redraw';
        model.scope = 'strand';
        panelView();
      }, '替换曲线并保留当前束的形状、颜色和镜像设置', model.mode === 'redraw'));
      if (model.mode === 'redraw') {
        line.append(check('移动发根', brush.rootFree, v => { brush.rootFree = v; panelView(); }));
        tools.append(element('p', 'hint', brush.rootFree ? '从新发根画到发尾。' : '从橙色发根画到发尾，原发根会保留。'));
      } else if (model.mode === 'draw') {
        tools.append(element('p', 'hint', g.guide && brush.drawGuide ? '从蓝色网格内起笔，拖到发尾。' : '从头皮或发面起笔，拖到发尾。'));
      }
    }
    if (model.mode === 'comb') {
      for (const [caption, value, min, max, update] of [
        ['半径', brush.radius, 12, 240, x => { brush.radius = x; }], ['力度', brush.strength * 100, 1, 100, x => { brush.strength = x / 100; }],
      ]) {
        const input = element('input', 'range');
        Object.assign(input, { type: 'range', min, max, value });
        const output = element('span', 'value', Math.round(value));
        input.oninput = () => { output.textContent = input.value; update(+input.value); };
        row(tools, element('span', '', caption), input, output);
      }
      tools.append(element('p', 'hint', '拖动梳理当前发组，按住 Shift 抚平。'));
    }
    const stamps = row(tools);
    for (const item of catalog.stamps) stamps.append(button(item.name, () => {
      if (item.kind === 'ahoge') {
        const crown = model.recipe.groups.find(q => q.region === 'crown' && !q.locked);
        if (crown) model.ownerId = crown.id;
      }
      add(item);
    }, '添加' + item.name));
    if (s) {
      const list = select(members().map(q => [q.id, q.name + (q.mirror ? ' ↔' : '')]),
        s.id, '选择发束', id => choose(id, true));
      row(tools, list, button('复制', () => add({ ...s, name: s.name.slice(0, 58) + ' 副本',
        points: s.points.map((p, i) => plus(p, [5, 0, 0], i / (s.points.length - 1))) })),
      button('删除', () => {
        model.recipe.strands = model.recipe.strands.filter(q => q !== s);
        save();
      }, '删除当前发束及其镜像'));
    }
    row(tools, button('整组', () => { model.scope = 'group'; panelView(); }, '调整整组头发', model.scope === 'group' || !s),
      ...(s ? [button('单束', () => { model.scope = 'strand'; panelView(); }, '只调整这一束', model.scope === 'strand')] : []));
    if (s && model.scope === 'strand') {
      surfacePanel(s);
      strandPanel(g, s);
    } else {
      groupPanel(g);
    }
    inkPanel(g);
    dynamicsPanel(g);
    panel.scrollTop = top;
    render();
  }

  return panelView;
}
