import {Presenter} from './presenter.mjs';
import {encode,VoiceClock} from './clock.mjs';
const post=(name,data)=>fetch('/worker/'+name,{method:'POST',body:data instanceof Blob?data:JSON.stringify(data)});
async function start(){
 const cmd=await (await fetch('/worker/request')).json();
 const canvas=document.querySelector('canvas');
 const t0=performance.now();
 const p=await Presenter.open(canvas,...cmd.size);
 await p.load(cmd.id);
 Object.assign(p.options,cmd.options);await p.board.prepare(p.options.interaction);p.direct(p.options);
 const {timeline:t,actor:a}=p;
 const report={model:a.data.look.id,gpu:p.gpu,load:Math.round(performance.now()-t0),actionCount:a.catalog.length,collision:a.collision,balls:a.contacts.balls.length,cloth:a.cloth.cells.length};
 if(cmd.action)p.solo(cmd.action);
 p.draw(0);p.gl.finish();
 report.triangles=p.renderer.info.render.triangles;
 report.drawCalls=p.renderer.info.render.calls;
 report.ready=Math.round(performance.now()-t0);
 await post('progress',report);
 if(cmd.check){
   const tested=[];
   for(const item of a.catalog){
     p.solo(item.code);
     const at=Math.min(item.frames-1,Math.max(0,(item.peak??p.library.peaks[item.code]??Math.round(item.frames/2))-1));
     const start=cmd.continuous?0:at,end=cmd.continuous?item.frames:at+1;
     let overlapMm=0,worstFrame=at+1,clothMM=0;
     for(let i=start;i<end;i++){
       p.draw(i/item.fps,{simulationOnly:i!==at});
       if(!a.bones.every(b=>b.matrixWorld.elements.every(Number.isFinite)))throw Error('骨骼数值异常 '+item.code);
       const contact=a.contacts.last?.afterMM??0;
       if(!Number.isFinite(contact))throw Error('碰撞数值异常 '+item.code);
       if(contact>overlapMm){overlapMm=contact;worstFrame=i+1}
       if(cmd.continuous)for(const c of a.cloth.cells){
         const d=c.x.length()/a.scale;
         if(!Number.isFinite(d)||d>c.max+1e-6)throw Error('衣装摆幅异常 '+item.code+' / '+c.name);
         clothMM=Math.max(clothMM,d*1000)
       }
     }
     tested.push({code:item.code,frame:at+1,overlapMm,...cmd.continuous&&{frames:end,worstFrame,clothMM}});
     if(cmd.continuous&&tested.length%8===0)await post('progress',{checked:tested.length});
   }
   p.gl.finish();p.solo(null);
   if(new Set(tested.map(x=>x.code)).size!==Object.keys(p.library.clips).length)throw Error('动作数量与登记库不符');
   report.checked=tested;
   if(cmd.continuous)report.motion={frames:tested.reduce((n,v)=>n+v.frames,0),
     peakOverlapMM:Math.max(...tested.map(v=>v.overlapMm)),peakDrapeMM:Math.max(...tested.map(v=>v.clothMM))};
 }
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
   let n=0,last=-1,worst=0,peak=0,stall=0;
   const seen=new Set();
   await new Promise((ok,fail)=>{
     function tick(){
       try{
        const time=clock.time;
        const s=p.draw(time);
        if(last>=0&&time>.15)stall=Math.max(stall,time-last);
        worst=Math.max(worst,Math.abs(time-Math.min((s.frame-1)/t.fps,time)));
        peak=Math.max(peak,a.contacts.last.afterMM);
        if(time>=.15)n++;
        seen.add(s.shot.at);last=time;
        if(time>=Math.min(cmd.benchmark,t.duration))ok();else requestAnimationFrame(tick)
       }catch(e){fail(e)}
     }
     requestAnimationFrame(tick)
   });
   clock.pause();p.gl.finish();
   const freeze=clock.time;
   await new Promise(ok=>setTimeout(ok,65));
   if(clock.time!==freeze)throw Error('暂停时钟仍行进');
   const elapsed=(performance.now()-start-65)/1000;
   report.playback={fps:+(n/(elapsed-.15)).toFixed(1),seconds:+elapsed.toFixed(3),frames:n,shotStarts:[...seen],maxDrawGapMs:Math.round(stall*1e3),peakOverlapMM:+peak.toFixed(3),end:freeze};
   await clock.ctx.close();
   await post('progress',report.playback);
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

