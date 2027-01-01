/** The structural editor edits the same named recipes and vertex IDs as model_edit. */
export function guardScope(method, vertices) {
  if (['front','side'].includes(method)) return {view:method, ...(vertices.length ? {vertices} : {})};
  if (method === 'shape' && vertices.length) return {vertices, max_mm:0};
  return {channels:[method]};
}

export function mount(ctx) {
  const { panel, overlay, structure, viewport } = ctx;
  let disposed = false, pending = false, previewing = false, unpreviewed = false, selected = new Map();
  let build, result, model, history, chosen, fabricMode;
  const stageNames = {flow:'发流',panel:'主发面',branch:'分叉',fine:'细发',finish:'材质'};
  const modes = {deform:'保形调整',face:'面部曲面',groom:'发型分组',cloth:'裁片与垂坠',
    attach:'装配',paint:'表面与光影',guard:'保护与取舍',steps:'建模步骤',history:'版本'};
  const node = (tag, text='', parent=panel) => {
    const el=document.createElement(tag);
    if(text)el.textContent=text;
    parent.append(el);
    return el;
  };
  panel.classList.add('studioPanel','structurePanel');
  const canvas=node('canvas','',overlay);
  canvas.style.cssText='position:absolute;width:100%;height:100%;pointer-events:none';
  function action(parent,text,run) {
    const b=node('button',text,parent);
    b.onclick=async () => {
      if(pending)return;
      try { await run(); } catch(err) { ctx.toast(err.message,true); }
    };
    return b;
  }
  function field(parent,title,tag='input') {
    const label=node('label','',parent);
    node('span',title,label);
    const input=node(tag,'',label);
    if(tag==='input')input.type='text';
    input.setAttribute('aria-label',title);
    return input;
  }
  function select(parent,title,items) {
    const el=field(parent,title,'select');
    for(const [id,text] of Object.entries(items))el.add(new Option(text,id));
    return el;
  }
  function number(title,initial,step=.1) {
    const el=field(body,title);
    el.type='number'; el.step=step; el.value=initial;
    return () => {
      if(!Number.isFinite(el.valueAsNumber)) throw Error('请填写'+title);
      return el.valueAsNumber;
    };
  }
  const tools=parent=>{const out=node('div','',parent);out.className='tools';return out;};
  const rows=ctx.parts();
  const names=Object.fromEntries(rows.map(p=>[p.name,p.name]));
  const mode=select(panel,'操作',modes);
  const part=select(panel,'部件',names);
  const picks=tools(panel);
  const counter=node('small','点选模型上的控制点',picks);
  action(picks,'清除',()=>{selected.clear();mark();reset(unpreviewed);});
  const body=node('div'); body.className='studioCard';
  const bar=tools(panel);
  const review=action(bar,'预览',()=>build && previewRequest(build()));
  async function previewRequest(request, label=modes[mode.value]+' · '+part.value) {
    const res=await run(request);
    if(!res)return;
    previewing=true;
    unpreviewed=false;
    if(mode.value!=='history' && res.results?.some(s=>s.kind!=='diagnose')) {
      ctx.stageStructure({steps:request.steps, label},res.packet);
      commit.disabled=false;
    }
    ctx.structureStatus();
    render();
    if(res.results){
      const last=res.results.at(-1).result;
      const msg=last.rebuilt ? '重建 '+last.rebuilt.length+' 件，保留 '+last.retained.length+' 件'
        : last.after?.matched_at_mark!=null ? '原位遮挡 '+last.before.matched_at_mark+' → '+last.after.matched_at_mark+' / '+last.after.total
        : last.panels && last.intersections ? '最大位移 '+Math.max(...Object.values(last.panels).map(x=>x.peak_mm)).toFixed(2)+' mm，最大边长变化 '+(100*Math.max(...Object.values(last.panels).map(x=>x.peak_strain))).toFixed(1)+'%'+(last.intersections.length?'，新增相交 '+last.intersections.reduce((n,x)=>n+x.added,0):'')
        : last.peak_mm!=null ? '最大位移 '+last.peak_mm.toFixed(3)+' mm'
        : last.seam_error_mm!=null ? '接缝误差 '+last.seam_error_mm.toFixed(3)+' mm'
        : '改动 '+Object.keys(res.changes).length+' 件';
      result.textContent=last.geometry_turn_deg ? JSON.stringify(last,null,2) : msg;
    }
  }
  action(bar,'还原预览',()=>configure());
  const commit=action(bar,'保存版本',async()=> {
    if(mode.value==='history') {
      if(!previewing)throw Error('请先查看所选版本');
      await run({action:'restore',rev:+chosen.value});
    } else if(ctx.stagedStructure()) {
      await run({...ctx.stagedStructure(),action:'apply'});
    }
  });
  commit.classList.add('active'); commit.disabled=true;
  result=node('output');
  result.setAttribute('aria-live','polite');
  function reset(edited=false){
    unpreviewed=edited;
    commit.disabled=true;
    result.textContent='';
    if(previewing)void ctx.clearStructure();
    previewing=false;
    ctx.structureStatus();
  }
  async function run(data){
    pending=true; panel.inert=true;
    result.textContent='计算中…';
    try {
      const response=await structure(data);
      if(disposed)return;
      result.textContent='';
      if(mode.value==='history')commit.disabled=false;
      return response;
    } catch(e) {
      result.textContent=e.message;throw e;
    } finally {pending=false;if(!disposed)panel.inert=false;}
  }
  function mark(){
    counter.textContent=selected.size ? '已选 '+selected.size+' 个控制点' : '点选模型上的控制点';
    render();
  }
  function render(){
    if(disposed)return;
    const width=overlay.clientWidth,height=overlay.clientHeight;
    if(!width||!height)return;
    const ratio=devicePixelRatio;
    const c=canvas.getContext('2d');
    if(canvas.width!==Math.round(width*ratio)||canvas.height!==Math.round(height*ratio)){
      canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);
    }
    c.setTransform(ratio,0,0,ratio,0,0);c.clearRect(0,0,width,height);
    if(!model)return;
    function draw(points,color,line=true) {
      const xy=points.map(x=>viewport.project(x));
      if(line){
        c.beginPath();c.strokeStyle=color;c.lineWidth=1.8;
        xy.forEach(([x,y],i)=>i?c.lineTo(x,y):c.moveTo(x,y));c.stroke();
      }
      for(const [x,y] of line?[xy[0],xy.at(-1)]:xy){
        c.beginPath();c.arc(x,y,4,0,Math.PI*2);c.fillStyle=color;c.fill();
        c.strokeStyle='white';c.lineWidth=1.4;c.stroke();
      }
    }
    if(mode.value==='groom'&&!previewing){
      const recipe=model.recipes[chosen?.value];
      for(const data of Object.values(recipe?.axes??{}))
        draw(data.path_mm,recipe.locked.includes(data.group)?'#778099':'#7c44ec');
    }
    if(selected.size&&!previewing)draw([...selected.values()],'#d93466',false);
  }
  const vertices=()=>[...selected.keys()];
  function configure(){
    if(!model)return;
    reset();body.replaceChildren();build=null;
    const op=mode.value, name=part.value;
    const hasPart=!['groom','cloth','steps','history'].includes(op);
    part.parentElement.hidden=!hasPart;
    picks.hidden=!['deform','paint','attach','guard'].includes(op);
    review.textContent=op==='history'?'查看版本':'预览';
    commit.textContent=op==='history'?'恢复此版':'保存版本';
    const preview=step=>({action:'preview',steps:Array.isArray(step)?step:[step]});
    if(op==='deform'){
      const x=number('左右 mm',0),y=number('深度 mm',0),z=number('高度 mm',0);
      const radius=number('半径 mm',20,1),smooth=number('光顺',0),detail=number('细节',1);
      const keep=select(body,'视图保护',{'':'自由',front:'正面',side:'侧面',top:'顶部'});
      build=()=>{
        if(!selected.size)throw Error('请先在模型上点选控制点');
        return preview({kind:'deform',part:name,handles:[{vertices:vertices(),delta_mm:[x(),y(),z()]}],
          radius_mm:radius(),smooth:smooth(),detail:detail(),...(keep.value?{preserve_view:keep.value}:{})});
      };
    } else if(op==='face'){
      const controls=Object.entries({forehead:'额头',brow:'眉弓',socket:'眼眶',zygoma:'颧骨',cheek:'脸颊',jaw:'下颌',chin:'下巴',nose:'鼻尖',lip:'唇部'})
        .map(([key,label])=>[key,number(label+' mm',0)]);
      build=()=>preview({kind:'face',part:name,features:Object.fromEntries(controls.map(([k,f])=>[k,f()]))});
    } else if(op==='groom'){
      const recipes=Object.keys(model.recipes).filter(k=>k.startsWith('groom.'));
      if(!recipes.length){
        part.parentElement.hidden=false;
        const start=select(body,'起点',{scalp:'按头部规划',roots:'沿所选发根'});
        const id=field(body,'名称');id.value='groom';
        const count=number('束数',18,1),length=number('长度 mm',100),width=number('宽度 mm',14);
        const widthRow=body.lastElementChild;
        const layers=number('层数',2,1),layerRow=body.lastElementChild;
        start.onchange=()=>{widthRow.hidden=start.value==='scalp';layerRow.hidden=start.value!=='scalp';};
        start.onchange();
        picks.hidden=false;
        build=()=>{
          if(start.value==='scalp')return preview({kind:'groom',id:id.value,stage:'panel',scalp:name,layout:{count:count(),length_mm:length(),layers:layers()}});
          if(selected.size<2)throw Error('请沿发根方向至少选两个点');
          return preview({kind:'groom',id:id.value,stage:'flow',groups:[{id:'main',count:count(),
            roots_mm:[...selected.values()],width_mm:width(),flow_mm:[[0,-length()*.15,-length()*.4],[0,-length()*.2,-length()]]}]});
        };
      } else {
        chosen=select(body,'发型',Object.fromEntries(recipes.map(k=>[k,k.slice(6)])));
        const controls=node('div','',body);controls.className='structureFields';
        function groups(){
          controls.replaceChildren();
          const recipe=model.recipes[chosen.value],src=recipe.source;
          const stage=select(controls,'阶段',stageNames);stage.value=recipe.stage;
          const group=select(controls,'发组',Object.fromEntries(src.groups.map(g=>[g.id,g.id])));
          const lock=select(controls,'保护',{free:'允许编辑',locked:'锁定此组'});
          const width=field(controls,'宽度 mm'), depth=field(controls,'厚度 mm'), twist=field(controls,'扭转 °'),fines=field(controls,'细发数量');
          for(const input of [width,depth,twist,fines]){input.type='number';input.step='any';}
          function fill(){
            const g=src.groups.find(g=>g.id===group.value);
            lock.value=recipe.locked.includes(g.id)?'locked':'free';
            width.value=g.width_mm??16;depth.value=g.thickness_mm??width.value*.18;
            twist.value=g.twist_deg??0;fines.value=g.fines??2;
            const initial=[width.value,depth.value,twist.value,fines.value];
            build=()=>{
              const id=g.id,patch={};
              [width,depth,twist,fines].forEach((input,i)=>{
                if(input.value!==initial[i])patch[['width_mm','thickness_mm','twist_deg','fines'][i]]=input.valueAsNumber;
              });
              return preview({kind:'groom',id:src.id,stage:stage.value,patches:{[id]:patch},
                [lock.value==='locked'?'lock':'unlock']:[id]});
            };
          }
          group.onchange=fill;fill();render();
        }
        chosen.onchange=groups;groups();
      }
    } else if(op==='cloth'){
      const recipes=Object.keys(model.recipes).filter(k=>k.startsWith('cloth.'));
      const type=select(body,'来源',{...(recipes.length?{recipe:'已存配方'}:{}),mesh:'现有网格',new:'新建裁片'});
      if(fabricMode && [...type.options].some(x=>x.value===fabricMode))type.value=fabricMode;
      type.onchange=()=>{fabricMode=type.value;configure();};
      if(type.value==='mesh'){
        part.parentElement.hidden=false;
        const other=select(body,'联动层',{'':'无',...Object.fromEntries(Object.entries(names).filter(([k])=>k!==name))});
        const hold=select(body,'视图保护',{'':'自由',front:'正面',side:'侧面'});
        const pin=number('上沿固定 %',10,1);
        const wind=number('向后加速度 mm/s²',0,100);
        const strain=number('边长变化上限 %',12,1);
        const steps=number('步数',12,1);
        build=()=>{
          const top=pin()/100;
          if(top<0||top>=1)throw Error('上沿固定比例应在 0% 到 100% 之间，不含 100%');
          const panels=[name,other.value].filter(Boolean).map(key=>{
            const p=rows.find(x=>x.name===key), [low,high]=p.bounds;
            const panel={part:key,pins:{min_mm:high[2]-(high[2]-low[2])*top},bend:.6};
            if(!model.recipes['pattern.'+key])panel.weld_mm=.0001;
            if(p.triangles>3200)panel.target_faces=3200;
            return panel;
          });
          const bounds=rows.find(x=>x.name===name).bounds;
          const scale=Math.max(1,(bounds[1][2]-bounds[0][2])*.05);
          return preview({kind:'drape',id:name,panels,steps:steps(),iterations:5,max_surface_strain:strain()/100,
            gravity_mm_s2:[0,wind(),-9810],...(hold.value?{preserve_view:hold.value}:{}),
            ...(other.value?{couple_mm:scale,prevent_new:[[name,other.value]]}:{})});
        };
      }else if(type.value==='new'){
        const id=field(body,'裁片名');id.value='panel';
        const width=number('宽 mm',80),height=number('长 mm',110),hem=number('下摆 mm',120);
        const top=number('挂点高度',rows[0].bounds[1][2]);
        build=()=>preview([{kind:'pattern',part:id.value,width_mm:width(),height_mm:height(),hem_mm:hem(),origin_mm:[0,0,top()]},
          {kind:'drape',id:id.value,panels:[{part:id.value,pins:'top'}]}]);
      }else{
        const choice=select(body,'裁片组',Object.fromEntries(recipes.map(k=>[k,k.slice(6)])));
        const steps=number('步数',20,1),bend=number('弯曲刚度',.24,.01),stretch=number('拉伸刚度',.96,.01);
        build=()=>{
          const r=model.recipes[choice.value];
          return preview({...r,steps:steps(),panels:r.panels.map(p=>({...p,bend:bend(),stretch:stretch()}))});
        };
      }
    } else if(op==='attach'){
      const parent=select(body,'依附于',Object.fromEntries(Object.entries(names).filter(([k])=>k!==name)));
      const method=select(body,'方式',{fixed:'固定',fit:'贴合',sew:'缝合',slide:'滑动',suspend:'悬挂',embed:'嵌入',spring:'弹性'});
      const gap=number('间距 mm',0);
      build=()=>preview({kind:'attach',part:name,id:name+'.'+parent.value,parent:parent.value,mode:method.value,
        ...(selected.size?{vertices:vertices()}:{}),...(gap()?{gap_mm:gap()}: {})});
    } else if(op==='paint'){
      const method=select(body,'操作',{diagnose:'诊断',shade:'修整法线和阴影'});
      const smooth=number('平滑次数',2,1),shadow=number('阴影',.05,.01);
      build=()=>{
        const region=selected.size?{vertices:vertices()}:{};
        return preview(method.value==='diagnose'?{kind:'diagnose',part:name,...region,limit:3}:
          {kind:'shade',part:name,zones:[{...region,shadow:shadow(),smooth:smooth()}]});
      };
    } else if(op==='guard'){
      const id=field(body,'名称'); id.value=name+'.shape';
      const method=select(body,'保护',{shape:'形状',material:'材质',uv:'UV',rig:'绑定',expression:'表情',normal:'法线',whole:'整体',front:'正面投影',side:'侧面投影'});
      build=()=>preview({kind:'guard',part:name,id:id.value,
        ...guardScope(method.value,selected.size?vertices():[])});
      let generated=id.value;
      method.onchange=()=>{
        if (id.value===generated) id.value=generated=name+'.'+method.value;
      };
      const list=Object.entries(model).flatMap(([s,entries])=>Object.keys(entries).filter(k=>entries[k].part===name&&['guards','choices','links','traces'].includes(s)).map(k=>[s,k]));
      if(list.length){
        const item=select(body,'已保存',Object.fromEntries(list.map(([section,k],i)=>[i,k])));
        action(body,'预览解除所选规则',()=>{
          const [section,id]=list[item.value];
          return previewRequest(preview({kind:'release',section,id}),'解除规则 · '+id);
        });
      }
    } else if(op==='steps'){
      const area=node('textarea','',body);area.spellcheck=false;
      area.setAttribute('aria-label','建模步骤 JSON');
      area.value=JSON.stringify([{kind:'diagnose',part:name,limit:3}],null,2);
      build=()=>preview(JSON.parse(area.value));
    } else {
      chosen=select(body,'版本',Object.fromEntries(history.map(x=>['v'+x.rev,x.rev+' · '+x.label])));
      for(const option of chosen.options)option.value=option.value.slice(1);
      build=()=>({action:'view',rev:+chosen.value});
    }
    render();
  }
  body.oninput=e=>reset(mode.value!=='history' && (previewing || unpreviewed || e.target.tagName!=='SELECT'));
  mode.onchange=configure;
  part.onchange=()=>{selected.clear();mark();configure();};
  structure({action:'state'}).then(res=>{
    if(disposed||!res)return;
    model=res.state;history=res.history;previewing=false;configure();refresh();
  }).catch(e=>{result.textContent=e.message;});
  function refresh(){
    const staged=ctx.stagedStructure();
    unpreviewed=false;
    previewing=false;
    if(staged && model) {
      mode.value='steps';configure();
      body.querySelector('textarea').value=JSON.stringify(staged.steps,null,2);
    }
    previewing=!!staged;
    commit.disabled=!staged;
    result.textContent=staged?.label || '';
  }
  return {
    refresh,
    get unpreviewed(){return unpreviewed;},
    get viewingHistory(){return previewing && mode.value==='history';},
    render,
    pick(name,hit){
      if(!model||pending||previewing||!hit||!(name in names))return;
      if(name!==part.value&&mode.value!=='groom'){part.value=name;part.onchange();}
      if(selected.has(hit.vertex))selected.delete(hit.vertex);
      else selected.set(hit.vertex,hit.point);
      reset(unpreviewed);mark();
    },
    dispose(){disposed=true;if(previewing&&!ctx.stagedStructure())void ctx.clearStructure();}
  };
}
