import {
  el,
  title,
  note,
  btn,
  tools,
  card,
  check,
  label,
  field,
  dropdown,
  range,
  chooseFile,
  brushCircle,
  toolPointer,
  partName,
} from './widgets.mjs';

// UV and normal splits give some source vertices more than one display ID.
// Build protection regions in the original vertex order, just like .target.
const decoded = new WeakMap();
function surface(part) {
  if (decoded.has(part)) return decoded.get(part);
  function read(data, Type) {
    if (data instanceof Type) return data;
    const bytes = Uint8Array.fromBase64 ? Uint8Array.fromBase64(data) :
      Uint8Array.from(atob(data), c => c.charCodeAt(0));
    return new Type(bytes.buffer);
  }
  const source = part.sourceIds && read(part.sourceIds, Uint32Array);
  const pos = read(part.positions, Float32Array), faces = read(part.indices, Uint32Array);
  const vertex = Array(part.vertices), graph = Array.from(vertex, () => new Set());
  for (let i = 0; i < pos.length / 3; ++i) vertex[source ? source[i] : i] = pos.subarray(i*3, i*3+3);
  for (let i = 0; i < faces.length; i += 3) {
    for (let k = 0; k < 3; k++) {
      const p = faces[i+k], q = faces[i+(k+1)%3];
      const a = source ? source[p] : p, b = source ? source[q] : q;
      graph[a].add(b); graph[b].add(a);
    }
  }
  const result = { vertex, graph };
  decoded.set(part, result);
  return result;
}

function protect(part, brush, vertices, index, radius, mirrored) {
  const { vertex, graph } = surface(part);
  const distance = (p, q) => Math.hypot(p[0]-q[0], p[1]-q[1], p[2]-q[2]);
  const queue = [index], d = new Float64Array(vertex.length).fill(Infinity);
  if (mirrored) {
    const [x,y,z] = vertex[index], opposite = [part.bounds[0][0] + part.bounds[1][0] - x, y, z];
    let best = Infinity, other = index;
    vertex.forEach((v,i) => {
      const delta = distance(opposite, v);
      if (delta < best) { best = delta; other = i; }
    });
    if (other !== index) queue.push(other);
  }
  for (const i of queue) d[i] = 0;
  for (let n = 0; n < queue.length; n++) {
    const a = queue[n];
    if (brush === 'protect') vertices.add(a); else vertices.delete(a);
    for (const b of graph[a]) {
      const candidate = d[a] + distance(vertex[a], vertex[b]);
      if (candidate < radius && candidate < d[b]) { d[b] = candidate; queue.push(b); }
    }
  }
}

