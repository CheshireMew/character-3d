import { el } from './widgets.mjs';
export { el };

export const $ = (id) => document.getElementById(id);
const icons = {
  structure: 'M12 2 3 7v10l9 5 9-5V7Zm0 20V12L3 7m9 5 9-5M8 4.4l9 5.1v9.7M3 12l9 5 9-5',
  looks: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  sculpt: 'M4 18l1-4L16 3l5 5-11 11-6 1ZM14 5l5 5M5 14l5 5',
  wardrobe: 'M8 4L2 7l2 5 3-1v10h10V11l3 1 2-5-6-3a4 4 0 0 1-8 0Z',
  strands: 'M4 20C2 6 9 2 15 3 21 4 22 11 20 21M8 21C5 10 10 5 15 3 11 13 20 14 15 21',
  materials: 'M21 12a9 9 0 1 0-10 9c3 0 1-4 4-5 3-1 6 0 6-4ZM7 12h.1M10 8h.1M15 9h.1',
  motion: 'M15 4a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM3 7l9 3 9-4M12 10v5l-6 6m6-6 6 6',
  shuffle: 'M3 5h3c5 0 7 14 12 14h3m-3-3 3 3-3 3M3 19h3c2 0 3-2 4-4M14 8c1-2 2-3 4-3h3m-3-3 3 3-3 3',
  face: 'M5 10V8C5 3 9 2 12 2s7 1 7 6v3c0 5-3 11-7 11s-7-6-7-12ZM8 10h1m6 0h1m-6 5q2 2 4 0',
  eyes: 'M2 12Q12-2 22 12 12 26 2 12ZM16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM12 3V1M5 5 4 3m15 2 1-2',
  mouth: 'M2 12C5 11 8 6 10 8L12 9 14 8C16 6 19 11 22 12C16 21 8 21 2 12ZM2 12q10 2 20 0',
  body: 'M15 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM4 10l8 1 8-1m-8 1v5m0 0-5 6m5-6 5 6',
  hair: 'M5 20C-1 6 7 2 12 2c8 0 11 8 7 18l-2-4M5 20l2-6q5-3 5-8 2 6 6 7M7 14c1 8 9 10 11-1',
  save: 'M5 3H17l4 4v13a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V5Q3 3 5 3ZM8 3v6h8V3M7 21v-8h10v8',
  download: 'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',
  down: 'm6 9 6 6 6-6',
  undo: 'M9 5 3 11l6 6M4 11h10q7 0 7 8',
  redo: 'm15 5 6 6-6 6m5-6H10q-7 0-7 8',
  history: 'M3 12a9 9 0 1 0 2-6L3 9m0-6v6h6m3-2v5l3 2',
  compare: 'M12 2v20M8 5H4v14h4m8 0h4V5h-4',
  color: 'M21 11c0-5-4-8-9-8a9 9 0 1 0 0 18c4 0 0-5 4-6 3 0 5-1 5-4ZM7 11v.5m3-4v.5m4-1v.5m3 3v.5',
  clay: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM16 4Q3 9 9 20',
  wire: 'm12 2 9 5v10l-9 5-9-5V7l9-5ZM3 7l9 5 9-5m-9 5v10M3 17 12 2l9 15H3Z',
  point: 'M5 11V5h6M19 13v6h-6M5 15v4h4M15 5h4v4M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0Z',
  photo: 'M3 4h18v16H3zM3 17l5-5 4 4 4-6 5 7M10 9a1 1 0 1 1-2 0 1 1 0 1 1 2 0Z',
  move: 'M12 2v20M2 12h20M9 5l3-3 3 3m-6 14 3 3 3-3m4-10 3 3-3 3M5 9l-3 3 3 3',
  fit: 'M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5M10 12h4m-2-2v4',
  close: 'M6 6l12 12m0-12L6 18',
  plus: 'M5 12h14M12 5v14',
  minus: 'M5 12h14',
  smile: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0ZM8 10h.6m6.8 0h.6m-7 5q3 3 6 0',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  unlock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0M12 14v3',
  reset: 'M3 11a9 9 0 1 0 2-5L3 9m0-6v6h6',
  refresh: 'M3 11a9 9 0 0 1 15-6l3 3m0-5v5h-5M21 13A9 9 0 0 1 6 19l-3-3m0 5v-5h5',
  check: 'm4 12 5 5L20 6',
  drag: 'M2 12h20M7 7l-5 5 5 5M17 7l5 5-5 5',
  folder: 'M3 6h7l2 3h9v11H3zM3 10h18',
  import: 'M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5',
};
export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [key, value] of Object.entries({
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': '1.75',
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': 'true',
  }))
    svg.setAttribute(key, value);
  const path = document.createElementNS(svg.namespaceURI, 'path');
  path.setAttribute('d', icons[name]);
  svg.append(path);
  return svg;
}

export const names = {
  face: '脸型',
  eyes: '眉眼',
  mouth: '嘴唇',
  hair: '发型',
  body: '体型',
  sculpt: '修形',
  strands: '发束',
  wardrobe: '衣橱',
  materials: '材质',
  motion: '表演',
  structure: '结构',
};
export const titles = { native: '原生半身像', full: '原生全身', sick: 'Sick', project: '自有工程' };
export function button(name, label, title, fn) {
  const b = el('button', '', label);
  if (name) b.prepend(icon(name));
  if (title) b.title = title;
  b.onclick = fn;
  return b;
}

let toastTimer;
export function highlight(key, value) {
  document.querySelectorAll('[data-' + key + ']').forEach((n) => {
    const active = n.dataset[key] === value;
    n.classList.toggle('selected', active);
    n.setAttribute('aria-pressed', String(active));
  });
}
export function toast(text, error = false) {
  clearTimeout(toastTimer);
  const box = $('toast');
  box.classList.toggle('error', error);
  box.hidden = false;
  box.textContent = text;
  toastTimer = setTimeout(() => (box.hidden = true), error ? 5500 : 2500);
}
export function loading(text = '') {
  $('loading').hidden = !text;
  $('loading').querySelector('span').textContent = text;
}
export function fail(e) {
  if (e.code === 'stale') $('sync').hidden = false;
  if ($('menu').open) {
    let msg = $('content').querySelector('.errorText');
    if (!msg) {
      msg = el('p', 'errorText');
      $('content').append(msg);
    }
    msg.textContent = e.message;
  } else toast(e.message, true);
}

export function dialog(title) {
  $('menu').classList.remove('library');
  $('menu').querySelector('h2').textContent = title;
  $('content').replaceChildren();
  if (!$('menu').open) $('menu').showModal();
}
export function entry(symbol, title, details, fn, parent = $('content')) {
  const b = button(symbol, '', '', fn);
  b.className = 'entry';
  const text = el('span', '', title);
  if (details) text.append(el('small', '', details));
  b.append(text);
  parent.append(b);
}
export function action(label, fn, cancel = '取消') {
  const actions = el('div', 'actions');
  const ok = button('', label, '', fn);
  ok.className = 'primary';
  actions.append(
    button('', cancel, '', () => $('menu').close()),
    ok
  );
  $('content').append(actions);
}

export function download(blob, name) {
  const link = el('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
