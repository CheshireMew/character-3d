import {DampedSpring} from './live-motion.mjs';

// Time is in monotonic milliseconds. Positive yaw looks towards screen right.
// All values delivered to the studio use its existing facial controls, not raw landmarks.
const clamp=(n,lo=0,hi=1)=>Math.max(lo,Math.min(hi,n));
const soft=(value,dead)=>Math.sign(value)*Math.max(0,Math.abs(value)-dead);
const sides=['L','R'];
const degrees=180/Math.PI;

export function observe(result,aspect=1){
  const matrix=result.facialTransformationMatrixes?.[0]?.data;
  const points=result.faceLandmarks?.[0],categories=result.faceBlendshapes?.[0]?.categories;
  if(!matrix||!categories||!points?.[477])return null;
  const scores=Object.fromEntries(categories.map(c=>[c.categoryName,c.score]));
  // MediaPipe's transform is column major. Normalize the forward vector for scale.
  const m=matrix;
  const obs={
    yaw:degrees*Math.atan2(m[8],m[10]),
    pitch:degrees*Math.atan2(-m[9],Math.hypot(m[8],m[10])),
    roll:degrees*Math.atan2(m[1],m[5]),
    jaw:scores.jawOpen,round:scores.mouthFunnel,pout:scores.mouthPucker,
    press:scores.mouthClose,inner:scores.browInnerUp
  };
  if(Math.abs(obs.yaw)>65||Math.abs(obs.pitch)>55||Math.abs(obs.roll)>67)return null;
  // Keep the iris measurement in its eye's local horizontal axis even on head tilt.
  for(const [side,name,start,end,iris] of [['L','Left',362,263,473],['R','Right',33,133,468]]){
    const a=points[start],b=points[end],p=points[iris],dx=(b.x-a.x)*aspect,dy=b.y-a.y;
    obs['iris'+side]=((p.x-a.x)*aspect*dx+(p.y-a.y)*dy)/Math.max(1e-6,dx*dx+dy*dy)-.5;
    for(const key of ['eyeBlink','eyeWide','eyeSquint','eyeLookUp','eyeLookDown',
        'browOuterUp','browDown','mouthSmile','mouthFrown','mouthStretch','mouthPress'])
      obs[key+side]=scores[key+name];
    for(const key of ['mouthUpperUp','mouthLowerDown'])obs[key+side]=scores[key+name]??0;
  }
  // Measure in the roll-corrected eye plane. MediaPipe normalizes each axis
  // separately, so restore the image aspect before computing distances.
  const dx=(points[263].x-points[33].x)*aspect,dy=points[263].y-points[33].y,sq=dx*dx+dy*dy;
  if(!(sq>1e-8))return null;
  const y=i=>((points[i].x-points[33].x)*aspect*dy-(points[i].y-points[33].y)*dx)/sq;
  const dist=(i,j)=>Math.hypot((points[i].x-points[j].x)*aspect,points[i].y-points[j].y);
  const ht=(...ids)=>ids.reduce((total,i)=>total+y(i),0)/ids.length;
  obs.openR=(dist(160,144)+dist(159,145)+dist(158,153))/(3*dist(33,133));
  obs.openL=(dist(385,380)+dist(386,374)+dist(387,373))/(3*dist(362,263));
  obs.innerR=ht(107,55,65)-ht(33,133);
  obs.outerR=ht(105,52,63,53)-ht(33,133);
  obs.innerL=ht(336,285,295)-ht(263,362);
  obs.outerL=ht(334,282,293,283)-ht(263,362);
  obs.mouthWidth=dist(61,291)/Math.sqrt(sq);
  obs.gap=y(13)-y(14);
  obs.edgeL=ht(291,308)-ht(13,14);
  obs.edgeR=ht(61,78)-ht(13,14);
  return Object.values(obs).every(Number.isFinite)?obs:null;
}

