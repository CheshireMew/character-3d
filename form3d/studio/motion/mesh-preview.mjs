// The renderer never queues a sequence of obsolete poses. One exact sample
// is in flight at a time. Between samples transport the last accepted field
// in material coordinates, with a bounded response to newly arrived results.
function description(solver){
  const nodes=solver.nodes.map(n=>{
    const rest=new Float32Array(3*n.count);
    for(let i=0;i<n.count;i++)for(let j=0;j<3;j++)rest[i*3+j]=n.attr.getComponent(i,j);
    const {name,count,groups,active,ids,f,closed,sign,limit}=n;
    return {name,count,groups,active,ids,f,closed,sign,limit,rest,join:n.join,
      options:{pinned:n.options.pinned,dampRefinement:n.options.dampRefinement},targets:[],relief:[]}
  });
  const byNode=new Map(solver.nodes.map((n,i)=>[n,nodes[i]]));
  const pairs=solver.pairs.map(({item,base,side,self,gapMM})=>{
    const r={item:byNode.get(item),base:byNode.get(base),side,self,gapMM};
    r.item.targets.push(r);return r
  });
  const id=new Map(solver.pairs.map((r,i)=>[r,i]));
  for(const n of solver.nodes)for(const r of n.relief){
    byNode.get(n).relief.push({item:byNode.get(n),base:byNode.get(r.base),side:r.side,
      gapMM:r.gapMM,auto:r.auto,forward:pairs[id.get(r.forward)]})
  }
  return {nodes,pairs,settings:solver.settings,backend:solver.backend}
}

const origin=[0,0,0];
export class MeshPreview {
  constructor(solver){
    this.solver=solver;this.epoch=0;this.completed=0;
    const worker=this.worker=new Worker(new URL('./mesh-worker.mjs',import.meta.url),{type:'module'});
    worker.onerror=e=>{this.fail(e.message||'接触线程无法启动')};
    worker.onmessage=({data})=>{
      if(data.error){this.fail(data.error);return}
      this.busy=false;
      if(data.epoch===this.epoch&&!this.failed){
        this.accept(data.time,data.shift,data.pose,data.output,data.report);
        this.completed++
      }
      this.pose=data.pose;this.output=data.output
    };
    // Transfer only the fresh rest-position copies. Topology remains owned
    // by the foreground solver for discontinuities and offline checks.
    const data=description(solver);
    worker.postMessage(data,data.nodes.map(n=>n.rest.buffer));
    this.first=solver.nodes.find(n=>n.targets.length).at
    this.pose=new Float32Array(solver.positions.length);
    this.output=new Float32Array(solver.positions.length)
  }
  fail(error){this.failed=String(error);this.dispose();console.warn('接触预览已切回逐帧计算',error)}
  reset(){this.epoch++;this.last=null;this.sample=null}
  dispose(){this.reset();this.worker.terminate()}
  accept(time,shift,positions,offset,report){
    const s=this.solver;
    s.source.set(positions);s.solution.set(offset);
    this.sample={time,shift,report}
  }
  // While an exact sample is in flight we only read the movable surfaces.
  // A new sample or a discontinuity always requires the full posed character.
  cut({clip,time,reset}){
    return reset||!this.sample||!this.last||clip!==this.last.clip||
      time<this.last.time||time-this.last.time>.35
  }
  firstNeeded(frame){return this.busy&&!this.cut(frame)?this.first:0}
  step(frame,saved=false){
    const s=this.solver,{f,positions,source,solution}=s;
    const {time,clip,shift=origin}=frame;
    if(!this.last&&s.previous?.clip===clip&&s.previous){
      this.last=s.previous;
      this.sample={time:s.previous.time,shift:s.previous.shift??origin}
    }
    const dt=this.last?time-this.last.time:0;
    if(this.cut(frame)){
      this.reset();
      source.set(positions);
      const report=s.solve({...frame,reset:true});
      this.accept(time,shift,source,s.delta,report);
      this.last={time,clip};
      return report
    }
    this.last={time,clip};
    if(!this.busy&&time>this.sample.time){
      const {pose,output,epoch}=this;
      pose.set(positions);this.busy=true;
      this.worker.postMessage({pose,output,time,shift,epoch},[pose.buffer,output.buffer])
    }
    const ref=this.sample.shift;
    for(;;){
      f.previewBegin(this.first,s.N,solution.byteOffset,this.indexed!==this.sample,saved);
      this.indexed=this.sample;
      for(const n of s.nodes)if(n.targets.length){
        const a=n.at,b=a+n.count;
        if(f.preview(a,b,source.byteOffset,solution.byteOffset,shift[0]-ref[0],shift[1]-ref[1],shift[2]-ref[2],
          dt,n.limit/1000))f.previewGuard(a,b,n.face,n.face+n.f.length/3)
      }
      if(s.stitches.length)s.reconcile(new Set(s.nodes),0,0,f.previewGuard);
      if(!s.packed||!f.retryPose(this.first,s.N))break;
      s.packed=false;
      s.capture.full(this.first);
      if(!f.finitePositions(this.first,s.N,true))throw Error('接触顶点坐标无效');
      saved=true
    }
    const maxMM=f.previewCommit(this.first,s.N)*1000;
    s.previous=null;
    return {mode:'preview',approximate:true,sampleTime:this.sample.time,lagSeconds:time-this.sample.time,
      maxMM,checked:0,needsReview:true,details:[]}
  }
}
