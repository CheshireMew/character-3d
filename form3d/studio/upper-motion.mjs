import {OneEuro,DampedSpring} from './live-motion.mjs';

// Body channels are in actor space (+Y up, +Z towards the viewer).
// Roll, yaw, pitch followed by left and right. Per side: arm strength,
// two unit directions, hand strength, palm frame, 15 phalanx directions.
// No camera coordinates or images are stored in a take.
// One additional control for simultaneous thumb/thumb + index/index contact.
export const stride=59, contact=3+stride*2, width=contact+1;
export const blank=()=>Array(width).fill(0);
const clamp=(n,a,b)=>Math.max(a,Math.min(b,n));
const sub=(a,b)=>a.map((x,i)=>x-b[i]);
const add=(a,b)=>a.map((x,i)=>x+b[i]);
const scale=(a,k)=>a.map(x=>x*k);
const mix=(a,b,k)=>a.map((x,i)=>x+(b[i]-x)*k);
const dot=(a,b)=>a.reduce((s,x,i)=>s+x*b[i],0);
const length=a=>Math.hypot(...a);
const norm=(a,fallback=[0,-1,0])=>length(a)>1e-5?scale(a,1/length(a)):fallback;
const valid=p=>p&&Number.isFinite(p.x+p.y+p.z);
const visible=(p,t=.45)=>valid(p)&&(p.visibility??1)>t&&(p.presence??1)>.35;
const dist=(a,b,aspect)=>Math.hypot((a.x-b.x)*aspect,a.y-b.y);
const diff=(p,q,s,aspect=1)=>[(p.x-q.x)*aspect*s,q.y-p.y,q.z-p.z];
const put=(a,i,v)=>{for(let k=0;k<v.length;k++)a[i+k]=v[k]};
const read=(a,i)=>a.slice(i,i+3);
const inView=p=>visible(p,.28)&&p.x>-.08&&p.x<1.08&&p.y>-.08&&p.y<1.08;

const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
const project=(v,n)=>sub(v,scale(n,dot(v,n)));
const perp=v=>norm(project(Math.abs(v[0])<.7?[1,0,0]:[0,0,1],v));
const rad=(a,b)=>Math.acos(clamp(dot(a,b),-1,1));
function arc(a,b,k){
 const t=rad(a,b);
 if(t<.025)return norm(mix(a,b,k));
 const axis=norm(project(b,a),perp(a));
 return add(scale(a,Math.cos(t*k)),scale(axis,Math.sin(t*k)));
}

// Constant-velocity Kalman estimate in camera coordinates. Only used for
// matching a returning hand, never to invent a curl while a finger is hidden.
class Wrist{
 constructor(p,ms){
   this.ms=ms;this.x=p.x;this.y=p.y;this.vx=this.vy=0;
   this.pp=.0004;this.pv=0;this.vv=.64;
 }
 predict(ms){
   const dt=clamp((ms-this.ms)/1000,0,.12);
   return {x:this.x+this.vx*dt,y:this.y+this.vy*dt};
 }
 measure(p,ms){
   const dt=clamp((ms-this.ms)/1000,.005,.12),q=36;
   const a=this.pp+2*dt*this.pv+dt*dt*this.vv+q*dt**4/4;
   const b=this.pv+dt*this.vv+q*dt**3/2;
   const k=a/(a+.0004),v=b/(a+.0004);
   const prev=this.predict(ms);
   for(const id of ['x','y']){
     const d=p[id]-prev[id];
     this[id]=prev[id]+k*d;
     this['v'+id]=clamp(this['v'+id]+v*d,-1.8,1.8);
   }
   this.pp=(1-k)*a;this.pv=(1-k)*b;this.vv+=q*dt*dt-v*b;this.ms=ms;
 }
}

// Require a second measurement for a near-instant reversal. The unconfirmed
// sample must not enter the velocity estimate (or rotate the other fingers).
class Direction{
 constructor(hz,beta,limit){
   this.axes=Array.from({length:3},()=>new OneEuro(hz,beta,1.5,2*beta));
   this.limit=limit;
 }
 suspect(v,now){
   if(this.raw&&now-this.time<240&&dot(v,this.raw)<this.limit&&
      (!this.pending||dot(v,this.pending)<.72)){
     this.pending=v;
     return true;
   }
   this.pending=null;
   return false;
 }
 filter(v,now){
   // A real bend affects multiple axes together. Give all components the
   // same extra bandwidth above 16 degrees, after rejection of bad samples.
   const turn=this.raw?clamp((.96-dot(this.raw,v))*54,0,16):0;
   this.raw=v;this.time=now;
   return norm(v.map((x,i)=>this.axes[i].update(x,now,turn)),v);
 }
 update(v,now){
   if(!this.suspect(v,now))this.value=this.filter(v,now);
   return this.value;
 }
}

