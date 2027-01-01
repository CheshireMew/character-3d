// In metres, glTF world axes. Frame numbers mark changes of support and
// expression in the performance study. We solve the skeleton in its own bind
// space, without importing vertices, body proportions or faces from the film.
import * as T from 'three';
import {takes,portion,smooth} from './reactions14.mjs';
import { clamp, v, Q, M, rot, R, unit } from './reactionMath.mjs';

export function curve(table,t){
  let i=0;
  while(i<table.length-2&&t>table[i+1][0])i++;
  const a=table[i],b=table[i+1],h=b[0]-a[0],s=clamp((t-a[0])/h,0,1);
  // Monotone tangents. Held contacts must have zero velocity on both sides.
  const tangent=(prev,p,next,j)=>{
    if(!prev||!next)return 0;
    const x=(p[j]-prev[j])/(p[0]-prev[0]),y=(next[j]-p[j])/(next[0]-p[0]);
    return x*y>0?2*x*y/(x+y):0
  };
  return a.slice(1).map((x,k)=>{
    const j=k+1;
    return x+(b[j]-x)*s*s*(3-2*s)+s*(1-s)*h*((1-s)*tangent(table[i-1],a,b,j)-s*tangent(a,b,table[i+2],j))
  })
}
// Hips offset X/Y/Z, yaw, knee separation. Left is screen right.
export const load=[
[0,0,-.003,0,0,0],[5,-.038,-.017,-.005,-4,.035],[10,-.047,-.003,.011,-5,.04],[16,-.015,-.019,.03,-2,.01],[21,.04,-.013,.049,3,.025],[26,.046,-.006,.064,4,.03],
[31,.008,-.014,.079,1,.01],[40,-.015,-.004,.078,1,0],[61,-.022,-.007,.070,-3,0],[75,.011,-.006,.066,-5,0],[90,.021,-.011,.06,2,.045],
[97,.013,-.024,.052,5,.11],[104,.035,-.126,-.005,6,.045],[111,.022,-.39,-.168,9,.02],[120,.009,-.533,-.223,8,.014],[132,.009,-.532,-.224,8,.014],
[144,.012,-.533,-.226,8,.02],[149,.011,-.539,-.222,8,.02],[152,-.005,-.485,-.212,7,.025],[156,-.025,-.187,-.07,4,.06],
[159,-.055,.024,.045,1,.022],[162,-.057,.082,.05,-3,.03],[165,-.057,.007,.038,-4,.08],[166,-.053,-.02,.031,-4,.105],
[169,-.045,-.087,.014,-4,.13],[172,-.029,-.057,.006,-1,.085],[174,-.021,-.052,.003,-1,.07],[180,-.01,-.004,0,0,.015],[188,0,-.009,.004,1,.02],[198,.012,-.006,.001,1,0],
[207,.017,-.009,-.001,1,.02],[220,.029,-.017,.012,-4,.03],[236,.025,-.01,.014,-5,.025],[244,.022,-.006,.01,-3,0],
[263,.032,-.012,.011,-6,.02],[274,.027,-.012,.008,-5,.03],[281,.011,-.019,0,0,.055],[288,-.021,-.012,-.006,4,.03],
[297,-.029,-.004,-.004,6,0],[313,-.032,-.009,.001,6,0],[320,-.026,-.013,0,4,0],[331,-.012,-.005,-.008,0,0],
[341,.017,-.009,.006,-3,.01],[353,.021,-.006,.005,-4,.01],[360,.017,-.008,.003,-3,0],
[384,0,-.004,0,0,0],[390,-.007,-.015,.006,1,.05],[396,.025,-.005,-.022,5,.01],[402,.029,-.035,-.027,6,.095],[411,.016,-.014,-.017,5,.03],[430,-.008,-.005,.005,-2,0],[438,0,-.004,0,0,0]];
// World orientation of ribs and gaze. The chin raises as the spine folds.
const spine=[
[0,0,0,0,0,0,0],[9,2,-5,3,1,3,-3],[19,1,4,-2,1,0,-2],[30,3,8,1,3,-3,2],[46,1,6,1,1,-2,2],
[60,3,3,1,3,-7,-5],[71,0,-6,-1,1,-19,-6],[78,1,-5,-1,1,-16,-3],[90,3,3,-1,3,4,-2],[98,6,7,-1,6,9,-4],
[106,24,12,-2,12,10,-7],[115,60,6,5,17,4,-4],[121,80,4,12,9,3,-5],[134,80,4,12,5,1,-4],[142,80,4,12,9,4,-5],
[150,80,4,12,13,6,-6],[153,50,8,3,20,1,1],[157,13,3,4,5,0,4],[160,-5,-3,3,-7,-2,3],[164,-7,-6,1,-8,-3,0],
[170,11,-3,-4,8,1,-3],[176,0,0,-3,0,0,-2],[182,-3,1,-1,-4,0,-1],[194,-1,2,0,-2,-1,0],[201,-2,3,-1,-4,2,0],
[211,3,0,-2,5,4,-3],[222,6,-5,-4,9,6,-6],[234,3,-5,-2,6,3,-4],[242,1,0,0,2,-1,-2],[253,0,4,1,-1,-3,1],[266,2,5,1,3,-9,4],
[277,2,4,1,2,-10,3],[284,3,0,-1,6,1,1],[293,-3,-4,-3,-7,4,-4],[299,-2,-4,-2,-5,3,-3],[306,1,-1,-2,2,1,-1],
[314,1,-2,-2,-1,2,1],[324,-1,-6,-2,-3,-8,2],[337,2,0,1,4,1,10],[344,3,3,2,4,1,11],[352,0,3,2,0,0,6],[360,0,2,1,-1,0,4],
[384,0,0,0,0,0,0],[389,4,-2,0,4,2,1],[396,-7,5,-4,-9,-3,-6],[404,1,6,-5,1,-5,-4],[416,1,3,-3,3,-2,-6],[435,0,-1,0,0,0,0],[438,0,0,0,0,0,0]];
// Horizontal displacement occurs only during swing. Positive pitch raises
// the heel around the front of the platform shoe.
const footL=[[0,0,0,0,0,0],[6,0,0,0,0,0],[11,.074,.063,.055,4,4],[16,.116,0,.085,5,0],[98,.116,0,.085,5,0],[112,.116,0,.085,5,0],[121,.116,0,.085,5,0],[151,.116,0,.085,5,0],[157.52,.116,0,.085,5,13],[159.5,.084,.073,.107,6,6],[164,.042,.212,.153,5,14],[168,.04,.147,.117,5,12],[172,.002,.01,0,0,9],[173,0,0,0,0,7],[176,0,0,0,0,0],[360,0,0,0,0,0],[384,0,0,0,0,0]];
const footR=[[0,0,0,0,0,0],[20,0,0,0,0,0],[26,.019,.049,.046,2,7],[31,.016,0,.046,6,0],[94,.016,0,.046,6,0],[101,.041,.062,-.270,4,21],[111,.051,.018,-.801,5,57],[119,.058,0,-1.013,5,78],[149,.058,0,-1.013,5,78],[152,.062,.045,-.882,6,71],[154,.064,.078,-.643,6,47],[155.6,.045,.049,-.328,6,27],[156.62,.029,.018,-.136,6,15],[157.66,.017,0,.01,5,9],[158.25,.017,0,.01,5,8],[159.4,.017,.02,.01,5,9],[162,.014,.069,.018,5,8],[165,.002,.019,0,0,8],[166,0,.001,0,0,6],[169,0,0,0,0,0],[360,0,0,0,0,0],[384,0,0,0,0,0]];
// Wrist from shoulder, elbow pole, direction of fingers, palm normal, curl,
// free index. Coordinates mirror on the actor's right side.
const hands={
 drop:[[.209,-.331,.094],[.78,-.18,-1],[.15,-1,.23],[-1,-.1,.15],.14],
 trail:[[.244,-.314,-.003],[.78,-.13,-1],[.21,-.98,.13],[-1,0,-.3],.14],
 swing:[[.194,-.307,.175],[.86,-.28,-1],[.03,-.94,.36],[-1,0,.1],.2],
 point:[[.048,-.092,.374],[.32,-1,-.3],[-.11,.66,.87],[-.31,-1,.2],.84,1],
 pull:[[.06,-.091,.245],[.76,-1,-.26],[.08,.67,.69],[-.7,-.46,.1],.64,.56],
 wonder:[[.047,.019,.187],[.44,-1,-.1],[.03,.97,.11],[-.95,.04,-.24],.61,.15],
 curl:[[.02,-.139,.228],[.87,-.8,-.48],[-.42,.27,.86],[-.85,-.53,.02],.52],
 hush:[[.044,.074,.174],[.25,-1,.02],[-.23,.97,.04],[-.98,-.22,-.23],.13],
 ground:[[.055,-.322,.192],[.26,-.3,-1],[.08,-1,.19],[0,-.18,-1],.035],
 paw:[[.065,-.003,.195],[.76,-1,-.34],[-.06,.89,.43],[-.13,.1,-1],.75],
 pop:[[.074,.029,.191],[.53,-.97,.06],[.15,.94,.4],[-.1,.65,-.84],.77],
 drift:[[.108,-.036,.219],[.78,-.74,-.06],[-.35,.69,.56],[-.34,.53,-1],.67],
 chest:[[.023,-.08,.201],[.82,-1,-.29],[-.88,.41,-.205],[-.23,-.34,-1],.045],
 heart:[[.024,-.091,.204],[.78,-1,-.21],[-.81,.55,-.21],[-.06,-.24,-1],.085],
 waist:[[.079,-.199,.19],[1,0,-.55],[-.36,-.84,.08],[-.91,.09,-.38],.27],
 lift:[[.219,-.084,.209],[.15,-1,-.42],[.7,.62,.34],[-.34,1,.2],.04],
 offer:[[.295,.028,.155],[.1,-1,-.22],[.95,.23,.24],[-.22,1,0],.03],
};
const left=[[0,'drop'],[11,'trail'],[24,'swing'],[34,'drop'],[75,'drop'],[86,'drift'],[96,'hush'],[148,'hush'],[159,'pop'],[165,'pop'],[173,'paw'],[202,'paw'],[219,'drift'],[231,'drift'],[247,'chest'],[262,'heart'],[276,'heart'],[286,'curl'],[295,'waist'],[360,'waist'],[384,'drop'],[389,'drop'],[396,'pop'],[405,'paw'],[414,'drift'],[438,'drop']];
const right=[[0,'drop'],[7,'swing'],[16,'point'],[34,'point'],[54,'point'],[66,'pull'],[74,'wonder'],[87,'curl'],[99,'swing'],[118,'ground'],[149,'ground'],[154,'curl'],[159,'pop'],[165,'pop'],[172,'paw'],[197,'paw'],[207,'drift'],[214,'heart'],[225,'chest'],[234,'heart'],[245,'swing'],[258,'drop'],[279,'drop'],[287,'swing'],[296,'waist'],[315,'waist'],[325,'lift'],[335,'offer'],[344,'offer'],[360,'offer'],[384,'drop'],[390,'swing'],[396,'paw'],[403,'paw'],[421,'heart'],[435,'drop']];

