import {NativeStage} from './viewer.mjs';
import {benchmarkNative,nativeFrames} from './recording.mjs';
import {encode} from './clock.mjs';
import {checkNative} from './motion/native-check.mjs';
async function post(name,data){
  const response=await fetch('/worker/'+name,{method:'POST',body:data instanceof Blob?data:JSON.stringify(data)});
  if(!response.ok)throw Error(await response.text()||'导出请求失败 '+name);
}
async function start(){
  const spec=await (await fetch('/worker/request')).json();
  const canvas=document.querySelector('canvas');
  const p=await NativeStage.open(canvas,...spec.size,undefined,undefined,{...spec.mapping,mode:spec.meshMode});
  if(p.player.travel&&spec.ground)p.player.travel.enabled=spec.ground==='auto';
  if(spec.meshMode&&spec.meshMode!=='off'&&!p.player.contacts)throw Error('请在场景 extras.form3dContacts.layers 指定衣层');
  if(spec.action!=null)p.select(spec.action);
  if(spec.strainMM){
    if(!p.player.contacts?.positions||p.player.contacts.mode!=='correct')throw Error('拉伸约束需要 exact 网格求解器');
    p.player.contacts.strainMM=spec.strainMM
  }
  if(spec.bend)p.player.contacts.configureBend(spec.bend);
  if(spec.drape)p.player.contacts.configureDrape(spec.drape);
  if(spec.options.yaw!=null)p.options.yaw=spec.options.yaw;
  if(spec.options.expressions!=null)p.options.expressions=spec.options.expressions;
  if(spec.options.hide!=null)p.options.hide=spec.options.hide;
  if(spec.options.outlines!=null)p.options.outlines=spec.options.outlines;
  const seconds=spec.seconds??p.duration;
  if(!Number.isFinite(seconds)||seconds<=0||seconds>600)throw Error('导出时长应在 0 到 600 秒之间');
  const report={clip:p.clips[p.index]?.name,actionCount:p.clips.length,seconds};
  report.meshContacts=p.player.contacts?.mode??'off';
  if(spec.benchmark){
    if(p.player.contacts)p.player.contacts.backend=spec.backend;
    p.player.contacts?.preparePreview?.();
    report.playback=await benchmarkNative(p,spec);
    report.triangles=p.renderer.info.render.triangles;
    report.drawCalls=p.renderer.info.render.calls;
    const extension=p.gl.getExtension('WEBGL_debug_renderer_info');
    report.gpu=p.gl.getParameter(extension?.UNMASKED_RENDERER_WEBGL??p.gl.RENDERER);
    p.dispose();await post('done',report);return
  }
  if(spec.check){
    Object.assign(report,await checkNative(p,spec,data=>post('progress',data)));
    p.dispose();await post('done',report);return
  }
  await nativeFrames(p,spec,seconds,async frame=>{
    const png=await new Promise(ok=>canvas.toBlob(ok,'image/png'));
    if(!png)throw Error('无法读取预览画面');
    await post('image/'+frame,png)
  },data=>post('progress',data));
  if(spec.format)report.encode=await encode(p,{...spec,seconds,options:p.options},
    (frame,total)=>{if(frame%120===0||frame===total)post('progress',{frame,total})});
  p.dispose();await post('done',report)
}
start().catch(e=>post('fail',String(e.stack||e)));
