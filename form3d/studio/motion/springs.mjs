import {Vector3,Quaternion,Matrix4} from 'three';
import {vec,scalar,separate} from './contact.mjs';

const base=new Vector3(),root=new Vector3(),tip=new Vector3(),motion=new Vector3();
const local=new Vector3(),target=new Vector3(),rot=new Quaternion(),inv=new Matrix4();
const parent=new Quaternion();
const localOrigin=new Vector3();
function joint(s,resolve,colliders){
  const node=resolve(s.node),child=s.child?resolve(s.child):null;
  if(child&&child.parent!==node)throw Error('Spring child must be a direct child of '+node.name);
  const rest=child?child.position.clone():vec(s.tail);
  if(rest.lengthSq()<1e-18)throw Error('Zero length spring at '+node.name);
  return {node,child,rest,colliders,center:s.center?resolve(s.center):null,
    radius:scalar(s.radius??0),stiffness:scalar(s.stiffness??1),
    gravity:vec(s.gravity??[0,0,0]),drag:scalar(s.drag??.4,0,1),
    x:new Vector3(),previous:new Vector3(),step:0}
}

// A parent, moving reference frame or a collider may itself be simulated.
// Resolve those dependencies once, outside the animation loop.
export function springOrder(specs,resolve,group){
  const input=specs.map(s=>joint(s,resolve,group(s)));
  const map=new Map(input.map(j=>[j.node,j])),active=new Set(),done=new Set(),out=[];
  if(map.size!==input.length)throw Error('Duplicate spring node');
  function visit(j){
    if(done.has(j))return;
    if(active.has(j))throw Error('Spring dependency cycle at '+j.node.name);
    active.add(j);
    for(const ref of [j.node.parent,j.center,...j.colliders.map(s=>s.node)])
      for(let n=ref;n;n=n.parent)if(map.has(n)){visit(map.get(n));break}
    active.delete(j);done.add(j);out.push(j)
  }
  input.forEach(visit);return out
}

export function advanceSprings(joints,dt,reset){
  for(const j of joints){
    const {node,x,previous,child,center}=j;
    node.updateWorldMatrix(true,false);
    root.setFromMatrixPosition(node.matrixWorld);
    tip.copy(child?child.position:j.rest).applyMatrix4(node.matrixWorld);
    const length=tip.distanceTo(root);
    if(length<1e-10)continue;
    if(center){center.updateWorldMatrix(true,false);inv.copy(center.matrixWorld).invert()}
    if(reset){
      x.copy(tip);if(center)x.applyMatrix4(inv);
      previous.copy(x);j.step=0;continue
    }
    base.subVectors(tip,root).normalize();
    if(dt>0){
      // State is in reference space, so locomotion does not introduce
      // artificial drag on a chain attached to a moving centre.
      const f=j.step>0?Math.min(4,dt/j.step):0;
      motion.subVectors(x,previous).multiplyScalar(f*Math.pow(1-j.drag,dt*60));
      tip.addVectors(x,motion);
      if(center)tip.applyMatrix4(center.matrixWorld);
      tip.addScaledVector(base,j.stiffness*dt).addScaledVector(j.gravity,dt);
      enforceLength();
      const radius=j.radius*node.matrixWorld.getMaxScaleOnAxis();
      for(const c of j.colliders){
        c.node.updateWorldMatrix(true,false);c.refit();
        if(separate(tip,radius,c))enforceLength()
      }
      previous.copy(x);x.copy(tip);if(center)x.applyMatrix4(inv);j.step=dt
    }else{
      tip.copy(x);if(center)tip.applyMatrix4(center.matrixWorld)
    }
    // Preserve the animated twist. Only swing the current axis toward the tip.
    if(node.parent){
      node.parent.getWorldQuaternion(parent).invert();
      local.copy(base).applyQuaternion(parent);
      target.subVectors(tip,root).normalize().applyQuaternion(parent)
    }else{local.copy(base);target.subVectors(tip,root).normalize()}
    rot.setFromUnitVectors(local,target);
    node.quaternion.premultiply(rot).normalize();
    node.updateMatrixWorld(true);
    function enforceLength(){
      localOrigin.subVectors(tip,root);
      if(localOrigin.lengthSq()<1e-20)localOrigin.copy(base);
      tip.copy(root).addScaledVector(localOrigin,length/localOrigin.length())
    }
  }
}

// Sample authored morph animation without stacking a second simulation on it.
export class ShapeTracks{
  constructor(mesh,clips,rate){
    const path=mesh.name+'.morphTargetInfluences';
    this.tracks=new Map();this.rate=rate;
    for(const [code,clip] of Object.entries(clips)){
      const track=clip.tracks.find(t=>t.name===path);
      if(track)this.tracks.set(code,track.createInterpolant())
    }
    this.values=new Float32Array(mesh.morphTargetInfluences.length);
  }
  read(o){return this.tracks.get(o.code)?.evaluate(o.body/this.rate(o.code))}
  sample(f){
    const a=f.mix?.a??f,b=f.mix?.b,r=f.mix?.r??0;
    const first=this.read(a),values=this.values;
    if(!b||r===0){if(first)values.set(first);else values.fill(0);return values}
    for(let i=0;i<values.length;i++)values[i]=first?.[i]??0;
    const next=this.read(b);
    for(let i=0;i<values.length;i++)values[i]=values[i]*(1-r)+(next?.[i]??0)*r;
    return values
  }
}