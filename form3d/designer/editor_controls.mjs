import { toolKeys } from './editor_session.mjs';
import { createHandles } from './editor_handles.mjs';
import { makeSnapshot, same } from './drafts.mjs';
import { $, icon, button, el, highlight, names, toast, fail } from './editor_ui.mjs';

export function createControls({ editor, preview, viewport, tools, request, edit, flipLock, reset, usePreset, unsaved }) {
  const controller = new Map();
  const handles = createHandles({ editor, viewport, preview, controller, setValue, status, syncPanel, edit });

  function shapeTools(key) {
    const choices = (editor.base.catalog.presets ?? []).filter((x) => [key, 'character'].includes(x.group));
    const row = el('div', 'designerChoices'),
      search = el('input'),
      roll = button('shuffle', '变化', '只调整未锁定的本组参数', async () => {
        if (editor.draft.locks.includes(editor.group)) return;
        const state = makeSnapshot(editor.draft);
        const seed = crypto.getRandomValues(new Uint32Array(1))[0];
        try {
          const res = await request('variation', {
            ...editor.diff(),
            variation: { seed, amount: Number(intensity.value) / 100, groups: [key] },
          });
          if (editor.group === key && same(state, editor.draft))
            edit(() => {
              for (const c of editor.base.controls)
                if (c.group === key && !editor.isLocked(c)) editor.draft.values[c.id] = res.values[c.id];
            });
        } catch (e) {
          fail(e);
        }
      });
    if (choices.length) {
      const select = el('select');
      select.add(new Option('选择造型预设', ''));
      for (const p of choices)
        select.add(new Option((p.group === 'character' ? '整套 · ' : '') + p.label, p.id));
      select.onchange = () => {
        const choice = choices.find((x) => x.id === select.value);
        if (choice) usePreset(choice.values, []);
        select.value = '';
      };
      row.append(select);
    }
    const intensity = el('input');
    intensity.type = 'range';
    intensity.min = 5;
    intensity.max = 100;
    intensity.value = 28;
    intensity.title = '变化幅度';
    const ratio = el('output', '', '28%');
    intensity.oninput = () => (ratio.textContent = intensity.value + '%');
    const varied = el('div', 'variation');
    varied.append(roll, intensity, ratio);
    row.append(varied);
    if (editor.base.controls.filter((c) => c.group === key).length > 10) {
      search.type = 'search';
      search.placeholder = '搜索名称或参数 ID';
      search.oninput = () => {
        const q = search.value.toLowerCase().trim();
        for (const { row, c } of controller.values())
          row.hidden = ![c.id, c.label, c.section].join(' ').toLowerCase().includes(q);
        for (const f of $('sliders').querySelectorAll(':scope > details')) {
          f.hidden = ![...f.children].slice(1).some((r) => !r.hidden);
          if (q) f.open = true;
        }
      };
      row.append(search);
    }
    $('sliders').append(row);
    if (key === 'body' && ['full', 'sick'].includes(editor.base.template)) {
      const panel = el('div', 'measureUi');
      $('sliders').append(panel);
      import('./measure.mjs')
        .then(({ mountMeasure }) => {
          if (!panel.isConnected) return;
          const measure = async () => (await request('measure', editor.diff())).measurements;
          async function fit(targets, allow_scale = false) {
            const prior = makeSnapshot(editor.draft);
            const info = await request('measure', { ...editor.diff(), targets, allow_scale });
            if (!same(prior, editor.draft) || !panel.isConnected) throw Error('造型已变化，请重新量体');
            preview.autoFrame = true;
            edit(() => Object.assign(editor.draft.values, info.values));
            return info;
          }
          mountMeasure({ panel, measure, fit, toast });
        })
        .catch(fail);
    }
  }

  function status() {
    if (!editor.base) return;
    const count =
      Object.keys(editor.base.values).filter((k) => editor.draft.values[k] !== editor.base.values[k]).length + editor.touched().length;
    $('freeze').classList.toggle('locked', !!editor.draft.frozen.length);
    $('undo').disabled = !editor.canUndo || editor.busy;
    $('redo').disabled = !editor.canRedo || editor.busy;
    $('cancel').hidden = !editor.changed();
    $('apply').disabled = !!(editor.busy || preview.invalid || !editor.changed());
    $('pending').classList.toggle('invalid', !!preview.invalid);
    $('pending').textContent = preview.invalid
      ? '未通过检查，保留上次预览'
      : tools.current?.unpreviewed ? '结构参数已修改，请先预览'
      : editor.draft.structure ? '待应用 · ' + editor.draft.structure.label
      : count
        ? '已调整 ' + count + ' 项参数'
        : editor.changed()
          ? '锁定状态已修改'
          : editor.base.path
            ? '已保存至工程'
            : '内存工程 · 尚未保存';
    $('name').textContent = (editor.base.project || '未命名角色') + (unsaved() ? ' *' : '');
    $('revision').textContent = '版本 ' + String(editor.base.rev).padStart(2, '0');
    $('sourceText').textContent =
      editor.base.template === 'sick'
        ? 'Sick  /  CC0 全身底模'
        : editor.base.template === 'native'
          ? 'Form3D  /  原生半身像'
          : editor.base.template === 'full'
            ? 'Form3D  /  原生全身'
            : '已有工程';
    $('stats').textContent =
      (preview.rows.length || editor.base.parts.length) + ' 个部件　' + editor.base.controls.length + ' 个参数';
    for (const b of $('nav').children)
      b.classList.toggle(
        'modified',
        (b.dataset.group === 'structure' && !!editor.draft.structure) || !!editor.draft.recipe[b.dataset.group] ||
          editor.base.controls.some((c) => c.group === b.dataset.group && editor.draft.values[c.id] !== c.default)
      );
  }
  function syncPanel() {
    status();
    $('groupLock').hidden = $('groupReset').hidden = editor.group === 'structure';
    const fixed = editor.draft.locks.includes(editor.group);
    $('groupLock').classList.toggle('locked', fixed);
    $('groupLock').replaceChildren(icon(fixed ? 'lock' : 'unlock'));
    $('groupLock').title = fixed ? '解锁本组' : '锁定本组';
    const ext = $('sliders').querySelector('.extension');
    if (ext) {
      ext.inert = editor.busy || fixed;
      $('addonLayer').inert = editor.busy || fixed;
    }
    const measure = $('sliders').querySelector('.measureUi');
    if (measure) measure.inert = editor.busy || fixed;
    const shape = $('sliders').querySelector('.designerChoices');
    if (shape) shape.inert = editor.busy || fixed;
    $('groupReset').disabled =
      editor.busy ||
      fixed ||
      (!editor.draft.recipe[editor.group] &&
        ![...controller.values()].some((r) => !editor.isLocked(r.c) && editor.draft.values[r.c.id] !== r.c.default));
    for (const { c, row, range, num, lock, reset } of controller.values()) {
      const v = editor.draft.values[c.id],
        locked = editor.isLocked(c);
      const percent = (x) => (100 * (x - c.min)) / (c.max - c.min);
      row.classList.toggle('locked', locked);
      row.classList.toggle('edited', v !== c.default);
      range.style.setProperty('--start', Math.min(percent(v), percent(c.default)) + '%');
      range.style.setProperty('--end', Math.max(percent(v), percent(c.default)) + '%');
      range.value = num.value = String(v);
      range.disabled = num.disabled = locked || editor.busy;
      reset.disabled = locked || v === c.default || editor.busy;
      if (lock.dataset.fixed !== String(locked)) {
        lock.dataset.fixed = String(locked);
        lock.replaceChildren(icon(locked ? 'lock' : 'unlock'));
        lock.title = (locked ? '解锁' : '锁定') + c.label;
        lock.classList.toggle('locked', locked);
      }
      lock.disabled = fixed || editor.busy;
    }
    handles.sync();
  }
  function setValue(c, value) {
    if (editor.isLocked(c) || editor.busy || !Number.isFinite(value)) return;
    const rounded = c.min + Math.round((value - c.min) / c.step) * c.step;
    const v = Number(Math.min(c.max, Math.max(c.min, rounded)).toFixed(5));
    if (editor.draft.values[c.id] !== v) {
      if (c.id === 'body.scale') preview.autoFrame = true;
      editor.draft.values[c.id] = v;
      syncPanel();
      preview.queue();
    }
  }
  function addRow(c, parent) {
    const row = el('div', 'row'),
      line = el('div', 'rowTitle');
    const label = el('label', '', c.label);
    label.htmlFor = 'range-' + c.id;
    label.title = c.id;
    const range = el('input'),
      num = el('input'),
      wrap = el('div', 'value');
    range.type = 'range';
    range.id = label.htmlFor;
    range.dataset.control = c.id;
    num.type = 'number';
    if (c.step < 1) num.style.width = '60px';
    num.setAttribute('aria-label', c.label + '数值');
    for (const input of [num, range]) Object.assign(input, { min: c.min, max: c.max, step: c.step });
    wrap.append(num, el('span', '', c.unit));
    const clear = button('reset', '', '重置' + c.label, () => reset(c.id));
    clear.className = 'reset';
    const lock = button('unlock', '', '锁定' + c.label, () => flipLock(c.id));
    line.append(label, clear, el('div', 'spacer'), wrap, lock);
    row.append(line, range);
    parent.append(row);
    let before;
    range.oninput = () => {
      before ??= makeSnapshot(editor.draft);
      setValue(c, range.valueAsNumber);
    };
    range.onchange = () => {
      if (before) {
        editor.remember(before);
        before = null;
        status();
      }
    };
    range.ondblclick = () => reset(c.id);
    num.onchange = () => {
      const old = makeSnapshot(editor.draft);
      setValue(c, num.valueAsNumber);
      editor.remember(old);
      syncPanel();
    };
    num.onkeydown = (e) => {
      if (e.key === 'Enter') num.blur();
    };
    controller.set(c.id, { c, row, range, num, lock, reset: clear });
  }
  function selectGroup(key, auto = true, poseName, loading = false) {
    if ((editor.busy && !loading) || !editor.hasGroup(key)) return;
    if (editor.group === 'structure' && (editor.draft.structure || tools.current?.unpreviewed)) {
      if (key !== editor.group) toast('请先应用或还原结构预览',true);
      return;
    }
    tools.dropTool();
    editor.group = key;
    highlight('group', key);
    $('group').textContent = names[key];
    controller.clear();
    $('sliders').replaceChildren();
    if (toolKeys.includes(key)) void tools.mountTool(key, poseName);
    else {
      shapeTools(key);
      if (key === 'hair' && editor.draft.recipe.strands)
        $('sliders').append(el('p', '', '这里只调整保留的原始头发。新生成的发束请到「发束」页编辑。'));
    }
    let sections = new Map();
    for (const c of editor.base.controls.filter((c) => c.group === key)) {
      if (!sections.has(c.section)) {
        const folder = el('details');
        folder.open = true;
        const title = el('summary', '', c.section);
        title.append(icon('down'));
        folder.append(title);
        $('sliders').append(folder);
        sections.set(c.section, folder);
      }
      addRow(c, sections.get(c.section));
    }
    $('sliders').scrollTop = 0;
    if (auto)
      preview.focusFrame(
        ['body', 'motion', 'wardrobe'].includes(key) && editor.base.template !== 'native'
          ? 'body'
          : ['hair', 'strands'].includes(key)
            ? 'hair'
            : 'face'
      );
    handles.makePoints();
    syncPanel();
  }

  return { status, syncPanel, selectGroup, handles };
}
