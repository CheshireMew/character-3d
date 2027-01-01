// The worker owns the display surface and the hardware encoder. Buffer the
// same source frame for both, without reading the desktop or waiting on JS skinning.
let encoder,ctx,count,step,stats,start,last,prevOutput,gaps,frames=[],tick=-1,failed=false,finishing=false;
let timeline,destination,writes=Promise.resolve(),sent=0;
const now=()=>performance.now();
// A prepared frame must not wait for the main thread to finish a different
// pose. Both canvases use the same refresh timeline. Either pulse can unlock
// an index, but only drain() consumes it and advances the presentation count.
function advance(index){
 if(index<=tick||finishing||failed)return;
 tick=index;drain().catch(fail)
}
function refresh(stamp){
 if(finishing||failed)return;
 const index=Math.round((stamp-start)/step);
 if(index>=0&&index<count&&index>tick){
   stats.workerPulses++;advance(index)
 }
 if(!finishing&&!failed)requestAnimationFrame(refresh)
}
function fail(e){
 if(failed)return;
 failed=true;
 for(const {frame} of frames)frame.close();
 frames.length=0;
 if(encoder&&encoder.state!=='closed')encoder.close();
 postMessage({error:e.message||String(e)})
}
function output(chunk,meta){
 const index=stats.encoded++;
 if(chunk.timestamp!==Math.round(index*step*1000))throw Error('硬件编码帧缺失或乱序 '+index);
 if(meta.decoderConfig?.colorSpace){
   const c=stats.color=meta.decoderConfig.colorSpace;
   if(c.fullRange||[c.matrix,c.primaries,c.transfer].some(v=>v&&v!=='bt709'))
     throw Error('硬件编码器未输出 BT.709 视频色彩，请用普通 MP4 导出');
 }
 const t=now();
 if(timeline)timeline.encoded[index]=t-start;
 if(index)stats.maxEncodeGap=Math.max(stats.maxEncodeGap,t-prevOutput);
 prevOutput=t;
 const bytes=new Uint8Array(chunk.byteLength);chunk.copyTo(bytes);
 if(!destination){postMessage({index,bytes},[bytes.buffer]);return}
 // The renderer may still be busy computing the next pose. Send the bytes
 // directly to FFmpeg's local endpoint; preserve order and await every ACK.
 stats.peakWrites=Math.max(stats.peakWrites,stats.encoded-sent);
 postMessage({encoded:stats.encoded,sent});
 writes=writes.then(async()=>{
   if(failed)return;
   const begin=now();
   const response=await fetch(destination+index,{method:'POST',body:bytes});
   const ack=await response.json();
   if(!response.ok||ack.received!==index+1)throw Error(ack.error||'录制写入顺序异常');
   if(timeline)timeline.write[index]=now()-begin;
   sent++;
   if(stats.encoded-sent>=8||sent===stats.encoded)postMessage({encoded:stats.encoded,sent})
 }).catch(fail)
}
async function drain(){
 if(tick<stats.presented||!frames.length||failed||finishing)return;
 const due=start+stats.presented*step;
 const {frame,index}=frames.shift();
 try{
   if(index!==stats.presented)throw Error('录制帧顺序不正确');
   ctx.drawImage(frame,0,0);
   const presented=now(),late=presented-due;
   if(timeline)timeline.present[index]=presented-start;
   if(index){
     const gap=gaps[index-1]=presented-last;
     if(gap>1.5*step)stats.long++;
     stats.maxGap=Math.max(stats.maxGap,gap)
   }else stats.first=presented;
   last=presented;stats.presented++;
   if(late>step)stats.late++;
   stats.maxLate=Math.max(stats.maxLate,late);
   encoder.encode(frame,{keyFrame:index%120===0});
   stats.peakQueue=Math.max(stats.peakQueue,encoder.encodeQueueSize)
 }finally{frame.close()}
 if(stats.presented===count){
   finishing=true;await encoder.flush();
   if(stats.encoded!==count)throw Error('硬件编码帧数不符');
   await writes;
   if(failed)return;
   if(destination&&sent!==count)throw Error('写入帧数不符');
   stats.displayMs=last-stats.first;delete stats.first;
   stats.p95Gap=gaps.sort()[Math.floor(gaps.length*.95)]??0;
   encoder.close();postMessage({stats,timeline},timeline?Object.values(timeline).map(v=>v.buffer):[])
 }else if(frames.length)await drain()
}
self.onmessage=({data})=>{
 try{
   if(data.config){
     count=data.count;step=1000/data.config.framerate;
     destination=data.destination;
     if(data.profile)timeline={present:new Float64Array(count),encoded:new Float64Array(count),arrival:new Float64Array(count),
       ...(destination?{write:new Float64Array(count)}:{})};
     gaps=new Float32Array(count-1);
     stats={presented:0,encoded:0,long:0,maxGap:0,late:0,maxLate:0,peakQueue:0,bufferFrames:data.bufferFrames,underflow:0,maxEncodeGap:0,workerPulses:0};
     if(destination)stats.peakWrites=0;
     ctx=data.surface.getContext('2d',{alpha:false});
     if(!ctx)throw Error('预览画面不可用');
     try{ctx.drawImage(data.primer,0,0)}finally{data.primer.close()}
     encoder=new VideoEncoder({error:fail,output:(c,m)=>{try{output(c,m)}catch(e){fail(e)}}});
     encoder.configure(data.config);
     postMessage({ready:true});return
   }
   if(data.begin!=null){
     start=data.begin-performance.timeOrigin;
     if(timeline)for(const f of frames)timeline.arrival[f.index]-=start;
     if(typeof requestAnimationFrame==='function')requestAnimationFrame(refresh);
     return
   }
   if(data.tick!=null){
     advance(data.tick);return
   }
   if(failed){data.frame.close();return}
   const arrival=now()-(start??0);
   if(timeline)timeline.arrival[data.index]=arrival;
   if(start!=null&&arrival>data.index*step)stats.underflow++;
   frames.push(data);drain().catch(fail)
 }catch(e){fail(e)}
};
