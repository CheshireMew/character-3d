import {UpperMotion,stride} from './upper-motion.mjs';

import {FrameSlot} from './live-motion.mjs';

// Keep the torso and finger detectors independent, including on cold start.
export class UpperCapture{
 constructor(video,mirror){
   this.video=video;this.mirror=mirror;this.motion=new UpperMotion();
   this.status=document.querySelector('#body-status');
   this.hint=document.querySelector('#body-help');
   this.canvas=document.querySelector('#skeleton');
   this.ctx=this.canvas.getContext('2d');
 }
 note(message){
   this.hint.textContent=message;this.hint.hidden=!message;
 }
 indicators(row){
   const values=row?[row[3]>.35||row[3+stride]>.35,row[10]>.35,row[10+stride]>.35]:[];
   for(const [i,el] of [...this.status.children].entries())el.classList.toggle('on',!!values[i]);
 }
 stop(){
   for(const task of this.tasks??[]){clearTimeout(task.timer);task.worker?.terminate()}
   this.tasks=null;this.ready=false;
   this.motion.reset();this.indicators();this.note('');
   this.canvas.hidden=true;this.overlay=null;this.anchor=null;
 }
 start(){
   this.stop();
   const tasks=this.tasks=[{part:'pose'},{part:'hands'}];
   const sync=()=>{
     this.ready=tasks.some(t=>t.ready);
     this.note(tasks.some(t=>!t.warm&&!t.failed)?'正在准备手臂与手指识别…':
       !this.ready?'上半身识别未能启动，面捕仍可使用。重新勾选可重试。':
       tasks[1].failed?'手指识别不可用，手臂仍可跟随。':
       tasks[0].failed?'身体识别不可用，手肘位置将按手腕估算。':'');
   };
   for(const task of tasks){
     task.frames=0;
     task.slot=new FrameSlot(task.part==='pose'?24:30,now=>this.dispatch(task,now));
     task.fail=error=>{
       if(tasks!==this.tasks||task.failed)return;
       console.warn('动捕组件 '+task.part,error);
       clearTimeout(task.timer);task.worker?.terminate();
       task.failed=true;task.ready=false;task.data=null;sync();
     };
     try{
       const worker=task.worker=new Worker('/upper-worker.mjs?part='+task.part,{type:'module'});
       task.timer=setTimeout(()=>task.fail('启动超时'),30000);
       worker.onerror=e=>task.fail(e.message);
       worker.onmessage=({data})=>{
         if(tasks!==this.tasks||task.failed)return;
         clearTimeout(task.timer);
         if(data.error){task.fail(data.error);return}
         if(data.ready){task.ready=true;sync();return}
         if(!task.warm){task.warm=true;sync()}
         this.finish(task,data);
       };
     }catch(e){task.fail(e.message)}
   }
   sync();
 }
 finish(task,data){
   const now=performance.now();
   task.slot.done(now);
   // Never drive a gesture from a frame left over from shader compilation.
   if(now-data.time>280)return;
   task.frames++;
   task.data=data;
   const [body]=this.tasks;
   const fresh=t=>t.data&&Math.abs(t.data.time-data.time)<135;
   const input={...(fresh(body)?body.data:{}),palms:data.palms??[],
     aspect:data.aspect,part:task.part};
   if(this.anchor&&now-this.anchor.ms<320)input.anchor=this.anchor;
   this.motion.accept(input,now,this.mirror());
   if(!this.overlay||now-this.overlay>=30){
     this.overlay=now;
     this.draw({...input,palms:now-this.motion.handTime<135?this.motion.accepted:[]});
   }
 }
 feed(now){
   if(!this.ready)return;
   for(const task of this.tasks)if(task.ready)task.slot.offer(now);
 }
 async dispatch(task,time){
   const v=this.video;
   try{
     const r=Math.min(1,672/Math.max(v.videoWidth,v.videoHeight));
     const opts=r<1?{resizeWidth:Math.round(r*v.videoWidth),resizeHeight:Math.round(r*v.videoHeight)}:{};
     const image=await createImageBitmap(v,opts);
     if(!this.tasks?.includes(task)||!task.ready){image.close();return}
     task.timer=setTimeout(()=>task.fail('识别超时'),task.warm?8000:35000);
     task.worker.postMessage({image,time},[image]);
   }catch(e){task.fail(e.message)}
 }
 sample(now){
   if(!this.ready)return;
   if(now-this.overlay>350)this.canvas.hidden=true;
   const row=this.motion.sample(now);
   this.indicators(row);
   return row;
 }
 draw({aspect,points=[],palms}){
   const c=this.canvas,g=this.ctx;
   if(this.video.hidden){c.hidden=true;return}
   c.hidden=false;c.style.transform=this.video.style.transform;
   const W=640,H=Math.round(W/aspect);
   if(c.width!==W||c.height!==H){c.width=W;c.height=H}
   g.clearRect(0,0,W,H);g.lineCap='round';g.lineJoin='round';
   function draw(p,chains,color,size,body=false){
     g.strokeStyle=color;g.lineWidth=size;g.beginPath();
     for(const chain of chains){
       let skip=true;
       for(const i of chain){
         const a=p[i];if(!a||body&&(a.visibility??1)<.45){skip=true;continue}
         if(skip)g.moveTo(a.x*W,a.y*H);else g.lineTo(a.x*W,a.y*H);
         skip=false;
       }
     }
     g.stroke();
   }
   draw(points,[[15,13,11,12,14,16]],'#90f4ed',4,true);
   for(const hand of palms)draw(hand.points,[[0,1,2,3,4],[0,5,6,7,8],[5,9,10,11,12],[9,13,14,15,16],[13,17,18,19,20],[0,17]],'#ffe195',3);
 }
}
