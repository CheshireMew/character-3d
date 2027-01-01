// The same continuous inputs drive the timed render and the separate geometry pass.
import * as T from 'three';
import {NativeStage} from './viewer.mjs';
import {triangles} from './motion/fit-surface.mjs';

const send=async(name,data)=>{
  const post=()=>fetch('/'+name,{method:'POST',body:data instanceof Blob||ArrayBuffer.isView(data)?data:JSON.stringify(data)});
  let response;
  try{response=await post()}catch(error){
    if(!name.startsWith('render/'))throw error;
    // The encoder deduplicates by frame number if only the reply was lost.
    response=await post()
  }
  if(!response.ok)throw Error(await response.text())
};
const raf=()=>new Promise(ok=>requestAnimationFrame(ok));
const smooth=x=>x<=0?0:x>=1?1:x*x*(3-2*x);
const pulse=(t,c,w)=>smooth(1-Math.abs(t-c)/w);
const seconds=6;
function performanceInput(stage){
  const player=stage.player;
  stage.select(-1);
  const mixer=new T.AnimationMixer(player.root);
  const clips=player.vrm?[]:['hello','think','laugh','thanks'].map(name=>{
    const clip=stage.clips.find(c=>c.name===name);
    const a=mixer.clipAction(clip).play();
    a.paused=true;
    return a
  });
  return t=>{
    const x=t/1.5;
    const weights=[0,1,2,3].map(i=>(i?smooth((x-i+.19)/.38):1)*(i===3?1:1-smooth((x-i-.81)/.38)));
    player.restore();
    for(const [i,action] of clips.entries()){
      action.enabled=weights[i]>0;
      action.setEffectiveWeight(weights[i]);
      action.time=Math.max(0,Math.min(action.getClip().duration-.01,t-1.5*i+[.48,.81,.52,.51][i]))
    }
    if(clips.length)mixer.update(0);
    const left=pulse(t,.88,.21)+pulse(t,2.36,.29)+pulse(t,3.87,.19)+pulse(t,5.25,.3);
    const right=pulse(t,.91,.24)+pulse(t,2.4,.25)*.4+pulse(t,3.87,.19)+pulse(t,5.23,.23);
    const joy=.5-.48*Math.cos(1.7*t),brow=.49+.48*Math.sin(t*3.4),frown=.5+.49*Math.cos(t*2.7);
    const mouth=.32+.28*Math.sin(12*t),lift=pulse(t,1.1,1.1)+pulse(t,4.95,1.05),other=pulse(t,2.92,1.2)+pulse(t,5,1);
    if(!player.vrm)return {expressions:{Blink_L:left,Blink_R:right,Joy_R:joy*.23*(1-right),
      Brow_L:brow*.76,Arch_R:frown*.77,Smile:joy*.8,Jaw_Open:mouth*.58}};
    const q=(a,b,c)=>new T.Quaternion().setFromEuler(new T.Euler(a,b,c)).toArray();
    const pose={head:q(.1*Math.sin(4*t),.48*Math.sin(2.2*t),.15*Math.sin(3*t)),
      spine:q(.06*Math.sin(3*t),.18*Math.sin(2.4*t),0),
      leftUpperArm:q(-.4*lift,0,-1.15+.48*lift),leftLowerArm:q(0,-.22-1.05*lift,0),
      rightUpperArm:q(-.34*other,0,1.14-.44*other),rightLowerArm:q(0,.18+.99*other,0)};
    return {pose,expressions:{blinkLeft:left,blinkRight:right,browInnerUp:brow,
      browDownRight:.4*frown,happy:.75*joy,sad:.7*(1-joy),aa:mouth,ou:.28*(1-mouth)}}
  }
}
function geometry(fit){
  const regs=[],faces=[];
  function register(model,ids,indices){
    const local=new Int32Array(model.size).fill(-1),f=[];
    ids.forEach((v,k)=>local[v]=k);
    for(let j=0;j<indices.length;j+=3){
      const a=local[indices[j]],b=local[indices[j+1]],c=local[indices[j+2]];
      if(a>=0&&b>=0&&c>=0)f.push(a,b,c)
    }
    faces.push(Int32Array.from(f));
    return regs.push({model,ids})-1
  }
  const supports=fit.surfaces.map(s=>register(s.parent,s.ids,s.f));
  const pairs=fit.rules.map(r=>({id:r.id,a:register(r.child,r.ids,triangles(r.mesh)),b:supports[fit.surfaces.indexOf(r.surface)]}));
  const sizes=regs.map(({ids},i)=>[ids.length,faces[i].length]);
  const points=new Float64Array(sizes.reduce((n,[v])=>n+v*3,0));
  const v=new T.Vector3(),mat=new T.Matrix4();
  const previous=new Map();
  return {
    async init(){await send('topology',{pairs,sizes});await send('faces',new Blob(faces))},
    async frame(n){
      let k=0,error=0;
      for(const {model,ids} of regs){
        mat.multiplyMatrices(fit.inverse,model.mesh.matrixWorld);
        for(const i of ids){
          model.mesh.getVertexPosition(i,v).applyMatrix4(mat);
          error=Math.max(error,Math.abs(v.x-model.p[3*i]),Math.abs(v.y-model.p[3*i+1]),Math.abs(v.z-model.p[3*i+2]));
          v.multiplyScalar(1000).toArray(points,k);k+=3
        }
      }
      if(!(error<.000002))throw Error('Readback error '+error);
      // Remove the underlying motion. Measure the largest per-vertex change in
      // correction and its second difference, including changes in direction.
      const rows=fit.rules.map((r,i)=>{
        const state=previous.get(r)??[new Float64Array(3*r.ids.length),new Float64Array(3*r.ids.length)];
        previous.set(r,state);
        const [last,speed]=state,axis=r.direction??r.bendDirection;
        let step=0,accel=0,reversal=0;
        for(let j=0;j<r.ids.length;j++){
          let s=0,a=0,old=0,net=0;
          for(let d=0;d<3;d++){
            const h=j*3+d,value=r.amount[j]*1000*(axis?axis[d]:r.dirs[h]);
            const diff=value-last[h],dd=diff-speed[h];
            old+=speed[h]*speed[h];net+=(diff+speed[h])**2;
            s+=diff*diff;a+=dd*dd;last[h]=value;speed[h]=diff
          }
          step=Math.max(step,s);accel=Math.max(accel,a)
          reversal=Math.max(reversal,(Math.sqrt(s)+Math.sqrt(old)-Math.sqrt(net))*.5)
        }
        const item=fit.report[i];
        if(!Number.isFinite(step+accel+reversal)||item.peak_mm>r.r.limit_mm+.002)throw Error('Invalid displacement '+r.id);
        return [item.peak_mm,item.at_limit,n?Math.sqrt(step):0,n>1?Math.sqrt(accel):0,n>1?reversal:0]
      });
      await send('frame/'+n,new Blob([points,new Float64Array(rows.flat())]))
    }
  }
}
const pct=(xs,p)=>+xs.slice().sort((a,b)=>a-b)[Math.ceil(xs.length*p)-1].toFixed(2);
async function run(){
  const spec=await (await fetch('/spec')).json(),canvas=document.querySelector('canvas');
  const p=await NativeStage.open(canvas,...spec.size,null,{version:1,follow:spec.follow},{contacts:spec.contacts});
  const {gl,player,liveFit:fit}=p;
  const gpu=gl.getExtension('WEBGL_debug_renderer_info');
  const mats=new Set(),textures=new Set();
  player.root.traverse(m=>{
    if(!m.isMesh)return;
    for(const mat of [m.material].flat()){
      mats.add(mat);
      for(const v of Object.values(mat))if(v?.isTexture)textures.add(v);
      for(const u of Object.values(mat.uniforms??{}))if(u?.value?.isTexture)textures.add(u.value)
    }
  });
  const suite=spec.layers?await import('./fit-stress.mjs'):null;
  const input=suite?suite.scenario(p,performanceInput):performanceInput(p);
  p.scene.background=new T.Color(0xe8e4ef);
  p.center.set(0,1.34,0);p.extent.set(.86,.92,.45);p.radius=1.08;
  if(suite){p.center.set(0,1.04,0);p.extent.set(1.2,1.55,.75);p.radius=1.45}
  const draw=t=>p.draw(t,input(t));
  const flush=()=>gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(4));
  draw(0);flush();
  if(!textures.size||[...textures].some(t=>!t.image?.width)||gl.getError()!==gl.NO_ERROR)throw Error('Missing texture or WebGL error');
  const info={gpu:gpu?gl.getParameter(gpu.UNMASKED_RENDERER_WEBGL):gl.getParameter(gl.RENDERER),
    size:spec.size,materials:mats.size,mtoon:[...mats].filter(m=>m.isMToonMaterial).length,textures:textures.size,
    calls:p.renderer.info.render.calls,triangles:p.renderer.info.render.triangles,
    acceleration:fit.surfaces.map(s=>!!(s.projection?.accelerated||s.near?.fast)),
    batchRules:fit.surfaces.reduce((n,s)=>n+(s.projection?.fast?.jobs.size??0),0)};
  await send('info',info);
  if(suite)await suite.stress(p,spec,draw,send,flush);
  else if(spec.time){
    const solve=fit.update.bind(fit);
    let cost=0;
    fit.update=(...args)=>{const a=performance.now(),res=solve(...args);cost=performance.now()-a;return res};
    for(let j=0;j<22;j++){await raf();draw((j%20)*.27)}
    flush();
    const spans=[],cpu=[],fitTime=[];
    await raf();const start=performance.now();
    let last=start;
    while(true){
      const now=performance.now(),t=(now-start)*.001;
      if(t>=seconds)break;
      if(cpu.length)spans.push(now-last);
      last=now;draw(t);cpu.push(performance.now()-now);fitTime.push(cost);
      await raf()
    }
    flush();const elapsed=performance.now()-start;
    const stats={frames:cpu.length,ms:+elapsed.toFixed(1),fps:+(cpu.length*1000/elapsed).toFixed(2),
      over33:spans.filter(x=>x>33.5).length,over50:spans.filter(x=>x>50).length};
    for(const [key,values] of Object.entries({frame:spans,cpu,fit:fitTime}))stats[key]=[pct(values,.5),pct(values,.95),pct(values,1)];
    await send('timing',stats);fit.update=solve
  }
  if(!suite&&spec.fps){
    player.select(null);
    const geo=geometry(fit);
    await geo.init();
    for(let n=0;n<seconds*spec.fps;n++){
      const t=n/spec.fps;draw(t);
      if(spec.video||spec.stills.includes(n)){
        const image=await new Promise(ok=>canvas.toBlob(ok,'image/jpeg',.96));
        if(!image)throw Error('No render');
        await send('render/'+n,image)
      }
      await geo.frame(n)
    }
  }
  flush();
  if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL error');
  p.dispose();await send('done',{})
}
run().catch(e=>send('fail',String(e.stack??e)))
