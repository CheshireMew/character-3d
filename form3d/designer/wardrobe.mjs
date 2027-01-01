// All cuts, limits and available items are supplied by the current template.
function node(type, className, label) {
  const n = document.createElement(type);
  if (className) n.className = 'ward-' + className;
  if (label !== undefined) n.textContent = label;
  return n;
}

function button(label, fn, selected = false) {
  const b = node('button', 'option', label);
  b.type = 'button';
  b.classList.toggle('ward-current', selected);
  b.setAttribute('aria-pressed', String(selected));
  b.onclick = fn;
  return b;
}

function swatches(colors) {
  const chips = node('div', 'palette');
  for (const value of colors) {
    const chip = node('i');
    chip.style.background = value;
    chips.append(chip);
  }
  return chips;
}

const empty = value => !value || value === 'source' || value === 'none';
const integer = (v, [low, high]) => Number.isInteger(v) && v >= low && v <= high;
const plain = v => v && typeof v === 'object' && !Array.isArray(v);
const blank = at => ({ at, width: 100, depth: 100, x: 0, y: 0, radii: Array(8).fill(0) });
const clamp = (v, low, high) => Math.max(low, Math.min(high, Math.round(v)));

function checkProfile(rows, spec) {
  if (!Array.isArray(rows)) return false;
  if (!rows.length) return true;
  if (!spec || !integer(rows.length, [spec.min, spec.max])) return false;
  return rows.every((r, i) => {
    if (!plain(r) || !Object.keys(r).every(k => Object.hasOwn(blank(0), k))) return false;
    const section = { ...blank(0), ...r };
    return integer(r.at, [0, 100]) && (!i ? r.at === 0 : r.at >= rows[i - 1].at + spec.gap)
      && (i !== rows.length - 1 || r.at === 100)
      && ['width','depth'].every(k => integer(section[k], spec.size))
      && ['x','y'].every(k => integer(section[k], spec.offset))
      && Array.isArray(section.radii) && section.radii.length === 8
      && section.radii.every(v => integer(v, spec.radial));
  });
}

