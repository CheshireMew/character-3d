// Shared CPU solver for exact sampling and the background preview. Its
// imports deliberately require neither a renderer nor a Three.js scene.
const round=x=>Math.round(1e4*x)/1e4;
const url=new URL('./mesh-contact.wasm',import.meta.url);
const binary=url.protocol==='file:'?await (await import('node:fs/promises')).readFile(url):
  await (await fetch(url)).arrayBuffer();
const kernel=await WebAssembly.compile(binary);

export function allocate(nodes){
  const f=new WebAssembly.Instance(kernel,{}).exports;
  let start=+f.__heap_base.value,N=0,T=0;
  for(const n of nodes){
    n.at=N;n.face=T;N+=n.count;T+=n.f.length/3
  }
  function reserve(bytes){const k=start;start+=bytes;return k}
  const point=reserve(N*12),save=reserve(N*12),best=reserve(N*12),tri=reserve(T*12),
    order=reserve(T*4),groups=reserve(N*4),trees=reserve((2*T+2)*48),boxes=reserve(24*T),
    regions=reserve(16*N),faceCost=reserve(16*T),vertexCost=reserve(16*N),scratch=reserve(4*Math.max(0,...nodes.map(n=>n.f.length/3))),
    sums=reserve(N*16),weights=reserve(N*4),hit=reserve(20),history=reserve(N*40),source=reserve(N*12),solution=reserve(N*12);
  const stitches=nodes.filter(n=>n.join).map(a=>{
    const b=nodes[a.join.peer],links=a.join.links;
    return {a,b,links,ptr:reserve(links.byteLength),limit:Math.min(a.limit,b.limit)/1000}
  });
  start=Math.ceil(start/16)*16;
  // Keep the optional four-face scratch cache below 1.2 MiB per solver.
  const capacity=Math.min(8192,Math.max(1,Math.ceil(T/3)));
  const rings=reserve((3*N+3*T+1+Math.ceil(N/32))*4);
  const flags=reserve((2*T+2)*4);
  const packs=reserve(144*capacity),tags=reserve(4*capacity);
  if(start>1_500_000_000)throw Error('接触网格过大，请拆分角色');
  const pages=Math.ceil((start-f.memory.buffer.byteLength)/65536);
  if(pages>0)f.memory.grow(pages);
  f.bind(point,save,best,tri,order,groups,trees,boxes,sums,weights,regions,faceCost,vertexCost,scratch,packs,tags,capacity);
  const buf=f.memory.buffer;
  const indices=new Uint32Array(buf,tri,3*T),ids=new Uint32Array(buf,groups,N),mask=new Float32Array(buf,weights,N);
  const positions=new Float32Array(buf,point,N*3),delta=new Float32Array(buf,save,N*3);
  for(const n of nodes){
    const a=n.at;
    n.position=positions.subarray(a*3,(a+n.count)*3);n.delta=delta.subarray(a*3,(a+n.count)*3);
    if(n.rest)n.position.set(n.rest);
    for(let i=0;i<n.count;i++){
      ids[a+i]=n.active[i]?a+n.groups[i]:0xffffffff;
      mask[a+i]=n.active[i];
      if(!n.rest)for(let j=0;j<3;j++)n.position[i*3+j]=n.attr.getComponent(i,j)
    }
    for(const i of n.options.pinned??[]){
      if(!Number.isInteger(i)||i<0||i>=n.count)throw Error('固定点越界 '+n.name);
      if(n.active[i])mask[ids[a+i]]=0
    }
    for(const i of n.ids)mask[a+i]=mask[ids[a+i]];
    for(let i=0;i<n.count;i++)if(!n.active[i])ids[a+i]=0xffffffff;
    for(let j=0;j<n.f.length;j++)indices[n.face*3+j]=a+n.f[j];
    n.tree=f.make(n.face,n.f.length/3)
  }
  for(const {a,b,ptr,links} of stitches){
    a.targets.find(r=>r.base===b).stitched=true;
    const out=new Uint32Array(buf,ptr,links.length);
    for(let i=0;i<links.length;i+=2){out[i]=a.at+links[i];out[i+1]=b.at+links[i+1]}
  }
  f.historyBind(history,N,T,rings);
  return {indices,treeWords:new Uint32Array(buf,trees,f.treeSize()*12),masks:new Uint32Array(buf,flags,f.treeSize()),order:new Uint32Array(buf,order,T),f,N,stitches,hit,counts:new Uint32Array(buf,hit,4),depth:new Float32Array(buf,hit+16,1),positions,delta,
    regions:new Uint32Array(buf,regions,4*N),
    source:new Float32Array(buf,source,N*3),solution:new Float32Array(buf,solution,N*3)}
}

