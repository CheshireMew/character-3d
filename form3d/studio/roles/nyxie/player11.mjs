import * as T from 'three';
import {idlePlan,between} from '../../continuity.mjs';
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
// Bind the authored layers to the original joints, including the derived
// cloth joints and pose-corrective morphs. No mesh or texture is duplicated.
export function install(actor,index,buffer){
  if(index.joints!==actor.bones.length||actor.data.bones.join('|')!==index.bones.join('|'))throw Error('骨架已改变，需要重新导出动作库');
  const objects=actor.bones.concat(index.groups.map(g=>actor.parts[g]));
  const prop=['position','quaternion','scale','morphTargetInfluences'];
  const jobs=[T.VectorKeyframeTrack,T.QuaternionKeyframeTrack,T.VectorKeyframeTrack,T.NumberKeyframeTrack];
  for(const m of index.clips){
    const {face,tracks,offset,...meta}=m;
    const desc=new Uint32Array(buffer,offset,tracks*6),list=[];
    for(let i=0;i<desc.length;i+=6){
      const slot=objects[desc[i]],type=desc[i+1];
      const times=new Float32Array(buffer,desc[i+2],desc[i+3]);
      let values=new Float32Array(buffer,desc[i+4],desc[i+5]);
      if(type===3&&values.length!==slot.morphTargetInfluences.length*times.length){
        // Older gesture clips predate the trailing thigh and elbow correctives.
        // Only extend known layouts. The GLB's own tracks retain their curves.
        const extra=slot===actor.parts.Body?['ThighClearance','ElbowFold_L']:
          slot===actor.parts.Hosiery?['ThighClearance']:[];
        const width=slot.morphTargetInfluences.length,base=width-extra.length;
        if(!extra.length||values.length!==base*times.length||
           !extra.every((name,j)=>slot.morphTargetDictionary?.[name]===base+j))
          throw Error('修形通道不匹配 '+slot.name);
        const extended=new Float32Array(times.length*width);
        for(let j=0;j<times.length;j++)extended.set(values.subarray(j*base,(j+1)*base),j*width);
        values=extended
      }
      list.push(new jobs[type](slot.name+'.'+prop[type],times,values))
    }
    actor.clips[m.code]=new T.AnimationClip(m.code,(m.frames-1)/m.fps,list);
    actor.catalog.push(meta)
  }
}
// The WebAudio position is authoritative. A transition is a pair of absolute
// local times and a blend fraction, never mixer.fadeIn() state from last tick.
export function director(actor){
  const rates=new Map(actor.catalog.map(x=>[x.code,x.fps]));
  const running=new Set([actor.action]);
  return function seek(frame,dt){
    const a=frame.mix?.a??frame,b=frame.mix?.b,r=frame.mix?.r??0;
    actor.before();
    if(actor.previous){actor.previous.stop();actor.previous=null}
    const first=actor.mixer.clipAction(actor.clips[a.code]);
    const second=b?actor.mixer.clipAction(actor.clips[b.code]):null;
    if(second===first)throw Error('同一个动作不可与自己叠加');
    for(const old of running)if(old!==first&&old!==second){old.stop();running.delete(old)}
    if(!running.has(first)&&running.size&&second&&running.has(second)){
      // Entering backwards: always give quaternion blending the same input
      // order, whether reached by a random seek, reverse scrub or play.
      second.stop();running.clear()
    }
    const extra=!!(actor.pose||actor.extraMotion);
    const maxGap=actor.cloth.settings.maxGap??.09;
    if(!extra||dt<0||dt>maxGap)actor.cloth.reset();
    const tick=extra&&dt>0&&dt<=maxGap?dt:0;
    frame.motionDelta=tick;
    const activate=(action,part,weight)=>{
      if(!running.has(action)){action.reset().play();running.add(action)}
      const local=part.body/rates.get(part.code);
      action.stopFading().setEffectiveWeight(weight);action.paused=true;
      action.time=clamp(local,0,action.getClip().duration-1e-6)
    };
    activate(first,a,1-r);
    if(second)activate(second,b,r);
    actor.action=r>.5?second:first;
    actor.code=frame.code;actor.performanceFrame=frame;
    actor.setFace(frame.face);
    return actor.update(tick)
  }
}

export function standby(bank,variation){
  const fps=24,seconds=300,moves=idlePlan(bank,seconds,variation);
  return {code:'standby',title:'自然待机',frames:seconds*fps,fps,moves}
}
export function waitPose(motion,time,bank){
  const x=clamp(time*motion.fps,0,motion.frames-1),i=motion.moves.findIndex(m=>m.end>x);
  const mix=between(motion.moves,i,x),dominant=mix.r>.5?mix.b:mix.a;
  function read(part,k){
    const samples=bank.clips[part.code],j=Math.floor(part.body),t=part.body-j;
    return samples[j][k]*(1-t)+samples[Math.min(samples.length-1,j+1)][k]*t
  }
  const face={};
  bank.names.forEach((key,k)=>{face[key]=read(mix.a,k)*(1-mix.r)+(mix.b?read(mix.b,k)*mix.r:0)});
  if(motion.code==='transition')return {...dominant,frame:x+1,mix,face,shot:{at:1,end:motion.frames,view:'full'}};
  // A small independent glance before the head follows, with a slower
  // return. Offset its phase on each quiet phrase, even for the same pose.
  const segment=motion.moves[i],u=(x-segment.at+1)/motion.fps;
  const phase=Math.sin((i+1)*2.399963+segment.end*.002);
  const lookAt=.73+.32*Math.sin(4.43*i+.7);
  const smooth=z=>{z=clamp(z,0,1);return z*z*(3-2*z)};
  const watch=(s,w)=>smooth((s-lookAt)/w)*(1-smooth((s-lookAt-.49-.25*phase)/w));
  const look=watch(u,.127),follow=watch(u-.1,.45);
  face.Look_X+=phase*.146*look;face.Look_Up+=.046*Math.sin(1.92*i+1)*look;
  const pose={nod:follow*.46,turn:phase*1.87*follow,tilt:phase*follow*.87,lean:0,twist:0,roll:0,relax:.1,reach:0,wrist:0};
  return {...dominant,frame:x+1,mix,face,pose,shot:{at:1,end:motion.frames,view:'waist'}}
}
