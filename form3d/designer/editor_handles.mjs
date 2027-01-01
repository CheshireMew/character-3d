import { toolKeys } from './editor_session.mjs';
import { makeSnapshot } from './drafts.mjs';
import { $, button, el, toast } from './editor_ui.mjs';

export function createHandles({ editor, viewport, preview, controller, setValue, status, syncPanel, edit }) {
  let points = [], showPoints = false;

  function floats(raw) {
    const data = Uint8Array.fromBase64
      ? Uint8Array.fromBase64(raw)
      : Uint8Array.from(atob(raw), (c) => c.charCodeAt(0));
    return new Float32Array(data.buffer);
  }
  function makePoints() {
    points = [];
    $('handles').replaceChildren();
    if (!showPoints || toolKeys.includes(editor.group)) return;
    const head = editor.base.parts.find((p) => p.name === 'face' || p.name === 'head' || p.region === 'face');
    const body = editor.base.parts.find((p) => p.name === 'body' || p.region === 'body');
    const specs = {
      face: [
        ['width', -0.37, 0.26, -1],
        ['fullness', 0.25, 0.21, 1],
        ['jawWidth', 0.22, 0.085, 1],
        ['chinLength', 0, 0, 2],
        ['chinDepth', 0, 0.02, 1],
        ['noseHeight', 0, 0.215, -2],
        ['noseDepth', 0, 0.215, 1],
      ],
      eyes: [
        ['size', -0.19, 0.385, -2],
        ['spacing', 0.11, 0.38, 1],
        ['outerLift', 0.31, 0.4, -2],
        ['browHeight', 0.21, 0.5, -2],
      ],
      mouth: [
        ['width', 0.087, 0.115, 1],
        ['height', 0, 0.12, -2],
        ['gap', 0, 0.12, 2],
        ['curve', -0.08, 0.12, -2],
      ],
      hair: [
        ['volume', 0, 0.95, -2, 'hair.back'],
        ['width', 0.475, 0.43, 1, 'hair.back'],
        ['bangsLength', -0.17, 0.23, 2, 'hair.front'],
        ['bangsSweep', 0.2, 0.57, 1, 'hair.front'],
        ['backLength', -0.35, 0.05, 2, 'hair.back'],
        ['tipCurl', 0.4, 0.1, 1, 'hair.back'],
      ],
      body: [
        ['build', 0.11, 0.83, 1],
        ['waist', -0.085, 0.7, -1],
        ['hips', 0.1, 0.55, 1],
        ['thigh', -0.077, 0.435, -1],
        ['calf', 0.077, 0.23, 1],
        ['armLength', 0.415, 0.86, 1],
      ],
    };
    const decoded = {};
    for (const [key, x, z, dir, part] of specs[editor.group] || []) {
      const c = controller.get(editor.group + '.' + key)?.c;
      const mesh = part ? editor.base.parts.find((p) => p.name === part) : editor.group === 'body' ? body : head;
      if (!c || !mesh) continue;
      const [bottom, top] = mesh.bounds;
      const target = [
        (bottom[0] + top[0]) / 2 + x * (top[0] - bottom[0]),
        bottom[1],
        bottom[2] + z * (top[2] - bottom[2]),
      ];
      const xyz = (decoded[mesh.name] ??= floats(preview.original[mesh.name]));
      let index = 0,
        dist = Infinity;
      for (let i = 0; i < xyz.length; i += 3) {
        const d =
          (xyz[i] - target[0]) ** 2 + 0.025 * (xyz[i + 1] - target[1]) ** 2 + (xyz[i + 2] - target[2]) ** 2;
        if (d < dist) {
          index = i;
          dist = d;
        }
      }
      const node = button('drag', '', c.label, () => {});
      node.className = 'handle' + (Math.abs(dir) === 2 ? ' vertical' : '');
      node.dataset.id = c.id;
      const link = el('span', 'handle-link');
      link.hidden = true;
      $('handles').prepend(link);
      $('handles').append(node);
      const point = { node, link, c, mesh: mesh.name, index, xyz };
      points.push(point);
      let drag;
      node.onpointerdown = (e) => {
        if (editor.busy || node.disabled) return;
        e.preventDefault();
        node.setPointerCapture(e.pointerId);
        node.classList.add('dragging');
        drag = { x: e.clientX, y: e.clientY, before: makeSnapshot(editor.draft) };
      };
      node.onpointermove = (e) => {
        if (!drag) return;
        const delta = (Math.abs(dir) === 2 ? e.clientY - drag.y : e.clientX - drag.x) * Math.sign(dir);
        setValue(c, drag.before.values[c.id] + (delta * (c.max - c.min)) / 180);
      };
      node.onlostpointercapture = () => {
        if (drag) {
          editor.remember(drag.before);
          drag = null;
          status();
        }
        node.classList.remove('dragging');
      };
      node.onkeydown = (e) => {
        if (e.key.startsWith('Arrow')) {
          e.preventDefault();
          edit(() => setValue(c, editor.draft.values[c.id] + (/Up|Right/.test(e.key) ? 1 : -1) * c.step));
        }
      };
    }
    placePoints(viewport);
  }
  function placePoints(v) {
    if (!points.length) return;
    const facing = v.viewDirection()[1],
      cache = {},
      visible = [];
    const w = $('handles').clientWidth,
      h = $('handles').clientHeight;
    for (const point of points) {
      const { node, link, mesh, index } = point;
      link.hidden = true;
      const raw = preview.rows.find((r) => r.name === mesh)?.positions;
      if (!raw || raw.length !== preview.original[mesh]?.length) {
        node.hidden = true;
        continue;
      }
      if (point.raw !== raw) {
        point.xyz = cache[mesh] ??= floats(raw);
        point.raw = raw;
      }
      const [x, y] = v.project(point.xyz.subarray(index, index + 3));
      node.hidden =
        !node.classList.contains('dragging') &&
        (x < 0 ||
          y < 0 ||
          x > w ||
          y > h ||
          (editor.group === 'hair' && mesh === 'hair.back' ? false : facing > 0.12));
      if (!node.hidden) visible.push({ node, link, x, y });
    }
    // Separate coincident picks in screen pixels without changing their 3D anchor.
    const assigned = [];
    for (const p of visible) {
      const { node, link, x, y } = p;
      const cluster = visible.filter((other) => Math.hypot(other.x - x, other.y - y) < 24);
      const aim = cluster.length > 1 ? (cluster.indexOf(p) - (cluster.length - 1) / 2) * 29 : 0;
      const candidates = [];
      for (const dx of [0, -28, 28, -56, 56, -84, 84]) {
        for (const dy of [0, -28, 28, -56, 56]) {
          const u = Math.max(14, Math.min(w - 14, x + aim + dx)),
            t = Math.max(14, Math.min(h - 14, y + dy));
          const collides = assigned.some(([a, b]) => Math.abs(a - u) < 25 && Math.abs(b - t) < 25);
          if (!collides) candidates.push([u, t, Math.hypot(u - x - aim, t - y)]);
        }
      }
      const [u, t] = candidates.sort((a, b) => a[2] - b[2])[0] ?? [x, y];
      assigned.push([u, t]);
      node.style.left = u + 'px';
      node.style.top = t + 'px';
      if (Math.hypot(u - x, t - y) > 10) {
        link.hidden = false;
        Object.assign(link.style, {
          left: x + 'px',
          top: y + 'px',
          width: Math.hypot(u - x, t - y) + 'px',
          transform: 'rotate(' + Math.atan2(t - y, u - x) + 'rad)',
        });
      }
    }
  }

  function toggle() {
    if (!editor.base) return;
    showPoints = !showPoints;
    $('points').classList.toggle('selected', showPoints);
    makePoints();
    syncPanel();
    if (showPoints && !points.length) toast('此部位可使用右侧滑杆调整');
  }
  function sync() {
    for (const p of points) {
      p.node.disabled = editor.isLocked(p.c) || editor.busy;
      p.node.setAttribute('aria-label', p.c.label + '  ' + editor.draft.values[p.c.id] + p.c.unit);
    }
  }

  return { toggle, sync, makePoints, placePoints };
}
