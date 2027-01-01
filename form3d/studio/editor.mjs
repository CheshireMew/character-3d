import {buildInteraction,position,clamp} from './interaction.mjs';
const ui=id=>document.getElementById(id);
const round=(v,n=3)=>+v.toFixed(n);
const make=(tag,text)=>{const el=document.createElement(tag);el.textContent=text;return el};
const sec=t=>t.toFixed(2);
function dataURL(file){
  return new Promise((ok,fail)=>{
    const reader=new FileReader();
    reader.onload=()=>ok(reader.result);reader.onerror=()=>fail(Error('图片读取失败'));reader.readAsDataURL(file)
  })
}
export function createEditor({p,bus,draw,seek,sync,locked,syncShots}){
  const screen=()=>p.options.interaction;
  const row=()=>screen().targets[index];
  const entry=()=>p.timeline.stagePlan.events[index];
  const list=ui('targetList'),status=ui('aimStatus'),readout=ui('aimReadout'),pin=ui('targetPin');
  const canvas=ui('picture'),monitor=ui('monitor');
  let index=-1,picking=false,pointer=null,autoStop=null,previous=-1;
  const selectedTime=()=>clamp(bus.time,row().start,row().end);
  const setPicker=value=>{
    picking=!!value;
    monitor.classList.toggle('picking',picking);
    ui('pickAim').setAttribute('aria-pressed',String(picking));
    ui('pickAim').textContent=picking?'完成取点':'画面取点';
    pin.hidden=!picking
  };
  function pause(){
    autoStop=null;
    if(bus.running){bus.pause();sync()}
  }
  function choose(i,jump=true){
    pause();setPicker(false);index=i;
    rebuild();
    if(jump&&row())seek(row().start);
    list.children[index]?.scrollIntoView({block:'nearest'})
  }
  function update(delta,i=index,light=false){
    const next={...screen(),...delta};
    try{buildInteraction(next,p.timeline.duration)}
    catch(e){status.textContent=e.message;rebuild();return false}
    const toggle=next.enabled!==screen().enabled&&!!next.lecture;
    index=i;p.options.interaction=next;
    p.direct(p.options);
    status.textContent=ui('directionStatus').textContent='修改尚未保存';
    if(toggle)syncShots();
    if(!light)rebuild();
    draw();return true
  }
  function edit(changes,light=false){
    const n={...row(),...changes};
    if(n.auto){n.auto=false;n.reason='手工调整';if(changes.x!=null||changes.keys){delete n.mark;delete n.page}}
    const targets=screen().targets.slice();
    targets[index]=n;targets.sort((a,b)=>a.start-b.start);
    return update({targets},targets.indexOf(n),light)
  }
  function buildTimes(){
    const area=ui('pathTimes'),keys=row()?.keys||[];
    area.replaceChildren();
    for(const [i,key] of keys.entries()){
      const wrap=make('span',''),b=make('button',sec(key[0])+'s'),drop=make('button','×');
      b.onclick=()=>{pause();seek(key[0])};
      drop.ariaLabel='移除 '+sec(key[0])+' 秒的位置';
      drop.onclick=()=>{
        const keep=keys.filter((_,j)=>j!==i);
        edit(keep.length?{keys:keep}:{keys:undefined,x:key[1],y:key[2]})
      };
      wrap.append(b,drop);area.append(wrap)
    }
    ui('pinKey').textContent=keys.length?'添加关键帧':'记为起点'
  }
  function rebuild(){
    const s=screen(),r=row();
    ui('aimOn').checked=s.enabled;ui('inkOn').checked=s.art;
    ui('placement').value=s.layout;ui('unpinPhoto').hidden=!s.slide;
    ui('addPhoto').textContent=s.slide?'换图':'载入图表';
    list.replaceChildren();previous=-1;
    if(!s.targets.length)list.append(make('small','在时间轴上定位到想让夜希看向或指向的那句话。'));
    s.targets.forEach((o,i)=>{
      const b=make('button','');
      const name=o.label||o.bind||(o.keys?.length>1?'移动目标':'位置 '+(i+1));
      b.append(make('time',sec(o.start)+' – '+sec(o.end)),make('span',name),make('small',o.mode==='look'?'看向':'指向'));
      b.title=[o.label,o.source,o.reason].filter(Boolean).join(' · ');b.classList.toggle('active',i===index);b.onclick=()=>choose(i);list.append(b)
    });
    ui('targetFields').hidden=!r;
    if(!r){setPicker(false);return}
    ui('beginAim').value=r.start;ui('endAim').value=r.end;
    ui('aimMode').value=r.mode??'point';ui('aimMarker').value=r.marker??'ring';
    ui('aimHand').value=r.hand??'auto';ui('aimHand').hidden=r.mode==='look';
    const bind=ui('bindAim');bind.replaceChildren(new Option('画面位置',''));
    for(const o of s.items)if(o.id&&!['line','arrow'].includes(o.type))bind.add(new Option(o.id,o.id));
    bind.value=r.bind??'';ui('positionTools').hidden=!!r.bind;
    if(r.bind)setPicker(false);
    buildTimes()
  }
  function render(f){
    if(ui('interact').hidden||p.motion)return;
    if(autoStop!==null&&(bus.time>=autoStop||!bus.running)){pause();sync()}
    const active=f.aim,which=active?.event.i??-1;
    if(which!==previous){
      list.children[previous]?.classList.remove('live');
      list.children[which]?.classList.add('live');previous=which
    }
    if(row()&&!row().bind){
      const xy=position(row(),selectedTime());
      const x=ui('targetX'),y=ui('targetY');
      if(document.activeElement!==x)x.value=round(100*xy.x,2);
      if(document.activeElement!==y)y.value=round(100*xy.y,2);
      if(picking){pin.style.left=xy.x*100+'%';pin.style.top=xy.y*100+'%'}
    }
    let message='';
    if(!screen().enabled)message='已关闭互动，沿用原表演';
    else if(picking)message=row()?.keys?'在当前时间拖动目标，自动记录位置':'点击或拖动画面，设置目标';
    else if(active){
      const arm=active.hand==='L'?'左手':'右手';
      if(active.limited)message=arm+'够不到，已改为方向示意';
      else if(active.reach>.9999)message=arm+'指向 · 偏差 '+(active.distance*1080/p.height).toFixed(1)+' 像素（1080p）';
      else message=active.event.mode==='look'?'视线跟随':bus.time<active.event.start?'转头 · 抬手':active.moving?'眼神跟随 · 收手':'收手 · 回看镜头'
    }else if(row())message='面向观众';
    if(readout.textContent!==message)readout.textContent=message
  }
  function focusTime(){
    pause();if(row()&&(bus.time<row().start||bus.time>row().end))seek(row().start)
  }
  function place(x,y,key=false,light=false){
    if(!row()||row().bind)return;
    const coords={x:round(clamp(x),5),y:round(clamp(y),5)};
    if(!key&&!row().keys)return edit(coords,light);
    const t=Math.min(round(selectedTime()),Math.floor(bus.duration*1e3)/1e3),keys=(row().keys||[]).filter(k=>Math.abs(t-k[0])>.49/p.timeline.fps);
    if(!keys.length&&!row().keys&&t-row().start>.05)keys.push([row().start,row().x,row().y]);
    keys.push([t,coords.x,coords.y]);keys.sort((a,b)=>a[0]-b[0]);
    return edit({keys,x:undefined,y:undefined},light)
  }
  function move(event){
    if(!picking||pointer!==event.pointerId||locked())return;
    const r=canvas.getBoundingClientRect();
    place((event.clientX-r.left)/r.width,(event.clientY-r.top)/r.height,false,true)
  }
  canvas.onpointerdown=e=>{
    if(!picking||locked()||e.button!==0)return;
    focusTime();pointer=e.pointerId;canvas.setPointerCapture(pointer);move(e)
  };
  canvas.onpointermove=move;
  canvas.onpointerup=canvas.onpointercancel=()=>{
    if(pointer!=null){pointer=null;rebuild();draw()}
  };
  ui('pickAim').onclick=()=>{focusTime();setPicker(!picking);draw()};
  for(const id of ['targetX','targetY'])ui(id).onchange=()=>{
    const x=ui('targetX').valueAsNumber,y=ui('targetY').valueAsNumber;
    if(!Number.isFinite(x+y))return draw();
    focusTime();place(x/100,y/100);
    ui(id).blur();draw()
  };
  ui('pinKey').onclick=()=>{focusTime();const q=position(row(),selectedTime());place(q.x,q.y,true);setPicker(true);draw()};
  ui('addAim').onclick=()=>{
    pause();
    const start=round(bus.time),prev=screen().targets;
    if(prev.some(o=>o.start<=start&&o.end>start)){
      status.textContent='当前已有互动，先将时间轴移到空白时段';return
    }
    const end=Math.min(round(start+2.4),prev.find(o=>o.start>start)?.start??Infinity,Math.floor(bus.duration*1000)/1000);
    if(end-start<.08){status.textContent='请在片段结束前留些时间';return}
    const right=screen().layout==='right'||(screen().layout==='auto'&&(p.current.shot.anchor??.5)>.5);
    const o={start,end,x:right?.32:.68,y:.48,mode:'point',hand:'auto',marker:'ring'};
    const targets=[...prev,o].sort((a,b)=>a.start-b.start);
    if(update({enabled:true,targets},targets.indexOf(o))){
      setPicker(true);seek(start);list.children[index].scrollIntoView({block:'nearest'})
    }
  };
  ui('dropAim').onclick=()=>{
    pause();setPicker(false);const targets=screen().targets.filter((_,i)=>i!==index);
    update({targets},Math.min(targets.length-1,index))
  };
  ui('tryAim').onclick=async()=>{
    pause();setPicker(false);
    const r=row();seek(Math.max(0,r.start-.96));
    await bus.play();autoStop=Math.min(r.end+.96,bus.duration);sync()
  };
  for(const [id,prop] of [['beginAim','start'],['endAim','end']]){
    ui(id).onchange=()=>{
      const value=ui(id).valueAsNumber;
      pause();if(edit({[prop]:value}))seek(value)
    }
  }
  for(const [id,prop] of [['aimMode','mode'],['aimHand','hand'],['aimMarker','marker']]){
    ui(id).onchange=()=>{focusTime();edit({[prop]:ui(id).value})}
  }
  ui('bindAim').onchange=()=>{
    focusTime();const bind=ui('bindAim').value;
    if(bind)edit({bind,x:undefined,y:undefined,keys:undefined});
    else edit({...position(entry().track,selectedTime()),bind:undefined})
  };
  ui('aimOn').onchange=()=>{setPicker(false);update({enabled:ui('aimOn').checked})};
  ui('inkOn').onchange=()=>update({art:ui('inkOn').checked});
  ui('placement').onchange=()=>update({layout:ui('placement').value});
  ui('addPhoto').onclick=()=>ui('chartInput').click();
  ui('chartInput').onchange=async e=>{
    const file=e.target.files[0],project=p.id;
    e.target.value='';if(!file)return;
    try{
      if(file.size>5990000)throw Error('请使用小于 6 MB 的图片');
      const slide=await dataURL(file);
      if(project!==p.id)return;
      const next={...screen(),slide,enabled:true,art:true,layout:screen().layout==='auto'?'left':screen().layout};
      buildInteraction(next,p.timeline.duration);
      await p.board.prepare(next);
      if(project===p.id)update(next)
    }catch(e){status.textContent=e.message}
  };
  ui('unpinPhoto').onclick=()=>{update({slide:null});p.board.prepare(screen())};
  ui('saveAim').onclick=async()=>{
    setPicker(false);
    ui('saveAim').disabled=true;
    try{await ui('saveDirection').onclick();status.textContent=ui('directionStatus').textContent}
    finally{ui('saveAim').disabled=locked()}
  };
  return {
    render,get picking(){return picking},
    reset(){autoStop=null;setPicker(false);index=screen().targets.length?0:-1;status.textContent='';rebuild()},
    tab(active){if(!active){setPicker(false);autoStop=null}else{rebuild();draw()}},
    cancel(){setPicker(false);autoStop=null}
  }
}