function basis(x,y){
  x=x.clone().normalize();
  const z=v().crossVectors(x,y).normalize();
  return new Q().setFromRotationMatrix(new M().makeBasis(x,v().crossVectors(z,x),z))
}
// Half kneel around the planted front shoe. Locate the pelvis one
// projected thigh behind an almost vertical shin, in this rig's bind pose.
function kneelingSupport(P,sole){
  const shin=P.LowerLeg_L.distanceTo(P.Foot_L);
  const thigh=P.UpperLeg_L.distanceTo(P.LowerLeg_L);
  const [,out,,step,yaw]=footL.find(x=>x[0]===121);
  const [, ,drop,back]=load.find(x=>x[0]===120);
  const pivot=v(.013,-.126,.181);
  const lead=P.Foot_L.clone().add(v(out,0,step)).add(pivot).sub(pivot.clone().applyQuaternion(rot(0,yaw)));
  const height=sole('L',0,0)+shin-(P.UpperLeg_L.y+drop-.021);
  const advance=Math.sqrt(Math.max(0,thigh*thigh-height*height));
  return lead.z-P.UpperLeg_L.z-advance-back
}
function ik(start,goal,pole,l1,l2){
  const u=goal.clone().sub(start);
  const d=clamp(u.length(),Math.abs(l1-l2)+.0004,l1+l2-.00006);
  u.normalize();
  const along=(d*d+l1*l1-l2*l2)/(2*d);
  const height=Math.sqrt(Math.max(0,l1*l1-along*along));
  if(u.lengthSq()<1e-10)u.set(0,-1,0);
  pole.addScaledVector(u,-u.dot(pole));
  if(pole.lengthSq()<1e-10){
    pole.set(0,0,1);
    if(Math.abs(u.z)>.95)pole.set(1,0,0);
    pole.addScaledVector(u,-u.dot(pole))
  }
  pole.normalize();
  return [start.clone().addScaledVector(u,along).addScaledVector(pole,height),start.clone().addScaledVector(u,d)]
}
// A turn or a blend between different knee angles can displace the ankle
// even if both source soles are planted. Reconstruct the support chain
// before contacts. Release on toe-off, with no state carried across seeks.
export function plantedSupport(actor){
  const legs=['L','R'].map(side=>{
    const [hip,knee,foot,skin]=['UpperLeg','LowerLeg','Foot','ShinSkin'].map(k=>actor.rig[k+'_'+side]);
    const bind=v().setFromMatrixPosition(actor.skin.palette.inverses[foot.userData.nxIndex].clone().invert());
    return {hip,knee,foot,skin,bind}
  });
  function point(bone,from,to){
    const parent=bone.parent.getWorldQuaternion(new Q());
    const rotate=new Q().setFromUnitVectors(from.normalize(),to.normalize());
    bone.quaternion.premultiply(parent.clone().invert().multiply(rotate).multiply(parent)).normalize();
    bone.updateMatrixWorld(true)
  }
  return f=>{
    if(actor.pose||!f)return;
    const handoff=f.mix?.b&&(takes[f.mix.a.code]||takes[f.mix.b.code]);
    if(f.code!=='turn'&&!handoff)return;
    for(const {hip,knee,foot,skin,bind} of legs){
      const start=hip.getWorldPosition(v()),mid=knee.getWorldPosition(v()),end=foot.getWorldPosition(v());
      const goal=bind.clone().applyMatrix4(actor.scene.matrixWorld);
      const gap=end.y-goal.y;
      const hold=(1-smooth((gap-.003)/.012))*(1-smooth((end.distanceTo(goal)-.014)/.025));
      if(!hold)continue;
      // Preserve an intentional lift, but do not inherit a below-ground
      // interpolation between two different hip and knee rotations.
      if(handoff)goal.y=Math.max(goal.y,end.y);
      else goal.y=end.y;
      goal.lerp(end,1-hold);
      if(goal.distanceToSquared(end)<1.e-10)continue;
      const forward=mid.clone().sub(start).normalize().sub(end.clone().sub(mid).normalize());
      const [bend,ankle]=ik(start,goal,forward,start.distanceTo(mid),mid.distanceTo(end));
      const sole=foot.getWorldQuaternion(new Q());
      // Swing the authored skin frame with the leg. Copying the IK bone's
      // absolute roll twists the stocking on interpolated support frames.
      const skinWorld=skin.getWorldQuaternion(new Q());
      const swing=new Q().setFromUnitVectors(end.clone().sub(mid).normalize(),
                                             ankle.clone().sub(bend).normalize());
      for(const bone of [hip,knee,foot,skin])actor.snapshot(bone);
      point(hip,mid.sub(start),bend.clone().sub(start));
      point(knee,foot.getWorldPosition(v()).sub(bend),ankle.sub(bend));
      const shin=knee.getWorldQuaternion(new Q());
      foot.quaternion.copy(shin).invert().multiply(sole).normalize();
      foot.updateMatrixWorld(true);
      skin.position.copy(foot.worldToLocal(bend));
      skin.quaternion.copy(sole).invert().multiply(swing).multiply(skinWorld).normalize();
      skin.updateMatrixWorld(true)
    }
  }
}
// Drive the paired cloth/skin correctives with the same angles as the source
// rig. Tracks participate in the action mixer, including crossfades and seeks.
function correctiveTracks(actor){
  const groups=['Body','Hosiery','Coat','Chiffon','Hands'].map(k=>actor.parts[k]);
  const digits=['Thumb','Index','Middle','Ring','Little'];
  const names=['拇指','食指','中指','无名指','小指'];
  return (samples,pose)=>{
    const weights={};
    for(const side of ['L','R']){
      const {shoulder,elbow,wrist,hip,knee,ankle,flex}=pose[side];
      const shape=(key,angle,lo,hi)=>weights[key+'_·_'+side]=clamp((angle-lo)/(hi-lo),0,1);
      weights['Fix_·_UpperArm_'+side]=clamp((shoulder-21)/62,0,1);
      weights['Fix_·_LowerArm_'+side]=clamp((elbow-21)/84,0,1);
      weights['Fix_·_LowerLeg_'+side]=clamp((knee-18)/75,0,1);
      shape('肩线',shoulder,26,88);shape('肩后搭接',shoulder,11,39);
      shape('Fold',elbow,93,114);shape('肘外侧',elbow,65,123);
      shape('腕部',wrist,22,78);shape('髋部',hip,40,97);
      shape('膝窝',knee,18,87);shape('脚踝',ankle,6,38);
      const suffix=side==='L'?'':'_other';
      for(const [i,key] of digits.entries()){
        const [grip,first,last]=flex[i];
        weights['Knuckle_·_'+key+suffix]=clamp(grip,0,1);
        weights[names[i]+'_·_近端'+suffix]=clamp((first-8)/47,0,1);
        weights[names[i]+'_·_远端'+suffix]=clamp((last-8)/47,0,1)
      }
    }
    for(const obj of groups){
      const row=new Array(obj.morphTargetInfluences.length).fill(0);
      for(const [name,i] of Object.entries(obj.morphTargetDictionary))row[i]=weights[name]??0;
      (samples[obj.name+'.morphTargetInfluences']??=[]).push(...row)
    }
  }
}
// Front and heel support come from the shoe's sole in bind space. The
// support point migrates along the forefoot when rolling off the toe.
function soleSupports(actor,P){
  const p=actor.parts.Shoes.geometry.attributes.position,probes={L:[],R:[]};
  for(let i=0;i<p.count;i++){
    if(p.getY(i)>.025)continue;
    const side=p.getX(i)>0?'L':'R',foot=P['Foot_'+side];
    probes[side].push([p.getY(i)-foot.y,p.getZ(i)-foot.z])
  }
  return (side,theta,lift)=>{
    const c=Math.cos(theta*R),s=Math.sin(theta*R);
    let least=1;
    for(const [y,z] of probes[side])least=Math.min(least,c*y-s*z);
    // Leave sub-millimetre clearance between 24 Hz samples during toe roll.
    return lift+.00048+.00042*smooth((theta-7)/4)-least
  }
}
function solve(actor){
  const correct=correctiveTracks(actor);
  const ids=actor.data.bones,inv=actor.meshes[0].skeleton.boneInverses;
  const P={},Q0={},parent={},name={};
  for(const [i,k] of ids.entries()){
    const b=actor.bones[i],m=inv[i].clone().invert();
    P[k]=v().setFromMatrixPosition(m);Q0[k]=new Q().setFromRotationMatrix(m);
    name[k]=b.name;parent[k]=ids[b.parent.userData.nxIndex]
  }
  const sole=soleSupports(actor,P);
  const support=kneelingSupport(P,sole);
  const vec=(a,b)=>P[b].clone().sub(P[a]);
  const lengths=(a,b,c)=>[vec(a,b).length(),vec(b,c).length()];
  const swing=(a,b,to)=>new Q().setFromUnitVectors(vec(a,b).normalize(),to.normalize());

  const results={};
  function bake(m){
    const data={},times=[];
    const put=(k,q)=>{(data[k]??=[]).push(...q.toArray())};
    for(let i=0;i<m.frames;i++){
      const {u,strength:w}=portion(m,i);
      const state={},pose={};times.push(i/24);
      const set=(k,delta)=>{
        state[k]=delta;
        const p=parent[k];
        const q=(state[p]??unit).clone().multiply(Q0[p]).invert().multiply(delta).multiply(Q0[k]).normalize();
        put(name[k]+'.quaternion',q)
      };
      const at=(a,b)=>pos[a].clone().add(vec(a,b).applyQuaternion(state[a]??unit));
      const blend=track=>{
        const start=curve(track,0),row=curve(track,u);
        return row.map((x,i)=>start[i]+(x-start[i])*w)
      };
      const [x,y,z,yaw,splay]=blend(load),[pitch,turn,roll,nod,look,tilt]=blend(spine);
      const sink=w*(.012*smooth((u-112)/6)+.009*smooth((u-118)/3))*(1-smooth((u-148)/5));
      const retreat=w*smooth((u-100)/19)*(1-smooth((u-149)/9));
      const shift=retreat*support;
      const pos={},root=v(x,y-sink,z+shift);
      put(name.Root+'.position',P.Root.clone().add(root));
      set('Hips',rot(18*smooth((-y-.20)/.31),yaw,0));
      pos.Hips=P.Hips.clone().add(root);
      pos.Spine=at('Hips','Spine');
      set('Spine',rot(.91*pitch,.5*(turn+yaw),roll*.72));
      pos.Chest=at('Spine','Chest');
      set('Chest',rot(pitch,turn,roll));
      pos.Neck=at('Chest','Neck');
      set('Neck',rot(.43*pitch+.57*nod,.42*turn+.58*look,(tilt+roll)*.5));
      pos.Head=at('Neck','Head');
      set('Head',rot(nod,look,tilt));
      const low=smooth((-y-.15)/.38);
      for(const [side,s] of [['L',1],['R',-1]]){
        const leg='UpperLeg_'+side,shin='LowerLeg_'+side,foot='Foot_'+side;
        const trackFoot=s>0?footL:footR;
        let [out,lift,step,angle,rollFoot]=blend(trackFoot);
        // The short handles on the individual takes enter and leave the
        // advanced stance. Step into it one foot at a time. Joined takes
        // already share an exact support pose, so never add another step.
        if(w<1&&u>=80&&u<=96){
          const phase=smooth((w-(s>0?0:.54))/(s>0?.54:.46));
          const [sideways,,forward,yaw]=curve(trackFoot,84);
          out=sideways*phase;step=forward*phase;angle=yaw*phase;
          lift=(s>0?.037:.024)*Math.sin(Math.PI*phase);rollFoot=0
        }
        // Follow the moving shin during swing, never pitch the support shoe.
        const toe=rollFoot+(s<0?w*(9*smooth((u-99)/10)*(1-smooth((u-111)/8))+
          18*smooth((u-150)/4)*(1-smooth((u-154)/3))):0);
        const ankle=rot(toe,angle*s,0),pivot=v(.013*s,-.126,.181);
        const target=P[foot].clone().add(v(out*s,lift,step)).add(pivot).sub(pivot.clone().applyQuaternion(ankle));
        if(s<0)target.z+=shift+.137*retreat-.103*w*smooth((u-96)/16)*(1-smooth((u-150)/7));
        target.y=sole(side,toe,lift);
        const origin=at('Hips',leg);
        const [knee,end]=ik(origin,target,v(s*(splay+.035+low*(s>0?.334:.118))+.003*yaw,s<0?-low*.38:0,1),...lengths(leg,shin,foot));
        set(leg,swing(leg,shin,knee.clone().sub(origin)));
        set(shin,swing(shin,foot,end.clone().sub(knee)));
        set(foot,ankle);
        set('ShinSkin_'+side,state[shin]);
        put(name['ShinSkin_'+side]+'.position',knee.clone().sub(end).applyQuaternion(ankle.clone().multiply(Q0[foot]).invert()));
        const shoulder='Shoulder_'+side,upper='UpperArm_'+side,lower='LowerArm_'+side,hand='Hand_'+side;
        const track=s>0?left:right;
        let h=0;while(h<track.length-2&&track[h+1][0]<u)h++;
        const [a,aa]=track[h],[b,bb]=track[h+1],t=smooth((u-a)/(b-a));
        const reach=handName=>((aa===handName?1-t:0)+(bb===handName?t:0))*w;
        const raised=reach('pop')*7+reach('paw')*3+reach('point')*2-reach('ground')*17;
        pos[shoulder]=at('Chest',shoulder);
        const drawBack=reach('hush')*(1-smooth((pitch-11)/31));
        set(shoulder,rot(0,s*drawBack*21,s*(raised-drawBack*6)).multiply(state.Chest));
        const socket=at(shoulder,upper);
        const mir=([x,y,z])=>v(x*s,y,z);
        const digits=vec(hand,'MiddleProximal_'+side).normalize();
        const inward=v(-.73*s,-.68,0);
        const rest=basis(digits,inward).invert();
        function form(key){
          const [offset,pole,d,p,curl,index=0]=hands[key];
          let wrist=socket.clone().add(mir(offset).applyQuaternion(state.Chest));
          let bend=mir(pole).applyQuaternion(rot(0,turn));
          if(key==='ground'){
            // Keep the support hand on the open side of the rear knee.
            wrist=v(-.063-.067*retreat,.111,.171+.121*retreat);
            bend=v(-.75,0,-.98)
          }
          if(key==='hush'){
            // Lead the thumb around the side lock before the temple contact.
            // Both reaction takes use the same continuous reach in head space.
            const lead=actor.data.look?.hairControls?.length
              ? .017*smooth((u-136)/5)*smooth((151-u)/5) : 0;
            wrist=pos.Head.clone().add(v(.111,-.056,.132+lead).applyQuaternion(state.Head));
            wrist.z+=.015*drawBack;
            const clear=Math.exp(-.5*((u-112.8)/3.31)**2)+Math.exp(-.5*((u-153.6)/2.03)**2);
            bend=v(.36+1.55*clear-.21*low,-1+.62*clear,.25+1.27*clear+.27*low)
          }
          const palm=basis(mir(d),mir(p)).multiply(rest);
          if(key==='hush')palm.premultiply(rot(-10,-17,4)).premultiply(state.Head);
          if(key==='ground')palm.premultiply(rot(8,0,11));
          else if(key!=='hush')palm.premultiply(state.Chest);
          return {wrist,bend,palm,curl,index}
        }
        const f=form(aa),g=form(bb),home=form('drop');
        const wrist=home.wrist.lerp(f.wrist.lerp(g.wrist,t),w);
        if(s<0){const swing=Math.exp(-.5*((u-108)/4.84)**2)+.65*Math.exp(-.5*((u-154)/1.75)**2); wrist.x-=.222*swing*w;wrist.z+=.194*swing*w}
        // Clear the raised knee on release, before the hands fold up.
        if(s>0){
          const release=w*Math.exp(-.5*((u-152.7)/1.57)**2);
          wrist.addScaledVector(v(.042,.054,.075),release)
        }
        // The train is wider than the pelvis. Trace the outside of the bell
        // when the idle arm settles or leaves the waist.
        const down=smooth((pos.Spine.y+.18-wrist.y)/.19)*(1-low);
        const forward=smooth((wrist.z-pos.Spine.z-.076)/.21);
        wrist.x+=s*down*(1-forward)*Math.max(0,.304-(wrist.x-pos.Spine.x)*s);
        wrist.z+=down*forward*Math.max(0,.246-(wrist.z-pos.Spine.z));
        const bend=home.bend.lerp(f.bend.lerp(g.bend,t),w);
        const palm=home.palm.slerp(f.palm.slerp(g.palm,t),w);
        const curl=home.curl*(1-w)+w*(f.curl+(g.curl-f.curl)*t),index=w*(f.index+(g.index-f.index)*t);
        const [elbow,actual]=ik(socket,wrist,bend,...lengths(upper,lower,hand));
        const upperQ=swing(upper,lower,elbow.clone().sub(socket)),lowerQ=swing(lower,hand,actual.clone().sub(elbow));
        set(upper,upperQ);set(lower,lowerQ);set(hand,palm);
        set('BicepsTwist_'+side,upperQ);
        // Take only axial twist from the wrist so the lace stays centred.
        const axis=actual.clone().sub(elbow).normalize();
        const twist=palm.clone().multiply(lowerQ.clone().invert());
        const ang=2*Math.atan2(axis.dot(v(twist.x,twist.y,twist.z)),twist.w);
        set('ForearmTwist_'+side,new Q().setFromAxisAngle(axis,.38*Math.sin(ang)).multiply(lowerQ));
        const bendAngle=(a,b)=>state[a].angleTo(state[b])/R;
        const flex=[];
        pose[side]={shoulder:bendAngle(upper,shoulder),elbow:bendAngle(lower,upper),wrist:bendAngle(hand,lower),
          hip:bendAngle(leg,'Hips'),knee:bendAngle(leg,shin),ankle:bendAngle(shin,foot),flex};
        for(const [id,finger] of ['Thumb','Index','Middle','Ring','Little'].entries()){
          const k=finger+'Proximal_'+side,k2=finger+'Intermediate_'+side;
          const ax=vec(k,k2).normalize().cross(inward).normalize();
          const touch=reach('ground');
          const strength=(finger==='Index'?curl*(1-index):curl)+touch*[.06,.015,-.019,-.157+.062*(1-smooth((u-118)/3)),-.165][id];
          const driven=flex[id]=[strength];
          for(const [n,suffix] of ['Proximal','Intermediate','Distal'].entries()){
            const key=finger+suffix+'_'+side;
            const angle=(id?[63,81,49][n]*(.92+.028*id):[15,23,16][n])*strength;
            if(n>0)driven.push(angle);
            const digit=new Q().setFromAxisAngle(ax,R*angle);
            if(n===0&&touch>0){
              const spread=[-6,13,2,-6,-17][id]*touch;
              digit.premultiply(new Q().setFromAxisAngle(v(0,0,1).applyQuaternion(palm.clone().invert()),R*spread))
            }
            const q=Q0[parent[key]].clone().invert().multiply(digit).multiply(Q0[key]);
            put(name[key]+'.quaternion',q)
          }
        }
        // The panels rotate from the waist. The ground pass handles folds
        // that the hip joint cannot express when the hem reaches the floor.
        for(const [panel,amt] of [['Front',1],['Side',.33],['Back',.1]]){
          const key='Auto.Panel'+panel+'_'+side;
          const up=Math.max(0,knee.z-origin.z-.027);
          const flare=amt*up*68+amt*low*9;
          const joint=rot(-flare,yaw,s*(4*low+up*6));
          set(key,joint)
        }
      }
      correct(data,pose)
    }
    const tracks=Object.entries(data).map(([k,values])=>k.endsWith('.morphTargetInfluences')?
      new T.NumberKeyframeTrack(k,times,values):k.endsWith('.position')?
      new T.VectorKeyframeTrack(k,times,values):new T.QuaternionKeyframeTrack(k,times,values));
    results[m.code]=new T.AnimationClip(m.code,(m.frames-1)/24,tracks)
  }
  for(const m of Object.values(takes))bake(m);
  return results
}
// The dual-quaternion leg must bend over several loops of the stocking.
// Keep auxiliary influences and every vertex outside the knee unchanged.
function distributeKneeWeights(actor){
  const names=actor.data.bones;
  for(const side of ['L','R']){
    const thigh=names.indexOf('UpperLeg_'+side),shin=names.indexOf('ShinSkin_'+side);
    if(thigh<0||shin<0)continue;
    const joint=new T.Vector3().setFromMatrixPosition(actor.meshes[0].skeleton.boneInverses[shin].clone().invert());
    for(const mesh of [actor.parts.Hosiery,actor.parts.Body]){
      if(!mesh)continue;
      const {position,skinIndex,skinWeight}=mesh.geometry.attributes;
      let changed=false;
      for(let i=0;i<position.count;i++){
        if((position.getX(i)>0)!==(side==='L'))continue;
        const h=position.getY(i)-joint.y;
        if(Math.abs(h)>.106)continue;
        let total=0,foreign=false;
        for(let j=0;j<4;j++){
          const w=skinWeight.getComponent(i,j),b=skinIndex.getComponent(i,j);
          if(b===thigh||b===shin)total+=w;
          else if(w>1e-7)foreign=true;
        }
        if(foreign||total<.9999)continue;
        const upper=smooth(.5+(h+.03*(position.getZ(i)-joint.z))/.196);
        skinIndex.setXYZW(i,thigh,shin,0,0);skinWeight.setXYZW(i,upper,1-upper,0,0);
        changed=true;
      }
      if(changed){skinIndex.needsUpdate=true;skinWeight.needsUpdate=true}
    }
  }
}
export function installActing(actor,captureOnly=false){
  if(!actor.data.look?.integratedFit?.stockings)distributeKneeWeights(actor);
  if(captureOnly)return;
  Object.assign(actor.clips,solve(actor));
  for(const {code,title,kind,fps,frames,peak} of Object.values(takes))actor.catalog.push({code,title,kind,fps,frames,peak})
}
