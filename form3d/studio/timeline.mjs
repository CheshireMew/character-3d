import {emphasize} from './lecture.mjs';
import {buildInteraction} from './interaction.mjs';
// One time coordinate: frame 1 starts at t=0. Hold the last sample for its full interval.
import {readClauses,settings,choreograph,gestureTime} from './direction.mjs';
import {planMotion,holdShots,between} from './continuity.mjs';
import {perform} from './behavior.mjs';
export const views={full:[1950,1850,1060,'全身'],waist:[1080,1830,850,'半身'],host:[810,1815,550,'口播'],close:[555,1810,410,'特写'],shoes:[268,257,245,'鞋履近景']};
export const clamp=(x,min,max)=>Math.max(min,Math.min(max,x));
const signed=/^(Look|Smile|Smirk|Brow|Arch|Focus)/;
function intervals(list,count) {
  if(!Array.isArray(list)||!list.length)throw Error('请至少指定一个片段');
  return list.map((o,i)=>{
    const end=(list[i+1]?.at??count+1)-1;
    if((i===0&&o.at!==1)||!Number.isInteger(o.at)||end<o.at||end>count)throw Error('片段首帧必须从 1 开始，按时间递增');
    return {...o,end}
  });
}
export function optics(shot,frame,aspect) {
  const [height,top,width]=shot.chartFrame?[765,1795,550]:views[shot.view];
  const t=clamp((frame-shot.at)/Math.max(1,shot.end-shot.at),0,1);
  const smooth=t*t*(3-2*t);
  const h=(Math.max(width/aspect,height)*(1-smooth)+Math.max(width/aspect,height*(1-(shot.push||0)))*smooth)/1000;
  const a=(shot.yaw||0)*Math.PI/180;
  const shift=(.5-(shot.anchor??.5))*aspect*h;
  const x=shift*Math.cos(a),y=shot.view==='full'?.875:top/1000-h*.5,z=.075-shift*Math.sin(a);
  return {h,eye:[x+Math.sin(a)*5,y,z+Math.cos(a)*5],target:[x,y,z]}
}
export function setup(perf,library,options={}) {
  const {template,add,mouth,fps}=perf;
  const count=mouth.Jaw_Open.length;
  if(!count||fps<=0||!Number.isFinite(fps))throw Error('口型帧数或帧率错误');
  for(const [name,track] of Object.entries({...add,...mouth})){
    if(!library.names.includes(name)||track.length!==count||!track.every(Number.isFinite))throw Error('表情数据不匹配 '+name);
  }
  let shots=intervals(template.shots,count);
  const original=intervals(template.moves??[{at:1,code:template.action}],count);
  const direction=settings(options);
  const clauses=readClauses(perf,direction);
  const stagePlan=buildInteraction(direction.interaction,count/fps);
  const lecture=stagePlan.enabled?stagePlan.lecture:null;
  emphasize(clauses,lecture);
  const flowing=!!(direction.acting&&direction.flow&&library.peaks&&template.action==='sequence'&&original.length===perf.script.length);
  for(const [i,k] of Object.entries(direction.gestures)){
    if(+i>=perf.script.length||!Object.hasOwn(library.clips,k))throw Error('请检查动作或者台词序号 '+i+' '+k)
  }
  const moves=flowing?planMotion(perf,original,clauses,library,direction):direction.acting?choreograph(perf,original,clauses,library):original;
  if(lecture)shots=intervals(lecture.shots,count);
  else if(flowing)shots=holdShots(perf,shots,moves,direction.variation);
  if(!lecture){
    for(const s of shots){
      if(moves.some(m=>['lowlook','spring','scanstep'].includes(m.code)&&m.at<=s.end&&m.end>=s.at)&&
         !perf.script.some((c,i)=>c.view&&original[i]?.at<=s.end&&original[i]?.end>=s.at))
          Object.assign(s,{view:'full',push:0,yaw:0});
    }
  }
  for(const shot of shots)if(!Object.hasOwn(views,shot.view))throw Error('未知机位 '+shot.view);
  for(const move of moves)if(!library.clips[move.code])throw Error('实时模型缺少动作 '+move.code);
  const cues=perf.script.map((ln,i)=>{
    const beats=perf.timing[i];
    return {...ln,begin:Math.max(0,(beats[0]?.on??ln.start)-.08),until:Math.min((beats.at(-1)?.off??ln.end)+.19,(perf.timing[i+1]?.[0]?.on??Infinity)-.12,count/fps)};
  });
  function values({code,body}){
    const data=library.clips[code],left=Math.floor(body);
    const q=body-left,a=data[left],b=data[Math.min(left+1,data.length-1)];
    return a.map((v,i)=>v+(b[i]-v)*q)
  }
  let mIdx=0,sIdx=0;
  const frames=Array.from({length:count},(_,i)=>{
    while(moves[mIdx].end<=i)mIdx++;
    while(shots[sIdx].end<=i)sIdx++;
    const m=moves[mIdx],base=library.clips[m.code];
    const pos=(i+1-m.at)/Math.max(1,m.end-m.at);
    const motion=flowing?between(moves,mIdx,i):{a:{code:m.code,body:gestureTime(m,pos,direction.acting)*(base.length-1)},r:0};
    const u=(motion.r>.5?motion.b:motion.a).body;
    const a=values(motion.a),b=motion.b?values(motion.b):a,r=motion.r;
    const face={};
    for(let k=0;k<library.names.length;k++){
      const name=library.names[k];
      let v=mouth[name]?.[i]??(a[k]*(1-r)+b[k]*r+(add[name]?.[i]??0));
      if(name==='Smile'||name==='Smirk')v*=1-.47*mouth.Round[i]-.19*mouth.Seal[i]-.17*mouth.Jaw_Open[i];
      if(name.startsWith('Wide_')){
        const j=library.names.indexOf('Blink_'+name.slice(-1));
        v*=1-(a[j]*(1-r)+b[j]*r)
      }
      face[name]=clamp(v,signed.test(name)?-1:0,1);
    }
    return {face,body:u,move:m,mIdx,shot:shots[sIdx]}
  });
  perform(frames,clauses,fps,direction.acting);
  return {stagePlan,count,fps,frames,cues,shots,moves,flowing,jumpRoom:moves.some(m=>m.code==='spring'),duration:count/fps,template,clauses,direction}
}
export function sample(timeline,seconds,options={}){
  const {count,fps,frames}=timeline;
  const offset=clamp(seconds*fps,0,count-1);
  const i=Math.floor(offset+1e-7),a=frames[i],b=frames[Math.min(count-1,i+1)];
  const q=Math.max(0,offset-i);
  const body=a.move===b.move?a.body+(b.body-a.body)*q:a.body;
  const f={};
  for(const [name,value] of Object.entries(a.face)){
    const amount=options.mouth??1,express=options.expression??1;
    const k=/^(Jaw_Open|Stretch|Pout|Bite|Round|Tongue_Up)$/.test(name)?amount:
            /^(Brow|Arch|Wide|Smile|Smirk|Joy)/.test(name)?express:1;
    f[name]=clamp((value+(b.face[name]-value)*q)*k,signed.test(name)?-1:0,1)
  }
  const pose=a.pose?{}:null;
  if(pose)for(const key in a.pose)pose[key]=a.pose[key]+(b.pose[key]-a.pose[key])*q;
  const mix=timeline.flowing?between(timeline.moves,a.mIdx,offset):null;
  const active=mix?(mix.r>.5?mix.b:mix.a):{body,code:a.move.code};
  return {...active,mix,shot:a.shot,frame:offset+1,face:f,pose,cue:a.cue,hit:a.hit}
}

