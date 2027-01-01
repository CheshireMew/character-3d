import {dressActor} from './dressing.mjs';

const $=id=>document.getElementById(id);
const copy=structuredClone;
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const filled=x=>!!x&&Object.keys(x).length>0;
const node=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=text;return e};
function button(text,fn){
  const b=node('button',text);b.onclick=fn;return b
}
async function request(op,body){
  const resp=await fetch('/api/dressing/'+op,body?{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)}:{cache:'no-store'});
  const result=await resp.json();
  if(!resp.ok)throw Error(result.error||'暂时无法读取设计器');
  return result
}

export function createCloset(stage,{draw,redrawControls,locked}){
  document.querySelector('[data-panel=closet]').hidden=false;
  let catalog,active={},saved={},draft={},previous,loading=false,saving=false,running=false;
  let pending,firstError='',viewBefore;
  const status=$('fitStatus'),items=$('fitItems');
  const title=()=>same(active,saved)?(filled(active)?'已保存':'夜希原装'):'正在试穿 · 尚未保存';
  function message(text,error=false){
    status.textContent=text;status.classList.toggle('error',error)
  }
  const busy=()=>!!(running||saving||pending);
  function sync(){
    const lock=locked();
    $('fitUndo').disabled=lock||!previous||busy();
    $('fitSave').disabled=lock||busy()||loading||!catalog;
    $('fitReset').disabled=lock||saving;
    $('fitReload').disabled=lock||loading||saving;
    $('fitList').disabled=lock||saving||!catalog?.looks.length;
    $('fitProjects').disabled=lock||saving||!catalog?.projects.length;
    $('fitImport').disabled=lock||saving||!catalog;
    $('save').disabled=lock||!!stage.motion||busy();
    const source=catalog?.projects[+$('fitProjects').value]?.recipe;
    for(const b of $('fitRead').children)b.disabled=lock||saving||!source||(b.dataset.key!=='all'&&!source[b.dataset.key]);
    for(const b of $('fitViews').children)b.classList.toggle('active',stage.options.view===b.dataset.view);
    for(const el of document.querySelectorAll('#fitOutfits button,#fitItems select,#fitItems input'))el.disabled=lock||saving
  }
  // Coalesce rapid changes while the pattern cutter is busy. Only put the
  // last selection on stage. The previous outfit survives invalid imports.
  function choose(recipe){
    if(locked()||saving)return;
    draft=copy(recipe);
    if(!filled(draft.wardrobe))delete draft.wardrobe;
    if(!filled(draft.strands))delete draft.strands;
    pending=draft;
    if(running)stage.actor.fitTicket++;
    show();
    run()
  }
  async function run(){
    if(running)return;
    running=true;sync();
    try{
      while(pending){
        const next=pending;pending=null;
        message('正在试穿…');
        try{
          if(!await dressActor(stage.actor,next))continue;
          if(!same(active,next))previous=active;
          active=next;
          firstError='';
          draw();message(title())
        }catch(e){
          if(!pending){draft=active;show();message(e.message,true)}
        }
      }
    }finally{running=false;sync()}
  }
  async function restore(recipe){
    saved=recipe;
    if(!filled(recipe))return;
    try{await dressActor(stage.actor,recipe);active=draft=recipe}
    catch(e){firstError='已回到原装。'+e.message;message(firstError,true)}
  }
  function source(){
    const selected=$('fitProjects').value;
    const list=$('fitProjects');list.replaceChildren();
    catalog.projects.forEach((r,i)=>list.add(new Option(r.name+' · 第 '+r.rev+' 版',String(i))));
    if(!list.length)list.add(new Option('暂无已保存工程',''));
    else if(catalog.projects[selected])list.value=selected;
    $('fitRead').replaceChildren();
    $('fitRead').hidden=!list.length||!catalog.projects.length;
    for(const [text,key] of [['用发型','strands'],['用服饰','wardrobe'],['整套试穿','all']]){
      const b=button(text,()=>{
        const recipe=catalog.projects[+list.value]?.recipe;
        if(!recipe)return;
        if(key==='all')choose(recipe);
        else choose({...draft,[key]:recipe[key]})
      });
      b.dataset.key=key;
      $('fitRead').append(b)
    }
    list.onchange=sync
  }
  function library(){
    const list=$('fitList');
    list.replaceChildren(new Option(catalog.looks.length?'我的搭配':'暂无已存搭配',''));
    catalog.looks.forEach(({name},i)=>list.add(new Option(name,String(i))));
    list.onchange=()=>{
      if(!list.value)return;
      const {recipe}=catalog.looks[+list.value];
      list.value='';choose(recipe)
    }
  }
  async function reload(){
    if(loading)return;
    loading=true;message('正在读取设计器…');sync();
    try{
      catalog=await request('catalog');
      saved=catalog.current;
      source();library();show();
      if(!running)message(firstError||title(),!!firstError)
    }catch(e){message(e.message,true)}
    finally{loading=false;sync()}
  }
  function field(label,control){
    const wrap=node('label');
    wrap.append(node('span',label),control);return wrap
  }
  function menu(options,value,change){
    const s=node('select');
    for(const row of options)s.add(new Option(row.label,row.id));
    s.value=value;s.onchange=()=>change(s.value);return s
  }
  function alter(id,value){
    const wardrobe={...draft.wardrobe};
    if(value)wardrobe[id]=value;else delete wardrobe[id];
    // Changing a base cut also replaces its attached custom layers.
    if(wardrobe.layers){
      wardrobe.layers=wardrobe.layers.filter(l=>l.slot!==id);
      if(!wardrobe.layers.length)delete wardrobe.layers
    }
    choose({...draft,wardrobe})
  }
  function item(slot){
    const {id,label,controls}=slot;
    const selected=draft.wardrobe?.[id];
    const row=node('div');row.className='wear-item';
    const options=controls[0].options.filter(v=>v.id!=='source'&&!(id==='shoes'&&v.id==='none'));
    let base='原装';
    if(id==='pin'&&draft.strands)base='随发型';
    if(id==='belt'&&(draft.wardrobe?.skirt||draft.wardrobe?.top))base='随衣装';
    if(['bow','brooch'].includes(id)&&draft.wardrobe?.top)base='随上装';
    if(['tail','cape'].includes(id))base='不添加';
    const choices=[{id:'source',label:base},...options.filter(v=>v.id!=='none'||!['tail','cape'].includes(id))];
    const selectedId=choices.some(v=>v.id===selected?.style)?selected.style:'source';
    const select=menu(choices,selectedId,style=>{
      const next=style==='source'?null:{style};
      if(id==='pin'&&style!=='source'&&style!=='none')Object.assign(next,{x:15,z:18,size:125});
      alter(id,next)
    });
    row.append(field(label,select));
    if(!['none','source'].includes(selectedId)){
      const details=node('details'),summary=node('summary','调整');
      details.append(summary);
      for(const c of controls.slice(1)){
        if(!['color','choice','range'].includes(c.type))continue;
        const value=selected[c.id]??c.default;
        function change(next){
          const wardrobe=copy(draft.wardrobe);wardrobe[id][c.id]=next;
          choose({...draft,wardrobe})
        }
        let input;
        if(c.type==='choice')input=menu(c.options,value,change);
        else{
          input=node('input');input.type=c.type==='color'?'color':'number';
          if(c.type==='range'){input.min=c.min;input.max=c.max;input.step=c.step}
          input.value=value;
          input.onchange=()=>{
            if(c.type==='color')change(input.value);
            else if(input.value!==''&&input.reportValidity())change(+input.value);
            else input.value=value
          }
        }
        details.append(field(c.label+(c.unit?' ('+c.unit+')':''),input))
      }
      details.dataset.id=id;
      row.append(details)
    }
    return row
  }
  function show(){
    if(!catalog)return;
    const open=[...items.querySelectorAll('details[open]')].map(d=>d.dataset.id);
    const sections=[...items.children].filter(d=>d.open).map(d=>d.dataset.section);
    const initial=!items.children.length;
    const scroll=items.parentElement.scrollTop;
    const presets=$('fitOutfits');presets.replaceChildren();
    for(const p of catalog.outfits){
      const b=button(p.label,()=>choose({...draft,wardrobe:p.config}));
      const chips=node('span');
      for(const hex of p.swatches){const dot=node('i');dot.style.backgroundColor=hex;chips.append(dot)}
      b.prepend(chips);b.setAttribute('aria-pressed',same(draft.wardrobe,p.config));
      presets.append(b)
    }
    items.replaceChildren();
    const blocks=[['发型与头饰','pin','ears'],['衣服','top','skirt','cape','belt'],['配饰与鞋袜','bow','brooch','tail','socks','shoes']];
    for(const [name,...ids] of blocks){
      const block=node('details');block.dataset.section=name;
      block.open=initial?name===blocks[0][0]:sections.includes(name);
      block.append(node('summary',name));
      if(name===blocks[0][0]){
        const hair=draft.strands,custom=hair&&!same(hair,{preset:hair.preset});
        const options=[{id:'original',label:'夜希原发型'},...catalog.hair];
        if(custom)options.push({id:'custom',label:'设计器发型'});
        block.append(field('发型',menu(options,custom?'custom':hair?.preset||'original',
          id=>choose({...draft,strands:id==='original'?undefined:{preset:id}}))))
      }
      for(const id of ids)block.append(item(catalog.slots.find(s=>s.id===id)));
      items.append(block)
    }
    for(const d of items.querySelectorAll('details[data-id]'))if(open.includes(d.dataset.id))d.open=true;
    items.parentElement.scrollTop=scroll;
    sync()
  }
  $('fitReload').onclick=reload;
  $('fitSave').onclick=async()=>{
    if(busy()||locked())return;
    const name=$('fitName').value.trim();
    if(name&&catalog.looks.some(l=>l.name===name)&&!confirm('更新已保存的「'+name+'」？'))return;
    saving=true;sync();message('正在保存…');
    try{
      const result=await request('save',{name,recipe:active});
      saved=result.current;catalog.looks=result.looks;library();
      $('fitName').value='';message('已保存 · 下次打开沿用此造型')
    }catch(e){message(e.message,true)}
    finally{saving=false;sync()}
  };
  $('fitUndo').onclick=()=>choose(previous);
  $('fitReset').onclick=()=>choose({});
  $('fitImport').onclick=()=>$('fitFile').click();
  $('fitFile').onchange=async e=>{
    const file=e.target.files[0];if(!file)return;
    e.target.value='';
    try{
      const {format,kind,config}=JSON.parse((await file.text()).replace(/^\uFEFF/,''));
      if(format==='form3d-strands/1'&&kind==='style')return choose({...draft,strands:config});
      if(format==='form3d-wardrobe/1'){
        if(kind==='outfit')return choose({...draft,wardrobe:config});
        if(kind==='piece'&&Object.keys(config).length===1)return alter(...Object.entries(config)[0]);
        if(kind==='layer'&&config.layers?.length===1){
          const wardrobe=copy(draft.wardrobe??{}),[layer]=config.layers;
          wardrobe.layers=[...(wardrobe.layers??[]).filter(l=>l.id!==layer.id),layer];
          return choose({...draft,wardrobe})
        }
      }
      throw Error('请选择设计器导出的完整发型、单件、衣层或套装 JSON')
    }catch(e){message(e instanceof SyntaxError?'文件不是有效的 JSON':e.message,true)}
  };
  for(const [id,label] of [['full','全身'],['waist','半身'],['close','头部']]){
    const b=button(label,()=>{stage.options.view=id;redrawControls();sync();draw()});
    b.dataset.view=id;$('fitViews').append(b)
  }
  return {sync,restore,get busy(){return busy()},tab(open){
    if(open){
      if(viewBefore===undefined){viewBefore=stage.options.view;stage.options.view='full';redrawControls();draw()}
      if(!catalog)reload();
      sync()
    }else if(viewBefore!==undefined){
      stage.options.view=viewBefore;viewBefore=undefined;redrawControls();draw()
    }
  }}
}
