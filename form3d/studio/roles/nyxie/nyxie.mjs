import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
const V=T.Vector3, Q=T.Quaternion, M=T.Matrix4, clamp=T.MathUtils.clamp;
const arm=new Set(['upper','fore','palm','finger','sleeve']), hand=new Set(['palm','finger']), leg=new Set(['thigh','shin','boot']);
const dist=new V(),n=new V(),lever=new V(),dq=new Q(),ip=new Q(),tmp=new V();
function rule([instructions,low,high],controls){
  const stack=[];
  for(const op of instructions){
    if(typeof op==='number'){stack.push(op); continue}
    if(!['+','-','*','/','min','max'].includes(op)){stack.push(controls[op]??0);continue}
    const b=stack.pop(),a=stack.pop();
    stack.push(op==='+'?a+b:op==='-'?a-b:op==='*'?a*b:op==='/'?a/b:op==='min'?Math.min(a,b):Math.max(a,b))
  }
  return clamp(stack[0],low,high)
}

// The authored collision catalogue specifies active pairs, fitted offsets,
// skin clearance, and the joints that can separate a pair. All lengths in m.
class Contacts {
 constructor(p){
   this.p=p;
   const {balls,pairs,pivots}=p.data;
   this.pivots=pivots.map(i=>p.bones[i]);
   this.balls=balls.map(([bone,x,y,z,r,group,side,path])=>({bone:p.bones[bone],o:new V(x,y,z),p:new V(),r,group,side,path}));
   this.pairs=new Uint32Array(pairs);
   this.rotation=this.pivots.map(()=>new V());
 }
 positions(){
   for(const o of this.balls)o.p.copy(o.o).applyMatrix4(o.bone.matrixWorld)
 }
 deepest(){
   const balls=this.balls, pairs=this.pairs;
   let peak=0,index=-1;
   for(let k=0;k<pairs.length;k+=3){
     const a=balls[pairs[k]].p,b=balls[pairs[k+1]].p,d=pairs[k+2]*.00001*this.p.scale;
     const x=a.x-b.x;
     if(Math.abs(x)>=d-peak)continue;
     const y=a.y-b.y,z=a.z-b.z;
     const len=x*x+y*y+z*z;
     if(len>=(d-peak)**2)continue;
     peak=d-Math.sqrt(len);index=k
   }
   return {depth:peak,index}
 }
 solve(iterations=14){
   this.positions();
   const start=this.deepest();
   let hit=start,done=0,best=hit.depth,record=[];
   for(const r of this.rotation)r.set(0,0,0);
   const scale=this.p.scale;
   for(;done<iterations && hit.depth>.00017;done++){
     const i=this.balls[this.pairs[hit.index]], j=this.balls[this.pairs[hit.index+1]];
     n.subVectors(i.p,j.p).normalize();
     if(n.lengthSq()<.01)n.set(1,0,0);
     const gradients=[];let denom=0;
     for(const [a,b,sign] of [[i,j,1],[j,i,-1]]){
       const g=a.group,op=b.group;
       if(arm.has(g)&&['head','ear','neck','chest','hip','shoulder','waist'].includes(op)&&hit.depth>.009){
         const center=['head','ear'].includes(op)?this.balls[0]:this.balls[op==='hip'?18:op==='waist'?15:10];
         tmp.subVectors(a.p,center.p);
         if(center!==this.balls[0])tmp.y*=.12;
         n.lerp(tmp.normalize().multiplyScalar(sign),Math.min(.82,(hit.depth-.009)/.026)).normalize();
       }
     }
     for(const [a,b,sign] of [[i,j,1],[j,i,-1]]){
       for(const k of a.path){
         if(b.path.includes(k))continue;
         const o=this.pivots[k],name=o.name,part=name.split('_')[0];
         let weight=1;
         if(arm.has(a.group)){
           if(part==='Spine'||part==='Chest')continue;
           weight=({Shoulder:.025,UpperArm:1,LowerArm:1.5,Hand:1.1})[part]??(hand.has(b.group)&&a.side===b.side?(name.includes('Proximal')?1:.65):.12)
         }else if(arm.has(b.group))continue;
         else if(leg.has(a.group)){
           if(!leg.has(b.group))continue;
           weight=part==='LowerLeg'?.55:1
         }else weight=['Spine','Chest'].includes(part)?.8:1;
         const g=lever.setFromMatrixPosition(o.matrixWorld).sub(a.p).cross(n).multiplyScalar(-sign).clone();
         denom+=g.lengthSq()*weight;gradients.push([o,k,g.multiplyScalar(weight)])
       }
     }
     if(denom<2e-7)break;
     for(const [o,k,g] of gradients){
       const r=this.rotation[k],limit=o.name.startsWith('Shoulder')?.36:/^(Upper|Lower)/.test(o.name)?.88:.53;
       g.multiplyScalar((hit.depth+.00026)*1.015/(denom+1.5e-7)).clampLength(0,.12);
       g.add(r).clampLength(0,limit).sub(r);r.add(g);
       const angle=g.length();if(angle<1e-7)continue;
       this.p.snapshot(o);
       o.parent.getWorldQuaternion(ip).invert();
       dq.setFromAxisAngle(g.normalize().applyQuaternion(ip),angle);
       o.quaternion.premultiply(dq).normalize();
       o.updateMatrixWorld(true)
     }
     this.positions();hit=this.deepest();
     if(hit.depth<=best){best=hit.depth;record=this.pivots.map(v=>v.quaternion.clone())}
   }
   if(hit.depth>best+1e-9){
     for(let k=0;k<this.pivots.length;k++){
       const o=this.pivots[k],q=record[k]??this.p.restore.get(o)?.q;
       if(q)o.quaternion.copy(q)
     }
     this.p.scene.updateMatrixWorld(true);this.positions()
   }
   this.last={beforeMM:start.depth*1000/scale,afterMM:best*1000/scale,iterations:done};
   return this.last
 }
}