export class ContactSolver {
  workspace(){return new WebAssembly.Instance(kernel,{}).exports}
  measure(rule,push=false){
    const {item:a,base:b,side}=rule;
    const closed=!rule.self&&!rule.forward&&b.closed&&side===1;
    this.f.pair(a.tree,b.tree,side*(b.closed?b.sign:1),
      (rule.gapMM??this.settings.gapMM)/1000,a.at,closed?a.at+a.count:a.at,push,this.hit,!!rule.forward);
    const [crossings,inside,x,y]=this.counts;
    return {crossings,inside,depthMM:round(this.depth[0]*1000),
      ...crossings&&{faces:[x-a.face,y-b.face]}}
  }
  reset(){this.previous=null;this.live?.reset()}
  // Resolve the remaining contact on the support side. The outer shell
  // and its sewn lining stay fixed. Project each contacting short-skirt
  // face as a unit along its normal, tapering the correction at the edges.
  fitWaist({pair,band}){
    const {pairs,f}=this,rule=pairs[pair],b=rule.base;
    if(!rule.after.crossings||rule.side!==1||b.options.pinned?.length)return 0;
    const {position:p,delta:pose}=b,saved=p.slice(),limit=b.limit/1000;
    const adjacent=pairs.filter(r=>r.base===b||r.item===b);
    f.useMask(0);f.local(false);f.scan(true);
    let hit=this.measure(rule);
    for(let pass=0;pass<this.settings.passes&&hit.crossings;pass++){
      const t=3*hit.faces[1],i=3*b.f[t],j=3*b.f[t+1],k=3*b.f[t+2];
      if(!band[b.f[t]]||!band[b.f[t+1]]||!band[b.f[t+2]])break;
      const ux=p[j]-p[i],uy=p[j+1]-p[i+1],uz=p[j+2]-p[i+2];
      const vx=p[k]-p[i],vy=p[k+1]-p[i+1],vz=p[k+2]-p[i+2];
      const x=uy*vz-uz*vy,y=uz*vx-ux*vz,z=ux*vy-uy*vx;
      const len=Math.hypot(x,y,z);
      if(len<1e-12)break;
      const step=hit.depthMM*.001/len;
      // Use the same material-space neighbourhood for both sides of UV
      // splits. The normal constraint already includes the contact gap.
      const dist=(u,v)=>(pose[u]-pose[v])**2+(pose[u+1]-pose[v+1])**2+(pose[u+2]-pose[v+2])**2;
      for(const id of b.ids){
        if(!band[id])continue;
        const u=id*3,d2=Math.min(dist(u,i),dist(u,j),dist(u,k));
        if(d2>=.014**2)continue;
        const w=step*band[id]*(1-d2/.014**2)**2;
        const dx=p[u]-pose[u]-x*w,dy=p[u+1]-pose[u+1]-y*w,dz=p[u+2]-pose[u+2]-z*w;
        const scale=limit/Math.max(limit,Math.hypot(dx,dy,dz));
        p[u]=pose[u]+dx*scale;p[u+1]=pose[u+1]+dy*scale;p[u+2]=pose[u+2]+dz*scale
      }
      f.guard(b.at,b.at+b.count,b.face,b.face+b.f.length/3);
      f.refit(b.tree);hit=this.measure(rule)
    }
    // Only commit after checking every neighbour of the short skirt.
    const results=adjacent.map(r=>r===rule?hit:this.measure(r));
    const gain=rule.after.crossings-hit.crossings;
    const accept=gain>0&&results.every((v,i)=>v.crossings<=adjacent[i].after.crossings&&v.inside<=adjacent[i].after.inside);
    if(accept)adjacent.forEach((r,i)=>r.after=results[i]);
    else{p.set(saved);f.refit(b.tree)}
    f.scan(false);
    return accept?gain:0
  }
  // Work only on the stitched materials, after ordinary body contacts.
  // Rebuild complete bounds: the original GPU candidates need not cover
  // neighbours of the repaired region. Keep all earlier contacts as guards.
  unfoldHem(continuous){
    const {f,pairs}=this;
    let removed=0;
    for(const {a,b,ptr,links,limit} of this.stitches){
      const seam=a.targets.find(r=>r.base===b);
      if(!seam.after.crossings)continue;
      const adjacent=pairs.filter(r=>r.item===a||r.item===b||r.base===a||r.base===b);
      const layers=[a,b],saved=layers.map(n=>n.position.slice());
      f.useMask(0);f.local(false);f.scan(true);
      const fit=reverse=>{
        f.unfold(a.tree,b.tree,ptr,links.length/2,limit,this.hit,12,reverse);
        const results=adjacent.map(r=>this.measure(r));
        if(results.some((v,i)=>v.crossings>adjacent[i].after.crossings||v.inside>adjacent[i].after.inside)
          ||results[adjacent.indexOf(seam)].crossings>=seam.after.crossings){
          layers.forEach((n,i)=>{n.position.set(saved[i]);f.refit(n.tree)});
          return false
        }
        removed+=seam.after.crossings-results[adjacent.indexOf(seam)].crossings;
        adjacent.forEach((r,i)=>r.after=results[i]);
        return true
      };
      fit(false);
      // At a tightly rolled hem a face can get wedged between the two
      // sides of the same stitch. Recover its last clear orientation,
      // but only within this clip and never across a reset or seek.
      if(continuous)for(const radius of [.002,.004,.009,.016]){
        if(!seam.after.crossings)break;
        const [fa,fb]=seam.after.faces;
        layers.forEach((n,i)=>saved[i].set(n.position));
        if(f.transportHem(a.at,a.count,b.at,b.count,a.face+fa,b.face+fb,radius,limit))fit(false)
      }
      // A tracked crease can be caught on the wrong side of a stitch.
      // Restart just that neighbourhood from this frame's animated pose,
      // tapering to the accepted solution before the next fold.
      for(let k=0;k<4&&seam.after.crossings;k++){
        const [fa,fb]=seam.after.faces;
        const roots=[a.at+a.f[3*fa],a.at+a.f[3*fa+1],a.at+a.f[3*fa+2],
          b.at+b.f[3*fb],b.at+b.f[3*fb+1],b.at+b.f[3*fb+2]];
        const points=roots.map(i=>this.delta.subarray(3*i,3*i+3));
        const radius=[.003,.008,.016,.025][k];
        for(const [i,n] of layers.entries()){
          const {position:p,delta:pose}=n;
          saved[i].set(p);
          for(let j=0;j<p.length;j+=3){
            if(p[j]===pose[j]&&p[j+1]===pose[j+1]&&p[j+2]===pose[j+2])continue;
            let d2=Infinity;
            for(const v of points)d2=Math.min(d2,(pose[j]-v[0])**2+(pose[j+1]-v[1])**2+(pose[j+2]-v[2])**2);
            if(d2>=4*radius*radius)continue;
            const t=Math.min(1,2-Math.sqrt(d2)/radius),w=t*t*(3-2*t);
            for(let h=j;h<j+3;h++)p[h]+=(pose[h]-p[h])*w
          }
        }
        fit(!(k&1))
      }
      f.scan(false)
    }
    return removed
  }
  // Reconcile material splits, then (only for an exact solve) relax the
  // remaining crossings on the two sides of the seam together.
  reconcile(dirty,passes=0,dt=0,guard=this.f.guard){
    const {f,stitches}=this;
    for(const seam of stitches){
      const {a,b,links,ptr,limit}=seam;
      if(!dirty.has(a)&&!dirty.has(b))continue;
      const group=[a,b],count=links.length/2;
      const sew=(zero=false)=>{
        const v=f.sew(ptr,count,limit,zero);
        if(v)for(const n of group)f.mirror(n.at,n.at+n.count);
        return v
      };
      const safe=()=>{
        for(let step=0;step<=5;step++){
          if(!sew(step===5))break;
          for(const n of group)guard(n.at,n.at+n.count,n.face,n.face+n.f.length/3)
        }
      };
      safe();
      dirty.add(a);dirty.add(b);
      if(!passes)continue;
      for(const n of group){
        f.clearForces(n.at,n.at+n.count);f.refit(n.tree,n.at,n.at+n.count)
      }
      let best=Infinity;
      for(let i=0;i<=passes;i++){
        const hits=f.joint(a.tree,b.tree,.00008,this.hit);
        if(hits<best){
          best=hits;
          if(i)for(const n of group)f.keep(n.at,n.at+n.count)
        }
        if(!hits||i===passes)break;
        f.local(true);
        for(const n of group){
          f.move(n.at,n.at+n.count,n.limit/1000,n.face,n.face+n.f.length/3);
          if(dt)f.damp(n.at,n.at+n.count,Math.max(.00012,dt*.02))
        }
        sew();
        for(const n of group)f.refit(n.tree,n.at,n.at+n.count)
      }
      for(const n of group){
        f.restore(n.at,n.at+n.count);
        f.guard(n.at,n.at+n.count,n.face,n.face+n.f.length/3)
      }
      safe()
    }
  }
  useGPU(backend='auto'){
    return backend!=='cpu'&&!this.gpuFailure&&(this.N>=12000||backend==='gpu')
  }
  async solveAsync(frame,backend='auto'){
    let started=false;
    this.lastBackend='cpu';
    if(this.useGPU(backend)){
      try{
        this.gpu??=await (await import('./mesh-gpu.mjs')).prepareGPU(this);
        const pending=this.gpu.run();
        this.begin();started=true;
        await pending;
        this.f.useMask(this.masks.byteOffset);
        this.lastBackend='gpu'
      }catch(e){
        this.gpuFailure=String(e.message||e);this.gpu?.free();this.gpu=null;
        this.f.useMask(0)
      }
    }
    if(!started)this.begin();
    if(backend==='gpu'&&this.lastBackend!=='gpu')throw Error('GPU collision: '+this.gpuFailure);
    return this.resolve(frame)
  }
  begin(){
    this.f.beginFrame(this.N);
    for(const n of this.nodes){this.f.refit(n.tree);n.edited=false}
  }
  solve(frame){this.begin();return this.resolve(frame)}
  // Damping, shape guards and seam rollback can reintroduce contacts after
  // the layer sweep. Retry from the actual guarded pose, with the same rest
  // positions, pins and travel budget. Include the layers above the patch
  // in the acceptance test. Never trade a new penetration for fewer old ones.
  refine(dt){
    const {nodes,pairs,f,settings}=this;
    const sewn=new Set(this.stitches.flatMap(s=>[s.a,s.b]));
    let removed=0;
    for(const n of nodes){
      if(sewn.has(n)||!n.targets.some(r=>r.after.crossings||r.after.inside))continue;
      const adjacent=pairs.filter(r=>r.item===n||r.base===n);
      const start=n.at,end=n.at+n.count,first=n.face,last=first+n.f.length/3;
      const backup=n.position.slice();
      f.start(start,end,first,last);
      for(const r of n.targets)this.measure(r,true);
      f.select(start,end,first,last,true);
      for(let pass=1;pass<=settings.passes;pass++){
        if(f.move(start,end,n.limit/1000,first,last)<1e-9)break;
        f.refit(n.tree,start,end);
        let count=0;
        for(const r of n.targets){
          const v=this.measure(r,pass<settings.passes);
          count+=v.crossings+v.inside
        }
        f.select(start,end,first,last,false);
        if(!count)break
      }
      f.restore(start,end);
      // The main sweep already smoothed this pose. Thin trim can cross a
      // moving strap again if we damp the final clearance a second time.
      if(dt&&n.predicted&&n.options.dampRefinement!==false)f.damp(start,end,Math.max(.00012,dt*.020));
      f.guard(start,end,first,last);
      f.refit(n.tree,start,end);
      const results=adjacent.map(r=>this.measure(r));
      let gain=0;
      for(const [i,v] of results.entries()){
        const old=adjacent[i].after;
        if(v.crossings>old.crossings||v.inside>old.inside){gain=-1;break}
        gain+=old.crossings+old.inside-v.crossings-v.inside
      }
      if(gain>0){
        removed+=gain;
        adjacent.forEach((r,i)=>r.after=results[i])
      }else{
        n.position.set(backup);
        f.refit(n.tree,start,end)
      }
    }
    return removed
  }
  resolve({time,clip,reset=false}={},baseline=null,trial=null,refit=null){
    const prev=this.previous,dt=prev?time-prev.time:0;
    const continuous=!reset&&this.mode==='correct'&&prev?.clip===clip&&dt>1e-6&&dt<=.1;
    const keep=continuous?Math.exp(-dt/1.15):0;
    const {f,settings,nodes,pairs,N}=this;
    const correct=this.mode==='correct';
    // Keep the unmodified frame as the baseline. Cache the first proposal
    // until an underlying layer moves, then rebuild it against the new pose.
    const scan=(n,initial)=>{
      if(correct)f.start(n.at,n.at+n.count,n.face,n.face+n.f.length/3);
      let count=0;
      for(const r of n.targets){
        // A different support was edited. This pair still has both
        // original surfaces, so a negative result cannot contribute force.
        if(!initial&&!r.base.edited&&!r.before.crossings&&!r.before.inside)continue;
        if(r.stitched&&!initial)continue;
        const v=r.after=this.measure(r,correct&&!r.stitched);
        if(initial)r.before=v;
        if(!r.stitched)count+=v.crossings+v.inside
      }
      return count
    };
    f.scan(true);
    for(const n of nodes)if(n.targets.length)n.countBefore=scan(n,true);
    f.scan(false);
    if(correct)for(const n of nodes){
      if(!n.targets.length)continue;
      const start=n.at,end=n.at+n.count,first=n.face,last=first+n.f.length/3;
      let count=n.targets.some(r=>r.base.edited)?scan(n,false):n.countBefore;
      let constraints=n.join?n.targets.filter(r=>!r.stitched):n.targets;
      for(const r of n.relief){
        if(r.forward.stitched)continue;
        const hit=r.forward.before;
        if(!hit.crossings||r.auto&&hit.depthMM<n.limit)continue;
        const v=this.measure(r,true);
        if(!v.crossings)continue;
        if(constraints===n.targets)constraints=n.targets.slice();
        constraints.push(r);count+=v.crossings
      }
      if(!count&&!continuous)continue;
      f.select(start,end,first,last,true);
      const predicted=n.predicted=continuous&&!trial?.cold.has(n)&&f.predict(start,end,keep);
      const passes=predicted?Math.min(settings.passes,4):settings.passes;
      for(let pass=predicted?0:1;pass<=passes&&(count||!pass);pass++){
        if(pass&&f.move(start,end,n.limit/1000,first,last)<1e-9)break;
        f.refit(n.tree,start,end);count=0;
        for(const r of constraints){
          const m=this.measure(r,pass<passes);
          count+=m.crossings+m.inside
        }
        f.temporal(!pass);
        f.select(start,end,first,last,false)
      }
      f.temporal(false);
      n.edited=!!f.restore(start,end);
      // A newly arriving contact has no displacement to transport yet.
      // Clamping its first correction can strand it on the wrong side.
      if(predicted)n.edited=!!f.damp(start,end,Math.max(.00012,dt*.020));
      if(n.edited)f.guard(start,end,first,last);
      // Every initially intersecting or subsequently moved face was marked
      // active. The untouched leaves retain their exact pre-solve bounds.
      f.local(true);f.refit(n.tree,start,end);
      if(n.edited)for(const r of n.targets)if(!r.stitched)r.after=this.measure(r);
      f.local(false)
    }
    // Check both sides of an edited layer. Guard crossings and embedded
    // vertices separately. At worst this restores the original two meshes.
    const refresh=dirty=>{
      if(!dirty.size)return;
      for(const n of dirty)f.refit(n.tree,n.at,n.at+n.count);
      for(const r of pairs)if(dirty.has(r.item)||dirty.has(r.base))r.after=this.measure(r)
    };
    if(correct&&this.stitches.length){
      const dirty=new Set();
      for(const {a,b} of this.stitches)if(a.edited||b.edited||a.targets.find(r=>r.base===b).before.crossings)dirty.add(a);
      this.reconcile(dirty,continuous&&!baseline?4:settings.passes,continuous?dt:0);refresh(dirty)
    }
    let rejected=0;
    for(let pass=0;correct;pass++){
      const bad=pairs.filter(({before:a,after:b})=>b.crossings>a.crossings||b.inside>a.inside);
      if(!bad.length)break;
      const all=pass>=5,items=new Set();
      f.marking(!all);
      for(const r of bad){
        if(!all)this.measure(r);
        items.add(r.item);items.add(r.base)
      }
      f.marking(false);
      if(!all&&pass)for(const n of items)f.expand(n.at,n.at+n.count,n.face,n.face+n.f.length/3,pass*2);
      for(const {a,b,ptr,links} of this.stitches)if(items.has(a)||items.has(b)){
        items.add(a);items.add(b);
        if(!all)f.across(ptr,links.length/2)
      }
      const dirty=new Set();
      for(const n of items)if(f.revert(n.at,n.at+n.count,all)){
        if(!all)f.guard(n.at,n.at+n.count,n.face,n.face+n.f.length/3);
        dirty.add(n)
      }
      if(all&&!dirty.size)throw Error('衣层修正复核失败');
      rejected+=dirty.size;
      this.reconcile(dirty);refresh(dirty)
    }
    // The main sweep already limits inter-frame travel. For a joint that
    // changed direction, applying the same limiter twice pins the remaining
    // crossing to the old pose. Retain the total displacement and shape
    // guards, and remeasure all neighbouring pairs before accepting a move.
    let refined=correct&&settings.passes>1?this.refine(continuous&&!this.bend&&!this.drape?dt:0):0;
    const priorRefined=refined;
    if(correct&&settings.unfoldHem)refined+=this.unfoldHem(continuous);
    if(correct&&this.drape)refined+=this.drape.relax(this);
    else if(correct&&settings.waist)refined+=this.fitWaist(settings.waist);
    // A transported patch can get trapped on the wrong side of a thin open
    // surface. Retry the affected layers from this pose, leaving other
    // predictions and the previous frame's history intact. A rejected trial
    // must neither advance the clock nor replace a better neighbouring fit.
    if((continuous||refit)&&(this.bend||this.drape)&&!trial){
      const coverage=new Set([...(this.bend?.coverage??[]),...(this.drape?.coverage??[])]);
      const stuck=[...coverage].filter(r=>r.after.crossings||r.after.inside);
      if(stuck.length){
        const bendHit=stuck.some(r=>this.bend?.coverage.includes(r));
        const drapeHit=stuck.some(r=>this.drape?.coverage.includes(r));
        const cold=new Set(stuck.flatMap(r=>[r.item,r.base]));
        const saved=this.positions.slice(),prior=pairs.map(r=>r.after);
        const initial=this.delta.slice(),before=pairs.map(r=>r.before);
        // Prefer the original mapping. If needed, vary the rigid angle
        // and radial lift independently, stopping at a contact-free pose.
        const candidates=continuous?[null]:[];
        if(refit&&bendHit)candidates.push([1,.9],[.75,1],[1,.75],[.5,1],[1,.5],[0,1]);
        const attempt={cold,prior,coverage,best:0};
        for(let i=0;i<=candidates.length;i++){
          attempt.last=i===candidates.length;
          if(attempt.last&&!attempt.best)break;
          const gains=attempt.last?attempt.gains:candidates[i];
          if(!gains)this.positions.set(initial);
          const accept=gains?refit(gains):null;
          this.begin();
          attempt.current=gains;
          const result=this.resolve({time,clip,reset},baseline,attempt);
          if(result){
            accept?.();
            return {...result,restarted:bendHit,drapeRestarted:drapeHit}
          }
        }
        this.delta.set(initial);
        this.positions.set(saved);
        pairs.forEach((r,i)=>{r.before=before[i];r.after=prior[i]});
        for(const n of nodes)f.refit(n.tree,n.at,n.at+n.count)
      }
    }
    // Reject the trial before remember() advances the temporal history.
    if(baseline&&pairs.some(({after:v},i)=>v.crossings>baseline[i].crossings||v.inside>baseline[i].inside))
      return null;
    if(trial){
      let gain=0;
      for(const [i,{after:v}] of pairs.entries()){
        const old=trial.prior[i];
        if(v.crossings>old.crossings||v.inside>old.inside)return null;
        if(trial.coverage.has(pairs[i]))gain+=old.crossings+old.inside-v.crossings-v.inside
      }
      if(!gain)return null;
      if(!trial.last&&[...trial.coverage].some(r=>r.after.crossings||r.after.inside)){
        if(gain>trial.best){trial.best=gain;trial.gains=trial.current}
        return null
      }
    }
    const details=[];
    let before=0,after=0,insideBefore=0,insideAfter=0;
    for(const [pairIndex,r] of pairs.entries()){
      const x=r.before,y=r.after;
      before+=x.crossings;after+=y.crossings;insideBefore+=x.inside;insideAfter+=y.inside;
      if(x.crossings||y.crossings||x.inside||y.inside)
        details.push({pairIndex,part:r.item.name,against:r.base.name,before:x,after:y})
    }
    this.previous=this.mode==='correct'&&Number.isFinite(time)?{time,clip}:null;
    const changeMM=this.previous?round(f.remember(N,continuous)*1000):null;
    const maxMM=round(f.finish(N)*1000);
    const self=pairs.filter(r=>r.self);
    let stitched=0,seamDriftMM=0;
    for(const {a,b,links} of this.stitches){
      stitched+=links.length/2;
      for(let j=0;j<links.length;j+=2){
        const i=3*links[j],k=3*links[j+1];
        seamDriftMM=Math.max(seamDriftMM,Math.hypot(a.delta[i]-b.delta[k],a.delta[i+1]-b.delta[k+1],a.delta[i+2]-b.delta[k+2])*1000)
      }
    }
    return {mode:this.mode,checked:pairs.length,before,after,insideBefore,insideAfter,maxMM,rejected,refined,continuous,changeMM,
      ...this.drape&&{drape:{checked:this.drape.coverage.length,removed:refined-priorRefined,
        after:this.drape.coverage.reduce((sum,r)=>sum+r.after.crossings+r.after.inside,0)}},
      stitched,seamDriftMM:round(seamDriftMM),
      selfChecked:self.length,selfBefore:self.reduce((v,r)=>v+r.before.crossings,0),
      selfAfter:self.reduce((v,r)=>v+r.after.crossings,0),
      needsReview:!!(after||insideAfter),details}
  }
}
