import {resting,retarget} from './face-input.mjs';
import {detailKeys} from './face-expression.mjs';
import {blank,width} from './upper-motion.mjs';

// Save only the controls that drove the character, never camera images or landmarks.
const format='form3d.nyxie.face/1';
const enhanced='form3d.nyxie.face/2';
const oldBody='form3d.nyxie.upper/1';
const full='form3d.nyxie.upper/2';
const channels=Object.keys(resting().face);
export function captureTake(version){
  const frames=[];
  let start,rich,upperFrames;
  return {
    push(now,{turn,nod,tilt,face,detail,upper}){
      start??=now;
      rich??=!!detail;
      const ms=Math.round(now-start);
      if(frames.length&&ms<=frames.at(-1)[0])return;
      if(upper&&!upperFrames)upperFrames=frames.map(blank);
      if(upperFrames)upperFrames.push(upper?upper.map(x=>+x.toFixed(4)):blank());
      frames.push([ms,...[turn,nod,tilt,...channels.map(key=>face[key]),
        ...rich?detailKeys.map(k=>detail?.[k]??0):[]].map(v=>+v.toFixed(4))]);
    },
    get elapsed(){return frames.at(-1)?.[0]??0},
    json(){return JSON.stringify({format:upperFrames?full:rich?enhanced:format,version,channels,
      detailKeys:rich?detailKeys:undefined,frames,upper:upperFrames})}
  };
}

export function playback(text){
  const data=JSON.parse(text),frames=data?.frames;
  if(Array.isArray(data)&&data[0]?.jaw_drop!=null)return gnmPlayback(data,24);
  if(data?.format==='gnm.openxr')return gnmPlayback(frames,data.fps);
  const legacy=data?.format===oldBody,body=legacy||data?.format===full,rich=data?.format===enhanced||body&&!!data.detailKeys,offset=channels.length+4;
  if((rich?JSON.stringify(data.detailKeys)!==JSON.stringify(detailKeys):!body&&data?.format!==format)||JSON.stringify(channels)!==JSON.stringify(data.channels)||
    body&&(!Array.isArray(data.upper)||data.upper.length!==frames?.length||data.upper.some(row=>
      !Array.isArray(row)||row.length!==(legacy?width-1:width)||row.some(x=>!Number.isFinite(x)||Math.abs(x)>1)))||
    !Array.isArray(frames)||!frames.length||frames.some((r,i)=>!Array.isArray(r)||
    r.length!==offset+(rich?detailKeys.length:0)||!r.every(Number.isFinite)||!Number.isSafeInteger(r[0])||
    (i?r[0]<=frames[i-1][0]:r[0]!==0)||Math.abs(r[1])>32||Math.abs(r[2])>18||
    Math.abs(r[3])>23||r.slice(4,offset).some(n=>Math.abs(n)>1)||
    r.slice(offset).some((n,j)=>Math.abs(n)>(['lean','twist','lift'].includes(detailKeys[j])?3:1))))
    throw Error('请选择由夜希面捕录制的动作文件。');
  const duration=frames.at(-1)[0];
  let i=0;
  return {
    duration,body,
    sample(ms){
      while(i<frames.length-1&&frames[i+1][0]<=ms)i++;
      while(i>0&&frames[i][0]>ms)i--;
      const a=frames[i],b=frames[i+1]??a;
      const r=a===b?0:Math.max(0,(ms-a[0])/(b[0]-a[0]));
      const at=k=>a[k]+(b[k]-a[k])*r;
      const p={turn:at(1),nod:at(2),tilt:at(3),face:Object.fromEntries(channels.map((key,k)=>[key,at(k+4)]))};
      if(rich)p.detail=Object.fromEntries(detailKeys.map((k,j)=>[k,at(offset+j)]));
      if(body){
        const u=data.upper[i],v=data.upper[i+1]??u;
        p.upper=u.map((x,j)=>x+(v[j]-x)*r);
        if(legacy)p.upper.push(0);
      }
      return p;
    }
  };
}

// Offline GNM OpenXR export. Raw arrays use the 24 fps convention of the
// Fit02 capture tool. A {format:'gnm.openxr',fps,frames} envelope carries other rates.
function gnmPlayback(rows,fps){
  const invalid=()=>{throw Error('GNM 动作需要帧率、头部角度和 OpenXR 表情数据。')};
  if(!Array.isArray(rows)||!rows.length||!Number.isFinite(fps)||fps<=0||fps>240)invalid();
  const fields={eyeBlink:'eyes_closed',eyeWide:'upper_lid_raiser',eyeSquint:'lid_tightener',
    eyeLookUp:'eyes_look_up',eyeLookDown:'eyes_look_down',browOuterUp:'outer_brow_raiser',
    browDown:'brow_lowerer',mouthSmile:'lip_corner_puller',mouthFrown:'lip_corner_depressor',
    mouthUpperUp:'upper_lip_raiser',mouthLowerDown:'lower_lip_depressor',
    mouthStretch:'lip_stretcher',mouthPress:'lip_pressor'};
  const observations=rows.map(x=>{
    if(!x||![x.yaw,x.pitch,x.roll,x.jaw_drop,x.eyes_closed_l,x.eyes_closed_r].every(Number.isFinite))invalid();
    const pair=k=>(x[k+'_l']+x[k+'_r'])/2;
    const v={yaw:x.yaw,pitch:x.pitch,roll:x.roll,jaw:x.jaw_drop,
      round:(x.lip_funneler_lb+x.lip_funneler_lt+x.lip_funneler_rb+x.lip_funneler_rt)/4,
      pout:pair('lip_pucker'),press:x.lips_toward,inner:pair('inner_brow_raiser')};
    for(const side of ['L','R']){
      const read=k=>x[k+'_'+side.toLowerCase()];
      v['iris'+side]=(read('eyes_look_left')-read('eyes_look_right'))*.21;
      for(const [key,source] of Object.entries(fields))v[key+side]=read(source);
    }
    if(!Object.values(v).every(Number.isFinite))invalid();
    return v;
  });
  const rest=observations.slice(0,11);
  const base=Object.fromEntries(Object.keys(rest[0]).map(k=>[k,rest.map(o=>o[k]).sort((a,b)=>a-b)[Math.floor(rest.length/2)]]));
  const take=captureTake('GNM');
  const unit=v=>Math.min(1,Math.max(0,v??0));
  for(const [i,o] of observations.entries()){
    const x=rows[i],p=retarget(o,base,{mirror:false,lips:true});
    p.face.Tongue_Up=unit(x.tongue_up);
    p.detail={tongue:unit(x.tongue_out),side:unit(x.tongue_left)-unit(x.tongue_right),
      down:unit(x.tongue_down)-unit(x.tongue_up)};
    take.push(i*1000/fps,p);
  }
  return {...playback(take.json()),duration:1000*rows.length/fps,source:'gnm'};
}
