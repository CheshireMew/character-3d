// Shared by the Designer and self-contained MCP previews. All curves come from the same solver.
const NS = 'http://www.w3.org/2000/svg';
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

// Both modal editors have a separate draft, independent of the mesh revision.
function protectDialog(dialog, dirty, pending, save) {
  const close = () => {
    if (pending()) return;
    if (!dirty() || window.confirm('中轴草稿尚未保存，放弃修改并关闭？')) dialog.close();
  };
  const leave = event => {
    if (!dirty() && !pending()) return;
    event.preventDefault();
    event.returnValue = '';
  };
  window.addEventListener('beforeunload', leave);
  dialog.querySelector('[data-close]').onclick = close;
  dialog.oncancel = event => { event.preventDefault(); close(); };
  dialog.onkeydown = event => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== 's') return;
    event.preventDefault();
    event.stopPropagation();
    if (!pending()) save();
  };
  dialog.onclose = () => {
    window.removeEventListener('beforeunload',leave);
    dialog.remove();
  };
}

export function mountAxes(host, data, editor = null) {
  host.classList.add('hair-axes');
  host.innerHTML = `<div class="ax-bar"><strong>发束中轴</strong><div class="ax-views"></div>
    <button data-reset>适合窗口</button><button data-zoom>放大</button>
    <label><input type="checkbox" checked data-dots>节点</label>
    <label><input type="checkbox" data-under>遮挡段</label>
    <label data-reference>原稿 <input type="range" min="0" max="100" value="26" aria-label="原稿透明度"></label>
    <button data-close>关闭</button></div>
    <div class="ax-center"><div class="ax-stage"></div><div class="ax-side">
    <div class="ax-groups"></div><label class="ax-row"><input data-solo type="checkbox">只看选中主束</label>
    <div class="ax-list"></div><div class="ax-edit"></div></div></div>
    <div class="ax-foot"><span>实心点为发根　空心点为分叉</span><span data-message></span></div>`;
  const find = q => host.querySelector(q), stage = find('.ax-stage'), list = find('.ax-list');
  function button(p, name, fn) {
    const b = document.createElement('button');
    b.type = 'button'; b.textContent = name; b.onclick = fn; p.append(b);
    return b;
  }
  let view = Object.keys(data.plots)[0], id = '', svg, startBox, drag, dirty = false, pending = false;
  const hidden = new Set(), solo = find('[data-solo]'), msg = find('[data-message]');
  const selected = () => data.curves.find(c => c.id === id);
  const raw = () => data.draft?.axes.find(r => r.id === (selected()?.source || id));
  const source = () => data.curves.find(c => c.id === raw()?.id);
  const edit = find('.ax-edit');
  const box = () => svg.viewBox.baseVal;
  function applyBox(v) { svg.setAttribute('viewBox', v.join(' ')); }
  function zoom(k, center) {
    const {x,y,width:w,height:h} = box();
    const [a,b] = center || [x+w/2,y+h/2];
    k = clamp(w*k, startBox[2]/20, startBox[2]*2)/w;
    applyBox([a+(x-a)*k, b+(y-b)*k, w*k, h*k]);
  }
  function refresh() {
    const choice = selected();
    for (const el of svg.querySelectorAll('[data-id]')) {
      const active = choice && el.dataset.root === choice.root;
      el.style.display = hidden.has(el.dataset.group) || (solo.checked && choice && !active) ? 'none' :
        (find('[data-under]').checked || active ? 'inline' : '');
      el.style.opacity = !choice || active ? '1' : '.16';
    }
    for (const el of list.children) el.setAttribute('aria-pressed', String(el.dataset.id === id));
    for (const el of find('.ax-groups').children)
      el.setAttribute('aria-pressed', String(!hidden.has(el.dataset.group)));
    svg.classList.toggle('ax-no-dots', !find('[data-dots]').checked);
    const ref = svg.querySelector('.reference');
    find('[data-reference]').hidden = !ref;
    if (ref) ref.setAttribute('opacity', find('[type=range]').value / 100);
    svg.querySelector('.ax-controls')?.remove();
    if (!editor || !choice || hidden.has(choice.group) || !raw()?.points) return;
    const handles = document.createElementNS(NS, 'g');
    handles.classList.add('ax-controls');
    if (['front','side','top'].includes(view)) {
      choice.controls.forEach(([x,y,z], i) => {
        if (!i && choice.parent) return;
        const dot = document.createElementNS(NS, 'circle');
        dot.setAttribute('cx', view === 'side' ? y : x);
        dot.setAttribute('cy', view === 'top' ? -y : -z);
        dot.setAttribute('r', 2.5*svg.dataset.scale);
        dot.setAttribute('stroke-width', .8*svg.dataset.scale);
        dot.dataset.point = i;
        handles.append(dot);
      });
    }
    svg.append(handles);
  }
  function choose(key) {
    id = key;
    if (selected()) hidden.delete(selected().group);
    if (!id) solo.checked = false;
    refresh();
    if (editor) controls();
    else msg.textContent = selected()?.label || '点选一束查看分叉，滚轮缩放，拖动平移';
  }
  function show(reset = true) {
    if (reset) {
      hidden.clear();
      if (view === 'front') hidden.add('back');
      if (view === 'back') {hidden.add('front');hidden.add('temple');}
      if (selected()) hidden.delete(selected().group);
    }
    const old = svg?.getAttribute('viewBox');
    stage.innerHTML = data.plots[view];
    svg = stage.querySelector('svg');
    startBox = svg.getAttribute('viewBox').split(' ').map(Number);
    if (!reset && old) svg.setAttribute('viewBox', old);
    for (const el of find('.ax-views').children) el.setAttribute('aria-pressed', String(el.dataset.view === view));
    refresh();
  }
  function tree() {
    list.replaceChildren();
    button(list, '全部发束', () => choose('')).dataset.id = '';
    const all = data.curves, byId = new Set(all.map(c => c.id));
    function add(c) {
      const b = button(list, c.label + (c.id.endsWith('~') ? ' · 镜像' : ''), () => choose(c.id));
      b.dataset.id = c.id;
      b.style.paddingLeft = 12 + 13*c.level + 'px';
      b.style.borderLeftColor = data.colors[c.group];
      b.title = c.id;
      for (const kid of all) if (kid.parent === c.id) add(kid);
    }
    for (const c of all) if (!byId.has(c.parent)) add(c);
    find('.ax-groups').replaceChildren();
    for (const [k,label] of Object.entries(data.groups)) {
      if (!all.some(c => c.group === k)) continue;
      const b = button(find('.ax-groups'), label, () => {
        if (hidden.has(k)) hidden.delete(k);
        else { hidden.add(k); if (selected()?.group === k) choose(''); }
        refresh();
      });
      b.style.setProperty('--hue', data.colors[k]); b.dataset.group = k;
    }
  }
  for (const key of Object.keys(data.plots)) {
    const b = button(find('.ax-views'), data.views[key], () => { view = key; show(); });
    b.dataset.view = key;
  }
  find('[data-close]').hidden = !editor;
  if (editor) protectDialog(host,()=>dirty,()=>pending,()=>find('.ax-save')?.click());
  find('[data-reset]').onclick = () => applyBox(startBox);
  find('[data-zoom]').onclick = () => zoom(.68);
  find('[data-dots]').onchange = find('[data-under]').onchange = solo.onchange = find('[type=range]').oninput = refresh;
  const local = e => new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  stage.onwheel = e => {
    e.preventDefault(); const p = local(e);
    zoom(Math.exp(clamp(e.deltaY,-200,200)*.002), [p.x,p.y]);
  };
  stage.onpointerdown = e => {
    if (pending || e.button !== 0) return;
    const p = local(e);
    drag = {x:p.x, y:p.y, el:e.target, id:e.target.closest('[data-id]')?.dataset.id,
      index:e.target.dataset.point, moved:false};
    stage.setPointerCapture(e.pointerId);
  };
  stage.onpointermove = e => {
    if (!drag) return;
    const p = local(e), dx = p.x-drag.x, dy = p.y-drag.y;
    if (!drag.moved && Math.hypot(dx,dy)<.4*svg.dataset.scale) return;
    drag.moved = true;
    if (drag.index != null) drag.el.setAttribute('transform', 'translate('+dx+' '+dy+')');
    else {box().x -= dx; box().y -= dy;}
  };
  stage.onpointercancel = () => { drag = null; refresh(); };
  stage.onpointerup = e => {
    const d = drag; drag = null;
    if (!d) return;
    if (!d.moved) { if (d.index == null) choose(d.id || ''); return; }
    if (d.index == null) return;
    const p = local(e), r = raw(), points = structuredClone(r.points);
    const control = points[Number(d.index) - (r.parent ? 1 : 0)];
    control[view === 'side' ? 1 : 0] += (p.x-d.x)*(view !== 'side' && selected().source ? -1 : 1);
    control[view === 'top' ? 1 : 2] -= p.y-d.y;
    change({id:r.id, points});
  };
  async function transact(fn) {
    if (pending) return;
    pending = true; find('[data-close]').disabled = true;
    try { await fn(); }
    catch(e) { msg.textContent = e.message; refresh(); }
    finally { pending = false; find('[data-close]').disabled = false; }
  }
  function change(row) {
    return transact(async () => {
      const axes = structuredClone(data.draft.axes);
      const prev = axes.find(r => r.id === row.id);
      if (prev) {
        if ('at' in row) delete prev.node;
        Object.assign(prev, row);
      } else axes.push(row);
      const result = await editor.preview({axes, replace:true, layout:data.draft.layout});
      dirty = true;
      data.draft.axes = axes;
      Object.assign(data, result);
      if (!prev || !data.curves.some(c => c.id === id)) id = row.id;
      tree(); show(false); choose(id);
    });
  }
  function controls() {
    edit.replaceChildren();
    const r = raw(), axis = source();
    const fresh = () => {
      let n = 1;
      while (data.draft.axes.some(c => c.id === 'axis'+n)) n++;
      return 'axis'+n;
    };
    msg.textContent = dirty ? '草稿未保存' : '中轴草稿 v'+data.axes_rev;
    if (data.draft.bob) {
      msg.textContent = '联动短发草稿 v'+data.axes_rev+' · 在「生成短发」中调整';
      return;
    }
    const main = data.draft.axes.find(a => a.flow && a.id === (selected()?.source || selected()?.root));
    if (main) {
      const flow = main.flow;
      const fork = flow.forks?.findIndex((f,i) => {
        const key = f.id || main.id+'.'+(i+1);
        return selected().source ? (f.id ? key+'.mirror' : main.id+'.mirror.'+(i+1)) === id : key === id;
      }) ?? -1;
      const loop = {radius:'半径',turn:'转角',pitch:'起角',yaw:'朝向',rise:'抬升'};
      const shape = {sweep:'展开',curl:'回弯',width:'宽度',thickness:'厚度',depth:'层深'};
      const names = fork >= 0 ? {at:'切口',share:'分宽',splay:'张开',stagger:'缩短',lift:'抬起'} :
        flow.loop ? {...loop,width:'宽度',thickness:'厚度'} :
        'around' in flow ? {...shape,around:'方位',start:'起角',end:'末端高度',puff:'蓬度',puffAt:'蓬起位置',tuck:'内收',roll:'收卷'} :
        {...shape,drop:'下垂'};
      if (fork < 0 && 'around' in flow && data.draft.layout?.mantle?.part) names.anchor='分缝起角';
      if (!flow.loop) Object.assign(names,{upturn:'梢端抬升',turnAt:'起卷位置'});
      for (const [key,title] of Object.entries(names)) {
        const target = f => fork >= 0 ? f.forks[fork] : f.loop && key in loop ? f.loop : f;
        const label = document.createElement('label'), input = document.createElement('input');
        input.type = 'number'; input.step = ['at','share','roll','puffAt','turnAt'].includes(key) ? '.01' : '.5';
        input.style.width = '5em'; input.value = target(flow)[key] ?? '';
        input.placeholder = '自动';
        input.onchange = () => {
          const copy = structuredClone(flow), row = target(copy);
          if (input.value === '') delete row[key]; else row[key] = Number(input.value);
          change({id:main.id, flow:copy});
        };
        label.append(title, input); edit.append(label);
      }
      if (!flow.loop) {
        const cuts = (flow.forks || []).map((f,i) => ({side:f.side ?? 1,i}));
        const order = [...cuts.filter(f=>f.side<0).map(f=>f.i),-1,...cuts.filter(f=>f.side>0).reverse().map(f=>f.i)];
        const lane = order.indexOf(fork);
        function handles(key, title, values) {
          const label=document.createElement('label');
          label.textContent=title;
          ['上段','中段','末端'].forEach((segment,i)=>{
            const input=document.createElement('input');
            input.type='number'; input.step='.5'; input.style.width='4.2em';
            input.title=segment+' (mm)'; input.value=values?.[i] ?? 0;
            input.onchange=()=>{
              const copy=structuredClone(flow);
              if (key==='bend') {
                copy.bend ??= [0,0,0]; copy.bend[i]=Number(input.value);
              } else {
                copy.lanes ??= order.map(()=>[0,0,0]); copy.lanes[lane][i]=Number(input.value);
              }
              change({id:main.id,flow:copy});
            };
            label.append(input);
          });
          edit.append(label);
        }
        if (fork < 0) handles('bend','整体弯曲',flow.bend);
        if (cuts.length) handles('lanes','本轴弯曲',flow.lanes?.[lane]);
        const part = fork < 0 ? flow : flow.forks[fork];
        for (const [key,title,labels] of [['spine','中轴',['右','后','上']],['path','相对偏移',['右','后','上']],
          ['profile','截面',['进度','左宽','右宽','厚度','倾角','拱高']]]) {
          if (!part[key]) continue;
          const box=document.createElement('details'), summary=document.createElement('summary');
          summary.textContent=title;
          box.append(summary);
          part[key].forEach((values,i)=>{
            const row=document.createElement('div');
            values.forEach((value,j)=>{
              const label=document.createElement('label'), input=document.createElement('input');
              input.type='number'; input.step=key==='profile'?'.01':'.5'; input.style.width='4.5em';
              input.value=value; label.append(labels[j],input); row.append(label);
              input.onchange=()=>{
                if (!Number.isFinite(input.valueAsNumber)) { input.value=value; return; }
                const copy=structuredClone(flow);
                (fork<0?copy:copy.forks[fork])[key][i][j]=input.valueAsNumber;
                change({id:main.id,flow:copy});
              };
            });
            box.append(row);
          });
          edit.append(box);
        }
      }
    }
    if (r?.parent) {
      const label = document.createElement('label');
      label.textContent = '分叉位置 '+Math.round(axis.at*100)+'%';
      const slider = document.createElement('input');
      slider.type='range'; slider.min='1'; slider.max='99'; slider.value=Math.round(axis.at*100);
      slider.onchange = () => change({id:r.id, at:Number(slider.value)/100});
      label.append(slider); edit.append(label);
    }
    button(edit,'添加主轴',()=>change({id:fresh(),group:'front',points:[[0,-55,105],[12,-99,62],[6,-110,0]]}));
    if (r && !main) {
      button(edit,'添加分支',()=>change({id:fresh(),parent:r.id,at:.58,points:[[12,-2,-17],[22,-2,-26]]}));
      if (!r.parent) button(edit,r.mirror?'取消镜像':'整束镜像',()=>change({id:r.id,mirror:!r.mirror}));
    }
    const save = button(edit,'保存中轴',()=>transact(async()=>{
      const result = await editor.save({axes:data.draft.axes,replace:true,layout:data.draft.layout});
      data.axes_rev = result.axes_rev; dirty=false; controls();
    }));
    save.disabled = !dirty;
    save.className = 'ax-save';
  }
  tree(); show(); choose('');
  return () => dirty;
}

