import {Presenter} from './presenter.mjs';
import {encode,VoiceClock} from './clock.mjs';
import {liveMeter} from './recording.mjs';
import {checkMotion} from './motion/check.mjs';
const post=(name,data)=>fetch('/worker/'+name,{method:'POST',body:data instanceof Blob?data:JSON.stringify(data)});
async function start(){
 const cmd=await (await fetch('/worker/request')).json();
 if(cmd.turn){
   const {renderTurn}=await import('./turn.mjs');
   return post('done',await renderTurn(cmd,post))
 }
 const canvas=document.querySelector('canvas');
 const t0=performance.now();
 const p=await Presenter.open(canvas,...cmd.size,undefined,{contactProfile:cmd.contactProfile,defaultStyle:cmd.options.style});
 if(cmd.dressing){
   const {dressActor}=await import('./dressing.mjs');
   await dressActor(p.actor,cmd.dressing)
 }
 if(cmd.meshMode&&cmd.meshMode!=='off'&&!p.meshContacts)throw Error('当前角色未配置可检查的衣层');
 if(p.meshContacts){
   p.meshContacts.backend=cmd.backend;
   if(cmd.meshMode)p.meshContacts.mode=cmd.meshMode;
   if(cmd.strainMM)p.meshContacts.strainMM=cmd.strainMM;
   if(cmd.bend)p.meshContacts.configureBend(cmd.bend);
   if(cmd.drape)p.meshContacts.configureDrape(cmd.drape);
   p.meshContacts.verify=!!cmd.check
 }
 if(cmd.benchmark)p.meshContacts?.preparePreview?.();
 await p.load(cmd.id);
 Object.assign(p.options,cmd.options);await p.board.prepare(p.options.interaction);p.direct(p.options);
 const {timeline:t,actor:a}=p;
 if(a.groundMotion&&cmd.ground)a.groundMotion.enabled=cmd.ground==='auto';
 const report={model:a.data.look.id,style:p.options.style,gpu:p.gpu,load:Math.round(performance.now()-t0),actionCount:a.catalog.length,collision:a.collision,balls:a.contacts.balls.length,cloth:a.cloth.cells.length};
 report.contactProfile=cmd.contactProfile;
 Object.assign(report,{whiteBorder:p.options.whiteBorder,withoutFit:p.options.withoutFit,hd:a.data.atelier?.hd??null});
 report.meshContacts=p.meshContacts?.mode??null;
 if(cmd.action)p.solo(cmd.action);
 if(cmd.check)report.simulationOnly=true;
 else{
   p.draw(0);p.gl.finish();
   report.triangles=p.renderer.info.render.triangles;
   report.drawCalls=p.renderer.info.render.calls
 }
 report.ready=Math.round(performance.now()-t0);
 await post('progress',report);
 if(cmd.check)Object.assign(report,await checkMotion(p,cmd,progress=>post('progress',progress)));
 if(cmd.frames){
   let previous=0;
   for(const frame of cmd.frames){
     if(p.motion&&frame>p.motion.frames)throw Error('帧号超出所选动作');
     if(cmd.continuous){
       if(frame<=previous)throw Error('连续预览请按递增顺序选择帧');
       for(let i=previous;i<frame-1;i++)p.draw(i/(p.motion?.fps||t.fps),{...cmd.options,simulationOnly:true});
       previous=frame;
     }
     const f=p.draw((frame-1)/(p.motion?.fps||t.fps),cmd.options);
     const blob=await new Promise(ok=>canvas.toBlob(ok,'image/png'));
     await post('image/'+frame,blob);
     await post('progress',{frame,emotion:f.cue?.mood,clip:f.code,view:f.shot.view,aim:f.aim&&[f.aim.hand,f.aim.target,f.aim.distance],mouth:f.face?.Jaw_Open,contact:a.contacts.last?.afterMM})
   }
 }
 if(cmd.benchmark){
   const clock=new VoiceClock();
   await clock.load(cmd.id,t.duration);
   await clock.seek(t.duration*.5);p.draw(clock.time);
   if(Math.abs(p.current.frame-t.duration*t.fps*.5-1)>.001)throw Error('定位未同步');
   await clock.seek(0);await clock.play();
   const start=performance.now();
   let peak=0;
   const meter=liveMeter(cmd.trace);
   const seen=new Set();
   await new Promise((ok,fail)=>{
     async function tick(){
       try{
        const time=clock.time;
        const s=await p.drawAsync(time,{realtime:true});
        peak=Math.max(peak,a.contacts.last.afterMM);
        meter.add(time,s.code??s.shot.at,p.meshContacts);
        seen.add(s.shot.at);
        if(time>=Math.min(cmd.benchmark,t.duration))ok();else requestAnimationFrame(tick)
       }catch(e){fail(e)}
     }
     requestAnimationFrame(tick)
   });
   const elapsed=(performance.now()-start)/1000;
   clock.pause();p.gl.finish();
   const freeze=clock.time;
   await new Promise(ok=>setTimeout(ok,65));
   if(clock.time!==freeze)throw Error('暂停时钟仍行进');
   const metrics=meter.finish(p.meshContacts);
   report.playback={...metrics,seconds:+elapsed.toFixed(3),shotStarts:[...seen],maxDrawGapMs:metrics.maxGapMs,peakOverlapMM:+peak.toFixed(3),end:freeze};
   await clock.ctx.close();
   await post('progress',{...report.playback,rows:undefined});
 }
 if(cmd.format){
   let peak=0,at=0,pointFrames=0,limitedFrames=0,maxGap=0,worstFrame=0;
   report.encode=await encode(p,cmd,(n,total)=>{
     if(a.collision&&a.contacts.last.afterMM>peak){peak=a.contacts.last.afterMM;at=n}
     const aim=p.current.aim;
     if(aim?.hold&&aim.reach>.9999&&Number.isFinite(aim.distance)){
       pointFrames++;if(aim.limited)limitedFrames++;
       if(aim.distance>maxGap){maxGap=aim.distance;worstFrame=n}
     }
     if(n%60===0||n===total)post('progress',{n,total})
   });
   if(pointFrames)Object.assign(report.encode,{pointFrames,limitedFrames,maxGapPx:+maxGap.toFixed(3),worstFrame});
   if(a.collision)Object.assign(report.encode,{peakOverlapMM:+peak.toFixed(3),peakFrame:at||null})
 }
 report.elapsed=+(performance.now()*.001-t0*.001).toFixed(2);
 p.dispose();await post('done',report)
}
start().catch(e=>post('fail',String(e.stack||e)));
