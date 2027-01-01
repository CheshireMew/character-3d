// Reference images stay in the document. Transforms use image pixels and world
// coordinates, so orbit controls, framing and panel resizes don't lose a match.
const views = { front: '正面', three: '斜侧', side: '侧面', back: '背面' };
const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
const distance = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
const center = points => [0, 1].map(i => points.reduce((s, p) => s + p[i], 0) / points.length);

// Least-squares 2D similarity, with an explicitly selected mirror rather than
// an anisotropic stretch that would hide differences in character proportions.
export function alignPoints(pairs, mirror = false) {
  if (pairs.length < 2) return null;
  const u = center(pairs.map(p => p.image));
  const v = center(pairs.map(p => p.model));
  let dot = 0, cross = 0, variance = 0;
  for (const { image, model } of pairs) {
    const x = (image[0] - u[0]) * (mirror ? -1 : 1), y = image[1] - u[1];
    const a = model[0] - v[0], b = model[1] - v[1];
    dot += x * a + y * b;
    cross += x * b - y * a;
    variance += x * x + y * y;
  }
  if (variance < 1.e-6 || Math.hypot(dot, cross) < 1.e-6) return null;
  return { image: u, model: v, rotation: Math.atan2(cross, dot), scale: Math.hypot(dot, cross) / variance };
}

function matrix(r, anchor, scale) {
  const [x, y, w, h] = r.crop;
  const cx = x + w / 2, cy = y + h / 2;
  const s = Math.sin(r.rotation) * scale, c = Math.cos(r.rotation) * scale;
  const sign = r.mirror ? -1 : 1;
  const a = sign * c, b = sign * s;
  const tx = anchor[0] - a * cx + s * cy, ty = anchor[1] - b * cx - c * cy;
  return {
    css: 'matrix(' + [a, b, -s, c, tx, ty].join(',') + ')',
    screen: ([i, j]) => [a * i - s * j + tx, b * i + c * j + ty],
    image: ([u, v]) => [(a * (u - tx) + b * (v - ty)) / scale**2,
                          (-s * (u - tx) + c * (v - ty)) / scale**2],
  };
}

function row(tag, text = '', className = '') {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (className) el.className = className;
  return el;
}

// Approximate relative travel at 100%, used only for a user-confirmed first
// step. The two measured lengths remain visible so the user can refine it.
const travel = {
  'face.width': .042, 'eyes.spacing': .078, 'eyes.width': .11, 'eyes.size': .14,
  'mouth.width': .16, 'body.shoulders': .1, 'body.headSize': .135, 'body.height': .09,
  'body.armLength': .12, 'body.legLength': .06, 'body.handSize': .15, 'body.footSize': .14,
};

