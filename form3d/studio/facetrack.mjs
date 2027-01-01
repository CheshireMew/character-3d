import {Presenter} from './presenter.mjs';
import {FaceInput,resting} from './face-input.mjs';
import {MediaPipeDrive} from './face-response.mjs';
import {captureTake,playback} from './face-take.mjs';
import {ExpressionDrive,expressions,moods,shortcuts,portraitFrame} from './face-expression.mjs';
import {expressionRig} from './roles/nyxie/expressive-fit.mjs';
import {fitEdition} from './roles/nyxie/styles.mjs';
import {upperRig} from './roles/nyxie/upper-rig.mjs';
import {UpperCapture} from './upper-capture.mjs';
import {FrameSlot} from './live-motion.mjs';

const $=s=>document.querySelector(s),video=$('video'),stage=$('#stage'),canvas=$('#actor');
const idleHint='画面只在本机处理，不使用麦克风。';
const cameraHint='正对镜头，睁眼、放松并闭嘴，保持约一秒。';
const statusText={idle:'等待输入',error:'输入未启动',loading:'正在准备动捕',tracking:'跟随中',
  centering:'正在校准',lost:'未找到人脸',replay:'动作回放'};
let presenter,version,session,recording,upper,view='half',dirty=true,frameTime=0,renderTime=0;
let tracker=new FaceInput(),inputFailed=false;
const drive=new ExpressionDrive();
let manual='',rig=null,lastPose=resting();
const sliders=[...document.querySelectorAll('.slider input')];
const options=()=>({mirror:$('#mirror').checked,lips:!!rig,...Object.fromEntries(sliders.map(el=>[el.id,el.valueAsNumber/100]))});
function replayEars(values){
  for(const id of ['earGain','earL','earR']){
    const slider=$('#'+id);
    slider.value=values?String(values[id]*100):slider.defaultValue;
    slider.oninput();
  }
}
function touch(){
  lastActive=performance.now();
  dirty=true;
}
function choose(key){
  manual=key===manual?'':key;
  for(const el of $('#moods').children)el.setAttribute('aria-pressed',String(el.dataset.mood===manual));
  touch();
}
function setupMoods(){
  for(const [i,key] of moods.entries()){
    const el=document.createElement('button'),mark=document.createElement('kbd');
    mark.textContent=shortcuts[i];
    el.append(expressions[key].title,mark);el.dataset.mood=key;
    el.type='button';el.setAttribute('aria-keyshortcuts',shortcuts[i]);
    el.setAttribute('aria-pressed','false');
    el.onclick=()=>choose(key);
    $('#moods').append(el);
  }
  $('#expression').hidden=false;
  $('#plain').onclick=()=>choose('');
  $('#follow').onchange=touch;
  window.addEventListener('keydown',e=>{
    if(e.repeat||e.isComposing||e.altKey||e.ctrlKey||e.metaKey||e.shiftKey||e.target.matches('select,textarea,[contenteditable]'))return;
    const i=shortcuts.indexOf(e.key);
    if(i>=0||e.key==='Escape'){
      choose(moods[i]??'');
      if(i>=0)e.preventDefault();
    }
  });
}

