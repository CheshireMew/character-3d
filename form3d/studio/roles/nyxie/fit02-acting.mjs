// Fit02 • 在原有 idle / hello 上表演一次侧听、转头和回应。时间线只供这个独立动作使用。
import {Vector3 as V,Quaternion as Q,Euler,MathUtils} from 'three';
import {restCodes} from '../../continuity.mjs';

const ease=(t,a,b)=>{
  const u=MathUtils.clamp((t-a)/(b-a),0,1);
  return u*u*u*(10+u*(6*u-15));
};
const pos=b=>b.getWorldPosition(new V());
const quat=b=>b.getWorldQuaternion(new Q());
const diff=(a,b)=>a.clone().sub(b);
const swing=(from,to)=>new Q().setFromUnitVectors(from.normalize(),to.normalize());
const axisX=new V(1,0,0);
function orient(a,b,q){
  a.snapshot(b);
  b.quaternion.copy(quat(b.parent).invert()).multiply(q).normalize();
}
// Fit02 stocks the visible shin on a frame below the foot. Keep that frame
// with the solved calf, but retain its authored twist around the shin axis.
function support(a,side){
  const [upper,lower,shoe,skin]=['UpperLeg','LowerLeg','Foot','ShinSkin'].map(id=>a.rig[id+'_'+side]);
  const h=pos(upper),k=pos(lower),f=pos(shoe);
  const thigh=diff(k,h),calf=diff(f,k),u=thigh.length(),v=calf.length();
  const uq=quat(upper),lq=quat(lower),fq=quat(shoe),sq=quat(skin);
  const restAxis=diff(f,h).normalize();
  const right=axisX.clone().addScaledVector(restAxis,-restAxis.x).normalize();
  const lateral=thigh.dot(right);
  return ()=>{
    const top=pos(upper),axis=diff(f,top),len=axis.length();
    axis.normalize();
    const along=(len*len+u*u-v*v)/(2*len);
    const radius=Math.sqrt(Math.max(0,u*u-along*along));
    const forward=new V().crossVectors(axis,axisX).normalize();
    const outward=new V().crossVectors(forward,axis).normalize();
    const s=MathUtils.clamp(lateral,-radius,radius);
    const mid=top.clone().addScaledVector(axis,along).addScaledVector(outward,s)
      .addScaledVector(forward,Math.sqrt(Math.max(0,radius*radius-s*s)));
    const calfSwing=swing(calf,diff(f,mid));
    orient(a,upper,swing(thigh,diff(mid,top)).multiply(uq));
    orient(a,lower,calfSwing.clone().multiply(lq));
    orient(a,shoe,fq);
    orient(a,skin,calfSwing.multiply(sq));
    skin.position.copy(shoe.worldToLocal(mid));
  };
}