export function mountReference({ viewport, toast, frame, view, parts, getValues, setValues, controls }) {
  const $ = id => document.getElementById(id);
  const layer = $('imageLayer'), image = $('reference'), dock = $('refTools');
  const open = $('loadRef'), file = $('imageFile'), move = $('moveRef'), opacity = $('opacity');
  const swap = $('swapRef'), close = $('closeRef'), reset = $('fitRef');
  const abort = new AbortController();
  const listen = (el, event, fn, opts = {}) => el.addEventListener(event, fn, { ...opts, signal: abort.signal });
  const btn = (name, fn, title = name) => {
    const b = row('button', name);
    b.type = 'button'; b.title = title;
    // Transient controls are removed with their panel, including listeners.
    b.addEventListener('click', fn);
    return b;
  };
  const original = [...dock.childNodes];
  const bar = row('div', '', 'ref-row'), options = row('div', '', 'ref-options');
  const imageOpacity = opacity.closest('label');
  const selector = row('select');
  selector.setAttribute('aria-label', '参考图视角');
  const transform = btn('变换', () => choose('transform'), '缩放、旋转、镜像');
  const crop = btn('裁切', () => choose('crop'), '框选区域或拆分一张三视图');
  const align = btn('对齐', () => choose('align'), '按参考图与模型的对应点对齐');
  const measure = btn('比例', () => choose('measure'), '对照两点距离估算滑杆值');
  close.title = '移除当前视角的参考图';
  move.title = '拖动图片，滚轮缩放';
  const tools = { transform, crop, align, measure };
  bar.append(selector, move, imageOpacity, reset, swap, ...Object.values(tools), close);
  dock.replaceChildren(bar, options);
  dock.classList.add('ref-dock');
  const marks = row('canvas', '', 'ref-marks');
  layer.append(marks);
  const context = marks.getContext('2d');
  const slots = new Map(), urls = new Set(), decoded = new WeakMap();
  let active = 'front', enabled = false, moving = false, mode = '', drag, pending;
  let metric = '', currentUrl, openingView, disposed = false, free = false, importId = 0;
  const slot = () => slots.get(active);
  const px = () => viewport.worldPerPixel?.() ||
    Math.hypot(...viewport.unproject(1, 0).map((v, i) => v - viewport.unproject(0, 0)[i]));
  const geometry = r => matrix(r, viewport.project(r.anchor), r.units / px());
  const local = e => {
    const b = layer.getBoundingClientRect();
    return [e.clientX - b.left, e.clientY - b.top];
  };
  const keep = (r, point) => {
    const [x, y, w, h] = r.crop;
    return [clamp(point[0], x, x + w), clamp(point[1], y, y + h)];
  };
  const collect = () => {
    for (const url of urls) if (![...slots.values()].some(r => r.url === url)) {
      URL.revokeObjectURL(url); urls.delete(url);
    }
  };
  function fit(r, keepAngle = false) {
    if (!keepAngle) { r.rotation = 0; r.mirror = false; }
    const [, , w, h] = r.crop, c = Math.abs(Math.cos(r.rotation)), s = Math.abs(Math.sin(r.rotation));
    const W = $('stage').clientWidth, H = $('stage').clientHeight;
    r.units = r.fit = .93 * Math.min(W / (w * c + h * s), H / (h * c + w * s)) * px();
    r.anchor = viewport.unproject(W / 2, H / 2);
  }
  function place(r, imagePoint, target) {
    const pos = geometry(r).screen(imagePoint), anchor = viewport.project(r.anchor);
    r.anchor = viewport.unproject(anchor[0] + target[0] - pos[0], anchor[1] + target[1] - pos[1], r.anchor);
  }
  function record(source, rect) {
    const result = { ...source, crop: rect, opacity: source.opacity ?? 45, align: [], measure: [] };
    fit(result);
    return result;
  }
  // Trim only obvious top/bottom margins on flat or transparent turnarounds.
  // Work on a small temporary canvas, never the original reference.
  function subjectRows() {
    const fallback = [.025, .975];
    if (!image.complete || !image.naturalHeight) return fallback;
    const probe = row('canvas');
    const w = probe.width = 300, h = probe.height = 240;
    const c = probe.getContext('2d');
    if (!c) return fallback;
    c.drawImage(image, 0, 0, w, h);
    const bytes = c.getImageData(0, 0, w, h).data;
    const diff = i => Math.max(...[0, 1, 2].map(k =>
      Math.abs(bytes[i+k]*bytes[i+3] - bytes[k]*bytes[3]) / 255), Math.abs(bytes[i+3]-bytes[3]));
    if ([w-1, w*(h-1), w*h-1].some(i => diff(i*4) > 20)) return fallback;
    let top = h, bottom = 0;
    for (let y = 0; y < h; ++y) {
      let active = 0;
      for (let x = 0; x < w; ++x) {
        if (diff((y*w+x)*4) > 35 && ++active >= 3) {
          top = Math.min(top, y); bottom = y + 1; break;
        }
      }
    }
    return bottom - top > .55*h ? [top / h, bottom / h] : fallback;
  }
  function splitViews(r) {
    const names = ['front', 'side', 'back'];
    if (names.some(key => slots.has(key) && key !== active && slots.get(key).url !== r.url)) {
      return toast('已有其他视角的独立图片，请先移除或改用单图裁切', true);
    }
    mode = ''; active = 'front'; view(active);
    const all = parts(), body = all.find(p => p.name === 'body' || p.region === 'body');
    const full = body && r.h / (r.w / 3) > 1.45;
    if (full) frame('body');
    const crops = names.map((_, i) => record(r, [r.w * i / 3, 0, r.w / 3, r.h]));
    if (full) {
      const boxes = all.filter(p => p === body ||
        /^(?:head|face|scalp|hair\.|socks|wear\.(?:ears|shoes))/.test(p.name)).map(p => p.bounds);
      const z0 = Math.min(...boxes.map(b => b[0][2])), z1 = Math.max(...boxes.map(b => b[1][2]));
      const [top, bottom] = subjectRows();
      const height = (z1 - z0) / (bottom - top);
      const x = (body.bounds[0][0] + body.bounds[1][0]) / 2;
      const head = all.find(p => p.name === 'head' || p.name === 'face');
      const y = head ? (head.bounds[0][1] + head.bounds[1][1]) / 2 : 0;
      for (const crop of crops) {
        crop.units = crop.fit = height / r.h;
        crop.anchor = [x, y, z1 - (.5 - top)*height];
      }
    }
    names.forEach((key, i) => slots.set(key, crops[i]));
    collect(); sync();
  }
  function decode(part) {
    if (!decoded.has(part)) {
      const read = (text, Type) => {
        if (text instanceof Type) return text;
        if (Uint8Array.fromBase64) return new Type(Uint8Array.fromBase64(text).buffer);
        return new Type(Uint8Array.from(atob(text), c => c.charCodeAt(0)).buffer);
      };
      decoded.set(part, { points: read(part.positions, Float32Array),
                         ids: part.sourceIds && read(part.sourceIds, Uint32Array) });
    }
    return decoded.get(part);
  }
  function vertex(p) {
    const part = parts().find(q => q.name === p.name);
    if (!part?.positions) return null;
    const { points, ids } = decode(part);
    const index = ids ? ids.indexOf(p.vertex) : p.vertex;
    return index >= 0 && index * 3 + 2 < points.length ? points.slice(index * 3, index * 3 + 3) : null;
  }
  function point(p) {
    const now = vertex(p);
    return viewport.project(now && p.origin ? p.model.map((v, i) => v + now[i] - p.origin[i]) : p.model);
  }
  function crosshair([x, y], n, color) {
    context.beginPath();
    context.arc(x, y, 8, 0, 2 * Math.PI);
    context.fillStyle = color; context.fill();
    context.lineWidth = 1.6; context.strokeStyle = 'white'; context.stroke();
    context.font = 'bold 10px sans-serif';
    context.textAlign = 'center'; context.textBaseline = 'middle';
    context.fillStyle = 'white'; context.fillText(String(n), x, y);
  }
  function line(a, b, color) {
    context.beginPath(); context.moveTo(...a); context.lineTo(...b);
    context.lineWidth = 1.6; context.strokeStyle = color; context.stroke();
  }
  function render() {
    const r = slot();
    if (!enabled || free || !r || layer.hidden) return;
    const W = layer.clientWidth, H = layer.clientHeight;
    const mat = geometry(r);
    image.style.transform = mat.css;
    image.style.opacity = pending ? 0 : (mode === 'align' || mode === 'measure'
      ? Math.max(.74, r.opacity / 100) : r.opacity / 100);
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    if (marks.width !== Math.floor(W * ratio) || marks.height !== Math.floor(H * ratio)) {
      marks.width = Math.floor(W * ratio); marks.height = Math.floor(H * ratio);
    }
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, W, H);
    if (mode === 'crop' && drag?.crop) {
      const [a, b] = drag.crop, region = [a, [a[0], b[1]], b, [b[0], a[1]]].map(mat.screen);
      context.beginPath(); context.rect(0, 0, W, H);
      context.moveTo(...region[0]);
      for (const p of region) context.lineTo(...p);
      context.closePath(); context.fillStyle = '#211b4366'; context.fill('evenodd');
      context.strokeStyle = '#8161fd'; context.lineWidth = 2; context.stroke();
    }
    if (!['align', 'measure'].includes(mode)) return;
    const listed = r[mode], source = listed.map(p => mat.screen(p.image)), target = listed.map(point);
    if (mode === 'measure' && listed.length === 2) {
      line(...source, '#ab5220'); line(...target, '#5431bf');
    }
    listed.forEach((_, i) => {
      line(source[i], target[i], '#423c74aa');
      if (!pending) crosshair(source[i], i + 1, '#b4511e');
      crosshair(target[i], i + 1, '#6244da');
    });
    if (pending) crosshair(mat.screen(pending), listed.length + 1, '#b4511e');
    const label = options.querySelector('output');
    if (label && listed.length && !pending) {
      if (mode === 'align') {
        const rms = Math.sqrt(source.reduce((total, p, i) => total + distance(p, target[i])**2, 0) / listed.length);
        label.textContent = '对齐误差 ' + (rms * px()).toFixed(1) + ' mm';
      } else if (listed.length === 2) {
        label.textContent = '原图 ' + (distance(...source) * px()).toFixed(1) + ' / 模型 ' +
          (distance(...target) * px()).toFixed(1) + ' mm';
      }
    }
  }
  function register() {
    const r = slot(), pairs = r.align.map(p => ({ image: p.image, model: point(p) }));
    if (pairs.length === 1) place(r, pairs[0].image, pairs[0].model);
    else {
      const result = alignPoints(pairs, r.mirror);
      if (!result || result.scale * px() / r.fit > 30 || result.scale * px() / r.fit < .035) {
        toast('对应点太近或方向不一致，请重新取点', true); return;
      }
      r.rotation = result.rotation; r.units = result.scale * px();
      place(r, result.image, result.model);
    }
    render();
  }
  function applyRatio() {
    const r = slot(), c = controls().find(t => t.id === metric);
    if (!c || r.measure.length !== 2) return;
    const along = distance(...r.measure.map(p => geometry(r).screen(p.image)));
    const model = distance(...r.measure.map(point));
    if (Math.min(model, along) < 6) return toast('取点太近，放大后重新取点', true);
    const now = getValues()[metric], step = c.step || 1;
    const delta = clamp((along / model - 1) * 100 / travel[metric], -40, 40);
    const next = clamp(Math.round((now + delta) / step) * step, c.min, c.max);
    if (next === now) return toast('已接近目标或达到滑杆边界');
    setValues({ [metric]: next });
  }
  function interval(label, val, min, max, fn) {
    const wrap = row('label', label), input = row('input'), value = row('b');
    input.type = 'range'; input.min = min; input.max = max; input.value = Math.round(val);
    value.textContent = input.value;
    input.addEventListener('input', () => { value.textContent = input.value; fn(+input.value); render(); });
    wrap.append(input, value); return wrap;
  }
  function panel() {
    const r = slot();
    options.replaceChildren();
    options.hidden = !mode && !!r;
    if (!r) {
      options.append(btn('为' + views[active] + '添加图片', pick));
      for (const [name, item] of slots) options.append(btn('沿用' + views[name] + '图', () => {
        slots.set(active, record(item, [0, 0, item.w, item.h])); sync();
      }));
    } else if (mode === 'transform') {
      options.append(interval('缩放 %', r.units / r.fit * 100, 5, Math.max(500, 100 * r.units / r.fit),
                              n => { r.units = r.fit * n / 100; }),
                     interval('旋转 °', r.rotation * 180 / Math.PI, -180, 180,
                              n => { r.rotation = n * Math.PI / 180; }));
      const flip = btn('镜像', () => { r.mirror = !r.mirror; sync(); });
      flip.classList.toggle('selected', r.mirror); options.append(flip);
    } else if (mode === 'crop') {
      options.append(row('span', '在图上拖框裁切'), btn('还原整图', () => {
        slots.set(active, record(r, [0, 0, r.w, r.h])); sync();
      }), btn('三列拆成正、侧、背', () => splitViews(r)));
    } else if (mode === 'align' || mode === 'measure') {
      const list = r[mode], count = list.length;
      const ready = mode === 'measure' && count === 2;
      const tip = pending ? '点模型上对应位置' : ready ? '' : '在原图点第 ' + (count + 1) + ' 个位置';
      if (tip) options.append(row('span', tip, pending ? 'ref-model' : 'ref-image'));
      if (mode === 'measure') {
        const choice = row('select');
        choice.setAttribute('aria-label', '按测量结果调整的参数');
        for (const c of controls().filter(c => Object.hasOwn(travel, c.id))) {
          const option = row('option', c.label); option.value = c.id; choice.append(option);
        }
        if ([...choice.options].some(o => o.value === metric)) choice.value = metric;
        metric = choice.value;
        choice.addEventListener('change', () => { metric = choice.value; });
        if (metric) options.append(choice);
        if (ready && metric) options.append(btn('试调一次', applyRatio, '依据两点距离估算，单次调整最多 40%'));
      } else if (count && !pending) {
        options.append(btn(count === 1 ? '移到对应点' : '按 ' + count + ' 点对齐', register));
      }
      if (count && !pending) options.append(row('output'));
      if (pending || count) options.append(btn('撤销取点', () => {
        if (pending) pending = null; else list.pop(); sync();
      }), btn('清空取点', () => { pending = null; list.length = 0; sync(); }));
      options.append(btn('完成', () => choose('')));
    }
  }
  function sync() {
    const r = slot();
    layer.hidden = !enabled || free || !r;
    dock.hidden = !enabled;
    open.classList.toggle('selected', enabled);
    selector.replaceChildren();
    for (const [name, label] of Object.entries(views)) {
      const option = row('option', label + (slots.has(name) ? ' ·' : ''));
      option.value = name; option.selected = active === name; selector.append(option);
    }
    for (const [key, b] of Object.entries(tools)) b.classList.toggle('selected', mode === key);
    for (const e of [move, imageOpacity, reset, ...Object.values(tools)]) e.hidden = !r || free;
    layer.classList.toggle('movable', moving || !!mode);
    layer.classList.toggle('ref-picking', mode === 'align' || mode === 'measure' || mode === 'crop');
    move.classList.toggle('selected', moving && !mode);
    if (!enabled) return;
    if (free) {
      options.replaceChildren(btn('回到' + views[active], () => view(active)));
      options.hidden = false; return;
    }
    if (r) {
      if (currentUrl !== r.url) image.src = currentUrl = r.url;
      const [x, y, w, h] = r.crop;
      image.style.width = r.w + 'px'; image.style.height = r.h + 'px';
      image.style.clipPath = 'inset(' + [y, r.w - x - w, r.h - y - h, x].map(v => Math.max(v, 0) + 'px').join(' ') + ')';
      opacity.value = r.opacity;
    }
    panel(); render();
  }
  function choose(name) {
    mode = name === mode ? '' : name;
    pending = drag = null; moving = false; sync();
  }
  function pick() { openingView = active; file.click(); }
  listen(open, 'click', () => {
    if (!slots.size) return pick();
    enabled = !enabled; pending = drag = null;
    if (enabled && free) view(active);
    sync();
  });
  listen(swap, 'click', pick);
  listen(file, 'change', async () => {
    const source = file.files[0]; file.value = '';
    if (!source) return;
    const request = ++importId;
    const dest = openingView || active, url = URL.createObjectURL(source), probe = new Image();
    probe.src = url;
    try { await probe.decode(); }
    catch { URL.revokeObjectURL(url); if (!disposed && request === importId) toast('图片无法读取', true); return; }
    if (disposed || request !== importId) { URL.revokeObjectURL(url); return; }
    const w = probe.naturalWidth, h = probe.naturalHeight;
    urls.add(url);
    active = dest; free = false; mode = ''; pending = drag = null;
    view(dest);
    slots.set(dest, record({ url, w, h }, [0, 0, w, h]));
    enabled = moving = true; collect(); sync();
  });
  listen(selector, 'change', () => view(selector.value));
  listen(move, 'click', () => { moving = !!mode || !moving; mode = ''; pending = drag = null; sync(); });
  listen(opacity, 'input', () => { if (slot()) { slot().opacity = +opacity.value; render(); } });
  listen(reset, 'click', () => { fit(slot()); pending = null; sync(); });
  listen(close, 'click', () => {
    importId++;
    slots.delete(active); collect();
    image.removeAttribute('src'); currentUrl = null;
    mode = ''; pending = drag = null; enabled = moving = false; sync();
  });
  listen(layer, 'pointerdown', e => {
    if (!e.isPrimary || e.button !== 0 || !slot()) return;
    const r = slot(), pos = local(e), mat = geometry(r), origin = mat.image(pos);
    if (mode === 'align' || mode === 'measure') {
      if (!pending) {
        if (mode === 'measure' && r.measure.length === 2) return;
        if (distance(origin, keep(r, origin)) > .5) return toast('请在参考图范围内落点', true);
        pending = origin;
      } else {
        const hit = viewport.hit(...pos);
        if (!hit) return toast('请在模型表面选择对应位置', true);
        r[mode].push({ image: pending, model: hit.point, name: hit.name, vertex: hit.vertex,
                       origin: vertex(hit) });
        pending = null;
      }
      sync(); return;
    }
    if (mode === 'crop') drag = { crop: [keep(r, origin), keep(r, origin)] };
    else drag = { origin };
    layer.setPointerCapture(e.pointerId);
  });
  listen(layer, 'pointermove', e => {
    if (!drag || !slot()) return;
    const r = slot(), pos = local(e);
    if (drag.crop) drag.crop[1] = keep(r, geometry(r).image(pos));
    else place(r, drag.origin, pos);
    render();
  });
  listen(layer, 'pointerup', () => {
    if (drag?.crop && slot()) {
      const [a, b] = drag.crop, w = Math.abs(a[0] - b[0]), h = Math.abs(a[1] - b[1]);
      if (Math.min(w, h) > 12) {
        const r = slot(); r.crop = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), w, h];
        r.align = []; r.measure = []; fit(r, true); mode = ''; moving = true;
      }
    }
    drag = null; sync();
  });
  listen(layer, 'lostpointercapture', () => { drag = null; render(); });
  listen(layer, 'wheel', e => {
    e.preventDefault();
    const r = slot();
    if (!r || pending) return;
    const pos = local(e), anchor = geometry(r).image(pos);
    r.units = clamp(r.units * Math.exp(-e.deltaY * .001), .05 * r.fit, 30 * r.fit);
    place(r, anchor, pos);
    if (mode === 'transform') panel();
    render();
  }, { passive: false });
  sync();
  return {
    onView(name) {
      free = !Object.hasOwn(views, name);
      if (!free) active = name;
      mode = ''; pending = drag = null; moving = false;
      sync();
    },
    onRender: render,
    cancelImport() { importId++; },
    dispose() {
      disposed = true; abort.abort(); slots.clear(); collect(); marks.remove();
      dock.replaceChildren(...original); dock.classList.remove('ref-dock');
      layer.classList.remove('movable', 'ref-picking'); layer.hidden = dock.hidden = true;
      image.removeAttribute('src'); image.removeAttribute('style'); open.classList.remove('selected');
    },
  };
}
