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
import { unpack } from './viewport.mjs';

export function mount(ctx) {
  const { panel, overlay, viewport, catalog } = ctx;
  panel.classList.add('studioPanel');
  let owner = ctx.parts().find((p) => ['head', 'face'].includes(p.name))?.name ?? ctx.parts()[0].name;
  let selected,
    region = '',
    ink = '#63398d',
    diameter = 12,
    alpha = 100,
    hardness = 85,
    mirror = false,
    showUV = false,
    zoom = 1,
    drag,
    palette = 0,
    tool = 'select',
    painted,
    cached,
    painting;
  const circle = brushCircle(overlay);
  const paper = el('div', 'textureWindow'),
    grid = el('canvas', 'uvGrid');
  const uv = el('canvas', 'uvEditor');
  uv.width = uv.height = grid.width = grid.height = 1024;
  paper.append(uv, grid);
  const zoomReadout = el('output', '', '100%');
  const resolution = () => style().resolution ?? 1024;
  function magnify(next, anchor) {
    const x = anchor?.[0] ?? paper.clientWidth / 2,
      y = anchor?.[1] ?? paper.clientHeight / 2;
    const dx = (paper.scrollLeft + x) / zoom,
      dy = (paper.scrollTop + y) / zoom;
    zoom = Math.max(1, Math.min(16, next));
    zoomReadout.textContent = Math.round(zoom * 100) + '%';
    grid.style.width = uv.style.width = zoom * 100 + '%';
    paper.scrollLeft = dx * zoom - x;
    paper.scrollTop = dy * zoom - y;
  }
  function paintGrid() {
    const p = row();
    grid.hidden = !showUV || !p?.uv;
    if (grid.hidden) return;
    const ctx = grid.getContext('2d'),
      coords = unpack(p.uv),
      faces = unpack(p.indices, Uint32Array);
    ctx.clearRect(0, 0, grid.width, grid.height);
    ctx.beginPath();
    for (let i = 0; i < faces.length; i += 3) {
      for (const shift of [0, -1]) {
        if (shift && ![0, 1, 2].some((j) => coords[2 * faces[i + j]] > 1)) continue;
        for (let j = 0; j < 3; j++) {
          const at = 2 * faces[i + j],
            x = (coords[at] + shift) * grid.width,
            y = coords[at + 1] * grid.height;
          if (j) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
        }
        ctx.closePath();
      }
    }
    ctx.strokeStyle = '#6daafa';
    ctx.lineWidth = 0.85;
    ctx.stroke();
  }
  paper.onwheel = (e) => {
    if (!e.ctrlKey && !e.altKey) return;
    e.preventDefault();
    const r = paper.getBoundingClientRect();
    magnify(zoom * (e.deltaY < 0 ? 1.25 : 0.8), [e.clientX - r.left, e.clientY - r.top]);
  };
  const g = uv.getContext('2d', { willReadFrequently: true });
  const row = () => ctx.parts().find((p) => p.name === owner);
  const style = () => ctx.get().parts?.[owner] ?? {};
  const layers = () => style().layers ?? [];
  const current = () => layers().find((t) => t.id === selected);
  function update(set, temp = false) {
    const cfg = structuredClone(ctx.get());
    cfg.parts ??= {};
    const s = (cfg.parts[owner] ??= {});
    set(
      s,
      (s.layers ?? []).find((t) => t.id === selected)
    );
    if (!s.layers?.length) delete s.layers;
    if (!Object.keys(s).length) delete cfg.parts[owner];
    ctx.set(Object.keys(cfg.parts).length ? cfg : {}, { transient: temp });
  }
  function pick(name) {
    if (!ctx.parts().some((p) => p.name === name)) return;
    owner = name;
    magnify(1);
    selected = layers().at(-1)?.id;
    tool = 'select';
    refresh();
  }
  function add(props = {}) {
    selected = crypto.randomUUID();
    const item = {
      id: selected,
      label: '图层 ' + (layers().length + 1),
      mode: 'normal',
      color: ink,
      opacity: 1,
      visible: true,
      ...props,
    };
    item.id = selected;
    if (region) item.region = region;
    update((s) => (s.layers ??= []).push(item));
    redraw();
  }
  function paintUV() {
    const p = row();
    if (!p || painting) return;
    const id = p.texture ?? p.color;
    if (cached === id) return;
    cached = id;
    painted = null;
    grid.width = grid.height = uv.width = uv.height = resolution();
    paintGrid();
    g.fillStyle = p.color ?? '#ffffff';
    g.fillRect(0, 0, uv.width, uv.height);
    if (!p.texture) return;
    const img = new Image();
    img.onload = () => {
      if (id !== cached || painting) return;
      uv.width = grid.width = img.naturalWidth;
      uv.height = grid.height = img.naturalHeight;
      paintGrid();
      g.drawImage(img, 0, 0);
      painted = img;
    };
    img.src = p.texture;
  }
  async function savePNG() {
    if (!painted) return ctx.toast('请先创建图层并等待贴图载入');
    const a = document.createElement('a');
    a.download = owner + '.png';
    a.href = painted.src;
    a.click();
  }
  function point(x, y) {
    const h = viewport.hit(x, y);
    if (!h || h.name !== owner || !h.uv) return null;
    return h.uv.map((f) => f - Math.floor(f));
  }
  function setInk(v) {
    ink = v;
    if (current()?.fill) update((s, l) => (l.color = v));
    redraw();
  }
  function begin(p) {
    if (!p) {
      ctx.toast('请在选中的部件上绘制，先创建图层以生成 UV');
      return false;
    }
    if (tool === 'picker') {
      const rgb = g.getImageData(
        Math.min(uv.width - 1, Math.floor(p[0] * uv.width)),
        Math.min(uv.height - 1, Math.floor(p[1] * uv.height)),
        1,
        1
      ).data;
      const color =
        '#' +
        [...rgb]
          .slice(0, 3)
          .map((k) => k.toString(16).padStart(2, '0'))
          .join('');
      ink = color;
      tool = 'select';
      redraw();
      return false;
    }
    if (tool === 'select') return false;
    if (!current()) add();
    if (current()?.visible === false) {
      ctx.toast('当前图层已隐藏');
      return false;
    }
    painting = { segments: [], last: null, width: Math.min(1, diameter / Math.min(uv.width, uv.height)) };
    stroke(p);
    return true;
  }
  function stroke(p) {
    if (!painting) return;
    if (!p) {
      painting.last = null;
      return;
    }
    const prev = painting.last;
    if (!prev || Math.hypot(p[0] - prev[0], p[1] - prev[1]) > 0.08) painting.segments.push([]);
    painting.segments.at(-1).push(p);
    const a = painting.segments.at(-1).length > 1 ? prev : p;
    g.save();
    g.globalAlpha = alpha / 100;
    g.strokeStyle = tool === 'erase' ? '#eeeeef' : ink;
    g.lineWidth = diameter * (0.47 + (0.53 * hardness) / 100);
    g.lineCap = 'round';
    if (hardness < 100) g.filter = 'blur(' + (1 - hardness / 100) * diameter * 0.15 + 'px)';
    for (const flip of mirror ? [false, true] : [false]) {
      g.beginPath();
      g.moveTo((flip ? 1 - a[0] : a[0]) * uv.width, a[1] * uv.height);
      g.lineTo((flip ? 1 - p[0] : p[0]) * uv.width, p[1] * uv.height);
      g.stroke();
    }
    g.restore();
    painting.last = p;
  }
  function finish(cancel = false) {
    if (!painting) return;
    const width = painting.width;
    if (!cancel)
      update((s, l) => {
        for (const points of painting.segments)
          (l.strokes ??= []).push({
            points,
            color: ink,
            width,
            hardness: hardness / 100,
            mirror,
            opacity: alpha / 100,
            erase: tool === 'erase',
          });
      });
    painting = null;
    cached = null;
    if (cancel) paintUV();
  }
  const callbacks = {
    down: (x, y) => begin(point(x, y)),
    move(x, y, down) {
      circle(x, y, Math.max(3, diameter * 0.5));
      if (down) stroke(point(x, y));
    },
    up: () => finish(),
    cancel: () => finish(true),
    leave: () => circle(),
  };
  const local = (e) => {
    const r = uv.getBoundingClientRect();
    return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height].map((v) =>
      Math.min(1, Math.max(0, v))
    );
  };
  uv.onpointerdown = (e) => {
    if (e.button === 1 || e.shiftKey || (tool === 'select' && zoom > 1)) {
      drag = { x: e.clientX, y: e.clientY, left: paper.scrollLeft, top: paper.scrollTop };
      uv.setPointerCapture(e.pointerId);
      e.preventDefault();
      return;
    }
    if (e.button === 0 && begin(local(e))) uv.setPointerCapture(e.pointerId);
  };
  uv.onpointermove = (e) => {
    if (drag) {
      paper.scrollLeft = drag.left + drag.x - e.clientX;
      paper.scrollTop = drag.top + drag.y - e.clientY;
      return;
    }
    if (uv.hasPointerCapture(e.pointerId)) stroke(local(e));
  };
  uv.onpointerup = (e) => {
    if (uv.hasPointerCapture(e.pointerId)) {
      drag = null;
      finish();
      uv.releasePointerCapture(e.pointerId);
    }
  };
  uv.onpointercancel = () => {
    drag = null;
    finish(true);
  };
  function move(step) {
    update((s) => {
      const i = s.layers.findIndex((t) => t.id === selected),
        j = i + step;
      if (j >= 0 && j < s.layers.length) [s.layers[i], s.layers[j]] = [s.layers[j], s.layers[i]];
    });
    redraw();
  }
  function importImage() {
    const part = owner;
    chooseFile(
      'image/png,image/jpeg,image/webp',
      async (file) => {
        if (file.size > 8 * 1024 * 1024) throw Error('单张贴图不能超过 8 MB');
        const image = await new Promise((ok, fail) => {
          const r = new FileReader();
          r.onload = () => ok(r.result);
          r.onerror = fail;
          r.readAsDataURL(file);
        });
        const ref = await ctx.uploadImage(image);
        if (part !== owner) throw Error('已切换部件，请重新导入贴图');
        add({ image: ref, label: file.name });
      },
      ctx
    );
  }
  function toolMode(value) {
    tool = value;
    if (!current() && ['draw', 'erase'].includes(tool)) add();
    else redraw();
  }
  function redraw() {
    const scroll = [paper.scrollLeft, paper.scrollTop];
    const item = current(),
      s = style(),
      gradient = s.gradient;
    const regions = row()?.originalSurface ? (catalog.regions[owner] ?? []) : [];
    const selector = dropdown([['', '整件'], ...regions.map((r) => [r.id, r.label])], region, (v) => {
      region = v;
      if (current()) {
        update((s, l) => {
          if (v) l.region = v;
          else delete l.region;
        });
      }
      redraw();
    });
    toolPointer(ctx, tool !== 'select', callbacks);
    circle();
    const colors = tools();
    for (const c of catalog.palettes[palette].colors) {
      const b = btn('', () => setInk(c));
      b.style.background = c;
      b.className = 'swatch';
      b.title = c;
      colors.append(b);
    }
    const picker = tools(
      field(ink, setInk, 'color'),
      dropdown(
        catalog.palettes.map((p, i) => [i, p.label]),
        palette,
        (i) => {
          palette = Number(i);
          redraw();
        }
      )
    );
    const list = el('div', 'layerList');
    for (const l of [...layers()].reverse()) {
      const b = btn(
        (l.visible === false ? '○ ' : '● ') +
          (l.label || l.id) +
          ' · ' +
          Math.round((l.opacity ?? 1) * 100) +
          '%',
        () => {
          selected = l.id;
          region = l.region ?? '';
          if (l.color) ink = l.color;
          redraw();
        },
        l.id === selected
      );
      list.append(b);
    }
    panel.replaceChildren(
      label(
        '部件',
        dropdown(
          ctx.parts().map((p) => [p.name, partName(p.name)]),
          owner,
          pick
        )
      ),
      tools(
        ...[
          ['select', '选取'],
          ['draw', '画笔'],
          ['erase', '橡皮'],
          ['picker', '取色'],
        ].map(([k, n]) => btn(n, () => toolMode(k), tool === k))
      ),
      ...(regions.length ? [label('范围', selector)] : []),
      picker,
      colors,
      tools(
        btn('＋ 绘画层', () => {
          tool = 'draw';
          add();
        }),
        btn('＋ 染色层', () => add({ fill: true, mode: 'dye', label: '染色 ' + (layers().length + 1) })),
        btn('导入贴图', importImage)
      ),
      list
    );
    if (tool !== 'select')
      panel.append(
        range('笔刷', 1, 160, 1, diameter, (v) => (diameter = v), ' px'),
        range('笔刷浓度', 1, 100, 1, alpha, (v) => (alpha = v), '%'),
        range('笔刷硬度', 0, 100, 1, hardness, (v) => (hardness = v), '%'),
        check('沿贴图中线镜像', mirror, (v) => (mirror = v)),
        note('可以直接画在模型和下方贴图上。选择「选取」可旋转模型或点选其他部件。')
      );
    if (item) {
      const layer = card(
        label(
          '图层名',
          field(item.label || item.id, (v) => {
            update((s, l) => (l.label = v));
            redraw();
          })
        ),
        tools(
          check('可见', item.visible !== false, (v) => {
            update((s, l) => (l.visible = v));
            redraw();
          }),
          btn('上移', () => move(1)),
          btn('下移', () => move(-1)),
          btn('复制', () => add({ ...structuredClone(item), label: (item.label || '图层') + ' 副本' })),
          btn('移除', () => {
            update((s) => (s.layers = s.layers.filter((l) => l.id !== selected)));
            selected = layers().at(-1)?.id;
            refresh();
          })
        ),
        label(
          '混合',
          dropdown(
            [
              ['normal', '正常'],
              ['dye', '保留明暗染色'],
              ['multiply', '正片叠底'],
              ['screen', '滤色'],
            ],
            item.mode ?? 'normal',
            (v) => update((s, l) => (l.mode = v))
          )
        ),
        range(
          '不透明度',
          0,
          100,
          1,
          Math.round(100 * (item.opacity ?? 1)),
          (v, t) => {
            update((s, l) => (l.opacity = v / 100), t);
            if (!t) redraw();
          },
          '%'
        ),
        check('只替换相近底色', !!item.sample, (v) => {
          update((s, l) => {
            if (v) l.sample = ink;
            else delete l.sample;
          });
          redraw();
        })
      );
      if (item.sample)
        layer.append(
          label(
            '参考色',
            field(item.sample, (v) => update((s, l) => (l.sample = v)), 'color')
          ),
          range(
            '容差',
            1,
            100,
            1,
            (item.tolerance ?? 0.2) * 100,
            (v, t) => update((s, l) => (l.tolerance = v / 100), t),
            '%'
          )
        );
      if (item.fill) {
        layer.append(
          check('区域渐变', !!item.ramp, (v) => {
            update((s, l) => {
              if (v) l.ramp = { color: '#fff2e3', bias: 0.5 };
              else delete l.ramp;
            });
            redraw();
          })
        );
        if (item.ramp)
          layer.append(
            label(
              '终点色',
              field(item.ramp.color, (v) => update((s, l) => (l.ramp.color = v)), 'color')
            ),
            range(
              '过渡位置',
              1,
              99,
              1,
              Math.round(100 * (item.ramp.bias ?? 0.5)),
              (v, t) => update((s, l) => (l.ramp.bias = v / 100), t),
              '%'
            ),
            check('横向渐变', !!item.ramp.horizontal, (v) => update((s, l) => (l.ramp.horizontal = v)))
          );
      }
      if (item.image) {
        const transform = item.placement ?? {};
        const setPlacement = (k, v, t) =>
          update((s, l) => {
            (l.placement ??= {})[k] = v;
          }, t);
        for (const [key, caption, from, to, unit] of [
          ['scale', '图片缩放', 1, 400, '%'],
          ['x', '水平位置', -100, 100, '%'],
          ['y', '垂直位置', -100, 100, '%'],
          ['angle', '旋转', -180, 180, '°'],
        ]) {
          const scale = key === 'angle' ? 1 : 100;
          layer.append(
            range(
              caption,
              from,
              to,
              1,
              Math.round(scale * (transform[key] ?? (key === 'scale' ? 1 : 0))),
              (v, t) => setPlacement(key, v / scale, t),
              unit
            )
          );
        }
        layer.append(
          check('图片镜像', !!transform.mirror, (v) => setPlacement('mirror', v)),
          btn('还原图片位置', () => {
            update((s, l) => delete l.placement);
            redraw();
          })
        );
      }
      panel.append(layer);
    }
    panel.append(
      tools(
        btn('−', () => magnify(zoom / 2)),
        zoomReadout,
        btn('＋', () => magnify(zoom * 2)),
        btn('适应', () => magnify(1)),
        check('UV 线框', showUV, (v) => {
          showUV = v;
          paintGrid();
        })
      ),
      paper,
      note('Shift 拖动平移贴图，Ctrl 加滚轮缩放。'),
      tools(
        dropdown(catalog.resolution, s.resolution ?? 1024, (v) => update((s) => (s.resolution = Number(v)))),
        btn('导出 PNG', savePNG)
      ),
      title('表面'),
      range(
        '金属度',
        0,
        100,
        1,
        (s.metallic ?? row()?.metallic ?? 0) * 100,
        (v, t) => update((s) => (s.metallic = v / 100), t),
        '%'
      ),
      range(
        '粗糙度',
        0,
        100,
        1,
        (s.roughness ?? row()?.roughness ?? 0.75) * 100,
        (v, t) => update((s) => (s.roughness = v / 100), t),
        '%'
      ),
      check('从上至下渐变', !!gradient, (v) => {
        update((s) => {
          if (v) s.gradient = { start: 0.35, end: 1, color: ink, amount: 1 };
          else delete s.gradient;
        });
        redraw();
      })
    );
    if (gradient) {
      panel.append(
        label(
          '渐变色',
          field(gradient.color, (v) => update((s) => (s.gradient.color = v)), 'color')
        ),
        range(
          '起点',
          0,
          Math.round(100 * (gradient.end ?? 1)) - 1,
          1,
          (gradient.start ?? 0.5) * 100,
          (v, t) => {
            update((s) => (s.gradient.start = v / 100), t);
            if (!t) redraw();
          },
          '%'
        ),
        range(
          '终点',
          Math.round(100 * (gradient.start ?? 0.5)) + 1,
          100,
          1,
          (gradient.end ?? 1) * 100,
          (v, t) => {
            update((s) => (s.gradient.end = v / 100), t);
            if (!t) redraw();
          },
          '%'
        ),
        range(
          '渐变强度',
          0,
          100,
          1,
          (gradient.amount ?? 1) * 100,
          (v, t) => update((s) => (s.gradient.amount = v / 100), t),
          '%'
        )
      );
    }
    panel.append(
      btn('复原这个部件的材质', () => {
        update((s) => {
          for (const k in s) delete s[k];
        });
        pick(owner);
      })
    );
    paintUV();
    paper.scrollLeft = scroll[0];
    paper.scrollTop = scroll[1];
  }
  function refresh() {
    painting = null;
    cached = null;
    selected = current()?.id ?? layers().at(-1)?.id;
    region = current()?.region ?? '';
    if (current()?.fill && current().color) ink = current().color;
    redraw();
  }
  refresh();
  return {
    pick,
    refresh,
    render() {
      if (!row() && ctx.parts().length) pick(ctx.parts()[0].name);
      else paintUV();
    },
    dispose() {
      toolPointer(ctx, false);
      circle();
      cached = null;
    },
  };
}
