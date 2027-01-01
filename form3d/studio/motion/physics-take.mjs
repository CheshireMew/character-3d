// Each stage addresses its own physical inputs. Editing the camera or
// changing a codec does not invalidate a pose. An edit in a continuous
// shot invalidates its dependent contact history, never unrelated cuts.
const utf8=new TextEncoder(),decode=new TextDecoder();
const bytes=v=>utf8.encode(JSON.stringify(v));
async function digest(data){
  const raw=new Uint8Array(await crypto.subtle.digest('SHA-256',data));
  return Array.from(raw,v=>v.toString(16).padStart(2,'0')).join('')
}
async function identity(s){
  const parts=[s.mode,s.settings];
  for(const n of s.nodes){
    const rest=new Float32Array(3*n.count);
    for(let i=0;i<n.count;i++)for(let j=0;j<3;j++)rest[i*3+j]=n.attr.getComponent(i,j);
    parts.push([n.name,n.count,n.limit,n.closed,n.sign,n.options.pinned,
      n.join&&[n.join.peer,await digest(n.join.links)],await digest(n.f),await digest(n.groups),await digest(rest),
      n.targets.map(r=>[s.nodes.indexOf(r.base),r.side,r.self,r.gapMM,r.stitched]),
      n.relief.map(r=>[s.nodes.indexOf(r.base),r.side,r.auto,r.gapMM,s.pairs.indexOf(r.forward)])])
  }
  return digest(bytes(parts))
}

// Sparse lossless displacements in original vertex order. No cloth solver
// state is reconstructed from a compressed video or quantized positions.
export function packDelta(delta,report){
  const json=bytes(report),start=2+Math.ceil(json.length/4);
  let count=0;
  for(let i=0;i<delta.length;i+=3)if(delta[i]||delta[i+1]||delta[i+2])count++;
  const data=new Uint32Array(start+count*4),v=new Float32Array(data.buffer);
  data[0]=json.length;data[1]=delta.length;
  new Uint8Array(data.buffer,8,json.length).set(json);
  let at=start;
  for(let i=0;i<delta.length;i+=3)if(delta[i]||delta[i+1]||delta[i+2]){
    data[at++]=i;v[at++]=delta[i];v[at++]=delta[i+1];v[at++]=delta[i+2]
  }
  return data
}
export function unpackDelta(raw,delta){
  if(raw.byteLength<8||raw.byteLength%4)return null;
  const data=new Uint32Array(raw),v=new Float32Array(raw),start=2+Math.ceil(data[0]/4);
  if(start>data.length||data[1]!==delta.length||(data.length-start)%4)return null;
  let report;
  try{report=JSON.parse(decode.decode(new Uint8Array(raw,8,data[0])))}catch{return null}
  if(!report||!Array.isArray(report.details)||!Number.isInteger(report.checked))return null;
  delta.fill(0);
  let last=-1;
  for(let i=start;i<data.length;i+=4){
    const a=data[i];
    if(a<=last||a%3||a>=delta.length||!Number.isFinite(v[i+1]+v[i+2]+v[i+3]))return null;
    delta[a]=v[i+1];delta[a+1]=v[i+2];delta[a+2]=v[i+3];last=a
  }
  return report
}

