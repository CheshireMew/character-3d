import {physicsLabel} from './motion/physics-take.mjs';
import {lessonEditor} from './lessonEditor.mjs';
import {createEditor} from './editor.mjs';
import {hasPendingDirection,moods,settings} from './direction.mjs';
import {Presenter} from './presenter.mjs';
import {styles,fitLayers,effects} from './roles/nyxie/styles.mjs';
import {VoiceClock,encode} from './clock.mjs';
import {views,clamp} from './timeline.mjs';
const $=s=>document.querySelector(s);
const $$=s=>[...document.querySelectorAll(s)];
const el=(tag,text,css)=>{const o=document.createElement(tag);if(text!=null)o.textContent=text;if(css)o.className=css;return o};
const timecode=t=>String(Math.floor(t/60)).padStart(2,0)+':'+(Math.floor((t%60)*10+1e-6)/10).toFixed(1).padStart(4,'0');
const bus=new VoiceClock(),monitor=$('#monitor'),deck=$('.deck');
let closet;
let lesson,editor,p,background='#FFFFFF',current=-1,locked=true,loop=false,cc=false,wasPlaying=false,resizing=false,exporting=false,last=0,frames=0;
const defaults={view:'auto',style:'standard',whiteBorder:false,withoutFit:[],mouth:1,expression:1,anchor:0,yaw:0,collide:true};
const colors=[['#FFFFFF','白色'],['#F3F1F4','柔灰'],['#EEE9FA','藤紫'],['#94CEBE','薄荷绿'],['#2B253C','深紫'],['#17171B','黑色'],['transparent','透明']];
function toggleLock(value){
  locked=value;
  for(const e of $$('#take,#new,.transport button,.transport select,#seek,aside button,aside input,aside select,#cuts button'))e.disabled=value;
  $('#save').disabled=value||!!p?.motion||!!closet?.busy;
  closet?.sync();
}
function waveform(){
  const canvas=$('#signal'),dpr=Math.min(2,devicePixelRatio);
  canvas.width=Math.round(canvas.clientWidth*dpr);canvas.height=Math.round(canvas.clientHeight*dpr);
  const c=canvas.getContext('2d'),height=canvas.height;
  const values=bus.silent?null:bus.buffer?.getChannelData(0);
  const count=Math.floor(canvas.width/(3*dpr)),step=values?values.length/count:0;
  c.fillStyle='#b49ccd';
  for(let n=0;n<count;n++){
    let v=0;
    for(let i=Math.floor(n*step);i<Math.floor((n+1)*step);i+=3)v=Math.max(v,Math.abs(values[i]));
    const h=Math.max(2,Math.min(height-3,Math.sqrt(v)*height*1.02));
    c.fillRect(3*n*dpr,(height-h)/2,1.7*dpr,h)
  }
}
function resize(){
  if(!p||!p.timeline||exporting)return;
  const aspect=p.timeline.template.size[0]/p.timeline.template.size[1];
  const style=getComputedStyle(deck);
  const width=Math.min(deck.clientWidth-parseFloat(style.paddingLeft)-parseFloat(style.paddingRight),
    aspect*(deck.clientHeight-parseFloat(style.paddingTop)-parseFloat(style.paddingBottom)));
  if(width<=1)return;
  monitor.style.width=width+'px';monitor.style.aspectRatio=String(aspect);
  $('#caption').style.fontSize=clamp(width/38,12,32)+'px';
  const x=Math.round(Math.min(1920,width*Math.max(1.25,devicePixelRatio))/2)*2;
  p.size(x,Math.round(x/aspect/2)*2);
  waveform();draw()
}
function resizeSoon(){
  if(resizing)return;
  resizing=true;requestAnimationFrame(()=>{resizing=false;resize()})
}
function setBg(value){
  background=value;
  monitor.classList.toggle('checker',value==='transparent');
  monitor.style.backgroundColor=value;
  for(const b of $$('#swatches button'))b.classList.toggle('active',b.title===colors.find(c=>c[0]===value)?.[1])
}
function redrawControls(){
  for(const b of $$('#views button'))b.classList.toggle('active',b.dataset.view===p.options.view);
  for(const s of $$('#sliders input')){
    const val=p.options[s.dataset.k];
    s.value=val;
    s.nextElementSibling.textContent=s.dataset.k==='yaw'?val+'°':Math.round(val*100)+'%'
  }
  $('#collide').checked=p.options.collide;
  $('#style').value=p.options.style;
  $('#whiteBorder').disabled=p.options.style==='anime-white';
  $('#whiteBorder').checked=$('#whiteBorder').disabled||p.options.whiteBorder;
  $('#fitEffects').hidden=p.options.style!=='anime-cel-fit';
  for(const input of $$('#fitEffects input'))input.checked=!p.options.withoutFit.includes(input.value);
}
let highlighted=-1,amount=1;
let savedPlan=null;
function dirty(){
  return !!p?.performance&&hasPendingDirection(p.options,savedPlan)
}
const canLeave=()=>!dirty()||confirm('当前表演的编排尚未保存，放弃修改并继续？');
window.addEventListener('beforeunload',event=>{
  if(dirty()){event.preventDefault();event.returnValue=''}
});
function change(){
    $('#directionStatus').textContent='修改尚未保存';
    const old=p.timeline.shots;
    p.direct(p.options);
    if(old.length!==p.timeline.shots.length||old.some((s,i)=>s.at!==p.timeline.shots[i].at||s.view!==p.timeline.shots[i].view))buildCuts();
    draw();updateTitles();directorState()
}
function actingControls(){
  $('#continuous').onchange=e=>{p.options.flow=e.target.checked;p.options.acting||=amount;change()};
  $('#reroll').onclick=()=>{
    p.options.variation=(p.options.variation+1)%1000000;
    p.options.flow=true;p.options.acting||=amount;change()
  };
  $('#natural').onclick=()=>{p.options.acting=amount;change()};
  $('#original').onclick=()=>{p.options.acting=0;change()};
  $('#strength').oninput=e=>{amount=+e.target.value;p.options.acting=amount;change()};
  $('#resetDirection').onclick=()=>{
    amount=1;Object.assign(p.options,settings({interaction:p.options.interaction}));
    change();buildClauses();draw()
  };
  $('#saveDirection').onclick=async()=>{
    const id=p.id,source=p.performance,plan=settings(p.options),key=JSON.stringify(plan);
    const status=$('#directionStatus'),button=$('#saveDirection'),pin=$('#pinSave');
    button.disabled=true;if(pin)pin.disabled=true;
    try{
      const res=await fetch('/api/direction',{method:'POST',body:JSON.stringify({id,...plan,directionVersion:source.directionVersion})});
      const data=await res.json();
      if(!res.ok)throw Error(data.error);
      if(p.performance!==source)return;
      source.directionVersion=data.directionVersion;
      savedPlan=key;
      if(!dirty()){
        status.textContent='已保存到「'+id+'」';if(pin)pin.hidden=true
      }
    }catch(err){if(source===p.performance){status.textContent=err.message;if(pin&&!pin.hidden)pin.textContent=err.message}}
    finally{if(!locked){button.disabled=false;if(pin)pin.disabled=false}}
  };
  $('#clauses').onchange=e=>{
    const sel=e.target;
    if(!sel.dataset.cue)return;
    const o={...p.options.emotions};
    if(sel.value)o[sel.dataset.cue]=sel.value;else delete o[sel.dataset.cue];
    p.options.emotions=o;
    if(!p.options.acting)p.options.acting=amount;
    change();
    if(!bus.running)seek(Number(sel.dataset.time))
  }
}
function directorState(){
  const live=!!p.options.acting;
  $('#staging').hidden=p.performance.template.action!=='sequence';
  $('#continuous').checked=p.options.flow;
  $('#natural').classList.toggle('active',live);$('#original').classList.toggle('active',!live);
  $('#strength').value=amount;
  $('#strengthValue').textContent=live?Math.round(amount*100)+'%':'关';
  for(const [i,c] of p.timeline.clauses.entries()){
    const sel=$('#clauses').children[i].lastElementChild;
    sel.classList.toggle('chosen',c.manual);
    sel.options[0].textContent=(p.performance.script[c.line].emotion?'剧本 · ':'自动 · ')+moods[p.performance.script[c.line].emotion??c.auto];
    sel.value=p.options.emotions[c.id]??''
  }
}
function buildClauses(){
  highlighted=-1;const list=$('#clauses');list.replaceChildren();
  amount=p.options.acting||1;
  for(const c of p.timeline.clauses){
    const row=el('div'),jump=el('button'),select=el('select');
    jump.append(el('time',timecode(c.on)));let k=c.word;
    for(const ch of c.text){
      const char=el(/[\u3400-\u9fff]/.test(ch)&&k++===c.stress.index?'em':'span',ch);
      jump.append(char)
    }
    jump.onclick=()=>seek(Math.max(0,c.on-.14));
    jump.title='重读「'+c.stress.char+'」 · '+timecode(c.stress.time);
    select.ariaLabel=c.text+' 情绪';select.dataset.cue=c.id;select.dataset.time=c.stress.time;
    select.add(new Option('自动',''));
    for(const [id,name] of Object.entries(moods))select.add(new Option(name,id));
    row.append(jump,select);list.append(row)
  }
  directorState()
}
function updateTitles(){
  const t=p.timeline;
  for(const [i,c] of t.cues.entries()){
    const codes=t.moves.filter(m=>m.end>c.begin*t.fps&&m.at-1<c.until*t.fps).map(m=>m.code);
    const title=codes[0]==='show'&&t.cues.length===5?['招呼','讲解','思考','探爪','致意'][i]:
      codes.map(id=>p.actor.catalog.find(a=>a.code===id)?.title).join(' · ');
    const node=$('#lines').children[i];
    node.querySelector('small span').textContent=title;
    const sel=node.querySelector('select');
    if(sel){sel.value=p.options.gestures[i]??'';sel.classList.toggle('selected',!!sel.value)}
  }
}
function renderDirection(f){
  const c=f.cue,idx=c?.index??-1;
  if(idx!==highlighted){
    const rows=$('#clauses').children;
    rows[highlighted]?.classList.remove('active');
    highlighted=idx;
    if(idx>=0){
      rows[idx].classList.add('active');
      if(!$('#acting').hidden&&bus.running&&document.activeElement?.tagName!=='SELECT')rows[idx].scrollIntoView({block:'nearest'})
    }
  }
  if($('#acting').hidden)return;
  const {Look_X:x,Look_Up:y,Blink_L:l,Blink_R:r}=f.face;
  const gaze=Math.min(l,r)>.75?'闭眼':Math.abs(l-r)>.57?'眨眼':y<-.22?'垂眸':Math.abs(x)>.27?(x<0?'看向左侧':'看向右侧'):y>.22?'抬眼':'看向镜头';
  const title=c?moods[c.mood]+' · '+c.meaning:'原始动作';
  if($('#feeling').textContent!==title)$('#feeling').textContent=title;
  if($('#attention').textContent!==gaze)$('#attention').textContent=gaze
}
function controls(){
  actingControls();
  for(const [key,title] of [['auto','自动'],...Object.entries(views).map(([k,x])=>[k,x[3]])]){
    const b=el('button',title);
    b.dataset.view=key;
    b.onclick=()=>{p.options.view=key;redrawControls();draw()};
    $('#views').append(b)
  }
  for(const [k,title,min,max,step] of [
    ['anchor','左右位置',-.3,.3,.01],['yaw','水平角度',-45,45,1],['mouth','口型幅度',0,1.6,.01],['expression','表情强度',0,1.6,.01]
  ]){
    const input=el('input'),row=el('label',title);
    input.dataset.k=k;Object.assign(input,{type:'range',min,max,step});
    input.oninput=()=>{p.options[k]=Number(input.value);redrawControls();draw()};
    row.append(input,el('output'));$('#sliders').append(row)
  }
  for(const [value,title] of colors){
    const b=el('button');b.style.backgroundColor=value;b.className=value==='transparent'?'checker':'';
    b.title=title;b.ariaLabel=title;b.onclick=()=>setBg(value);$('#swatches').append(b)
  }
  $('#collide').onchange=()=>{p.options.collide=$('#collide').checked;draw()};
  const style=$('#style');
  for(const [key,label] of Object.entries(styles)){
    if(key==='anime-cel-fit'&&!p.appearance.canRefine)continue;
    style.add(new Option(label,key));
  }
  style.onchange=()=>{p.options.style=style.value;p.options.withoutFit=[];redrawControls();draw()};
  $('#whiteBorder').onchange=e=>{p.options.whiteBorder=e.target.checked;draw()};
  for(const [key,title] of Object.entries(fitLayers)){
    const label=el('label',title,'look'),input=el('input');
    input.type='checkbox';input.value=key;
    input.onchange=()=>{
      p.options.withoutFit=$$('#fitEffects input:not(:checked)').map(node=>node.value);
      draw();
    };
    label.append(input);$('#fitEffects').append(label);
  }
  $('#restore').onclick=()=>{Object.assign(p.options,defaults);redrawControls();setBg('#FFFFFF');draw()};
  $('#standby').onclick=async()=>{await solo('standby');if(!bus.running)await toggle()};
  const kind=$('#kind');
  const original={idle:'静候',hello:'回应',thanks:'回应',laugh:'招牌',paw:'招牌',compare:'示意',one:'示意',left:'示意',right:'示意',explain:'讲解',walk:'全身',turn:'全身',pivot:'全身',show:'全身'};
  const group=m=>m.kind||original[m.code]||'回应';
  kind.add(new Option('全部动作 · '+p.soloActions.length,''));
  for(const label of ['静候','讲解','示意','回应','招牌','全身'])kind.add(new Option(label,label));
  kind.onchange=()=>{for(const b of $('#catalog').children)b.hidden=!!kind.value&&b.dataset.kind!==kind.value};
  for(const m of p.soloActions){
    const b=el('button',m.title);b.dataset.code=m.code;b.dataset.kind=group(m);b.append(el('small',(m.frames/m.fps).toFixed(1)+' s'));
    b.onclick=async()=>{await solo(m.code);if(!bus.running)await toggle()};
    $('#catalog').append(b)
  }
  $('#back').onclick=()=>{solo(null);tab('lines')};
  for(const b of $$('nav button'))b.onclick=()=>{if(['lines','acting','interact'].includes(b.dataset.panel)&&p.motion)solo(null);tab(b.dataset.panel)};
}
function tab(id){
  for(const b of $$('nav button'))b.classList.toggle('active',b.dataset.panel===id);
  for(const box of $$('.panel'))box.hidden=box.id!==id;
  editor?.tab(id==='interact');
  closet?.tab(id==='closet');
  if(id==='acting'&&p?.timeline&&!p.motion){draw();$('#clauses').children[highlighted]?.scrollIntoView({block:'nearest'})}
}
function rebuild(){
  current=-1;
  $('#duration').textContent=timecode(bus.duration);
  $('#seek').max=bus.duration;
  const t=p.timeline;
  buildCuts();
  buildLines(t)
}
function buildCuts(){
  const t=p.timeline;
  $('#cuts').replaceChildren();
  if(p.motion){
    const b=el('button',p.motion.title,'active');b.style.flex='1';b.onclick=()=>seek(0);$('#cuts').append(b);
  }else for(const s of t.shots){
    const b=el('button',s.title||views[s.view][3]);b.title=s.title||views[s.view][3];
    b.style.flex=(s.end-s.at+1)+' 1 0%';
    b.onclick=()=>seek((s.at-1)/t.fps);$('#cuts').append(b)
  }
}
function buildLines(t){
  $('#lines').replaceChildren();
  for(const [i,ln] of t.cues.entries()){
    const b=el('button'),line=el('span'),stamp=el('small');
    stamp.append(el('time',timecode(ln.begin)),el('span',''));
    let j=0;
    for(const ch of ln.text){
      const letter=el('span',ch);
      if(/[\u3400-\u9fff]/.test(ch))letter.beat=p.performance.timing[i][j++];
      line.append(letter)
    }
    b.append(stamp,line);b.onclick=()=>seek(Math.max(0,ln.begin-.03));
    const item=el('div');item.append(b);$('#lines').append(item);
    if(p.performance.template.action==='sequence'&&!ln.code){
      item.className='cueItem';
      const sel=el('select');sel.ariaLabel='第 '+(i+1)+' 句动作';sel.title='指定本句动作';
      sel.add(new Option('自动编排',''));
      for(const m of p.actor.catalog)if(!['turn','walk','pivot','show'].includes(m.code))sel.add(new Option(m.title,m.code));
      sel.onchange=()=>{
        const next={...p.options.gestures};
        if(sel.value)next[i]=sel.value;else delete next[i];
        p.options.gestures=next;p.options.flow=true;p.options.acting||=amount;
        change();$('#pinSave').hidden=false;if(!bus.running)seek(Math.max(0,ln.begin-.12))
      };
      item.append(sel)
    }
  }
  for(const b of $$('#catalog button'))b.classList.toggle('active',p.motion?.code===b.dataset.code);
  const pins=el('button','保存到片段','primary');pins.hidden=true;pins.id='pinSave';
  pins.onclick=()=>$('#saveDirection').onclick();$('#lines').append(pins);
  $('#standby').classList.toggle('active',p.motion?.code==='standby');
  updateTitles();waveform();sync();
}
function sync(){
  const playing=bus.running;
  $('#play use').setAttribute('href',playing?'#ic-pause':'#ic-play');
  $('#play').ariaLabel=playing?'暂停':'播放';
  $('#fps').textContent=playing?'':'';
  $('#save').disabled=locked||!!p.motion||!!closet?.busy;
  last=performance.now();frames=0
}
function draw(){
  if(!p?.timeline||exporting)return;
  const t=bus.time;
  updateDisplay(t,p.draw(t))
}
function updateDisplay(t,f){
  editor?.render(f);
  $('#at').textContent=timecode(t);
  $('#seek').value=t;
  $('#cursor').style.left=Math.min(100,t/bus.duration*100)+'%';
  const active=p.motion?-1:p.timeline.cues.findIndex(line=>t>=line.begin-.04&&t<line.until);
  if(current!==active){
    if(current!==-1){
      const prev=$('#lines').children[current]?.firstElementChild;
      prev?.classList.remove('active');prev?.querySelector('.speak')?.classList.remove('speak')
    }
    current=active;
    if(active!==-1){
      const node=$('#lines').children[active].firstElementChild;
      node.classList.add('active');
      if(!$('#lines').hidden&&bus.running)node.scrollIntoView({block:'nearest'});
      $('#caption').textContent=p.timeline.cues[active].text
    }
  }
  $('#caption').hidden=!cc||active===-1;
  if(active!==-1){
    for(const letter of $('#lines').children[active].firstElementChild.lastChild.children)if(letter.beat){
      letter.classList.toggle('speak',t>=letter.beat.on-.02&&t<letter.beat.off)
    }
  }
  if(!p.motion){
    renderDirection(f);
    const k=p.timeline.shots.indexOf(f.shot);
    for(let i=0;i<$('#cuts').children.length;i++)$('#cuts').children[i].classList.toggle('active',i===k);
    const motion=p.actor.catalog.find(m=>m.code===f.code);
    $('#scene').textContent=(f.shot.title||views[f.view][3])+' · '+(k+1)+' / '+p.timeline.shots.length+(p.timeline.flowing?' · '+motion.title:'')
  }else $('#scene').textContent=p.motion.title+' · 试动作';
}
async function toggle(){
  if(locked)return;
  editor?.cancel();
  if(bus.running)bus.pause();else await bus.play();
  sync();draw()
}
function seek(t){
  if(locked)return;
  bus.seek(t);draw();sync();
}
async function solo(code){
  if(locked)return;
  bus.pause();p.solo(code);
  if(code)bus.setSolo(p.duration);
  else{bus.silent=false;bus.duration=p.duration;bus.seek(0)}
  rebuild();draw()
}
function jump(d){
  if(p.motion){seek(d<0?0:p.duration);return}
  const starts=p.timeline.cues.map(l=>Math.max(0,l.begin-.03));
  const t=bus.time;
  seek(d<0?starts.reverse().find(n=>n<t-.18)??0:starts.find(n=>n>t+.05)??bus.duration)
}
async function loopFrame(now){
  if(!locked&&bus.running&&p?.timeline&&!exporting){
    if(bus.time>=bus.duration){
      bus.pause();
      if(loop){bus.seek(0);await bus.play()}
      sync()
    }
    const t=bus.time,f=await p.drawAsync(t,{realtime:true});
    if(f){updateDisplay(t,f);frames++}
    if(now-last>890){
      $('#fps').textContent=Math.round(1000*frames/(now-last))+' FPS';
      frames=0;last=now
    }
  }
  requestAnimationFrame(loopFrame)
}
async function list(){
  const r=await (await fetch('/api/list',{cache:'no-store'})).json();
  $('#take').replaceChildren(...r.map(t=>new Option(t.title,t.id)));
}
async function load(id,confirmed=false){
  if(!confirmed&&!canLeave()){$('#take').value=p.id;return false}
  toggleLock(true);bus.pause();
  try{
    await p.load(id,bus);
    p.options={...defaults,...settings(p.options)};
    savedPlan=JSON.stringify(settings(p.options));
    $('#directionStatus').textContent='';buildClauses();editor?.reset();lesson?.reset();
    setBg(p.timeline.template.background??'#FFFFFF');
    $('#take').value=id;
    redrawControls();rebuild();tab('lines');resize();
    $('#loading').hidden=true
  }catch(error){
    $('#take').value=p.id??'';
    if(p.timeline)sync();
    throw error
  }finally{
    toggleLock(!p.timeline);
    $('#take').disabled=false
  }
}
function dialogs(version){
  for(const b of $$('.dismiss'))b.onclick=()=>b.closest('dialog').close();
  for(const d of $$('dialog'))d.oncancel=e=>{if(locked)e.preventDefault()};
  const exportDetails=()=>{
    const fps=$('#format').value==='capture60'?60:p.timeline.fps;
    const {style}=p.options,{whiteBorder,withoutFit}=effects(style,p.options);
    const hd=p.actor.data.atelier?.hd;
    const look=[version,styles[style]];
    if(whiteBorder&&style!=='anime-white')look.push('人物白边');
    if(withoutFit.length)look.push('已关'+withoutFit.map(k=>fitLayers[k]).join('、'));
    look.push(hd==null?'微距未记录':hd?'微距开':'微距关');
    $('#exportLook').textContent=look.join(' · ');
    $('#details').textContent=bus.duration.toFixed(2)+' 秒 · '+fps+' 帧/秒 · 字幕仅供预览'
  };
  $('#format').onchange=exportDetails;
  $('#save').onclick=()=>{
    if(closet?.busy)return;
    bus.pause();sync();
    $('#format').value=background==='transparent'?'mov':'mp4';
    $('#downloads').replaceChildren();
    exportDetails();
    $('#publish').showModal()
  };
  $('#new').onclick=()=>{bus.pause();sync();$('#create').showModal()};
  $('#saveForm').onsubmit=async e=>{
    e.preventDefault();const d=$('#publish');
    const lock=value=>{toggleLock(value);exporting=value;for(const e of d.querySelectorAll('select,button'))e.disabled=value;$('#bar').hidden=!value};
    lock(true);$('#bar').value=0;$('#downloads').replaceChildren();
    try{
      const spec={format:$('#format').value,size:$('#resolution').value.split(' × ').map(Number),
        background:background==='transparent'?'#FFFFFF':background};
      const result=await encode(p,spec,(n,total)=>{
        $('#bar').value=n/total;
        $('#details').textContent=n===total?'正在写入声音和视频…':'导出 '+n+' / '+total+' 帧'
      });
      const report=result.capture;
      const slowest=report?.profile?.stagesMs.previewGap;
      const peak=report?.profile?.peaks.find(row=>row.frame===slowest.frame);
      $('#details').textContent='已保存到 outputs，耗时 '+result.seconds.toFixed(1)+' 秒'+physicsLabel(result.physics)+
        (report?' · '+report.encoded+' 帧 · 预览间隔超过 25 毫秒 '+report.long+' 次':'')+
        (report?.long&&peak?' · 最长 '+slowest.max.toFixed(1)+' 毫秒（'+peak.action+'，第 '+peak.frame+' 帧）':'');
      for(const f of result.files){const a=el('a',f.name);a.href='/outputs/'+encodeURIComponent(f.name);a.target='_blank';a.rel='noopener';$('#downloads').append(a)}
    }catch(err){$('#details').textContent=err.message}
    finally{lock(false);resize()}
  };
  $('#voiceForm').onsubmit=async e=>{
    e.preventDefault();
    if(!canLeave())return;
    const d=$('#create'),button=$('#startVoice'),msg=$('#composeInfo');
    const charts=Array.from($('#newCharts').files);
    button.disabled=true;d.querySelector('.dismiss').disabled=true;toggleLock(true);
    msg.textContent='正在本机生成配音，完成后会按发音时间对齐口型和表情。';
    try{
      const res=await fetch('/api/compose',{method:'POST',body:JSON.stringify({name:$('#title').value.trim(),text:$('#copy').value.trim(),voice:$('#voiceName').value})});
      const out=await res.json();if(!res.ok)throw Error(out.error);
      await list();await load(out.id,true);d.close();$('#voiceForm').reset();
      msg.textContent='可同时选择图片、CSV 或 JSON 图表，配音后自动安排指向和镜头。';
      if(charts.length){tab('interact');if(await lesson.run(charts))await $('#saveAim').onclick()}
    }catch(err){msg.textContent=err.message}
    finally{button.disabled=false;d.querySelector('.dismiss').disabled=false;toggleLock(!p.timeline);$('#take').disabled=false}
  }
}
async function start(){
  toggleLock(true);
  const active=await (await fetch('/api/studio')).json();
  $('.face-link').hidden=active.adapter!=='nyxie';
  if(!active.synchronized)throw Error('资源已变化，请在 Form3D 检查角色版本');
  defaults.style=active.defaultStyle??'standard';
  Object.assign(defaults,active.defaultEffects);
  const label=active.label+' · '+active.version;
  $('#role').textContent=label;document.title=label+' | Form3D 演播室';
  const ready=list();
  p=await Presenter.open($('#picture'),960,540,e=>{
    if(e.total)$('#loading').textContent=e.loaded===e.total?'正在准备角色材质…':'载入 '+label+'  '+Math.round(100*e.loaded/e.total)+'%';
  },{defaultStyle:defaults.style,defaultEffects:active.defaultEffects});
  p.meshContacts?.preparePreview?.();
  await ready;
  const syncShots=()=>{buildCuts();buildClauses();updateTitles();draw();sync()};
  editor=createEditor({p,bus,draw,seek,sync,locked:()=>locked,syncShots});
  lesson=lessonEditor({p,bus,seek,lock:toggleLock,apply(){
    editor.reset();syncShots();
    $('#aimStatus').textContent=$('#directionStatus').textContent='修改尚未保存'
  }});
  controls();dialogs(active.version);
  $('#styleLibrary').hidden=!active.styleLibrary;
  if(active.styleLibrary)(await import('./style-panel.mjs')).stylePanel({
    pause(){bus.pause();sync()},
    current:()=>({base:p.options.style,settings:effects(p.options.style,p.options)}),
    capture(base,settings,ctx){
      try{p.drawCharacter(base,settings);ctx.drawImage(p.renderer.domElement,0,0)}
      finally{p.drawCharacter()}
    },
    size:()=>p.renderer.domElement,
    use(row,persist){
      const look={style:row.base,...row.settings};
      if(persist)Object.assign(defaults,look);
      Object.assign(p.options,look);redrawControls();draw()
    }
  });
  if(active.dressing){
    const {createCloset}=await import('./closet.mjs');
    closet=createCloset(p,{draw,redrawControls,locked:()=>locked});
    await closet.restore(active.dressing)
  }
  const query=new URLSearchParams(location.search),id=query.get('take')||active.take;
  await load([...$('#take').options].some(o=>o.value===id)?id:$('#take').value).catch(report);
  if(p.timeline&&['acting','moves','interact','image',...(closet?['closet']:[])].includes(query.get('panel')))tab(query.get('panel'));
  else if(!query.has('panel')&&p.timeline?.stagePlan.lecture)tab('interact');
  $('#take').onchange=()=>load($('#take').value).catch(report);
  $('#play').onclick=toggle;$('#picture').onclick=()=>{if(!editor.picking)toggle()};
  $('#prev').onclick=()=>jump(-1);$('#next').onclick=()=>jump(1);
  $('#rate').onchange=async()=>{await bus.rate(+$('#rate').value);sync()};
  $('#loop').onclick=()=>{$('#loop').setAttribute('aria-pressed',String(loop=!loop))};
  $('#cc').onclick=()=>{$('#cc').setAttribute('aria-pressed',String(cc=!cc));draw()};
  if(active.styleLibrary&&p.timeline&&query.has('styles'))$('#styleLibrary').click();
  const seekbar=$('#seek');
  seekbar.onpointerdown=()=>{wasPlaying=bus.running;bus.pause();sync()};
  seekbar.oninput=()=>seek(+seekbar.value);
  seekbar.onchange=async()=>{if(wasPlaying){wasPlaying=false;await bus.play();sync()}};
  addEventListener('keydown',e=>{
    if(locked||e.defaultPrevented||e.isComposing||e.ctrlKey||e.metaKey||e.altKey||e.shiftKey||
       document.querySelector('dialog[open]')||e.target.isContentEditable||
       e.target.closest?.('button,input,select,textarea,a,summary,[role="button"],[role="slider"],[role="tab"]'))return;
    if(e.code==='Escape'){editor.cancel();draw()}
    if(e.code==='Space'){e.preventDefault();if(!e.repeat)toggle()}
    if(e.code==='ArrowRight'||e.code==='ArrowLeft'){e.preventDefault();bus.pause();seek(bus.time+(e.code==='ArrowRight'?1:-1)/p.timeline.fps)}
  });
  new ResizeObserver(resizeSoon).observe(deck);requestAnimationFrame(loopFrame);
  return {stage:p,clock:bus,seek,solo,load,toggle,editor,lesson}
}
function report(err){
  const message=p?.timeline?$('#scene'):$('#loading');
  message.hidden=false;message.textContent='载入失败。'+err.message;
  console.error(err)
}
export const ready=start();
ready.catch(report);