function help(message=idleHint,error=false){
  $('#help').textContent=message;
  $('#help').classList.toggle('error',error);
}
function syncPreview(){
  const preview=$('#preview').checked;
  video.hidden=!preview||!session||session.replay!=null;
  video.style.transform=$('#mirror').checked?'scaleX(-1)':'';
  $('#feed').hidden=!preview;
  if(!preview)$('#skeleton').hidden=true;
  $('#placeholder span').textContent=session?.replay?'回放动作数据':'摄像头已关闭';
}
function controls(){
  const active=!!session,ready=!!presenter;
  $('#start').disabled=!ready;
  $('#start').textContent=!active?'开启摄像头':session.camera?'关闭摄像头':'停止播放';
  $('#start').classList.toggle('stop',active);
  $('#file').disabled=!ready||!!recording;
  $('#devices').disabled=active;
  $('#upper').disabled=!!session?.replay&&!session.replay.body;
  $('#center').disabled=!session?.playing||!!session.replay;
  $('#record').disabled=!session?.playing||!!session.replay;
  $('#record').classList.toggle('active',!!recording);
  if(!recording)$('#record span').textContent='录制动作';
  for(const item of [...sliders.filter(el=>!el.closest('#expression')),$('#mirror')])item.disabled=!!session?.replay;
  syncPreview();
  dirty=true;
}
function status(now){
  const state=!session?(inputFailed?'error':'idle'):session.replay?'replay':!session.playing?'loading':tracker.status(now);
  if($('#readout').dataset.state!==state){
    $('#readout').dataset.state=state;
    $('#state').textContent=statusText[state];
    if(state==='centering')help(cameraHint);
    if(state==='tracking')help(session.camera?($('#upper').checked?'让双肩、手肘和手掌都进入画面。':'跟随中。坐姿改变后可以重新校准。'):'播放本地视频，结束后自动停止。');
    if(state==='lost')help('请将脸移回画面中央，保持光线充足。');
  }
  const fps=$('#fps'),s=session;
  if(!s?.playing){
    if(fps.textContent)fps.textContent='';
  }else if(now-s.since>=1000){
    const hz=count=>Math.round(count*1000/(now-s.since));
    const hand=upper?.tasks?.[1];
    const stats=['画面 '+hz(s.draws),'面部 '+hz(s.count)];
    if(hand?.warm&&!hand.failed)stats.push('手指 '+hz(hand.frames));
    fps.textContent=stats.join(' · ')+' 帧/秒';
    if(hand)hand.frames=0;
    s.draws=s.count=0;s.since=now;
  }
}
async function listCameras(current){
  if(!navigator.mediaDevices?.enumerateDevices)return;
  const cameras=(await navigator.mediaDevices.enumerateDevices()).filter(d=>d.kind==='videoinput'&&d.deviceId);
  if(!cameras.length)return;
  const select=$('#devices');
  const selected=current??select.value;
  select.replaceChildren(new Option('默认摄像头',''),...cameras.map((d,i)=>new Option(d.label||'摄像头 '+(i+1),d.deviceId)));
  if(cameras.some(c=>c.deviceId===selected))select.value=selected;
}
function finishRecording(){
  if(!recording)return;
  const url=URL.createObjectURL(new Blob([recording.json()],{type:'application/json'}));
  const a=document.createElement('a');
  a.href=url;
  a.download='夜希-动捕-'+new Date().toISOString().replace(/[:.]/g,'-')+'.json';
  a.click();
  setTimeout(()=>URL.revokeObjectURL(url),30000);
  recording=null;
  controls();
}
function stop(message=idleHint,error=false){
  const old=session;
  inputFailed=error;
  session=null;
  upper?.stop();
  finishRecording();
  if(old){
    if(old.earSettings)replayEars(old.earSettings);
    clearTimeout(old.timer);
    if(old.frameId!=null)video.cancelVideoFrameCallback(old.frameId);
    old.worker?.terminate();
    old.stream?.getTracks().forEach(t=>t.stop());
    video.onended=video.onerror=null;
    video.pause();
    video.srcObject=null;
    video.removeAttribute('src');
    video.load();
    if(old.url)URL.revokeObjectURL(old.url);
  }
  if(tracker instanceof MediaPipeDrive){
    // Continue the neutral recovery without running the tracked layer twice.
    tracker=Object.assign(new FaceInput(),{pose:lastPose,time:tracker.time});
  }else tracker.center();
  drive.reset();
  controls();
  help(message,error);
}
const errors={
  NotAllowedError:'摄像头被拒绝。请检查网页授权及 Windows 相机隐私设置中的应用权限。',
  NotFoundError:'没有找到摄像头，也可以导入本地视频。',
  NotReadableError:'摄像头被占用或无法启动，请关闭占用它的程序后重试。',
  OverconstrainedError:'摄像头不可用，请重新选择设备。',
  NotSupportedError:'此输入格式无法播放，请换一个本机浏览器可播放的视频。'
};
function fail(s,e){
  if(s!==session)return;
  stop(errors[e.name]||e.message||String(e),true);
}
function startUpper(){
  if(!upper)return;
  if(session&&!session.replay&&$('#upper').checked)upper.start();
  else upper.stop();
}
async function openInput(file,acquire){
  if(session)stop();
  inputFailed=false;
  const s=session={camera:!file,playing:false,count:0,draws:0,lastVideo:-1,lastSent:-Infinity};
  controls();
  try{
    if(file?.name.toLowerCase().endsWith('.json')){
      const take=playback(await file.text());
      if(s!==session)return;
      s.replay=take;
      // The saved detail channels already include the capture-time ear
      // adjustments. Start playback with neutral controls, then restore them.
      if(rig&&take.source!=='gnm'&&take.sample(0).detail){
        s.earSettings=options();
        replayEars();
      }
      s.started=performance.now();
      controls();
      help(take.source==='gnm'?'正在回放 GNM 动作。':'正在回放录制的头部动作和表情。');
      return;
    }
    tracker=rig?new MediaPipeDrive({camera:s.camera,manualDrive:drive}):new FaceInput(s.camera);
    help(s.camera?'正在请求摄像头权限…':'正在载入视频…');
    if(s.camera){
      if(!navigator.mediaDevices?.getUserMedia)throw Error('请在本机 127.0.0.1 地址使用支持摄像头的浏览器。');
      const id=$('#devices').value;
      const stream=await acquire({audio:false,video:{
        ...(id?{deviceId:{exact:id}}:{facingMode:'user'}),
        width:{ideal:640},height:{ideal:480},frameRate:{ideal:30,max:60}
      }});
      if(s!==session){stream.getTracks().forEach(t=>t.stop());return}
      s.stream=stream;
      const track=stream.getVideoTracks()[0];
      track.onended=()=>fail(s,Error('摄像头连接已中断。'));
      listCameras(track.getSettings().deviceId).catch(()=>{});
      video.srcObject=stream;
    }else{
      video.src=s.url=URL.createObjectURL(file);
    }
    video.onended=()=>{if(s===session)stop('播放结束。')};
    video.onerror=()=>fail(s,Error('无法读取视频，请检查视频格式。'));
    startUpper();
    help('正在载入本机面捕组件…');
    s.worker=new Worker('/face-worker.mjs',{type:'module'});
    s.timer=setTimeout(()=>fail(s,Error('面捕组件启动超时，请重新开启。')),25000);
    s.worker.onerror=e=>fail(s,Error(e.message||'面捕线程无法启动。'));
    s.worker.onmessage=async({data})=>{
      if(s!==session)return;
      if(data.error)return fail(s,Error(data.error));
      if(data.ready){
        clearTimeout(s.timer);
        try{await video.play()}catch(e){fail(s,e);return}
        if(s!==session)return;
        s.playing=true;
        s.since=performance.now();
        s.face=new FrameSlot(30,time=>detect(s,time));
        if(video.requestVideoFrameCallback)watchFrames(s);
        controls();
        return;
      }
      const now=performance.now();
      s.face.done(now);
      if(now-data.time>280)return;
      if(upper&&data.anchor&&$('#upper').checked)upper.anchor={...data.anchor,ms:now};
      tracker.accept(data.observation,now);
      s.count++;
    };
  }catch(e){fail(s,e)}
}
export const importSource=file=>openInput(file);
export const startCamera=(acquire=constraints=>navigator.mediaDevices.getUserMedia(constraints))=>openInput(null,acquire);
async function detect(s,now){
  try{
    const ratio=Math.min(1,800/Math.max(video.videoWidth,video.videoHeight));
    const image=await createImageBitmap(video,ratio<1?{
      resizeWidth:Math.round(video.videoWidth*ratio),resizeHeight:Math.round(video.videoHeight*ratio)
    }:{});
    if(s!==session){image.close();return}
    s.worker.postMessage({image,time:now},[image]);
  }catch(e){fail(s,e)}
}
function feed(s,now){
  if(!video.videoWidth||video.readyState<2||now<=s.lastSent)return;
  s.lastSent=now;s.lastVideo=video.currentTime;
  s.face.offer(now);upper?.feed(now);
}
function watchFrames(s){
  s.frameId=video.requestVideoFrameCallback(now=>{
    if(s!==session)return;
    feed(s,now);
    watchFrames(s);
  });
}
function inputFrame(now){
  // Some browsers stop announcing frames when the preview is hidden.
  if(session?.playing&&video.currentTime!==session.lastVideo&&
    now-session.lastSent>=(video.requestVideoFrameCallback?95:25))feed(session,now);
  requestAnimationFrame(inputFrame);
}
function liveBody(){return session?.playing&&upper&&$('#upper').checked}
function frameCamera(){
  if(fitEdition(version)==='Fit03')presenter.showLayeredPreview(view==='full');
  // Keep physical pixel density independent of the detector switches.
  // Extra samples help preserve subpixel edges on standard-density displays.
  const ratio=Math.min(Math.max(1.5,devicePixelRatio),2560/stage.clientWidth,1800/stage.clientHeight);
  const w=Math.max(1,Math.round(stage.clientWidth*ratio)),h=Math.max(1,Math.round(stage.clientHeight*ratio));
  if(presenter.width!==w||presenter.height!==h)presenter.size(w,h);
  const [span,top,minWidth]={close:[.65,1.82,.61],half:upper&&$('#upper').checked?[1.23,1.985,1.38]:[.975,1.84,.8],full:[1.99,1.89,1.08]}[view];
  const height=Math.max(span,minWidth*h/w),cy=top-span/2;
  const c=presenter.camera;
  Object.assign(c,{top:height/2,bottom:-height/2,left:-height*w/h/2,right:height*w/h/2});
  c.position.set(0,cy,5);c.lookAt(0,cy,0);c.updateProjectionMatrix();c.updateMatrixWorld(true);
}
let drawing=false,lastActive=0;
async function render(now){
  requestAnimationFrame(render);
  if(drawing||!presenter)return;
  if(session)lastActive=now;
  if(!dirty&&!session&&!manual&&now-lastActive>1400)return;
  if(!dirty&&now-frameTime<1000/(liveBody()?30:60)-1)return;
  drawing=true;
  try{
    if(dirty){frameCamera();dirty=false}
    const dt=Math.max(0,Math.min((now-frameTime)/1000,.075));
    frameTime=now;renderTime+=dt;
    let pose,ended=false;
    const replay=session?.replay,measured=tracker instanceof MediaPipeDrive;
    if(replay){
      const ms=now-session.started;
      pose=replay.sample(ms);
      tracker.pose=pose;tracker.time=now;
      ended=ms>=replay.duration;
    }else if(measured){
      pose=tracker.sample(now,{...options(),manual,auto:$('#follow').checked});
    }else{
      pose=session?tracker.sample(now,options()):now-lastActive>900?resting():tracker.sample(now);
    }
    const recordedBody=replay?pose.upper:null;
    if(rig&&!measured){
      const {strength,earGain,earL,earR}=options();
      const recorded=replay&&replay.source!=='gnm';
      const auto=$('#follow').checked&&!recorded;
      pose=drive.apply(now,pose,{manual,live:!!session,auto,amount:strength,earGain,earL,earR});
    }
    const body=upper&&$('#upper').checked?(replay?recordedBody:upper.sample(now)):null;
    if(replay)upper?.indicators(body);
    pose={...pose,upper:body};
    lastPose=pose;
    if(ended)stop('动作回放结束。');
    if(recording){
      recording.push(now,pose);
      $('#record span').textContent='停止并保存  '+(recording.elapsed/1000).toFixed(1)+' 秒';
    }
    status(now);
    // A constant ready pose avoids double-counting the idle clip's glances and turns.
    // The normal neck, ears, fitted hair and outfit solvers still run after this layer.
    const f=portraitFrame(pose,renderTime);
    f.upper=body;
    await presenter.drawPose(f,{realtime:true,simulationOnly:!!rig});
    if(rig){rig(pose);presenter.drawCharacter()}
    if(session?.playing)session.draws++;
    $('#loading').hidden=true;
    $('#readout').hidden=false;
  }catch(e){
    presenter=null;
    stop('实时渲染失败，请刷新页面。',true);
    $('#loading').hidden=false;
    $('#loading').textContent=e.message;
  }finally{drawing=false}
}

