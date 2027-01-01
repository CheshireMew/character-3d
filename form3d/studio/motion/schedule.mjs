// Submit independent jobs early and join before the very same frame is drawn.
// The synchronous path remains available for seeks, unsupported workers and failures.
export class KernelTask{
  constructor({kernel,bindings,args,inSlot=0,outSlot=3}){
    this.completed=0;this.failures=0;
    const buffers=bindings.map(([i,v])=>[i,new Uint8Array(v.buffer,v.byteOffset,v.byteLength)]);
    try{
      const w=this.worker=new Worker(new URL('./solver-worker.mjs',import.meta.url),{type:'module'});
      w.onmessage=({data})=>{
        if(data.error)return this.fail(data.error);
        if(data.ready){this.ready=true;return}
        const done=this.pending;
        if(!done)return;
        this.packet=data.packet;this.completed++;
        this.work=data.work;
        this.end(new Float32Array(this.packet,0,this.length));
      };
      w.onerror=e=>{e.preventDefault();this.fail(e.message)};
      w.onmessageerror=()=>this.fail('worker message');
      w.postMessage({kernel,bindings:buffers,args,inSlot,outSlot});
    }catch(e){this.fail(e)}
  }
  end(value){
    clearTimeout(this.timer);
    const resolve=this.pending;this.pending=null;resolve?.(value)
  }
  run(input,length){
    if(!this.ready||this.pending)return null;
    this.length=length;
    const bytes=input.byteLength,packet=this.packet??new ArrayBuffer(Math.max(bytes,length*4));
    new Uint8Array(packet,0,bytes).set(new Uint8Array(input.buffer,input.byteOffset,bytes));
    this.packet=null;
    return new Promise(resolve=>{
      this.pending=resolve;
      this.timer=setTimeout(()=>this.fail('solver timeout'),1000);
      try{this.worker.postMessage({packet,bytes,length:length*4},[packet])}
      catch(e){this.fail(e)}
    })
  }
  fail(error){this.failures++;console.warn('Motion worker fallback',error);this.dispose()}
  dispose(){this.ready=false;this.worker?.terminate();this.worker=null;this.end(null)}
}

export class MotionSchedule{
  constructor(){this.jobs=new Set();this.generation=0;this.closed=false}
  bind(spec){
    if(typeof Worker==='undefined'||this.closed)return null;
    const job=new KernelTask(spec);this.jobs.add(job);return job
  }
  begin(parallel,timing){
    const id=++this.generation;
    if(timing)timing.kernel=timing.dispatch=0;
    if(!parallel||this.closed)return null;
    let index=0;
    const take=this.take,list=[],valid=()=>id===this.generation;
    return {
      submit:(job,state,length,apply,local)=>{
        const start=timing?performance.now():0;
        const slot=index++,saved=take?.task(slot,length);
        if(saved){apply(saved);return}
        const pending=job?.run(state,length);
        if(!pending){
          const values=local();
          if(take&&values)list.push(take.record(slot,values));
          if(timing)timing.kernel+=performance.now()-start;
          return
        }
        list.push(pending.then(values=>{
          if(!valid())return;
          if(timing){
            const work=values?job.work:0;
            timing.kernel+=work;
            timing.dispatch+=Math.max(0,performance.now()-start-work)
          }
          if(values)apply(values);else values=local();
          if(take&&values)return take.record(slot,values)
        }))
      },
      finish:async render=>{await Promise.all(list);if(valid())return render()}
    }
  }
  stats(){return [...this.jobs].map(({completed,failures})=>({completed,failures}))}
  dispose(){this.generation++;this.closed=true;for(const job of this.jobs)job.dispose();this.jobs.clear()}
}