// Two predictions of one palm can carry opposite handedness labels. Check
// the whole hand, not just the wrist: two real wrists can cross or touch.
function samePalm(a,b,aspect){
 const size=h=>Math.max(dist(h[0],h[9],aspect),dist(h[5],h[17],aspect));
 const span=Math.min(size(a),size(b));
 if(dist(a[0],b[0],aspect)>.32*span)return false;
 return a.reduce((sum,x,j)=>sum+dist(x,b[j],aspect),0)<a.length*span*.24;
}

// Locate the face and chin even when the hand temporarily hides the eyes.
// All distances below are fractions of image height, including the x axis.
function headZone(p,anchor,aspect){
 const shoulder=visible(p[11])&&visible(p[12])?dist(p[11],p[12],aspect):0;
 if(anchor?.span>.1){
   const s=anchor.span;
   return {x:anchor.x,y:anchor.y+.105*s,rx:.275*s,ry:.45*s};
 }
 if(visible(p[0])){
   const ears=visible(p[7])&&visible(p[8])?dist(p[7],p[8],aspect):0;
   const r=clamp(Math.max(ears*.82,shoulder*.39),.115,.30);
   return {x:p[0].x,y:p[0].y+.24*r,rx:r,ry:1.55*r};
 }
}
function nearHead(v,head,aspect){
 return !!head&&Math.hypot((v.x-head.x)*aspect/head.rx,(v.y-head.y)/head.ry)<1;
}
function byFace(h,head,aspect){
 // A wrist may graze the face even though the palm and fingers extend
 // completely outside it. Check the palm and fingertips as well.
 if(!head)return false;
 const inside=i=>nearHead(h.points[i],head,aspect);
 if(inside(9))return true;
 if(!inside(0))return false;
 return [5,13,17,8,12,16,20].filter(inside).length>=2;
}
const wristMatch=(p,w,aspect)=>visible(p,.52)&&inView(p)&&dist(p,w,aspect)<.145;

// A palm hypothesis must be allowed to remain unmatched. An unsupported
// detection born on the face cannot acquire a track just by persisting.
function assign(p,hands,aspect,tracks,now,head){
 const old=tracks.wrists;
 const score=(i,h)=>{
   const w=h.points[0],joint=p[15+i],last=old[i];
   // Missing evidence is neutral. It must never score as an exact match.
   const delta=inView(joint)?dist(joint,w,aspect):.19;
   const age=last?now-last.ms:Infinity;
   const predicted=age<320?dist(last.predict(now),w,aspect):Infinity;
   const continuing=age<190&&predicted<.135&&now-last.confirmed<420;
   if(byFace(h,head,aspect)&&!wristMatch(joint,w,aspect)&&!continuing)return Infinity;
   // A confidently observed wrist well away from the palm is contrary
   // evidence even outside the face, for example on a sleeve or collar.
   if(visible(joint,.7)&&inView(joint)&&delta>.27&&!continuing)return Infinity;
   const history=age<320?clamp((320-age)/160,0,1)*
     clamp(predicted-.15,-.15,.16):0;
   const edge=i===0?1-w.x:w.x;
   const mismatch=h.label&&h.label!==(i===0?'Left':'Right');
   return delta*2+history+edge*.12+(mismatch ? .045 : 0);
 };
 const best=h=>Math.min(score(0,h),score(1,h));
 hands=hands.filter(h=>Number.isFinite(best(h)));
 const prior=tracks.single;
 let result=[];
 tracks.single=null;
 if(hands.length===2){
   const [a,b]=hands;
   const ab=score(0,a)+score(1,b),ba=score(1,a)+score(0,b);
   if(!Number.isFinite(Math.min(ab,ba))||samePalm(a.points,b.points,aspect)){
     hands=[best(a)<=best(b)?a:b];
   }else result=ab<=ba?[a,b]:[b,a];
 }
 if(hands.length===1){
   const h=hands[0],w=h.points[0];
   let side=score(0,h)<=score(1,h)?0:1;
   const continuous=prior&&now-prior.ms<220&&dist(prior.w,w,aspect)<.16;
   let changes=0;
   if(continuous&&side!==prior.side){
     // Require sustained evidence from the other arm before transferring
     // a single track. Shaky labels alone cannot grow a second hand.
     const joint=p[15+side];
     if(inView(joint)&&dist(joint,w,aspect)<.135)changes=prior.changes+1;
     if(changes<3){
       if(!Number.isFinite(score(prior.side,h))){
         tracks.single={...prior,changes};
         return result;
       }
       side=prior.side;
     }
     else{
       old[prior.side]=null;
       tracks.retired=prior.side;
       changes=0;
     }
   }
   tracks.single={side,w,ms:now,changes};
   result[side]=h;
 }else if(prior&&now-prior.ms<220)tracks.single=prior;
 return result;
}

