// node --test form3d/studio/physics.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';

const config=JSON.parse(readFileSync(new URL('../../local.json',import.meta.url),'utf8').replace(/^\uFEFF/,''));
const three=new URL('three.module.js',pathToFileURL(config.three)).href;
registerHooks({resolve:(s,c,next)=>s==='three'?{url:three,shortCircuit:true}:next(s,c)});
const T=await import('three');
const {Playback}=await import('./motion/playback.mjs');
const {MeshContacts}=await import('./motion/mesh-contacts.mjs');
function mesh(name,coords){
  const m=new T.Mesh(new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute(coords,3)));
  m.name=name;return m
}
const body=[-1,-1,0,1,-1,0,0,1,0],under=[-.2,-.2,-.002,.2,-.2,.002,0,.2,-.002];

const {PhysicsTake,attachTake}=await import('./motion/physics-take.mjs');

function memoryStore(){
  const records=new Map();
  return (opts={})=>{
    const t=new PhysicsTake({backend:'cpu',...opts},{count:5});
    const read=t.read.bind(t);
    t.read=async (key,indexed)=>{
      if(!indexed&&t.range&&t.frame>=t.range[0]&&t.frame<=t.range[1])return read(key);
      return records.get(key)
    };
    t.save=async(key,value)=>{records.set(key,value.buffer.slice(0))};
    return t
  }
}
test('resume, one-frame rebuild, exact history and invalidation to a cut',async()=>{
  const create=memoryStore();
  async function run({end=5,edit=false,...opts}={}){
    const scene=new T.Scene(),item=mesh('Dress',under);
    scene.add(mesh('Body',body),item);
    const s=MeshContacts.from({scene}),take=s.take=create(opts),out=[];
    await take.open({meshContacts:s},{physicsVersion:'physics-1',count:5,fps:60,options:{edit}});
    for(let i=0;i<end;i++){
      await take.start(i);
      item.position.z=(edit&&i===1?.0001:0)+i*.00001;
      const report=await s.update({time:i/60,clip:i<3?'first':'next'});
      out.push([report,Array.from(item.geometry.attributes.position.array)])
    }
    await take.finish();s.dispose();
    return {take,out}
  }
  const ref=await run({bake:'off'});
  const first=await run({end:2});assert.equal(first.take.mesh.computed,2);
  const resume=await run();
  assert.equal(resume.take.mesh.reused,2);
  assert.deepEqual(resume.out,ref.out);
  const replay=await run();
  assert.equal(replay.take.mesh.indexed,5);assert.deepEqual(replay.out,ref.out);
  const partial=await run({rebake:[3,3]});
  assert.equal(partial.take.mesh.indexed,3);
  assert.equal(partial.take.mesh.reused,4);assert.deepEqual(partial.out,ref.out);
  const edit=await run({edit:true});
  assert.equal(edit.take.mesh.computed,2);
  assert.deepEqual(edit.out,(await run({edit:true,bake:'off'})).out);
  assert.equal(edit.take.summary().audit.continuousFrames,3)
});
test('native rig restores spring/fabric velocities when resuming across a missing frame',async()=>{
  const create=memoryStore();
  async function run(end,opts={}){
    const scene=new T.Scene(),parent=new T.Bone(),a=new T.Bone(),b=new T.Bone();
    parent.name='base';a.name='tip';b.name='fold';scene.add(parent);parent.add(a,b);
    b.position.y=1;a.position.x=1;
    scene.userData.form3dMotion={springs:[{node:'tip',tail:[0,1,0],gravity:[0,-1,0]}],
      fabrics:[{particles:[{node:'base',invMass:0},{node:'fold'}],links:[[0,1]],radius:.01}]};
    const player=new Playback({scene,animations:[]}),take=create(opts),out=[];
    const close=attachTake({player},take);
    try{
      for(let i=0;i<end;i++){
        take.frame=i+1;parent.position.x=i*.01;
        await player.frame(i/60);
        out.push([a.quaternion.toArray(),b.position.toArray()])
      }
    }finally{close();player.dispose()}
    return {out,take}
  }
  const ref=await run(5,{bake:'off'});
  await run(3);
  const resume=await run(5);
  assert.equal(resume.take.rig.reused,3);assert.deepEqual(resume.out,ref.out)
});
test('a complete take restores accessory controls and worker results before display',async()=>{
  const {MotionSchedule}=await import('./motion/schedule.mjs');
  const create=memoryStore(),schedule=new MotionSchedule();
  const sample=async take=>{
    schedule.take=take;
    const state=new T.Vector3();
    take.integrate('pivot',[state],()=>state.set(.012,2,3));
    const task=schedule.begin(true);
    let actual;
    task.submit(null,[],3,a=>{actual=Array.from(a)},()=>{actual=[6,4,3];return new Float32Array(actual)});
    await task.finish(()=>{});
    return [state.toArray(),actual]
  };
  const first=create();first.row={mesh:'sample'};
  const pose=await sample(first);
  assert.equal(first.jobs.computed,1);
  const other=create();other.schedule=[first.row];other.entries=[{}];other.pending=new Map();
  await other.start(0);
  // No mesh sample was written. An incomplete index cannot enable replay.
  assert.equal(other.fast,null);
  const key=first.row.jobs[0];other.schedule=[{...first.row,mesh:key}];
  await other.start(0);
  assert.deepEqual(await sample(other),pose);
  assert.equal(other.jobs.reused,1);assert.equal(other.controlsReused,1);
  schedule.dispose()
});
