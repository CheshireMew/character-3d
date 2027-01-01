// Standalone player shared by the NativeStage, node checks and host apps.
import {AnimationMixer} from 'three';
import {MotionRig} from './rig.mjs';
import {GroundMotion} from './ground.mjs';
import {MeshContacts} from './mesh-contacts.mjs';
import {LiveFit} from './live-fit.mjs';

// Some exports carry driver instructions for dependent morphs. A changed
// control must invalidate its whole expression, including the in-between keys.
function evaluate([ops,lo,hi],values){
  const stack=[];
  for(const op of ops){
    if(typeof op==='number'){stack.push(op);continue}
    if(!['+','-','*','/','min','max'].includes(op)){stack.push(values[op]??0);continue}
    const b=stack.pop(),a=stack.pop();
    stack.push(op==='+'?a+b:op==='-'?a-b:op==='*'?a*b:op==='/'?a/b:op==='min'?Math.min(a,b):Math.max(a,b))
  }
  if(stack.length!==1||!Number.isFinite(stack[0]))throw Error('Invalid morph driver');
  return Math.max(lo,Math.min(hi,stack[0]))
}
function drivenExpressions(scene,bindings){
  const names=scene.userData.nyxie?.faceControls;
  if(!names)return null;
  const list=[];
  scene.traverse(m=>m.userData.nyxieDrivers?.forEach((rule,i)=>list.push([m.morphTargetInfluences,i,rule])));
  if(!list.length)return null;
  return (input,saved)=>{
    const values={};
    for(const key of names){
      const current=bindings.get(key)?.[0];
      if(current)values[key]=current[0][current[1]]
    }
    // Recover unmodified controls from gated channels before mixing in
    // overrides. Leave every unrelated animated morph alone.
    const ungate=(k,w)=>values[k]=w>1e-5?Math.min(1,(values[k]??0)/w):0;
    for(const side of ['L','R']){
      const open=1-(values['Joy_'+side]??0);
      ungate('Blink_'+side,open);ungate('Wide_'+side,open*(1-values['Blink_'+side]))
    }
    for(const k of ['Jaw_Open','Round','Bite'])ungate(k,1-(values.Seal??0));
    Object.assign(values,input);
    for(const [array,i,rule] of list)if(rule[0].some(k=>typeof k==='string'&&Object.hasOwn(input,k))){
      saved.push([array,i,array[i]]);array[i]=evaluate(rule,values)
    }
  }
}

// The source GLB keeps its own motion tracks. An explicit expression temporarily
// takes over only the morphs it addresses and restores them before seeking.
export function expressionLayer(scene){
  const rules=scene.userData.form3d?.expressions??{},bindings=new Map(),saved=[];
  scene.traverse(mesh=>{
    if(!mesh.morphTargetInfluences)return;
    for(const [key,index] of Object.entries(mesh.morphTargetDictionary??{})){
      const group=bindings.get(key)??[];
      group.push([mesh.morphTargetInfluences,index]);bindings.set(key,group)
    }
  });
  const drive=drivenExpressions(scene,bindings);
  return {
    restore(){for(const [values,i,v] of saved)values[i]=v;saved.length=0},
    apply(input={}){
      if(!input||typeof input!=='object'||Array.isArray(input))throw Error('表情需要名称和强度');
      const active=new Set(Object.keys(input).filter(k=>input[k]>0)),weights=new Map();
      for(const [key,amount] of Object.entries(input)){
        const rule=rules[key]??(!scene.userData.form3d?.expressions&&bindings.has(key)?{bind:{[key]:1}}:null);
        if(!rule?.bind||!Number.isFinite(amount)||amount<0||amount>1)throw Error('无效表情 '+key);
        if(amount&&(rule.excludes??[]).some(n=>active.has(n)))throw Error('表情互斥 '+key);
        for(const [name,factor] of Object.entries(rule.bind)){
          const value=(weights.get(name)??0)+factor*amount;
          if(!bindings.has(name)||!Number.isFinite(value)||value<0||value>1.000001)throw Error('形变冲突或缺失 '+name);
          weights.set(name,value)
        }
      }
      if(drive&&weights.size)drive(Object.fromEntries(weights),saved);
      for(const [key,w] of weights)if(!drive||!scene.userData.nyxie.faceControls.includes(key))for(const [values,i] of bindings.get(key)){
        saved.push([values,i,values[i]]);values[i]=w
      }
    }
  }
}

