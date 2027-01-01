import { createViewport } from './viewport.mjs';
import { mountReference } from './reference.mjs';
import { makeSnapshot, same } from './drafts.mjs';
import { createClient } from './editor_client.mjs';
import { createSession, toolKeys } from './editor_session.mjs';
import { createPreview } from './editor_preview.mjs';
import { createToolHost } from './editor_tools.mjs';
import { createControls } from './editor_controls.mjs';
import { createPresetLibrary } from './preset_library.mjs';
import { createReview } from './project_review.mjs';
import { createProjectFiles } from './project_files.mjs';
import { protectGroups } from './strand_styles.mjs';
import { $, icon, button, names, titles, highlight, toast } from './editor_ui.mjs';

document.querySelectorAll('[data-icon]').forEach((el) => el.prepend(icon(el.dataset.icon)));

const editor = createSession();
const request = createClient(editor);
let reference = null, tools, controls;

const viewport = createViewport($('canvas'), {
  onPick(name, hit) {
    if (!editor.base || editor.busy) return;
    if (tools.current) {
      if (editor.group==='structure') tools.current.pick?.(name, hit);
      else tools.current.pick?.(name);
      return;
    }
    let g = 'face';
    if (name.startsWith('wear.')) return controls.selectGroup('wardrobe', false);
    if (name.startsWith('hair.strand.')) return controls.selectGroup('strands', false);
    if (/hair|scalp/i.test(name)) g = 'hair';
    else if (/eye|iris|pupil|brow|lash|sclera|glint/i.test(name)) g = 'eyes';
    else if (/mouth|lip|teeth|tongue/i.test(name)) g = 'mouth';
    else if (/top|body|skirt|sock|collar/.test(name)) g = 'body';
    if (editor.hasGroup(g)) controls.selectGroup(g, false);
  },
  onView(name) {
    highlight('view', name);
    reference?.onView(name);
  },
  onRender(v) {
    $('zoomLevel').textContent = Math.round(v.zoomLevel() * 100) + '%';
    controls?.handles.placePoints(v);
    reference?.onRender(v);
    tools?.current?.render?.(v);
  },
});

const status = () => controls.status();
const syncPanel = () => controls.syncPanel();
const unsaved = () => editor.unsaved(tools.current?.unpreviewed);
const preview = createPreview({
  editor, viewport, request, status,
  renderTool: () => tools.current?.render?.(viewport),
});
tools = createToolHost({
  editor, viewport, request, preview, status, syncPanel, populate,
  reviewDialog: () => review.reviewDialog(),
});
const review = createReview({editor, request, preview, tools, edit});
const presets = createPresetLibrary({editor, request, tools, edit, preview});
controls = createControls({
  editor, viewport, request, tools, preview, edit, flipLock, reset, unsaved,
  usePreset: presets.usePreset,
});
const files = createProjectFiles({
  editor, request, preview, tools, syncPanel, unsaved, populate,
  presetOut: presets.presetOut,
  cancelImport: () => reference?.cancelImport(),
});

function edit(fn, discard = false) {
  if (!editor.base || editor.busy) return;
  if ((editor.draft.structure || tools.current?.unpreviewed) && !discard) return toast('请先应用或还原结构预览', true);
  const before = makeSnapshot(editor.draft);
  fn();
  editor.remember(before);
  controls.syncPanel();
  if (!same(before.recipe, editor.draft.recipe) || before.structure !== editor.draft.structure) tools.restoreTool();
  if (
    before.structure !== editor.draft.structure || !same(editor.draft.values, before.values) ||
    !same(before.recipe, editor.draft.recipe) ||
    !same(before.frozen, editor.draft.frozen)
  )
    preview.queue();
}
function traverse(backwards) {
  if (editor.busy || !editor.travel(backwards)) return;
  if (editor.draft.structure && editor.group !== 'structure') controls.selectGroup('structure',false);
  tools.restoreTool();
  controls.syncPanel();
  preview.queue();
}
function flipLock(key) {
  edit(() => {
    const set = new Set(editor.draft.locks);
    if (set.has(key)) {
      set.delete(key);
      if (editor.base.locks.includes(key) && !editor.draft.unlocked.includes(key)) editor.draft.unlocked.push(key);
    } else set.add(key);
    editor.draft.locks = [...set].sort();
  });
}
function reset(which) {
  if (toolKeys.includes(which)) {
    if (!editor.draft.locks.includes(which))
      edit(() => {
        if (which === 'strands' && editor.draft.recipe.strands?.groups?.some((g) => g.locked)) {
          const kept = protectGroups(editor.draft.recipe.strands, {}, editor.base.catalog.strands);
          if (Object.keys(kept).length) {
            editor.draft.recipe.strands = kept;
            toast('已保留锁定的发组');
            return;
          }
        }
        delete editor.draft.recipe[which];
      });
    return;
  }
  edit(() =>
    editor.base.controls.forEach((c) => {
      if (!editor.isLocked(c) && (which === c.id || which === c.group || which === 'all'))
        editor.draft.values[c.id] = c.default;
    })
  );
}

function setViewMode(name) {
  highlight('mode', name);
  viewport.mode(name);
}