// File validation mirrors the catalogue, including disabled layers. An invalid
// file must leave the unsaved recipe and its edit history untouched.
function validate(asset, catalog) {
  if (asset?.format !== catalog.format || !['piece', 'outfit', 'layer'].includes(asset.kind)
      || !plain(asset.config)) throw Error('请选择 Form3D 导出的单件、衣层或套装 JSON');
  const keys = Object.keys(asset.config);
  if (asset.kind !== 'outfit' && (keys.length !== 1 || (asset.kind === 'layer') !== (keys[0] === 'layers')))
    throw Error('单件文件应只包含一件衣物或配饰');
  function piece(slotId, row, layered) {
    const slot = catalog.slots.find(s => s.id === slotId);
    if (!slot || (layered && !slot.stack)) throw Error('服饰不适用于当前模板');
    if (!plain(row) || (!layered && !row.style)) throw Error('衣物缺少款式');
    const controls = layered ? slot.layerControls : slot.controls;
    for (const [key, value] of Object.entries(row)) {
      if (layered && ['slot', 'id', 'label', 'enabled'].includes(key)) continue;
      const f = controls.find(c => c.id === key);
      if (!f || (f.type === 'choice' && !f.options.some(o => value === o.id))
          || (f.type === 'color' && !(typeof value === 'string' && /^#[0-9a-f]{6}$/i.test(value)))
          || (f.type === 'profile' && !checkProfile(value, catalog.profile))
          || (f.type === 'range' && !integer(value, [f.min, f.max])))
        throw Error(slot.label + '参数与当前模板不匹配');
    }
  }
  for (const key of keys) {
    const value = asset.config[key];
    if (key !== 'layers') { piece(key, value, false); continue; }
    if (!Array.isArray(value) || value.length > catalog.maxLayers ||
        (asset.kind === 'layer' && value.length !== 1)) throw Error('衣层数无效');
    const used = new Set();
    for (const item of value) {
      if (typeof item?.id !== 'string' || !/^[A-Za-z0-9_-]{1,48}$/.test(item.id) || used.has(item.id) ||
          ('enabled' in item && typeof item.enabled !== 'boolean') ||
          ('label' in item && (typeof item.label !== 'string' || item.label.length > 48))) throw Error('衣层信息不完整或重复');
      used.add(item.id);
      piece(item.slot, item, true);
    }
  }
}

function unpack(raw, Type) {
  const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(raw) : Uint8Array.from(atob(raw), c => c.charCodeAt(0));
  return new Type(bytes.buffer);
}

export function mount(ctx) {
  const { panel, overlay, catalog } = ctx;
  const slots = catalog.slots || [];
  const groups = [...new Set(slots.map(s => s.group))];
  const root = node('div', 'root');
  panel.replaceChildren(root);
  let current = slots[0], activeLook = '', drag = null, layer = '', sectionIndex = 0, controlIndex = 0;
  let profileOpen = false;
  const get = () => ctx.get() || {};
  const layers = () => get().layers ?? [];
  const chosen = () => layer ? layers().find(c => c.id === layer) : get()[current.id];
  const fields = () => layer ? current.layerControls : current.controls;
  const resolved = () => Object.fromEntries(fields().map(f => [f.id, chosen()?.[f.id] ?? f.default]));
  const sameLook = (a, b) => a === b || (a && b && typeof a === 'object' && typeof b === 'object'
    && Object.keys(a).length === Object.keys(b).length && Object.keys(a).every(k => sameLook(a[k], b[k])));
  function updateLook() {
    const next = catalog.presets.find(l => sameLook(l.config, get()))?.id || '';
    if (next === activeLook) return;
    activeLook = next;
    root.querySelectorAll('.ward-looks button').forEach((button, index) => {
      const selected = catalog.presets[index].id === next;
      button.classList.toggle('ward-current', selected);
      button.setAttribute('aria-pressed', String(selected));
    });
  }
  const select = (slot, frame = true, id = '') => {
    current = slot;
    layer = id;
    sectionIndex = 0;
    profileOpen = false;
    if (frame) ctx.frame(slot.frame);
    refresh();
  };

  function write(row, transient = false) {
    const update = { ...get() };
    if (layer) update.layers = layers().map(c => c.id === layer ? row : c);
    else if (empty(row.style)) delete update[current.id];
    else update[current.id] = row;
    ctx.set(update, { transient });
    updateLook();
  }
  function edit(id, value, transient = false) {
    write({ ...chosen(), [id]: value }, transient);
  }

  function options(control, value) {
    const row = node('div', 'options');
    for (const opt of control.options) {
      row.append(button(opt.label, () => {
        edit(control.id, opt.id);
        if (control.id === 'style') ctx.frame(current.frame);
        refresh();
      }, value === opt.id));
    }
    row.setAttribute('aria-label', control.label);
    return row;
  }

  function range(field, value, apply = edit) {
    const item = node('div', 'range');
    const line = node('div', 'line');
    const input = node('input');
    input.type = 'range';
    const number = node('input');
    number.type = 'number';
    for (const el of [input, number]) {
      el.min = field.min;
      el.max = field.max;
      el.step = field.step;
      el.value = value;
      el.setAttribute('aria-label', field.label);
    }
    const update = (next, transient) => {
      const bounded = Math.max(field.min, Math.min(field.max, Math.round(next)));
      number.value = input.value = bounded;
      apply(field.id, bounded, transient);
    };
    input.oninput = () => update(input.valueAsNumber, true);
    input.onchange = () => update(input.valueAsNumber, false);
    input.ondblclick = () => update(field.default, false);
    number.onchange = () => update(Number.isFinite(number.valueAsNumber) ? number.valueAsNumber : field.default, false);
    const label = node('span', '', field.label);
    line.append(label, number, node('span', 'unit', field.unit));
    item.append(line, input);
    item.dataset.field = field.id;
    return item;
  }

  function paint(field, value) {
    const label = node('label', 'paint', field.label);
    const picker = node('input');
    picker.type = 'color';
    picker.value = value;
    picker.setAttribute('aria-label', field.label);
    picker.oninput = () => edit(field.id, picker.value, true);
    picker.onchange = () => edit(field.id, picker.value);
    label.prepend(picker);
    return label;
  }

  function addLayer(from) {
    if (layers().length >= catalog.maxLayers) return ctx.toast('已达到 ' + catalog.maxLayers + ' 层上限', true);
    const id = from?.id && !layers().some(c => c.id === from.id)
      ? from.id : 'cloth_' + crypto.randomUUID().slice(0, 12);
    const defaults = { slot: current.id, style: current.layerControls[0].default };
    const next = { ...defaults, ...structuredClone(from ?? {}), id };
    ctx.set({ ...get(), layers: [...layers(), next] });
    select(slots.find(s => s.id === next.slot), false, id);
  }

  function stack() {
    const list = node('div', 'stack');
    const rows = layers().filter(c => c.slot === current.id);
    const header = node('div', 'line');
    header.append(node('b', '', current.label + ' · 从内到外'));
    const add = button('＋ 叠穿', () => addLayer());
    add.disabled = layers().length >= catalog.maxLayers;
    header.append(add);
    list.append(header);
    const actions = node('div', 'options');
    const label = item => item.label ||
      current.layerControls[0].options.find(o => o.id === (item.style ?? current.layerControls[0].default))?.label;
    actions.append(button('底层', () => select(current, false), !layer));
    rows.forEach((item, i) => {
      const pick = button((i+1) + ' ' + label(item), () => select(current, false, item.id), layer === item.id);
      pick.classList.toggle('ward-hidden', item.enabled === false);
      pick.dataset.layer = item.id;
      actions.append(pick);
    });
    list.append(actions);
    if (!layer) return list;
    const active = chosen(), index = rows.indexOf(active);
    const name = node('input', 'name');
    name.type = 'text';
    name.maxLength = 48;
    name.placeholder = label(active);
    name.value = active.label ?? '';
    name.setAttribute('aria-label', '衣层名称');
    name.onchange = () => {
      edit('label', name.value.trim());
      name.value = chosen().label ?? '';
      name.placeholder = label(chosen());
      actions.querySelector('.ward-current').textContent = (index+1) + ' ' + label(chosen());
    };
    name.onkeydown = e => { if (e.key === 'Enter') name.blur(); };
    const line = node('div', 'tools');
    line.append(name, button(active.enabled === false ? '显示' : '隐藏', () => {
      edit('enabled', active.enabled === false);
      refresh();
    }));
    list.append(line);
    function reorder(delta) {
      const next = [...layers()];
      const first = next.indexOf(active), second = next.indexOf(rows[index + delta]);
      [next[first], next[second]] = [next[second], next[first]];
      ctx.set({ ...get(), layers: next });
      refresh();
    }
    const inner = button('移入', () => reorder(-1));
    const outer = button('移出', () => reorder(1));
    const duplicate = button('复制', () => addLayer({ ...chosen(), enabled: true }));
    const remove = button('移除', () => {
      const next = { ...get(), layers: layers().filter(c => c.id !== layer) };
      if (!next.layers.length) delete next.layers;
      ctx.set(next);
      select(current, false, rows[index-1]?.id ?? '');
    });
    inner.disabled = index === 0;
    outer.disabled = index === rows.length-1;
    duplicate.disabled = layers().length >= catalog.maxLayers;
    const controls = node('div', 'options');
    controls.append(inner, outer, duplicate, remove);
    list.append(controls);
    return list;
  }

  function profile(row) {
    const details = node('details', 'profile');
    const spec = catalog.profile;
    const entries = row.sections.length ? row.sections : [{at:0}, {at:100}];
    const rows = entries.map(r => ({ ...blank(r.at), ...structuredClone(r) }));
    const last = rows.length - 1;
    sectionIndex = Math.min(sectionIndex, last);
    const i = sectionIndex, active = rows[i];
    const summary = node('summary', '', row.sections.length ? '截面轮廓 · ' + rows.length : '截面轮廓');
    details.append(summary);
    details.open = profileOpen;
    details.ontoggle = () => { if (details.isConnected) profileOpen = details.open; };
    function commit(transient = false) {
      edit('sections', rows, transient);
      summary.textContent = '截面轮廓 · ' + rows.length;
    }
    const steps = node('div', 'options');
    const selectors = rows.map((r, index) => button(r.at + '%', () => {
      sectionIndex = index; refresh();
    }, index === i));
    steps.append(...selectors);
    const commands = node('div', 'tools');
    // Split the selected interval first. If it is already too small, use
    // the longest available interval and interpolate its current settings.
    let split = i === last ? i-1 : i;
    const gap = j => rows[j+1].at - rows[j].at;
    if (gap(split) < spec.gap*2) rows.slice(0, -1).forEach((r,j) => {
      if (gap(j)>gap(split)) split = j;
    });
    const plus = button('插入截面', () => {
      const left = rows[split], right = rows[split+1];
      const middle = blank(Math.floor((left.at + right.at) / 2));
      for (const k of ['width','depth','x','y']) middle[k] = Math.round((left[k] + right[k])/2);
      middle.radii = left.radii.map((v,j) => Math.round((v + right.radii[j])/2));
      rows.splice(split+1, 0, middle);
      sectionIndex = split+1;
      commit();
      refresh();
    });
    plus.disabled = rows.length >= spec.max || gap(split) < spec.gap*2;
    const minus = button('移除', () => { rows.splice(i,1); sectionIndex--; commit(); refresh(); });
    minus.disabled = i === 0 || i === last;
    const reset = button('重置轮廓', () => { sectionIndex = 0; edit('sections', []); refresh(); });
    commands.append(plus, minus, reset);
    details.append(steps, commands);

    const sleeve = row.style === 'sleeves';
    const axes = sleeve ? ['后','后上','上','前上','前','前下','下','后下'] : spec.axes;
    const canvas = node('canvas', 'contour');
    canvas.width = 520;
    canvas.height = 460;
    canvas.setAttribute('aria-label','拖动八个控制点调整截面');
    const context = canvas.getContext('2d');
    context.scale(2,2);
    const directions = axes.map((_, j) => {
      const rad = Math.PI*j/4;
      return sleeve ? [Math.cos(rad), -Math.sin(rad)] : [Math.sin(rad), Math.cos(rad)];
    });
    const center = () => [130+active.x*.3,115+active.y*(sleeve ? -.3 : .3)];
    const points = () => directions.map(([x,y],j) => {
      const [cx,cy] = center();
      return [cx + x*(active.width*.37 + active.radii[j]*.32), cy + y*(active.depth*.37 + active.radii[j]*.32)];
    });
    function draw() {
      const g = context;
      g.clearRect(0,0,260,230);
      g.strokeStyle='#dad6ec'; g.lineWidth=1;
      g.beginPath(); g.moveTo(15,115); g.lineTo(245,115); g.moveTo(130,16); g.lineTo(130,214); g.stroke();
      g.setLineDash([3,3]);
      g.beginPath(); g.arc(130,115,37,0,2*Math.PI); g.stroke();
      g.setLineDash([]);
      const marks = points();
      g.beginPath(); g.moveTo(...marks[0]);
      for (let j=0; j<8; j++) {
        const [p,q,r,s] = [7,0,1,2].map(n => marks[(j+n)%8]);
        g.bezierCurveTo(q[0]+(r[0]-p[0])/6,q[1]+(r[1]-p[1])/6,
          r[0]-(s[0]-q[0])/6,r[1]-(s[1]-q[1])/6,...r);
      }
      g.closePath();
      g.fillStyle = row.color + '33'; g.fill();
      g.strokeStyle = '#7353d0'; g.lineWidth=1.5; g.stroke();
      marks.forEach(([x,y],j) => {
        g.beginPath(); g.arc(x,y,5,0,Math.PI*2);
        g.fillStyle = j === controlIndex ? '#7353d0' : '#fff'; g.fill(); g.stroke();
      });
      g.fillStyle = '#716b86'; g.textAlign = 'center'; g.font='11px sans-serif';
      g.fillText(sleeve ? '上' : '后',130,13);
      g.fillText(sleeve ? '下' : '前',130,224);
      g.fillText(sleeve ? '前' : '左',10,119);
      g.fillText(sleeve ? '后' : '右',250,119);
    }
    const panel = node('div');
    function sliders() {
      panel.replaceChildren();
      function control(id,label,bounds,value,initial,unit='mm') {
        panel.append(range({id: 'shape-'+id, label, min: bounds[0], max: bounds[1], default: initial, step:1, unit}, value,
          (_, next, transient) => {
            if (id === 'radius') active.radii[controlIndex] = next;
            else active[id] = next;
            selectors[i].textContent = active.at + '%';
            commit(transient);
            draw();
            if (id === 'at' && !transient) refresh();
          }));
      }
      control('radius', axes[controlIndex]+'侧伸出', spec.radial, active.radii[controlIndex], 0);
      if (i>0 && i<last) {
        const bounds = [rows[i-1].at + spec.gap, rows[i+1].at - spec.gap];
        control('at','截面位置',bounds,active.at,Math.round((bounds[0]+bounds[1])*.5),'%');
      }
      control('width', '截面宽度', spec.size, active.width, 100, '%');
      control('depth', '截面厚度', spec.size, active.depth, 100, '%');
      control('x', sleeve ? '前后偏移' : '左右偏移', spec.offset, active.x, 0);
      control('y', sleeve ? '上下偏移' : '前后偏移', spec.offset, active.y, 0);
    }
    function cursor(e) {
      const box=canvas.getBoundingClientRect();
      return [(e.clientX-box.left)*260/box.width,(e.clientY-box.top)*230/box.height];
    }
    let gesture = null;
    canvas.onpointerdown = e => {
      if (e.button !== 0) return;
      const [x,y] = cursor(e);
      const d = points().map(([a,b]) => Math.hypot(x-a,y-b));
      if (Math.min(...d) > 15) return;
      controlIndex = d.indexOf(Math.min(...d));
      gesture = { id:e.pointerId, x, y, r:active.radii[controlIndex] };
      canvas.setPointerCapture(e.pointerId);
      sliders(); draw();
    };
    function adjust(e, transient) {
      if (!gesture || gesture.id !== e.pointerId) return;
      const [x,y]=cursor(e), [u,v]=directions[controlIndex];
      const delta = (x-gesture.x)*u + (y-gesture.y)*v;
      const r = clamp(gesture.r + delta/.32, ...spec.radial);
      if (gesture.changed || r !== gesture.r) {
        gesture.changed = true;
        active.radii[controlIndex] = r;
        for (const input of panel.querySelectorAll('[data-field="shape-radius"] input')) input.value = r;
        commit(transient);
        draw();
      }
      if (!transient) gesture = null;
    }
    canvas.onpointermove = e => adjust(e,true);
    canvas.onpointerup = e => adjust(e,false);
    canvas.onpointercancel = () => {
      if (gesture?.changed) { edit('sections', row.sections); refresh(); }
      gesture = null;
    };
    sliders(); draw();
    details.append(canvas, panel);
    return details;
  }

  function relevant(field, row) {
    if (field.id === 'cuffHeight') return row.cuff !== 'none';
    if (current.id === 'shoes' && field.id === 'height') return !['mary','platform'].includes(row.style);
    if (current.id === 'shoes' && field.id === 'gem') return row.style === 'platform';
    if (current.id === 'belt' && field.id === 'gem') return row.style === 'chain';
    if (current.id === 'belt' && field.id === 'ribbon') return row.style === 'chain';
    if (current.id === 'skirt' && ['opening','cascade'].includes(field.id)) return row.style === 'train';
    if (current.id === 'socks' && ['bandCount','bandWidth','contrast'].includes(field.id)) return row.bands !== 'none';
    if (current.id === 'socks' && field.id === 'metal') return row.fastener !== 'none';
    if (current.id === 'ears' && field.id === 'fur') return row.style === 'tuft';
    if (current.id === 'ears' && field.id === 'angle') return row.style !== 'bear';
    if (current.id === 'cape' && field.id === 'emblem') return row.style === 'mantilla';
    if (current.id === 'cape' && field.id === 'scallop') return row.style === 'mantilla' || row.style === 'lace';
    if (row.style === 'sleeves' && ['front','back','length','scallop','ruffleCount','ruffle'].includes(field.id)) return false;
    if (current.id === 'bow' && field.id === 'length') return row.style === 'ribbon';
    if (current.id === 'tail' && row.style === 'rabbit') return ['z', 'width', 'color'].includes(field.id);
    return true;
  }

  function controls() {
    const section = node('div', 'section');
    if (current.stack) section.append(stack());
    const [style, ...settings] = fields();
    const row = resolved();
    const heading = node('div', 'line');
    const reset = button('复原', () => {
      if (layer) {
        const { slot, id, label, enabled } = chosen();
        write({ slot, id, ...(label && { label }), ...(enabled === false && { enabled }), style: style.default });
      } else write({});
      refresh();
    });
    reset.disabled = !layer && empty(row.style);
    heading.append(node('b', '', current.stack ? '款式' : current.label), reset);
    section.append(heading, options(style, row.style));
    if (empty(row.style)) return section;
    const fabrics = node('div', 'colors');
    section.append(fabrics);
    const priority = ['sections','fabric','opacity','trimOpacity','spacing'];
    const weight = f => priority.includes(f.id) ? priority.indexOf(f.id) : priority.length;
    for (const field of settings.sort((a,b) => weight(a)-weight(b))) {
      if (!relevant(field, row)) continue;
      const value = row[field.id];
      if (field.type === 'profile') section.append(profile(row));
      if (field.type === 'color') fabrics.append(paint(field, value));
      if (field.type === 'range') section.append(range(field, value));
      if (field.type === 'choice') {
        section.append(node('div', 'caption', field.label), options(field, value));
      }
    }
    return section;
  }

  function looks() {
    const row = node('div', 'looks');
    for (const preset of catalog.presets) {
      const card = button('', () => {
        layer = '';
        profileOpen = false;
        sectionIndex = 0;
        ctx.set(structuredClone(preset.config));
        ctx.frame(['sick', 'full'].includes(catalog.template) ? 'body' : 'bust');
        refresh();
      }, preset.id === activeLook);
      card.append(swatches(preset.swatches), node('span', '', preset.label));
      row.append(card);
    }
    return row;
  }

  function save(one) {
    const config = !one ? get() : layer ? { layers: [chosen()] } : { [current.id]: chosen() };
    const asset = { format: catalog.format, template: catalog.template, kind: !one ? 'outfit' : layer ? 'layer' : 'piece', config };
    const file = new Blob([JSON.stringify(asset, null, 2)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = 'Form3D-' + (one ? current.label : '套装') + '.json';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  async function load(file) {
    if (!file) return;
    try {
      const asset = JSON.parse(await file.text());
      validate(asset, catalog);
      if (asset.kind === 'layer') {
        const item = asset.config.layers[0];
        const slot = slots.find(s => s.id === item.slot);
        if (layers().length >= catalog.maxLayers) throw Error('已达到叠穿层数上限');
        current = slot;
        addLayer(item);
        ctx.frame(slot.frame);
        return;
      }
      const items = Object.entries(asset.config);
      ctx.set(asset.kind === 'piece' ? { ...get(), ...asset.config } : asset.config);
      layer = '';
      if (items.length === 1 && items[0][0] !== 'layers') select(slots.find(s => s.id === items[0][0]));
      else {
        ctx.frame(['sick', 'full'].includes(catalog.template) ? 'body' : 'bust');
        refresh();
      }
    } catch (err) {
      ctx.toast(err.message, true);
    }
  }

  function files() {
    const row = node('div', 'files');
    const upload = node('input');
    upload.type = 'file';
    upload.hidden = true;
    upload.accept = '.json,application/json';
    upload.onchange = () => load(upload.files[0]);
    const one = button('存单件', () => save(true));
    one.disabled = !layer && empty(chosen()?.style);
    const all = button('存套装', () => save(false));
    all.disabled = !Object.keys(get()).length;
    row.append(button('载入服饰', () => { upload.value = ''; upload.click(); }), one, all, upload);
    return row;
  }

  function refresh() {
    if (!current) {
      root.textContent = '此模型没有可佩戴部位';
      return;
    }
    const scroll = panel.scrollTop;
    if (layer && !layers().some(c => c.id === layer && c.slot === current.id)) layer = '';
    updateLook();
    const categories = node('div', 'groups');
    const list = node('div', 'slots');
    for (const group of groups) {
      categories.append(button(group, () => select(slots.find(s => s.group === group)), current.group === group));
    }
    for (const slot of slots.filter(s => s.group === current.group)) {
      const choice = button(slot.label, () => select(slot), slot.id === current.id);
      choice.classList.toggle('ward-worn', !empty(get()[slot.id]?.style) ||
        layers().some(c => c.slot === slot.id && c.enabled !== false));
      list.append(choice);
    }
    root.replaceChildren(looks(), files(), categories, list, controls());
    panel.scrollTop = scroll;
    render();
  }

  const handle = node('button', 'handle', '✥');
  handle.hidden = true;
  handle.title = '拖动饰品';
  overlay.append(handle);
  const piece = () => ctx.parts().find(p => p.name === 'wear.' + current.id ||
    (current.id === 'pin' && /^wear\.pin\.[LR]$/.test(p.name)));
  const center = p => p.bounds[0].map((v, i) => .5*(v+p.bounds[1][i]));
  const hem = [];
  let hemCache;
  function hemPoint(mesh, index) {
    if (hemCache?.raw !== mesh.positions || hemCache?.ids !== mesh.sourceIds) {
      hemCache = { raw: mesh.positions, xyz: unpack(mesh.positions, Float32Array), ids: mesh.sourceIds,
        lookup: mesh.sourceIds && unpack(mesh.sourceIds, Uint32Array) };
    }
    const i = (hemCache.lookup ? hemCache.lookup.indexOf(index) : index) * 3;
    return i >= 0 && i+2 < hemCache.xyz.length ? Array.from(hemCache.xyz.subarray(i, i+3)) : null;
  }
  function renderHem() {
    const mesh = current?.id === 'skirt' && chosen() && chosen().enabled !== false &&
      ctx.parts().find(m => m.wardrobe?.slot === 'skirt' && (m.wardrobe.id || '') === layer && m.wardrobe.anchors);
    const [x,y,z] = ctx.viewport.viewDirection();
    const train = chosen()?.style === 'train';
    const obstructed = {
      front: y > .57 && !train,
      back: y < -.57 && !train,
      left: x > .72,
      right: x < -.72
    };
    const placed = [];
    for (const h of hem) {
      h.el.hidden = true;
      if (!mesh || obstructed[h.key] || Math.abs(z) > .9) continue;
      const ref = mesh.wardrobe.anchors[h.key];
      const point = ref && hemPoint(mesh, ref[0]);
      if (!point) continue;
      const [u,v] = ctx.viewport.project(point);
      if (!Number.isFinite(u+v) || u<0 || v<0 || u>overlay.clientWidth || v>overlay.clientHeight) continue;
      const top = v-20;
      let hPos = top;
      while (placed.some(([a,b]) => Math.abs(u-a)<27 && Math.abs(hPos-b)<28)) hPos -= 28;
      placed.push([u,hPos]);
      h.el.style.left = u+'px';
      h.el.style.top = hPos+'px';
      h.el.style.setProperty('--stem', 9+top-hPos+'px');
      h.el.hidden = false;
      h.point = point;
      h.scale = ref[1] * ctx.worldScale();
    }
  }
  for (const [key, text] of Object.entries({ front:'前', back:'后', left:'左', right:'右' })) {
    const el = node('button', 'handle', text);
    el.classList.add('ward-hem');
    el.title = '上下拖动' + text + '摆';
    el.setAttribute('aria-label', el.title);
    el.hidden = true;
    el.dataset.hem = key;
    overlay.append(el);
    const h = { key, el };
    hem.push(h);
    el.onpointerdown = e => {
      if (e.button !== 0 || drag || !h.point || !chosen()) return;
      e.preventDefault();
      el.setPointerCapture(e.pointerId);
      const end = [...h.point];
      end[2] -= h.scale * 100;
      const pixelsPerUnit = (ctx.viewport.project(end)[1] - ctx.viewport.project(h.point)[1]) / 100;
      if (pixelsPerUnit < .001) return;
      drag = { id: e.pointerId, key, start: chosen(), value: resolved()[key], pixelsPerUnit,
        top: parseFloat(el.style.top), y: e.clientY, field: fields().find(f => f.id === key) };
    };
    function shift(e, transient) {
      if (drag?.id !== e.pointerId || drag.key !== key) return;
      const { start, pixelsPerUnit, value, field, top, y } = drag;
      const next = clamp(value+(e.clientY-y)/pixelsPerUnit, field.min, field.max);
      if (next !== value || drag.moved) {
        drag.moved = true;
        el.style.top = (top+(next-value)*pixelsPerUnit)+'px';
        for (const input of root.querySelectorAll('[data-field="'+key+'"] input')) input.value = next;
        write({ ...start, [key]: next }, transient);
      }
      if (!transient) { drag = null; render(); }
    }
    el.onpointermove = e => shift(e,true);
    el.onpointerup = e => shift(e,false);
    el.onpointercancel = () => {
      if (drag?.key !== key) return;
      write(drag.start); drag = null; refresh();
    };
    el.onkeydown = e => {
      if (['ArrowUp','ArrowDown'].includes(e.key)) {
        e.preventDefault();
        const f = fields().find(c => c.id === key);
        edit(key,clamp(resolved()[key]+(e.key === 'ArrowDown' ? 1 : -1)*(e.shiftKey ? 10 : 1), f.min, f.max));
        refresh();
      }
    };
  }

  function render() {
    if (drag) return;
    renderHem();
    const mesh = current?.move && !empty(get()[current.id]?.style) && piece();
    handle.hidden = !mesh || ctx.viewport.viewDirection()[1] > -.4;
    if (handle.hidden) return;
    const [x, y] = ctx.viewport.project(center(mesh));
    handle.style.left = x + 'px';
    handle.style.top = (y-26) + 'px';
  }
  handle.onpointerdown = e => {
    const mesh = piece();
    if (!mesh || e.button !== 0 || drag) return;
    const rect = overlay.getBoundingClientRect();
    handle.setPointerCapture(e.pointerId);
    const origin = center(mesh);
    drag = { id: e.pointerId, rect, origin, sign: mesh.name.endsWith('.L') ? -1 : 1,
      pointer: ctx.viewport.unproject(e.clientX-rect.left, e.clientY-rect.top, origin), start: get()[current.id] };
  };
  function move(e, transient) {
    if (!drag || drag.key || e.pointerId !== drag.id) return;
    const { rect, start, origin, sign, pointer } = drag;
    const world = ctx.viewport.unproject(e.clientX-rect.left, e.clientY-rect.top, origin);
    if (!drag.moved && Math.hypot(world[0]-pointer[0], world[2]-pointer[2]) < .5) {
      if (!transient) drag = null;
      return;
    }
    drag.moved = true;
    const row = { ...start };
    for (const [key, delta] of [['x', (world[0]-pointer[0])*sign], ['z', world[2]-pointer[2]]]) {
      const c = current.controls.find(f => f.id === key);
      row[key] = Math.round(Math.max(c.min, Math.min(c.max, (start[key] ?? c.default)+delta/ctx.worldScale())));
      for (const input of root.querySelectorAll('[data-field="'+key+'"] input')) input.value = row[key];
    }
    handle.style.left = (e.clientX-rect.left)+'px';
    handle.style.top = (e.clientY-rect.top)+'px';
    ctx.set({ ...get(), [current.id]: row }, { transient });
    updateLook();
    if (!transient) { drag = null; render(); }
  }
  handle.onpointermove = e => move(e, true);
  handle.onpointerup = e => move(e, false);
  handle.onpointercancel = () => {
    if (drag) ctx.set({ ...get(), [current.id]: drag.start });
    drag = null;
    refresh();
  };
  refresh();
  return {
    refresh, render,
    pick(name) {
      if (name.startsWith('wear.layer.')) {
        const item = layers().find(c => c.id === name.split('.')[2]);
        if (item) select(slots.find(s => s.id === item.slot), false, item.id);
        return !!item;
      }
      const id = name.replace(/^wear\./, '').split('.')[0];
      const slot = slots.find(s => s.id === id);
      if (slot) select(slot, false);
      return !!slot;
    },
    dispose() { for (const h of hem) h.el.remove(); handle.remove(); root.remove(); },
  };
}
