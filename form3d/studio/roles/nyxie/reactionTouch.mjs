import * as T from 'three';
import {takes,portion,smooth} from './reactions14.mjs';
import { v, Q, clamp } from './reactionMath.mjs';

// The tips and nails are rigid at the contact patch. Read the actual pads
// in distal-joint space once. Plant the index and middle first, allowing a
// little clavicle glide as her weight settles. Never accumulate corrections.
export function fingertipSupport(actor){
  const {Hand_R:hand,Shoulder_R:shoulder,UpperArm_R:arm}=actor.rig;
  const changed=actor.skin.palette.subtree(shoulder,hand);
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
    actor.snapshot(hand);actor.snapshot(shoulder);actor.snapshot(arm);
    const armStart=arm.quaternion.clone();
    const prev=hand.quaternion.clone(),start=shoulder.position.clone();
    const roll=clamp(Math.atan2(b.y-a.y,Math.max(.012,a.x-b.x)),-.11,.11)*amount;
    const axis=normal.clone().applyQuaternion(hand.parent.getWorldQuaternion(new Q()).invert());
    hand.quaternion.premultiply(new Q().setFromAxisAngle(axis,roll));
    hand.updateMatrixWorld(true);
    const i=pad('Index'),m=pad('Middle');
    const min=Math.min(i.y,m.y,pad('Ring').y,pad('Little').y,pad('Thumb').y);
    // Keep the centre of the two pads planted while the chest turns. Pivot
    // the whole arm instead of stretching the forearm or translating the hand.
    const origin=arm.getWorldPosition(v()),ray=hand.getWorldPosition(v()).sub(origin);
    const wrist=hand.getWorldQuaternion(new Q()),parent=arm.parent.getWorldQuaternion(new Q());
    const offset=v(-.16-(i.x+m.x)*.5,0,.30-(i.z+m.z)*.5).clampLength(0,.06).multiplyScalar(amount);
    const local=shoulder.parent.getWorldQuaternion(new Q()).invert();
    const contacts=actor.contacts;
    for(const fraction of [1,.5,0]){
      const target=ray.clone().addScaledVector(offset,fraction);
      target.y=-Math.sqrt(Math.max(0,ray.lengthSq()-target.x**2-target.z**2));
      const turn=new Q().setFromUnitVectors(ray.clone().normalize(),target.clone().normalize());
      arm.quaternion.copy(parent).invert().multiply(turn).multiply(parent).multiply(armStart).normalize();
      const dy=clamp((.00055-min)*(min<0?1:amount)+ray.y-target.y,-.012,.012);
      shoulder.position.copy(start).add(v(0,dy,0).applyQuaternion(local));
      shoulder.updateMatrixWorld(true);
      hand.quaternion.copy(hand.parent.getWorldQuaternion(new Q()).invert()).multiply(wrist).normalize();
      hand.updateMatrixWorld(true);
      contacts.positions();
      if(!actor.collision||contacts.deepest().depth<=.00017)break;
      if(!fraction){
        arm.quaternion.copy(armStart);hand.quaternion.copy(prev);shoulder.position.copy(start);
        shoulder.updateMatrixWorld(true);contacts.positions()
      }
    }
    if(actor.collision)contacts.last.afterMM=contacts.deepest().depth*1000/actor.scale;
    actor.skin.sync(changed)
  }
}
// Close-up gesture: add a fine collision surface on the left cheek.
// The head, neck and ear volumes remain active. Replace only the excess
// padding between the front of the cheek and the approaching digits.
export function cheekContacts(actor){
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
  const startLock=dense.length;
  // Give the thumb a continuous contact surface under the fringe. Use the
  // front envelope of the actual lock, in bind space, for this cheek reach.
  if(actor.data.look?.hairControls?.length){
    const hair=actor.parts.Hair.geometry.attributes.position;
    const front=new Map(),thumb=cheekDigits.filter(i=>balls[i].bone.name.includes('Thumb'));
    for(let j=0;j<hair.count;j++){
      probe.fromBufferAttribute(hair,j);
      if(probe.x<.062||probe.x>.111||probe.y<1.437||probe.y>1.492||probe.z<.080)continue;
      const slot=Math.round(probe.x/.009)+64*Math.round(probe.y/.009);
      if(!front.has(slot)||front.get(slot).z<probe.z)front.set(slot,probe.clone());
    }
    for(const point of front.values()){
      const i=balls.length;
      point.z-=.017;
      balls.push({...base[0],o:point.applyMatrix4(basis),p:v(),r:.020});
      for(const j of thumb)dense.push(i,j,Math.round(1e5*(.020+balls[j].r)));
    }
  }
  const endLock=dense.length;
  for(const point of grid.values()){
    const d=point.clone().sub(v(.019,.065,.006)).normalize();
    const center=point.addScaledVector(d,-.009).add(origin).applyMatrix4(basis);
    const i=balls.length;
    balls.push({...base[0],o:center,p:v(),r:.010});
    for(const j of cheekDigits)dense.push(i,j,Math.round(1e5*(.010+balls[j].r)))
  }
  const pairs=Uint32Array.from(dense);
  c.limits.set(pairs,dense);
  return f=>{
    const on=!actor.pose&&[f?.mix?.a??f,f?.mix?.b].some(p=>{
      const clip=takes[p?.code];if(!clip)return false;
      const {u}=portion(clip,p.body);
      return u>86&&u<157
    });
    // As the hand rolls from the cheek to the temple, fade in the extra
    // thumb clearance. The earlier cheek contact keeps its own target.
    if(on&&endLock>startLock){
      const reach=p=>{
        const clip=takes[p?.code];if(!clip)return 0;
        const {u,strength}=portion(clip,p.body);
        return strength*smooth((u-138)/7)*smooth((157-u)/4);
      };
      const d=reach(f.mix?.a??f),w=f.mix?.b?T.MathUtils.lerp(d,reach(f.mix.b),f.mix.r??0):d;
      for(let i=startLock+2;i<endLock;i+=3)pairs[i]=Math.round(w*dense[i]);
    }
    c.balls=on?balls:base;c.pairs=on?pairs:full
  }
}