class Cloth {
 constructor(player){
   this.p=player;
   this.settings=player.data.wardrobe?.motion??{};
   const count=player.data.bones.length, grid=player.data.dynamics;
   this.cells=grid.map(([freq,ratio,gain,max,kind],i)=>({freq,ratio,gain,max:max*.001,kind,
     name:player.data.sims[i],v:new V(),x:new V(),prev:new V(),speed:new V(),links:[],nodes:[],samples:[],sum:new V(),mass:0}));
   for(const c of this.cells){
     const panel=c.name.split('.')[1].replace(/[LR]$/,'');
     c.gain*=this.settings.gains?.[panel]??1;
   }
   player.data.helpers.forEach(([body,cell],i)=>{
     const joint=player.bones[count+i],parent=player.bones[body];
     this.cells[cell].nodes.push({joint,parent,center:new V(),mass:0})
   });
   const addr=Array(player.bones.length);
   this.cells.forEach(cell=>cell.nodes.forEach(obj=>{addr[obj.joint.userData.nxIndex]={cell,obj}}));
   for(const mesh of player.meshes){
     const {position,skinIndex,skinWeight}=mesh.geometry.attributes;
     for(let v=0;v<position.count;v++){
       for(let k=0;k<4;k++){
         const j=skinIndex.getComponent(v,k),u=addr[j];
         if(!u)continue;
         const w=skinWeight.getComponent(v,k);
         if(w<.001)continue;
         u.obj.center.addScaledVector(tmp.fromBufferAttribute(position,v),w);
         u.obj.mass+=w
       }
     }
   }
   const inv=player.meshes[0].skeleton.boneInverses;
   for(const cell of this.cells){
     for(const a of cell.nodes)if(a.mass>0){
       a.center.multiplyScalar(1/a.mass).applyMatrix4(inv[a.joint.userData.nxIndex]);
       cell.mass+=a.mass
     }
   }
   for(const [a,b,w] of player.data.links){
     this.cells[a].links.push([this.cells[b],w]);this.cells[b].links.push([this.cells[a],w])
   }
   this.reset()
 }
 reset(){
   this.cold=true;
   for(const c of this.cells){c.v.set(0,0,0);c.x.set(0,0,0);c.speed.set(0,0,0)}
 }
 step(seconds){
   const cfg=this.settings,dt=clamp(seconds,1/240,cfg.maxGap??.05);
   const contacts=this.p.collision?this.p.contacts.balls:[],scale=this.p.scale;
   const skin=(cfg.minClearanceMM??3)*.001,stepSize=cfg.maxStep??1/150;
   for(const c of this.cells){
     if(!c.mass)continue;
     c.sum.set(0,0,0);
     for(const a of c.nodes)if(a.mass)c.sum.addScaledVector(tmp.copy(a.center).applyMatrix4(a.joint.matrixWorld),a.mass/c.mass);
     if(this.cold)c.prev.copy(c.sum);
     const speed=tmp.subVectors(c.sum,c.prev).multiplyScalar(1/dt);
     c.v.addScaledVector(dist.subVectors(speed,c.speed).clampLength(0,28*dt*scale),-c.gain);
     c.speed.copy(speed);c.prev.copy(c.sum);
     const n=Math.ceil(dt/stepSize),h=dt/n;
     for(let s=0;s<n;s++){
       c.v.addScaledVector(c.x,-h*c.freq*c.freq).multiplyScalar(1/(1+h*2*c.ratio*c.freq));
       c.x.addScaledVector(c.v,h)
     }
   }
   for(let step=0;step<2;step++)for(const c of this.cells){
     if(!c.mass)continue;
     for(const [other,w] of c.links)c.x.lerp(other.x,1-Math.pow(1-w*.045,dt*24));
     for(const b of contacts){
       if(c.kind<3&&!(leg.has(b.group)||hand.has(b.group)))continue;
       if(c.kind>=3&&arm.has(b.group)&&c.name.split('.')[1].endsWith(b.side))continue;
       if(b.group==='sleeve'||b.group==='finger')continue;
       const delta=dist.subVectors(c.sum,b.p),r=(b.r+skin)*scale;
       const clearance=Math.min(r,delta.length());
       tmp.addVectors(delta,c.x);
       const len=tmp.length();
       if(len<clearance&&len>.0001){
         c.x.addScaledVector(tmp,clearance/len-1);
         // Remove the inward normal velocity only. Tangential drape remains free.
         const approach=Math.min(0,c.v.dot(tmp));
         c.v.addScaledVector(tmp,-(cfg.contactDamping??0)*approach/(len*len))
       }
     }
     const floor=skin*scale+this.p.scene.matrixWorld.elements[13]-c.sum.y;
     if(c.x.y<floor){c.x.y=floor;c.v.y=Math.max(0,c.v.y)}
     c.x.clampLength(0,c.max*scale);
     const outward=c.v.dot(c.x);
     if(outward>0&&c.x.lengthSq()>=.999*(c.max*scale)**2)c.v.addScaledVector(c.x,-outward/Math.max(1e-12,c.x.lengthSq()))
   }
   this.cold=false;
   this.apply()
 }
 apply(){
   const scale=this.p.scale;
   for(const c of this.cells){
     if(!c.mass)continue;
     for(const a of c.nodes){
       this.p.snapshot(a.joint);
       a.parent.getWorldQuaternion(ip).invert();
       a.joint.position.add(tmp.copy(c.x).applyQuaternion(ip).multiplyScalar(1/scale))
     }
   }
 }
}

