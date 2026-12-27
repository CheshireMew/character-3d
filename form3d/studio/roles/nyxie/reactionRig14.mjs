// In metres, glTF world axes. Frame numbers mark changes of support and
// expression in the performance study. We solve the skeleton in its own bind
// space, without importing vertices, body proportions or faces from the film.
import * as T from 'three';
import {takes,portion,smooth} from './reactions14.mjs';
const V=T.Vector3,Q=T.Quaternion,M=T.Matrix4,R=Math.PI/180;
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
const rot=(pitch=0,yaw=0,roll=0)=>new Q().setFromEuler(new T.Euler(R*pitch,R*yaw,R*roll,'YXZ'));
const unit=new Q(),v=(x=0,y=0,z=0)=>new V(x,y,z);
function curve(table,t){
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
const load=[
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
const footL=[[0,.015,0,0,1,0],[6,.015,0,0,1,0],[11,.074,.063,.055,4,4],[16,.116,0,.085,5,0],[98,.116,0,.085,5,0],[112,.116,0,.085,5,0],[121,.116,0,.085,5,0],[151,.116,0,.085,5,0],[157.52,.116,0,.085,5,13],[159.5,.084,.073,.107,6,6],[164,.042,.212,.153,5,14],[168,.04,.147,.117,5,12],[172,.025,.01,.008,4,9],[173,.025,0,.008,4,7],[176,.025,0,.008,4,0],[360,.025,0,.008,4,0],[384,.015,0,0,1,0]];
const footR=[[0,.015,0,0,1,0],[20,.015,0,0,1,0],[26,.019,.049,.046,2,7],[31,.016,0,.046,6,0],[94,.016,0,.046,6,0],[101,.041,.062,-.270,4,21],[111,.051,.018,-.801,5,57],[119,.058,0,-1.013,5,78],[149,.058,0,-1.013,5,78],[152,.062,.045,-.882,6,71],[154,.064,.078,-.643,6,47],[155.6,.045,.049,-.328,6,27],[156.62,.029,.018,-.136,6,15],[157.66,.017,0,.01,5,9],[158.25,.017,0,.01,5,8],[159.4,.017,.02,.01,5,9],[162,.014,.069,.018,5,8],[165,.017,.019,.003,4,8],[166,.017,.001,.003,4,6],[169,.017,0,.003,4,0],[360,.017,0,.003,4,0],[384,.015,0,0,1,0]];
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
function ik(start,goal,pole,l1,l2){
  const u=goal.clone().sub(start);
  const d=clamp(u.length(),Math.abs(l1-l2)+.0004,l1+l2-.00006);
  u.normalize();
  const along=(d*d+l1*l1-l2*l2)/(2*d);
  const height=Math.sqrt(Math.max(0,l1*l1-along*along));
  pole.addScaledVector(u,-u.dot(pole)).normalize();
  return [start.clone().addScaledVector(u,along).addScaledVector(pole,height),start.clone().addScaledVector(u,d)]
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
      const strideBack=w*smooth((u-104)/16)*(1-smooth((u-149)/8));
      const pos={},root=v(x,y-sink,z-.137*retreat-.142*strideBack);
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
        const [out,lift,step,angle,toe]=blend(s>0?footL:footR);
        const ankle=rot(toe,angle*s,0),pivot=v(.013*s,-.126,.181);
        const target=P[foot].clone().add(v(out*s,lift,step)).add(pivot).sub(pivot.clone().applyQuaternion(ankle));
        if(s<0)target.z-=.103*w*smooth((u-96)/16)*(1-smooth((u-150)/7))+.142*strideBack;
        target.y=sole(side,toe,lift);
        const origin=at('Hips',leg);
        const [knee,end]=ik(origin,target,v(s*(splay+.035+low*(s>0?.112:.118))+.003*yaw,s<0?-low*.38:0,1),...lengths(leg,shin,foot));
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
            wrist=v(-.063,.111,.171-.106*retreat-.142*strideBack);
            bend=v(-.75,0,-.98)
          }
          if(key==='hush'){
            wrist=pos.Head.clone().add(v(.111,-.056,.132).applyQuaternion(state.Head));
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
export function installActing(actor){
  distributeKneeWeights(actor);
  Object.assign(actor.clips,solve(actor));
  for(const {code,title,kind,fps,frames,peak} of Object.values(takes))actor.catalog.push({code,title,kind,fps,frames,peak})
}
// The tips and nails are rigid at the contact patch. Read the actual pads
// in distal-joint space once. Plant the index and middle first, allowing a
// little clavicle glide as her weight settles. Never accumulate corrections.
function fingertipSupport(actor){
  const {Hand_R:hand,Shoulder_R:shoulder}=actor.rig;
  const patch={Index:[],Middle:[],Ring:[],Little:[],Thumb:[]};
  for(const obj of [actor.parts.Hands,actor.parts.Nails]){
    const {skinIndex,skinWeight,position}=obj.geometry.attributes;
    for(let i=0;i<position.count;i++){
      const id=skinIndex.getX(i),bone=actor.bones[id];
      if(!bone.name.endsWith('Distal_R')||skinWeight.getX(i)<.999)continue;
      const key=bone.name.split('Distal')[0];
      patch[key].push(v().fromBufferAttribute(position,i).applyMatrix4(obj.skeleton.boneInverses[id]))
    }
  }
  const tmp=v(),normal=v(0,0,1);
  function pad(finger){
    const m=actor.rig[finger+'Distal_R'].matrixWorld;
    const low=v(0,Infinity,0);
    for(const pt of patch[finger]){
      tmp.copy(pt).applyMatrix4(m);
      if(tmp.y<low.y)low.copy(tmp)
    }
    return low
  }
  return amount=>{
    if(amount<.001)return;
    const a=pad('Index'),b=pad('Middle');
    if(Math.min(a.y,b.y)>.011)return;
    actor.snapshot(hand);actor.snapshot(shoulder);
    const prev=hand.quaternion.clone(),start=shoulder.position.clone();
    const roll=clamp(Math.atan2(b.y-a.y,Math.max(.012,a.x-b.x)),-.11,.11)*amount;
    const axis=normal.clone().applyQuaternion(hand.parent.getWorldQuaternion(new Q()).invert());
    hand.quaternion.premultiply(new Q().setFromAxisAngle(axis,roll));
    hand.updateMatrixWorld(true);
    const i=pad('Index'),m=pad('Middle');
    const min=Math.min(i.y,m.y,pad('Ring').y,pad('Little').y,pad('Thumb').y);
    const delta=v(clamp(-.045-(i.x+m.x)*.5,-.009,.01)*amount,
      clamp(.00055-min,-.006,.04)*(min<0?1:amount),
      clamp(.07-(i.z+m.z)*.5,-.008,.009)*amount);
    const local=shoulder.parent.getWorldQuaternion(new Q()).invert();
    const contacts=actor.contacts;
    for(const fraction of [1,.5,0]){
      shoulder.position.copy(start).add(delta.clone().multiply(v(fraction,1,fraction)).applyQuaternion(local));
      shoulder.updateMatrixWorld(true);
      contacts.positions();
      if(!actor.collision||contacts.deepest().depth<=.00017)break;
      if(!fraction){
        hand.quaternion.copy(prev);shoulder.position.copy(start);
        shoulder.updateMatrixWorld(true);contacts.positions()
      }
    }
    if(actor.collision)contacts.last.afterMM=contacts.deepest().depth*1000/actor.scale;
    actor.skin.sync()
  }
}
// Close-up gesture: add a fine collision surface on the left cheek.
// The head, neck and ear volumes remain active. Replace only the excess
// padding between the front of the cheek and the approaching digits.
function cheekContacts(actor){
  const c=actor.contacts,full=c.pairs,base=c.balls,balls=base.slice();
  const head=actor.rig.Head,basis=actor.meshes[0].skeleton.boneInverses[head.userData.nxIndex];
  const origin=v().setFromMatrixPosition(basis.clone().invert());
  const digits=base.map((b,i)=>b.group==='finger'&&b.side==='L'?i:-1).filter(i=>i>=0);
  const dense=Array.from(full),grid=new Map(),probe=v();
  // Retain the core of the head as a backstop behind the surface samples.
  for(let j=0;j<full.length;j+=3){
    const i=digits.includes(full[j])?full[j+1]:digits.includes(full[j+1])?full[j]:-1;
    if(i<0||base[i].group!=='head')continue;
    const pt=base[i].o.clone().applyMatrix4(basis.clone().invert()).sub(origin);
    if(pt.x>=-.001&&pt.y<.122&&pt.z>.009){
      const pad=pt.z>.020?2700:1750;
      dense[j+2]=Math.max(1600,full[j+2]-pad)
    }
  }
  for(const name of ['Face','Eyes','Lids']){
    const attr=actor.parts[name].geometry.attributes.position;
    for(let j=0;j<attr.count;j++){
      probe.fromBufferAttribute(attr,j).sub(origin);
      if(probe.x<-.006||probe.x>.113||probe.z<.019||probe.y<-.021||probe.y>.119)continue;
      const key=Math.round(probe.x/.010)+32*Math.round(probe.y/.010)+1024*Math.round(probe.z/.010);
      if(!grid.has(key)||probe.z>grid.get(key).z)grid.set(key,probe.clone())
    }
  }
  // End markers in the general-purpose hand rig lie on the nail. Seat
  // the small contact spheres inside the real pad for a cheek touch.
  const pieces=new Map();
  for(const mesh of [actor.parts.Hands,actor.parts.Nails]){
    const {skinIndex,skinWeight,position}=mesh.geometry.attributes;
    for(let i=0;i<position.count;i++){
      const id=skinIndex.getX(i),bone=actor.bones[id];
      if(skinWeight.getX(i)<.999||!bone.name.endsWith('Distal_L'))continue;
      if(!pieces.has(bone))pieces.set(bone,[]);
      pieces.get(bone).push(v().fromBufferAttribute(position,i).applyMatrix4(mesh.skeleton.boneInverses[id]))
    }
  }
  const cheekDigits=digits.map(i=>{
    const marker=base[i],cloud=pieces.get(marker.bone);
    if(!cloud||marker.o.length()<.003)return i;
    const dir=marker.o.clone().normalize();
    const end=cloud.reduce((d,p)=>Math.max(d,p.dot(dir)),0);
    const r=Math.min(.0062,marker.r);
    if(end-marker.o.length()>marker.r)return i;
    const o=dir.multiplyScalar(Math.min(marker.o.length(),end-r+.0008));
    balls.push({...marker,o,p:v(),r});
    return balls.length-1
  });
  for(const point of grid.values()){
    const d=point.clone().sub(v(.019,.065,.006)).normalize();
    const center=point.addScaledVector(d,-.009).add(origin).applyMatrix4(basis);
    const i=balls.length;
    balls.push({...base[0],o:center,p:v(),r:.010});
    for(const j of cheekDigits)dense.push(i,j,Math.round(1e5*(.010+balls[j].r)))
  }
  const pairs=Uint32Array.from(dense);
  return f=>{
    const on=!actor.pose&&[f?.mix?.a??f,f?.mix?.b].some(p=>{
      const clip=takes[p?.code];if(!clip)return false;
      const {u}=portion(clip,p.body);
      return u>86&&u<157
    });
    c.balls=on?balls:base;c.pairs=on?pairs:full
  }
}
// A fitted opaque upper sleeve under the split cape. Cut the panel on the
// upper-arm loops, reuse their DQ weights and corrective deltas, and end
// inside the sheer puff. The source body and its textures remain intact.
function innerSleeves(actor){
  const skin=actor.parts.Body,src=skin.geometry,att=src.attributes;
  const neck=v(.094,1.305,.038),axis=v(.085,-.179,-.001).normalize();
  const geo=new T.BufferGeometry(),offset=new Float32Array(att.position.count);
  const tmp=v(),indices=[];
  for(let i=0;i<offset.length;i++){
    tmp.fromBufferAttribute(att.position,i);tmp.x=Math.abs(tmp.x);
    const along=tmp.sub(neck).dot(axis);
    const radius=tmp.addScaledVector(axis,-along).length();
    if(radius>.048||along<-.043||along>.181)continue;
    const head=smooth((along+.043)/.022),cuff=smooth((.176-along)/.016);
    offset[i]=head*cuff*(.0028+.0008*smooth((along-.139)/.016))
  }
  for(let i=0;i<src.index.count;i+=3){
    const a=src.index.getX(i),b=src.index.getX(i+1),c=src.index.getX(i+2);
    if(offset[a]&&offset[b]&&offset[c])indices.push(a,b,c)
  }
  for(const key of ['position','normal','skinIndex','skinWeight'])geo.setAttribute(key,att[key]);
  geo.setAttribute('easeOut',new T.BufferAttribute(offset,1));
  geo.setIndex(indices);geo.morphAttributes=src.morphAttributes;
  geo.morphTargetsRelative=src.morphTargetsRelative;
  const mat=new T.MeshStandardMaterial({color:0x1b1925,roughness:.97,side:T.DoubleSide});
  const coat=actor.parts.Coat.material;
  // Capture DQ and material styling before the separate cape pass is installed.
  const compileInner=coat.onBeforeCompile.bind(coat);
  mat.customProgramCacheKey=()=> 'nx-upper-sleeve-17';
  mat.onBeforeCompile=(shader,renderer)=>{
    compileInner(shader,renderer);
    shader.vertexShader='attribute float easeOut;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\ntransformed+=normal*easeOut;')
  };
  const obj=new T.SkinnedMesh(geo,mat);
  obj.name='NX_InnerSleeves';obj.frustumCulled=false;
  obj.bind(skin.skeleton,skin.bindMatrix);
  obj.morphTargetInfluences=skin.morphTargetInfluences;
  obj.visible=false;skin.parent.add(obj);
  return obj
}
// The cape and blouse share an atlas and a draw call. Join the split UV
// seams for classification only; only the island reaching the shoulder
// tips may ride up with the sleeve. No dependence on GLB vertex ordering.
function capePanel(geo){
  const p=geo.attributes.position,tri=geo.index.array,roots=new Int32Array(p.count);
  const canonical=new Map();
  let tip=0;
  function root(i){
    while(roots[i]!==i){roots[i]=roots[roots[i]];i=roots[i]}
    return i
  }
  for(let i=0;i<p.count;i++){
    const x=Math.round(p.getX(i)*1e5),y=Math.round(p.getY(i)*1e5),z=Math.round(p.getZ(i)*1e5);
    const key=x+65536*(y+262144*z);
    roots[i]=canonical.get(key)??i;
    if(roots[i]===i)canonical.set(key,i);
    if(p.getX(i)>p.getX(tip))tip=i
  }
  for(let i=0;i<tri.length;i+=3){
    const a=root(tri[i]);roots[root(tri[i+1])]=a;roots[root(tri[i+2])]=a
  }
  const selected=root(tip),mask=new Uint8Array(p.count);
  for(let i=0;i<p.count;i++)mask[i]=+(root(i)===selected);
  geo.setAttribute('nxCapePanel',new T.BufferAttribute(mask,1))
}

// Resolve the sleeve in the current arm's bending plane, not along a
// camera axis. Distances below are metres on the Nyxie-06 bind mesh.
const sleeveShader=`
struct NxArm {
  mat4 motion;
  vec3 root,axis,shoulder,elbow,upper,fore,bend,lag;
  float angle;
};
uniform NxArm nxArms[2];
uniform vec2 nxCapeFit;
#ifdef NX_CAPE
attribute float nxCapePanel;
#endif
vec3 nxSafeUnit(vec3 a){return a*inversesqrt(max(1e-14,dot(a,a)));}
float nxPositive(float x,float width2){return .5*(sqrt(x*x+width2)+x);}
vec3 nxDressArm(NxArm a,vec3 p,vec3 point){
  #ifdef NX_CAPE
    if(nxCapePanel<.5)return point;
  #endif
  vec3 offset=p-a.root;
  float along=dot(offset,a.axis);
  float radius=length(offset-a.axis*along);
  float flex=smoothstep(29.,99.,a.angle);
  float lean=nxCapeFit.y;
  vec3 carry=(a.motion*vec4(p,1.)).xyz;

  #ifdef NX_PUFF
    // Keep the sewn ring on the upper arm. Gather only the inside of
    // the elbow and the part of the bell sweeping past the front panel.
    float seam=1.-smoothstep(.127,.192,along);
    float front=dot(carry-a.shoulder,a.bend);
    point=mix(point,carry,seam)-a.upper*(.073*flex*smoothstep(-.021,.067,front)*seam);
    vec3 radial=point-a.shoulder;
    radial-=a.upper*dot(radial,a.upper);
    float r=length(radial);
    point-=radial*.74*max(0.,r-.034)/max(.001,r)*(1.-smoothstep(.183,.223,along));
    vec3 sleeve=point-a.elbow;
    sleeve-=a.fore*dot(sleeve,a.fore);
    float d=length(sleeve);
    float inside=smoothstep(.227,.322,along)*(1.-smoothstep(.124,.20,r))
                *smoothstep(.001,.038,-dot(sleeve,a.upper));
    float gather=smoothstep(.170,.225,along)*smoothstep(32.,75.,a.angle)
                *max(1.-smoothstep(.076,.140,r),inside);
    point-=sleeve*.878*max(0.,d-.038)/max(.001,d)*gather;
  #else
    #ifdef NX_CAPE
      // Carry the hem when the torso tips over. Keep the collar fixed.
      float panel=smoothstep(.022,.085,along)*smoothstep(.042,.094,abs(p.x))
                  *(1.-smoothstep(.097,.183,radius));
      point=mix(point,carry,panel*(.09+.84*lean));
      // Apply inertia before arm clearance, only below the anchored shoulder seam.
      point+=a.lag*panel*smoothstep(.042,.148,along);
    #endif
    vec3 local=point-a.shoulder;
    float t=dot(local,a.upper);
    vec3 radial=local-a.upper*t;
    float r=length(radial);
    float follow=1.;
    float clearance;
    #ifdef NX_CAPE
      follow=smoothstep(.035,.071,abs(p.x))*smoothstep(-.014,.094,along);
      // Preserve separation between the piping and the dark facing.
      float wall=(.071+.48*clamp(radius-.070,-.021,.026))*smoothstep(.012,.111,t)+.002;
      vec3 axis=nxSafeUnit(carry-a.shoulder-a.upper*along);
      float edge=lean*smoothstep(.073,.14,p.z)*(1.-smoothstep(.084,.174,abs(p.x)));
      axis=nxSafeUnit(mix(axis,nxSafeUnit(a.motion[2].xyz),.83*edge));
      float pressure=smoothstep(.001,.040,r)*(1.-lean);
      axis=nxSafeUnit(mix(axis,nxSafeUnit(radial),pressure));
      point+=axis*follow*nxPositive(wall-dot(axis,radial),.00006);
      clearance=.064+.48*clamp(.152-along,-.019,.034);
    #else
      // Both ruffles are inside the cape but outside the sheer sleeve.
      float medial=smoothstep(.017,.055,along*.429+.094-abs(p.x));
      float goal=(.051+.58*(r-.048))*(1.-.22*medial);
      point+=radial*(goal/max(.0001,r)-1.);
      float deep=smoothstep(112.,134.,a.angle);
      clearance=.056-.008*deep+(.35-.225*deep)*clamp(.176-along,-.022,.050);
    #endif
    // Distance from the front of the opening to the swept forearm.
    // The rim rolls up the upper arm. Its two frills turn in underneath.
    float c=dot(a.upper,a.fore),s=sqrt(max(.2,1.-c*c));
    float forward=dot(point-a.shoulder,a.bend),u=dot(point-a.elbow,a.fore);
    vec3 q=point-a.elbow;
    float span2=max(0.,dot(q,q)-(t-.198)*(t-.198)-forward*forward);
    float distanceToFold=(.198-t)*s+c*forward;
    float lift=min(.15,nxPositive(clearance-7.5*span2-distanceToFold,.00013)/s);
    lift*=flex*smoothstep(-.028,.012,u)*smoothstep(-.038,.01,forward);
    #ifdef NX_FRILL
      lift=max(lift,.038*flex*smoothstep(-.06,.081,forward)*smoothstep(.024,.148,t));
    #endif
    point-=a.upper*lift*follow;
    #ifdef NX_CAPE
      // Let the embroidered corner hang from the straight arm in a
      // deep fold so the facing cannot roll over the silver piping.
      float hang=lean*(1.-flex)*smoothstep(.061,.114,p.z)*smoothstep(.014,.110,along);
      point=mix(point,carry,.91*hang);
    #endif
  #endif
  return point;
}`;
function fitSleeves(actor){
  const inverse=actor.meshes[0].skeleton.boneInverses;
  const bind=b=>inverse[b.userData.nxIndex];
  const rest=b=>v().setFromMatrixPosition(bind(b).clone().invert());
  const arms=['R','L'].map(side=>{
    const joint=name=>actor.rig[name+'_'+side];
    const shoulder=joint('UpperArm'),elbow=joint('LowerArm'),wrist=joint('Hand');
    const root=rest(shoulder),axis=rest(elbow).sub(root).normalize();
    const state={root,axis,motion:new M(),shoulder:v(),elbow:v(),upper:v(),fore:v(),bend:v(),lag:v(),angle:0};
    return {shoulder,elbow,wrist,state,previous:v(),velocity:v(),ready:false}
  });
  const space=new M(),local=new M(),up=v(),blend=new T.Vector2();
  const nxArms={value:arms.map(a=>a.state)},nxCapeFit={value:blend};
  capePanel(actor.parts.Coat.geometry);
  for(const [part,type] of [['Coat','CAPE'],['Lace','FRILL'],['Chiffon','PUFF']]){
    const mat=actor.parts[part].material,prev=mat.onBeforeCompile,key=mat.customProgramCacheKey();
    mat.customProgramCacheKey=()=>key+'-sleeve16-'+part;
    mat.onBeforeCompile=(shader,renderer)=>{
      prev.call(mat,shader,renderer);
      Object.assign(shader.uniforms,{nxArms,nxCapeFit});
      // The final fit against torso and skirt runs after this arm fit.
      shader.vertexShader='#define NX_'+type+'\n'+sleeveShader+'\n'+shader.vertexShader.replace(
        '#include <displacementmap_vertex>',`#include <displacementmap_vertex>
        if(nxCapeFit.x>0.){
          vec3 draped=nxDressArm(nxArms[position.x>0.?1:0],position,transformed);
          transformed=mix(transformed,draped,nxCapeFit.x);
        }`)
    }
  }
  const cap=(actor.data.wardrobe?.motion?.capeLagMM??0)*.001;
  const prepare=(amount,dt)=>{
    blend.x=amount;
    if(!amount)return;
    space.copy(actor.scene.matrixWorld).invert();
    const chest=actor.rig.Chest;
    local.multiplyMatrices(space,chest.matrixWorld).multiply(bind(chest));
    blend.y=1-smooth((up.set(0,1,0).transformDirection(local).y-.31)/.41);
    for(const arm of arms){
      const {shoulder,elbow,wrist,state:s}=arm;
      s.motion.multiplyMatrices(space,shoulder.matrixWorld).multiply(bind(shoulder));
      s.shoulder.copy(s.root).applyMatrix4(s.motion);
      s.elbow.setFromMatrixPosition(elbow.matrixWorld).applyMatrix4(space);
      s.upper.subVectors(s.elbow,s.shoulder).normalize();
      s.fore.setFromMatrixPosition(wrist.matrixWorld).applyMatrix4(space).sub(s.elbow).normalize();
      s.bend.copy(s.fore).addScaledVector(s.upper,-s.upper.dot(s.fore)).normalize();
      s.angle=s.upper.angleTo(s.fore)/R;
      if(!arm.ready||actor.cloth.cold){
        arm.velocity.set(0,0,0);s.lag.set(0,0,0);arm.ready=true
      }else if(cap&&dt>0){
        const speed=v().subVectors(s.elbow,arm.previous).multiplyScalar(1/dt);
        const impulse=speed.clone().sub(arm.velocity).clampLength(0,20*dt);
        s.lag.multiplyScalar(Math.exp(-dt*16)).addScaledVector(impulse,-.0055).clampLength(0,cap);
        arm.velocity.copy(speed)
      }
      arm.previous.copy(s.elbow)
    }
  }
  return Object.assign(prepare,{nxArms,nxCapeFit})
}
// Shared across the whole studio. Use the DQ palette after pose correction.
function garmentShader(rig){
  const index=name=>rig[name].userData.nxIndex+'.0';
  return `
#if NX_GROUP != 7 && NX_GROUP != 8 && NX_GROUP != 9

struct NxArm {
  mat4 motion;
  vec3 root,axis,shoulder,elbow,upper,fore,bend,lag;
  float angle;
};
uniform NxArm nxArms[2];
uniform vec2 nxCapeFit;

#endif
uniform vec4 nxReact;
uniform vec3 nxKnee,nxOther,nxPelvis,nxRetreat,nxElbow;
vec3 unitBone(float joint,vec3 p){return nxRotate(nxRead(joint,0),p);}
vec3 bonePoint(float joint,vec3 p){
  vec4 q=nxRead(joint,0),d=nxRead(joint,1);
  return nxRotate(q,p)+2.*(q.w*d.xyz-d.w*q.xyz+cross(q.xyz,d.xyz));
}
#if NX_GROUP == 13 || NX_GROUP == 14
attribute vec3 nxRest,nxStride,nxFold,nxPin;
#endif
#if NX_GROUP == 13
attribute float nxShell;
#else
const float nxShell=0.;
#endif
vec3 toBasis(vec3 p,vec3 right,vec3 ahead){return vec3(dot(p,right),p.y,dot(p,ahead));}
vec3 fromBasis(vec3 p,vec3 right,vec3 ahead){return right*p.x+vec3(0.,p.y,0.)+ahead*p.z;}
float rise(float d){return .5*(d+sqrt(d*d+.000006));}
// Keep the gathered cuff behind the palm during wrist flexion. The upper
// under-sleeve and the exposed arm share the same corrected volume.
vec3 sleeveClear(int part,vec3 p,vec3 q,NxArm a){
  float side=p.x<0.?-1.:1.;
  vec3 offset=p-a.root;
  float along=dot(offset,a.axis);
  float radius=length(offset-a.axis*along);
  vec3 palmBase=vec3(.285*side,.945,.051);
  vec3 palmAxis=normalize(vec3(.106*side,-.181,.014));
  float at=dot(p-palmBase,palmAxis);
  float spread=length(p-palmBase-palmAxis*at);
  vec3 local=q-a.elbow;
  float u=dot(local,a.fore);
  vec3 dir=local-u*a.fore;
  float r=length(dir);
  if(part==10){
    vec3 finger=unitBone(side>0.?${index('Hand_L')}:${index('Hand_R')},palmAxis);
    float flex=smoothstep(.12,.96,1.-dot(finger,a.fore));
    float shift=smoothstep(-.061,-.003,at)*(.007+.024*flex+.011*smoothstep(.01,.31,1.-dot(finger,a.fore)));
    q-=a.fore*shift;
    float gap=.027+.81*max(.0,spread-.021)+.017*flex*smoothstep(-.046,-.014,at);
    q+=dir*rise(gap-r)/max(.001,r);
  }
  if(part==0){
    if(p.y<.9){
      vec3 bone=bonePoint(side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')},vec3(side*.061,p.y,.074));
      float elastic=1.-smoothstep(.745,.784,p.y);
      q=mix(q,bone,(.146+.077*smoothstep(-.246,-.088,nxKnee.y-nxPelvis.y))*elastic);
      vec3 hip=bonePoint(${index('Hips')},vec3(.06*side,p.y,.074));
      float edge=smoothstep(.822,.865,p.y);
      q=mix(q,hip,.114*edge);
      float band=smoothstep(.766,.80,p.y)*(1.-smoothstep(.838,.868,p.y));
      q=mix(q,bone,.174*band);
      float flex=smoothstep(.045,.37,1.-unitBone(side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')},vec3(0.,1.,0.)).y);
      q=mix(q,bone,flex*smoothstep(.757,.792,p.y)*.185);
    }
    if(p.y>1.298&&abs(p.x)<.107){
      vec3 center=bonePoint(${index('Neck')},vec3(0.,p.y,.038));
      vec3 to=center-q;
      float edge=smoothstep(1.319,1.364,p.y)*(1.-smoothstep(1.384,1.404,p.y));
      q+=to*(.245*edge+.083+.092*smoothstep(1.387,1.423,p.y));
      q+=to*.123*(1.-smoothstep(1.316,1.359,p.y));
      if(p.y>1.354)q=mix(q,center,.23*smoothstep(.15,.48,1.-unitBone(${index('Chest')},vec3(0.,1.,0.)).y));
    }

    float elbow=smoothstep(.014,.052,along)*(1.-smoothstep(-.18,-.094,at));
    float inArm=1.-smoothstep(.078,.109,min(radius,spread));
    vec3 upper=q-a.shoulder;upper-=dot(upper,a.upper)*a.upper;
    float rolled=smoothstep(40.,110.,a.angle);
    float w=1.-smoothstep(.164,.213,along);
    if(p.y>1.01&&p.y<1.31&&abs(p.x)>.097){
       vec3 b=mix(dir,upper,w);
       q-=b*(.11+.16*rolled)*elbow*inArm;
       float bias=smoothstep(.04,.135,along)*(1.-smoothstep(.26,.358,along));
       q-=b*rolled*bias*.142*inArm;
       float tight=smoothstep(.22,.31,along)*(1.-smoothstep(.32,.395,along));
       q-=b*rolled*tight*.077*inArm;
    }
  }
  return q;
}
// Work in the pelvis heading so turns keep their original silhouette.
// The upper section follows the waist while the lower retains its swing.
vec3 dressSkirt(int part,vec3 p,vec3 q){
 vec3 right=unitBone(${index('Hips')},vec3(1.,0.,0.));right.y=0.;right=normalize(right);
 vec3 ahead=vec3(-right.z,0.,right.x);
 vec3 hips=nxPelvis;
 vec3 l=toBasis(nxKnee-hips,right,ahead),r=toBasis(nxOther-hips,right,ahead);
 vec3 foot=toBasis(nxRetreat-hips,right,ahead);
 vec3 leg=p.x<0.?r:l;
 float lift=smoothstep(-.266,-.036,max(l.y,r.y));
 float spread=max(0.,l.x-.063)+max(0.,-r.x-.063);
 float free=1.-smoothstep(.84,1.108,p.y);
 float hem=1.-smoothstep(.07,.976,p.y);
 float side=p.x<0.?-1.:1.,x=abs(p.x);
 bool outer=part==13||part==14;
 float wing=smoothstep(.022,.166,x);
 float front=smoothstep(.002,.138,p.z);
 vec3 rad=normalize(vec3(p.x,0.,p.z-.075)+vec3(.00001,0.,.00001));
 float legFlow=clamp(leg.z-.011,0.,.131);
 float loosen=(.014+.138*spread)*smoothstep(.00,.186,1.037-p.y);
 float atHip=smoothstep(.68,.845,p.y);
 float extra=outer?.0041:0.;
 vec3 neutral=toBasis(q-hips,right,ahead);
 vec3 carry=toBasis(bonePoint(${index('Hips')},p)-hips,right,ahead);
 vec3 change=toBasis(bonePoint(${index('Spine')},p)-hips,right,ahead);
 float hold=smoothstep(.93,1.095,p.y);
 vec3 layer=mix(carry,change,hold);
 // Keep the panels together through a stride, with free motion at the hem.
 float arc=mix(smoothstep(.058,.168,abs(l.z-r.z)+abs(l.x+r.x)),.93,smoothstep(.265,.493,p.y));
 arc*=1.-smoothstep(-.08,.043,p.z)*smoothstep(.32,.60,p.y);
 float tie=outer?mix(.91*arc,.935,smoothstep(.65,.88,p.y)):.935;
 vec3 z=mix(neutral,layer,tie);
 if(outer){
   float swing=arc*(1.-smoothstep(.43,.872,p.y));
   z.x+=swing*(l.x+r.x)*.30;
   z.z-=swing*max(abs(l.z-r.z)-.036,.0)*.23;
 }
 z+=rad*(loosen+extra*smoothstep(.0,.053,1.12-p.y))*smoothstep(.54,.821,p.y);
 z.z-=front*(1.-smoothstep(.023,.081,x))*loosen;
 z.x-=wing*(1.-smoothstep(.0,.22,1.116-p.y))*.26*loosen*side;
 z.x+=p.x*free*(.16*legFlow+.26*spread)*atHip;
 z.z+=free*(front*.35*legFlow)*(.24+.76*wing);

 z.z-=front*smoothstep(.97,1.055,p.y)*smoothstep(.006,.032,1.119-p.y)*.003;
 z.z-=.016*smoothstep(.052,.134,x)*front*smoothstep(.90,.988,p.y)*(1.-smoothstep(1.,1.08,p.y));
 z.x-=side*.021*smoothstep(.102,.169,x)*smoothstep(.92,1.01,p.y)*(1.-smoothstep(1.04,1.093,p.y));
 if(outer){
    z.z-=smoothstep(.60,.8,p.y)*(1.-smoothstep(.826,.91,p.y))*(1.-smoothstep(.014,.11,p.z))*.017;
    z+=hem*vec3(nxReact.y,nxReact.w,0.)+hem*nxReact.z*rad;
 }

 // Gather the front above the supporting thigh and free the opposite knee.
 if(lift>.0){
   float high=smoothstep(-.262,.036,l.y);
   float rim=clamp((1.116-p.y)/.25,0.,1.);
   float left=smoothstep(-.021,.118,p.x);
   float fall=1.-smoothstep(.87,1.116,p.y);
   vec3 b=p-vec3(0.,.876,.069);
   vec3 waist=toBasis(bonePoint(${index('Spine')},p)-hips,right,ahead);
   b.x*=1.+fall*(.09+left*.17)*(1.-smoothstep(.18,.40,x)*.78);
   b.x+=rad.x*(extra*rim+.012*smoothstep(.0,.08,1.117-p.y));
   float above=smoothstep(.835,1.116,p.y);
   float pitch=unitBone(${index('Spine')},vec3(0.,1.,0.)).z;
   b.x=mix(b.x,waist.x,smoothstep(1.028,1.116,p.y));
   float sideUp=smoothstep(.002,.097,b.x-.72*(l.x-.15));
   float drop=1.-smoothstep(.954,1.116,p.y);
   float near=1.-smoothstep(.0,.145,1.116-p.y);
   b.z*=1.+rim*.11;
   b.z+=.023*front+.01*sideUp+rad.z*(extra+.020)*rim;
   b.z-=.030*smoothstep(.013,.084,-b.z)*rim;
   b.z+=.048*pitch*above;
   b.z-=.068*smoothstep(-.045,.043,-b.z)*above;
   b.y-=.075*pitch*above+.033*front;
   b=mix(b,waist,near);
   b+=rad*(outer?.007:0.)*smoothstep(.0,.047,1.116-p.y);
   b.z+=.047*sideUp*drop*front;
   b.z-=.022*smoothstep(-.038,.074,-b.z)*rim;
   b.x+=side*.014*wing*rim;
   float crest=sideUp*smoothstep(.098,.207,b.z);
   b.y=mix(b.y,.124+.51*max(.0,l.y)+.24*b.y,high*crest);
   float outSide=smoothstep(.018,.189,b.x-l.x);
   b.y-=outSide*(.116+.039*front);
   b.y-=.058*smoothstep(.00,.175,b.x-l.x)*rim;
   b.y-=.006*high*crest*(1.-smoothstep(.015,.087,b.z-l.z));
   b.y-=.010*high*smoothstep(.029,.097,b.x)*smoothstep(.119,.202,b.z);
   b.z+=.018*front*sideUp*drop;
   b.y+=.014*smoothstep(.162,.221,b.z)*smoothstep(.145,.22,b.x)*high;
   b.x+=extra*side*rim;
   b.z+=.018*high*sideUp*(1.-smoothstep(.086,.193,p.z))*smoothstep(.0,.15,1.11-p.y);
   float edge=smoothstep(.00,.043,1.114-p.y);
   b.y+=edge*(outer?.011:(part==12?-.008:.0))*front*.86;
   b.z+=edge*(outer?.006:(part==12?-.006:.0))*front*.67;
   b.x+=side*wing*.015*smoothstep(.0,.048,1.112-p.y);
   b.x+=(.017+.043*high)*smoothstep(.026,.10,p.x)*smoothstep(.0,.081,1.116-p.y)*(1.-smoothstep(.10,.167,p.z));
   b.y+=.034*high*crest*smoothstep(.18,.24,b.z);
   b.y-=.012*high*crest*smoothstep(.094,.188,b.z);
   b.z-=.03*smoothstep(-.034,.025,-b.z)*above;
   if(part==12)b.z+=.0016*front*drop*smoothstep(.04,.054,p.x)*(1.-smoothstep(.073,.095,p.x))*smoothstep(.948,1.008,p.y)*(1.-smoothstep(1.021,1.049,p.y));
   float other=smoothstep(-.24,-.098,r.y)*smoothstep(.17,.265,r.z);
   b.y+=other*smoothstep(.073,.21,b.z)*.155*(1.-sideUp)*rim;
   b=mix(b,waist,smoothstep(1.079,1.108,p.y));
   b+=rad*(outer?.003:0.)*smoothstep(.0,.026,1.116-p.y);
   b.y+=outer?.005*front*smoothstep(.93,1.003,p.y)*(1.-smoothstep(1.04,1.107,p.y)):.0;
   b.x+=.019*high*smoothstep(.04,.097,p.x)*smoothstep(.91,1.02,p.y)*(1.-smoothstep(1.054,1.105,p.y))*(1.-smoothstep(.092,.162,p.z));
   b.x+=.022*high*smoothstep(.05,.11,p.x)*smoothstep(.0,.047,1.119-p.y)*(1.-smoothstep(.101,.178,p.z));
   b.y+=.006*high*crest*smoothstep(.866,.92,p.y)*smoothstep(.1,.18,p.z);
   b.z+=.017*smoothstep(.136,.218,p.z)*smoothstep(-.181,-.082,r.y)*(1.-sideUp)*rim;
   b.y+=high*.012*smoothstep(.103,.121,p.z)*(1.-smoothstep(1.045,1.078,p.y))*smoothstep(.071,.119,b.x)*(1.-smoothstep(.18,.245,b.x))
                 *smoothstep(.045,.107,b.z)*(1.-smoothstep(.177,.231,b.z));
   z=mix(z,b,lift);
 }
 if(outer){
   // Shared floor support avoids tearing the sewn train and lining apart.
   // Open a pocket around the retreating heel before laying out the train.
   float cloth=1.-smoothstep(.448,.594,p.y);
   z=mix(z,vec3(1.18*p.x,p.y-.876,(p.z-.069)*1.31),cloth*lift);
   z.x+=smoothstep(.09,.182,p.x)*smoothstep(-.063,.05,p.z)*.026*(1.-smoothstep(.59,.758,p.y));
   float hide=1.-smoothstep(-.052,.031,p.z);
   float rear=smoothstep(.068,.236,-foot.z);
   float tail=1.-smoothstep(.79,.965,p.y);
   float back=1.-smoothstep(.095,.263,abs(p.x+.073));
   z.z-=rear*hide*back*tail*(.127+max(.0,-foot.z-.128));
   // A turning toe can reach the inside face before the heel swings out.
   if(p.y<.32&&p.x>.034){
     vec3 toe=toBasis(bonePoint(${index('Foot_L')},vec3(.059,.064,.206))-hips,right,ahead);
     float contact=(1.-smoothstep(.065,.168,abs(z.x-toe.x)))*(1.-smoothstep(.049,.144,abs(z.y-toe.y)));
     z.z-=rise(z.z-toe.z+.062)*contact*(1.-smoothstep(.218,.32,p.y))*smoothstep(.034,.135,p.x);
   }
   float anchor=z.y+hips.y;

   float raw=p.y+hips.y-.876;
   anchor=mix(anchor,raw,(1.-smoothstep(.56,.812,p.y))*lift*max(1.-smoothstep(-.122,.065,p.z),.84));
   float fold=max(0.,.126-anchor);
   float gather=min(.47,.925*fold)*smoothstep(0.,.136,fold);
   z.x+=z.x*gather;
   z.z+=(z.z-.059)*gather*.66;
   float puddle=.005+.087*p.y;
   float delta=anchor-puddle;
   float floor=puddle+.5*(delta+sqrt(delta*delta+.00045));
   float ripples=sin(28.*z.x+13.*z.z)+.5*sin(45.*z.z-14.*z.x);
   z.y=floor-hips.y+.0012*cloth*ripples*smoothstep(.013,.14,fold);
   if(part==13){
     float backShell=1.-smoothstep(-.162,-.064,p.z);
     float ease=nxShell*backShell*smoothstep(.252,.473,p.y)*(1.-smoothstep(.67,.765,p.y));
     z.z-=ease*(.0025*arc+.013*lift);
   }
 }
 #if NX_GROUP == 13 || NX_GROUP == 14
   float stride=smoothstep(.033,.205,abs(l.z-r.z));
   z+=mix(mix(nxRest,nxStride,stride),nxFold,lift);
 #endif
 #if NX_GROUP == 13 || NX_GROUP == 14
   return hips+fromBasis(z,right,ahead)+nxPin;
 #else
   return hips+fromBasis(z,right,ahead);
 #endif
}
// Fit the boot and garter openings, then gather the sleeves and collar.
vec3 suitClear(int part,vec3 p,vec3 q,NxArm a){
  float side=p.x<0.?-1.:1.;
  float height=smoothstep(-.249,-.046,nxKnee.y-nxPelvis.y);
  float along=dot(p-a.root,a.axis);
  float lean=1.-unitBone(${index('Spine')},vec3(0.,1.,0.)).y;
  if(part==6){
    if(p.y>.704&&p.y<.868){
      float leg=side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')};
      vec3 base=bonePoint(leg,vec3(.064*side,p.y,.076));
      float vent=smoothstep(.131,.139,p.z)*smoothstep(.742,.776,p.y)*(1.-smoothstep(.833,.846,p.y));
      q+=unitBone(leg,vec3(0.,0.,1.))*.005*vent;
      float seam=smoothstep(.723,.744,p.y)*(1.-smoothstep(.756,.775,p.y));
      q=mix(q,base,.053*seam);
    }
    // Ease the front of the shorts at the hip crease. Keep the rear hem sewn.
    if(p.y>.77&&p.y<1.01){
      float leg=side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')};
      float crease=smoothstep(.076,.61,1.-unitBone(leg,vec3(0.,1.,0.)).y);
      float skirt=smoothstep(.845,.879,p.y)*(1.-smoothstep(.971,1.003,p.y));
      vec3 pelvis=bonePoint(${index('Hips')},vec3(.051*side,p.y,.07));
      q=mix(q,pelvis,skirt*crease*.78*smoothstep(.024,.086,p.z));
      float tie=smoothstep(.77,.815,p.y)*(1.-smoothstep(.838,.877,p.y));
      q=mix(q,bonePoint(leg,p),crease*.98*tie*smoothstep(.02,.084,p.z));
    }
    if(p.y>.36&&p.y<.48){
      float joint=side>0.?${index('LowerLeg_L')}:${index('LowerLeg_R')};
      float tuck=smoothstep(.36,.416,p.y)*(1.-smoothstep(.433,.48,p.y));
      q=mix(q,bonePoint(joint,vec3(.041*side,p.y,.068)),.15*tuck*height);
    }
    if(p.y<.204){
      float joint=side>0.?${index('Foot_L')}:${index('Foot_R')};
      vec3 shoe=bonePoint(joint,vec3(.043*side,p.y,.056));
      float lace=(1.-smoothstep(.119,.201,p.y))*smoothstep(.071,.123,p.y);
      q=mix(q,shoe,lace*.206);
    }
  }
  if(part==9){
    vec3 wrist=q-a.elbow;
    vec3 v=wrist-a.fore*dot(wrist,a.fore);
    float sleeve=smoothstep(.176,.241,along)*(1.-smoothstep(.318,.38,along));
    float r=length(v);
    float bend=smoothstep(83.,124.,a.angle);
    q+=v*rise(.035-r)/max(.001,r)*sleeve*bend;
    float inner=smoothstep(.07,.136,along)*(1.-smoothstep(.162,.202,along));
    float fold=smoothstep(114.,129.,a.angle)*smoothstep(.06,.149,nxElbow.y-nxPelvis.y)*smoothstep(.09,.218,nxKnee.z-nxPelvis.z);
    float front=smoothstep(-.01,.027,dot(q-a.shoulder,a.bend));
    q-=a.upper*(.022*fold*inner*front);
    q+=a.fore*.009*sleeve*fold;
  }
  if(part==7||part==8){
    float rising=smoothstep(.114,.26,nxKnee.z-nxPelvis.z)*height;
    float hem=smoothstep(.052,.115,p.x)*(1.-smoothstep(-.027,.037,p.z));
    hem*=smoothstep(.054,.129,along)*rising;
    q-=hem*(part==7?.067:.019)*a.upper;
    if(part==7){
      float gather=(1.-smoothstep(.095,.119,p.x))*smoothstep(.016,.092,p.x)*smoothstep(.083,.138,p.z)*(1.-smoothstep(1.168,1.241,p.y));
      float tilt=smoothstep(.0,.12,lean)*(1.-smoothstep(.39,.68,lean));
      q+=gather*height*tilt*vec3(.006,.046,-.007);
      float crest=smoothstep(.081,.119,p.x)*smoothstep(.122,.144,p.z)*(1.-smoothstep(1.179,1.226,p.y));
      q.y+=height*tilt*crest*.027;
      float backSleeve=smoothstep(.034,.071,abs(p.x))*(1.-smoothstep(.082,.117,abs(p.x)))*
        (1.-smoothstep(.00,.036,p.z))*smoothstep(1.23,1.30,p.y)*(1.-smoothstep(1.344,1.362,p.y));
      q-=unitBone(${index('Chest')},vec3(0.,0.,1.))*.021*backSleeve;
    }
  }
  if((part==7||part==15)&&p.y>1.34&&p.y<1.416){
    float fold=smoothstep(.016,.24,lean);
    float back=1.-smoothstep(.027,.060,p.z);
    float bind=fold*smoothstep(1.354,1.391,p.y)*(1.-smoothstep(.032,.081,abs(p.x)))*back;
    vec3 seat=bonePoint(${index('Neck')},p-vec3(0.,.008,.014));
    q=mix(q,seat,bind);
    vec3 chin=bonePoint(${index('Head')},vec3(0.,1.404,.038));
    vec3 neck=unitBone(${index('Head')},vec3(0.,1.,0.));
    float collar=smoothstep(1.34,1.394,p.y)*(1.-smoothstep(.052,.075,abs(p.x)));
    q-=neck*collar*rise(dot(q-chin,neck));
  }
  // The rear bow follows the train. The watch chain hangs over the front.
  if(part==15&&p.y<1.121){
    float w=smoothstep(.0,.039,1.122-p.y);
    if(p.z>.09)w=smoothstep(.0,.021,1.122-p.y);
    vec3 right=unitBone(${index('Hips')},vec3(1.,0.,0.));right.y=0.;right=normalize(right);
    vec3 ahead=vec3(-right.z,0.,right.x);
    float front=smoothstep(.042,.118,p.z);
    vec3 follow=dressSkirt(13,p,q);
    float motion=1.-height;
    vec3 tilt=unitBone(${index('Spine')},vec3(0.,0.,1.));
    vec3 bow=follow-ahead*(.007+.006*height);
    vec3 chains=dressSkirt(11,p,q)+normalize(mix(ahead,tilt,.085*height)+vec3(0.,.46*height,0.))*(.012+.048*height);
    q=mix(q,mix(bow,chains,front),w*(1.-.10*motion));
    q-=height*front*w*.012*right*smoothstep(.009,.041,p.x);
  }
  return q;
}
#if NX_GROUP == 6 || NX_GROUP == 15
attribute float nxTrim;
#endif
vec3 backBone(float joint,vec3 v){vec4 q=nxRead(joint,0);return nxRotate(vec4(-q.xyz,q.w),v);}
float liftTrim(float x){return .5*(x+sqrt(x*x+.000001));}
vec3 relAt(float id,vec3 point){return backBone(id,point-bonePoint(id,vec3(0.,0.,0.)));}
vec3 finishTrim(int part,vec3 p,vec3 q,NxArm a,int tag){
  // The authored rig fits the collar, piping, clasp and bow to the chest.
  // Retain the posture correction in suitClear without clamping to the old bust.
  #ifdef NX_FITTED_COLLAR
    if((part==7||part==15)&&p.y>1.20)return q;
  #endif
  float side=p.x>0.?1.:-1.;
  // Both bunched edges meet one plane normal to the bent forearm.
  if(part==9||part==10){
    vec3 finger=unitBone(side>0.?${index('Hand_L')}:${index('Hand_R')},normalize(vec3(side*.106,-.181,.014)));
    float bend=smoothstep(.10,.94,1.-dot(finger,a.fore));
    float seat=.153-.013*bend;
    float d=dot(q-a.elbow,a.fore)-seat;
    if(part==9)q-=a.fore*(liftTrim(d+.0004));
    else q+=a.fore*(liftTrim(.0004-d));
  }
  if(part==9&&p.x<0.){
    float crouch=1.-smoothstep(.44,.78,nxPelvis.y);
    float touch=1.-smoothstep(.021,.095,abs(q.z-nxPelvis.z-.205));
    float outside=1.-smoothstep(.161,.227,nxPelvis.x-q.x);
    vec3 push=vec3(-.025,0.,.024);
    q+=(push-a.fore*dot(a.fore,push))*(touch*outside*crouch*(1.-smoothstep(1.036,1.12,p.y)));
  }
  // Seat the lower sock in the shoe frame; transfer motion to the shin above the rim.
  if(part==6){
    if(p.y<.292){
      float foot=side>0.?${index('Foot_L')}:${index('Foot_R')};
      float flex=smoothstep(.153,.235,p.y);
      vec3 v=vec3(.042*side,p.y,.051);
      float pinch=1.-smoothstep(.167,.23,p.y);
      vec3 sock=mix(p,v,.273*pinch);sock.x-=.005*side*smoothstep(.141,.179,p.y)*(1.-smoothstep(.184,.226,p.y));
      sock.z+=.0025*pinch;
      q=mix(bonePoint(foot,sock),q,flex);
    }
    if(tag==1&&p.y<.813){
      float w=1.-smoothstep(.76,.813,p.y);
      q+=unitBone(side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')},vec3(0.,0.,.013))*w;
    }
  }
  if(part==7){
    if(tag==0){
      vec3 c=relAt(${index('Spine')},q);
      float behind=1.-smoothstep(-.008,.054,p.z);
      float w=(1.-smoothstep(1.179,1.268,p.y))*behind*(1.-smoothstep(.115,.15,abs(p.x)));
      c.y+=w*liftTrim(1.186-c.y);
      q=bonePoint(${index('Spine')},c);
    }
    vec3 body=relAt(${index('Chest')},q);
    float y=smoothstep(1.188,1.244,body.y)*(1.-smoothstep(1.40,1.426,body.y));
    float x=(1.-smoothstep(.074,.108,abs(body.x)))*(1.-smoothstep(.137,.143,abs(p.x)));
    body.z-=liftTrim(body.z-(.142-.24*abs(body.x)-.56*(body.y-1.25)))*x*y;
    q=bonePoint(${index('Chest')},body);
    if(tag==0){
      float torsoFold=smoothstep(.012,.115,1.-unitBone(${index('Chest')},vec3(0.,1.,0.)).y);
      q+=unitBone(${index('Chest')},vec3(0.,.006,0.))*smoothstep(.109,.146,p.z)*(1.-smoothstep(1.155,1.196,p.y))*torsoFold;
    }
    if(tag==1){
      vec3 belt=relAt(${index('Spine')},q);
      float w=smoothstep(.055,.083,abs(p.x))*(1.-smoothstep(1.179,1.224,p.y));
      belt.x-=side*.005*w;
      q=bonePoint(${index('Spine')},belt);
    }
    float pin=1.-smoothstep(1.117,1.151,p.y);
    q+=unitBone(${index('Spine')},vec3(0.,.008,0.))*pin;
  }
  // The high collar and neckline share a conical seat in neck space.
  if(part==7||part==15){
    if(p.y>1.13){
      vec3 local=relAt(${index('Neck')},q);
      vec3 axis=vec3(local.x,0.,local.z-.038);
      float r=length(axis);
      float bound=1.381-.40*(r-.036);
      if(part==7){
        float w=smoothstep(1.133,1.148,p.y)*(1.-smoothstep(.084,.118,r))*(1.-smoothstep(.137,.143,abs(p.x)));
        local.y-=liftTrim(local.y-bound+.0025)*w;
      }else if(tag==1){
        local.y+=liftTrim(bound-local.y+.002);
      }
      q=bonePoint(${index('Neck')},local);
    }
    if(part==15){
      if(tag==2){
        vec3 local=relAt(${index('Chest')},q);
        float z=.146-.24*abs(local.x)-.56*(local.y-1.25);
        local.z+=liftTrim(z-local.z);
        {float lean=smoothstep(.035,.245,1.-unitBone(${index('Chest')},vec3(0.,1.,0.)).y);local.x*=.92-.194*lean;local.y=mix(local.y,p.y,lean*.95);local.z+=lean*.003;local.z=max(local.z,.148-.24*abs(local.x)-.56*(local.y-1.25));}
        q=bonePoint(${index('Chest')},local);
      }
      if(tag!=2&&p.y>1.201&&p.y<1.37&&p.z>.094){
        vec3 seat=relAt(${index('Chest')},q);
        seat.z+=.006;
        q=bonePoint(${index('Chest')},seat);
      }
      if(p.y>1.105&&p.y<1.173&&p.z>.122&&abs(p.x)<.052&&tag!=3){
        q+=unitBone(${index('Spine')},vec3(0.,0.,.012))*smoothstep(1.122,1.147,p.y);
      }
      if(tag==3){
        vec3 local=relAt(${index('Spine')},q);
        vec3 rad=vec3(local.x,0.,local.z-.066);
        local+=normalize(rad)*(.012*smoothstep(1.125,1.161,p.y)*(1.-smoothstep(.077,.09,abs(p.x))*smoothstep(1.15,1.167,p.y)*.81));
        q=bonePoint(${index('Spine')},local);
      }
    }
  }
  return q;
}
`;
}
// Material islands on the Nyxie-06 atlas. Only the elastic bands, original
// neckline, jabot and three pieces of belt piping receive these adjustments.
// The index spans label UV islands; no faces are removed from the source GLB.
function fitTrim(parts,legacy){
  const details=parts.Details.geometry,stocking=parts.Hosiery.geometry;
  const tags=details.attributes._nxtrim,straps=stocking.attributes._nxtrim;
  const trims=new Uint8Array(details.attributes.position.count);
  const bands=new Uint8Array(stocking.attributes.position.count);
  if(tags&&straps){
    trims.set(tags.array);
    bands.set(straps.array)
  }else if(legacy&&trims.length===legacy.counts.Details&&bands.length===legacy.counts.Hosiery){
    for(const [name,mask] of [['Details',trims],['Hosiery',bands]]){
      for(const [slot,range] of Object.entries(legacy.trims[name]))mask.fill(+slot,...range)
    }
  }else throw Error('演播室缺少衣领、腰带或袜带的分区信息');
  details.setAttribute('nxTrim',new T.BufferAttribute(trims,1));
  stocking.setAttribute('nxTrim',new T.BufferAttribute(bands,1));
  // The vamp contains the toe and heel. End the sock inside the closed
  // leather panel, keeping the exposed ankle, the strap and the rim intact.
  const full=stocking.index,p=stocking.attributes.position,keep=[];
  for(let j=0;j<full.count;j+=3){
    const a=full.getX(j),b=full.getX(j+1),c=full.getX(j+2);
    if(Math.max(p.getY(a),p.getY(b),p.getY(c))>=.086)keep.push(a,b,c)
  }
  stocking.setIndex(keep);
  return ()=>stocking.setIndex(full)
}
// Where the two panels were separately skinned, match their bind-space
// weights too. The lining is the reference used to fit the fold shapes.
// Keep all UV, tangent, normal and material splits on the original vertices.
function stitchWeights(panels,welded){
  const revert=[];
  for(const key of ['skinIndex','skinWeight']){
    const raw=panels.map(g=>g.getAttribute(key)),lookup=new Map();
    for(let n=0;n<2;n++)for(let i=0;i<welded[n].length;i++)lookup.set(welded[n][i],n*65536+i);
    for(const [n,g] of panels.entries()){
      const src=raw[n];let copy;
      for(let i=0;i<welded[n].length;i++){
        const at=lookup.get(welded[n][i]),ref=raw[at>>16],j=at&65535;
        if(ref===src&&i===j)continue;
        for(let k=0;k<4;k++){
          const v=ref.getComponent(j,k);
          if(v===src.getComponent(i,k))continue;
          if(!copy)copy=src.clone();
          copy.setComponent(i,k,v)
        }
      }
      if(copy){g.setAttribute(key,copy);revert.push(()=>g.setAttribute(key,src))}
    }
  }
  return ()=>revert.forEach(f=>f())
}
// Both panels share a correction for each welded point, including UV splits.
// Each row stores the welded ID and three signed XYZ offsets in micrometres.
// The basis is evaluated after posing, in the character's horizontal frame.
// Build the two one-ring neighbourhoods around each vulnerable pair. UV
// splits have already been merged into the same node here. Adjacent pieces
// sharing a node form the actual seam, so their contact is intentional.
function seamPairs(panels,ids){
  const seeds=new Uint16Array(seamSeeds);
  const lookup=panels.map((g,n)=>{
    const adj=new Map();
    const key=new Set();
    for(let i=n*3;i<seeds.length;i+=6)
      for(let k=0;k<3;k++)key.add(seeds[i+k]);
    for(let k=0;k<g.index.count;k+=3){
      const a=ids[n][g.index.getX(k)],b=ids[n][g.index.getX(k+1)],c=ids[n][g.index.getX(k+2)];
      if(!key.has(a)&&!key.has(b)&&!key.has(c))continue;
      const face=[a,b,c];
      for(const id of face)if(key.has(id)){
        if(!adj.has(id))adj.set(id,[]);
        adj.get(id).push(face)
      }
    }
    return adj
  });
  const edges=new Map(),out=[];
  const add=(a,b)=>{
    if(b.includes(a[0])||b.includes(a[1])||b.includes(a[2]))return;
    const key=a[0]*4294967296+a[1]*65536+a[2];
    const other=b[0]*4294967296+b[1]*65536+b[2];
    if(!edges.has(key))edges.set(key,new Set());
    const e=edges.get(key);
    if(e.has(other))return;
    e.add(other);out.push([...a,...b])
  };
  for(let i=0;i<seeds.length;i+=6)add(seeds.subarray(i,i+3),seeds.subarray(i+3,i+6));
  const start=out.length;
  for(let i=0;i<seeds.length;i+=6){
    const near=lookup.map((adj,n)=>{
      const j=i+3*n;
      return new Set([...adj.get(seeds[j]),...adj.get(seeds[j+1]),...adj.get(seeds[j+2])])
    });
    for(const a of near[0])for(const b of near[1])add(a,b)
  }
  const extra=out.splice(start);
  extra.sort((a,b)=>{
    for(let k=0;k<6;k++)if(a[k]!==b[k])return a[k]-b[k];
    return 0
  });
  return out.concat(extra)
}
// Per-vertex corrections follow this role's exact vertex order. Share the
// buffers across takes. The WASM source is nyxieSeams18.cpp.
let foldOffsets,seamSeeds,seamKernel;
export async function loadContacts(load){
  [foldOffsets,seamSeeds,seamKernel]=await Promise.all(['foldOffsets','seamSeeds','seamKernel'].map(
    name=>load(name+'.bin','arrayBuffer')));
}
function seamMotion(actor,panels,welded,free,table,uniforms,compatible){
  const fields=panels.map(g=>{
    const attr=new T.BufferAttribute(new Float32Array(3*g.attributes.position.count),3);
    attr.setUsage(T.DynamicDrawUsage);g.setAttribute('nxPin',attr);
    return attr
  });
  if(!compatible)return ()=>{};
  const links=seamPairs(panels,welded);
  const slot=new Map();
  for(const row of links)for(const id of row)if(!slot.has(id))slot.set(id,slot.size);
  const kernel=new WebAssembly.Module(seamKernel);
  const {memory,channel,solve}=new WebAssembly.Instance(kernel,{env:{sin:Math.sin}}).exports;
  if(slot.size>12000||links.length>200000)throw Error('Seam mesh exceeds contact capacity');
  const state=new Float32Array(memory.buffer,channel(0),11264+19);
  const inputs=new Float32Array(memory.buffer,channel(1),slot.size*21);
  const pairs=new Uint16Array(memory.buffer,channel(2),links.length*6);
  const delta=new Float32Array(memory.buffer,channel(3),slot.size*3);
  const visited=new Set();
  for(let i=0;i<links.length;i++)
    for(let j=0;j<6;j++)pairs[i*6+j]=slot.get(links[i][j]);
  const scatter=panels.map((g,n)=>{
    const attrs=g.attributes,refs=[],ids=welded[n];
    for(let i=0;i<ids.length;i++){
      const id=ids[i],j=slot.get(id);
      if(j===undefined)continue;
      refs.push(i*3,j*3);
      if(visited.has(id))continue;
      visited.add(id);
      const at=j*21;
      for(let k=0;k<3;k++)inputs[at+k]=attrs.position.getComponent(i,k);
      inputs[at+3]=n===0?free[i]:0;
      for(let k=0;k<4;k++){
        inputs[at+4+k]=attrs.skinIndex.getComponent(i,k);
        inputs[at+8+k]=attrs.skinWeight.getComponent(i,k)
      }
      inputs.set(table.subarray(id*9,id*9+9),at+12)
    }
    return new Int32Array(refs)
  });
  const joints=['Hips','Spine','Foot_L'].map(s=>actor.rig[s].userData.nxIndex);
  const controls=[uniforms.nxKnee,uniforms.nxOther,uniforms.nxRetreat,uniforms.nxPelvis,uniforms.nxReact];
  const num=slot.size,count=links.length;
  return ()=>{
    const bones=actor.skin.texture.image.data;
    if(bones.length>11264)return;
    state.set(bones);
    for(let k=0;k<5;k++)controls[k].value.toArray(state,11264+k*3);
    state.set(joints,11280);
    solve(num,count);
    for(let n=0;n<2;n++){
      const refs=scatter[n],d=fields[n].array;
      for(let j=0;j<refs.length;j+=2){
        const i=refs[j],k=refs[j+1];
        d[i]=delta[k];d[i+1]=delta[k+1];d[i+2]=delta[k+2]
      }
      fields[n].needsUpdate=true
    }
  }
}
function trainSeam(actor,uniforms){
  const parts=actor.parts;
  const outer=parts.Train.geometry,inner=parts.Lining.geometry;
  const keys=new Map();
  const welded=[outer,inner].map(g=>{
    const p=g.attributes.position,ids=new Uint32Array(p.count);
    for(let i=0;i<p.count;i++){
      const xyz=p.getX(i)+','+p.getY(i)+','+p.getZ(i);
      if(!keys.has(xyz))keys.set(xyz,keys.size);
      ids[i]=keys.get(xyz)
    }
    return ids
  });
  const lining=new Set(welded[1]);
  const free=Uint8Array.from(welded[0],id=>lining.has(id)?0:1);
  outer.setAttribute('nxShell',new T.BufferAttribute(free,1));
  const table=new Float32Array(keys.size*9);
  const panels=actor.data.wardrobe;
  const compatible=panels ?
    keys.size===panels.seams&&[outer,inner].every((g,n)=>{
      const tag=g.attributes._nxseam;
      return tag&&tag.count===welded[n].length&&welded[n].every((value,i)=>tag.getX(i)===value)
    }) :
    keys.size===actor.legacyPanels?.seams&&welded[0].length===actor.legacyPanels.counts.Train&&
      welded[1].length===actor.legacyPanels.counts.Lining;
  if(!compatible)throw Error('长裙内外层已改变，请重新生成折痕和接缝数据');
  {
    const rows=new Int16Array(foldOffsets);
    for(let i=0;i<rows.length;i+=10){
      const at=(rows[i]&65535)*9;
      for(let j=0;j<9;j++)table[at+j]=rows[i+j+1]*1e-6
    }
  }
  for(const [n,g] of [outer,inner].entries()){
    const ids=welded[n],d=new Float32Array(ids.length*9);
    for(let i=0;i<ids.length;i++)
      for(let j=0;j<9;j++)d[i*9+j]=table[ids[i]*9+j];
    const buf=new T.InterleavedBuffer(d,9);
    for(const [slot,name] of ['nxRest','nxStride','nxFold'].entries())
      g.setAttribute(name,new T.InterleavedBufferAttribute(buf,3,slot*3))
  }
  const restore=compatible?stitchWeights([outer,inner],welded):()=>{};
  const sync=seamMotion(actor,[outer,inner],welded,free,table,uniforms,compatible);
  return {sync,restore}
}
function stageLayers(actor,uniforms,inner){
  const syncLining=trainSeam(actor,uniforms);
  const layers18=garmentShader(actor.rig);
  for(const [name,index,func] of [
    ['Body',0,'sleeveClear'],['Inner',0,'sleeveClear'],['Cuffs',10,'sleeveClear'],
    ['ShortSkirt',11,'dressSkirt'],['Ruffles',12,'dressSkirt'],['Train',13,'dressSkirt'],['Lining',14,'dressSkirt'],
    ['Chiffon',9,'suitClear'],['Coat',7,'suitClear'],['Lace',8,'suitClear'],
    ['Details',15,'suitClear'],['Hosiery',6,'suitClear']
  ]){
    const obj=name==='Inner'?inner:actor.parts[name],mat=obj.material,prev=mat.onBeforeCompile,key=mat.customProgramCacheKey();
    mat.customProgramCacheKey=()=>key+'-wardrobe18-'+name;
    mat.onBeforeCompile=(s,r)=>{
      prev.call(mat,s,r);
      Object.assign(s.uniforms,uniforms);
      const call=func+'('+index+',position,transformed'+(func!=='dressSkirt'?',nxArms[position.x>0.?1:0]':'')+')';
      const group=index===7?'(nxCapePanel>.5?0:1)':index===6||index===15?'int(nxTrim)':'0';
      const finish=[6,7,9,10,15].includes(index)?
        'transformed=finishTrim('+index+',position,transformed,nxArms[position.x>0.?1:0],'+group+');\n':'';
      s.vertexShader=(actor.data.look?.fittedCollar!==false?'#define NX_FITTED_COLLAR\n':'')+'#define NX_GROUP '+index+'\n'+s.vertexShader
        .replace('void main() {',layers18+'\nvoid main() {')
        .replace('#include <project_vertex>','transformed='+call+';\n'+finish+'#include <project_vertex>');
    }
  }
  return syncLining
}

// The two cuffs can slide back from the wrists. The hand and forearm
// are separate materials with different edge counts. Join their open
// loops with a narrow strip, carrying each edge's own weights and morphs.
function wristSeams(actor){
  const {Body,Hands}=actor.parts,rows=[],faces=[];
  function boundary(mesh){
    const g=mesh.geometry,p=g.attributes.position,idx=g.index;
    const ids=new Int32Array(p.count).fill(-1),points=new Map(),edges=new Set();
    for(let i=0;i<p.count;i++){
      if(Math.abs(p.getX(i))<.247||p.getY(i)<.932||p.getY(i)>.985)continue;
      const key=p.getX(i)+','+p.getY(i)+','+p.getZ(i);
      if(!points.has(key))points.set(key,i);
      ids[i]=points.get(key)
    }
    for(let i=0;i<idx.count;i+=3)for(let k=0;k<3;k++){
      const a=ids[idx.getX(i+k)],b=ids[idx.getX(i+(k+1)%3)];
      if(a<0||b<0||a===b)continue;
      const key=Math.min(a,b)*p.count+Math.max(a,b);
      if(edges.has(key))edges.delete(key);else edges.add(key)
    }
    const rim=new Set();
    for(const edge of edges){rim.add(Math.floor(edge/p.count));rim.add(edge%p.count)}
    return [...rim].map(i=>({mesh,i,point:v().fromBufferAttribute(p,i)}))
  }
  const rims=[Body,Hands].map(boundary);
  for(const side of [-1,1]){
    const loops=rims.map(r=>r.filter(o=>o.point.x*side>0));
    const center=loops[0].reduce((c,o)=>c.add(o.point),v()).divideScalar(loops[0].length);
    const [arm,palm]=loops.map(loop=>{
      for(const o of loop){
        const q=o.point.clone().sub(center);
        o.angle=Math.atan2(q.z,side*q.x*.877+q.y*.48);
        o.index=rows.push(o)-1
      }
      return loop.sort((a,b)=>a.angle-b.angle)
    });
    const ring=(loop,i)=>loop[(i+loop.length)%loop.length].index;
    let i=0,j=0;
    while(i<arm.length||j<palm.length){
      const a=ring(arm,i-1),b=ring(palm,j-1);
      if((arm[i]?.angle??Infinity)<(palm[j]?.angle??Infinity))faces.push(a,b,arm[i++].index);
      else faces.push(a,b,palm[j++].index)
    }
  }
  const geo=new T.BufferGeometry(),src=Body.geometry;
  geo.setIndex(faces);
  for(const key of ['position','normal','skinIndex','skinWeight','uv','color']){
    const base=src.attributes[key];if(!base)continue;
    const att=new T.Float32BufferAttribute(new Float32Array(rows.length*base.itemSize),base.itemSize);
    for(const [j,{mesh,i}] of rows.entries()){
      const from=mesh.geometry.attributes[key],bodySample=key==='uv'||!from;
      for(let d=0;d<att.itemSize;d++)att.setComponent(j,d,bodySample?base.getComponent(rows[0].i,d):from.getComponent(i,d))
    }
    geo.setAttribute(key,att)
  }
  const controls=[];
  geo.morphTargetsRelative=true;geo.morphAttributes.position=[];
  for(const mesh of [Body,Hands])for(const [k,morph] of mesh.geometry.morphAttributes.position.entries()){
    const delta=new Float32Array(3*rows.length);
    for(const [j,r] of rows.entries())if(r.mesh===mesh)v().fromBufferAttribute(morph,r.i).toArray(delta,j*3);
    if(!delta.some(x=>x!==0))continue;
    controls.push([mesh,k]);geo.morphAttributes.position.push(new T.BufferAttribute(delta,3))
  }
  const mat=Body.material.clone(),compile=Body.material.onBeforeCompile.bind(Body.material);
  mat.side=T.DoubleSide;mat.customProgramCacheKey=()=> 'nx-wrist-17';
  mat.onBeforeCompile=(sh,r)=>{
    compile(sh,r);
    // The strip is almost planar. Use its interpolated skin normals on
    // both faces, even where a bent wrist reverses the winding.
    sh.fragmentShader=sh.fragmentShader.replace('#include <normal_fragment_begin>','#undef DOUBLE_SIDED\n#include <normal_fragment_begin>')
  };
  const seam=new T.SkinnedMesh(geo,mat);
  seam.name='NX_Wrists';seam.frustumCulled=false;seam.bind(Body.skeleton,Body.bindMatrix);
  Body.parent.add(seam);
  return {
    sync(){controls.forEach(([mesh,k],j)=>seam.morphTargetInfluences[j]=mesh.morphTargetInfluences[k])},
    dispose(){seam.removeFromParent();geo.dispose();mat.dispose()}
  }
}

// Fully enclosed body faces have a reversible render index. The actor's
// complete skin, UVs, morphs and source GLB stay available for redressing.
function coverSkin(skin){
  const g=skin.geometry,p=g.attributes.position,full=g.index,exposed=[];
  for(let j=0;j<full.count;j+=3){
    const i=full.getX(j),k=full.getX(j+1),m=full.getX(j+2);
    const y=(p.getY(i)+p.getY(k)+p.getY(m))/3;
    const x=Math.abs(p.getX(i)+p.getX(k)+p.getX(m))/3;
    if(y<.736||(y>.839&&y<1.316&&x<.143))continue;
    exposed.push(i,k,m)
  }
  g.setIndex(exposed);
  return ()=>g.setIndex(full)
}

export function stageContacts(actor,scene){
  const elbow={value:new V()};
  const sleeves=innerSleeves(actor),support=fingertipSupport(actor),cheek=cheekContacts(actor);
  const layer=actor.poseLayer;
  actor.poseLayer=(a,dt)=>{layer?.(a,dt);cheek(a.performanceFrame)};
  const retreat={value:new V()};
  const fabric={value:new T.Vector4()},hips={value:new V()},knee={value:new V()},other={value:new V()};
  const seams=wristSeams(actor);
  const garment=fitSleeves(actor);
  const restoreTrim=fitTrim(actor.parts,actor.legacyPanels);
  const uncover=coverSkin(actor.parts.Body);
  const syncLining=stageLayers(actor,{nxArms:garment.nxArms,nxCapeFit:garment.nxCapeFit,nxReact:fabric,nxElbow:elbow,nxRetreat:retreat,nxPelvis:hips,nxKnee:knee,nxOther:other},sleeves);
  const pads=[];
  for(let i=0;i<4;i++){
    const mat=new T.ShaderMaterial({
      transparent:true,depthWrite:false,uniforms:{amount:{value:0}},
      vertexShader:'varying vec2 loc;void main(){loc=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader:'varying vec2 loc;uniform float amount;void main(){float r=dot(loc,loc);gl_FragColor=vec4(.13,.09,.205,max(0.,exp(-r*4.9)-.008)*amount);}'});
    const pad=new T.Mesh(new T.PlaneGeometry(1,1),mat);pad.visible=false;pad.renderOrder=-2;
    scene.add(pad);pads.push(pad)
  }
  const pad=(i,x,y,w,h,alpha)=>{
    const o=pads[i];o.visible=alpha>.0001;
    o.position.set(x,y,-1.26);o.scale.set(w,h,1);o.material.uniforms.amount.value=alpha
  };
  function frame(f){
    let pressure=0,fade=0,sway=0,fan=0,trail=0;
    for(const [part,a] of (f.mix?.b?[[f.mix.a,1-f.mix.r],[f.mix.b,f.mix.r]]:[[f,1]])){
      const m=takes[part.code];if(!m||actor.pose)continue;
      const {u,strength}=portion(m,part.body);
      const [x,y]=curve(load,u),old=curve(load,u-5);
      const pulse=(c,s)=>Math.exp(-.5*((u-c)/s)**2);
      pressure+=a*strength*smooth((u-116)/3)*(1-smooth((u-149)/2));
      fade+=a;sway+=a*strength*((old[0]-x)*.63+.025*Math.sin((u-1)/4.6)*pulse(22,17)+.011*Math.sin(u/8));
      fan+=a*strength*(.035*pulse(14,6)+.042*pulse(114,12)+.05*pulse(153,7)+.105*pulse(171,5)+.045*pulse(179,7));
      trail+=a*strength*(clamp((old[1]-y)*.4,-.063,.093)+.065*pulse(172,5)+.016*pulse(23,6));
    }
    sleeves.visible=true;
    fabric.value.set(fade,sway,fan,trail);
    if(pressure>0)support(pressure);
    // All clips and blends drive the garment, including ordinary idle.
    garment(1,f.motionDelta);seams.sync();
    const rig=actor.rig,H=rig.Hips.getWorldPosition(hips.value);
    rig.LowerArm_L.getWorldPosition(elbow.value);
    rig.Foot_R.getWorldPosition(retreat.value);
    rig.LowerLeg_L.getWorldPosition(knee.value);rig.LowerLeg_R.getWorldPosition(other.value);
    syncLining.sync();
    if(!fade){pads.forEach(p=>p.visible=false);return}
    const low=smooth((.77-H.y)/.39);
    const shadow=f.view==='full'&&Math.abs(f.viewYaw)<16?fade:0;
    pad(0,H.x,.004,.98+.88*low,.147+.07*low,shadow*(.135+.12*low));
    for(const [i,side] of ['R','L'].entries()){
      const p=rig['Foot_'+side].getWorldPosition(v()),h=Math.max(p.y-.128,0);
      pad(i+1,p.x,-.002,.29+h*.4,.046+h*.14,shadow*.46*Math.exp(-18*h))
    }
    pad(3,rig.Hand_R.getWorldPosition(v()).x+.003,.001,.225,.027,shadow*.32*pressure)
  }
  return {frame,dispose(){seams.dispose();syncLining.restore();restoreTrim();uncover();actor.poseLayer=layer;cheek(null);sleeves.removeFromParent();sleeves.geometry.dispose();sleeves.material.dispose();pads.forEach(o=>{scene.remove(o);o.geometry.dispose();o.material.dispose()})}}
}
