import assert from 'node:assert/strict';
import test from 'node:test';
import {benchmarkNative,cadence,liveMeter,reelPlan,recordingReport,nativeFrames} from './recording.mjs';
import {checkExportSources} from './export-guard.mjs';
import {hasPendingDirection,settings} from './direction.mjs';
import {programClock} from './capture-clock.mjs';

test('unsaved edits include acting, gestures, emotions, and lessons but exclude viewing options',()=>{
  const options=settings(), saved=JSON.stringify(options);
  assert.equal(hasPendingDirection({...options,view:'close'},saved),false);
  for(const change of [{acting:0},{flow:false},{variation:2},{gestures:{0:'nod'}},
    {emotions:{'0.1':'warm'}},{interaction:{lecture:{pages:[1]}}},{interaction:{targets:[{x:0.2}]}}])
    assert.equal(hasPendingDirection({...options,...change},saved),true);
  options.interaction.items.push({x:0.3});
  assert.equal(hasPendingDirection(options,saved),true);
  assert.equal(hasPendingDirection(options,JSON.stringify(settings(options))),false);
});

test('publication checks both characters, take version, and cancellation before linking',async()=>{
  const other={character:'B'},comparison={other,root:'comparison'};
  const inputs=['data','audio'],version=['face','wav','plan','revision'];
  const job={id:'line',sources:{comparison,inputs,version}};
  const find=()=>({inputs,perf:{directionVersion:version}});
  const calls=[];
  await checkExportSources(job,async(...args)=>calls.push(args),find);
  assert.deepEqual(calls,[[],[other,'comparison']]);
  for(const changed of [undefined,other])
    await assert.rejects(checkExportSources(job,async(actor)=>{
      if(actor===changed)throw Error('changed')
    },find),/changed/);
  await assert.rejects(checkExportSources(job,async()=>{},()=>({...find(),perf:{directionVersion:[]}})),/改变/);
  await assert.rejects(checkExportSources(job,async()=>{await Promise.resolve();job.cancelled=true},find),/停止/);
});

test('continuous native previews simulate each missing tick before recording requested frames',async()=>{
  const calls=[],images=[],progress=[];
  const stage={async draw(t,opts){await Promise.resolve();calls.push([t,!!opts?.simulationOnly])}};
  const capture=i=>{images.push(i);assert.deepEqual(calls.at(-1),[(i-1)/24,false])};
  await nativeFrames(stage,{frames:[2,26],continuous:true},2,capture,x=>progress.push(x.frame));
  assert.deepEqual(images,[2,26]);
  assert.deepEqual(calls,Array.from({length:26},(_,i)=>[i/24,i!==1&&i!==25]));
  assert.deepEqual(progress,[2,24,26]);
  for (const frames of [[0],[1.5],[2,2],[2,1],[2,49]]) {
    await assert.rejects(nativeFrames(stage,{frames,continuous:true},2,capture,()=>{}));
    assert.equal(calls.length,26);
  }
  calls.length=0;
  await nativeFrames(stage,{frames:[8,4]},2,capture,()=>{});
  assert.deepEqual(calls,[[7/24,false],[3/24,false]]);
});

test('prefill completes before the first presentation, even for a one-frame take',async t=>{
  const callbacks=[],messages=[];
  const oldRAF=globalThis.requestAnimationFrame,oldCancel=globalThis.cancelAnimationFrame,doc=globalThis.document;
  globalThis.document={hidden:false};
  globalThis.requestAnimationFrame=cb=>callbacks.push(cb);
  globalThis.cancelAnimationFrame=()=>{};
  const clock=programClock({postMessage:m=>messages.push(m)},1,16,1);
  t.after(()=>{
    clock.stop();
    globalThis.requestAnimationFrame=oldRAF;
    globalThis.cancelAnimationFrame=oldCancel;
    globalThis.document=doc
  });
  let released=false;
  const next=clock.until(1).then(()=>released=true);
  callbacks.shift()(100);await Promise.resolve();
  assert.equal(released,false);
  assert.equal(messages[0].begin,performance.timeOrigin+116);
  callbacks.shift()(116);await next;
  assert.deepEqual(messages[1],{tick:0});
  assert.equal(callbacks.length,0)
});

test('measure gaps between actual submissions, including late frames',()=>{
  assert.equal(cadence([80],1000/60).fps,null);
  const timer=cadence([100,112,122,150],1000/60);
  assert.equal(timer.fps,60);
  assert.equal(timer.long,1);
  assert.equal(timer.maxGapMs,28)
});

test('a preview field may be old even when the last draw was fast',()=>{
  const meter=liveMeter(true);
  meter.add(.01,'intro',null,10);
  meter.add(.2,'jump',{report:{checked:12}},200);
  meter.add(.25,'land',{report:{approximate:true,lagSeconds:.05}},250);
  meter.add(.26,'land',{report:{solver:'realtime'}},260);
  meter.add(.27,'land',null,270);
  const r=meter.finish();
  assert.deepEqual(r.contacts,{exact:1,sparse:1,transported:1,unmeasured:1});
  assert.equal(r.lagP95Ms,50);
  assert.equal(r.peaks[0].frame,2);
  assert.equal(r.rows.length,r.frames)
});

test('native live benchmark uses the selected clip and loops it on the preview clock',async t=>{
  const original=globalThis.requestAnimationFrame;
  t.after(()=>{globalThis.requestAnimationFrame=original});
  let time=performance.now();
  globalThis.requestAnimationFrame=callback=>callback(time+=50);
  const drawn=[];
  const stage={index:0,duration:.13,clips:[{name:'run'}],player:{},gl:{finish(){}},
    draw:(time,opts)=>{if(opts?.realtime)drawn.push(time)}};
  const play=await benchmarkNative(stage,{trace:true,benchmark:.31});
  assert.ok(drawn.length>=6&&drawn.every(x=>x>=0&&x<.13));
  assert.equal(play.rows.at(-1).action,'run');
  assert.ok(play.frames>0&&play.frames<drawn.length)
});

test('the same clip sampler handles catalog and native clips, in requested order',()=>{
  const calls=[];
  const a={actor:{catalog:[{code:'wave',frames:45,fps:30},{code:'jump',frames:12,fps:24}]},
    solo:code=>calls.push(code)};
  const reel=reelPlan(a,1,['jump','wave']);
  assert.equal(reel.count,90);
  assert.equal(reel.seek(0),0);
  assert.equal(reel.seek(29),29/60);
  assert.equal(reel.seek(30),.25);
  assert.deepEqual(calls,['jump','wave']);
  const b={clips:[{name:'idle',duration:2}],select:i=>calls.push(i)};
  assert.equal(reelPlan(b,1).seek(0),.5);
  assert.equal(calls.at(-1),0);
  assert.throws(()=>reelPlan(b,1,['missing']))
});

test('a delayed submission can be absorbed by the queue',()=>{
  const rows=[0,30,12].map((inputGap,i)=>({frame:i+1,action:i?'walk':'idle',inputGap,
    pose:8,render:2,copy:1,backpressure:0,write:3}));
  const timings={present:[1,17,34],encoded:[15,44,53],arrival:[-90,-60,-48]};
  const report=recordingReport(rows,timings,1000/60,true);
  assert.equal(report.actions[1].slowInput,1);
  assert.equal(report.actions[1].slowPreview,0);
  assert.equal(report.actions[1].slowOutput,1);
  assert.equal(report.stagesMs.inputGap.frame,2);
  assert.equal(report.rows[1].encodeLatency,27);
  assert.throws(()=>recordingReport(rows,{...timings,arrival:[]},1000/60))
});
