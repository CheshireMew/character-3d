// CLI reader for the same GLTFLoader, spring, cloth and role adapters as the Studio.
import {readFileSync} from 'node:fs';
import {registerHooks,createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
const input=readFileSync(0),cut=input.indexOf(10),q=JSON.parse(input.subarray(0,cut));
const dir=join(q.modules,'node_modules','three');
registerHooks({resolve(s,c,next){
  if(s==='./fusion02-fit.mjs'&&c.parentURL?.endsWith('/roles/nyxie/fusion02.mjs'))
    return {shortCircuit:true,url:new URL('../../assets/presenter/fusion02-fit.mjs',import.meta.url).href};
  if(s==='three'||s.startsWith('three/addons/'))return {shortCircuit:true,url:pathToFileURL(join(dir,
      s==='three'?'build/three.module.js':s.replace('three/addons/','examples/jsm/'))).href};
  return next(s,c)
}});
const req=createRequire(pathToFileURL(join(dir,'package.json')));
globalThis.self=globalThis;
globalThis.createImageBitmap=async blob=>{
  const data=Buffer.from(await blob.arrayBuffer());
  let image;
  try {
    if(data[0]===137)image=req('pngjs').PNG.sync.read(data)
  } catch{}
  if(!image){
    const code='import sys,io,struct;from PIL import Image;i=Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGBA");sys.stdout.buffer.write(struct.pack("<II",*i.size)+i.tobytes())';
    const run=spawnSync(q.python,['-B','-c',code],{input:data,maxBuffer:256*1024*1024,windowsHide:true});
    if(run.status!==0)throw Error('Texture decoding failed '+run.stderr);
    image={width:run.stdout.readUInt32LE(),height:run.stdout.readUInt32LE(4),data:run.stdout.subarray(8)}
  }
  return image
};
const T=await import('three'),{GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js');
const {MotionRig}=await import('./motion/rig.mjs');
const {LiveFit}=await import('./motion/live-fit.mjs');
const {expressionLayer}=await import('./viewer.mjs');
const {Nyxie}=await import('./roles/nyxie/nyxie.mjs');
const bytes=input.subarray(cut+1);
const asset=await new GLTFLoader().parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.length),'');
const root=asset.scene,models=new Map();
const {setupLighting}=await import('./stage.mjs');
const sampleStage=new T.Scene();
setupLighting(sampleStage,root);
root.traverse(o=>{if(o.isMesh)models.set(o.userData.name??o.name,o)});
const meshes=q.names.map(k=>{if(!models.has(k))throw Error('Missing mesh '+k);return models.get(k)});
function describe(m){
  const mat=m.material,tex={};
  let effect=null;
  if(mat.userData?.form3dFinish){
    const shader={fragmentShader:T.ShaderLib.standard.fragmentShader,uniforms:{}};
    mat.onBeforeCompile(shader,null);
    if(shader.fragmentShader.includes('outgoingLight=f3dFinish('))effect=shader.uniforms.f3dKind.value;
  }
  for(const k of ['map','normalMap','metalnessMap','roughnessMap','aoMap','emissiveMap']){
    const t=mat[k];
    if(!t)continue;
    const {width,height,data}=t.image;
    if(!width||!height||!data)throw Error('Unread texture '+m.name);
    const samples=[0,.16,.38,.51,.76,.97].map(x=>{
      const i=Math.floor((width*height-1)*x)*4;
      return Array.from(data.subarray(i,i+4))
    });
    tex[k]={width,height,samples,space:t.colorSpace}
  }
  return {textures:tex,base:[...mat.color.toArray(),mat.opacity],roughness:mat.roughness,
          finish:mat.userData?.form3dFinish??null,effect,unlit:!!mat.isMeshBasicMaterial,
          emissive:mat.emissive?.toArray()??[0,0,0],
          normalScale:mat.normalScale?.x??1,aoStrength:mat.aoMapIntensity??1,
          metal:mat.metalness,alphaTest:mat.alphaTest,blend:mat.transparent,
          doubleSided:mat.side===T.DoubleSide,vertexColors:mat.vertexColors,
          outline:mat.userData?.form3dOutline??null,vertices:m.geometry.attributes.position.count,
          targets:m.morphTargetInfluences?.length??0}
}
const header={version:T.REVISION,materials:Object.fromEntries(meshes.map((m,i)=>[q.names[i],describe(m)])),
              lighting:root.userData?.form3d?.lighting??{},
              lights:sampleStage.children.filter(o=>o.isDirectionalLight).map(l=>({
                 intensity:l.intensity,direction:l.position.toArray(),color:'#'+l.color.getHexString()})),
              clips:asset.animations.map(a=>a.name),frames:[]};
