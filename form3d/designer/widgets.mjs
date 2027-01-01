export function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}
export const tools = (...children) => {
  const g = el('div', 'tools');
  g.append(...children);
  return g;
};
export const title = (s) => el('h3', '', s);
export const note = (s) => el('small', '', s);
export const card = (...children) => {
  const n = el('div', 'studioCard');
  n.append(...children);
  return n;
};
export const label = (name, control) => {
  const n = el('label');
  n.append(el('span', '', name), control);
  return n;
};
export function btn(name, run, active = false) {
  const b = el('button', active ? 'active' : '', name);
  b.type = 'button';
  b.onclick = run;
  return b;
}
export function dropdown(items, current, fn) {
  const s = el('select');
  for (const it of items) {
    const [id, name] = Array.isArray(it) ? it : [it, it];
    s.add(new Option(name, id));
  }
  if (current != null) s.value = current;
  s.onchange = () => fn(s.value);
  return s;
}
export function field(value, fn, type = 'text') {
  const s = el('input');
  s.type = type;
  s.value = value;
  s.onchange = () => fn(type === 'number' ? Number(s.value) : s.value);
  return s;
}
export function check(name, value, fn) {
  const n = el('label', 'chip'),
    s = el('input');
  s.type = 'checkbox';
  s.checked = value;
  s.onchange = () => fn(s.checked);
  n.append(s, document.createTextNode(name));
  return n;
}
export function range(name, min, max, step, value, fn, unit = '') {
  const s = el('input'),
    out = el('output', '', value + unit);
  s.type = 'range';
  Object.assign(s, { min, max, step, value });
  const n = label(name, s);
  n.append(out);
  s.oninput = () => {
    out.textContent = s.value + unit;
    fn(Number(s.value), true);
  };
  s.onchange = () => fn(Number(s.value), false);
  return n;
}
export function chooseFile(accept, fn, ctx) {
  const s = el('input');
  s.type = 'file';
  s.accept = accept;
  s.onchange = async () => {
    try {
      if (s.files[0]) await fn(s.files[0]);
    } catch (e) {
      ctx.toast(e.message, true);
    }
  };
  s.click();
}
export function toolPointer(ctx, active, callbacks) {
  const v = ctx.overlay;
  v.style.pointerEvents = active ? 'auto' : 'none';
  v.style.cursor = active ? 'crosshair' : '';
  const xy = (e) => {
    const b = v.getBoundingClientRect();
    return [e.clientX - b.left, e.clientY - b.top];
  };
  v.onpointerdown = active
    ? (e) => {
        if (e.button !== 0 || !e.isPrimary) return;
        const [x, y] = xy(e);
        if (callbacks.down(x, y, e) === false) return;
        e.preventDefault();
        v.setPointerCapture(e.pointerId);
      }
    : null;
  v.onpointermove = active ? (e) => callbacks.move(...xy(e), v.hasPointerCapture(e.pointerId), e) : null;
  v.onpointerup = active
    ? (e) => {
        if (!v.hasPointerCapture(e.pointerId)) return;
        callbacks.up(...xy(e), e);
        v.releasePointerCapture(e.pointerId);
      }
    : null;
  v.onpointercancel = active ? (e) => callbacks.cancel?.(e) : null;
  v.onpointerleave = active ? () => callbacks.leave?.() : null;
}
export function brushCircle(overlay) {
  const node = el('div', 'designerPen');
  node.hidden = true;
  overlay.append(node);
  return (x, y, r) => {
    node.hidden = x === undefined;
    if (!node.hidden)
      Object.assign(node.style, { left: x + 'px', top: y + 'px', width: r * 2 + 'px', height: r * 2 + 'px' });
  };
}
export function partName(name) {
  const dictionary = {
    'hair.front': '前发',
    'hair.back': '后发',
    head: '头部',
    top: '上衣',
    body: '身体',
    face: '面部',
    scalp: '头皮',
    skirt: '裙子',
    socks: '袜子',
  };
  const translated = dictionary[name];
  return translated ? translated + ' · ' + name : name;
}