export function resting(){
  return {turn:0,nod:0,tilt:0,face:{
    Look_X:0,Look_Up:0,Focus:0,Smile:.21,Smirk:.115,Jaw_Open:0,
    Stretch:0,Round:0,Pout:0,Seal:0,Tongue_Up:0,Bite:0,
    Blink_L:.038,Joy_L:0,Wide_L:0,Brow_L:0,Arch_L:0,
    Blink_R:.028,Joy_R:0,Wide_R:0,Brow_R:0,Arch_R:0
  }};
}

// Nyxie combines closure as Blink * (1 - Joy) + Joy. Use the original
// curved lid for a wink, keeping the same amount of visible eye opening.
export function shapeWink(f){
  const difference=f.Blink_L-f.Blink_R;
  for(const side of sides){
    const key='Blink_'+side,smile='Joy_'+side;
    const t=clamp(((side==='L'?difference:-difference)-.34)/.52);
    const wink=t*t*(3-2*t);
    if(!wink)continue;
    const amount=f[key]*(1-f[smile])+f[smile];
    const joy=Math.max(f[smile],.97*wink*amount);
    f[key]=joy<1?clamp((amount-joy)/(1-joy)):0;
    f[smile]=joy;
    f['Brow_'+side]=clamp(f['Brow_'+side]-.19*wink,-.6,.81);
    f['Arch_'+side]=clamp(f['Arch_'+side]-.12*wink,-.6,.6);
  }
  return f;
}

export function retarget(obs,base={},options={}){
  const {mirror=true,head=1,mouth=1,eyes=1}=options;
  const pose=resting(),f=pose.face,sign=mirror?-1:1;
  const relative=key=>obs[key]-(base[key]??0);
  const lift=(key,gate=.025)=>clamp((relative(key)-gate)/Math.max(.36,1-(base[key]??0)-gate));
  const avg=(key,gate)=>(lift(key+'L',gate)+lift(key+'R',gate))*.5;
  pose.turn=clamp(sign*head*soft(relative('yaw'),.6),-32,32);
  pose.nod=clamp(head*soft(relative('pitch'),.65),-18,18);
  pose.tilt=clamp(sign*head*soft(relative('roll'),.5),-23,23);
  const smile=avg('mouthSmile',.04),frown=avg('mouthFrown');
  f.Smile=clamp(.21+smile*.92-frown*1.07,-.61,1);
  f.Smirk=clamp(.115+Math.abs(relative('mouthSmileL')-relative('mouthSmileR'))*.56,0,.48);
  f.Jaw_Open=clamp(mouth*(lift('jaw',.016)*1.44-.36*lift('press')) ,0,.89);
  f.Round=clamp(mouth*(lift('round')*1.22+lift('pout',.08)*.48),0,.9);
  f.Pout=clamp(mouth*lift('pout',.08)*.62,0,.68);
  f.Seal=clamp((avg('mouthPress',.05)+lift('press'))*(1-f.Jaw_Open),0,.86);
  f.Stretch=clamp(mouth*(avg('mouthStretch')+.25*smile)*(1-f.Round),0,.82);
  if(options.lips&&obs.mouthUpperUpL!=null&&obs.mouthLowerDownL!=null){
    const travel=k=>clamp((relative(k+'L')+relative(k+'R'))*.5-.035);
    const aperture=.29*travel('mouthUpperUp')+.35*travel('mouthLowerDown');
    f.Jaw_Open=clamp(f.Jaw_Open+mouth*aperture*(1-f.Seal)*(1-f.Jaw_Open/.89),0,.89);
  }
  let x=0,y=0,weight=0;
  for(const side of sides){
    const id=mirror?(side==='L'?'R':'L'):side;
    const blink=clamp((lift('eyeBlink'+id,.05)*eyes-.035)*1.6);
    const visible=(1-blink)**2;
    f['Blink_'+side]+=blink*(1-f['Blink_'+side]);
    f['Wide_'+side]=clamp(lift('eyeWide'+id,.04)*1.42*eyes*visible,0,.82);
    // Squint scores are high even with open eyes when smiling.
    f['Joy_'+side]=clamp(smile*(.17+.72*blink)*lift('eyeSquint'+id,.08));
    const down=lift('browDown'+id,.055),up=lift('browOuterUp'+id,.045),inner=lift('inner',.05);
    f['Brow_'+side]=clamp(.69*up+.55*inner-.77*down,-.6,.81);
    f['Arch_'+side]=clamp(.54*(down+up-inner),-.6,.6);
    x+=relative('iris'+id)*visible;
    y+=(relative('eyeLookUp'+id)-relative('eyeLookDown'+id))*visible;
    weight+=visible;
  }
  if(weight>.16){
    f.Look_X=clamp(sign*soft(x/weight,.012)*4.4*eyes,-.8,.8);
    f.Look_Up=clamp(soft(y/weight,.047)*1.15*eyes,-.57,.58);
  }
  shapeWink(f);
  return pose;
}