// Measured elbow plane + two-link reach. For a cropped elbow the pole is
// out and down and the wrist comes forward, never through the chest.
function arm(p,world,i,h,span,aspect,s,anchor,palm){
 const side=(i===0?1:-1)*s, a=p[11+i],b=p[13+i],c=h?.points[0]??p[15+i];
 const haveElbow=inView(b)&&visible(a);
 if(!h&&(!visible(a)||!haveElbow&&!inView(c)))return;
 const root=visible(a)?a:{x:.5+(i===0 ? .16 : -.16)/aspect,y:.55,z:0};
 const ab=world[11+i],eb=world[13+i],wb=world[15+i];
 const unit=(x,y,u,v)=>{
   const flat=diff(y,x,s,aspect);flat[2]=0;
   const measured=valid(u)&&valid(v)?norm(diff(v,u,s)):norm(flat);
   const planar=norm(flat);
   const z=clamp(measured[2],-.72,.99);
   const xy=scale(planar,Math.sqrt(1-z*z));
   return norm(mix(measured,[xy[0],xy[1],z],.55));
 };
 const upper=haveElbow?unit(root,b,ab,eb):[side*.4,-.85,.25];
 if(!inView(c)&&!h)return [upper,norm(add(upper,[0,0,.38]))];
 const lower=haveElbow?unit(b,c,eb,wb):[0,0,1];
 const pixel=scale(diff(c,root,s,aspect),1/Math.max(span,.18));
 // Shoulder width is the per-person image scale, not the avatar's arm span.
 const z=haveElbow&&valid(wb)&&valid(ab)?clamp((ab.z-wb.z)/.34,-.6,1.42):.9;
 const target=[pixel[0]*1.09,pixel[1]*1.09,z];
 if(h){
   // Anchor high hand gestures to the eyes when the shoulders are hidden.
   // The doll has a shorter upper arm and larger head than the performer.
   if(anchor){
     const [x,y]=scale(diff(c,anchor,s,aspect),1/Math.max(.2,anchor.span));
     const blend=haveElbow?clamp((y+.85)*.92,0,.83):1;
     target[0]+=(1.14*x-side*.41-target[0])*blend;
     target[1]+=(.97+1.34*y-target[1])*blend;
   }
   if(!haveElbow||side*target[0]<-.12||target[1]>.12||!inView(p[15+i]))target[2]=Math.max(.85,z);
 }
 const l=clamp(length(target),.32,1.75),axis=norm(target);
 const pole=haveElbow?upper:[side*.93,-.85,-.15];
 let off=sub(pole,scale(axis,dot(axis,pole)));
 if(length(off)<.08){
   const out=[side*.5,-.15,-1];
   off=sub(out,scale(axis,dot(out,axis)));
 }
 const along=(.85*.85-.91*.91+l*l)/(2*l);
 // When the fingers point down, a low inferred elbow can force a backwards
 // wrist. Swivel the elbow around the shoulder-wrist axis, preserving reach.
 let poleDir=norm(off);
 const radius=Math.sqrt(Math.max(.0001,.85*.85-along*along));
 if(palm){
   const toward=project(scale(palm,-1),axis);
   const fore=add(scale(axis,l-along),scale(poleDir,-radius));
   const strain=clamp((.25-dot(fore,palm)/.91)*1.35,0,1);
   if(strain>0&&length(toward)>.12){
     const turn=Math.atan2(dot(axis,cross(poleDir,toward)),dot(poleDir,toward));
     const bound=haveElbow ? .86 : 1.48;
     const step=clamp(turn,-bound,bound)*strain;
     const rotated=add(scale(poleDir,Math.cos(step)),scale(cross(axis,poleDir),Math.sin(step)));
     // Avoid taking an elbow through the chest for a cross-body reach.
     if(side*(axis[0]*along+rotated[0]*radius)>-.1)poleDir=rotated;
   }
 }
 const elbow=add(scale(axis,along),scale(poleDir,radius));
 const reliability=haveElbow?(h ? .83 : .24):1;
 let u=norm(mix(upper,norm(elbow),reliability));
 let v=norm(mix(lower,norm(sub(scale(axis,l),elbow)),reliability));
 // Keep the upper arm outside the rib cage and bound elbow flexion.
 if(side*u[0]<.025&&u[1]<0&&u[2]<.42)u=norm([side*.055,u[1],u[2]]);
 if(dot(u,v)<-.905)v=norm(add(scale(u,-.905),scale(norm(sub(v,scale(u,dot(u,v))),[0,0,1]),.425)));
 return [u,v];
}
// Finger measurements live in the palm frame. Turning a wrist should never
// make a straight finger bend while the wrist and digits settle at different rates.
function fingers(h,s,aspect){
 const {points}=h;
 const world=h.world?.length===21&&h.world.every(valid)?h.world:null;
 // The overlay is the observation in the image plane. World points have a
 // different origin per hand. Use them for relative depth only, and bound
 // foreshortening by the length actually visible in the image.
 const ratio=(i,j)=>dist(points[i],points[j],aspect)/Math.max(.0001,length(diff(world[j],world[i],s)));
 const scaleXY=world?Math.max(ratio(0,9),ratio(5,17),ratio(0,5),ratio(0,17)):1;
 function dir(i,j){
   const v=diff(points[j],points[i],s,aspect);
   v[2]*=aspect;
   if(!world)return norm(v);
   const d=diff(world[j],world[i],s),size=length(d)*scaleXY;
   const flat=Math.hypot(v[0],v[1]);
   if(size<.00001)return norm(v);
   const depth=d[2]*scaleXY*.76+v[2]*.24;
   const limit=Math.sqrt(Math.max((flat*.31)**2,size*size-flat*flat));
   v[2]=clamp(depth,-limit,limit);
   return norm(v,norm(d));
 }
 const base=norm(add(scale(dir(0,9),2),add(dir(0,5),dir(0,13))));
 // With an open hand the four shafts help orient a foreshortened palm.
 // Only correct sideways bias, never borrow finger curl as wrist flexion.
 const across=norm(project(dir(17,5),base),perp(base));
 const sweep=[5,9,13,17].reduce((sum,j)=>{
   const finger=dir(j,j+3);
   return sum+dot(finger,across)*clamp((dot(finger,base)-.48)*3.5,0,1);
 },0);
 const y=norm(add(base,scale(across,sweep*.095)));
 const lateral=project(dir(17,5),y);
 if(length(lateral)<.3||length(diff(points[17],points[5],s))<.0001)return;
 const x=norm(lateral),z=cross(x,y);
 const digits=[];
 for(let f=0;f<5;f++){
   const start=1+f*4,shaft=dir(start,start+3);
   const parts=[0,1,2].map(j=>dir(start+j,start+j+1));
   const straight=clamp((Math.min(...parts.map(v=>dot(v,shaft)))-.88)*9,0,1);
   for(let j=0;j<3;j++){
     const i=start+j,v=norm(mix(parts[j],shaft,.7*straight));
     if(length(diff(points[i],points[i+1],s))<.00001)return;
     digits.push([dot(v,x),dot(v,y),dot(v,z)]);
   }
 }
 return {x,y,digits};
}

