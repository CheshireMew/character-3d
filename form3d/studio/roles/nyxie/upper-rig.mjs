import {Vector3 as V,Quaternion as Q,Matrix4,Euler} from 'three';
import {stride,contact} from '../../upper-motion.mjs';

const fingers=['Thumb','Index','Middle','Ring','Little'];
const joints=['Proximal','Intermediate','Distal'];
const Z=new V(0,0,1);
const world=b=>b.getWorldQuaternion(new Q());
function frame(forward,across){
 const y=forward.clone().normalize(),z=new V().crossVectors(across,y);
 if(z.lengthSq()<1e-6)return;
 z.normalize();
 return new Q().setFromRotationMatrix(new Matrix4().makeBasis(new V().crossVectors(y,z),y,z));
}
function unit(row,k){return new V().fromArray(row,k).normalize()}
function bounded(a,b,limit){
 const delta=a.angleTo(b);
 return delta<=limit?b:a.clone().slerp(b,limit/delta);
}
const pos=b=>b.getWorldPosition(new V());

// The authored end markers sit on the nail. Fit the contact pad just
// inside the skin, once, using the vertices bound to the distal joint.
function fingerPads(actor){
 const pads=new Map();
 for(const side of ['L','R'])for(const f of fingers){
   const bone=actor.rig[f+'Distal_'+side];
   pads.set(bone,{bone,cloud:[],radius:f==='Thumb' ? .0068 : .0049});
 }
 const mesh=actor.parts.Hands;
 const {skinIndex,skinWeight,position}=mesh.geometry.attributes;
 for(let i=0;i<position.count;i++){
   const id=skinIndex.getX(i),pad=pads.get(mesh.skeleton.bones[id]);
   if(!pad||skinWeight.getX(i)<.9)continue;
   pad.cloud.push(new V().fromBufferAttribute(position,i).applyMatrix4(mesh.bindMatrix)
     .applyMatrix4(mesh.skeleton.boneInverses[id]));
 }
 for(const pad of pads.values()){
   const {cloud,radius}=pad;
   if(!cloud.length)return;
   const end=cloud.reduce((s,p)=>Math.min(s,p.z),0);
   const cap=cloud.filter(p=>p.z<end+.002);
   if(!cap.length)return;
   pad.o=cap.reduce((s,p)=>s.add(p),new V()).divideScalar(cap.length);
   pad.o.z=end+radius;
   pad.cloud=cloud.filter(p=>p.z<end+radius*1.45);
 }
 return pads;
}