function vrmExpressions(manager){
  const saved=new Map();
  return {
    restore(){for(const [name,value] of saved)manager.setValue(name,value);saved.clear()},
    apply(input={}){
      for(const [name,value] of Object.entries(input)){
        if(!manager.getExpression(name)||!Number.isFinite(value)||value<0||value>1)
          throw Error('Invalid VRM expression '+name);
        saved.set(name,manager.getValue(name));manager.setValue(name,value)
      }
    }
  }
}
export class Playback {
  constructor(asset,spec,{motion=true,ground,contacts,readHeld=true}={}){
    this.asset=asset;this.root=asset.scene;this.vrm=asset.userData?.vrm;
    if(asset.parser?.json.extensions?.VRMC_vrm&&!this.vrm)throw Error('Load VRM with VRMLoaderPlugin');
    this.ground=ground??this.root.userData.form3dGround;
    this.sampled=new WeakSet(asset.animations??[]);
    this.travel=GroundMotion.from(asset,{ground});
    this.dynamics=motion?MotionRig.from(this.root):null;
    this.mixer=new AnimationMixer(this.root);
    this.face=this.vrm?vrmExpressions(this.vrm.expressionManager):expressionLayer(this.root);
    // Authored fitting owns the selected surfaces. Only run another clothing
    // pass over them when the asset or the caller explicitly requests it.
    const fitted=spec??this.root.userData.form3dLiveFit;
    const map=contacts??this.root.userData.form3dContacts??(fitted?false:undefined);
    this.contacts=MeshContacts.from(asset,map);
    this.readHeld=readHeld;
    try{
      this.fit=LiveFit.from(asset,spec);
      if(this.contacts&&map?.stagger)this.fit?.stagger(map.stagger)
    }catch(error){this.contacts?.dispose();throw error}
    this.time=null;this.rotations=new Map()
  }
  restore(){
    this.contacts?.restore();this.fit?.restore();this.dynamics?.restore();this.travel?.restore();this.face.restore();
    for(const [node,q] of this.rotations)node.quaternion.copy(q);
    this.rotations.clear()
  }
  select(clip){
    this.restore();this.contacts?.reset();this.fit?.reset();this.dynamics?.reset();this.mixer.stopAllAction();this.time=null;
    if(typeof clip==='string'){
      const name=clip;
      clip=this.asset.animations.find(item=>item.name===name);
      if(!clip)throw Error('Unknown clip '+name)
    }
    // A retargeter may supply a new clip after loading the GLB.
    if(clip&&!this.sampled.has(clip)){
      const q=this.ground;
      if(!q?.clips||q.clips.includes(clip.name)){
        const track=GroundMotion.from({scene:this.root,userData:this.asset.userData,animations:[clip]},
          {ground:q?.clips?{...q,clips:[clip.name]}:q});
        if(track){
          if(!this.travel)this.travel=track;
          else for(const [c,path] of track.paths)this.travel.paths.set(c,path)
        }
      }
      this.sampled.add(clip)
    }
    this.clip=clip;
    if(clip)this.mixer.clipAction(clip).reset().play()
  }
  frame(seconds,{expressions,pose,apply,realtime=false}={}){
    if(!Number.isFinite(seconds))throw Error('Invalid time');
    this.restore();
    const dt=this.time===null?0:seconds-this.time;
    this.mixer.setTime(seconds);
    if(this.clip?.duration>0){
      const cycles=Math.floor(seconds/this.clip.duration);
      this.travel?.apply(this.clip,seconds-cycles*this.clip.duration,cycles)
    }
    this.face.apply(expressions);
    for(const [name,q] of Object.entries(pose??{})){
      const node=this.vrm?this.vrm.humanoid.getNormalizedBoneNode(name):this.root.getObjectByName(name);
      if(!node||!Array.isArray(q)||q.length!==4||!q.every(Number.isFinite)||Math.hypot(...q)<1e-8)
        throw Error('Invalid pose quaternion '+name);
      this.rotations.set(node,node.quaternion.clone());
      node.quaternion.fromArray(q).normalize()
    }
    apply?.(this);
    if(this.vrm){
      this.root.updateMatrixWorld(true);
      if(dt<0||dt>.25||this.time===null)this.vrm.springBoneManager?.reset();
      this.vrm.update(dt>0&&dt<=.25?dt:0)
    }
    const pending=this.dynamics?.update(seconds);
    const finish=()=>this.finishFrame(seconds,realtime);
    return pending?.then?pending.then(finish):finish()
  }
  finishFrame(seconds,realtime){
    this.time=seconds;
    this.contacts?.prepare?.();
    const fit=this.fit?.update(seconds,this.readHeld)??[];
    // LiveFit only edits positions. Reuse this frame's world matrices for
    // the immediately following patch pass, never across animation frames.
    const prepared=fit.length&&this.contacts?.exact?this.fit.inverse:undefined;
    const pending=this.contacts?.update({time:seconds,clip:this.clip,realtime,prepared,shift:this.travel?.offset.toArray()});
    return pending?.then?pending.then(()=>fit):fit
  }
  dispose(){
    this.restore();this.fit?.dispose();this.contacts?.dispose();this.dynamics?.reset();
    this.mixer.stopAllAction();this.mixer.uncacheRoot(this.root)
  }
}