async function init(){
  const active=await (await fetch('/api/studio')).json();
  if(active.adapter!=='nyxie'||!active.synchronized)throw Error('请用已同步的夜希版本启动演播室。');
  version=active.version;
  const fit=fitEdition(version);
  $('#role').textContent=active.label+' · '+version;
  // Keep the character's authored collisions and hair springs. Full-body
  // feedback is enabled by frameCamera only when the skirt is in view.
  const p=await Presenter.open(canvas,720,720,e=>{
    if(e.total)$('#loading').textContent=e.loaded===e.total?'正在准备角色材质…':'载入角色  '+Math.round(100*e.loaded/e.total)+'%';
  },{defaultStyle:active.defaultStyle,defaultEffects:active.defaultEffects,contactProfile:'authored',
    captureOnly:!!fit,
    prepareMaterials:actor=>{if(fit)rig=expressionRig(actor)}
  });
  p.motion={code:'idle',frames:120,fps:24};
  p.meshContacts?.preparePreview();
  if(fit){
    if(rig)setupMoods();
    if(upperRig(p.actor)){
      upper=new UpperCapture(video,()=>$('#mirror').checked);
      $('#upper-controls').hidden=false;
    }else $('#upper').checked=false;
  }else{
    $('#upper').checked=false;
  }
  presenter=p;
  controls();
  listCameras().catch(()=>{});
  new ResizeObserver(()=>{dirty=true}).observe(stage);
  requestAnimationFrame(render);
  requestAnimationFrame(inputFrame);
  return p;
}
$('#start').onclick=()=>session?stop():startCamera();
$('#file').onclick=()=>$('#pick').click();
$('#pick').onchange=e=>{
  const file=e.target.files[0];
  e.target.value='';
  if(file)importSource(file);
};
$('#record').onclick=()=>{
  if(recording){finishRecording();return}
  recording=captureTake(version);
  recording.push(performance.now(),lastPose);
  controls();
};
$('#center').onclick=()=>{tracker.center();help(cameraHint)};
$('#preview').onchange=$('#mirror').onchange=syncPreview;
$('#upper').onchange=()=>{
  if(!session?.replay)startUpper();
  if(upper&&!$('#upper').checked)upper.indicators();
  if(session?.playing)$('#readout').dataset.state='';
  touch();
};
for(const el of sliders)el.oninput=()=>{el.nextElementSibling.value=el.value+'%';touch()};
$('#reset').onclick=()=>{
  for(const el of sliders){el.value=el.defaultValue;el.oninput()}
  $('#follow').checked=true;choose('');
  $('#mirror').checked=true;syncPreview();
};
for(const button of document.querySelectorAll('[data-view]'))button.onclick=()=>{
  view=button.dataset.view;
  for(const option of button.parentElement.children)option.setAttribute('aria-pressed',String(option===button));
  dirty=true;
};
$('#expand').onclick=async()=>{
  try{if(document.fullscreenElement)await document.exitFullscreen();else await stage.requestFullscreen()}
  catch{help('当前浏览器不支持全屏。',true)}
};
window.addEventListener('pagehide',()=>stop());
window.addEventListener('beforeunload',e=>{
  if(recording){e.preventDefault();e.returnValue=true}
});
export const ready=init();
ready.catch(e=>{$('#loading').textContent=e.message});
