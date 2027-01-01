import {springOrder,advanceSprings} from './springs.mjs';
import {shape,scalar} from './contact.mjs';
import {Fabric} from './cloth.mjs';

// All names resolve within one model, with no dependence on its vertex order.
export class MotionRig {
  static from(root,spec=root.userData?.form3dMotion){
    if(!spec||spec.enabled===false)return null;
    return new MotionRig(root,spec)
  }
  constructor(root,spec){
    this.spec=spec;this.root=root;root.updateMatrixWorld(true);
    this.maxGap=scalar(spec.maxGap??.1,.001,.25);
    const nodes=new Map();
    root.traverse(n=>{if(n.name)nodes.set(n.name,nodes.has(n.name)?null:n)});
    const resolve=name=>{
      const node=nodes.get(name);
      if(!node)throw Error('Missing or ambiguous motion node: '+name);
      return node
    };
    const shapes=(spec.colliders??[]).map(s=>shape(resolve(s.node),s));
    const group=s=>(s.colliders??shapes.map((_,i)=>i)).map(i=>{
      if(!shapes[i])throw Error('Invalid collider '+i);return shapes[i]
    });
    this.shapes=shapes;
    this.fabric=(spec.fabrics??[]).map(s=>new Fabric(s,resolve,group(s)));
    this.springs=springOrder(spec.springs??[],resolve,group);
    const driven=this.fabric.flatMap(s=>s.order.map(a=>a.object)).concat(this.springs.map(j=>j.node));
    if(new Set(driven).size!==driven.length)throw Error('Multiple dynamic owners for one joint');
    this.saved=driven.map(node=>({node,p:node.position.clone(),q:node.quaternion.clone()}));
    this.time=null
  }
  // Remove last frame's local offsets before applying the authored animation.
  restore(){
    if(!this.applied)return;
    for(const {node,p,q} of this.saved){node.position.copy(p);node.quaternion.copy(q)}
    this.applied=false
  }
  reset(){this.restore();this.time=null}
  update(seconds){
    if(!Number.isFinite(seconds))throw Error('Invalid model time');
    const dt=this.time===null?0:seconds-this.time;
    const reset=this.time===null||dt<0||dt>this.maxGap;
    this.root.updateMatrixWorld(true);
    for(const {node,p,q} of this.saved){p.copy(node.position);q.copy(node.quaternion)}
    const simulate=()=>{
      for(const c of this.shapes)c.refit();
      for(const cloth of this.fabric)cloth.update(dt,reset);
      advanceSprings(this.springs,dt,reset)
    };
    const done=()=>{this.time=seconds;this.applied=true};
    if(this.take)return this.take.motion(this,seconds,simulate).then(done,e=>{this.applied=true;this.reset();throw e});
    simulate();done()
  }
}
