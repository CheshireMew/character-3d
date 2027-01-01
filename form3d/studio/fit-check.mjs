// Sample the actual Three.js output, independently of the solver's pose cache.
import {readFileSync} from 'node:fs';
import {openGeometry} from './fit-loader.mjs';
const request=JSON.parse(readFileSync(0,'utf8'));
const asset=await openGeometry(request.file,request.modules,request.prefix);
const {Playback}=await import('./motion/playback.mjs');
const {contactReview}=await import('./motion/contact-audit.mjs');
const {resolver}=await import('./motion/live-fit.mjs');
const {Vector3,Matrix4}=await import('three');
const {triangles}=await import('./motion/fit-surface.mjs');
const player=new Playback(asset),{root,fit}=player;
const {contacts}=player,rules=fit?.rules??[];
const mapping=root.userData.form3dContacts;
if(mapping?.watch&&(!contacts||contacts.mode==='off'))throw Error('不能在衣层碰撞关闭时执行 watch');
if(mapping&&mapping.enabled!==false&&mapping.mode!=='off'&&!contacts)throw Error('未匹配到可检查的衣层，请显式指定 layers');
if(!fit&&!contacts)throw Error('No active fitting or contact rules found');
if(contacts)contacts.verify=true;
const resolve=resolver(asset);
const protectedParts=(request.protect??[]).map(({part,primitive})=>{
  const mesh=resolve(part,primitive),n=mesh.geometry.attributes.position.count;
  const targeted=!!fit?.meshes.get(mesh)?.saved;
  return {part,primitive,targeted,model:{mesh},ids:Uint32Array.from({length:n},(_,i)=>i)}
});
const packets=[],arrays=[];
function send(data,kind){
  const i=arrays.length;
  arrays.push([kind,data.length]);
  packets.push(Buffer.from(data.buffer,data.byteOffset,data.byteLength));
  return i
}
const topology=new Map();
function region(model,ids,f){
  const remap=new Int32Array(model.size).fill(-1);
  ids.forEach((id,i)=>remap[id]=i);
  const faces=[];
  for(let j=0;j<f.length;j+=3){
    const a=remap[f[j]],b=remap[f[j+1]],c=remap[f[j+2]];
    if(a>=0&&b>=0&&c>=0)faces.push(a,b,c)
  }
  const index=send(Int32Array.from(faces),'i');
  return {model,ids,index}
}
for(const rule of rules){
  const {child,ids,surface}=rule;
  if(!topology.has(surface))topology.set(surface,region(surface.parent,surface.ids,surface.f));
  topology.set(rule,region(child,ids,triangles(child.mesh)))
}
const inv=new Matrix4(),mat=new Matrix4(),v=new Vector3();
function sample({model,ids}){
  const result=new Float64Array(ids.length*3);
  mat.multiplyMatrices(inv,model.mesh.matrixWorld);
  for(let k=0;k<ids.length;k++){
    model.mesh.getVertexPosition(ids[k],v);
    v.applyMatrix4(mat).multiplyScalar(1000).toArray(result,k*3)
  }
  return result
}
let clip;
const checks=[];
for(const spec of request.checks){
  if(clip!==spec.clip){clip=spec.clip;player.select(clip)}
  const report=await player.frame(spec.seconds??0,spec);
  inv.copy(root.matrixWorld).invert();
  const after=new Map();
  for(const [key,reg] of topology)after.set(key,sample(reg));
  // Undo only contact and fitting offsets on this pose. Resetting the player
  // here would also discard the release history and bias the following frame.
  const dressed=protectedParts.map(sample);
  const review=contacts&&contactReview(contacts);
  contacts?.restore();
  const fitted=contacts?rules.map(r=>sample(topology.get(r))):null;
  fit?.restore();
  // The fit limit refers to LiveFit alone, whose input already includes the
  // bind repair. Protected parts and end-to-end clearances need the original.
  const bound=contacts?.applied?rules.map(r=>sample(topology.get(r))):null;
  contacts?.setBind?.(false);
  const protectedRows=protectedParts.map((entry,i)=>{
    const {part,primitive,targeted,ids}=entry,base=sample(entry),end=dressed[i];
    let peak_mm=0,vertex=null;
    for(let j=0;j<end.length;j+=3){
      const delta=Math.hypot(end[j]-base[j],end[j+1]-base[j+1],end[j+2]-base[j+2]);
      if(!Number.isFinite(delta))throw Error('Invalid protected pose '+part);
      if(delta>peak_mm){peak_mm=delta;vertex=j/3}
    }
    return {part,primitive,targeted,vertices:ids.length,peak_mm,vertex}
  });
  const rows=[];
  for(const [i,rule] of rules.entries()){
    const part=topology.get(rule),before=sample(part),end=fitted?.[i]??after.get(rule),{surface,ids,child}=rule;
    const start=bound?.[i]??before,final=after.get(rule);
    let peak=0,error=0,finalPeak=0;
    for(let k=0;k<ids.length;k++){
      const j=k*3;
      peak=Math.max(peak,Math.hypot(end[j]-start[j],end[j+1]-start[j+1],end[j+2]-start[j+2]));
      finalPeak=Math.max(finalPeak,Math.hypot(final[j]-before[j],final[j+1]-before[j+1],final[j+2]-before[j+2]));
      for(let d=0;d<3;d++)error=Math.max(error,Math.abs(end[j+d]-1000*child.p[ids[k]*3+d]))
    }
    if(!Number.isFinite(error)||error>.002||peak>rule.r.limit_mm+.002)
      throw Error('Player readback mismatch '+rule.id+' '+error+' mm');
    const view=rule.method==='clearance'?{direction:rule.direction,reach:rule.r.search_mm??rule.r.limit_mm+rule.r.gap_mm}:{};
    rows.push({...report[i],...view,peak_mm:peak,final_peak_mm:finalPeak,error_mm:error,before:send(before,'d'),after:send(final,'d'),
      faces:part.index,target_faces:topology.get(surface).index})
  }
  for(const s of fit?.surfaces??[]){
    const target=send(after.get(s),'d');
    // In a stack (skin -> shirt -> jacket) the support can move too.
    const target_before=s.parent.saved||player.contacts?send(sample(topology.get(s)),'d'):target;
    fit.rules.forEach((r,i)=>{if(r.surface===s)Object.assign(rows[i],{target,target_before})})
  }
  checks.push({input:spec,objects:rows,protected:protectedRows,...review&&{contacts:review.summary}})
}
player.dispose();
process.stdout.write(JSON.stringify({arrays,checks,vrm:!!player.vrm})+'\n');
for(const b of packets)process.stdout.write(b);
