import {audit,probes,clothReader} from './inspection.mjs';
import {MeshStats} from './mesh-contacts.mjs';
import {transitionPair} from '../continuity.mjs';
import {takes} from '../roles/nyxie/reactions14.mjs';

const limits={backDeg:24,forwardDeg:36,sideDeg:16,kneeDeg:148,belowMM:3,ankleDegPerSecond:490,
  flatBandMM:2.5,flatDriftMM:6,thighRollDeg:12,fingerGapMM:3,residualMM:.17,edgeStretch:2.2,edgeGrowthMM:6};
function routes(p,cmd){
  const a=p.actor;
  if(cmd.performanceCheck)return [{code:cmd.id,frames:p.timeline.count,fps:p.timeline.fps,performance:true}];
  if(cmd.action)return [p.motion];
  if(!cmd.transitions)return a.catalog;
  const names=a.catalog.map(m=>m.code);
  const selected=cmd.transitions==='all'?names.flatMap(x=>names.filter(y=>y!==x).map(y=>x+':'+y)):
    [...new Set(cmd.transitions.split(','))];
  return selected.map(code=>{
    const [from,to,...extra]=code.split(':');
    if(!to||extra.length)throw Error('切换格式为 lowlook:spring,spring:lowlook');
    const route=transitionPair(p.library,from,to,24,p.options.variation);
    return {...route,code,route}
  })
}

function samples(item,at,continuous){
  const range=(lo,hi)=>Array.from({length:hi-lo+1},(_,k)=>lo+k);
  if(!item.route)return continuous?range(0,item.frames-1):[at];
  const [a,b]=item.moves,boundary=a.end-.5,width=a.out||0;
  const first=Math.floor(boundary-width),last=Math.ceil(boundary+width);
  if(continuous||takes[a.code]||takes[b.code]){
    // In a bulk scan, warm up the overlap locally. Continuous mode also
    // advances every preceding frame for the full cloth/secondary history.
    return range(continuous?0:Math.max(0,first-8),Math.min(item.frames-1,last+6))
  }
  return [...new Set([0,.25,.5,.75,1].map(t=>first+Math.round((last-first)*t)))]
}

