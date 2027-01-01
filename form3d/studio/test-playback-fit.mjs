// Run from character-3d with node form3d/studio/test-playback-fit.mjs
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {openGeometry} from './fit-loader.mjs';

const config=JSON.parse(readFileSync('local.json','utf8').replace(/^\uFEFF/,''));
for(const type of ['glb','vrm']){
  const job=JSON.parse(readFileSync('form3d/examples/nyxie-playback-'+type+'.json','utf8'));
  const asset=await openGeometry(job.source,config.modules);
  const T=await import('three'),{Playback}=await import('./motion/playback.mjs');
  const player=new Playback(asset,{version:1,follow:job.follow});
  const {fit,vrm,root}=player;
  assert.equal(fit.rules.length,6);
  const sources=Array.from(fit.meshes.values()).filter(m=>m.saved);
  const base=sources.map(m=>m.position.array.slice());
  const baseline=()=>sources.forEach((m,i)=>assert.deepEqual(m.position.array,base[i]));
  const head=vrm?vrm.humanoid.getNormalizedBoneNode('head'):root.getObjectByName('Head');
  const arm=vrm?vrm.humanoid.getNormalizedBoneNode('leftUpperArm'):root.getObjectByName('UpperArm_L');
  const track=(bone,x,y,z)=>{
    const q=bone.quaternion.clone(),next=q.clone().multiply(new T.Quaternion().setFromEuler(new T.Euler(x,y,z)));
    return new T.QuaternionKeyframeTrack(bone.uuid+'.quaternion',[0,1],[...q.toArray(),...next.toArray()])
  };
  // This clip was not in the file when the solver was constructed.
  player.select(new T.AnimationClip('new-turn',1,[track(head,.12,-.3,.15),track(arm,-.3,.14,-.62)]));
  const mix=vrm?{blinkLeft:1,sad:.76,browInnerUp:.6}:{Blink_L:.33,Arch_L:.5,Brow_R:.65,Smile:.7};
  const shot={expressions:mix};
  const first=player.frame(.72,shot);
  const rotation=head.quaternion.clone();
  const saved=sources.map(m=>m.position.array.slice());
  assert(first.some(row=>row.moved>0));
  // Compare identical input through scalar calls and batched WebAssembly.
  const batches=fit.surfaces.filter(s=>s.projection?.fast?.jobs.size).map(s=>s.projection.fast);
  assert.ok(batches.length);
  const jobs=batches.map(f=>f.jobs);
  for(const f of batches)f.jobs=new Map();
  const single=player.frame(.72,shot);
  assert.deepEqual(single,first);
  sources.forEach((m,i)=>assert.deepEqual(m.position.array,saved[i]));
  batches.forEach((f,i)=>f.jobs=jobs[i]);
  player.frame(.19);
  assert(rotation.angleTo(head.quaternion)>.05);
  player.frame(.72,shot);
  const vector=new T.Vector3(),actual=vector.clone(),inv=new T.Matrix4().copy(root.matrixWorld).invert();
  let error=0;
  for(const rule of fit.rules){
    const {child,ids}=rule;
    for(const i of ids){
      child.mesh.getVertexPosition(i,actual).applyMatrix4(child.mesh.matrixWorld).applyMatrix4(inv);
      error=Math.max(error,actual.distanceTo(vector.fromArray(child.p,3*i))*1000)
    }
  }
  assert(error<.002,'different CPU readback '+error);
  sources.forEach((m,i)=>assert.deepEqual(m.position.array,saved[i]));
  player.frame(.753,shot);
  const held=sources.map(m=>m.position.array.slice());
  player.frame(.753,shot);
  sources.forEach((m,i)=>assert.deepEqual(m.position.array,held[i]));
  player.frame(.72,shot);
  sources.forEach((m,i)=>assert.deepEqual(m.position.array,saved[i]));
  fit.setEnabled(false);baseline();assert.equal(player.frame(.19,shot).length,0);baseline();
  fit.setEnabled(true);player.frame(.72,shot);player.dispose();baseline();
  console.log(type,'new action, mixed face, backward seek, disable and dispose passed. Error mm',error)
}
const T=await import('three'),{LiveFit}=await import('./motion/live-fit.mjs');
const scene=new T.Scene(),sheet=new T.Mesh(new T.PlaneGeometry(.1,.1));
const trim=new T.Mesh(new T.PlaneGeometry(.02,.02));
sheet.name='Support';trim.name='Trim';trim.position.z=.004;
scene.add(sheet,trim);
const item={part:'Trim',against:'Support',method:'attach',max_bind_mm:6,limit_mm:20};
const layer=new LiveFit({scene},{version:1,follow:[item]});
sheet.position.z=.006;sheet.rotation.y=.12;scene.scale.setScalar(1.8);
layer.update();
const orig=new T.Vector3(-.01,.01,.004);
const wanted=orig.clone().applyMatrix4(sheet.matrixWorld);
const point=()=>trim.getVertexPosition(0,new T.Vector3()).applyMatrix4(trim.matrixWorld);
assert(point().distanceTo(wanted)<1e-7);
layer.strength=.5;layer.update();
assert(point().distanceTo(wanted.lerp(orig.clone().multiplyScalar(1.8),.5))<1e-7);
layer.dispose();
assert.throws(()=>new LiveFit({scene},{version:1,follow:[item,item]}),/overlapping/);
assert.throws(()=>new LiveFit({scene},{version:1,follow:[item,{...item,part:'Support',against:'Trim'}]}),/cyclic/);
console.log('Rotating attachment, scene scale, strength and invalid rules passed')

