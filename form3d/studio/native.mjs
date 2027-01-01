import {physicsLabel} from './motion/physics-take.mjs';
import {NativeStage} from './viewer.mjs';
import {encode} from './clock.mjs';
const $=s=>document.querySelector(s),message=$('#status');
async function open(){
  const model=await (await fetch('/api/studio')).json();
  if(!model.synchronized)throw Error('模型来源已变化，请检查版本');
  $('#role').textContent=model.label+' · '+model.version;
  document.title=$('#role').textContent+' | Form3D 演播室';
  const canvas=$('canvas'),play=$('#play'),bar=$('#progress'),clip=$('#clip');
  const p=await NativeStage.open(canvas,1280,720,e=>{
    if(e.total)message.textContent='载入 '+Math.round(e.loaded/e.total*100)+'%'
  });
  if(p.clips.length)p.player.contacts?.preparePreview?.();
  for(const [i,c] of p.clips.entries())clip.add(new Option(c.name||'动作 '+(i+1),i));
  clip.value=String(p.index);
  let playing=false,locked=false,previous=0,pointer=null;
  function lock(on){
    locked=on;
    for(const c of document.querySelectorAll('button,select,input'))c.disabled=on;
    clip.disabled=on||!p.clips.length;
    play.disabled=bar.disabled=on||p.index<0
  }
  function draw(t=p.time){
    if(locked)return;
    p.draw(t,{realtime:playing});
    const phase=t>p.duration?t%p.duration:t;
    bar.max=p.duration;bar.value=phase;
    $('output').textContent=phase.toFixed(2)+' / '+p.duration.toFixed(2)+' s'
  }
  function toggle(on){
    playing=on;play.textContent=on?'暂停':'播放';previous=performance.now()
  }
  function frame(now){
    if(playing){
      const t=p.time+Math.max(0,now-previous)/1000;
      const travel=p.player.travel;
      draw(travel?.enabled&&travel.paths.has(p.clips[p.index])?t:t%p.duration)
    }
    previous=now;requestAnimationFrame(frame)
  }
  clip.onchange=()=>{toggle(false);p.select(clip.value);lock(false);draw(0)};
  play.onclick=()=>toggle(!playing);
  bar.oninput=()=>{toggle(false);draw(+bar.value)};
  $('#reset').onclick=()=>{Object.assign(p.options,{yaw:0,pitch:0,zoom:1});draw()};
  canvas.onpointerdown=e=>{if(!locked){pointer=[e.clientX,e.clientY];canvas.setPointerCapture(e.pointerId)}};
  canvas.onpointermove=e=>{
    if(locked||!pointer)return;
    p.options.yaw-=(e.clientX-pointer[0])*.35;
    p.options.pitch=Math.max(-85,Math.min(85,p.options.pitch+(e.clientY-pointer[1])*.3));
    pointer=[e.clientX,e.clientY];draw()
  };
  canvas.onlostpointercapture=()=>{pointer=null};
  canvas.onwheel=e=>{
    e.preventDefault();if(locked)return;
    p.options.zoom=Math.min(8,Math.max(.2,p.options.zoom*Math.exp(-e.deltaY*.001)));draw()
  };
  $('#save').onclick=async()=>{
    toggle(false);lock(true);
    try{
      const result=await encode(p,{size:[1920,1080],format:$('#format').value,seconds:p.duration,background:'#f3f1f8'},
        (n,total)=>{message.textContent='导出中 '+Math.round(n/total*100)+'%'});
      const link=document.createElement('a');link.textContent=result.files[0].name;
      link.href='/outputs/'+encodeURIComponent(link.textContent);link.download=link.textContent;
      message.replaceChildren(link,physicsLabel(result.physics))
    }catch(e){message.textContent=e.message}finally{lock(false);draw()}
  };
  Object.assign(p.options,model.defaultEffects);
  $('#styleLibrary').hidden=!model.styleLibrary;
  if(model.styleLibrary)(await import('./style-panel.mjs')).stylePanel({
    pause:()=>toggle(false),
    current:()=>({base:'native-original',settings:{outlines:p.options.outlines!==false}}),
    capture(base,settings,ctx){
      try{p.finishDraw(p.time,settings);ctx.drawImage(canvas,0,0)}
      finally{p.finishDraw(p.time,{})}
    },
    size:()=>canvas,
    use(row){Object.assign(p.options,row.settings);draw()}
  });
  message.textContent='';lock(false);draw();requestAnimationFrame(frame);
  if(model.styleLibrary&&new URLSearchParams(location.search).has('styles'))$('#styleLibrary').click()
}
open().catch(e=>{message.textContent=e.message});
