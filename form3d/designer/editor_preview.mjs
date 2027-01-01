import { meshPatch, same, structureRequest } from './drafts.mjs';
import { toolKeys } from './editor_session.mjs';
import { $, highlight, fail } from './editor_ui.mjs';

export function createPreview({ editor, viewport, request, status, renderTool }) {
  let compare = false, frame = 'face', activePose = null, packet = null;
  let shown = {}, original = {}, renderRows = [], autoFrame = false, knownExpressions = [];
  let invalid = '', previewTick = 0, previewRunning = false;
  const previewDone = [];

  function reset(data) {
    original = Object.fromEntries(data.parts.map((p) => [p.name, p.positions]));
    packet = data;
    shown = {};
    invalid = '';
  }

  function waitForFrame() {
    return new Promise((resolve) => {
      previewDone.push(resolve);
      queuePreview();
    });
  }

  function makePacket(data) {
    const rows = new Map(editor.base.parts.map((p) => [p.name, p]));
    for (const n of data.removed ?? []) rows.delete(n);
    for (const p of data.replacements ?? []) rows.set(p.name, p);
    return [...rows.values()];
  }

  async function draw(data) {
    const shownData = compare ? {} : data;
    if (data.headAnchor) Object.assign(editor.base.catalog.strands, data.headAnchor);
    const rows = makePacket(shownData);
    const next = shownData.positions ?? {};
    const {positions:patch, normals} = meshPatch(rows,shownData,shown,original);
    renderRows = rows.map((p) =>
      next[p.name] ? { ...p, positions: next[p.name], normals:normals[p.name], bounds: shownData.bounds[p.name] } : p
    );
    const fitted = autoFrame && !compare;
    if (fitted) autoFrame = false;
    const ready = viewport.setScene({ parts: rows }, true);
    if (Object.keys(patch).length) viewport.update(patch, normals);
    shown = next;
    if (fitted) focusFrame(frame);
    await ready;
    renderTool();
  }
  function setComparison(on) {
    if (!editor.base || compare === on || !packet) return;
    compare = on;
    $('original').hidden = !on;
    $('compare').classList.toggle('selected', on);
    $('handles').hidden = on;
    $('addonLayer').hidden = on || !toolKeys.includes(editor.group);
    draw(packet).catch(fail);
  }
  function queuePreview() {
    invalid = '';
    previewTick++;
    if (!previewRunning) void preview();
  }
  async function preview() {
    if (editor.busy || !editor.base) return;
    previewRunning = true;
    const tick = previewTick;
    try {
      const expression = $('expression').value;
      const next = editor.draft.structure
        ? (await request(...structureRequest(editor.draft.structure,'preview'))).packet
        : !expression && !activePose && same(editor.base.values, editor.draft.values) && !editor.touched().length
          ? editor.base
          : await request('preview', { ...editor.diff(), expression, pose: activePose, previous: packet?.frameId });
      if (tick === previewTick && !editor.busy) {
        if (next !== editor.base && next.retained?.length) {
          const reused = new Set(next.retained);
          next.replacements.push(...packet.replacements.filter((p) => reused.has(p.name)));
        }
        packet = next;
        await draw(next);
        if (tick === previewTick) {
          invalid = '';
          if (!same(next.expressions, knownExpressions)) expressions(next.expressions);
          status();
        }
      }
    } catch (e) {
      if (tick === previewTick && !editor.busy) {
        invalid = e.message;
        status();
        fail(e);
      }
    } finally {
      previewRunning = false;
      if (tick !== previewTick && !editor.busy) void preview();
      else for (const done of previewDone.splice(0)) done(!invalid && !editor.busy);
    }
  }

  function focusFrame(name) {
    frame = name;
    viewport.frame(name);
    highlight('frame', name === 'hair' ? 'face' : name);
  }
  function expressions(list = editor.base.expressions) {
    knownExpressions = list;
    const current = $('expression').value;
    const select = $('expression');
    const labels = {
      blink: '闭眼',
      'blink.L': '左眼闭合',
      'blink.R': '右眼闭合',
      open: '张嘴',
      jawOpen: '张嘴',
      smile: '微笑',
      'smile.L': '左嘴角上扬',
      'smile.R': '右嘴角上扬',
      round: '圆唇',
      lookLeft: '看左边',
      lookRight: '看右边',
      lookUp: '向上看',
      lookDown: '向下看',
      surprise: '惊讶',
      aa: '口型 A',
      ih: '口型 I',
      ee: '口型 E',
      oh: '口型 O',
      ou: '口型 U',
    };
    select.replaceChildren(new Option('表情预览', ''));
    for (const expr of list) {
      const id = expr.replace(/^head\./, '');
      select.add(new Option(labels[id] || id, expr));
    }
    if (list.includes(current)) select.value = current;
    $('poses').hidden = select.length <= 1;
  }

  return {
    reset, draw, expressions, focusFrame, setComparison, queue: queuePreview, waitForFrame,
    invalidate() { previewTick++; },
    get tick() { return previewTick; },
    get frame() { return frame; },
    get rows() { return renderRows; },
    get original() { return original; },
    get invalid() { return invalid; },
    set invalid(message) { invalid = message; },
    get pose() { return activePose; },
    set pose(pose) { activePose = pose; },
    get packet() { return packet; },
    set packet(data) { packet = data; },
    set autoFrame(on) { autoFrame = on; },
  };
}
