import * as T from 'three';
import {contactReview} from './motion/contact-audit.mjs';

export function scenario(stage,performanceInput){
  const smooth=x=>x<=0?0:x>=1?1:x*x*(3-2*x);
  const pulse=(t,c,w)=>smooth(1-Math.abs(t-c)/w);
  const {player}=stage,vrm=player.vrm;
  const base=performanceInput(stage);
  const bones=new Map(),world=new T.Quaternion(),local=new T.Quaternion();
  const axis=(x,y,z)=>new T.Quaternion().setFromEuler(new T.Euler(x,y,z,'YXZ'));
  if(!vrm){
    player.root.updateMatrixWorld(true);
    for(const key of ['Spine','Chest','Head',...['L','R'].flatMap(s=>['UpperArm','LowerArm','UpperLeg','LowerLeg'].map(b=>b+'_'+s))]){
      const node=player.root.getObjectByName(key);
      bones.set(key,[node.parent.getWorldQuaternion(new T.Quaternion()),node.quaternion.clone()])
    }
  }
  return seconds=>{
    const phase=seconds%12,t=6-Math.abs(phase-6),wave=phase*Math.PI/6;
    const result=base(t),pose=result.pose??={};
    const set=(key,x,y,z)=>{
      if(vrm){pose[key]=axis(x,y,z).toArray();return}
      const [parent,rest]=bones.get(key);
      world.copy(parent).invert().multiply(axis(x,y,z)).multiply(parent);
      pose[key]=local.copy(world).multiply(rest).toArray()
    };
    const bend=pulse(phase,4,2)+pulse(phase,9,2),twist=Math.sin(2*wave);
    set(vrm?'spine':'Spine',.46*bend,.42*twist,.16*Math.sin(wave));
    set(vrm?'chest':'Chest',.23*bend,.31*twist,0);
    set(vrm?'head':'Head',-.39*bend,-.44*twist,-.09*Math.sin(wave));
    for(const sign of [1,-1]){
      const name=k=>vrm?(sign>0?'left':'right')+k:k+(sign>0?'_L':'_R');
      const reach=pulse(phase,sign>0?2:7,2)+pulse(phase,10.5,1.45);
      const cross=pulse(phase,4.5,1.8)+pulse(phase,8.7,1.45);
      const knee=pulse(phase,sign>0?3.3:8.3,1.6);
      const elbow=.28+1.35*cross+.42*reach;
      set(name('UpperArm'),-.18-.86*cross,sign*(-.24*reach-.35*cross),sign*((vrm?-1.22:-.12)+2.26*reach-.23*cross));
      set(name('LowerArm'),vrm?0:-elbow*.85,sign*(vrm?-elbow:-elbow*.42),0);
      set(name('UpperLeg'),-1.21*knee-.43*bend,.18*sign*knee,sign*(.1*bend-.19*knee));
      set(name('LowerLeg'),1.38*knee+.65*bend,0,0)
    }
    result.yaw=31*Math.sin(wave);
    return result
  }
}