async function populate(data, preferred) {
  tools.dropTool();
  editor.open(data);
  $('expression').value = '';
  preview.reset(data);
  $('nav').replaceChildren();
  $('sync').hidden = true;
  for (const [key, title] of Object.entries(names)) {
    if (!editor.hasGroup(key)) continue;
    const b = button(key, title, title, () => controls.selectGroup(key));
    b.dataset.group = key;
    $('nav').append(b);
  }
  preview.expressions();
  document.querySelector('[data-frame="body"]').hidden = editor.base.template === 'native';
  await preview.draw(data);
  if (!preferred) viewport.view('front');

  controls.selectGroup(preferred ?? $('nav').firstChild.dataset.group, !preferred, undefined, true);
  document.title = (data.project || titles[data.template]) + ' · Form3D';
}

function bind() {
  $('close').onclick = () => $('menu').close();
  $('project').onclick = files.projects;
  $('source').onclick = files.sourceDialog;
  $('history').onclick = presets.history;
  $('freeze').onclick = review.freezeDialog;
  $('looks').onclick = presets.openLooks;
  $('undo').onclick = () => traverse(true);
  $('redo').onclick = () => traverse(false);
  $('apply').onclick = () => files.saveOrExport('apply');
  $('save').onclick = () => files.saveOrExport('save');
  $('export').onclick = files.exportDialog;
  $('cancel').onclick = () => edit(editor.resetDraft, true);
  $('groupLock').onclick = () => flipLock(editor.group);
  $('groupReset').onclick = () => reset(editor.group);
  $('expression').onchange = () => {
    preview.pose = null;
    preview.queue();
  };
  $('points').onclick = controls.handles.toggle;
  $('compare').onpointerdown = (e) => {
    $('compare').setPointerCapture(e.pointerId);
    preview.setComparison(true);
  };
  $('compare').onlostpointercapture = () => preview.setComparison(false);
  window.addEventListener('blur', () => preview.setComparison(false));
  for (const btn of document.querySelectorAll('[data-view]'))
    btn.onclick = () => viewport.view(btn.dataset.view);
  for (const btn of document.querySelectorAll('[data-frame]'))
    btn.onclick = () => preview.focusFrame(btn.dataset.frame);
  for (const btn of document.querySelectorAll('[data-mode]'))
    btn.onclick = () => setViewMode(btn.dataset.mode);
  $('zoomIn').onclick = () => viewport.zoom(1.17);
  $('zoomOut').onclick = () => viewport.zoom(1 / 1.17);
  $('fit').onclick = () => preview.focusFrame(preview.frame);
  $('sync').onclick = () => files.leave(() => files.loadModel());
  window.addEventListener('keydown', (e) => {
    if (!editor.base || editor.busy || document.querySelector('dialog[open]')) return;
    const key = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && key === 's') {
      e.preventDefault();
      $('save').click();
      return;
    }
    if (['INPUT', 'SELECT', 'TEXTAREA'].includes(e.target.tagName)) return;
    if ((e.ctrlKey || e.metaKey) && ['z', 'y'].includes(key)) {
      e.preventDefault();
      $(e.shiftKey || key === 'y' ? 'redo' : 'undo').click();
    }
    if (!e.ctrlKey && !e.metaKey && !e.altKey) {
      if (key === 'b') preview.setComparison(true);
      if (key === 'f') preview.focusFrame(preview.frame);
    }
  });
  window.addEventListener('keyup', (e) => {
    if (e.key.toLowerCase() === 'b') preview.setComparison(false);
  });
  window.addEventListener('beforeunload', (e) => {
    if (unsaved()) {
      e.preventDefault();
      e.returnValue = '';
    }
  });
  document.addEventListener('visibilitychange', checkHead);
  setInterval(checkHead, 5000);
  reference = mountReference({
    viewport,
    toast,
    frame: preview.focusFrame,
    view: viewport.view,
    parts: () => preview.rows,
    getValues: () => editor.draft.values,
    controls: () => editor.base?.controls ?? [],
    setValues(values) {
      if (editor.draft.structure || tools.current?.unpreviewed) {
        toast('请先应用或还原结构预览', true);
        return false;
      }
      const pairs = editor.base.controls.filter((c) => Object.hasOwn(values, c.id));
      if (pairs.some((c) => editor.isLocked(c))) {
        toast('目标参数已锁定', true);
        return false;
      }
      edit(() => {
        for (const c of pairs) editor.draft.values[c.id] = Math.max(c.min, Math.min(c.max, values[c.id]));
      });
      return true;
    },
  });
  window.addEventListener('pagehide', (e) => {
    if (!e.persisted) {
      reference?.dispose();
      reference = null;
    }
  });
}
async function checkHead() {
  if (!editor.base || editor.busy || document.hidden || !$('sync').hidden) return;
  try {
    const info = await request('head');
    if (!editor.busy && (info.rev !== editor.base.rev || info.session !== editor.base.session || info.axes_rev !== editor.base.axes_rev))
      $('sync').hidden = false;
  } catch (e) {
    $('sync').hidden = false;
  }
}
bind();
files.loadModel().then(() => {
  if (!editor.base) return;
  const query = new URLSearchParams(location.search);
  const name = query.get('pose');
  const panel = query.get('group');
  const viewMode = query.get('mode');
  if (name && Object.hasOwn(editor.base.recipe?.motion?.poses ?? {}, name)) controls.selectGroup('motion', true, name);
  else if (panel && editor.hasGroup(panel)) controls.selectGroup(panel);
  if (['clay', 'wire', 'color'].includes(viewMode)) setViewMode(viewMode);
});
