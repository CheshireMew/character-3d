import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';
import {VoiceClock,encode} from './clock.mjs';
import {PhysicsTake,physicsLabel} from './motion/physics-take.mjs';

test('a failed replacement leaves the board, timeline and decoded voice together',async t=>{
  const config=JSON.parse(readFileSync(new URL('../../local.json',import.meta.url),'utf8').replace(/^\uFEFF/,''));
  const three=pathToFileURL(config.three);
  const hooks=registerHooks({resolve(s,c,next){
    if(s==='three')return {url:new URL('three.module.js',three).href,shortCircuit:true};
    if(s.startsWith('three/addons/'))return {url:new URL('../examples/jsm/'+s.slice(13),three).href,shortCircuit:true};
    if(s==='./fusion02-fit.mjs')return {url:new URL('../../assets/presenter/fusion02-fit.mjs',import.meta.url).href,shortCircuit:true};
    if(s==='/stage.mjs')return {url:new URL('./stage.mjs',import.meta.url).href,shortCircuit:true};
    return next(s,c)
  }});
  t.after(()=>hooks.deregister());
  const {Presenter}=await import('./presenter.mjs');
  const p=Object.assign(Object.create(Presenter.prototype),{
    library:{names:['Jaw_Open'],clips:{idle:[[0],[0]]}},board:{source:'previous'},
    id:'prior',timeline:{duration:3},performance:{name:'prior'},options:{}
  });
  const old=p.timeline,clock=new VoiceClock();
  clock.ctx={decodeAudioData:async bytes=>({duration:bytes.byteLength})};
  clock.buffer={duration:3};clock.duration=3;clock.offset=1.25;
  const perf={fps:2,mouth:{Jaw_Open:[0,0]},template:{action:'idle',shots:[{at:1,view:'host'}]},
    direction:{acting:0},script:[],timing:[]};
  t.mock.method(globalThis,'fetch',async path=>{
    if(path.endsWith('/missing'))return new Response(null,{status:404});
    if(path.includes('/voice/'))return new Response(new Uint8Array(path.endsWith('/short')?2:1));
    return Response.json(path.endsWith('/bad')?{...perf,fps:0}:perf)
  });
  for(const id of ['missing','bad','short']){
    await assert.rejects(p.load(id,clock));
    assert.equal(p.timeline,old);assert.equal(p.id,'prior');assert.equal(p.board.source,'previous');
    assert.deepEqual([clock.buffer.duration,clock.duration,clock.offset],[3,3,1.25])
  }
  await p.load('ready',clock);
  assert.equal(p.id,'ready');assert.equal(p.board.source,null);
  assert.deepEqual([p.timeline.duration,clock.buffer.duration,clock.offset],[1,1,0])
});

test('cancellation on the last submitted frame stops before publication',async t=>{
  const calls=[],abort=new AbortController();
  t.mock.method(globalThis,'fetch',async path=>{
    calls.push(path);
    return Response.json(path==='/api/export'?{key:'last',count:1,fps:24,size:[320,320]}:{})
  });
  const stage={size(){},draw(){},pixels:b=>b,width:640,height:640};
  await assert.rejects(encode(stage,{},()=>abort.abort(),abort.signal),/导出已停止/);
  assert.deepEqual(calls,['/api/export','/api/export/last/0','/api/export/last/cancel'])
});

test('a physics index failure after finish keeps the film receipt without cancellation',async t=>{
  const calls=[];
  t.mock.method(globalThis,'fetch',async path=>{
    calls.push(path);
    return Response.json(path==='/api/export'?{key:'job',count:1,fps:24,size:[320,320]}:
      path.endsWith('/finish')?{files:[{name:'output.mp4'}],frames:1}:{})
  });
  t.mock.method(PhysicsTake.prototype,'finish',async()=>{throw Error('index full')});
  const stage={size(){},draw(){},pixels:b=>b,width:640,height:640};
  const result=await encode(stage,{});
  assert.deepEqual(calls,['/api/export','/api/export/job/0','/api/export/job/finish']);
  assert.equal(result.files[0].name,'output.mp4');
  assert.equal(result.frames,1);
  assert.match(physicsLabel(result.physics),/成片已保存.*重新烘焙.*index full/)
});
