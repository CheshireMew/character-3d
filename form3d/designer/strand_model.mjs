import { copy, clamp, mirror, reflectLock, guideLines, cumulative } from './strand_geometry.mjs';
import { protectGroups } from './strand_styles.mjs';

// All editable values are per mounted project. A drag may replace the
// complete recipe, so selection is resolved by ID at the point of use.
export function createStrandModel(ctx, { render, panelView }) {
  const { catalog } = ctx;
  const brush = {
    radius: 84, strength: .82, rootFree: false, mirrorDraw: false,
    influence: .46, station: 1, guideScope: 'point', guideCount: 6, drawGuide: true,
  };
  const model = {
    recipe: null, ownerId: null, selectedId: null, knot: 1,
    mode: 'select', scope: 'strand', serial: 0, disposed: false,
    expanded: new Set(['发型库', '发束工具', '形状', '发组', '颜色', '发面与分叉', '光影与发丝']),
  };
  let preview;
  const group = () => model.recipe.groups.find(g => g.id === model.ownerId);
  const selected = () => model.recipe.strands.find(s => s.id === model.selectedId);
  const members = () => model.recipe.strands.filter(s => s.group === model.ownerId);
  const uid = prefix => {
    const taken = new Set([...model.recipe.groups, ...model.recipe.strands].map(o => o.id));
    do { model.serial++; } while (taken.has(prefix + model.serial));
    return prefix + model.serial;
  };
  function synchronise() {
    if (!group()) model.ownerId = model.recipe.groups[0]?.id;
    if (selected()?.group !== model.ownerId) model.selectedId = members()[0]?.id;
    model.knot = clamp(model.knot, 0, Math.max(0, (selected()?.points?.length || 1) - 1));
    if (model.recipe.parametric) model.mode = 'select';
    if (!group() || group().locked || !group().visible) model.mode = 'select';
    if (['edit','redraw'].includes(model.mode) && !selected()?.visible) model.mode = 'select';
    if (model.mode === 'guide' && !group()?.guide) model.mode = 'select';
    if (['flow', 'outline', 'comb'].includes(model.mode) && !members().some(s => s.visible)) model.mode = 'select';
  }
  function load(value) {
    const base = catalog.presets.find(p => p.id === value?.preset) || catalog.presets[0];
    model.recipe = copy({ ...base.config, ...value });
    if (model.recipe.parametric) model.expanded.delete('发型库');
    model.recipe.cap = {...base.config.cap, ...model.recipe.cap};
    model.recipe.groups = model.recipe.groups.map(g => ({ ...catalog.defaults.group, ...g, name: g.name || g.id }));
    const defaults = model.recipe.parametric?.version === 3 ? catalog.sheets.defaults :
      model.recipe.parametric ? catalog.parametric.defaults : catalog.defaults.strand;
    model.recipe.strands = model.recipe.strands.map(s => ({ ...defaults, ...s, name: s.name || s.id }));
    if (model.recipe.parametric?.version === 3) for (const s of model.recipe.strands)
      s.tips = s.tips.map(t => ({ ...defaults.tips[0], ...t }));
    synchronise();
  }
  function stop() {
    if (!preview) return;
    preview.cancelled = true;
    preview = null;
    ctx.previewPose?.({});
  }
  function save(transient = false, redraw = true) {
    stop();
    synchronise();
    ctx.set(copy(model.recipe), { transient });
    if (redraw) panelView();
    else render();
  }
  function choose(id, edit = false) {
    const item = model.recipe.strands.find(s => s.id === id);
    if (!item) return;
    stop();
    model.ownerId = item.group;
    model.selectedId = id;
    model.scope = 'strand';
    model.knot = item.points ? Math.min(1, item.points.length - 1) : 0;
    if (edit) model.mode = 'edit';
    synchronise();
    panelView();
  }
  function add(item) {
    if (!group() || group().locked) return;
    if (model.recipe.strands.length >= 160) { ctx.toast('最多可编辑 160 条主发束', true); return; }
    group().visible = true;
    const id = uid('L');
    const defaults = model.recipe.parametric?.version === 3 ? catalog.sheets.defaults :
      model.recipe.parametric ? catalog.parametric.defaults : catalog.defaults.strand;
    model.recipe.strands.push({ ...copy(defaults), ...copy(item), group: model.ownerId, id });
    model.selectedId = id;
    model.scope = 'strand';
    model.mode = 'edit';
    model.knot = 1;
    model.expanded.delete('发型库');
    save();
  }
  function preset(id) {
    stop();
    if (model.recipe.parametric && model.recipe.groups.some(g => g.locked)) return ctx.toast('请先解锁发组', true);
    let next;
    try { next = protectGroups(model.recipe, { preset: id }, catalog); }
    catch (e) { ctx.toast(e.message, true); return; }
    // Only a new selection opts into painted locks. Loading an existing
    // compact preset or a protected group must preserve its saved rendering.
    for (const g of next.groups) if (!g.locked) g.illustrated = true;
    model.ownerId = model.selectedId = null;
    model.mode = 'select';
    load(next);
    save();
    if (['long', 'princess', 'twin', 'pony'].includes(id)) ctx.frame('hair');
  }
  function duplicateGroup(g, reflected) {
    const rows = members();
    if (model.recipe.groups.length >= 32 || model.recipe.strands.length + rows.length > 160) {
      ctx.toast('复制后超出 32 个发组或 160 条发束', true);
      return;
    }
    const newGroup = copy(g);
    newGroup.id = uid('G');
    newGroup.name = g.name.slice(0, 58) + (reflected ? ' 镜像' : ' 副本');
    if (reflected) {
      newGroup.twist *= -1;
      if (g.guide) newGroup.guide = g.guide.map(strip => strip.map(mirror));
    } else {
      newGroup.layer = clamp(g.layer + 3, -12, 28);
      newGroup.length = clamp(g.length - 7, 60, 165);
    }
    model.recipe.groups.push(newGroup);
    for (const source of rows) {
      const q = { ...copy(source), id: uid('L'), group: newGroup.id };
      if (reflected) {
        Object.assign(q, reflectLock(q));
        source.mirror = false;
      }
      model.recipe.strands.push(q);
    }
    model.ownerId = newGroup.id;
    model.scope = 'group';
    save();
  }
  function fillGuide(g) {
    if (model.recipe.strands.length + brush.guideCount > 160) {
      ctx.toast('生成后超出 160 条发束', true);
      return;
    }
    const paths = guideLines(g.guide, brush.guideCount);
    const strip = g.guide[4];
    const breadth = cumulative(strip).at(-1) / brush.guideCount;
    for (const [i, points] of paths.entries()) {
      const mirror = brush.mirrorDraw && points.some(p => Math.abs(p[0]) > .1);
      const id = uid('L');
      model.recipe.strands.push({ ...catalog.defaults.strand, id, group:g.id,
        name:'引导束 ' + (i + 1), points, mirror, width:clamp(Math.round(breadth * 1.13), 3, 55),
        length: 99 - i % 3 * 3, taper: 52 + (i % 4) * 5, layer: (i % 2) * 1.7 });
      if (!i) model.selectedId = id;
    }
    save();
  }

  async function animate(g, play) {
    if (preview) { stop(); play.textContent = '轻摆预览'; return; }
    const task = preview = { cancelled: false };
    play.textContent = '停止预览';
    const chains = new Set(members().filter(q => q.visible).flatMap(q => {
      const name = g.sharedMotion ? 'HairGroup_' + g.id : 'Strand_' + q.id;
      return q.mirror ? [name, name + '_M'] : [name];
    }));
    // Probe the edited chain response without changing any guide or storing a pose.
    const start = performance.now();
    try {
      while (!task.cancelled && !model.disposed) {
        const time = (performance.now() - start) / 1000;
        if (time >= 2.1) break;
        const rotate = {};
        for (let i = 0; i < g.bones; i++) {
          const t = Math.max(0, time - i * .033);
          const envelope = Math.exp(-(1. + g.drag * 2.8) * t);
          const phase = t * (3.8 + 2. * Math.sqrt(g.stiffness * (1 - .25 * i / g.bones)));
          const swing = Math.sin(phase) * envelope * (20. / g.bones) / Math.sqrt(g.stiffness + .2);
          for (const chain of chains)
            rotate[chain + '_' + i] = [g.gravity * Math.sin(phase / 2) * 7 * envelope, swing, swing * .24];
        }
        await ctx.previewPose({ rotate });
        await new Promise(resolve => requestAnimationFrame(resolve));
      }
    } catch (error) {
      if (!task.cancelled) ctx.toast(error.message, true);
    } finally {
      if (preview === task) stop();
      play.textContent = '轻摆预览';
    }
  }

  return Object.assign(model, {
    brush, group, members, selected, uid, synchronise, load, save, stop, animate,
    choose, add, preset, duplicateGroup, fillGuide,
  });
}