export async function openAxes(call) {
  const data = await call('get_hair_axes', {});
  const preview = patch => call('preview_hair_axes', {if_axes_rev:data.axes_rev, samples:true,
    views:['front','three','side','back','top'], ...patch});
  Object.assign(data, await preview({}));
  const dialog = document.createElement('dialog');
  document.body.append(dialog);
  mountAxes(dialog,data,{preview,save:patch=>call('edit_hair_axes',{if_axes_rev:data.axes_rev,...patch})});
  dialog.showModal();
}

export async function openBob(call) {
  const initial = await call('get_hair_axes', {});
  const dialog = document.createElement('dialog');
  dialog.className = 'hair-axes ax-bob';
  dialog.innerHTML = `<div class="ax-bar"><strong>生成短发</strong>
    <button data-random>随机一款</button><button data-close>关闭</button></div>
    <div class="ax-center"><div class="bob-photos"></div>
    <fieldset class="ax-side">
    <label>发型<select name="shape"><option value="layered">层次短发</option><option value="airy">轻盈外展</option><option value="sleek">收拢短发</option></select></label>
    <label>刘海<select name="fringe"><option value="cross">交叉</option><option value="sweep">斜扫</option><option value="curtain">中分</option></select></label>
    <label>方向<select name="direction"><option value="1">向左</option><option value="-1">向右</option></select></label>
    <button data-preview class="ax-save">生成预览</button></fieldset></div>
    <div class="ax-foot"><span role="status"></span><button data-save disabled>保存为中轴草稿</button></div>`;
  const find = selector => dialog.querySelector(selector);
  const controls = find('fieldset'), photos = find('.bob-photos');
  const message = find('[role=status]'), save = find('[data-save]');
  const knobs = {bias:'发根偏斜',length:'长度',volume:'蓬松度',relief:'截面变化',stagger:'分叉错落',sweepBack:'向后梳',roundHem:'下缘圆弧',flare:'下摆外展',air:'飘束弧度',curl:'内卷',weave:'后脑交叠',nape:'后颈收短',tuft:'呆毛'};
  let current = initial.bob, revision = initial.axes_rev, pending = false, dirty = false;
  for (const [name,title] of Object.entries(knobs)) {
    const label = document.createElement('label');
    label.innerHTML = title+'<input type="range" name="'+name+'" min="0" max="1" step="any"><output></output>';
    controls.insertBefore(label,find('[data-preview]'));
  }
  function display(spec) {
    for (const field of controls.elements) {
      if (!field.name) continue;
      field.value = spec[field.name] ?? ({weave:0, relief:.82, stagger:.8, sweepBack:.86, roundHem:1}[field.name] ?? '');
      if (field.type === 'range') field.nextElementSibling.value = Math.round(field.value*100);
    }
  }
  function read() {
    const spec = {...current};
    for (const field of controls.elements) {
      if (field.name) spec[field.name] = ['fringe','shape'].includes(field.name) ? field.value : Number(field.value);
    }
    return spec;
  }
  function busy(active) {
    pending = active;
    controls.disabled = find('[data-random]').disabled = active;
  }
  async function generate(bob, edited=true) {
    if (pending) return;
    busy(true); save.disabled = true;
    message.textContent = '正在生成三维发型并检查穿模…';
    photos.replaceChildren();
    try {
      const result = await call('preview_hair_panels',{bob,if_axes_rev:revision});
      if (!dialog.open) return;
      current = result.bob;
      dirty ||= edited;
      display(current);
      for (const [i,name] of ['正面','斜侧面','侧面','背面'].entries()) {
        const img = document.createElement('img'), cell = document.createElement('div');
        img.alt = name;
        img.src = 'data:image/png;base64,' + result.image.data;
        img.style.transform = 'translateX(-'+(25*i)+'%)';
        cell.append(img); photos.append(cell);
      }
      const changed = Object.entries(knobs).filter(([k])=>current[k] !== result.styling.requested[k]);
      const adjusted = changed.length ? '已自动调整'+changed.map(([,title])=>title).join('、')+' · ' : '';
      const scalp = result.guard?.scalp;
      const coverage = scalp?.status === 'leaks' ? '头皮有 '+scalp.exposedSites+' 处采样点可能外露 · ' : '';
      const exposed = result.guard?.nape?.supportFraction;
      const nape = exposed > 0 ? '后颈支撑面可见 '+(100*exposed).toFixed(1)+'% · ' : '';
      message.textContent = (current.seed == null ? '' : '编号 '+current.seed+' · ')+adjusted+coverage+nape+'预览未保存';
      save.disabled = false;
    } catch (err) { message.textContent = err.message; }
    finally { busy(false); }
  }
  controls.oninput = () => {
    dirty = true;
    display(read()); save.disabled = true;
    message.textContent = '参数已改动，请重新生成预览';
  };
  save.onclick = async () => {
    busy(true); save.disabled = true; find('[data-close]').disabled = true;
    try {
      const result = await call('edit_hair_axes',{bob:current,if_axes_rev:revision,label:'生成短发'});
      revision = result.axes_rev;
      dirty = false;
      message.textContent = '已保存为中轴草稿 v'+revision;
    } catch (err) { message.textContent = err.message; save.disabled = false; }
    finally { busy(false); find('[data-close]').disabled = false; }
  };
  protectDialog(dialog,()=>dirty,()=>find('[data-close]').disabled,()=>save.click());
  find('[data-random]').onclick = () => generate({seed:Math.floor(Math.random()*2147483648)});
  find('[data-preview]').onclick = () => generate(read());
  document.body.append(dialog);
  dialog.showModal();
  if (current) display(current);
  await generate(current || {},false);
}
