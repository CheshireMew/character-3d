import {Quaternion,Euler,MathUtils,Vector3} from 'three';
import {restCodes} from '../../continuity.mjs';
const guarded=new Set(['scanstep','lowlook','spring','recoil','recover','retort','think','laugh','promise','velvet']);
const held=new Set(['thanks','paw','kitten']);
const quiet=new Set(['walk','turn','pivot']);
const both=new Set(['compare','paw','cup','unfold','weave','twobeats','balance','conclude','narrow','distance']);
const leadingRight=new Set(['one','left','doubt','no','glide','offer','spark','pausepalm','wonder','lookback','kitten']);
const rate=(code,side)=>both.has(code)?1:leadingRight.has(code)?(side<0?1:.11):side>0?1:.11;
const headroom=c=>guarded.has(c)?.26:quiet.has(c)?.38:held.has(c)?.54:['listen','no','yes','wonder'].includes(c)?.6:.92;
const room=c=>guarded.has(c)?.14:quiet.has(c)?.14:held.has(c)?.60:.84;
const free=c=>guarded.has(c)||quiet.has(c)||c==='thanks'?0:held.has(c)?.54:restCodes.has(c)?.29:.8;
const d=MathUtils.DEG2RAD;

// Called after the clip and any tracking input, before contact correction
// and skinning. snapshot() restores the unmixed transform on the next seek.
export function makeLayer(source){
  // The head's local axes belong to the imported skeleton. Measure its
  // forward direction against the ready pose, not a guessed bone axis.
  const rest=source.rig.Head.getWorldQuaternion(new Quaternion()).invert();
  const aim=new Vector3(),rotation=new Quaternion();
  function keepContact(actor,frame,code){
    if(!actor.face||code==='turn'||code==='pivot'||code==='walk')return;
    actor.rig.Head.getWorldQuaternion(rotation).multiply(rest);
    aim.set(0,0,1).applyQuaternion(rotation);
    const g=actor.face;
    const tracking=frame.contact*(1-.7*Math.min(1,Math.hypot(g.Look_X,g.Look_Up)/.58));
    const offset=frame.viewYaw*d-Math.atan2(aim.x,aim.z);
    // Hold an orthographic camera's line of sight, irrespective of framing.
    // Partial compensation keeps the side glance, bow and head turn readable.
    g.Look_X=MathUtils.clamp(g.Look_X+tracking*MathUtils.clamp(offset*1.03,-.32,.32),-.91,.91);
    g.Look_Up=MathUtils.clamp(g.Look_Up-tracking*MathUtils.clamp(aim.y*.89,-.19,.19),-.73,.73);
  }
  const parent=new Quaternion(),local=new Quaternion(),delta=new Quaternion(),xyz=new Euler();
  function add(actor,id,x,y,z){
    const bone=actor.rig[id];
    if(!bone||actor.pose?.[id])return;
    actor.snapshot(bone);
    bone.parent.getWorldQuaternion(parent);
    delta.setFromEuler(xyz.set(x*d,y*d,z*d,'YXZ'));
    local.copy(parent).invert().multiply(delta).multiply(parent);
    bone.quaternion.premultiply(local).normalize()
  }
  return function apply(actor){
    const f=actor.performanceFrame,v=f?.pose;
    if(!v||actor.pose)return;
    const code=f.code==='show'?(['hello','explain','think','paw','thanks'][[69,149,227,295,Infinity].findIndex(n=>f.frame<n)]):f.code;
    const pair=f.mix;
    const combine=fn=>pair?.b?(1-pair.r)*fn(pair.a.code)+pair.r*fn(pair.b.code):fn(code);
    const head=combine(headroom),upper=combine(room);
    const {nod,turn,tilt,lean,twist,roll,relax,reach,wrist}=v;
    // Incommensurate breath and weight accents live on the audio clock.
    // The hips and feet follow the IK-baked motion; only the ribs and above
    // receive a delayed recovery. This keeps the toes planted.
    const t=f.seconds,offset=f.variation*.83;
    const still=pair?combine(c=>restCodes.has(c)?1:0):0;
    const envelope=pair?(.26+.74*still)*(f.standby?1:f.contact):0;
    const wave=t*1.51+.43*Math.sin(.49*t+offset)+.37*Math.sin(.24*t+.3)+offset;
    const inhale=envelope*(Math.sin(wave)+.19*Math.sin(2*wave-.2));
    const follow=envelope*Math.sin(wave-.57);
    const sway=envelope*(.57*Math.sin(.73*t+offset)+.43*Math.sin(.321*t-1.2));
    const chin=envelope*(.56*Math.sin(.73*t+offset-.64)+.35*Math.sin(.321*t-1.7));
    add(actor,'Spine',upper*.27*lean-.18*inhale,upper*.28*twist+.22*sway,upper*.26*roll+.23*sway);
    add(actor,'Chest',upper*.73*lean-.51*inhale,upper*.72*twist+.64*sway,upper*.74*roll+.44*sway);
    add(actor,'Neck',head*.33*nod+.16*follow,head*.38*turn+.13*chin,head*.36*tilt-.23*sway);
    add(actor,'Head',head*.67*nod+.41*follow,head*.62*turn+.65*chin,head*.64*tilt-.49*chin);
    if(actor.face&&envelope){
      actor.face.Look_X+=.049*chin;actor.face.Look_Up+=.022*follow;
      actor.face.Focus+=.041*inhale;
    }
    keepContact(actor,f,code);
    const weight=combine(free);
    if(weight<1e-5)return;
    for(const [side,sign] of [['L',1],['R',-1]]){
      const strength=combine(c=>free(c)*rate(c,sign));
      const ease=still*Math.sin(.973*t-.87*sign+.35*Math.sin(.49*t)+offset);
      add(actor,'Shoulder_'+side,-.18*inhale,0,sign*(relax*.89*weight+.59*inhale));
      add(actor,'UpperArm_'+side,-strength*reach*.24-.36*follow,0,sign*(strength*reach*.22-.35*inhale+.28*ease));
      add(actor,'LowerArm_'+side,-strength*reach*.6+.46*ease,0,sign*(strength*reach*.58-.39*follow));
      add(actor,'Hand_'+side,-strength*wrist*.52-.83*ease,sign*(strength*wrist*.42+.58*follow),sign*(strength*wrist*.74+.86*ease))
    }
  }
}

