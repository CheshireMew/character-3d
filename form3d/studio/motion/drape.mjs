// Final neighbourhood corrections for an ordered stack of cloth surfaces.
// Use the actual deformed triangles. Never change the collision mask, the
// stitch correspondences or the reference lengths in order to clear a hit.
import {Vector3} from 'three';

export class Drape {
  constructor(solver,{pairs=[],unfold_seams=false,sample_frames=[]},resolve){
    if(!Array.isArray(pairs)||typeof unfold_seams!=='boolean'||(!pairs.length&&!unfold_seams))
      throw Error('衣层贴合需要接触对或接缝展开');
    const seams=solver.pairs.filter(r=>r.stitched);
    if(unfold_seams&&!seams.length)throw Error('当前资产没有已登记的接缝');
    const coverage=new Set(unfold_seams?seams:[]);
    this.rules=pairs.map(({part,against,radius_mm,limit_mm,gap_mm,side,move='part'})=>{
      const item=resolve(part),base=resolve(against);
      const rule=solver.pairs.find(r=>r.item===item&&r.base===base);
      if(!rule||rule.stitched||rule.self||coverage.has(rule))
        throw Error('请指定不同且已登记的非缝合衣层对 '+part+' / '+against);
      if(!['part','against'].includes(move))throw Error('移动侧需要 part 或 against');
      const node=move==='part'?item:base;
      if(!node.targets.length||node.options.rigid)throw Error('固定支撑面不能移动 '+node.name);
      if(![radius_mm,limit_mm].every(x=>Number.isFinite(x)&&x>0)||limit_mm>node.limit)
        throw Error('贴合半径和位移应为正数，位移不能超过衣层上限 '+node.name);
      if(gap_mm!==undefined&&(!Number.isFinite(gap_mm)||gap_mm<=0||gap_mm>item.limit))
        throw Error('接触间隙应为正数，不能超过外层的位移上限');
      const sign=side===undefined?rule.side:side==='outside'?1:side==='inside'?-1:0;
      if(!sign||base.closed&&sign!==1)throw Error('请指定贴合方向 outside 或 inside，封闭面仅允许 outside');
      // Freeze pins and both ends of every material split. Guard smoothing
      // may also reach these vertices, so verify them again before commit.
      const fixed=new Set((node.options.pinned??[]).map(i=>node.groups[i]));
      for(const {a,b,links} of solver.stitches)if(node===a||node===b){
        for(let i=node===a?0:1;i<links.length;i+=2)fixed.add(node.groups[links[i]-node.at])
      }
      const adjacent=solver.pairs.filter(r=>r.item===node||r.base===node);
      coverage.add(rule);
      return {rule,node,adjacent,fixed,gap_mm,side:sign,radius:radius_mm*.001,limit:limit_mm*.001,
        sign:sign*(base.closed?base.sign:1)*(node===item?1:-1)}
    });
    this.coverage=[...coverage];
    if(!Array.isArray(sample_frames)||sample_frames.some(i=>!Number.isSafeInteger(i)||i<1))
      throw Error('采样帧号需要正整数');
    this.samples=new Set(sample_frames);
    this.panels=new Set(this.coverage.flatMap(r=>[r.item,r.base]).filter(n=>n.targets.length&&!n.options.rigid));
    for(const {rule,gap_mm,side} of this.rules){
      rule.side=side;
      if(gap_mm!==undefined)rule.gapMM=gap_mm
    }
    if(unfold_seams)solver.settings.unfoldHem=true
  }
  // Inspect final vertex positions even when they no longer trigger a
  // warning. Use the same 3–40 mm reference edges as the stretch audit.
  sample(stats,code,frame,cut=false){
    if(!this.samples.size||!stats.drape)return;
    if(frame===1||cut||!this.reference){
      this.reference=new Map([...this.panels].map(n=>[n,n.position.slice()]));
      this.start=frame
    }
    if(!this.samples.has(frame))return;
    const rows=stats.drape.samples??=[];
    const length=(p,i,j)=>Math.hypot(p[i]-p[j],p[i+1]-p[j+1],p[i+2]-p[j+2]);
    for(const n of this.panels){
      const base=this.reference.get(n),f=n.f;
      let peak=-1,result;
      for(let k=0;k<f.length;k++){
        const i=3*f[k],j=3*f[k%3===2?k-2:k+1],d=length(base,i,j);
        if(d<.003||d>.04)continue;
        const current=length(n.position,i,j);
        if(current/d<=peak)continue;
        peak=current/d;
        result={vertices:[i/3,j/3],beforeMM:d*1000,afterMM:current*1000,ratio:peak}
      }
      rows.push({code,frame,referenceFrame:this.start,part:n.name,peak:result??null})
    }
  }
  relax(solver){
    let removed=0;
    for(const config of this.rules){
      if(!config.rule.after.crossings)continue;
      solver.f.useMask(0);solver.f.local(false);solver.f.scan(true);
      try{
        for(let step=0;step<solver.settings.passes&&config.rule.after.crossings;step++){
          const gain=this.patch(solver,config);
          if(!gain)break;
          removed+=gain
        }
      }finally{solver.f.scan(false)}
    }
    return removed
  }
  patch(solver,{rule,node,adjacent,fixed,radius,limit,sign}){
    const {item,base,after}=rule,[fi,fb]=after.faces;
    const point=(n,t,j)=>new Vector3().fromArray(n.position,3*n.f[3*t+j]);
    const a=point(base,fb,0),b=point(base,fb,1),c=point(base,fb,2);
    const normal=b.sub(a).cross(c.sub(a)).normalize().multiplyScalar(sign);
    if(!normal.lengthSq())return 0;
    const center=point(item,fi,0).add(point(item,fi,1)).add(point(item,fi,2)).multiplyScalar(1/3);
    const {position:p,delta:pose,at,count,face}=node;
    const start=p.slice(),v=new Vector3(),origin=new Vector3(),shift=new Vector3();
    const vertices=[],weights=[];
    for(const i of node.ids){
      if(fixed.has(node.groups[i]))continue;
      const d=v.fromArray(p,3*i).distanceTo(center);
      if(d>=radius)continue;
      const t=Math.min(1,2*(1-d/radius));
      vertices.push(3*i);weights.push(t*t*(3-2*t))
    }
    if(!vertices.length)return 0;
    // Try increasingly wide offsets from the same snapshot. Both the
    // cumulative travel from the posed mesh and the patch step are bounded.
    const gap=(rule.gapMM??solver.settings.gapMM)*.001;
    let distance=Math.min(limit,Math.max(gap*2,after.depthMM*.001+gap));
    for(let pass=0;pass<5;pass++){
      for(let j=0;j<vertices.length;j++){
        const k=vertices[j];
        origin.fromArray(pose,k);
        v.fromArray(start,k).addScaledVector(normal,distance*weights[j]);
        shift.copy(v).sub(origin).clampLength(0,node.limit*.001);
        v.copy(origin).add(shift).toArray(p,k)
      }
      solver.f.guard(at,at+count,face,face+node.f.length/3);
      solver.f.refit(node.tree);
      const hit=solver.measure(rule);
      if(hit.crossings<after.crossings&&hit.inside<=after.inside&&
         node.ids.every(i=>v.fromArray(start,3*i).distanceToSquared(origin.fromArray(p,3*i))<=
           (fixed.has(node.groups[i])?0:(limit+2e-7)**2))){
        const hits=adjacent.map(r=>r===rule?hit:solver.measure(r));
        if(hits.every((h,i)=>h.crossings<=adjacent[i].after.crossings&&h.inside<=adjacent[i].after.inside)){
          adjacent.forEach((r,i)=>r.after=hits[i]);
          return after.crossings-hit.crossings
        }
      }
      p.set(start);
      if(distance===limit)break;
      distance=Math.min(limit,distance*1.65)
    }
    solver.f.refit(node.tree);
    return 0
  }
}
