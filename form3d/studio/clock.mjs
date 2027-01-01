import {PhysicsTake,attachTake} from './motion/physics-take.mjs';
import {reelPlan} from './recording.mjs';
// AudioContext time drives video even when the tab drops a display frame.
export class VoiceClock {
  constructor(){this.offset=0;this.node=null;this.factor=1;this.pending=0;this.silent=false}
  async load(id,duration){
    this.pause();
    if(!this.ctx)this.ctx=new AudioContext({sampleRate:48000,latencyHint:'interactive'});
    const res=await fetch('/api/voice/'+encodeURIComponent(id));
    if(!res.ok)throw Error('找不到表演配音');
    const buffer=await this.ctx.decodeAudioData(await res.arrayBuffer());
    if(Math.abs(buffer.duration-duration)>.05)throw Error('配音与表情时长不符');
    this.offset=0;this.duration=duration;this.buffer=buffer;this.silent=false
  }
  setSolo(duration){
    this.pause();this.offset=0;this.duration=duration;this.silent=true
  }
  get running(){return !!this.node}
  get time(){
    if(!this.running)return this.offset;
    const when=this.silent?performance.now()*.001:this.ctx.currentTime;
    return Math.min(this.duration,this.offset+Math.max(0,when-this.began)*this.factor)
  }
  async play(){
    if(this.node)return;
    if(this.offset>=this.duration-1e-5)this.offset=0;
    const ticket=++this.pending;
    if(this.silent){this.began=performance.now()*.001;this.node={stop(){}};return}
    await this.ctx.resume();
    if(ticket!==this.pending)return;
    const src=this.ctx.createBufferSource();
    src.buffer=this.buffer;src.playbackRate.value=this.factor;
    src.connect(this.ctx.destination);
    this.began=this.ctx.currentTime;
    src.start(this.began,this.offset);
    this.node=src
  }
  pause(){
    this.pending++;
    this.offset=this.time;
    this.node?.stop();this.node?.disconnect?.();this.node=null;
  }
  seek(t){
    const go=this.running;this.pause();this.offset=Math.max(0,Math.min(t,this.duration));
    if(go&&this.offset<this.duration)return this.play()
  }
  rate(v){const go=this.running;this.pause();this.factor=v;if(go)return this.play()}
}
export async function post(path,body){
  const res=await fetch(path,{method:'POST',body:body instanceof Uint8Array?body:JSON.stringify(body??{})});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'导出请求失败');
  return data
}
// Once the server publishes a verified film, its receipt is authoritative.
async function finishFilm(root,take,signal){
  if(signal?.aborted)throw Error('导出已停止');
  const result=await post(root+'finish');
  try{return {...result,physics:await take.finish()}}
  catch(error){
    return {...result,physics:{...take.summary(),cacheWarning:error.message||String(error)}}
  }
}

export async function encode(stage,spec,onprogress=()=>{},signal){
  const input={...spec,id:stage.id,directionVersion:stage.performance?.directionVersion,options:{...stage.options,...spec.options}};
  if(stage.motion)throw Error('请返回有声表演再导出');
  const reel=spec.reel?reelPlan(stage,spec.reel,spec.actions):null;
  if(reel)input.reelFrames=reel.count;
  const job=await post('/api/export',input);
  const root='/api/export/'+job.key+'/';
  const width=stage.width,height=stage.height,time=stage.time,index=stage.index;
  let detach;
  try{
    const take=new PhysicsTake(spec,job);
    stage.size(...job.size);
    detach=attachTake(stage,take);
    const start=performance.now();
    await take.open(stage,job,reel?.cuts);
    const draw=async n=>{
      await take.start(n);
      const t=reel?reel.seek(n):n/job.fps;
      const options=job.bakeOnly?{...job.options,simulationOnly:true}:job.options;
      return stage.drawAsync?stage.drawAsync(t,options):stage.draw(t,options)
    };
    if(job.bakeOnly){
      for(let i=0;i<job.count;i++){
        if(signal?.aborted)throw Error('烘焙已停止');
        await draw(i);onprogress(i+1,job.count)
      }
      return {frames:job.count,seconds:(performance.now()-start)/1000,physics:await take.finish(),files:[],
        width:job.size[0],height:job.size[1],duration:job.count/job.fps,...(reel?{cuts:reel.cuts}:{})}
    }
    if(job.format==='capture60'){
      const {capture}=await import('./capture.mjs');
      stage.timing={};
      const timing=await capture({
        canvas:stage.renderer.domElement,count:job.count,fps:job.fps,background:job.background,signal,
        draw,
        trace:spec.trace,
        profile:(begin,end)=>({
          action:stage.current?.code??stage.clips?.[stage.index]?.name??String(stage.index??stage.id),
          sourceSeconds:stage.time,pose:stage.timing.submit-begin,render:end-stage.timing.submit,
          motion:stage.timing.motionEnd-stage.timing.motionStart,setup:stage.timing.motionStart-begin,
          appearance:stage.timing.ready-stage.timing.motionEnd,join:stage.timing.submit-stage.timing.ready,
          ...(stage.timing.rigEnd!=null?{
            rig:stage.timing.rigEnd-stage.timing.motionStart,
            contacts:stage.timing.contactEnd-stage.timing.rigEnd,
            cloth:stage.timing.clothEnd-stage.timing.contactEnd,
            skin:stage.timing.motionEnd-stage.timing.clothEnd,
            garment:stage.timing.groundEnd-stage.timing.motionEnd,
            detail:stage.timing.ready-stage.timing.groundEnd,
            workers:stage.timing.joinEnd-stage.timing.ready,
            kernel:stage.timing.kernel,dispatch:stage.timing.dispatch,
            liveFit:stage.timing.fitEnd-stage.timing.joinEnd,
            meshContacts:stage.timing.submit-stage.timing.fitEnd
          }:{})
        }),
        destination:root,onprogress
      });
      const finish=performance.now(),result=await finishFilm(root,take,signal);
      return {...result,...(reel?{cuts:reel.cuts}:{}),capture:{...timing,finalizeMs:performance.now()-finish}}
    }
    const buffers=[0,1].map(()=>new Uint8Array(stage.width*stage.height*4));
    let prev;
    for(let i=0;i<job.count;i++){
      if(signal?.aborted)throw Error('导出已停止');
      await draw(i);
      const bytes=stage.pixels(buffers[i%2]);
      if(prev)await prev;
      prev=post(root+i,bytes);
      prev.catch(()=>{});
      onprogress(i+1,job.count);
    }
    await prev;
    return await finishFilm(root,take,signal)
  }catch(e){
    if(job.key)await post(root+'cancel').catch(()=>{});throw e
  }finally{
    detach?.();
    stage.timing=null;
    if(reel){
      if(stage.actor)stage.solo(null);
      else stage.select(index)
    }
    stage.size(width,height);stage.draw(time)
  }
}