// Both pairs must agree in the same camera frame. Normalise distances
// by the smaller visible palm so a close-up needs no different threshold.
function pairedContact(hands,aspect){
 if(hands.length!==2)return 0;
 const [a,b]=hands.map(h=>h.points);
 const size=p=>Math.max(dist(p[0],p[9],aspect),dist(p[5],p[17],aspect));
 const span=Math.min(size(a),size(b));
 if(span<.02||dist(a[0],b[0],aspect)<.65*span)return 0;
 const gap=Math.max(dist(a[4],b[4],aspect),dist(a[8],b[8],aspect));
 const opening=Math.min(dist(a[4],a[8],aspect),dist(b[4],b[8],aspect));
 if(opening<Math.max(.38*span,1.45*gap))return 0;
 const u=diff(a[8],a[4],1,aspect),v=diff(b[8],b[4],1,aspect);
 if(u[0]*v[0]+u[1]*v[1]<.6*opening*opening)return 0;
 return clamp((.48-gap/span)/.28,0,1);
}

// Relative bend limits for the two finger hinges. The thumb has a different
// axis of opposition and can also flex sideways at the base.
function hinge(a,b,side,distal,arch){
 const axis=norm(project([1,0,0],a),perp(a));
 const flex=scale(cross(axis,a),side);
 const bend=clamp(Math.atan2(dot(b,flex),dot(b,a)),-.24,distal?1.5:1.94);
 const drift=clamp(dot(b,axis),-.19,.19);
 const v=add(scale(a,Math.cos(bend)),scale(flex,Math.sin(bend)));
 const limited=norm(add(v,scale(axis,drift)));
 // For a paired gesture the observed arch can be almost entirely in
 // the image plane. Preserve that curve within the joint's bend limit.
 if(!arch)return limited;
 const observed=norm(add(b,scale(flex,Math.max(0,-.16-dot(b,flex)))),limited);
 const turn=rad(a,observed);
 return arc(limited,arc(a,observed,Math.min(1,(distal?1.35:1.72)/Math.max(.001,turn))),arch);
}
class Palm{
 constructor(side){
   this.side=side;
   this.x=new Direction(1.35,1.5,.10);
   this.y=new Direction(1.35,1.5,.10);
   this.digits=Array.from({length:15},()=>new Direction(.82,1.75,.24));
 }
 accept({x,y,digits},now,t,k,arch){
   const badX=this.x.suspect(x,now),badY=this.y.suspect(y,now);
   if(badX||badY)return false;
   const f=this.y.filter(y,now);
   put(t,k+8,f);put(t,k+11,norm(project(this.x.filter(x,now),f),perp(f)));
   for(let i=0;i<15;i++){
     let v=this.digits[i].update(digits[i],now);
     const j=k+14+i*3;
     if(i>=3&&i%3===0){
       // Knuckle spread is a deviation from the long axis of the palm.
       // It must not let an occluded finger reverse across its neighbours.
       const fan=clamp(v[0],-.40,.40);
       const bend=clamp(Math.atan2(this.side*v[2],v[1]),-.46,1.67);
       const len=Math.sqrt(1-fan*fan);
       v=[fan,len*Math.cos(bend),this.side*len*Math.sin(bend)];
     }else if(i%3){
       const prev=read(t,j-3);
       if(i>2)v=hinge(prev,v,this.side,i%3===2,i<6?arch:arch*.6);
       else v=arc(prev,v,Math.min(1,1.68/Math.max(.001,rad(prev,v))));
     }
     put(t,j,v);
   }
   return true;
 }
}