// Find the part of a rounded tip facing the other hand after wrist
// alignment. Averaging a small cap avoids jumping between mesh vertices.
function surface(pad,normal){
 let end=-Infinity;
 for(const p of pad.cloud)end=Math.max(end,p.dot(normal));
 const at=new V();
 let total=0;
 for(const p of pad.cloud){
   const w=Math.max(0,1+(p.dot(normal)-end)/.0012);
   at.addScaledVector(p,w);
   total+=w;
 }
 return at.divideScalar(total);
}
// When two hands meet, corresponding fingers can touch at the pads.
// Keep wrist, palm, body and face clearance unchanged.
function padContacts(actor,pads){
 const c=actor.contacts;
 if(!c||!pads)return;
 const full=c.pairs,base=c.balls,balls=base.slice(),pairs=[];
 // Collapse just the overlapping nail markers for the matching pair to
 // one sphere inside each fingertip. Keep the shaft and other pairs intact.
 const indices=new Map();
 function marker(i){
   const ball=base[i],pad=pads.get(ball.bone);
   if(!pad||ball.o.z>pad.o.z*.6)return i;
   if(!indices.has(pad)){
     indices.set(pad,balls.length);
     balls.push({...ball,o:pad.o,r:pad.radius,p:new V()});
   }
   return indices.get(pad);
 }
 const seen=new Set();
 for(let k=0;k<full.length;k+=3){
   const i=full[k],j=full[k+1],a=base[i],b=base[j];
   const digit=a.bone.name.match(/^(Thumb|Index|Middle|Ring|Little)/)?.[1];
   if(a.side!==b.side&&digit&&b.bone.name.startsWith(digit)){
     const x=marker(i),y=marker(j);
     if(x!==i||y!==j){
       const key=x+':'+y;
       if(!seen.has(key))pairs.push(x,y,Math.round((balls[x].r+balls[y].r-.002)*1e5));
       seen.add(key);
       continue;
     }
   }
   pairs.push(i,j,full[k+2]);
 }
 const fit=Uint32Array.from(pairs);
 return on=>{
   if(c.pairs!==full&&c.pairs!==fit)return;
   c.pairs=on?fit:full;
   c.balls=on?balls:base;
 };
}
// Build once from the actual skin. The two arms have different local axes,
// and the fingers contain intermediate Auto_* joints in this skeleton.
export function upperRig(actor){
 const {rig}=actor;
 if(!rig?.IndexProximal_L||!rig?.LittleDistal_R||!rig?.Chest)return null;
 const bind=actor.parts.Hands.skeleton.boneInverses.map(m=>m.clone().invert());
 const matrix=b=>bind[b.userData.nxIndex];
 const origin=b=>new V().setFromMatrixPosition(matrix(b));
 const rotation=b=>new Q().setFromRotationMatrix(new Matrix4().extractRotation(matrix(b)));
 const direction=(a,b)=>origin(b).sub(origin(a)).normalize();
 const axis=(a,b)=>direction(a,b).applyQuaternion(rotation(a).invert());
 function change(b,q,w=1){
   if(w<.001)return;
   actor.snapshot(b);
   const local=world(b.parent).invert().multiply(q);
   b.quaternion.slerp(local,Math.min(1,w)).normalize();
 }
 function aim(b,local,dir,weight,limit=Math.PI){
   if(dir.lengthSq()<.5)return;
   const q=world(b),now=local.clone().applyQuaternion(q);
   const step=new Q().setFromUnitVectors(now,dir);
   change(b,bounded(new Q(),step,limit).multiply(q),weight);
 }
 // Translate a contact adjustment into rotations of the actual two links.
 // Keep the current elbow plane and the requested orientation of the hand.
 function reach({upper,lower,palm,u,v},target,orientation,weight){
   const root=pos(upper),elbow=pos(lower),wrist=pos(palm);
   const a=root.distanceTo(elbow),b=elbow.distanceTo(wrist);
   const axis=target.clone().sub(root);
   const l=Math.max(Math.abs(a-b)+.002,Math.min(a+b-.001,axis.length()));
   axis.normalize();
   const out=new V(upper===rig.UpperArm_L?1:-1,-.82,0).projectOnPlane(axis);
   const pole=elbow.sub(root).projectOnPlane(axis);
   pole.lerp(out.setLength(pole.length()),.35*weight);
   if(pole.lengthSq()<1e-7)return;
   const t=(a*a-b*b+l*l)/(2*l);
   const upperDir=pole.setLength(Math.sqrt(Math.max(0,a*a-t*t))).addScaledVector(axis,t);
   const foreDir=axis.multiplyScalar(l).sub(upperDir);
   aim(upper,u,upperDir.normalize(),1);
   aim(lower,v,foreDir.normalize(),1);
   change(palm,orientation);
 }
 const pads=fingerPads(actor),guard=padContacts(actor,pads);
 function meet(hands,weight){
   const tips=hands.map(h=>h.pads.map(p=>p.bone.localToWorld(p.o.clone())));
   const span=tips.map(([t,i])=>i.clone().sub(t));
   if(span.some(d=>d.lengthSq()<.0004))return;
   const line=span[0].clone().add(span[1]).normalize();
   const wrists=hands.map(h=>pos(h.palm));
   const side=wrists[0].clone().sub(wrists[1]).projectOnPlane(line);
   if(side.lengthSq()<.001||span.some(d=>d.dot(line)<.01))return;
   side.normalize();
   guard?.(weight>.35);
   const contacts=hands.map((h,n)=>{
     const spin=bounded(new Q(),new Q().setFromUnitVectors(span[n].normalize(),line),.65);
     const local=h.pads.map(pad=>{
       const normal=side.clone().multiplyScalar(n?1:-1)
         .applyQuaternion(spin.clone().invert()).applyQuaternion(world(pad.bone).invert());
       return surface(pad,normal);
     });
     const points=h.pads.map((p,j)=>p.bone.localToWorld(local[j].clone()));
     const center=points[0].clone().lerp(points[1],.5);
     const opening=points[1].sub(points[0]);
     const align=bounded(new Q(),new Q().setFromUnitVectors(opening.clone().normalize(),line),.72);
     return {local,center,opening:opening.length(),align};
   });
   const middle=contacts[0].center.clone().lerp(contacts[1].center,.5);
   middle.z=Math.max(middle.z,pos(rig.Chest).z+.27);
   const half=(contacts[0].opening+contacts[1].opening)*.25;
   for(const [n,h] of hands.entries()){
     const {local,center,align}=contacts[n];
     const spin=new Q().slerp(align,weight);
     const goal=wrists[n].sub(center).applyQuaternion(spin).add(center.lerp(middle,weight));
     reach(h,goal,spin.multiply(world(h.palm)),weight);
     // A small difference in the two openings is handled at the knuckles.
     for(const [j,pad] of h.pads.entries()){
       const base=h.bones[3*j].bone,root=pos(base);
       const cur=pad.bone.localToWorld(local[j]).sub(root).normalize();
       const end=middle.clone().addScaledVector(line,j?half:-half).sub(root).normalize();
       const q=bounded(new Q(),new Q().setFromUnitVectors(cur,end),.22);
       change(base,q.multiply(world(base)),weight);
     }
   }
 }
 const arms=['L','R'].map((side,index)=>{
   const get=name=>rig[name+'_'+side];
   const shoulder=get('Shoulder'),upper=get('UpperArm'),lower=get('LowerArm'),palm=get('Hand');
   const u=axis(upper,lower),v=axis(lower,palm);
   const palmDir=direction(palm,get('MiddleProximal'));
   const palmLat=direction(get('LittleProximal'),get('IndexProximal'));
   const basis=frame(palmDir,palmLat).invert().multiply(rotation(palm));
   const bones=fingers.flatMap(f=>joints.map((j,i)=>{
     const bone=get(f+j),next=i<2?get(f+joints[i+1]):null;
     return {bone,local:next?axis(bone,next):new V(0,0,-1)};
   }));
   const hand={upper,lower,palm,u,v,bones,pads:pads&&[pads.get(get('ThumbDistal')),pads.get(get('IndexDistal'))]};
   return row=>{
     const k=3+index*stride,w=row[k],h=row[k+7];
     if(w<.002&&h<.002)return;
     const a=unit(row,k+1),b=unit(row,k+4);
     const raise=Math.max(0,Math.min(1,(a.y+.54)*.75));
     change(shoulder,new Q().setFromAxisAngle(Z,(index?-1:1)*raise*.38).multiply(world(shoulder)),w);
     aim(upper,u,a,w);
     aim(lower,v,b,w);
     if(h<.002)return;
     const y=unit(row,k+8),x=unit(row,k+11);
     const original=frame(y,x);
     if(!original)return;
     const shaft=v.clone().applyQuaternion(world(lower));
     // Constrain flexion separately from roll. Shortest-arc clipping of the
     // whole rotation couples the two and can point a drooping palm sideways.
     if(shaft.dot(y)<0){
       const tangent=y.clone().projectOnPlane(shaft);
       if(tangent.lengthSq()<.0025)tangent.crossVectors(shaft,x);
       const correction=new Q().setFromUnitVectors(y,tangent.normalize());
       x.applyQuaternion(correction);
       y.copy(tangent);
     }
     const goal=frame(y,x).multiply(basis);
     // Distribute palm roll about the forearm without moving the wrist.
     const before=world(palm),delta=goal.clone().multiply(before.clone().invert());
     const along=shaft.x*delta.x+shaft.y*delta.y+shaft.z*delta.z;
     if(Math.abs(along)+Math.abs(delta.w)>.15){
       const twist=new Q(shaft.x*along,shaft.y*along,shaft.z*along,delta.w).normalize();
       const q=bounded(new Q(),twist,1.68);
       change(lower,q.multiply(world(lower)),h);
     }
     change(palm,goal,h);
     // If the wrist hits its anatomical limit the fingers must remain
     // relative to the palm, rather than reaching past it in world space.
     const residual=world(palm).multiply(original.multiply(basis).invert());
     for(const [i,{bone,local}] of bones.entries()){
       const dir=unit(row,k+14+i*3).applyQuaternion(residual);
       aim(bone,local,dir,h,i%3===0?1.72:1.95);
     }
     return hand;
   };
 });
 const base=actor.poseLayer;
 actor.poseLayer=(a,dt)=>{
   base?.(a,dt);
   const row=a.performanceFrame?.upper;
   guard?.(false);
   if(!row)return;
   const [roll,yaw,lean]=row;
   if(Math.abs(roll)+Math.abs(yaw)+Math.abs(lean)>.001){
     const head=world(rig.Head);
     for(const [b,f] of [[rig.Spine,.34],[rig.Chest,.66]]){
       const q=new Q().setFromEuler(new Euler(lean*f,yaw*f,roll*f,'YXZ'));
       change(b,q.multiply(world(b)));
     }
     // Facial angles are already expressed relative to the camera.
     change(rig.Head,head,.86);
   }
   const hands=arms.map(arm=>arm(row));
   const weight=Math.min(row[contact]||0,row[3],row[10],row[3+stride],row[10+stride]);
   if(weight>.001&&pads&&hands.every(Boolean)){
     meet(hands,weight);
   }
 };
 return true;
}
