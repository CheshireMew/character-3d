import {NativeStage} from './viewer.mjs';
import {encode} from './clock.mjs';
const post=(name,data)=>fetch('/worker/'+name,{method:'POST',body:data instanceof Blob?data:JSON.stringify(data)});
async function start(){
  const spec=await (await fetch('/worker/request')).json();
  const canvas=document.querySelector('canvas');
  const p=await NativeStage.open(canvas,...spec.size);
  if(spec.action!=null)p.select(spec.action);
  if(spec.options.yaw!=null)p.options.yaw=spec.options.yaw;
  const seconds=spec.seconds??p.duration;
  if(!Number.isFinite(seconds)||seconds<=0||seconds>600)throw Error('导出时长应在 0 到 600 秒之间');
  const report={clip:p.clips[p.index]?.name,actionCount:p.clips.length,seconds};
  for(const frame of spec.frames||[]){
    if(frame>Math.ceil(24*seconds))throw Error('预览帧超过动作时长，可以指定 --seconds 循环动作');
    p.draw((frame-1)/24);
    const png=await new Promise(ok=>canvas.toBlob(ok,'image/png'));
    await post('image/'+frame,png)
  }
  if(spec.format)report.encode=await encode(p,{...spec,seconds,options:p.options},
    (frame,total)=>{if(frame%120===0||frame===total)post('progress',{frame,total})});
  p.dispose();await post('done',report)
}
start().catch(e=>post('fail',String(e.stack||e)));
