import {GroundMotion} from '../../motion/ground.mjs';
import {hairSprings} from '../../motion/hair-springs.mjs';
import {DualQuaternionPalette} from '../../motion/palette.mjs';
import {LiveFit} from '../../motion/live-fit.mjs';
import {AuthoredCloth} from '../../motion/cloth.mjs';
import {Skirt} from './skirt.mjs';
import {PairQueries,SphereBounds} from '../../motion/bounds.mjs';
import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {fitStance,stanceId,alignStockingRoll} from './stance.mjs';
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
   this.centres=new Float64Array(balls.length*3);
   this.queries=new WeakMap();this.limits=new WeakMap();
   this.rotation=this.pivots.map(()=>new V());
 }
 positions(){
   for(const o of this.balls)o.p.copy(o.o).applyMatrix4(o.bone.matrixWorld)
 }
 deepest(){
   const balls=this.balls,pairs=this.pairs,scale=this.p.scale;
   if(pairs.length>=768&&this.p.schedule){
     let queries=this.queries.get(pairs);
     if(!queries){
       queries=new PairQueries(balls.length,pairs,.00001,this.limits.get(pairs));
       this.queries.set(pairs,queries)
     }
     return queries.deepest(balls,pairs,scale)
   }
   // The cheek rig can change both the number of spheres and the clearance
   // during a shot. Refresh centres after each pose and read live distances.
   if(this.centres.length<balls.length*3)this.centres=new Float64Array(balls.length*3);
   const xyz=this.centres;
   for(let i=0;i<balls.length;i++){
     const v=balls[i].p;
     xyz[i*3]=v.x;xyz[i*3+1]=v.y;xyz[i*3+2]=v.z
   }
   let peak=0,index=-1;
   for(let k=0;k<pairs.length;k+=3){
     const a=pairs[k]*3,b=pairs[k+1]*3,d=pairs[k+2]*.00001*scale;
     const x=xyz[a]-xyz[b];
     if(Math.abs(x)>=d-peak)continue;
     const y=xyz[a+1]-xyz[b+1],z=xyz[a+2]-xyz[b+2];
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
   // A cloth joint always hangs from an authored bone. Several hundred
   // joints share the same parent, whose rotation is fixed during apply().
   const parents=new Map();
   for(const cell of this.cells)for(const node of cell.nodes){
     if(!parents.has(node.parent))parents.set(node.parent,new Q());
     node.worldInverse=parents.get(node.parent);
   }
   this.response=new AuthoredCloth(this.cells);
   if(player.data.atelier?.fit==='Fit02')this.skirt=new Skirt(this);
   this.parents=parents;
   this.contactPlans=new WeakMap();
   this.none=[];
   this.reset()
 }
 plan(contacts){
   let lists=this.contactPlans.get(contacts);
   if(lists)return lists;
   // Preserve the exact narrow-phase order, including the optional cheek
   // contacts. A change of active collider array gets its own plan.
   const masks=new Map();
   lists=this.cells.map(c=>{
     const panel=c.name.split('.')[1],kind=c.kind<3?'lower':'upper';
     const key=kind+panel;
     if(!masks.has(key))masks.set(key,contacts.filter(b=>{
       if(b.group==='sleeve'||b.group==='finger')return false;
       return c.kind<3?leg.has(b.group)||hand.has(b.group):!(arm.has(b.group)&&panel.endsWith(b.side))
     }));
     return masks.get(key)
   });
   lists.bounds=new Map();
   for(const list of masks.values())if(list.length>=24)lists.bounds.set(list,new SphereBounds(list.length));
   this.contactPlans.set(contacts,lists);
   return lists
 }
 reset(){
   this.cold=true;
   this.skirt?.reset();
   for(const c of this.cells){c.v.set(0,0,0);c.x.set(0,0,0);c.speed.set(0,0,0)}
 }
 step(seconds){
   const cfg=this.settings,dt=clamp(seconds,1/240,cfg.maxGap??.05);
   const lists=this.plan(this.p.collision?this.p.contacts.balls:this.none),scale=this.p.scale;
   const skin=(cfg.minClearanceMM??3)*.001,stepSize=cfg.maxStep??1/150;
   this.response.prepare(dt,stepSize);
   for(const c of this.response.active){
     c.sum.set(0,0,0);
     for(const a of c.nodes)if(a.mass)c.sum.addScaledVector(tmp.copy(a.center).applyMatrix4(a.joint.matrixWorld),a.mass/c.mass);
     if(this.cold)c.prev.copy(c.sum);
     const speed=tmp.subVectors(c.sum,c.prev).multiplyScalar(1/dt);
     if(c.drape){
       c.drape.drive.subVectors(speed,c.speed).clampLength(0,36*dt*scale).multiplyScalar(-c.drape.inertia);
       c.speed.copy(speed);c.prev.copy(c.sum);
       continue
     }
     c.v.addScaledVector(dist.subVectors(speed,c.speed).clampLength(0,28*dt*scale),-c.gain);
     c.speed.copy(speed);c.prev.copy(c.sum);
     this.response.advance(c)
   }
   this.skirt?.step(this.response,scale);
   for(const [set,tree] of lists.bounds)tree.refit(set,skin,scale);
   for(let step=0;step<2;step++)for(let i=0;i<this.cells.length;i++){
     const c=this.cells[i];
     if(!c.mass)continue;
     if(!c.drape)this.response.constrain(i,c.x);
     const list=lists[i],tree=lists.bounds.get(list);
     for(let k=0;k<list.length;k++){
       if(tree&&!(k&7)){
         const next=tree.skip(k,c.sum.x+c.x.x,c.sum.y+c.x.y,c.sum.z+c.x.z,1e-12);
         if(next>k){k=next-1;continue}
       }
       const b=list[k],r=(b.r+skin)*scale;
       // Test the displaced cell. Re-read x after every correction so a
       // previous contact can move this cell into the next one.
       const x=c.sum.x-b.p.x,px=x+c.x.x;
       if(px>=r||px<=-r)continue;
       const y=c.sum.y-b.p.y,py=y+c.x.y;
       if(py>=r||py<=-r)continue;
       const z=c.sum.z-b.p.z,pz=z+c.x.z;
       if(pz>=r||pz<=-r)continue;
       const clearance=Math.min(r,Math.sqrt(x*x+y*y+z*z));
       tmp.set(px,py,pz);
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
   for(const [parent,q] of this.parents){
     parent.matrixWorld.decompose(dist,q,tmp);
     q.invert()
   }
   for(const c of this.cells){
     if(!c.mass||(c.drape&&this.skirt.fitted))continue;
     for(const a of c.nodes){
       this.p.snapshot(a.joint);
       a.joint.position.add(tmp.copy(c.x).applyQuaternion(a.worldInverse).multiplyScalar(1/scale))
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
   this.skeleton=player.hairRig?.skeleton??player.meshes[0].skeleton;
   const h=Math.ceil(this.skeleton.bones.length/64);
   this.texture=new T.DataTexture(new Float32Array(h*128*4),128,h,T.RGBAFormat,T.FloatType);
   this.texture.needsUpdate=true;
   for(const m of player.meshes)this.applyMaterial(m.material);
 }
 applyMaterial(material){
     material.onBeforeCompile=s=>{
       s.uniforms.nxBones={value:this.texture};
       s.vertexShader=s.vertexShader.replace('#include <skinning_pars_vertex>','#include <skinning_pars_vertex>\n'+dqs)
         .replace('#include <skinbase_vertex>',mixdq)
         .replace('#include <skinnormal_vertex>',`objectNormal=nxRotate(nxq,objectNormal);
#ifdef USE_TANGENT
objectTangent=nxRotate(nxq,objectTangent);
#endif`)
         .replace('#include <skinning_vertex>',`transformed=nxRotate(nxq,transformed)+2.0*(nxq.w*nxd.xyz-nxd.w*nxq.xyz+cross(nxq.xyz,nxd.xyz));`);
     };
     material.needsUpdate=true;
 }
 get palette(){
   return this._palette??=new DualQuaternionPalette(this.skeleton.bones,this.skeleton.boneInverses,this.texture.image.data)
 }
 sync(indices){
   this.palette.sync(this.p.scene.matrixWorld,indices);
   this.texture.needsUpdate=true
 }
}
export class Nyxie {
 static async load(url='/actor.glb',progress,inspectSource,captureOnly=false){
    const loader=new GLTFLoader();
    if(captureOnly)loader.register(parser=>({
      name:'NyxieCapture',
      beforeRoot(){
        // Keep both arm calibration clips and the source for stance fitting.
        const clips=parser.json.animations;
        if(clips)parser.json.animations=clips.filter(c=>['idle','left','right','turn'].includes(c.name));
      }
    }));
    const gltf=await loader.loadAsync(url.href??url,progress);
    inspectSource?.(gltf.scene);
    return new Nyxie(gltf)
 }
 constructor(gltf){
   this.scene=gltf.scene;this.data=this.scene.userData.nyxie;
   if(!this.data)throw Error('缺少夜希骨架和碰撞数据');
   this.sewnOutfit=['Fit01','Fit02'].includes(this.data.atelier?.fit);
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
   this.walkCycles=0;
   this.mixer.addEventListener('loop',e=>{if(e.action===this.action)this.walkCycles+=e.loopDelta});
   this.clips=Object.fromEntries(gltf.animations.map(c=>[c.name,c]));
   if(this.data.atelier?.master==='Nyxie-Gold10-HairFlow41.blend'&&this.data.stance!==stanceId&&this.clips.turn){
     const parts={},bind={},tracks={};
     for(const key of ['Body','Hosiery','Shoes']){
       const {attributes:attrs,index}=this.parts[key].geometry;
       parts[key]={position:attrs.position.array,normal:attrs.normal.array,tangent:attrs.tangent?.array,index:index.array}
     }
     const inverses=this.meshes[0].skeleton.boneInverses;
     this.data.bones.forEach((name,i)=>bind[name]=inverses[i].clone().invert());
     for(const t of this.clips.turn.tracks)tracks[t.name]=t.values;
     fitStance(T,{meta:this.data,parts,bind,tracks});
   }
   if(this.data.atelier?.fit==='Fit02'&&this.data.atelier.hair==='HairFlow41')
     alignStockingRoll(T,this);
   this.snapshots=new WeakMap();this.restore=new Map();this.scale=1;
   this.contacts=new Contacts(this);this.cloth=new Cloth(this);
   this.hairRig=hairSprings(this);
   this.skin=new Skin(this);
   this.collision=true;this.extraMotion=!!this.cloth.settings.enabled;this.pose=null;this.face=null;
   if(this.scene.userData.form3dLiveFit){
     this.scene.updateMatrixWorld(true);this.skin.sync();
     this.liveFit=LiveFit.from(gltf,undefined,{palette:this.skin.palette.buffer})
   }
   this.groundMotion=GroundMotion.from(gltf,{nyxie:this});
   this.play('idle',0);
 }
 get catalog(){return this.data.clips}
 get time(){return this.action.time}
 get duration(){return this.action.getClip().duration}
 snapshot(o){
   if(this.restore.has(o))return;
   let entry=this.snapshots.get(o);
   if(!entry){entry={q:new Q(),p:new V()};this.snapshots.set(o,entry)}
   entry.q.copy(o.quaternion);entry.p.copy(o.position);
   this.restore.set(o,entry)
 }
 before(){
   this.groundMotion?.restore();this.liveFit?.restore();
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
   this.walkCycles=0;
   this.action.reset().setEffectiveTimeScale(1).setEffectiveWeight(1).play();
   if(this.previous)this.action.fadeIn(fade);
   this.code=code;this.cloth.reset();this.update(0);return this
 }
 seek(seconds){
   this.before();
   if(this.previous){this.previous.stop();this.previous=null}
   this.action.stopFading().setEffectiveWeight(1);
   this.walkCycles=0;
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
   if(!this.pose)this.groundMotion?.apply(this.action.getClip(),this.action.time,this.walkCycles);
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
   if(this.phaseTimes)this.phaseTimes.rigEnd=performance.now();
   if(this.collision)this.contacts.solve();
   else this.contacts.positions();
   if(this.phaseTimes)this.phaseTimes.contactEnd=performance.now();
   const finish=()=>{
     if(!this.cloth.cold)this.cloth.response.syncWorld();
     this.hairRig?.step(dt);
     this.dressing?.step(dt);
     if(this.phaseTimes)this.phaseTimes.clothEnd=performance.now();
     this.skin.sync();
     if(!this.deferLiveFit)this.liveFit?.update()
   };
   if(this.extraMotion||this.pose||this.previous){
      if(dt>0&&this.cloth.take)return this.cloth.take.cloth(this.cloth,dt).then(finish);
      if(dt>0)this.cloth.step(dt);
      else if(!this.cloth.cold)this.cloth.apply();
   }else if(!this.cloth.cold)this.cloth.reset();
   finish()
 }
 dispose(){
   this.dressing?.dispose();
   this.hairRig?.dispose();
   this.liveFit?.dispose();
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
