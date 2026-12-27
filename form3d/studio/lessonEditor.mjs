const q=s=>document.getElementById(s);
const node=(tag,text)=>{const a=document.createElement(tag);a.textContent=text;return a};
async function input(file){
  const name=file.name;
  if(/\.(csv|tsv|json)$/i.test(name))return {name,text:await file.text()};
  if(file.size>6000000)throw Error('单张图片请控制在 6 MB 以内');
  const src=await new Promise((ok,fail)=>{
    const r=new FileReader();r.onload=()=>ok(r.result);r.onerror=()=>fail(Error('图表读取失败'));r.readAsDataURL(file)
  });
  return {name,src}
}
export function lessonEditor({p,bus,seek,lock,apply}){
  const status=q('planStatus'),files=q('deckFiles'),rows=q('planRows'),warnings=q('planWarnings');
  const current=()=>p.options.interaction;
  let undo=null,pending=[],project='';
  function sources(){
    q('deckSources').textContent=pending.length?pending.map(o=>o.name).join('、'):
      current().lecture?.pages.map(o=>o.title).join('、')||(current().slide?'已载入图片，可直接编排':'可多选图片、CSV、TSV 或 JSON')
  }
  function show(){
    const a=current().lecture;
    sources();q('planLines').hidden=!a;
    q('undoLesson').hidden=!undo;
    q('placement').parentElement.hidden=!!a;
    rows.replaceChildren();warnings.replaceChildren();
    if(!a){status.textContent='';return}
    q('lectureStyle').value=a.style;q('lectureSide').value=a.layout;
    status.textContent=a.shots.length+' 个镜头 · '+current().targets.filter(o=>o.auto).length+' 处自动互动';
    const titles=a.pages.map(o=>o.title);
    for(const item of a.emphasis){
      const {line,word,at}=item;
      const b=node('button',''),box=node('div',''),choose=node('select','');
      b.append(node('time',at.toFixed(2)+'s'),node('span',word));
      b.title=p.performance.script[line].text+' · '+item.reason;
      b.onclick=()=>{bus.pause();seek(at)};
      choose.ariaLabel='第 '+(line+1)+' 句画面';
      choose.add(new Option(titles[a.assignment[line]]||'观众',''));
      choose.add(new Option('固定观众','-1'));
      titles.forEach((v,i)=>choose.add(new Option('固定 '+v,String(i))));
      choose.value=String(a.pins?.[line]??'');
      choose.classList.toggle('fixed',choose.value!=='');
      choose.onchange=async()=>{
        const pins={...a.pins};
        if(choose.value==='')delete pins[line];else pins[line]=+choose.value;
        if(await run([],pins)){seek(at);q('planLines').open=true}
      };
      box.append(b,choose);rows.append(box)
    }
    for(const msg of a.warnings){
      const b=node(msg.line==null?'div':'button',(msg.line==null?'':'第 '+(msg.line+1)+' 句 · ')+msg.message);
      if(msg.time!=null)b.onclick=()=>{bus.pause();seek(msg.time)};
      warnings.append(b)
    }
  }
  async function activate(next){
    await p.board.prepare(next);
    p.options.interaction=next;
    p.direct(p.options);apply();show()
  }
  async function run(selection=pending,pins){
    const id=p.id;
    const old=current();
    bus.pause();lock(true);status.textContent='正在本机读取图表和口播…';
    try{
      const files=await Promise.all(Array.from(selection,input));
      const options={...p.options};
      if(files.length)options.interaction={...old,slide:null,lecture:null};
      const res=await fetch('/api/lecture',{method:'POST',body:JSON.stringify({id,options,files,
        preferences:{style:q('lectureStyle').value,layout:q('lectureSide').value,pins}})});
      const result=await res.json();
      if(!res.ok)throw Error(result.error);
      if(id!==p.id)return false;
      await activate(result);
      undo=old;pending=[];show();return true
    }catch(err){
      if(p.id===id){await p.board.prepare(old);p.options.interaction=old;p.direct(p.options);show();status.textContent=err.message}
      return false
    }finally{lock(false)}
  }
  q('selectDeck').onclick=()=>files.click();
  files.onchange=()=>{pending=Array.from(files.files);files.value='';sources();status.textContent=pending.length?'已选择，点击自动编排更新画面':''};
  q('directLesson').onclick=()=>run();
  q('undoLesson').onclick=async()=>{
    if(!undo)return;
    bus.pause();lock(true);
    try{const old=undo;await activate(old);undo=null;show();status.textContent='已恢复编排前的画面'}
    finally{lock(false)}
  };
  return {run,show,reset(){
    project=p.id;undo=null;pending=[];q('planLines').open=false;
    q('lectureStyle').value='natural';q('lectureSide').value='auto';show()
  }}
}

