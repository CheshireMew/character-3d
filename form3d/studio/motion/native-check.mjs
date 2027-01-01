import {MeshStats} from './mesh-contacts.mjs';
import {contactReview} from './contact-audit.mjs';

// No drawing. Use the same player and clock as a native clip or GLB preview.
export async function checkNative(stage,spec,progress){
  const {player,clips}=stage,checked=[],mesh=new MeshStats(true),fps=24;
  const picks=spec.action!=null?[stage.index]:clips.length?clips.map((_,i)=>i):[-1];
  let frames=0,last=performance.now();
  if(player.contacts)player.contacts.verify=true;
  for(const index of picks){
    stage.select(index);
    const seconds=spec.seconds??stage.duration;
    if(!Number.isFinite(seconds)||seconds<=0||seconds>600)throw Error('动作检查时长应在 0 到 600 秒之间');
    const count=Math.max(1,Math.ceil(seconds*fps-1e-6));
    const first=spec.continuous?0:Math.floor((count-1)/2),end=spec.continuous?count:first+1;
    const code=clips[index]?.name||String(index),local=new MeshStats();
    for(let k=first;k<end;k++){
      await player.frame(k/fps,{expressions:stage.options.expressions,pose:stage.options.pose});
      const result=player.contacts&&contactReview(player.contacts)?.report;
      local.visit(result,code,k+1);
      mesh.visit(result,code,k+1);
      player.contacts?.drape?.sample(mesh,code,k+1);
      if(performance.now()-last>6000){
        await progress({code,frame:k+1,total:count});last=performance.now()
      }
    }
    frames+=end-first;
    const path=player.travel?.paths.get(clips[index]);
    checked.push({code,index,fps,first:first+1,last:end,frames:end-first,mesh:local,
      ...path&&{travel:{...path,applied:player.travel.current===path}}})
  }
  const coverage=mesh.checked?'checked':spec.meshMode==='off'||player.contacts?.mode==='off'?'disabled':'unconfigured';
  return {simulationOnly:true,checked,motion:{frames,mesh,coverage,needsReview:!mesh.checked||!!mesh.residualFrames||!!mesh.regressionFrames,
    scope:'通用角色的已登记网格与行走轨迹。未识别衣层会报告缺少配置。'}}
}