// The Blender armature preserves volume. Skin with dual quaternions in
// this WebGL2 adapter while retaining ordinary four-weight glTF skinning.
const dqs=`
uniform highp sampler2D nxBones;
vec4 nxRead(float i, int row) {
 int t=int(i)*2+row;
 return texelFetch(nxBones,ivec2(t%128,t/128),0);
}
vec3 nxRotate(vec4 q,vec3 v) {return v+2.0*cross(q.xyz,cross(q.xyz,v)+q.w*v);}
`;
const mixdq=`
vec4 q0=nxRead(skinIndex.x,0), q1=nxRead(skinIndex.y,0), q2=nxRead(skinIndex.z,0), q3=nxRead(skinIndex.w,0);
vec4 k=skinWeight*vec4(1.0,dot(q0,q1)<0.0?-1.0:1.0,dot(q0,q2)<0.0?-1.0:1.0,dot(q0,q3)<0.0?-1.0:1.0);
vec4 nxq=q0*k.x+q1*k.y+q2*k.z+q3*k.w;
float ni=inversesqrt(max(dot(nxq,nxq),1e-10));
nxq*=ni;
vec4 nxd=(nxRead(skinIndex.x,1)*k.x+nxRead(skinIndex.y,1)*k.y+nxRead(skinIndex.z,1)*k.z+nxRead(skinIndex.w,1)*k.w)*ni;`;
class Skin{
 constructor(player){
   this.p=player;
   const h=Math.ceil(player.bones.length/64);
   this.texture=new T.DataTexture(new Float32Array(h*128*4),128,h,T.RGBAFormat,T.FloatType);
   this.texture.needsUpdate=true;
   for(const m of player.meshes){
     m.material.onBeforeCompile=s=>{
       s.uniforms.nxBones={value:this.texture};
       s.vertexShader=s.vertexShader.replace('#include <skinning_pars_vertex>','#include <skinning_pars_vertex>\n'+dqs)
         .replace('#include <skinbase_vertex>',mixdq)
         .replace('#include <skinnormal_vertex>',`objectNormal=nxRotate(nxq,objectNormal);
#ifdef USE_TANGENT
objectTangent=nxRotate(nxq,objectTangent);
#endif`)
         .replace('#include <skinning_vertex>',`transformed=nxRotate(nxq,transformed)+2.0*(nxq.w*nxd.xyz-nxd.w*nxq.xyz+cross(nxq.xyz,nxd.xyz));`);
     };
     m.material.needsUpdate=true;
   }
 }
 sync(){
   const {bones,meshes,scene}=this.p;
   const space=new M().copy(scene.matrixWorld).invert(),inv=meshes[0].skeleton.boneInverses;
   const transform=new M(),q=new Q(),dual=new Q(),buffer=this.texture.image.data;
   for(let i=0;i<bones.length;i++){
     transform.multiplyMatrices(space,bones[i].matrixWorld).multiply(inv[i]);
     q.setFromRotationMatrix(transform).normalize();
     const e=transform.elements;
     dual.set(e[12]*.5,e[13]*.5,e[14]*.5,0).multiply(q);
     q.toArray(buffer,i*8);dual.toArray(buffer,i*8+4)
   }
   this.texture.needsUpdate=true
 }
}
export class Nyxie {
 static async load(url='/actor.glb',progress){
    const gltf=await new GLTFLoader().loadAsync(url.href??url,progress);
    return new Nyxie(gltf)
 }
 constructor(gltf){
   this.scene=gltf.scene;this.data=this.scene.userData.nyxie;
   if(!this.data)throw Error('缺少夜希骨架和碰撞数据');
   this.meshes=[];this.parts={};this.driven=[];
   this.scene.traverse(m=>{
      if(!m.isSkinnedMesh)return;
      const part=m.userData.nyxiePart;
      this.meshes.push(m);this.parts[part]=m;
      m.frustumCulled=false;
      if(m.userData.nyxieDrivers)this.driven.push(m);
      if(m.material.transparent){m.material.depthWrite=false;m.renderOrder=({Lining:2,Ruffles:3,Lace:4,Chiffon:5})[part]??1}
      if(m.material.map)m.material.map.anisotropy=4;
   });
   this.bones=this.meshes[0].skeleton.bones;
   this.bones.forEach((b,i)=>b.userData.nxIndex=i);
   this.rig=Object.fromEntries(this.data.bones.map((k,i)=>[k,this.bones[i]]));
   this.mixer=new T.AnimationMixer(this.scene);
   this.clips=Object.fromEntries(gltf.animations.map(c=>[c.name,c]));
   this.restore=new Map();this.scale=1;
   this.contacts=new Contacts(this);this.cloth=new Cloth(this);this.skin=new Skin(this);
   this.collision=true;this.extraMotion=!!this.cloth.settings.enabled;this.pose=null;this.face=null;
   this.play('idle',0);
 }
 get catalog(){return this.data.clips}
 get time(){return this.action.time}
 get duration(){return this.action.getClip().duration}
 snapshot(o){
   if(!this.restore.has(o))this.restore.set(o,{q:o.quaternion.clone(),p:o.position.clone()})
 }
 before(){
   for(const [o,v] of this.restore){o.position.copy(v.p);o.quaternion.copy(v.q)}
   this.restore.clear();
   if(this.originalFace){this.driven.forEach((m,i)=>m.morphTargetInfluences.splice(0,m.morphTargetInfluences.length,...this.originalFace[i]));this.originalFace=null}
 }
 play(code,fade=.16){
   if(!this.clips[code])throw Error('Unknown action '+code);
   this.before();
   if(this.previous)this.previous.stop();
   this.previous=null;
   const prev=this.action;
   this.action=this.mixer.clipAction(this.clips[code]);
   if(prev&&prev!==this.action){
     if(fade>0){this.previous=prev;prev.fadeOut(fade);this.until=this.mixer.time+fade}
     else prev.stop()
   }
   this.action.reset().setEffectiveTimeScale(1).setEffectiveWeight(1).play();
   if(this.previous)this.action.fadeIn(fade);
   this.code=code;this.cloth.reset();this.update(0);return this
 }
 seek(seconds){
   this.before();
   if(this.previous){this.previous.stop();this.previous=null}
   this.action.stopFading().setEffectiveWeight(1);
   this.action.time=clamp(seconds,0,Math.max(0,this.duration-1e-6));
   this.cloth.reset();this.update(0);return this
 }
 setFace(values=null){
   if(values)for(const key of Object.keys(values)){
     if(!this.data.faceControls.includes(key)||!Number.isFinite(values[key]))throw Error('无效表情通道 '+key)
   }
   this.face=values;return this
 }
 // Absolute parent-local glTF quaternions (x,y,z,w), metres for Root.
 setPose(values=null){this.pose=values;if(!values)this.cloth.reset();return this}
 update(dt=0){
   this.before();
   this.mixer.update(dt);
   if(this.previous&&this.mixer.time>=this.until){this.previous.stop();this.previous=null}
   if(this.pose)for(const [id,rotation] of Object.entries(this.pose)){
     const o=this.rig[id==='position'?'Root':id];
     if(!o||!Array.isArray(rotation)||!rotation.every(Number.isFinite))continue;
     this.snapshot(o);
     if(id==='position'&&rotation.length===3)o.position.fromArray(rotation);
     else if(rotation.length===4)o.quaternion.fromArray(rotation).normalize()
   }
   // Optional local performance corrections must precede contact solving.
   this.poseLayer?.(this,dt);
   if(this.face){
      this.originalFace=this.driven.map(m=>m.morphTargetInfluences.slice());
      for(const m of this.driven) m.userData.nyxieDrivers.forEach((expr,i)=>m.morphTargetInfluences[i]=rule(expr,this.face))
   }
   this.scene.updateMatrixWorld(true);
   this.scale=this.scene.getWorldScale(tmp).x;
   if(this.collision)this.contacts.solve();
   else this.contacts.positions();
   if(this.extraMotion||this.pose||this.previous){
      if(dt>0)this.cloth.step(dt);
      else if(!this.cloth.cold)this.cloth.apply();
      this.scene.updateMatrixWorld(true)
   }else if(!this.cloth.cold)this.cloth.reset();
   this.skin.sync()
 }
 dispose(){
   this.mixer.stopAllAction();this.mixer.uncacheRoot(this.scene);
   this.skin.texture.dispose();
   const maps=new Set();
   for(const m of this.meshes){
     m.geometry.dispose();m.skeleton.dispose();
     for(const v of Object.values(m.material))if(v?.isTexture)maps.add(v);
     m.material.dispose()
   }
   for(const v of maps){v.image?.close?.();v.dispose()}
 }
}

