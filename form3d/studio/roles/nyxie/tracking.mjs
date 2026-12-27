import {Vector3 as V,Quaternion as Q,MathUtils} from 'three';
import {clamp} from '../../interaction.mjs';
const rad=MathUtils.DEG2RAD;
const world=bone=>bone.getWorldPosition(new V());
const mix=(a,b,t)=>a+(b-a)*t;
const axis=(o,i)=>new V().setFromMatrixColumn(o.matrixWorld,i).normalize();
const unit=(a,b)=>b.clone().sub(a).normalize();
const project=(v,c)=>{v.project(c);return {x:(v.x+1)*.5,y:(1-v.y)*.5}};
const onScreen=(p,c)=>new V(2*p.x-1,1-2*p.y,0).unproject(c);
const after=(origin,p,c)=>onScreen(p,c).sub(origin).projectOnPlane(axis(c,2));
function rotate(actor,bone,q){
  actor.snapshot(bone);
  const parent=bone.parent.getWorldQuaternion(new Q());
  bone.quaternion.premultiply(parent.clone().invert().multiply(q).multiply(parent)).normalize()
}
function swivel(actor,bone,from,to,weight){
  const q=new Q().setFromUnitVectors(from,to);
  rotate(actor,bone,new Q().slerp(q,weight))
}
// Extract the actual end of the pad in the distal phalanx's local frame.
// A skin vertex attached exclusively to this joint also agrees with DQS.
function finger(actor,side){
  const hand=actor.parts.Hands,inv=hand.skeleton.boneInverses;
  const bone=actor.rig['IndexDistal_'+side],j=bone.userData.nxIndex;
  const rest=name=>new V().setFromMatrixPosition(inv[actor.rig[name+'_'+side].userData.nxIndex].clone().invert());
  const end=rest('IndexDistal'),dir=unit(rest('IndexIntermediate'),end);
  const {position,skinIndex,skinWeight}=hand.geometry.attributes;
  let longest=0,pad;
  for(let i=0;i<position.count;i++){
    for(let k=0;k<4;k++){
      if(skinIndex.getComponent(i,k)!==j||skinWeight.getComponent(i,k)<.999)continue;
      const vertex=new V().fromBufferAttribute(position,i);
      const distance=vertex.clone().sub(end).dot(dir);
      if(distance>longest){longest=distance;pad=vertex.applyMatrix4(inv[j])}
    }
  }
  if(!pad)throw Error('无法校准食指 '+side);
  return ()=>bone.localToWorld(pad.clone())
}
function arm(actor,side){
  const code=side==='L'?'right':'left',clip=actor.clips[code];
  const peak=actor.catalog.find(o=>o.code===code).peak/24;
  const get=name=>actor.rig[name+'_'+side];
  const joints=new Map(clip.tracks.map(track=>[track.name,track]));
  const pose=[];
  for(const [id,bone] of Object.entries(actor.rig)){
    if(!id.endsWith('_'+side)||! /^(Shoulder|UpperArm|LowerArm|Hand_|ForearmTwist|BicepsTwist|(Auto\.)?(Thumb|Index|Middle|Ring|Little))/.test(id))continue;
    const track=joints.get(bone.name+'.quaternion');
    pose.push([bone,track?new Q().fromArray(track.createInterpolant().evaluate(peak)):bone.quaternion.clone()])
  }
  return {upper:get('UpperArm'),fore:get('LowerArm'),tip:finger(actor,side),pose}
}
function turnTo(actor,c,aim,rest){
  const {Head:head,Neck:neck,Chest:chest}=actor.rig,face=actor.face;
  const forward=()=>new V(0,0,1).applyQuaternion(head.getWorldQuaternion(new Q()).multiply(rest));
  const target=(p,depth)=>{
    const origin=world(head).add(new V(0,.075,0)).addScaledVector(forward(),.082);
    const rel=after(origin,p,c);
    return rel.addScaledVector(axis(c,2),depth*actor.scale).normalize()
  };
  // Resolve the projection's depth as a comfortable reading distance.
  // Give the eyes a head start, with slower neck and sternum follow-through.
  const desired=target(aim.head,.63);
  const h=forward(),yaw=Math.atan2(h.x,h.z),pitch=Math.asin(clamp(h.y,-1,1));
  const y=clamp(Math.atan2(desired.x,desired.z),-54*rad,54*rad);
  const x=clamp(Math.asin(desired.y),-25*rad,24*rad);
  const dy=clamp(y-yaw,-47*rad,47*rad)*aim.turn;
  const dx=clamp(x-pitch,-28*rad,28*rad)*aim.turn;
  const up=new V(0,1,0),right=axis(c,0);
  for(const [joint,share,slope] of [[chest,.16,.09],[neck,.32,.32],[head,.49,.49]]){
    rotate(actor,joint,new Q().setFromAxisAngle(up,dy*share).multiply(new Q().setFromAxisAngle(right,-dx*slope)))
  }
  if(!face)return;
  const look=target(aim.eyes,.36).applyQuaternion(head.getWorldQuaternion(new Q()).multiply(rest).invert());
  face.Look_X=mix(face.Look_X,clamp(Math.atan2(look.x,look.z)*1.63,-.79,.79),aim.focus);
  face.Look_Up=mix(face.Look_Up,clamp(Math.asin(look.y)*1.49,-.63,.63),aim.focus);
  face.Focus=mix(face.Focus,.2,aim.focus)
}
function pointTo(actor,c,aim,chain){
  const {upper,fore,tip,pose}=chain,w=aim.reach;
  // Solve from the same authored hand shape on every seek. Blend the
  // resulting *local* rotations back into the two moving speech clips.
  const original=pose.map(([bone])=>bone.quaternion.clone());
  for(const [bone,q] of pose){actor.snapshot(bone);bone.quaternion.copy(q)}
  const s=world(upper),e=world(fore),pad=tip();
  const a=e.distanceTo(s),b=pad.distanceTo(e),length=a+b;
  const normal=axis(c,2),right=axis(c,0),up=axis(c,1);
  const offset=after(s,aim.target,c),sign=aim.hand==='L'?1:-1;
  // Preserve elbow flexion and never stretch a limb. Limit cross-body
  // reaches before the forearm can cover the face or invert the shoulder.
  const lateral=sign*offset.dot(right);
  if(lateral<-.17*length)offset.addScaledVector(right,sign*(-.17*length-lateral));
  offset.clampLength(0,.977*length);
  const radius=offset.length()/length;
  const depth=length*Math.min(Math.sqrt(.989**2-radius**2),.66-.42*radius*radius);
  const goal=s.clone().add(offset).addScaledVector(normal,depth);
  const d=s.distanceTo(goal),dir=unit(s,goal);
  const along=(a*a-b*b+d*d)/(2*d);
  const bend=Math.sqrt(Math.max(0,a*a-along*along));
  const pole=up.negate().addScaledVector(right,.31*sign).projectOnPlane(dir).normalize();
  const elbow=s.clone().addScaledVector(dir,along).addScaledVector(pole,bend);
  swivel(actor,upper,unit(s,e),unit(s,elbow),1);
  const pivot=world(fore);
  swivel(actor,fore,unit(pivot,tip()),unit(pivot,goal),1);
  if(w<1)pose.forEach(([bone],i)=>bone.quaternion.slerp(original[i],1-w))
}
// The padded cape and upper-arm skin have different twist weights. Retract
// the covered shoulder cap towards the joint only on an active reach.
function shoulderFit(actor){
  const weight={value:0},mat=actor.parts.Body.material;
  const previous=mat.onBeforeCompile;
  mat.onBeforeCompile=(shader,r)=>{
    previous.call(mat,shader,r);
    shader.uniforms.nxReach=weight;
    shader.vertexShader='uniform float nxReach;\n'+shader.vertexShader.replace('#include <begin_vertex>',`
      #include <begin_vertex>
      vec3 shoulder=vec3(sign(nxReach)*.094,1.304,.037);
      float cover=1.-smoothstep(.031,.069,length(position-shoulder));
      transformed=mix(transformed,shoulder,.49*abs(nxReach)*cover);
    `)
  };
  mat.customProgramCacheKey=()=> 'nyxie-body-target';
  mat.needsUpdate=true;
  return weight
}
export function tracker(actor,camera){
  const fit=shoulderFit(actor);
  const rest=actor.rig.Head.getWorldQuaternion(new Q()).invert();
  const arms={L:arm(actor,'L'),R:arm(actor,'R')};
  return {
    apply(frame){
      const aim=frame?.aim;
      fit.value=aim&&!actor.pose?(aim.hand==='L'?1:-1)*aim.reach:0;
      if(!aim||actor.pose)return;
      turnTo(actor,camera,aim,rest);
      if(aim.reach>0)pointTo(actor,camera,aim,arms[aim.hand])
    },
    measure(frame,width,height){
      const o=frame.aim;
      if(!o||actor.pose||o.reach<=0)return;
      const p=project(arms[o.hand].tip(),camera);
      const gap=Math.hypot((p.x-o.target.x)*width,(p.y-o.target.y)*height);
      o.tip=p;o.distance=gap;
      o.limited=gap>Math.max(2,height*.005)&&o.reach>.9999;
    }
  }
}