function vectors(list){
  const state=new Float64Array(list.reduce((n,v)=>n+(v.isQuaternion?4:3),0));
  let k=0;
  for(const v of list){v.toArray(state,k);k+=v.isQuaternion?4:3}
  return state
}
function restore(list,raw){
  const arr=new Float64Array(raw);
  if(!arr.every(Number.isFinite)||arr.length!==list.reduce((n,v)=>n+(v.isQuaternion?4:3),0))return false;
  let k=0;
  for(const v of list){v.fromArray(arr,k);k+=v.isQuaternion?4:3}
  return true
}
const stats=()=>({reused:0,computed:0,savedBytes:0});
export class PhysicsTake{
  constructor({bake='auto',rebake,backend='auto'}={},job={}){
    if(!['auto','refresh','off'].includes(bake)||!['auto','cpu','gpu'].includes(backend))throw Error('无效的物理模式');
    if(rebake&&(!Array.isArray(rebake)||rebake.length!==2||!rebake.every(Number.isInteger)||rebake[0]<1||
      rebake[0]>rebake[1]||rebake[1]>job.count||bake!=='auto'))throw Error('局部烘焙需要有效的起止帧和自动缓存');
    this.bake=bake;this.range=rebake;this.backend=backend;this.version=job.physicsVersion??'physics-1';
    this.jobs=stats();this.rig=stats();this.mesh={...stats(),gpu:0,cpu:0};this.frame=0;
    this.audit={frames:0,continuousFrames:0,before:0,after:0,insideBefore:0,insideAfter:0,
      residualFrames:0,maxChangeMM:0,seamDriftMM:0,intervals:[]};
    this.byPair=new Map()
  }
  // The ordered index is published only after a full run. Partial runs
  // recover via the input-addressed records. Never index approximate frames.
  async open(stage,job,cuts){
    if(this.bake==='off'||!job.physicsVersion)return;
    const a=stage.actor,p=stage.player,s=stage.meshContacts??p?.contacts;
    if(!s||!s.enabled||s.mode==='off'||s.verify||!s.take||stage.actor?.pose||p?.vrm)return;
    this.id=await identity(s);
    const tag=[this.version,'sequence-2',job.engineVersion,this.id,job.count,job.fps,job.options,job.size,
      cuts??stage.index??null,stage.performance,stage.gpu,navigator.userAgent,
      a?.extraMotion,a?.cloth?.settings,a?.data?.wardrobe?.motion,stage.appearance?.pin?.enabled,
      a?.groundMotion?.enabled,p?.travel?.enabled,p?.dynamics?.spec,!!p?.fit?.enabled,
      stage.parallel,stage.id];
    this.sequence=await digest(bytes(tag));
    this.entries=Array.from({length:job.count},()=>({}));
    this.pending=new Map();
    if(this.bake!=='auto')return;
    const raw=await this.read(this.sequence,true);
    if(!raw)return;
    try{
      const entries=JSON.parse(decode.decode(raw));
      if(entries.length===job.count&&entries.every(r=>/^[0-9a-f]{64}$/.test(r.mesh)&&
        (!r.rig||/^[0-9a-f]{64}$/.test(r.rig))))this.schedule=entries
    }catch{}
  }
  // Keep the next few frames hot without loading a whole film into RAM.
  async queue(n){
    const ids=this.schedule[n];
    if(!ids||this.range&&n+1>=this.range[0]&&n+1<=this.range[1])return null;
    const [mesh,rig,...jobs]=await Promise.all([this.read(ids.mesh,true),ids.rig?this.read(ids.rig,true):null,
      ...(ids.jobs??[]).map(id=>id?this.read(id,true):null)]);
    if(!mesh||ids.rig&&!rig)return null;
    return {mesh,rig,ids,jobs}
  }
  async start(n){
    this.frame=n+1;this.fast=null;this.row=this.entries?.[n];
    if(!this.schedule)return;
    for(let i=n;i<Math.min(n+8,this.schedule.length);i++)if(!this.pending.has(i))
      this.pending.set(i,this.queue(i).catch(()=>null));
    const data=await this.pending.get(n);
    this.pending.delete(n);
    if(!data)return;
    // Re-evaluate the last known pose before a missing/rebuilt record so
    // WASM receives its full transport history for the following solve.
    if(n+1<this.schedule.length&&!(await this.pending.get(n+1)))return;
    this.fast=data;
    Object.assign(this.row,data.ids)
  }
  // Adapters can register short chains and inertial controls without
  // coupling the recorder to any particular skeleton or accessory.
  integrate(name,state,step){
    if(!this.row)return step();
    const saved=this.fast?.ids.controls?.[name];
    if(saved&&restore(state,Float64Array.from(saved).buffer)){
      this.controlsReused=(this.controlsReused??0)+1;
      return
    }
    step();
    const values=vectors(state);
    if(!values.every(Number.isFinite))throw Error('动态控制量无效 '+name);
    (this.row.controls??={})[name]=Array.from(values)
  }
  task(slot,length){
    const raw=this.fast?.jobs[slot];
    if(!raw||raw.byteLength!==length*4)return;
    this.jobs.reused++;
    return new Float32Array(raw)
  }
  async record(slot,values){
    if(!this.row||!values)return;
    const row=this.row;
    const data=values.slice();
    const key=await digest(data);
    await this.save(key,data,this.jobs);
    (row.jobs??=[])[slot]=key;
    this.jobs.computed++
  }
  async finish(){
    if(this.sequence&&this.frame===this.entries.length&&this.entries.every(e=>e.mesh)&&
       (!this.schedule||this.mesh.computed||this.rig.computed||this.jobs.computed))
      await this.save(this.sequence,bytes(this.entries),this.mesh);
    return this.summary()
  }
  replayMesh(s,frame){
    const report=unpackDelta(this.fast.mesh,s.delta);
    if(!report||report.mode!==s.mode||report.checked!==s.pairs.length)
      throw Error('烘焙帧与网格不匹配，请用 --bake refresh 重算');
    this.previous=this.fast.ids.mesh;
    s.previous=s.mode==='correct'?{time:frame.time,clip:frame.clip}:null;
    this.mesh.reused++;this.mesh.indexed=(this.mesh.indexed??0)+1;
    this.check(report);return report
  }
  async read(key,indexed=false){
    if(this.bake!=='auto'||(!indexed&&this.range&&this.frame>=this.range[0]&&this.frame<=this.range[1]))return null;
    // Neighbouring indexed frames can reference the same immutable job. Share
    // pending reads only, so a refreshed take never sees a stale cache entry.
    this.reads??=new Map();
    if(this.reads.has(key))return this.reads.get(key);
    const pending=this.fetchRecord(key);
    this.reads.set(key,pending);
    try{return await pending}finally{this.reads.delete(key)}
  }
  async fetchRecord(key){
    const res=await fetch('/api/physics/'+key,{cache:'no-store'});
    if(res.status===204)return null;
    if(!res.ok)throw Error('读取物理缓存失败');
    return res.arrayBuffer()
  }
  async save(key,data,info){
    const res=await fetch('/api/physics/'+key,{method:'POST',body:data});
    const result=await res.json();
    if(!res.ok)throw Error(result.error||'物理帧写入失败');
    info.savedBytes+=result.bytes
  }
  // Store dynamic coordinates and integration history, including previous
  // velocities. Rig inputs are double precision even for float32 geometry.
  async dynamics(kind,input,list,step){
    if(this.bake==='off'){step();this.rig.computed++;return}
    if(this.fast){
      if(!this.fast.rig||!restore(list,this.fast.rig))throw Error('烘焙动态状态不匹配');
      this.rig.reused++;return true
    }
    const key=await digest(bytes([this.version,kind,input()]));
    if(this.row)this.row.rig=key;
    const raw=await this.read(key);
    if(raw&&raw.byteLength%8===0&&restore(list,raw)){this.rig.reused++;return true}
    step();this.rig.computed++;
    const out=vectors(list);
    if(!out.every(Number.isFinite))throw Error('物理状态无效');
    await this.save(key,out,this.rig);return false
  }
  async cloth(c,dt){
    const vectorsOut=c.cells.flatMap(v=>[v.x,v.v,v.speed,v.prev]);
    if(c.skirt?.layered)vectorsOut.push(...c.skirt.state);
    const input=()=>[dt,c.cold,c.p.scale,c.p.collision,c.settings,c.p.data.dynamics,c.p.data.links,
      c.p.contacts.balls.map(v=>[v.group,v.side,v.r,...v.p.toArray()]),
      c.cells.map(v=>[v.name,v.mass,v.gain,...v.nodes.map(n=>[n.mass,...n.center.toArray(),...n.joint.matrixWorld.elements])]),
      c.cold?null:Array.from(vectors(vectorsOut))];
    const hit=await this.dynamics('cloth',input,vectorsOut,()=>c.step(dt));
    if(hit){c.cold=false;c.apply()}
  }
  async motion(r,seconds,step){
    const list=[...r.saved.flatMap(({node})=>[node.position,node.quaternion]),
      ...r.fabric.flatMap(c=>c.p.flatMap(p=>[p.last,p.x,p.v])),
      ...r.springs.flatMap(j=>[j.x,j.previous])];
    const pose=[];
    r.root.traverse(n=>pose.push(n.matrixWorld.elements));
    const dt=r.time==null?0:seconds-r.time,reset=r.time==null||dt<0||dt>r.maxGap;
    const key=()=>[r.spec,pose,reset?null:[dt,r.springs.map(j=>j.step),Array.from(vectors(list))]];
    const hit=await this.dynamics('motion',key,list,step);
    if(hit){
      for(const j of r.springs)j.step=reset?0:dt||j.step;
      r.root.updateMatrixWorld(true)
    }
  }
  async solve(s,f){
    const prev=s.previous,dt=prev?f.time-prev.time:0;
    const linked=!!(prev&&!f.reset&&prev.clip===f.clip&&dt>1e-6&&dt<=.1&&s.mode==='correct');
    let key,report;
    if(this.bake!=='off'){
      this.id??=await identity(s);
      key=await digest(bytes([this.version,'contacts',this.id,linked?[this.previous,dt]:null,await digest(s.positions)]));
      if(this.row)this.row.mesh=key;
      const raw=await this.read(key);
      if(raw)report=unpackDelta(raw,s.delta)
    }
    if(report&&report.mode===s.mode&&report.checked===s.pairs.length&&!!report.continuous===linked){
      s.f.replay(s.N);
      s.previous=s.mode==='correct'?{time:f.time,clip:f.clip}:null;
      this.mesh.reused++
    }else{
      report=await s.solveAsync(f,this.backend);
      this.mesh.computed++;this.mesh[s.lastBackend]++;
      if(s.gpuFailure)this.mesh.fallback=s.gpuFailure;
      if(s.gpu)this.mesh.adapter=s.gpu.vendor;
      if(report.after>report.before||report.insideAfter>report.insideBefore)throw Error('修正后穿插增加，停止烘焙');
      if(key)await this.save(key,packDelta(s.delta,report),this.mesh)
    }
    this.previous=key;
    this.check(report);
    return report
  }
  check(r){
    const a=this.audit;
    a.frames++;a.checked=r.checked;a.mode=r.mode;
    if(r.continuous)a.continuousFrames++;
    for(const k of ['before','after','insideBefore','insideAfter'])a[k]+=r[k];
    if(r.continuous&&r.changeMM>a.maxChangeMM){a.maxChangeMM=r.changeMM;a.peakChangeFrame=this.frame}
    a.seamDriftMM=Math.max(a.seamDriftMM,r.seamDriftMM);
    if(!r.needsReview)return;
    a.residualFrames++;
    let window=a.intervals.at(-1);
    if(!r.continuous||window?.last!==this.frame-1){
      window={first:this.frame,peak:0};a.intervals.push(window)
    }
    window.last=this.frame;
    if(r.after+r.insideAfter>window.peak){window.peak=r.after+r.insideAfter;window.frame=this.frame}
    for(const {part,against,after} of r.details){
      const hits=after.crossings+after.inside;
      if(!hits)continue;
      const id=JSON.stringify([part,against]),v=this.byPair.get(id)??{part,against,frames:0,peak:0};
      v.frames++;
      if(v.peak<hits){v.peak=hits;v.frame=this.frame;v.faces=after.faces}
      this.byPair.set(id,v)
    }
  }
  summary(){
    return {policy:this.bake,frames:this.frame,jobs:this.jobs,controlsReused:this.controlsReused??0,rig:this.rig,mesh:this.mesh,
      audit:this.audit.frames?{...this.audit,pairs:[...this.byPair.values()].sort((a,b)=>b.peak-a.peak)}:null}
  }
}
export function physicsLabel(p){
  if(!p)return '';
  const a=p.audit;
  return (p.cacheWarning?' · 成片已保存，物理索引写入失败，可重新烘焙。'+p.cacheWarning:'')+
    (p.mesh.reused?' · 复用 '+p.mesh.reused+' 帧':'')+
    (a?' · '+a.frames+' 帧检查，'+a.residualFrames+' 帧仍有相交':'')
}
export function attachTake(stage,take){
  const actor=stage.actor,player=stage.player;
  const current=stage.meshContacts??player?.contacts;
  const mesh=current?.exact??current,rig=actor?.cloth??player?.dynamics;
  const old=mesh?.mode,previous=player?.contacts;
  if(current?.exact){
    current.restore();current.setBind(false);current.reset();
    mesh.mode=current.mode;
    player.contacts=mesh
  }
  if(mesh){mesh.restore();mesh.reset();mesh.take=take}
  if(stage.schedule)stage.schedule.take=take;
  if(rig){rig.reset();rig.take=take}
  if(actor){stage.last=null;stage.appearance?.pin?.reset()}
  if(player)player.time=null;
  return ()=>{
    if(stage.schedule)stage.schedule.take=null;
    if(mesh){mesh.take=null;mesh.reset();mesh.mode=old}
    if(rig){rig.take=null;rig.reset()}
    if(actor)stage.last=null;
    if(player){player.contacts=previous;player.time=null}
  }
}