const {PI,exp,tanh}=Math;
const pulse=(t,c,r)=>exp(-.5*((t-c)/r)**2);
const smooth=(t,a,b)=>{const x=Math.min(1,Math.max(0,(t-a)/(b-a)));return x*x*(3-2*x)};
const hold=(t,a,b,c,d)=>smooth(t,a,b)-smooth(t,c,d);
const rad=PI/180;
function follow(hz,drag){
 const w=2*PI*hz;
 let y=0,v=0,previous=0;
 return (x,dt)=>{
   if(!dt||dt>.115){previous=y=x;v=0;return x}
   const n=Math.ceil(240*dt),h=dt/n;
   for(let k=1;k<=n;k++){
     v+=h*(w*w*(previous+(x-previous)*k/n-y)-2*w*drag*v);
     y+=v*h;
   }
   previous=x;return y
 }
}
// A brief intake on hearing the sound, a quieter second look and the long
// exhale of a smiling nod. Do not restart the breath at the gesture boundary.
function breathing(t){
 return .91*hold(t,.08,.97,1.12,2.36)+.35*hold(t,2.17,2.72,2.78,3.24)
       +.99*hold(t,3.13,4.13,4.22,5.84);
}
function expressions(face,t,curious,joy){
 const notice=pulse(t,.44,.14)+.72*pulse(t,2.18,.21);
 const recognition=hold(t,3.10,3.52,3.75,4.14);
 const amused=hold(t,1.45,1.75,1.97,2.23);
 const eyesSmile=hold(t,4.60,4.88,5.08,5.43);
 const grin=hold(t,3.47,3.93,5.06,5.79);
 const part=hold(t,.48,.82,1.08,1.48);
 const turn=t<1.93?-1:1;
 face.Smile=Math.max(.04,face.Smile-.21*curious+.13*amused+.25*joy+.09*recognition);
 face.Smirk=.13*amused+.085*recognition;
 face.Jaw_Open=.17*part+.10*recognition+grin*(.17+.23*pulse(t,4.25,.29)+.13*pulse(t,4.96,.19));
 face.Round=.32*part+.14*recognition;
 face.Stretch=.19*grin;
 for(const [side,sign] of [['L',1],['R',-1]]){
   const near=sign===turn?1:0;
   const open=1-face['Blink_'+side];
   face['Brow_'+side]+=(.05+.16*near)*curious+.2*notice+.16*recognition+.085*joy;
   face['Arch_'+side]=(.07+.14*near)*curious+.11*recognition+.13*grin;
   face['Wide_'+side]=open*(.31*notice+.14*curious+.30*recognition);
   face['Joy_'+side]+=joy*.095+.74*eyesSmile+.08*amused;
 }
}
function expression(t,p) {
  const blink=c=>ease(t,c-.091,c)-ease(t,c+.028,c+.168);
  const lid=blink(.67)+blink(2.23)+blink(3.85)+blink(5.00);
  const smile=.16+.19*pulse(t,1.47,.38)+.27*pulse(t,3.21,.40)+.45*pulse(t,4.83,.58);
  const brow=.19*pulse(t,.76,.29)+.21*pulse(t,2.65,.33)+.16*pulse(t,4.42,.22);
  const face=Object.fromEntries(p.actor.data.faceControls.map(id=>[id,0]));
  Object.assign(face,{Blink_L:lid,Blink_R:lid,Smile:smile,Brow_L:brow,Brow_R:.88*brow,
    Joy_L:smile*.14,Joy_R:smile*.14,Focus:.08});
  return face;
}
// A glance at the side, eye contact before turning back, then a nod to the viewer.
function focusVector(t) {
  const glance=(a,b,c,d)=>ease(t,a,b)-ease(t,c,d);
  const one=glance(.243,.397,1.485,1.69),two=glance(1.945,2.115,3.146,3.306);
  const x=(-29*one+27*two)*rad, y=(6.7*one-5.3*two)*rad;
  return new V(Math.sin(x)*Math.cos(y),Math.sin(y),Math.cos(x)*Math.cos(y));
}

export function listenFrame(p,t){
  const greeting=t>=3;
  const f={listenWave:true,code:greeting?'hello':'idle',body:greeting?71*(t-3)/3:119*t/3,
    frame:t*60+1,shot:{view:'full',at:1,end:360},face:expression(t,p),
    pose:{lean:0,roll:0,turn:0,tilt:0,twist:0,nod:0,reach:0,wrist:0,relax:0}};
  if(t>2.80&&t<3.20){
    f.mix={a:{code:'idle',body:Math.min(119,119*t/3)},
           b:{code:'hello',body:Math.max(0,71*(t-3)/3)},r:ease(t,2.80,3.20)};
  }
  return f;
}