export function median(rows){
  const result={};
  for(const key of Object.keys(rows[0])){
    const a=rows.map(row=>row[key]).sort((a,b)=>a-b);
    result[key]=a[Math.floor(a.length*.5)];
  }
  return result;
}

export class FaceInput{
  constructor(autoCenter=true){
    this.last=-Infinity;
    this.base=autoCenter?null:{};
    this.blinks={};
    this.rows=[];
    this.pose=resting();
    this.time=null;
    this.head={turn:new DampedSpring(30,43,2.3),nod:new DampedSpring(31,45,1.6),tilt:new DampedSpring(29,43,1.8)};
  }
  center(){
    this.base=null;
    this.blinks={};
    this.rows.length=0;
    this.last=-Infinity;
    this.obs=null;
  }
  accept(obs,now){
    if(!obs){
      if(now-this.last>260)this.rows.length=0;
      return;
    }
    if(now-this.last>260)this.rows.length=0;
    this.last=now;
    if(!this.base){
      if(Math.max(obs.eyeBlinkL,obs.eyeBlinkR)>.58||obs.jaw>.35)return;
      if(!this.rows.length)this.start=now;
      this.rows.push(obs);
      if(this.rows.length<7||now-this.start<520)return;
      this.base=median(this.rows);
      this.rows.length=0;
    }
    // A blink can start and end between two expensive WebGL frames.
    this.obs={...obs};
    for(const side of sides){
      const key='eyeBlink'+side,peak=this.blinks[side];
      if(peak&&now-peak.time<55&&peak.value>obs[key])this.obs[key]=peak.value;
      else if(obs[key]>.5)this.blinks[side]={value:obs[key],time:now};
    }
  }
  status(now){
    if(now-this.last>320)return 'lost';
    return this.base?'tracking':'centering';
  }
  sample(now,options){
    const dt=this.time===null?16:clamp(now-this.time,0,100);
    this.time=now;
    const active=this.obs&&now-this.last<=210;
    const next=active?retarget(this.obs,this.base,options):resting();
    const smooth=(a,b,ms)=>b+(a-b)*Math.exp(-dt/(active?ms:125));
    const old=this.pose;
    // Head angles are degrees. Blink, gaze and speech have independent timing.
    const mirror=options?.mirror??true;
    for(const k of ['turn','nod','tilt']){
      const spring=this.head[k];
      if(!active||this.mirror!==mirror||dt>=100)spring.velocity=0;
      next[k]=active?old[k]+spring.step(next[k]-old[k],dt):smooth(old[k],next[k],125);
    }
    this.mirror=mirror;
    for(const k of Object.keys(next.face)){
      const blink=k.startsWith('Blink'),look=k.startsWith('Look');
      if(look&&active&&Math.min(next.face.Blink_L,next.face.Blink_R)>.6)next.face[k]=old.face[k];
      const ms=blink?(next.face[k]>old.face[k]?9:23):k.startsWith('Joy')?20:look?(options?.lips?32:58):
        ['Jaw_Open','Round','Pout','Stretch','Seal'].includes(k)?24:46;
      next.face[k]=smooth(old.face[k],next.face[k],ms);
    }
    this.pose=next;
    return next;
  }
}
