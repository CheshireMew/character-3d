export async function nativeFrames(stage,spec,seconds,capture,progress) {
  const {continuous}=spec,frames=spec.frames??[],total=Math.ceil(24*seconds);
  let previous=0;
  for (const frame of frames) {
    if (!Number.isInteger(frame)||frame<1||frame>total)
      throw Error('预览帧超出动作范围，可以指定 --seconds 循环动作');
    if (continuous && frame<=previous) throw Error('连续预览请按递增顺序选择帧');
    previous=frame;
  }
  previous=0;
  let lastProgress=performance.now();
  for (const frame of frames) {
    if (continuous) {
      for (let i=previous; i<frame-1; i++) {
        await stage.draw(i/24,{simulationOnly:true});
        if ((i+1)%24===0 || performance.now()-lastProgress>=5000) {
          await progress({frame:i+1,total});
          lastProgress=performance.now();
        }
      }
    }
    await stage.draw((frame-1)/24);
    await capture(frame);
    await progress({frame,total});
    lastProgress=performance.now();
    previous=frame;
  }
}

// Sampling plan for a silent regression reel. Never change the source clips or
// time-stretch a short gesture to fill the requested window.
export function reelPlan(stage,seconds,requested){
  const clips=stage.actor?(stage.soloActions??stage.actor.catalog).map(a=>({code:a.code,duration:a.frames/a.fps})):
    stage.clips.map((c,index)=>({code:c.name||String(index),index,duration:c.duration}));
  const choices=requested?.map(code=>{
    const matches=clips.filter(c=>c.code===code);
    if(matches.length!==1)throw Error('动作名不存在或不唯一 '+code);
    return matches[0]
  })??clips;
  if(!choices.length||!(seconds>0&&Number.isFinite(seconds)))throw Error('请检查动作和采样时长');
  let count=0;
  const cuts=choices.map(({code,duration,index})=>{
    if(!Number.isFinite(duration)||duration<=0)throw Error('动作时长无效 '+code);
    const start=count,frames=Math.max(1,Math.round(60*Math.min(duration,seconds)));
    count+=frames;
    return {code,index,first:start+1,frames,offset:Math.max(0,(duration-frames/60)/2)}
  });
  if(count>36000)throw Error('单次动作采样请控制在十分钟内');
  let i=0;
  return {count,cuts,seek(n){
    if(i+1<cuts.length&&n+1>=cuts[i+1].first)i++;
    const cut=cuts[i],local=n+1-cut.first;
    if(!local){
      if(stage.actor)stage.solo(cut.code);
      else stage.select(cut.index)
    }
    return cut.offset+local/60
  }}
}

const round=value=>Math.round(value*1000)/1000;
export function cadence(times,step){
  const gaps=[];
  for(let i=1;i<times.length;i++)gaps.push(times[i]-times[i-1]);
  const elapsed=times.at(-1)-times[0];
  gaps.sort((a,b)=>a-b);
  return {fps:elapsed>0?round(gaps.length*1000/elapsed):null,frames:times.length,
    measuredMs:round(elapsed||0),long:gaps.filter(t=>t>step*1.5).length,
    p95GapMs:round(gaps[Math.ceil(gaps.length*.95)-1]??0),maxGapMs:round(gaps.at(-1)??0)}
}