export function mount(ctx) {
  const { panel, overlay, viewport, catalog } = ctx;
  panel.classList.add('studioPanel');
  const circle = brushCircle(overlay);
  const mask = el('canvas');
  Object.assign(mask.style, { position:'absolute', inset:'0', width:'100%', height:'100%', pointerEvents:'none' });
  overlay.prepend(mask);
  let selected,
    owner = catalog.parts.find((p) => ['head', 'face'].includes(p.name))?.name ?? catalog.parts[0]?.name;
  let mode = 'move',
    draw = false,
    mirror = true,
    radius = 22,
    strength = 38,
    grabbing,
    units = 1;
  const layers = () => ctx.get().targets ?? [];
  const current = () => layers().find((t) => t.id === selected);
  const masking = () => mode === 'protect' || mode === 'unprotect';
  const info = () => catalog.parts.find(p => p.name === owner);
  const visible = () => ctx.parts().find(p => p.name === owner);
  function render() {
    const part = visible(), entry = current();
    const region = grabbing?.region ?? entry?.protected ?? [];
    const seams = entry?.protectSeams !== false ? info()?.seams ?? [] : [];
    mask.hidden = !part || !draw || (!masking() && !region.length && !region.size);
    if (mask.hidden) return;
    const c = mask.getContext('2d');
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    mask.width = Math.round(overlay.clientWidth*ratio);
    mask.height = Math.round(overlay.clientHeight*ratio);
    c.scale(ratio, ratio);
    const { vertex } = surface(part);
    const mark = (ids, color) => {
      c.fillStyle = color;
      for (const i of ids) {
        if (!vertex[i]) continue;
        const [x, y] = viewport.project(vertex[i]);
        c.fillRect(x - 2, y - 2, 4, 4);
      }
    };
    if (masking()) mark(seams, '#f4ad38b8');
    mark(region, '#5644debf');
  }
  function paint(hit) {
    if (!hit || hit.name !== owner || hit.vertex === grabbing.previous) return;
    grabbing.previous = hit.vertex;
    protect(visible(), mode, grabbing.region, hit.vertex, radius * ctx.worldScale(), mirror);
    render();
  }
  function update(set, transient = false) {
    const cfg = structuredClone(ctx.get());
    cfg.targets ??= [];
    const target = cfg.targets.find((t) => t.id === selected);
    set(cfg, target);
    ctx.set(cfg.targets.length ? cfg : {}, { transient });
  }
  function add(delta = []) {
    const info = catalog.parts.find((p) => p.name === owner);
    selected = crypto.randomUUID();
    update((cfg) =>
      cfg.targets.push({
        id: selected,
        label: '修形 ' + (cfg.targets.length + 1),
        part: owner,
        count: info.vertices,
        strokes: [],
        deltas: delta,
        enabled: true,
        weight: 100,
      })
    );
    renderUI();
  }
  function select(id) {
    selected = id;
    owner = current()?.part ?? owner;
    renderUI();
  }
  function pick(name) {
    if (!catalog.parts.some((p) => p.name === name)) {
      ctx.toast('新发束和衣物请在对应的设计页调整');
      return;
    }
    owner = name;
    selected = layers().find((t) => t.part === owner)?.id;
    renderUI();
  }
  function stroke(x, y, last) {
    const p = grabbing;
    if (!p) return;
    const end = viewport.unproject(x, y, p.hit.point);
    const d = end.map((v, k) => (v - p.start[k]) / ctx.worldScale());
    const distance = Math.hypot(...d);
    const delta = d.map((a) => a * Math.min(1, 24.999 / Math.max(distance, 0.001)));
    const s = { mode, radius, mirror, vertex: p.hit.vertex, strength: strength / 100, delta };
    const cfg = structuredClone(p.before);
    const target = cfg.targets.find((t) => t.id === selected);
    if (mode !== 'move' || distance > 0.01) (target.strokes ??= []).push(s);
    ctx.set(cfg, { transient: !last });
    if (last) grabbing = null;
  }
  const callbacks = {
    down(x, y) {
      const hit = viewport.hit(x, y);
      if (!hit || hit.name !== owner) {
        ctx.toast('请在选中的部件上起笔。遮挡时旋转模型或切换编辑部件。');
        return false;
      }
      if (!visible() || visible().vertices !== info()?.vertices || visible().wardrobe && !info()?.wardrobe) {
        ctx.toast('当前衣物或部件已替换，请先恢复原部件再修形。');
        return false;
      }
      if (!current()) add();
      if (!current() || current().enabled === false || ctx.get().enabled === false) {
        ctx.toast('请先开启修形和当前图层');
        return false;
      }
      grabbing = { hit, start: viewport.unproject(x, y, hit.point), before: structuredClone(ctx.get()) };
      if (masking()) {
        grabbing.region = new Set(current().protected ?? []);
        paint(hit);
      }
    },
    move(x, y, down) {
      circle(x, y, (radius * ctx.worldScale()) / viewport.worldPerPixel());
      if (down && mode === 'move') stroke(x, y, false);
      if (down && grabbing?.region) paint(viewport.hit(x, y));
    },
    up(x, y) {
      if (grabbing?.region) {
        paint(viewport.hit(x, y));
        const ids = [...grabbing.region].sort((a,b) => a-b);
        grabbing = null;
        update((cfg, target) => { target.protected = ids; });
        renderUI();
        return;
      }
      stroke(x, y, true);
    },
    cancel() {
      if (grabbing && !grabbing.region) ctx.set(grabbing.before);
      grabbing = null;
      render();
    },
    leave() {
      circle();
    },
  };
  async function load(file) {
    if (file.size > 14e6) throw Error('形态文件过大');
    const rows = (await file.text()).split(/\r?\n/),
      delta = [];
    const ids = new Set();
    const info = catalog.parts.find((p) => p.name === owner);
    for (const line of rows) {
      if (/^# form3d /.test(line)) {
        const [name, count] = line.slice(9).trim().split(/\s+/);
        if (name !== owner || Number(count) !== info.vertices) throw Error('目标部件或顶点数量不匹配');
      }
      const value = line.split('#')[0].trim();
      if (!value) continue;
      const [i, x, y, z, ...more] = value.split(/\s+/).map(Number);
      if (
        more.length ||
        ![i, x, y, z].every(Number.isFinite) ||
        !Number.isInteger(i) ||
        i < 0 ||
        i >= info.vertices
      )
        throw Error('无效的形态行或顶点编号');
      if (ids.has(i)) throw Error('形态文件含重复顶点 ' + i);
      ids.add(i);
      delta.push([i, x * units, y * units, z * units]);
    }
    if (!delta.length) throw Error('没有找到顶点位移');
    add(delta);
  }
  async function save() {
    try {
      const r = await ctx.exportTarget(selected);
      if (!r.deltas.length) return ctx.toast('这层没有可导出的位移，请检查保护区和笔触。');
      const lines = ['# form3d ' + r.part + ' ' + r.count, '# vertex dx dy dz (mm)'];
      for (const v of r.deltas) lines.push(v.join(' '));
      ctx.download(new Blob([lines.join('\n') + '\n'], { type: 'text/plain' }), current().label + '.target');
    } catch (e) {
      ctx.toast(e.message, true);
    }
  }
  function renderUI() {
    circle();
    toolPointer(ctx, draw, callbacks);
    const t = current();
    render();
    const list = el('div', 'layerList');
    for (const layer of [...layers()].reverse())
      list.append(
        btn(
          (layer.enabled === false ? '○ ' : '● ') +
            (layer.label || layer.id) +
            '  ·  ' +
            layer.part +
            '  ' +
            (layer.weight ?? 100) +
            '%',
          () => select(layer.id),
          layer.id === selected
        )
      );
    panel.replaceChildren(
      label(
        '部件',
        dropdown(
          catalog.parts.map((p) => [p.name, partName(p.name)]),
          owner,
          pick
        )
      ),
      tools(
        btn(
          '旋转 / 选取',
          () => {
            draw = false;
            renderUI();
          },
          !draw
        ),
        btn(
          '在模型上修形',
          () => {
            draw = true;
            renderUI();
          },
          draw
        )
      ),
      card(
        tools(
          ...[
            ['move', '拉动'],
            ['smooth', '平滑'],
            ['inflate', '鼓起'],
            ['flatten', '压平'],
            ['pinch', '收拢'],
            ['relax', '均匀'],
            ['protect', '涂保护区'],
            ['unprotect', '擦除保护'],
          ].map(([id, name]) =>
            btn(
              name,
              () => {
                mode = id;
                draw = true;
                renderUI();
              },
              mode === id
            )
          )
        ),
        range('半径', 1, 180, 1, radius, (v) => (radius = v), ' mm'),
        range('力度', -100, 100, 1, strength, (v) => (strength = v), '%'),
        check('部件内左右镜像', mirror, (v) => (mirror = v)),
        note(
          masking() ? '拖动笔刷。紫色为本层保护点，金色为接缝。' : mode === 'move'
            ? '拖动表面改变形状。每笔最多移动 25 mm。'
            : '点按表面施加一笔，负力度产生相反效果。'
        )
      ),
      tools(
        check('启用修形', ctx.get().enabled !== false, (v) => update((c) => (c.enabled = v))),
        btn('＋ 新图层', () => add())
      ),
      list
    );
    if (t) {
      const controls = card(
        label(
          '名称',
          field(t.label || t.id, (v) => {
            update((c, l) => (l.label = v));
            renderUI();
          })
        ),
        range(
          '图层强度',
          -100,
          100,
          1,
          t.weight ?? 100,
          (v, temp) => {
            update((c, l) => (l.weight = v), temp);
            if (!temp) renderUI();
          },
          '%'
        ),
        tools(
          check('可见', t.enabled !== false, (v) => {
            update((c, l) => (l.enabled = v));
            renderUI();
          }),
          btn('导出形态', save),
          btn('移除图层', () => {
            update((c) => {
              c.targets = c.targets.filter((a) => a.id !== selected);
              for (const a of c.targets) a.drivers = (a.drivers ?? []).filter((k) => k !== selected);
            });
            select(layers().at(-1)?.id);
          })
        )
      );
      if (info()?.seams?.length) controls.append(check('保护接缝', t.protectSeams !== false, value => {
        update((c, l) => { l.protectSeams = value; }); render();
      }));
      if (t.protected?.length) {
        controls.append(
          range('边缘羽化', 0, 30, .5, t.feather ?? 3, (value, temporary) => {
            update((c,l) => { l.feather = value; }, temporary);
          }, ' mm'),
          tools(btn('清空保护区 · ' + t.protected.length + ' 点', () => {
            update((c,l) => { l.protected = []; }); renderUI();
          }))
        );
      }
      if (t.strokes?.length) controls.append(tools(btn('撤回本层最后一笔', () => {
        update((c,l) => { l.strokes.pop(); }); renderUI();
      })));
      if (layers().length > 1) {
        const drivers = el('details');
        drivers.append(
          el('summary', '', '组合修正'),
          note('勾选的图层同时启用时才叠加这层修正，效果按各层正向强度相乘。')
        );
        function dependent(layer, visited = new Set()) {
          if (!layer || visited.has(layer.id)) return false;
          visited.add(layer.id);
          return layer.id === selected || (layer.drivers ?? []).some(id =>
            dependent(layers().find(p => p.id === id), visited));
        }
        for (const a of layers().filter(k => !dependent(k)))
          drivers.append(
            check(a.label ?? a.id, (t.drivers ?? []).includes(a.id), (v) =>
              update(
                (c, l) =>
                  (l.drivers = v ? [...(l.drivers ?? []), a.id] : l.drivers.filter((id) => id !== a.id))
              )
            )
          );
        controls.append(drivers);
      }
      panel.append(controls);
    }
    panel.append(
      title('从顶点位移导入'),
      tools(
        dropdown(
          [
            ['1', '毫米'],
            ['10', '厘米'],
            ['100', '分米'],
            ['1000', '米'],
          ],
          String(units),
          (v) => (units = Number(v))
        ),
        btn('导入 .target', () => chooseFile('.target,.txt', load, ctx))
      ),
      note('只接受顶点顺序一致、坐标轴相同的网格。每行填写顶点编号和 X、Y、Z 位移，导出统一使用毫米。')
    );
  }
  function refresh() {
    selected = current()?.id ?? layers().at(-1)?.id;
    owner = current()?.part ?? owner;
    renderUI();
  }
  refresh();
  return {
    pick,
    refresh,
    render,
    dispose() {
      toolPointer(ctx, false);
      circle();
      mask.remove();
    },
  };
}