// In ordinary shots, respond to the measured face and the current body pose.
// Keep recorded gaze, mouth, eye and manual controls entirely in their own layer.
export function installActing(a,state){
 const base=a.poseLayer,rig=a.rig;
 const chest0=quat(rig.Chest).invert();
 const parent=new Q(),rot=new Q(),eu=new Euler(),delta=new V();
 let weight=1;
 function bend(id,x,y,z,lift=0,forward=0){
   const b=a.rig[id];a.snapshot(b);b.parent.getWorldQuaternion(parent);
   const scale=rad*weight;
   rot.setFromEuler(eu.set(scale*x,scale*y,scale*z,'YXZ')).multiply(parent);
   parent.invert();b.quaternion.premultiply(rot.premultiply(parent)).normalize();
   if(lift||forward)b.position.add(delta.set(0,weight*lift,weight*forward).applyQuaternion(parent));
 }
 const arms=[['L',1],['R',-1]].map(([side,s])=>({side,s,
   upper:follow(1.75+.12*s,.57),lower:follow(1.56-.09*s,.53),hand:follow(2.4,.48)}));
 const inhale=t=>.5-.5*Math.cos(1.68*t);
 function perform(actor,dt){
   const f=actor.performanceFrame,t=f.seconds,waveTake=f.listenWave;
   const face=f.face??{};
   const cycle=waveTake?breathing:inhale;
   const breath=cycle(t),shoulders=cycle(t-.085),release=cycle(t-.245);
   const curious=waveTake?
     .96*hold(t,.22,.62,1.19,1.66)+.82*hold(t,1.97,2.39,2.98,3.35):
     MathUtils.clamp(Math.max(face.Wide_L||0,face.Wide_R||0,.5*(face.Brow_L||0),.5*(face.Brow_R||0)),0,1);
   const joy=waveTake ? .31*hold(t,1.45,1.76,1.92,2.24)+hold(t,3.35,4.12,5.13,5.88):
     MathUtils.clamp(Math.max(face.Smile||0,face.Joy_L||0,face.Joy_R||0),0,1);
   Object.assign(state,{breath,curious,joy});
   if(waveTake)expressions(face,t,curious,joy);
   base(actor,dt);
   // Blend the breathing and free arms out as a directed gesture takes over.
   // The dominant clip changes halfway through a mix and cannot be used as a switch.
   const pair=f.mix;
   const free=pair?.b?MathUtils.lerp(+restCodes.has(pair.a.code),+restCodes.has(pair.b.code),pair.r):
     +restCodes.has(f.code);
   const aimed=f.aim?Math.max(f.aim.reach,f.aim.focus,f.aim.turn):0;
   weight=waveTake?1:a.pose?0:free*(1-aimed);
   if(weight<1e-5){
     for(const {upper,lower,hand} of arms){upper(0,0);lower(0,0);hand(0,0)}
     return;
   }
   const listen=hold(t,.32,.92,1.51,2.26),check=hold(t,2.12,2.86,3.06,3.65);
   const lean=waveTake?2.86*listen-2.50*check+.79*pulse(t,1.81,.18)-.92*pulse(t,4.22,.32)
     +1.13*pulse(t,4.96,.25)-.44*pulse(t,5.54,.16):0;
   const peek=waveTake?2.1*listen+1.5*check+1.38*pulse(t,4.92,.24):0;
   const intake=breath-release;
   bend('Spine',.46*peek-.57*breath,.25*lean,lean,.0028*breath,.001*breath);
   bend('Chest',.53*peek-.81*breath,-.74*lean,-.68*lean,.0051*breath,.0044*breath);
   bend('Neck',.66*breath-.40*peek,-.11*lean,.26*lean,-.0025*shoulders);
   if(!waveTake)bend('Head',.72*breath,0,0);
   else bend('Head',.49*release+.89*pulse(t,1.71,.115)-1.65*pulse(t,3.38,.17)
      +1.07*pulse(t,4.91,.17)-.67*pulse(t,5.27,.12),
      .7*lean,.43*lean+1.21*pulse(t,1.34,.225)-.96*pulse(t,3.2,.22));
   const world=eu.setFromQuaternion(a.rig.Chest.getWorldQuaternion(rot).multiply(chest0),'YXZ');
   const tilt=world.z/rad,turn=world.y/rad;
   for(const {side,s,upper,lower,hand} of arms){
     const wave=waveTake&&side==='L'?hold(t,3.10,3.53,5.40,5.93):0;
     const k=1-wave;
     const drive=tilt+.21*turn+.54*lean;
     const f1=upper(drive,dt),f2=lower(f1,dt),f3=hand(f2,dt);
     const inertia=3.2*tanh((f1-drive)*.48);
     const swing=3.7*tanh((f2-f1)*.47);
     const rest=1.13*shoulders+.69*curious+.37*joy;
     // The raised wrist stays on the authored wave. Free arms swing with
     // gravity, then the forearm and wrist trail their moving parent.
     bend('Shoulder_'+side,-.38*shoulders,0,s*(1.18*shoulders+.54*intake)*k,.0012*shoulders);
     bend('UpperArm_'+side,-k*(1.82*release+.26*s*turn),.47*k*inertia,
       k*(.66*inertia-.48*tilt+s*.60*rest));
     bend('LowerArm_'+side,-k*(2.45*curious+1.55*joy+.83*release),.41*swing*k,
       k*(swing+.55*s*rest-.25*tilt));
     const handArc=5.5*tanh((f3-f2)*.72+.26*inertia);
     const waveTip=wave*(4.6*pulse(t,3.89,.097)-5.7*pulse(t,4.33,.094)
       +5.5*pulse(t,4.73,.105)-4.1*pulse(t,5.15,.123));
     bend('Hand_'+side,-1.47*rest,1.63*s*rest+.53*waveTip,
        k*(handArc-s*1.85*curious)+waveTip);
   }
 }
  const rest=quat(rig.Head),undo=rest.clone().invert();
  function turn(name,x,y,z){
    const b=rig[name];
    orient(a,b,new Q().setFromEuler(new Euler(x*rad,y*rad,z*rad,'YXZ')).multiply(quat(b)));
  }
  a.poseLayer=(actor,tick)=>{
    const f=actor.performanceFrame;
    if(!f?.listenWave){
      if(state.active&&f)return perform(actor,state.dt);
      return base(actor,tick);
    }
    const t=f.seconds;
    const key=(a,b,c,e)=>ease(t,a,b)-ease(t,c,e);
    // A glance, a single tilt on hearing the sound, a more level second
    // look. Headings are independent, not a mirrored pair of leaning poses.
    const look=key(.345,.948,1.605,2.284);
    const second=key(2.046,2.653,3.253,3.924);
    const consider=key(.811,1.370,1.605,2.287);
    const near=key(.538,1.165,1.911,2.676);
    const far=key(2.291,2.995,3.271,3.862);
    const greet=key(3.316,3.934,5.159,5.922);
    const ack=key(4.660,4.967,4.986,5.474);
    const load=key(.744,1.684,5.000,5.966);
    const hold=key(1.138,1.779,4.569,5.582);
    const arm=key(3.017,3.625,5.301,5.964);
    const yaw=-10.3*near+5.3*far-4.8*greet;
    // The original performer adds the breathing cycle and the facial rig.
    // Replace the old roll driver at its source, before it reaches the arms.
    Object.assign(f.pose,{turn:(-21*look+17*second-yaw)/.92,twist:yaw/.84,
      lean:(1.15*near+1.5*greet+2.55*ack)/.84,
      roll:(-1.98*near-.61*far+1.15*greet)/.84,
      tilt:(6.35*consider-.82*second+2.48*greet)/.92,
      nod:(-2.66*look+1.37*second+4.08*ack)/.92});
    perform(actor,state.dt);
    const pose=new Euler().setFromQuaternion(quat(rig.Head).multiply(undo),'YXZ');
    // One supporting hip throughout the greeting. A small rotation and a
    // relaxed knee free the other leg. Keep the original ankle contacts.
    if(load>0){
      const plant=[support(a,'L'),support(a,'R')];
      a.snapshot(rig.Hips);
      rig.Hips.position.copy(rig.Hips.parent.worldToLocal(pos(rig.Hips)
        .add(new V(-.0215*load,-.0038*load-.002*ack,-.0065*load))));
      const pelvis=load*(-2.15*near+2.45*far-.64*greet);
      turn('Hips',0,pelvis,-1.17*load);
      for(const settle of plant)settle();
      turn('Spine',.4*hold,-.55*pelvis,-.88*load);
      turn('Chest',-.28*hold,-.45*pelvis,2.03*load);
    }
    // The eyes have already led each turn. Settle the head with an arc in
    // depth, avoiding a second sideways rebound on the hello and the smile.
    const blinkTurn=key(1.892,2.205,2.212,2.593);
    pose.y=rad*(-22.7*look+17.75*second-2.5*greet+.48*ack);
    pose.z=rad*(7.45*consider+.94*near-1.72*second+2.35*greet+1.44*ack);
    pose.x=rad*(-3.15*look+2.34*blinkTurn+1.72*second-1.67*key(3.214,3.626,3.751,4.248)+.83*greet+6.28*ack);
    orient(a,rig.Head,new Q().setFromEuler(pose).multiply(rest));
    // Let one arm hang close to the skirt, not in the same spread pose as
    // the waving hand. The waving elbow folds before the palm comes up.
    const ready=key(2.720,3.289,3.332,3.811);
    const release=key(5.109,5.507,5.563,5.967);
    turn('Shoulder_R',-.42*near,1.6*near,-1.18*load+.72*greet);
    turn('UpperArm_R',-3.3-1.6*hold,-1.8*near,11.8+.67*hold-1.8*near+1.55*far);
    const settle=key(3.518,4.053,4.510,5.119);
    turn('LowerArm_R',-12.8-3.2*near+7.1*settle,2.2*hold,1.6-1.4*near);
    turn('Hand_R',3.63+5.4*settle,1.4,-4.2+1.67*near);
    turn('Shoulder_L',-.6*ready,1.1*arm,1.12*ready-.72*arm);
    turn('UpperArm_L',-3.3*(1-arm)-2.9*ready,-2.2*ready,
      -10.8*(1-arm)+.81*near-1.64*ready-1.12*release);
    turn('LowerArm_L',-9.4*(1-arm)-8.4*ready-4.8*release,.41*near,-2.3*(1-arm)+2.1*ready);
    turn('Hand_L',2.9*(1-arm),-1.3*ready,3.18*(1-arm)-3.6*ready+2.1*release);
    const target=focusVector(t).applyQuaternion(quat(rig.Head).multiply(undo).invert());
    f.face.Look_X=.77*Math.tanh(1.96*Math.atan2(target.x,target.z)/.77);
    f.face.Look_Up=.50*Math.tanh(1.92*Math.asin(MathUtils.clamp(target.y,-1,1))/.50);
  };
}
