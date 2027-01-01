import { copy, reflectLock, plus, delta, round, clamp, addSection } from './strand_geometry.mjs';
import { element, svg, button, row, select, check, number } from './strand_widgets.mjs';

export function createSections(ctx, model, fields, panelView) {
  const { catalog } = ctx;
  const { brush, add, members, choose, save, duplicateGroup, animate } = model;
  const { block, slider, titleField, color } = fields;
  function sheetPanel(tools,g,s) {
    const { settings, limits, tipLimits, defaults } = catalog.sheets;
    const fixed = ['fringe','back'].includes(s?.id);
    const tuft = g.region === 'crown';
    const create = button('加一束', () => add({ name:'发束 '+(model.serial+1), angle: g.region === 'front' ? 0 : 58,
      length:tuft ? 43 : 105, bend:tuft ? 25 : 8, visible:false }));
    create.disabled = tuft && members().length > 0;
    row(tools,select(members().map(v => [v.id,v.name]),model.selectedId,'选择发区',choose),create);
    if (s) {
      if (!fixed) row(tools,check('显示',s.visible, v => { s.visible=v; save(); }),
        button('移除这束',() => { model.recipe.strands=model.recipe.strands.filter(v => v!==s); save(); }));
      const shape = block('形状');
      titleField(shape,s,'发区名称');
      const params = [['length',tuft ? '高度' : '长度'],['thickness','厚度']];
      if (!fixed) params.push(['width','宽度'],['angle','方向'],['bend','弯向'],['curl','末端弯曲'],['twist','扭转']);
      if (!tuft && !fixed) params.push(['root','发根高低'],['order','前后层次'],['puff','向外蓬起'],['taper','收尖位置']);
      if (!tuft) params.push(['split','分叉起点'],['turn','末端回勾']);
      for (const [key,label] of params) slider(shape,s,key,label,limits[key],key==='thickness' ? .1 : 1);
      if (!tuft && !fixed) {
        const view = block('正面与纵深');
        row(view,check('锁定正面',s.frontLock,v => { s.frontLock=v; save(); }));
        for (const [k,label] of [['profile','发身前后'],['tipDepth','发梢前后'],['underlap','边缘延伸'],['arch','发根拱起']])
          slider(view,s,k,label,limits[k],.5,'mm');
        if (s.rails) {
          slider(view,s,'fitStrength','贴合墨线',limits.fitStrength,1,'%');
          row(view,button('解除描线',() => { s.rails=null; save(); }));
        }
      }
      if (!tuft) {
        const tips = block('发面与分叉');
        const more = button('增加发梢',() => { s.tips.push(copy(defaults.tips[0])); save(); });
        more.disabled = s.tips.length >= 24;
        row(tips,more);
        s.tips.forEach((tip,i) => {
          const drop = button('移除',() => { s.tips.splice(i,1); save(); });
          drop.disabled = s.tips.length < 2;
          row(tips,element('span','fill','发梢 '+(i+1)),drop);
          for (const [key,label] of [['share','宽度比例'],['length','相对长度'],['curl','横向弯曲']])
            slider(tips,tip,key,label,tipLimits[key],1,key==='length' ? '%' : '');
          row(tips,check('再次分叉',!!tip.fork,v => { tip.fork=v ? 50 : 0; save(); }));
          if (tip.fork) slider(tips,tip,'fork','分叉位置',[25,79],1,'%');
        });
      }
    }
    if (!model.recipe.groups.some(o => o.locked)) {
      const shape = block('整体轮廓');
      for (const [k,label] of [['part','分缝方向'],['start','刘海起点'],['height','头顶高度'],['volume','两侧蓬松'],
        ['depth','后脑蓬松'],['opening','额头开口'],['widest','最宽位置'],['tuck','下摆内收']])
        slider(shape,model.recipe.parametric,k,label,settings[k],1,['part','opening'].includes(k) ? '°' : 'mm');
    }
    palettePanel(g);
    dynamicsPanel(g);
  }

  function parametricPanel(tools,g,s) {
    if (model.recipe.parametric.version === 3) return sheetPanel(tools,g,s);
    const { limits, settings } = catalog.parametric;
    const tuft = g.region === 'crown';
    const volume = model.recipe.parametric.version === 2;
    if (!volume && !model.recipe.groups.some(o => o.locked)) {
      row(tools,button('转换为立体发束', () => {
        model.recipe.parametric.version = 2;
        for (const strand of model.recipe.strands)
          strand.thickness = Math.min(16,Math.max(strand.thickness,Math.round((strand.width*.22+1.2)*10)/10));
        save();
      },'保留现有长度、弯曲和分叉，重新分配发根和厚度'));
    }
    const create = button('加一束', () => {
      const last = members().at(-1);
      const angle = last ? Math.min(180,last.angle+12) : { front:0,side:55,back:104,crown:0 }[g.region];
      add({ name:'新发束 '+(model.serial+1), angle, length:last?.length ?? (tuft ? 40 : 120), bend:tuft ? 22 : 0 });
    });
    create.disabled = tuft && members().length > 0;
    row(tools, select(members().map(o => [o.id,o.name]), model.selectedId, '选择发束', id => choose(id)), create);
    if (s) {
      row(tools, check('显示', s.visible, value => { s.visible = value; save(); }),
        button('移除这束', () => { model.recipe.strands = model.recipe.strands.filter(v => v !== s); save(); }));
      const box = block('形状');
      slider(box, s, 'length', tuft ? '高度' : '长度', limits.length, 1, 'mm');
      slider(box, s, 'width', '宽度', limits.width, .5, 'mm');
      if (volume) {
        slider(box, s, 'thickness', '厚度', limits.thickness,.1,'mm');
        if (!tuft) {
          row(box,select(Object.entries(catalog.parametric.profiles),s.profile,'截面', v => {s.profile=v;save();}));
          slider(box, s, 'puff', '向外蓬起', limits.puff, .5, 'mm');
        }
        slider(box, s, 'twist', '扭转', limits.twist,1,'°');
      }
      slider(box, s, 'bend', '左右弯曲', limits.bend, 1, 'mm');
      slider(box, s, 'curl', tuft ? '回卷' : '内扣 / 外翘', limits.curl, 1, tuft ? '' : 'mm');
      if (!tuft) {
        row(box, check('分叉', !!s.split, enable => { s.split = enable ? 67 : 0; save(); }));
        if (s.split) for (const [key,label] of [['split','分叉起点'],['division','左右比例'],
          ['splay','张开程度'],['stagger','发梢长短差']])
          slider(box, s, key, label, key === 'split' ? [32,86] : limits[key], 1, '%');
      }
      const details = block('发束细节');
      titleField(details, s, '发束名称');
      slider(details, s, 'angle', '方向', limits.angle, 1, '°');
      if (!volume) slider(details, s, 'thickness', '厚度', [.7,5],.1,'mm');
      if (!tuft) {
        slider(details, s, 'taper', '开始收尖', limits.taper,1,'%');
        slider(details, s, 'order', '前后层次', limits.order);
      }
    }
    if (!model.recipe.groups.some(o => o.locked)) {
      const shape = block('整体轮廓');
      for (const [key,label] of [['part','分缝方向'],['start','刘海起点'],['volume','蓬松度']])
        slider(shape, model.recipe.parametric, key, label, settings[key], 1, key==='part' ? '°' : 'mm');
      slider(shape, model.recipe.parametric, 'turn', '发尾回勾', settings.turn, 1, '%');
    }
    palettePanel(g);
    dynamicsPanel(g);
  }

  function groupPanel(g) {
    const box = block('发组');
    titleField(box, g, '发组名称');
    row(box, select(Object.entries(catalog.regions), g.region, '发区', id => { g.region = id; save(); }),
      button('删除发组', () => {
        model.recipe.strands = model.recipe.strands.filter(l => l.group !== model.ownerId);
        model.recipe.groups = model.recipe.groups.filter(q => q !== g);
        save();
      }, '删除当前组和组内全部发束'));
    row(box, button('全组镜像', () => {
      for (const q of members()) if (q.points.some(p => Math.abs(p[0]) > .1)) q.mirror = true;
      save();
    }), button('取消镜像', () => { for (const q of members()) q.mirror = false; save(); }));
    row(box, button('复制为外层', () => duplicateGroup(g, false)),
      button('镜像为新组', () => duplicateGroup(g, true)));
    for (const [key, label, unit] of [['width', '发束宽度', '%'], ['length', '自由端长度', '%'],
      ['layer', '离头皮高度', 'mm'], ['curl', '内扣 / 外翘', '%'], ['twist', '沿束扭转', '°'],
      ['smooth', '发流平滑', '%']]) {
      slider(box, g, key, label, catalog.limits.group[key], 1, unit);
    }
    if (g.region === 'front' || g.region === 'side' || g.faceFit)
      slider(box, g, 'faceFit', '贴合前额', catalog.limits.group.faceFit, 1, '%');
    palettePanel(g);
  }
  function palettePanel(g) {
    const palette = block('颜色');
    color(palette, g, 'color', '发根');
    color(palette, g, 'tipColor', '发尾');
    slider(palette, g, 'dyeStart', '渐变起点', catalog.limits.group.dyeStart, 1, '%');
    color(palette, g, 'sheenColor', '高光');
    slider(palette, g, 'sheen', '高光亮度', catalog.limits.group.sheen, 1, '%');
    slider(palette, g, 'shineHeight', '高光高度', catalog.limits.group.shineHeight, 1, 'mm');
    row(palette, button('统一组内发色', () => {
      for (const q of members()) { delete q.color; delete q.tipColor; }
      save();
    }), button('应用到所有发组', () => {
      for (const q of model.recipe.groups) if (!q.locked) Object.assign(q, { color: g.color, tipColor: g.tipColor });
      save();
    }));
  }
  function strandPanel(g, s) {
    const box = block('形状');
    titleField(box, s, '发束名称');
    row(box, select(model.recipe.groups.filter(q => !q.locked).map(q => [q.id, q.name]), g.id,
      '发束所属组', id => { s.group = model.ownerId = id; save(); }),
    select(Object.entries(catalog.profiles), s.profile, '发束截面', id => { s.profile = id; save(); }));
    const flags = row(box,
      check('显示', s.visible, value => { s.visible = value; save(); }),
      check('镜像', s.mirror, value => { s.mirror = value; save(); }));
    if (s.mirror) flags.append(button('拆分镜像', () => {
      s.mirror = false;
      add({ ...reflectLock(s), name: s.name.slice(0, 58) + ' 镜像' });
    }));
    if (model.mode === 'edit') {
      row(box, select(s.points.map((_, i) => [String(i), i === 0 ? '发根' :
        i === s.points.length - 1 ? '发尾' : '控点 ' + i]), String(model.knot), '控制点', i => {
          model.knot = +i;
          panelView();
        }), check('移动发根', brush.rootFree, v => { brush.rootFree = v; panelView(); }));
      const xyz = row(box);
      for (const [index, label] of ['X', 'Y', 'Z'].entries()) {
        const field = number(label, s.points[model.knot][index], -1800, 1800, .5, value => {
          s.points[model.knot][index] = value;
          save();
        });
        field.disabled = model.knot === 0 && !brush.rootFree;
        xyz.append(element('span', 'axis', label), field);
      }
      const insert = button('插入点', () => {
        const i = Math.min(model.knot, s.points.length - 2);
        const mid = plus(s.points[i], delta(s.points[i + 1], s.points[i]), .5);
        s.points.splice(i + 1, 0, round(mid));
        model.knot = i + 1;
        save();
      });
      insert.disabled = s.points.length >= 64;
      const remove = button('移除点', () => { s.points.splice(model.knot, 1); save(); });
      remove.disabled = (!model.knot && !brush.rootFree) || s.points.length <= 2;
      row(box, insert, remove, button('平滑', () => {
        const pts = s.points;
        s.points = pts.map((p, i) => !i || i === pts.length - 1 ? p :
          round(plus(p, delta(plus(pts[i - 1], delta(pts[i + 1], pts[i - 1]), .5), p), .4)));
        save();
      }));
    }
    for (const [key, label, unit, step] of [['width', '宽度', 'mm', .1], ['thickness', '厚度', 'mm', .1],
      ['length', '自由端长度', '%'], ['layer', '层间距', 'mm', .5], ['roll', '截面倾角', '°'],
      ['twist', '扭转', '°'], ['taper', '收尖起点', '%'], ['rootWidth', '根部宽度', '%'],
      ['tipWidth', '末梢宽度', '%'], ['curl', '内扣 / 外翘', '%'], ['bend', '弯曲限制', '°']]) {
      slider(box, s, key, label, catalog.limits.strand[key], step || 1, unit);
    }
    const palette = block('颜色');
    color(palette, s, 'color', '发根', g.color);
    color(palette, s, 'tipColor', '发尾', g.tipColor);
    color(palette, s, 'highlightColor', '挑染');
    slider(palette, s, 'highlight', '挑染强度', [0, 100], 1, '%');
    row(palette, button('恢复发组颜色', () => { delete s.color; delete s.tipColor; s.highlight = 0; save(); }));
  }

  function inkPanel(g) {
    const box = block('光影与发丝');
    row(box, check('插画材质', g.illustrated, enabled => {
      g.illustrated = enabled;
      save();
    }), button('应用到全发型', () => {
      const keys = ['illustrated','relief','ink','grain','shade','shadeColor','broken',
        'shineWidth','shineHeight','sheen','sheenColor'];
      for (const other of model.recipe.groups.filter(q => !q.locked))
        for (const key of keys) other[key] = g[key];
      save();
    }));
    if (!g.illustrated && !members().some(q => q.split)) return;
    if (!g.illustrated) box.append(element('p','hint','共根分叉使用插画材质。'));
    color(box, g, 'shadeColor', '暗面');
    for (const [key, label] of [['relief','表面凹凸'],['ink','边缘墨线'],['grain','发丝纹理'],
      ['shade','阴影深度'],['shineWidth','高光宽度'],['broken','高光破碎度']])
      slider(box, g, key, label, catalog.limits.group[key], 1, key === 'shineWidth' ? 'mm' : '%');
  }

  function surfacePanel(s) {
    const box = block('发面与分叉');
    row(box, check('局部截面', !!s.sections, value => {
      s.sections = value ? [0,35,66,84,100].map(t => [t,100,100,100,0,32]) : null;
      brush.station = 1;
      save();
    }), check('共根分叉', !!s.split, value => { s.split = value ? 68 : 0; save(); }));
    if (s.spans) row(box, button('解除双边拟合', () => { s.spans = null; save(); }));
    if (s.sections) {
      const data = s.sections;
      brush.station = clamp(brush.station, 0, data.length - 1);
      const chart = svg('svg', {viewBox:'0 0 272 142',class:'strand-cross',role:'group','aria-label':'拖动左右边缘调整截面'});
      const draw = () => {
        chart.replaceChildren();
        const point = (v, side) => [136 + (side === 1 ? -1 : 1) * v[side] * .47, 10 + v[0] * 1.22];
        const pts = data.map(v => point(v,1)).concat([...data].reverse().map(v => point(v,2)));
        chart.append(svg('polygon',{points:pts.join(' '),fill:'#e4ddff',stroke:'#8265dc','stroke-width':1.5}),
          svg('line',{x1:136,x2:136,y1:5,y2:137,stroke:'#a497cb','stroke-dasharray':'4 3'}));
        for (const [i,v] of data.entries()) {
          const [x1,y] = point(v,1), [x2] = point(v,2);
          const color = i === brush.station ? '#623ada' : '#9384c2';
          chart.append(svg('line',{x1,x2,y1:y,y2:y,stroke:color,opacity:.65}));
          for (const side of [1,2]) {
            const [cx,cy] = point(v,side);
            chart.append(svg('circle',{cx,cy,r:i===brush.station ? 6 : 5,fill:color,stroke:'white','stroke-width':1.5,
              'data-row':i,'data-side':side,cursor:'ew-resize'}));
          }
        }
      };
      let drag;
      chart.onpointerdown = e => {
        if (!e.target.hasAttribute('data-side') || e.button !== 0) return;
        brush.station = +e.target.getAttribute('data-row');
        drag = {id:e.pointerId,side:+e.target.getAttribute('data-side'),old:data[brush.station].slice()};
        chart.setPointerCapture(e.pointerId);
        draw();
      };
      chart.onpointermove = e => {
        if (e.pointerId !== drag?.id) return;
        const point = new DOMPoint(e.clientX,e.clientY).matrixTransform(chart.getScreenCTM().inverse());
        data[brush.station][drag.side] = clamp(Math.round((point.x - 136) * (drag.side === 1 ? -1 : 1) / .47),2,260);
        drag.changed = true;
        draw();
        save(true,false);
      };
      chart.onpointerup = chart.onpointercancel = e => {
        if (e.pointerId !== drag?.id) return;
        if (e.type === 'pointercancel') data[brush.station] = drag.old;
        if (drag.changed) save(); else panelView();
        drag = null;
      };
      box.append(chart);
      draw();
      const add = button('插入', () => { brush.station = addSection(data,brush.station); save(); });
      const remove = button('移除', () => { data.splice(brush.station,1); brush.station--; save(); });
      add.disabled = data.length >= 32;
      remove.disabled = !brush.station || brush.station === data.length - 1;
      row(box, select(data.map((r,i) => [String(i), '截面 ' + r[0] + '%']), String(brush.station),'局部截面',i => {
        brush.station = +i; panelView();
      }),add,remove);
      for (const [j,name] of ['进度','左宽','右宽','厚度','倾角','拱高'].entries()) {
        if (j === 0 && remove.disabled) continue;
        const limits = j ? catalog.limits.section[j] : [data[brush.station-1][0]+.11,data[brush.station+1][0]-.11];
        if (limits[0] >= limits[1]) continue;
        slider(box,data[brush.station],j,name,limits,j ? 1 : .1,j===4 ? '°' : '%');
        const input = box.lastElementChild.querySelector('input[type=range]');
        input.addEventListener('input',draw);
        input.addEventListener('change',panelView);
      }
    }
    if (!s.split) return;
    for (const [key,label] of [['split','分开位置'],['division','左右比例'],['splay','张开幅度'],
      ['stagger','发尾长短差'],['lift','前后错开']])
      slider(box, s, key, label, key === 'split' ? [25,88] : catalog.limits.strand[key], key === 'lift' ? .1 : 1,
        key === 'lift' ? 'mm' : '%');
  }

  function dynamicsPanel(g) {
    const box = block('发骨动态');
    row(box, check('发组随动', g.dynamic, value => { g.dynamic = value; save(); }));
    if (!g.dynamic) return;
    row(box, check('同侧发束共用骨链', g.sharedMotion, value => { g.sharedMotion = value; save(); }));
    for (const [key, label, step] of [['bones', '骨骼段数', 1], ['stiffness', '回弹刚度', .1],
      ['drag', '阻尼', .01], ['gravity', '重力', .005]]) {
      slider(box, g, key, label, catalog.limits.group[key], step);
    }
    if (ctx.previewPose) {
      const play = button('轻摆预览', () => animate(g, play));
      play.disabled = !g.visible || !members().some(q => q.visible);
      row(box, play);
    }
  }

  return { parametricPanel, surfacePanel, strandPanel, groupPanel, inkPanel, dynamicsPanel };
}