// A hovering strip is collision free. Only an explicit pull should snug it.
sheet.position.z=0;sheet.rotation.y=0;scene.scale.setScalar(1);
for(const method of ['normal','clearance']){
  const follow={part:'Trim',against:'Support',method,gap_mm:1,limit_mm:4,search_mm:6};
  const run=opts=>new LiveFit({scene},{version:1,follow:[{...follow,...opts}]});
  const original=sheet.geometry.attributes.position.array.slice();
  const loose=run({});
  assert.equal(loose.update()[0].moved,0);
  loose.dispose();
  const snug=run({pull_mm:3.5,...method==='clearance'?{rigid:true}:{smooth:2}});
  for(const t of [0,.04,.04,0]){
    snug.update(t);
    assert(Math.abs(point().z-.001)<1e-7);
    assert.deepEqual(sheet.geometry.attributes.position.array,original)
  }
  snug.dispose();
  assert(Math.abs(point().z-.004)<1e-7);
  const capped=run({pull_mm:1});
  assert.equal(capped.update()[0].at_limit,4);
  assert(Math.abs(point().z-.003)<1e-7);
  capped.dispose();
  const missed=run({pull_mm:1,search_mm:2});
  assert.equal(missed.update()[0].moved,0);
  missed.dispose();
  assert.throws(()=>run({pull_mm:5}),/pull_mm/)
}
console.log('Opt-in inward fit, travel caps, search misses and restoration passed')

// A new expression collapses one edge. The guard must be reversible and history independent.
const patch=new T.BufferGeometry();
patch.setAttribute('position',new T.Float32BufferAttribute([0,0,0,.001,0,0,0,.001,0],3));
patch.setIndex([0,1,2]);patch.morphTargetsRelative=true;
patch.morphAttributes.position=[new T.Float32BufferAttribute([0,0,0,-.001,0,0,0,0,0],3)];
const lid=new T.Mesh(patch);lid.name='lid';scene.add(lid);
const sg=new LiveFit({scene},{version:1,follow:[],areas:[{part:'lid',triangles:[0],limit_mm:.22,count:3}]});
const original=patch.attributes.position.array.slice();
lid.morphTargetInfluences[0]=1;
const checkArea=()=>{
  const [r]=sg.update();
  const tri=new T.Triangle(...[0,1,2].map(i=>lid.getVertexPosition(i,new T.Vector3())));
  assert(tri.getArea()>7.5e-8&&r.changed>0&&r.peak_mm<=.22001)
};
checkArea();const fitted=patch.attributes.position.array.slice();
lid.morphTargetInfluences[0]=0;sg.update();assert.deepEqual(patch.attributes.position.array,original);
lid.morphTargetInfluences[0]=1;checkArea();assert.deepEqual(patch.attributes.position.array,fitted);
sg.dispose();assert.deepEqual(patch.attributes.position.array,original);
console.log('Transient area repair and disable passed');
