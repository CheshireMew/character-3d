import {programClock} from './capture-clock.mjs';
import {recordingReport} from './recording.mjs';
// Sample the program surface once per simulation step. Preview and encoder
// consume the same GPU frames on a separate clock, in presentation order.
const now=()=>performance.now();
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export async function capture({canvas,count,fps=60,background,draw,write,destination,onprogress,onframe,signal,profile,trace}){
 const {width,height}=canvas,step=1000/fps,stamp=n=>Math.round(n*1e6/fps);
 // Recording only. Keep enough headroom for several consecutive expensive
 // poses without changing the simulation step or the source audio timeline.
 const bufferFrames=Math.min(count,Math.ceil(fps*.1));
 // Once presentation has started, spend spare time on upcoming real poses.
 // Keep startup unchanged. Bound extra surfaces by both time and memory,
 // and leave queue slots for the encoder. No lookahead on interactive seeks.
 const ahead=count<fps?bufferFrames:Math.min(12,bufferFrames+
   Math.min(bufferFrames,Math.floor(48*1024*1024/(width*height*4))));
 const config={width,height,codec:'avc1.64002a',latencyMode:'quality',bitrate:32000000,framerate:fps,
   hardwareAcceleration:'prefer-hardware',avc:{format:'annexb'}};
 if(!globalThis.VideoEncoder||!(await VideoEncoder.isConfigSupported(config)).supported||
   !canvas.transferControlToOffscreen)throw Error('浏览器不支持当前硬件录制规格，请用普通 MP4 导出');
 const matte=new OffscreenCanvas(width,height),ctx=matte.getContext('2d',{alpha:false,willReadFrequently:false});
 if(!ctx)throw Error('录制合成画面不可用');
 const output=canvas.cloneNode(false),surface=output.transferControlToOffscreen();
 const worker=new Worker(new URL('./capture-worker.mjs',import.meta.url),{type:'module'});
 const durations=new Float32Array(count),gaps=new Float32Array(count-1);
 const rows=profile?new Array(count):null;
 let timeline;
 let clock,queued=0,sent=0,peak=0,error=null,ready=false,stats,writing=Promise.resolve(),lastResponse=now();
 const check=()=>{
   if(signal?.aborted)throw Error('录制已停止');
   if(error)throw error;
   if(now()-lastResponse>20000)throw Error('视频编码超时');
 };
 worker.onmessage=({data})=>{
   lastResponse=now();
   if(data.ready)ready=true;
   else if(data.error)error=Error(data.error);
   else if(data.stats){stats=data.stats;timeline=data.timeline}
   else if(destination&&data.encoded!=null){queued=data.encoded;sent=data.sent}
   else if(data.bytes){
     if(data.index!==queued){error=Error('编码帧顺序异常');return}
     queued++;peak=Math.max(peak,queued-sent);
     writing=writing.then(async()=>{
       if(error)return;
       const begin=now();
       await write(data.bytes,data.index);
       if(rows)rows[data.index].write=now()-begin;
       sent++
     }).catch(e=>{error=e});
   }
 };
 worker.onerror=e=>{error=Error(e.message||'录制线程启动失败')};
 worker.onmessageerror=()=>{error=Error('录制线程通信失败')};
 try{
   ctx.fillStyle=background;ctx.fillRect(0,0,width,height);
   const primer=new VideoFrame(matte,{timestamp:0});
   try{worker.postMessage({config,surface,count,primer,bufferFrames,destination,profile:!!profile},[surface,primer])}finally{primer.close()}
   while(!ready){check();await sleep(3)}
   canvas.replaceWith(output);
   const start=now();
   let prev=start,prefillMs=0;
   for(let n=0;n<count;n++){
     check();
     // A bounded queue absorbs scheduling jitter. Under sustained overload,
     // slow the recording down rather than dropping or recycling a frame.
     const blocked=n-queued>=24||queued-sent>=24?now():null;
     while(n-queued>=24||queued-sent>=24){await sleep(2);check()}
     const pressure=blocked==null?0:now()-blocked;
     if(clock)await clock.until(Math.max(1,n-ahead+1));
     check();
     const t=now();await draw(n);
     const end=now();
     ctx.fillStyle=background;ctx.fillRect(0,0,width,height);ctx.drawImage(canvas,0,0);
     const frame=new VideoFrame(matte,{timestamp:stamp(n),duration:stamp(n+1)-stamp(n)});
     try{worker.postMessage({frame,index:n},[frame])}finally{frame.close()}
     const time=now();
     if(rows)rows[n]={frame:n+1,seconds:n/fps,...profile(t,end),copy:time-end,
       backpressure:pressure,inputGap:n?time-prev:0,queue:n+1-queued};
     durations[n]=end-t;
     if(n)gaps[n-1]=time-prev;
     onframe?.(n,{at:time-start,work:end-t,copy:time-end,dt:time-prev,queue:n+1-queued});
     prev=time;onprogress?.(n+1,count)
     // The first pose may be cold. Fill the queue with actual frames before
     // anchoring the presentation clock; count this startup cost in ms.
     if(n+1===bufferFrames){
       prefillMs=time-start;
       clock=programClock(worker,count,step,1)
     }
   }
   while(!stats){check();await sleep(2)}
   await writing;check();
   if(queued!==count||sent!==count||stats.presented!==count)throw Error('录制帧数不符');
   const elapsed=now()-start;
   return {...stats,submitted:count,sent,peakWrites:stats.peakWrites??peak,prefillMs,lookaheadFrames:ahead,ms:elapsed,run:prev-start,
     ...(rows?{profile:recordingReport(rows,timeline,step,trace)}:{}),
     renderP95:durations.sort()[Math.floor(count*.95)],captureLong:gaps.reduce((n,t)=>n+(t>step*1.5),0),
     captureMax:gaps.reduce((m,v)=>Math.max(m,v),0)}
 }finally{clock?.stop();worker.terminate();if(output.parentNode)output.replaceWith(canvas)}
}