export async function checkMotion(p,cmd,progress){
  const a=p.actor,tested=[],items=routes(p,cmd),read=probes(a);
  const {id,face,eyes,hair,earTufts,body,quality,hairControls}=a.data.look;
  const rig={id,face,eyes,hair,earTufts,body,quality,hairControls:hairControls?.length??0,
    joints:a.bones.length,faceChannels:p.library.names.length};
  const all=!cmd.transitions&&!cmd.action&&!cmd.performanceCheck;
  const types={},flags={},maxima={},events=[],clothStretch=[];
  let count=0,lastUpdate=performance.now(),seamFrames=0,supportFrames=0,constraints=0;
  const mesh=new MeshStats(true);
  for(const item of items){
    if(item.performance)p.solo(null);
    else if(item.route){p.solo(null);p.motion=item.route}
    else p.solo(item.code);
    const at=Math.min(item.frames-1,Math.max(0,(item.peak??p.library.peaks[item.code]??Math.round(item.frames/2))-1));
    const frames=samples(item,at,cmd.continuous);
    const stats=audit(limits);
    const cloth=cmd.continuous && frames.length>1 && p.meshContacts?.nodes
      ?clothReader(p.meshContacts.nodes,limits):null;
    let travel=null;
    const local=new MeshStats();
    let overlapMm=0,worstFrame=null,clothMM=0,pair=null,last=null,lastCode=null,aimFrames=0,limited=0,mouthFrames=0;
    for(const i of frames){
      const cut=item.route&&item.kind==='cut'&&i===item.moves[0].end;
      if(cut){p.last=null;a.cloth.reset();last=null}
      const f=p.draw(i/item.fps,{simulationOnly:true});
      if(!a.bones.every(b=>b.matrixWorld.elements.every(Number.isFinite)))throw Error('骨骼数值异常 '+item.code);
      if(item.performance&&lastCode!==f.code){events.push({frame:i+1,code:f.code});lastCode=f.code}
      if(f.face&&Object.values(f.face).some(x=>!Number.isFinite(x)))throw Error('表情数值异常 '+item.code+' / '+(i+1));
      if(f.face?.Jaw_Open>.01)mouthFrames++;
      if(f.aim?.hold&&f.aim.reach>.9999){
        aimFrames++;if(f.aim.limited)limited++;
        stats.visitAim(f.aim.distance,i+1)
      }
      if(!a.collision||!a.contacts.last)throw Error('碰撞未运行 '+item.code);
      stats.visitContacts(a.contacts.last,i+1);
      const contact=a.contacts.last.afterMM;
      if(contact>overlapMm){
        overlapMm=contact;worstFrame=i+1;
        const c=a.contacts,{index}=c.deepest();
        if(index>=0)pair=[0,1].map(k=>c.balls[c.pairs[index+k]].bone.name)
      }
      for(const c of a.cloth.cells){
        const d=c.x.length()/a.scale;
        if(!Number.isFinite(d)||d>c.max+1e-6)throw Error('衣装摆幅异常 '+item.code+' / '+c.name);
        clothMM=Math.max(clothMM,d*1000)
      }
      const m=read();
      const path=a.groundMotion?.paths.get(a.action.getClip());
      if(path)travel={...path,applied:a.groundMotion.current===path};
      local.visit(p.meshContacts?.report,item.code,i+1);
      mesh.visit(p.meshContacts?.report,item.code,i+1);
      p.meshContacts?.drape?.sample(mesh,item.code,i+1,cut);
      if(cloth&&p.meshContacts.report)cloth.visit(i+1,cut);
      stats.visit(m,i+1,last===i-1?1/item.fps:0,f.fingerSupport);
      last=i;
      if(performance.now()-lastUpdate>6000){
        await progress({checked:tested.length,code:item.code,frame:i+1});lastUpdate=performance.now()
      }
    }
    count+=frames.length;
    if(cloth)for(const risk of cloth.result())clothStretch.push({code:item.code,...risk});
    const data=stats.result(),warn=Object.keys(data.warnings);
    seamFrames+=data.seamFrames;supportFrames+=data.supportFrames;
    constraints=Math.max(constraints,data.constraints);
    for(const k of warn)flags[k]=(flags[k]??0)+data.warnings[k].count;
    for(const [k,v] of Object.entries(data.maxima))if(!maxima[k]||maxima[k].value<v.value)maxima[k]={...v,code:item.code};
    const mode=item.kind&&item.route?item.kind:item.performance?'performance':'action';
    types[mode]=(types[mode]??0)+1;
    const row={code:item.code,mode,fps:item.fps,overlapMm,worstFrame,pair,clothMM,
      frames:frames.length,first:frames[0]+1,last:frames.at(-1)+1,
      ...!item.route&&!item.performance&&{frame:at+1},...item.performance&&{mouthFrames},...aimFrames&&{aimFrames,limited}};
    if(item.route)row.boundary=item.moves[0].end;
    if(travel)row.travel=travel;
    if(local.frames){
      if(cmd.transitions==='all')delete local.worst;
      row.mesh=local
    }
    if(frames.length!==frames.at(-1)-frames[0]+1)row.sampleFrames=frames.map(i=>i+1);
    if(cmd.transitions!=='all')Object.assign(row,data);
    else if(warn.length)row.warnings=data.warnings;
    tested.push(row)
  }
  delete a.inspectSeams;p.gl.finish();p.solo(null);
  if(all&&(new Set(tested.map(x=>x.code)).size!==Object.keys(p.library.clips).length||
    !tested.every(x=>Object.hasOwn(p.library.clips,x.code))))throw Error('动作与登记库不符');
  const motion={frames:count,types,rig,limits,maxima,mesh,warningSamples:flags,needsReview:!!(Object.keys(flags).length||mesh.residualFrames||clothStretch.length),
    ...cmd.continuous&&mesh.frames&&{clothStretch},
    supportFrames,seams:{frames:seamFrames,constraints},
    peakOverlapMM:Math.max(...tested.map(v=>v.overlapMm)),peakDrapeMM:Math.max(...tested.map(v=>v.clothMM)),
    ...(events.length?{events}:{}),scope:'骨骼、鞋底、指尖、碰撞体及已登记网格的姿势采样。网格报告分别统计交叉面和内部顶点，未判定最终可见性。'};
  return {checked:tested,motion}
}