// Carry angular velocity along the current shortest arc, in actor space
// for the arm and palm, and in palm space for the finger joints.
class Swing extends DampedSpring{
 follow(a,b,dt){
   if(dt<=0)return a;
   const normal=cross(a,b),sine=length(normal),cosine=dot(a,b);
   if(sine<1e-7&&cosine>0){this.velocity=0;return b}
   const axis=sine<1e-7?cross(a,perp(a)):scale(normal,1/sine);
   const delta=this.step(Math.atan2(sine,cosine),dt,this.axis?dot(this.axis,axis):0);
   this.axis=axis;
   return norm(add(scale(a,Math.cos(delta)),scale(cross(axis,a),Math.sin(delta))));
 }
}

function limbSprings(){
 // Angular errors and speed caps use radians. Keep the wrist slightly
 // quicker than the elbow so a wave need not wait for the whole arm.
 return [
   {joints:[new Swing(34,45,.11,12),new Swing(37,50,.11,12)]},
   {joints:Array.from({length:15},()=>new Swing(49,61,.09,19)),
    swing:new Swing(39,50,.085,14),twist:new DampedSpring(39,50,.085,16)}
 ];
}

// Parallel transport the lateral axis as the palm swings. This leaves a
// single signed twist to interpolate, even when the two poses oppose.
function palmStep(a,t,k,dt,motion){
 const y=read(a,k+8),x=read(a,k+11),end=read(t,k+8);
 const next=motion.swing.follow(y,end,dt);
 const carry=norm(project(x,next),perp(next));
 const goal=norm(project(read(t,k+11),next),carry);
 const twist=Math.atan2(dot(next,cross(carry,goal)),dot(carry,goal));
 const r=motion.twist.step(twist,dt);
 put(a,k+8,next);
 put(a,k+11,add(scale(carry,Math.cos(r)),scale(cross(next,carry),Math.sin(r))));
}
export class UpperMotion{
 constructor(){this.reset()}
 reset(){
   this.pose=blank();this.target=blank();this.seen=Array(5).fill(-Infinity);
   this.shoulders=[0,1,2].map(()=>new OneEuro(1.1,2,1.5,6.4));
   this.torso=Array.from({length:3},()=>new DampedSpring(24,39,.028));
   this.torsoActive=false;
   this.limbs=[limbSprings(),limbSprings()];
   this.arms=Array.from({length:4},()=>new Direction(1.45,1.75,-.18));
   this.palms=[new Palm(-1),new Palm(1)];
   this.tracks={wrists:[],single:null,pending:[]};
   this.head=null;this.accepted=[];this.handTime=-Infinity;this.pairTime=-Infinity;
   this.last=null;this.span=0;this.mirror=null;
 }
 accept({points:p=[],world:w=[],palms=[],aspect,anchor,part},now,mirror){
   if(this.mirror!==mirror){this.reset();this.mirror=mirror}
   const s=mirror?-1:1,t=this.target;
   const region=headZone(p,anchor,aspect);
   if(region)this.head={...region,ms:now};
   const head=this.head&&now-this.head.ms<650?this.head:null;
   // A partial silhouette can produce a high-confidence shoulder on the
   // forehead. Drop only that body observation and keep both measured hands.
   if(anchor&&visible(p[11])&&visible(p[12])&&
      (dist(p[11],p[12],aspect)<anchor.span*.51||
       (p[11].y+p[12].y)/2<anchor.y+.16*anchor.span)){
     p=[];w=[];
   }
   let hands=[];
   if(part!=='pose'){
     this.accepted=[];this.handTime=now;
     const candidates=palms.filter(h=>h.points?.length===21&&h.points.every(valid));
     hands=assign(p,candidates,aspect,this.tracks,now,head);
   }
   if(this.tracks.retired!=null){
     // Bypass the normal occlusion hold on a confirmed correction. Keep the
     // old limb fading out while the newly assigned one blends in.
     const n=mirror?1-this.tracks.retired:this.tracks.retired;
     this.seen[1+2*n]=this.seen[2+2*n]=-Infinity;
     this.pose[3+n*stride]*=.3;
     this.pose[10+n*stride]*=.3;
     this.tracks.retired=null;
   }
   if(part!=='hands'&&visible(p[11])&&visible(p[12])){
     const v=diff(p[11],p[12],1,aspect),span=Math.hypot(v[0],v[1]);
     if(span>.1){
       this.span=this.span ? .65*this.span+.35*span : span;
       t[0]=s*clamp(Math.atan2(v[1],Math.abs(v[0]))*.8,-.29,.29);
       t[1]=valid(w[11])&&valid(w[12])?s*clamp(Math.atan2(w[11].z-w[12].z,Math.abs(w[11].x-w[12].x))*.76,-.52,.52):0;
       t[2]=visible(w[23])&&visible(w[24])&&valid(w[11])&&valid(w[12])?
         clamp((w[23].z+w[24].z-w[11].z-w[12].z)*.9,-.23,.29):0;
       for(let j=0;j<3;j++)t[j]=this.shoulders[j].update(t[j],now);
       this.seen[0]=now;
     }
   }
   for(let n=0;n<2;n++){
     const i=mirror?1-n:n,k=3+n*stride,h=hands[i];
     const index=1+n*2;
     // Never update the fingers twice or alternate between two wrist
     // estimates when a cached companion measurement is used for IK.
     if(part!=='pose'&&!h)this.tracks.pending[i]=null;
     if(part==='hands'&&!h||part==='pose'&&now-this.seen[index+1]<145)continue;
     if(h){
       const wrist=h.points[0],old=this.tracks.wrists[i],start=!old||now-old.ms>320;
       const near=byFace(h,head,aspect);
       if(start&&(near||nearHead(wrist,head,aspect))){
         const prev=this.tracks.pending[i];
         this.tracks.pending[i]={wrist,ms:now};
         if(!prev||now-prev.ms>155||dist(wrist,prev.wrist,aspect)>.125)continue;
       }
       this.tracks.pending[i]=null;
       const raw=fingers(h,s,aspect);
       if(!raw||!this.palms[n].accept(raw,now,t,k,this.pose[contact]))continue;
       // Never feed an unconfirmed prediction back into the wrist tracker.
       if(start)this.tracks.wrists[i]=new Wrist(wrist,now);
       else old.measure(wrist,now);
       if(!near||wristMatch(p[15+i],wrist,aspect))
         this.tracks.wrists[i].confirmed=now;
       this.accepted.push(h);
       this.seen[index+1]=now;
     }
     // Do not reintroduce a rejected hand via the independent body lane.
     // Keep shoulder and elbow movement, and retain pose-only fallback when
     // the hand worker is unavailable.
     let pose=p;
     if(!h&&now-this.handTime<180&&inView(p[15+i])&&nearHead(p[15+i],head,aspect)){
       pose=p.slice();pose[15+i]=undefined;
     }
     const vectors=arm(pose,w,i,h,this.span||.36,aspect,s,anchor,h&&read(t,k+8));
     if(vectors){
       for(let j=0;j<2;j++)put(t,k+1+j*3,this.arms[2*n+j].update(vectors[j],now));
       this.seen[index]=now;
     }
   }
   // Do not break a contact on a single missed hand detection. A real
   // separation, with both hands visible, starts releasing immediately.
   if(part!=='pose'&&this.accepted.length===2){
     t[contact]=pairedContact(this.accepted,aspect);
     this.pairTime=now;
   }
 }
 sample(now){
   const dt=this.last===null?25:clamp(now-this.last,0,95);this.last=now;
   const a=this.pose,t=this.target,fresh=i=>now-this.seen[i]<260;
   const tracked=fresh(0);
   for(let j=0;j<3;j++){
     const spring=this.torso[j];
     if(dt>=95||tracked!==this.torsoActive)spring.velocity=0;
     a[j]+=spring.step((tracked?t[j]:0)-a[j],dt);
   }
   this.torsoActive=tracked;
   const grip=now-this.pairTime<95?t[contact]:0;
   a[contact]+=clamp(grip-a[contact],-dt/105,dt/90);
   const out=a.slice();
   for(let n=0;n<2;n++){
     const k=3+stride*n;
     for(const b of [0,1]){
       const weight=k+7*b,active=fresh(1+n*2+b);
       const cold=a[weight]<.015,motion=this.limbs[n][b];
       // Keep occlusion fading independent of joint momentum. A hand
       // reassigned after loss must never inherit the previous swing.
       if(active&&(!motion.active||cold||dt>=95)){
         for(const joint of motion.joints)joint.velocity=0;
         if(b)motion.swing.velocity=motion.twist.velocity=0;
       }
       motion.active=active;
       a[weight]+=((active?1:0)-a[weight])*(-Math.expm1(-dt/(active?78:135)));
       out[weight]=a[weight];
       if(!active&&a[weight]<.001){
         out.fill(0,weight,b?k+stride:k+7);
         continue;
       }
       if(b&&active){
         if(cold)put(a,k+8,t.slice(k+8,k+14));
         else palmStep(a,t,k,dt,motion);
       }
       const x=read(a,k+11),y=read(a,k+8),z=cross(x,y);
       if(b){put(out,k+8,y);put(out,k+11,x)}
       let j=b?k+14:k+1;
       for(const joint of motion.joints){
         const goal=read(t,j);
         let v=read(a,j);
         if(active){
           v=cold?goal:joint.follow(v,goal,dt);
           put(a,j,v);
         }
         put(out,j,b?add(add(scale(x,v[0]),scale(y,v[1])),scale(z,v[2])):v);
         j+=3;
       }
     }
   }
   return out;
 }
}