// Measure after drawing. Count expensive contact samples separately from the
// frames that merely transport a solution from an earlier pose.
export function liveMeter(trace=false){
  const times=[],lags=[],rows=[],peaks=[];
  const contacts={exact:0,sparse:0,transported:0,unmeasured:0};
  return {
    add(time,action,solver,now=performance.now()){
      if(time<.15)return;
      const result=solver?.report;
      const kind=!result?'unmeasured':result.approximate||result.mode==='preview'?'transported':
        result.solver==='realtime'?'sparse':result.checked>0?'exact':'unmeasured';
      contacts[kind]++;
      const lag=Number.isFinite(result?.lagSeconds)?round(result.lagSeconds*1000):null;
      if(lag!==null)lags.push(lag);
      const gap=times.length?now-times.at(-1):0;
      times.push(now);
      if(trace||gap>25){
        const row={frame:times.length,seconds:round(time),action,previewGap:round(gap),contact:kind,lagMs:lag};
        if(trace)rows.push(row);
        if(gap>25){peaks.push(row);peaks.sort((a,b)=>b.previewGap-a.previewGap);peaks.length=Math.min(5,peaks.length)}
      }
    },
    finish(solver){
      lags.sort((a,b)=>a-b);
      return {...cadence(times,1000/60),mode:'live',warmupSeconds:.15,contacts,
        samples:solver?.live?.completed??0,backend:solver?.live?.sample?.report?.backend??solver?.report?.backend??null,
        lagP95Ms:lags[Math.ceil(.95*lags.length)-1]??null,lagMaxMs:lags.at(-1)??null,
        peaks,...(trace?{rows}:{})}
    }
  }
}

export async function benchmarkNative(stage,spec){
  if(stage.index<0)throw Error('实时动作测速需要含动画的播放版');
  await stage.draw(0);
  const meter=liveMeter(spec.trace),clip=stage.clips[stage.index],travel=stage.player.travel;
  const moving=travel?.enabled&&travel.paths.has(clip);
  const start=performance.now();
  let elapsed=0;
  do{
    const now=await new Promise(resolve=>requestAnimationFrame(resolve));
    elapsed=Math.max(0,(now-start)/1000);
    await stage.draw(moving?elapsed:elapsed%stage.duration,{realtime:true});
    meter.add(elapsed,clip.name||String(stage.index),stage.player.contacts)
  }while(elapsed<spec.benchmark);
  const seconds=round((performance.now()-start)/1000);
  stage.gl.finish();
  return {...meter.finish(stage.player.contacts),seconds,end:round(elapsed)}
}

// Join by frame index, not by arrival order on the two event loops. The
// display clock starts after buffering. An encoder callback is not a display.
export function recordingReport(rows,worker,step,trace){
  const {present,encoded,arrival}=worker;
  if(rows.length!==present.length||rows.length!==encoded.length||rows.length!==arrival.length)
    throw Error('录制诊断帧数不一致');
  const summaries={},worst=new Map(),actions=new Map(),threshold=1.5*step;
  for(let i=0;i<rows.length;i++){
    const row=rows[i],code=row.action;
    if(worker.write)row.write=worker.write[i];
    row.previewGap=i?present[i]-present[i-1]:0;
    row.encodeGap=i?encoded[i]-encoded[i-1]:0;
    row.encodeLatency=encoded[i]-present[i];
    row.bufferLead=i*step-arrival[i];
    row.previewLate=Math.max(0,present[i]-i*step);
    const group=actions.get(code)??{action:code,frames:0,slowInput:0,slowPreview:0,slowOutput:0};
    group.frames++;actions.set(code,group);
    if(row.inputGap>threshold)group.slowInput++;
    if(row.previewGap>threshold)group.slowPreview++;
    if(row.encodeGap>threshold)group.slowOutput++;
  }
  for(const key of ['pose','setup','motion','rig','contacts','cloth','skin','appearance','garment','detail','join','workers','liveFit',
    'meshContacts','kernel','dispatch','render','copy','backpressure','inputGap','previewGap','encodeGap','encodeLatency','write']){
    if(rows[0][key]==null)continue;
    const samples=new Float64Array(rows.length);
    let at=0;
    for(let i=0;i<rows.length;i++){
      samples[i]=rows[i][key];
      if(samples[i]>samples[at])at=i
    }
    samples.sort();
    const peak=samples.at(-1);
    summaries[key]={p95:round(samples[Math.ceil(samples.length*.95)-1]),max:round(peak),frame:at+1};
    if(peak>0)worst.set(at,rows[at])
  }
  for(const row of rows)for(const k in row)if(typeof row[k]==='number')row[k]=round(row[k]);
  return {preview:cadence(present,step),stagesMs:summaries,actions:[...actions.values()],
    peaks:[...worst.values()].sort((a,b)=>a.frame-b.frame),...(trace?{rows}:{})}
}
