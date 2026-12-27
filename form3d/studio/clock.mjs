// AudioContext time drives video even when the tab drops a display frame.
export class VoiceClock {
  constructor(){this.offset=0;this.node=null;this.factor=1;this.pending=0;this.silent=false}
  async load(id,duration){
    this.pause();this.offset=0;this.duration=duration;
    if(!this.ctx)this.ctx=new AudioContext({sampleRate:48000,latencyHint:'interactive'});
    const res=await fetch('/api/voice/'+encodeURIComponent(id));
    if(!res.ok)throw Error('找不到表演配音');
    const buffer=await this.ctx.decodeAudioData(await res.arrayBuffer());
    if(Math.abs(buffer.duration-duration)>.05)throw Error('配音与表情时长不符');
    this.buffer=buffer;this.silent=false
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
async function post(path,body){
  const res=await fetch(path,{method:'POST',body:body instanceof Uint8Array?body:JSON.stringify(body??{})});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'导出请求失败');
  return data
}
export async function encode(stage,spec,onprogress=()=>{},signal){
  const input={...spec,id:stage.id,options:{...stage.options,...spec.options}};
  if(stage.motion)throw Error('请返回有声表演再导出');
  const job=await post('/api/export',input);
  const root='/api/export/'+job.key+'/';
  const width=stage.width,height=stage.height,time=stage.time;
  try{
    stage.size(...job.size);
    const buffers=[0,1].map(()=>new Uint8Array(stage.width*stage.height*4));
    let prev;
    for(let i=0;i<job.count;i++){
      if(signal?.aborted)throw Error('导出已停止');
      stage.draw(i/job.fps,job.options);
      const bytes=stage.pixels(buffers[i%2]);
      if(prev)await prev;
      prev=post(root+i,bytes);
      prev.catch(()=>{});
      onprogress(i+1,job.count);
    }
    await prev;
    return await post(root+'finish')
  }catch(e){
    await post(root+'cancel').catch(()=>{});throw e
  }finally{
    stage.size(width,height);stage.draw(time)
  }
}