const packets=[];
function snapshot(actor,m){
  m.updateMatrixWorld(true);
  const a=m.geometry.attributes,p=new T.Vector3(),v=new Float64Array(a.position.count*3);
  const rot=new T.Quaternion(),r=new T.Vector3(),d=new T.Vector3(),cross=new T.Vector3(),s=new Float64Array(8);
  const palette=actor?.skin.palette.buffer;
  for(let i=0;i<a.position.count;i++){
    if(!palette||!m.isSkinnedMesh)m.localToWorld(m.getVertexPosition(i,p));
    else {
      // Mirror nyxie.mjs mixdq exactly. Three's stock CPU skinning uses linear matrices.
      T.Mesh.prototype.getVertexPosition.call(m,i,p);
      s.fill(0);
      const first=a.skinIndex.getX(i)*8;
      for(let j=0;j<4;j++){
        let w=a.skinWeight.getComponent(i,j);
        if(!w)continue;
        const b=a.skinIndex.getComponent(i,j)*8;
        let dot=0;
        for(let c=0;c<4;c++)dot+=palette[b+c]*palette[first+c];
        if(dot<0)w=-w;
        for(let c=0;c<8;c++)s[c]+=w*palette[b+c]
      }
      const inv=1/Math.max(Math.hypot(s[0],s[1],s[2],s[3]),1e-5);
      for(let c=0;c<8;c++)s[c]*=inv;
      r.fromArray(s);d.fromArray(s,4);rot.fromArray(s);
      p.applyQuaternion(rot).addScaledVector(d,2*s[3]).addScaledVector(r,-2*s[7]).addScaledVector(cross.crossVectors(r,d),2)
    }
    v[i*3]=p.x*1000;v[i*3+1]=-p.z*1000;v[i*3+2]=p.y*1000
  }
  return Buffer.from(v.buffer)
}
for(const spec of q.clips){
  const clip=asset.animations.find(c=>c.name===spec.name);
  if(!clip)throw Error('Missing clip '+spec.name);
  const actor=root.userData.nyxie?new Nyxie(asset):null;
  const fit=actor?actor.liveFit:LiveFit.from(asset);
  if(actor)actor.deferLiveFit=true;
  fit?.restore();
  const secondary=actor?.data.look?.relax?(await import('./roles/nyxie/fusion02.mjs')).hairMotion(actor):null;
  const rate=actor?.catalog.find(c=>c.code===spec.name)?.fps;
  const layer=actor?null:expressionLayer(root);
  if(spec.face&&actor)actor.setFace(spec.face);
  const dynamics=actor?null:MotionRig.from(root),mixer=actor?.mixer??new T.AnimationMixer(root);
  let action;
  if(actor){actor.play(spec.name,0);action=actor.action}
  else action=mixer.clipAction(clip).reset().play();
  action.setLoop(T.LoopOnce,1);action.clampWhenFinished=true;
  let face=spec.face;
  function tick(t,dt,jump){
    fit?.restore();
    if(spec.voice){
      face={};
      for(const [k,values] of Object.entries(spec.voice.curves)){
        const pos=Math.min(t*spec.voice.fps,values.length-1),i=Math.floor(pos);
        face[k]=T.MathUtils.lerp(values[i],values[Math.min(i+1,values.length-1)],pos-i)
      }
      actor?.setFace(face)
    }
    if(actor){
      if(jump)actor.seek(t);else actor.update(dt)
    } else{
      layer.restore();dynamics?.restore();action.paused=false;mixer.setTime(t);
      if(face!=null)layer.apply(face);
      dynamics?.update(t)
    }
    root.updateMatrixWorld(true)
  }
  let prev=0;
  for(const [t,mode] of spec.schedule){
    if(mode==='play'){
      for(let tt=prev+1/spec.fps;tt<t-1e-7;tt+=1/spec.fps){tick(tt,tt-prev,false);prev=tt}
    }else dynamics?.reset();
    tick(t,t-prev,mode!=='play');prev=t;
    secondary?.frame({code:spec.name,face:face??{},seconds:t,body:t*rate});
    const fitReport=fit?.update(t);
    const live=actor?actor.extraMotion:dynamics!=null;
    header.frames.push({name:spec.name,seconds:t,bodySeconds:action.time,mode,driver:actor?'nyxie':live?'form3dMotion':'tracks',
      faceControls:face??{},mouth:actor?.parts.Mouth?.morphTargetInfluences?.slice(),
      areas:fitReport?.filter(r=>r.method==='area'),
      active:live,earHair:!!secondary,colliders:actor?actor.collision:dynamics?.shapes.length??0,
      springs:dynamics?.springs.length??0,fabrics:dynamics?.fabric.length??0});
    for(const m of meshes)packets.push(snapshot(actor,m))
  }
  fit?.dispose();layer?.restore();actor?.before();dynamics?.reset();mixer.stopAllAction();mixer.uncacheRoot(root)
}
process.stdout.write(JSON.stringify(header)+'\n');
for(const packet of packets)process.stdout.write(packet)
