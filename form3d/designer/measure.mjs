// Measure the unclothed rest mesh. Blank entries are not constraints.
const descriptions = {
  height: '从脚底到头顶，不含发饰和鞋底',
  headRatio: '净身高除以头顶到下巴的高度',
  shoulderWidth: '左右肩关节之间的水平距离',
  armSpan: '平举双臂时两手指尖的水平距离',
  inseam: '脚底至两腿交界处的高度',
  kneeHeight: '脚底至膝关节中心的平均高度',
  forearm: '左右两侧肘关节至手腕的平均距离',
  handLength: '手腕至指尖的平均水平距离',
  footLength: '脚踝以下从脚跟到脚尖的长度',
};

function element(type, text = '') {
  const node = document.createElement(type);
  node.textContent = text;
  return node;
}

export function mountMeasure({ panel, measure, fit, toast }) {
  const fold = element('details'), summary = element('summary', '量体与尺寸拟合');
  const mark = element('span', '＋');
  summary.append(mark);
  const form = element('form'), grid = element('div'), actions = element('div');
  form.className = 'studioPanel';
  form.style.padding = '0 0 10px';
  Object.assign(grid.style, { display: 'grid', alignItems: 'center', columnGap: '6px',
    rowGap: '5px', fontSize: '12px', fontVariantNumeric: 'tabular-nums',
    gridTemplateColumns: 'minmax(68px, 1fr) 52px minmax(58px, .94fr) 47px' });
  actions.className = 'tools';
  const refresh = element('button', '重新量体'), clear = element('button', '清空目标');
  const submit = element('button', '按尺寸拟合');
  refresh.type = clear.type = 'button';
  submit.type = 'submit'; submit.className = 'active';
  actions.append(refresh, clear, submit);
  const status = element('output');
  status.setAttribute('aria-live', 'polite');
  Object.assign(status.style, { color: 'var(--dim)', fontSize: '12px' });
  const scaling = element('label'), allowScale = element('input');
  allowScale.type = 'checkbox';
  scaling.title = '指定身高时优先等比调整整个角色，保留头身比';
  scaling.append(allowScale, '允许整体缩放');
  form.append(grid, scaling, actions, status);
  fold.append(summary, form);
  panel.replaceChildren(fold);
  let running = false;
  const entries = new Map();

  function sync() {
    let count = 0;
    for (const { field, actual } of entries.values()) {
      if (field.value !== '') count++;
      field.disabled = actual.disabled = running;
    }
    refresh.disabled = allowScale.disabled = running;
    submit.disabled = clear.disabled = running || !count;
    submit.textContent = count ? '拟合 ' + count + ' 项' : '按尺寸拟合';
    form.setAttribute('aria-busy', String(running));
  }

  function render(rows, residual = {}) {
    const previous = new Map([...entries].map(([key, item]) => [key, item.field.value]));
    grid.replaceChildren(); entries.clear();
    if (!rows.length) {
      status.textContent = '此模板缺少完整的量体标记';
      return;
    }
    for (const name of ['尺寸', '实测', '目标', '偏差']) {
      const header = element('span', name);
      header.style.textAlign = name === '尺寸' ? 'left' : 'center';
      header.style.color = 'var(--dim)';
      grid.append(header);
    }
    let outside = 0;
    for (const { id, label, unit, value } of rows) {
      const caption = element('label', label), field = element('input');
      field.id = 'measure-' + id; field.name = id;
      field.type = 'number'; field.min = '.01'; field.step = '.01'; field.max = '100000';
      field.setAttribute('aria-label', label + '目标（' + unit + '）');
      field.title = label + '（' + unit + '）'; field.placeholder = '—';
      field.value = previous.get(id) ?? '';
      Object.assign(field.style, { textAlign: 'center', padding: '0 2px', height: '29px',
                                  fontVariantNumeric: 'tabular-nums', appearance: 'textfield' });
      caption.htmlFor = field.id;
      caption.title = descriptions[id] || label;
      const actual = element('button', String(value));
      actual.type = 'button'; actual.title = '按当前' + label + '拟合';
      Object.assign(actual.style, { padding: '0', fontSize: '12px', height: '28px',
                                   color: 'var(--dark)', fontVariantNumeric: 'tabular-nums' });
      actual.onclick = () => { field.value = String(value); field.dispatchEvent(new Event('input')); };
      const delta = element('span', '—');
      delta.style.textAlign = 'center';
      const amount = residual[id];
      if (amount !== undefined) {
        delta.textContent = (amount > 0 ? '+' : '') + String(+amount.toFixed(2));
        const missed = Math.abs(amount) > (unit === 'cm' ? .1 : .01);
        delta.style.color = missed ? '#a45018' : 'var(--dark)';
        if (missed) outside++;
      }
      field.oninput = () => { delta.textContent = '—'; status.textContent = note; sync(); };
      entries.set(id, { field, actual, delta });
      grid.append(caption, actual, field, delta);
    }
    status.textContent = outside
      ? outside + ' 项仍有偏差，请检查锁定、范围或目标比例' : note;
  }

  const note = '长度按厘米填写。点实测值可保留该尺寸。';
  async function update(targets) {
    if (running) return;
    running = true; sync();
    status.textContent = targets ? '正在拟合尺寸…' : '正在量体…';
    try {
      if (!targets) render(await measure());
      else {
        const result = await fit(targets, allowScale.checked);
        render(result.after, result.residual);
        const count = Object.keys(result.values).length;
        toast(count ? '已调整 ' + count + ' 项体型参数' : '当前参数未变化');
      }
    } catch (error) {
      status.textContent = error.message;
      toast(error.message, true);
    } finally {
      running = false; sync();
    }
  }
  fold.ontoggle = () => {
    mark.textContent = fold.open ? '−' : '＋';
    if (fold.open) update();
  };
  refresh.onclick = () => update();
  clear.onclick = () => {
    for (const { field, delta } of entries.values()) { field.value = ''; delta.textContent = '—'; }
    status.textContent = note;
    sync();
  };
  form.onsubmit = e => {
    e.preventDefault();
    const targets = {};
    for (const [key, { field }] of entries) {
      if (field.value !== '') targets[key] = field.valueAsNumber;
    }
    if (Object.keys(targets).length) update(targets);
  };
  sync();
}
