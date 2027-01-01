import {fitLayers} from './roles/nyxie/styles.mjs';

const sliders=[
  ['line','轮廓粗细',0,4,.05],['seams','结构线'],['hairLines','发丝线'],
  ['featureLines','五官描线'],['glint','发束高光'],['finish','材质反光'],['shade','明暗分色'],
  ['exposure','曝光',-3,3,.05],['angle','水平角度',-180,180,1],['elevation','俯仰角度',-89,89,1]
];
const editable=[...sliders.map(([k])=>k),'ink','paper','shadow'];
const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function difference(base,settings,still){
  return Object.fromEntries((still?editable:Object.keys(settings)).filter(k=>!eq(base[k],settings[k]))
    .map(k=>[k,settings[k]]))
}
async function request(action,fields={}){
  const response=await fetch('/api/styles',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({action,...fields})});
  if(!response.ok)throw Error((await response.json()).error||'风格库不可用');
  return action==='preview'?response.blob():response.json()
}
function element(tag,text){
  const node=document.createElement(tag);
  if(text!=null)node.textContent=text;
  return node
}
function label(row){return row.name+(row.builtin?'':' · v'+row.revision)}

export function stylePanel(player){
  const open=document.querySelector('#styleLibrary');
  let initial=new URLSearchParams(location.search).get('styles');
  const d=element('dialog');
  d.id='lookLibrary';d.setAttribute('aria-labelledby','lookTitle');
  d.innerHTML=`
    <div class="lk-top">
      <strong id="lookTitle">风格库</strong>
      <div class="lk-switch"><button data-mode="realtime">实时播放</button><button data-mode="illustration">插画静帧</button></div>
      <button data-action="close" aria-label="关闭">×</button>
    </div>
    <div class="lk-layout">
      <div class="lk-stage">
        <div class="lk-pair">
          <figure hidden><canvas></canvas><figcaption></figcaption></figure>
          <figure><canvas hidden></canvas><span>选择风格后，点击「渲染静帧」查看模型效果</span><figcaption></figcaption></figure>
        </div>
        <div class="lk-tools">
          <button data-action="preview">渲染静帧</button>
          <button data-action="pin">固定为对照</button>
          <button data-action="drop">取消对照</button>
          <a download="风格预览.png" hidden>保存图片</a>
        </div>
      </div>
      <fieldset>
        <div class="lk-scroll">
          <div class="lk-selection">
            <select aria-label="选择风格"></select>
            <select aria-label="风格版本" hidden></select>
          </div>
          <div class="lk-origin"></div>
          <div class="lk-values"></div>
          <div class="lk-save">
            <input type="text" placeholder="新预设名称" aria-label="新预设名称" maxlength="64">
            <button data-action="save">另存预设</button>
          </div>
          <button data-action="revise" hidden>保存为新版本</button>
        </div>
        <div class="lk-actions">
          <div class="lk-default"></div>
          <div><button data-action="reset">恢复默认</button>
            <button data-action="use">本次使用</button>
            <button class="lk-main" data-action="apply">设为默认</button>
          </div>
        </div>
      </fieldset>
    </div>
    <div class="lk-note" role="status" aria-live="polite"></div>`;
  document.body.append(d);
  const $=s=>d.querySelector(s),act=k=>$('[data-action="'+k+'"]');
  const [select,revision]=d.querySelectorAll('select'),[left,right]=d.querySelectorAll('figure');
  const name=$('.lk-save input'),fields=$('fieldset'),note=$('.lk-note');
  const modes=[...d.querySelectorAll('[data-mode]')];
  let data,channel,row,params,busy=false,ready=false,blobURL,history=[],epoch=0;
  const cache=new Map();
  const still=()=>channel==='illustration',current=()=>data.defaults[channel];
  const patch=()=>difference(row.settings,params,still());
  const desc=()=>label(row)+(Object.keys(patch()).length?' · 已调整':'');
  function state(){
    fields.disabled=busy||!row;
    for(const b of modes)b.disabled=busy;
    act('pin').disabled=busy||!ready;
    act('preview').disabled=busy||!row;
    act('drop').hidden=left.hidden;
    act('preview').hidden=!still();
    act('use').hidden=still();
    act('reset').disabled=!data||!current()?.custom;
    act('revise').hidden=!row||row.builtin;
    act('revise').disabled=!!row&&row.revision!==data.presets.find(x=>x.id===row.id)?.revision;
    act('apply').textContent=still()?'设为静帧默认':'设为默认';
    for(const b of modes)b.setAttribute('aria-pressed',String(b.dataset.mode===channel))
  }
  function tell(text,problem=false){note.textContent=text;note.classList.toggle('lk-error',problem)}
  async function perform(f,notice=''){
    if(busy)return;
    busy=true;state();tell(notice);
    try{await f()}catch(e){tell(e.message,true)}
    finally{busy=false;state()}
  }
  function clearImage(){
    ready=false;right.querySelector('canvas').hidden=true;
    right.querySelector('span').hidden=false;
    right.querySelector('figcaption').textContent='';
    $('a').hidden=true;
    if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null}
  }
  function paint(picture){
    const canvas=right.querySelector('canvas'),size=picture??player.size();
    canvas.width=size.width;canvas.height=size.height;
    const ctx=canvas.getContext('2d');
    if(picture)ctx.drawImage(picture,0,0);
    else player.capture(row.base,params,ctx);
    canvas.hidden=false;right.querySelector('span').hidden=true;
    right.querySelector('figcaption').textContent=desc();ready=true
  }
  function update(){
    clearImage();
    if(!still()){
      try{paint()}catch(e){tell(e.message,true)}
    }
    state()
  }
  function controls(){
    const box=$('.lk-values');box.replaceChildren();
    const change=(k,v)=>{params[k]=v;tell('');update()};
    function check(text,value,apply,locked=false){
      const line=element('label',text),input=element('input');
      input.type='checkbox';input.checked=value;input.disabled=locked;
      input.onchange=()=>apply(input.checked);line.append(input);box.append(line)
    }
    if(still()){
      for(const [k,title,min=0,max=1,step=.01] of sliders){
        const line=element('label',title),input=element('input'),value=element('output',params[k]);
        Object.assign(input,{type:'range',min:Math.min(min,params[k]),max:Math.max(max,params[k]),step,value:params[k]});
        input.oninput=()=>{value.value=input.value;change(k,+input.value)};
        line.append(input,value);box.append(line)
      }
      for(const [k,title] of [['ink','线稿颜色'],['paper','背景颜色'],['shadow','投影颜色']]){
        if(!params[k])continue;
        const line=element('label',title),color=element('input');
        color.type='color';color.value='#'+params[k];
        color.oninput=()=>change(k,color.value.slice(1).toUpperCase());line.append(color);box.append(line)
      }
    }else if(row.engine==='native'){
      check('模型描边',params.outlines,v=>change('outlines',v))
    }else{
      check('人物白边',params.whiteBorder,v=>change('whiteBorder',v),row.base==='anime-white');
      if(row.base==='anime-cel-fit')for(const [k,title] of Object.entries(fitLayers)){
        check(title,!params.withoutFit.includes(k),on=>change('withoutFit',on?
          params.withoutFit.filter(x=>x!==k):[...params.withoutFit,k]))
      }
    }
  }
  function show(r,settings=r.settings){
    row=r;params=structuredClone(settings);
    const adapted=Object.keys(r.adapter).length?' · 已适配本角色':'';
    $('.lk-origin').textContent=(still()?'Blender · 模型静帧':r.engine==='native'?'原生播放版':'夜希播放版')+adapted;
    $('.lk-default').textContent='当前默认　'+label(current());
    name.value='';controls();update()
  }
  async function choose(id,rev,settings){
    const latest=data.presets.find(r=>r.id===id);
    if(!latest?.compatible)throw Error(latest?.reason||'此风格当前不可用');
    select.value=id;
    history=latest.revision>1?(await request('history',{id})).revisions:[latest];
    revision.hidden=history.length<2;
    revision.replaceChildren(...history.map(r=>new Option('v'+r.revision,r.revision)));
    const active=history.find(r=>r.revision===rev)??history[0];
    revision.value=active.revision;
    show(active,settings)
  }
  async function switchMode(mode,selected=null){
    if(mode!==channel){left.hidden=true;clearImage()}
    channel=mode;d.dataset.mode=mode;
    const rows=data.presets.filter(r=>r.channel===channel&&r.compatible);
    select.replaceChildren(...rows.map(r=>new Option(r.name,r.id)));
    const saved=current();
    if(selected)return choose(selected.id,selected.revision,selected.settings);
    if(still())return choose(saved.id,saved.revision,saved.settings);
    const live=player.current();
    const match=(live.base===saved.base&&eq(saved.settings,live.settings)?saved:
      rows.find(r=>r.base===live.base&&eq(r.settings,live.settings))??rows.find(r=>r.id===live.base));
    await choose(match.id,match.revision,live.settings)
  }
  for(const b of modes)b.onclick=()=>perform(()=>switchMode(b.dataset.mode));
  select.onchange=()=>perform(()=>choose(select.value));
  revision.onchange=()=>perform(()=>show(history.find(r=>r.revision===+revision.value)));
  act('close').onclick=()=>d.close();
  d.onclose=()=>{epoch++;clearImage();left.hidden=true};
  open.onclick=()=>{
    if(busy)return;
    player.pause();d.showModal();
    const serial=++epoch;
    perform(async()=>{
      data=await request('list');
      const selected=data.presets.find(r=>r.id===initial&&r.compatible);
      initial=null;
      tell('');
      if(epoch===serial)await switchMode(selected?.channel??'realtime',selected)
    },'正在读取风格库…')
  };
  act('preview').onclick=()=>perform(async()=>{
    const serial=epoch;
    const input={id:row.id,revision:row.revision,options:patch()};
    const key=JSON.stringify([input,row.settings]);
    const image=cache.get(key)??await request('preview',input);
    if(cache.size>=8)cache.delete(cache.keys().next().value);
    cache.set(key,image);
    const picture=await createImageBitmap(image);
    try{
      if(serial!==epoch)return;
      clearImage();paint(picture);
      blobURL=URL.createObjectURL(image);$('a').href=blobURL;
      $('a').download=data.character+'-'+row.id+'-v'+row.revision+'.png';
      $('a').hidden=false;tell('静帧来自登记的模型，独立于播放动作。')
    }finally{picture.close()}
  },'Blender 正在渲染模型静帧…');
  act('pin').onclick=()=>{
    const dest=left.querySelector('canvas'),src=right.querySelector('canvas');
    dest.width=src.width;dest.height=src.height;dest.getContext('2d').drawImage(src,0,0);
    left.querySelector('figcaption').textContent='对照 · '+desc();
    left.hidden=false;state()
  };
  act('drop').onclick=()=>{left.hidden=true;state()};
  act('use').onclick=()=>{player.use({...row,settings:params},false);d.close()};
  for(const action of ['apply','reset']){
    act(action).onclick=()=>perform(async()=>{
      const input=action==='apply'?{id:row.id,revision:row.revision,options:patch()}:{channel};
      data=await request(action,{...input,expected:current().generation});
      if(!still())player.use(current(),true);
      if(action==='reset')await switchMode(channel,current());
      else $('.lk-default').textContent='当前默认　'+label(current());
      tell((action==='reset'?'已恢复':'已设为')+'本角色当前版本的'+(still()?'静帧':'播放')+'默认风格')
    })
  }
  for(const action of ['save','revise']){
    act(action).onclick=()=>perform(async()=>{
      const create=action==='save',title=create?name.value.trim():row.name;
      if(!title)throw Error('请填写新预设名称');
      if(create&&data.presets.some(r=>r.name===title))throw Error('已有同名预设，请换一个名称');
      const id=create?('look-'+crypto.randomUUID()):row.id;
      data=await request('save',{id,name:title,source:row.id,revision:row.revision,
         expected:create?0:row.revision,options:patch()});
      await switchMode(channel,data.result);tell('已保存 '+label(row)+'，角色默认设置保持不变。')
    })
  }
}
