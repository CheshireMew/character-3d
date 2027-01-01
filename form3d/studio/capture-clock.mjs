// Anchor the media clock to compositor timestamps, not to callback arrival.
// Arrival time depends on the previous pose's CPU cost. Mixing the two makes
// adjacent callbacks alternate between "too early" and "two frames due".
export function programClock(worker,count,step,lead){
 let pulse,alarm,epoch,index=0,waiting,stopped=false;
 function stop(){
   stopped=true;clearTimeout(alarm);cancelAnimationFrame(pulse)
 }
 function schedule(){
   pulse=requestAnimationFrame(tick);
   // Use the timer only if refresh signals actually stop (e.g. occlusion).
   // Never race a second clock against an on-time refresh.
   alarm=setTimeout(()=>{
     cancelAnimationFrame(pulse);tick(performance.now())
   },document.hidden?step:Math.ceil(step*2.5))
 }
 function tick(stamp){
   clearTimeout(alarm);
   if(stopped)return;
   if(epoch==null){
     epoch=stamp;
     worker.postMessage({begin:performance.timeOrigin+epoch+lead*step})
   }
   const through=Math.min(count+lead-1,Math.round((stamp-epoch)/step));
   if(through>=index){
     if(through>=lead)worker.postMessage({tick:through-lead});
     index=through+1;
     if(waiting&&index>waiting.frame){waiting.resolve();waiting=null}
   }
   if(index<count+lead)schedule()
 }
 schedule();
 return {stop,get start(){return epoch},until(i){return index>i?Promise.resolve():new Promise(resolve=>waiting={frame:i,resolve})}}
}

