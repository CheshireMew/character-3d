import { makeSnapshot, transferImages, same } from './drafts.mjs';
import { recipeKeys } from './editor_session.mjs';
import { protectGroups } from './strand_styles.mjs';
import { $, action, button, dialog, download, el, entry, fail, toast } from './editor_ui.mjs';

export function createPresetLibrary({ editor, request, tools, edit, preview }) {
  async function presetOut() {
    if (editor.draft.structure || tools.current?.unpreviewed) throw Error('参数文件无法包含结构步骤，请另存工程');
    const session = editor.base.session;
    const data = { format: editor.base.format, template: editor.base.template, ...makeSnapshot(editor.draft) };
    delete data.structure;
    data.recipe = await transferImages(data.recipe, false, (path,args) => {
      if (editor.base.session !== session) throw Error('工程已切换，请重新导出');
      return request(path,args);
    });
    if (editor.base.session !== session) throw Error('工程已切换，请重新导出');
    delete data.frozen;
    delete data.unlocked;
    delete data.openGroups;
    delete data.released;
    download(
      new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
      (editor.base.project || editor.base.template) + '.json'
    );
  }
  function usePreset(values, locks, history = false, recipe = null) {
    if (editor.draft.structure || tools.current?.unpreviewed) return fail(Error('请先应用或还原结构预览'));
    if (!values || Array.isArray(values) || typeof values !== 'object' || !Array.isArray(locks))
      throw Error('参数文件格式不正确');
    const map = new Map(editor.base.controls.map((c) => [c.id, c]));
    const available = new Set([...recipeKeys, ...map.keys(), ...editor.base.controls.map((c) => c.group)]);
    if (locks.some((k) => !available.has(k))) throw Error('预设含有当前模板不支持的锁定项');
    for (const [key, v] of Object.entries(values)) {
      const c = map.get(key);
      if (!c || !Number.isFinite(v) || v < c.min || v > c.max) throw Error('无法应用参数 ' + key);
    }
    if (recipe && Object.keys(recipe).some((k) => !recipeKeys.includes(k))) throw Error('预设中存在未知分组');
    let skipped = 0;
    if (recipe && !editor.draft.locks.includes('strands') && editor.draft.recipe.strands?.groups?.some((g) => g.locked)) {
      const kept = protectGroups(editor.draft.recipe.strands, recipe.strands ?? {}, editor.base.catalog.strands);
      if (!same(kept, recipe.strands ?? {})) skipped++;
      recipe = { ...recipe, strands: Object.keys(kept).length ? kept : undefined };
    }
    edit(() => {
      for (const c of editor.base.controls) {
        const value = values[c.id] ?? (history ? c.default : editor.draft.values[c.id]);
        if (!editor.isLocked(c)) editor.draft.values[c.id] = value;
        else if (value !== editor.draft.values[c.id]) skipped++;
      }
      if (recipe)
        for (const key of recipeKeys) {
          if (editor.draft.locks.includes(key)) {
            if (!same(editor.draft.recipe[key], recipe[key])) skipped++;
            continue;
          }
          if (recipe[key]) editor.draft.recipe[key] = recipe[key];
          else delete editor.draft.recipe[key];
        }
      editor.draft.locks = [...new Set([...editor.draft.locks, ...locks])].sort();
    });
    $('menu').close();
    toast(skipped ? '已跳过 ' + skipped + ' 个锁定参数' : '已载入预览，确认后可应用');
  }
  let presetRequest = 0;
  $('presetFile').onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = '';
    if (!file || !editor.base || editor.busy) return;
    const token = ++presetRequest, { session, rev } = editor.base, tick = preview.tick;
    const current = () => token === presetRequest && editor.base?.session === session && editor.base.rev === rev &&
      !editor.busy && preview.tick === tick;
    try {
      const raw = await file.text();
      if (!current()) return;
      const data = JSON.parse(raw);
      if (data.format !== editor.base.format || data.template !== editor.base.template)
        throw Error('参数预设与当前模板不匹配');
      const recipe = await transferImages(data.recipe,true,(path,args) => {
        if (!current()) throw Error('工程已切换');
        return request(path,args);
      });
      if (current()) usePreset(data.values, data.locks ?? [], false, recipe);
    } catch (e) {
      if (current()) fail(e);
    }
  };
  async function history() {
    if (!editor.base || editor.busy) return;
    if (editor.draft.structure || tools.current?.unpreviewed) return toast('请先应用或还原结构预览',true);
    const {session, rev} = editor.base;
    try {
      const data = await request('history');
      if (editor.busy || editor.base.session !== session || editor.base.rev !== rev) return;
      dialog('工程版本');
      $('content').append(el('p', '', '选择版本预览。已锁定的参数会保留当前值。'));
      const list = el('div', 'scroll');
      $('content').append(list);
      for (const item of data.history)
        entry(
          'history',
          '版本 ' + item.rev + ' · ' + item.label,
          item.rev === editor.base.rev ? '当前版本' : '',
          () => usePreset(item.values, item.locks, true, item.recipe),
          list
        );
    } catch (e) {
      fail(e);
    }
  }

  function addLook() {
    dialog('收藏当前造型');
    const field = el('input');
    field.type = 'text';
    field.placeholder = '造型名称';
    field.maxLength = 48;
    $('content').append(el('p', '', '保存全部参数和编辑图层，供同模板角色复用。'), field);
    const save = async () => {
      try {
        const name = field.value.trim();
        await request('look_save', { ...editor.diff(), name });
        $('menu').close();
        toast('已收藏「' + name + '」');
      } catch (e) {
        fail(e);
      }
    };
    field.onkeydown = (e) => {
      if (e.key === 'Enter') save();
    };
    action('收藏', save);
    field.focus();
  }
  async function openLooks() {
    if (!editor.base || editor.busy) return;
    if (editor.draft.structure || tools.current?.unpreviewed) return toast('请先应用或还原结构预览',true);
    dialog('造型库');
    const menu = $('menu'),
      content = $('content');
    menu.classList.add('library');
    const queue = [];
    const toolbar = el('div', 'libraryBar');
    toolbar.append(
      el('span', '', '已锁定的值会保留。选中造型后仍可逐项调整。'),
      button('plus', '收藏当前造型', '', addLook)
    );
    content.append(toolbar);
    function gallery(name, list, builtin) {
      if (!list.length) return;
      const grid = el('div', 'lookGrid');
      content.append(el('h3', '', name), grid);
      for (const item of list) {
        const query = { name: item.id, builtin };
        const b = button('', '', item.label, async () => {
          try {
            const look = builtin ? item : await request('look', query);
            if (!menu.open || !b.isConnected || editor.busy) return;
            let recipe = look.recipe;
            if (builtin) {
              // Preserve independent sculpts, pose clips and any user-painted texture layers.
              recipe = { ...editor.draft.recipe, ...look.recipe };
              const parts = structuredClone(editor.draft.recipe.materials?.parts ?? {});
              for (const [key, spec] of Object.entries(parts)) {
                if (spec.layers)
                  spec.layers = spec.layers.filter((l) => !String(l.id ?? '').startsWith('style.'));
                if (!spec.layers?.length) delete spec.layers;
                if (!Object.keys(spec).length) delete parts[key];
              }
              for (const [n, s] of Object.entries(look.recipe.materials.parts)) {
                const existing = parts[n] ?? {};
                parts[n] = {
                  ...s,
                  ...existing,
                  layers: [...s.layers, ...(existing.layers ?? [])],
                };
              }
              recipe.materials = { parts };
            }
            preview.autoFrame = true;
            usePreset(look.values, [], !builtin, recipe);
            preview.focusFrame(editor.base.template === 'native' ? 'bust' : 'body');
          } catch (e) {
            fail(e);
          }
        });
        const tile = el('div', 'lookThumb');
        if (item.swatches)
          tile.style.background = 'linear-gradient(135deg,' + item.swatches[0] + ',' + item.swatches[1] + ')';
        tile.append(el('span', '', item.label.slice(0, 1)));
        b.append(tile, el('strong', '', item.label));
        grid.append(b);
        if (item.swatches) {
          const swatches = el('div', 'lookSwatches');
          for (const c of item.swatches) {
            const i = el('i');
            i.style.background = c;
            swatches.append(i);
          }
          b.append(swatches);
        }
        queue.push({ query, tile });
      }
    }
    try {
      const { saved } = await request('looks');
      if (!toolbar.isConnected) return;
      gallery(
        '我的收藏',
        saved.map((name) => ({ id: name, label: name })),
        false
      );
      gallery('搭配预设', editor.base.catalog.looks ?? [], true);
      if (!queue.length) content.append(el('p', '', '当前模板尚无收藏。'));
      for (const { query, tile } of queue) {
        if (!menu.open || !tile.isConnected) break;
        try {
          const { png } = await request('look_image', query);
          const img = new Image();
          img.alt = query.name;
          img.src = 'data:image/png;base64,' + png;
          tile.replaceChildren(img);
        } catch (e) {
          tile.title = e.message;
          tile.textContent = '无法预览';
        }
      }
    } catch (e) {
      fail(e);
    }
  }

  return { usePreset, presetOut, history, openLooks };
}