const raf=()=>new Promise(ok=>requestAnimationFrame(ok));
function stats(xs){
  if(!xs.length)return null;
  const sorted=xs.slice().sort((a,b)=>a-b);
  return [.5,.95,.99,1].map(p=>+sorted[Math.ceil(p*sorted.length)-1].toFixed(3))
}
export async function stress(p,spec,draw,send,flush){
  const {player,renderer}=p,c=player.contacts;
  const count=r=>[r.after-r.selfAfter,r.selfAfter];
  await send('bind',{parts:c.nodes.length,checks:c.pairs.length,patches:c.count,
    before:[c.bind.before-c.bind.selfBefore,c.bind.selfBefore],after:count(c.bind)});
  if(spec.time){
    const costs={};
    const timed=(obj,key)=>{
      const orig=obj.update;
      obj.update=function(...args){const start=performance.now(),result=orig.apply(this,args);costs[key]=performance.now()-start;return result};
      return ()=>obj.update=orig
    };
    const restore=[timed(player.fit,'fit'),timed(c,'layers')];
    for(let i=0;i<40;i++){await raf();draw(i*.27)}
    player.select(null);flush();await raf();
    const spans=[],cpu=[],fit=[],layers=[],steps=[],reverse=[],windows=[],hem=[];
    let start=performance.now(),last=start,boundary=start,frame=0,inter=0,self=0,miss=0;
    const resources=()=>({...renderer.info.memory});
    const initial=resources();
    let heldFrames=0,maxHeldMS=0;
    while(true){
      const now=performance.now(),t=(now-start)*.001;
      if(t>=spec.seconds)break;
      if(cpu.length)spans.push(now-last);
      last=now;draw(t);cpu.push(performance.now()-now);
      fit.push(costs.fit);layers.push(costs.layers);
      let age=0;
      for(const region of player.fit.report)age=Math.max(age,region.heldMS??0);
      if(age){heldFrames++;maxHeldMS=Math.max(maxHeldMS,age)}
      const r=c.report;
      inter+=r.inter;self+=r.self;steps.push(r.changeMM);reverse.push(r.reversalMM);hem.push(r.hemMM);
      if(!r.continuous&&cpu.length>1)miss++;
      if(now-boundary>=10000){
        windows.push(+((cpu.length-1-frame)*1000/(now-boundary)).toFixed(2));
        frame=cpu.length-1;boundary=now;
        if(windows.length%3===0)void send('sample',{time:Math.round(t),fps:windows.at(-1),...resources()})
      }
      await raf()
    }
    flush();
    const end=performance.now(),elapsed=end-start;
    const tail=+((cpu.length-frame)*1000/(end-boundary)).toFixed(2);
    if(end-boundary>=10000)windows.push(tail);
    const report={frames:cpu.length,seconds:+(elapsed/1000).toFixed(2),fps:+(cpu.length*1000/elapsed).toFixed(2),
      min10s:windows.length?Math.min(...windows):null,heldFrames,maxHeldMS:+maxHeldMS.toFixed(2),
      windows,over20:spans.filter(x=>x>20).length,over33:spans.filter(x=>x>33.5).length,
      over50:spans.filter(x=>x>50).length,miss,inter,self,initial,final:resources()};
    for(const [key,x] of Object.entries({spans,cpu,fit,layers,steps,reverse,hem}))report[key]=stats(x);
    await send('timing',report);
    for(const fn of restore)fn()
  }
  if(!spec.fps)return;
  player.select(null);
  const checks=new Set([0,2,3.3,4.5,7,8.3,9,10.5].map(t=>Math.round(t*spec.fps)));
  const steps=[],reversals=[];
  let atLimit=0,failed=0,regressedFrames=0;
  const byGroup=Object.fromEntries(c.watch.map(({id})=>[id,[0,0,0]]));
  const totals={raw:[0,0],bound:[0,0],final:[0,0]};
  for(let i=0;i<12*spec.fps;i++){
    draw(i/spec.fps);
    steps.push(c.report.changeMM);reversals.push(c.report.reversalMM);
    if(player.fit.report.some(r=>r.at_limit))atLimit++;
    if(spec.video||spec.stills.includes(i)){
      const image=await new Promise(ok=>renderer.domElement.toBlob(ok,'image/jpeg',.96));
      if(!image)throw Error('No render');
      await send('render/'+i,image)
    }
    if(checks.has(i)){
      const sample=c.audit(),{raw,bound,final}=sample;
      const review=contactReview(c,sample).summary,{watch,regressions}=review;
      if(review.failed)failed++;
      if(regressions.length)regressedFrames++;
      const groups=Object.fromEntries(watch.map(w=>[w.id,[w.raw.crossings,w.bound.crossings,w.final.crossings]]));
      for(const [id,values] of Object.entries(groups))values.forEach((v,i)=>byGroup[id][i]+=v);
      for(const [key,r] of Object.entries({raw,bound,final}))
        count(r).forEach((x,j)=>totals[key][j]+=x);
      await send('crossings',{t:i/spec.fps,raw:count(raw),bound:count(bound),final:count(final),
        watch:groups,skirtAgainstLegs:groups.skirtAgainstLegs,regressedPairs:regressions.length,
        failed:watch.filter(w=>w.failed).map(w=>w.id),
        largestIncrease:regressions.map(r=>[r.part,r.against,r.after.crossings-r.bound.crossings])
          .filter(r=>r[2]>0).sort((a,b)=>b[2]-a[2])[0],
        largest:final.details.sort((a,b)=>b.after.crossings-a.after.crossings).slice(0,2).map(r=>[r.part,r.against,r.after.crossings])})
    }
  }
  await send('motion',{frames:steps.length,audited:checks.size,atLimit,steps:stats(steps),reversals:stats(reversals),
    totals,watch:byGroup,regressedFrames,failed});
  if(failed)throw Error('衣层检查超出配置的上限，详见 crossings')
}
