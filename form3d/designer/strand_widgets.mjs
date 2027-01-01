import { clamp } from './strand_geometry.mjs';

const NS = 'http://www.w3.org/2000/svg';
export function element(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = 'strand-' + cls;
  if (text !== undefined) node.textContent = text;
  return node;
}
export function svg(tag, attrs = {}) {
  const node = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  return node;
}
export function button(label, fn, title = label, active = false) {
  const b = element('button', 'button', label);
  b.type = 'button';
  b.title = title;
  b.classList.toggle('strand-active', active);
  b.onclick = fn;
  return b;
}
export function row(parent, ...items) {
  const line = element('div', 'row');
  line.append(...items);
  parent.append(line);
  return line;
}
export function select(entries, value, label, change) {
  const s = element('select', 'select');
  s.setAttribute('aria-label', label);
  for (const [id, title] of entries) s.add(new Option(title, id));
  s.value = value;
  s.onchange = () => change(s.value);
  return s;
}
export function check(text, value, change) {
  const label = element('label', 'check');
  const input = element('input');
  input.type = 'checkbox';
  input.checked = value;
  input.onchange = () => change(input.checked);
  label.append(input, text);
  return label;
}
function section(parent, title, open, onToggle) {
  const block = element('details', 'section');
  block.open = open;
  block.append(element('summary', 'summary', title));
  block.ontoggle = () => onToggle(block.open);
  parent.append(block);
  return block;
}
export function number(label, value, min, max, step, change) {
  const input = element('input', 'number');
  Object.assign(input, { type: 'number', min, max, step, value });
  input.setAttribute('aria-label', label);
  input.onchange = () => {
    if (!Number.isFinite(input.valueAsNumber)) { input.value = value; return; }
    input.value = clamp(input.valueAsNumber, min, max);
    change(input.valueAsNumber);
  };
  return input;
}

export function createFields(panel, expanded, save) {
  function block(title) {
    return section(panel, title, expanded.has(title), open => {
      if (open) expanded.add(title); else expanded.delete(title);
    });
  }
  function slider(parent, target, key, label, limits, step = 1, unit = '') {
    const [lo, hi] = limits;
    const track = element('input', 'range');
    Object.assign(track, { type: 'range', min: lo, max: hi, step, value: target[key] });
    track.setAttribute('aria-label', label);
    const field = number(label + '数值', target[key], lo, hi, step, value => {
      target[key] = Number(value);
      track.value = value;
      save();
    });
    const wrap = element('div', 'slider');
    row(wrap, element('span', 'fill', label), field, element('span', 'unit', unit));
    track.oninput = () => {
      target[key] = field.value = track.valueAsNumber;
      save(true, false);
    };
    track.onchange = () => save(false, false);
    wrap.append(track);
    parent.append(wrap);
  }
  function color(parent, target, key, label, fallback) {
    const field = element('input', 'color');
    field.type = 'color';
    field.value = target[key] || fallback;
    field.setAttribute('aria-label', label);
    const line = row(parent, field, element('span', 'fill', label));
    const hex = element('input', 'hex');
    hex.value = field.value;
    hex.setAttribute('aria-label', label + '色值');
    hex.onchange = () => {
      if (!/^#[a-fA-F0-9]{6}$/.test(hex.value)) { hex.value = field.value; return; }
      target[key] = hex.value;
      save();
    };
    field.oninput = () => { target[key] = hex.value = field.value; save(true, false); };
    field.onchange = () => save(false, false);
    line.append(hex);
  }
  function titleField(parent, target, label) {
    const input = element('input', 'name');
    input.value = target.name;
    input.maxLength = 64;
    input.setAttribute('aria-label', label);
    input.onchange = () => { target.name = input.value.trim() || target.id; save(); };
    parent.append(input);
  }
  return { block, slider, color, titleField };
}
