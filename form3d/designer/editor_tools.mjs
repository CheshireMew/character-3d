import { makeSnapshot, same } from './drafts.mjs';
import { toolKeys } from './editor_session.mjs';
import { $, el, toast, fail, download } from './editor_ui.mjs';

export function createToolHost({ editor, viewport, request, preview, status, syncPanel, populate, reviewDialog }) {
  let tool = null, moving = null;

  function dropTool() {
    viewport.stopPlayback();
    tool?.dispose?.();
    tool = null;
    if (moving) {
      editor.remember(moving);
      moving = null;
    }
    if (preview.pose) {
      preview.pose = null;
      preview.queue();
    }
    $('addonLayer').replaceChildren();
    $('addonLayer').style.cssText = '';
    $('addonLayer').hidden = true;
  }
  function setTool(key, config, transient) {
    if (editor.busy || key !== editor.group || editor.draft.locks.includes(key)) return;
    moving ??= makeSnapshot(editor.draft);
    if (Object.keys(config).length) editor.draft.recipe[key] = structuredClone(config);
    else delete editor.draft.recipe[key];
    if (!transient) {
      if (
        !same(moving.recipe[key], editor.draft.recipe[key]) &&
        ['strands', 'wardrobe'].includes(key) &&
        viewport.zoomLevel() === 1
      )
        preview.autoFrame = true;
      editor.remember(moving);
      moving = null;
    }
    syncPanel();
    preview.queue();
  }
  function restoreTool() {
    moving = null;
    preview.pose = null;
    $('expression').value = '';
    tool?.refresh?.();
  }
  async function mountTool(key, poseName) {
    if (!toolKeys.includes(key)) return;
    const panel = el('div', 'extension');
    $('sliders').append(panel);
    const overlay = $('addonLayer');
    overlay.hidden = false;
    try {
      const { mount } = await import('./' + key + '.mjs');
      const active = () => panel.isConnected && key === editor.group;
      if (!active()) return;
      const ctx = {
        panel,
        overlay,
        viewport,
        structure: async (data) => {
          if (editor.changed() && !editor.draft.structure && data.action!=='state') throw Error('请先应用或撤销当前参数调整');
          if ((editor.busy && data.action !== 'state') || !active()) return;
          const write = ['apply','restore'].includes(data.action);
          if (data.action!=='state') { editor.busy = true; preview.invalidate(); syncPanel(); }
          try {
            const res = await request('structure', data);
            if (!active()) return;
            if (write) {
              await populate(res, 'structure');
              toast(res.path ? '已保存至版本 ' + res.rev : '已应用至版本 ' + res.rev + '，请保存工程以保留修改');
            } else if (res.packet) await preview.draw(res.packet);
            return res;
          } finally {
            if (data.action!=='state') { editor.busy = false; syncPanel(); }
          }
        },
        stagedStructure: () => editor.draft.structure,
        structureStatus: status,
        stageStructure(value, data) {
          if (!active()) return;
          const before = makeSnapshot(editor.draft);
          editor.draft.structure = value;
          preview.packet = data;
          preview.invalid = '';
          editor.remember(before);
          syncPanel();
        },
        clearStructure() {
          if (!editor.draft.structure) return preview.draw(preview.packet).catch(fail);
          const before = makeSnapshot(editor.draft);
          editor.draft.structure = null;
          editor.remember(before);
          syncPanel();
          preview.queue();
        },
        catalog: editor.base.catalog[key],
        template: editor.base.template,
        get: () => editor.draft.recipe[key] ?? {},
        set: (v, opts = {}) => active() && setTool(key, v, opts.transient),
        unlockStrandGroup(id) {
          if (editor.busy || key !== 'strands' || !active() || editor.draft.locks.includes(key)) return;
          const saved = editor.base.recipe.strands?.groups?.find((g) => g.id === id);
          if (!saved?.locked || editor.draft.openGroups.includes(id)) return;
          moving ??= makeSnapshot(editor.draft);
          editor.draft.openGroups.push(id);
        },
        parts: () => preview.rows,
        async uploadImage(image) {
          if (!active() || editor.busy) throw Error('请在材质面板中导入贴图');
          const { session, rev } = editor.base;
          const result = await request('image', { image });
          if (!active() || editor.base.session !== session || editor.base.rev !== rev || editor.busy)
            throw Error('编辑状态已改变，请重新导入贴图');
          return result.ref;
        },
        worldScale: () => (editor.draft.values['body.scale'] ?? 100) / 100,
        exportTarget: (target) => request('target', { ...editor.diff(), target }),
        checkHair: () => request('check-hair', editor.diff()),
        async axisRequest(path, data) {
          if (!active() || editor.busy) throw Error('请重新打开中轴面板');
          const {session, rev} = editor.base;
          const result = await request(path, data);
          if (editor.base.session !== session || editor.base.rev !== rev) throw Error('工程已更新，请重新打开中轴面板');
          if (result.latest != null) {
            editor.base.axes_rev = Math.max(editor.base.axes_rev ?? 0, result.latest);
            status();
          }
          if (!active() || editor.busy) throw Error('请重新打开中轴面板');
          return result;
        },
        toast,
        frame: preview.focusFrame,
        view: viewport.view,
        download,
        review: reviewDialog,
        async play(name, loop, onTime, onStop, valid, options) {
          if (editor.changed() || !editor.base.path) throw Error('请先保存当前工程，完成静态复核后再播放');
          const revision = editor.base.rev,
            session = editor.base.session;
          const blob = await request('export', { format: 'anim' });
          const { openClip } = await import('./playback.mjs');
          const playback = await openClip(blob, name, loop, onTime, onStop, options);
          if (
            !valid() ||
            !panel.isConnected ||
            editor.base.session !== session ||
            editor.base.rev !== revision ||
            editor.changed()
          ) {
            playback.close();
            return;
          }
          viewport.play(playback);
        },
        previewPose(pose = {}) {
          if (!active() || editor.busy) return Promise.resolve(false);
          $('expression').value = '';
          preview.pose = Object.keys(pose).length ? pose : null;
          return preview.waitForFrame();
        },
      };
      tool = mount(ctx);
      if (poseName && key === 'motion') tool?.showPose?.(poseName);
      tool?.render?.(viewport);
      syncPanel();
    } catch (err) {
      fail(err);
    }
  }

  return { get current() { return tool; }, mountTool, dropTool, restoreTool };
}
