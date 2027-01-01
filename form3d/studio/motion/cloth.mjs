import {Vector3} from 'three';
import {scalar,vec,separate} from './contact.mjs';

// Keep the authored spring-and-damper response of rigs that already have
// secondary animation. dt and link weights repeat across the two sweeps.
export class AuthoredCloth {
  constructor(cells){
    const weights=new Map();
    this.rows=cells.map(c=>c.links.map(([other,w])=>{
      if(!weights.has(w))weights.set(w,weights.size);
      return {other,slot:weights.get(w)}
    }));
    this.weights=[...weights.keys()];
    this.mix=new Float64Array(weights.size);
    this.active=cells.filter(c=>c.mass);
    // The body and collision solve already established all world matrices.
    // Refresh each affected subtree once, even on nested cloth rigs.
    const moved=new Set();
    for(const c of this.active)for(const node of c.nodes??[])moved.add(node.joint);
    this.roots=[...moved].filter(node=>{
      for(let p=node.parent;p;p=p.parent)if(moved.has(p))return false;
      return true
    });
  }
  syncWorld(){for(const root of this.roots)root.updateMatrixWorld(true)}
  prepare(dt,maxStep){
    if(dt===this.dt&&maxStep===this.maxStep)return;
    this.dt=dt;this.maxStep=maxStep;
    this.steps=Math.ceil(dt/maxStep);const h=this.h=dt/this.steps;
    for(const c of this.active){
      c.pull=-h*c.freq*c.freq;c.attenuation=1/(1+h*2*c.ratio*c.freq)
    }
    for(let j=0;j<this.mix.length;j++)this.mix[j]=1-Math.pow(1-this.weights[j]*.045,dt*24)
  }
  advance(c){
    for(let i=0;i<this.steps;i++){
      c.v.addScaledVector(c.x,c.pull).multiplyScalar(c.attenuation);
      c.x.addScaledVector(c.v,this.h)
    }
  }
  constrain(i,x){
    const links=this.rows[i];
    for(let j=0;j<links.length;j++){
      const link=links[j];x.lerp(link.other.x,this.mix[link.slot])
    }
  }
}

const axis=new Vector3();
function project(a,b,rest,alpha,lambda,unilateral=false){
  axis.subVectors(a.x,b.x);
  const d=axis.length(),w=a.inv+b.inv;
  if(w===0||unilateral&&d>=rest)return lambda;
  if(d>1e-12)axis.multiplyScalar(1/d);
  else{
    axis.subVectors(a.bind,b.bind).normalize();
    if(axis.lengthSq()===0)axis.set(1,0,0)
  }
  const change=(rest-d-alpha*lambda)/(w+alpha);
  a.x.addScaledVector(axis,a.inv*change);
  b.x.addScaledVector(axis,-b.inv*change);
  return lambda+change
}

// Optional control net. The render mesh, its UVs and skinning stay unchanged.
// Direct neighbours are never repelled by the spatial hash.
export class Fabric {
  constructor(spec,resolve,colliders){
    this.p=spec.particles.map(({node,invMass=1})=>{
      const object=resolve(node),bind=object.getWorldPosition(new Vector3());
      return {object,bind,inv:scalar(invMass),goal:bind.clone(),last:bind.clone(),x:bind.clone(),
        v:new Vector3(),prev:bind.clone(),exclude:new Set()}
    });
    this.order=this.p.filter(a=>a.inv).sort((a,b)=>depth(a.object)-depth(b.object));
    this.links=spec.links.map(([i,j,compliance=0,rest])=>{
      const a=this.p[i],b=this.p[j];
      if(!a||!b||a===b)throw Error('Invalid cloth edge');
      a.exclude.add(b);b.exclude.add(a);
      return {a,b,rest:scalar(rest??a.bind.distanceTo(b.bind)),c:scalar(compliance),lambda:0}
    });
    this.r=scalar(spec.radius??0);
    this.gravity=vec(spec.gravity??[0,-9.81,0]);this.drag=scalar(spec.drag??2);
    this.iterations=scalar(spec.iterations??4,1,64);
    this.step=scalar(spec.maxStep??1/120,1/1000,.1);
    this.colliders=colliders;
    this.grid=this.r&&spec.selfCollision?new Map():null
  }
  selfContacts(){
    const grid=this.grid,h=2*this.r;
    grid.clear();
    for(const a of this.p){
      const i=Math.floor(a.x.x/h),j=Math.floor(a.x.y/h),k=Math.floor(a.x.z/h);
      for(let x=i-1;x<=i+1;x++)for(let y=j-1;y<=j+1;y++)for(let z=k-1;z<=k+1;z++){
        const bucket=grid.get(x+','+y+','+z);
        if(bucket)for(const b of bucket)if(!a.exclude.has(b))project(a,b,h,0,0,true)
      }
      const key=i+','+j+','+k;
      if(!grid.has(key))grid.set(key,[]);
      grid.get(key).push(a)
    }
  }
  update(dt,reset){
    for(const a of this.p){
      a.object.getWorldPosition(a.goal);
      if(reset){a.last.copy(a.goal);a.x.copy(a.goal);a.v.set(0,0,0)}
    }
    if(!reset&&dt>0){
      const steps=Math.ceil(dt/this.step),h=dt/steps,drag=Math.exp(-this.drag*h);
      for(let k=1;k<=steps;k++){
        for(const a of this.p){
          if(!a.inv){a.x.lerpVectors(a.last,a.goal,k/steps);continue}
          a.prev.copy(a.x);
          a.v.addScaledVector(this.gravity,h).multiplyScalar(drag);
          a.x.addScaledVector(a.v,h)
        }
        for(const e of this.links)e.lambda=0;
        for(let n=0;n<this.iterations;n++){
          for(const e of this.links)e.lambda=project(e.a,e.b,e.rest,e.c/(h*h),e.lambda);
          if(this.grid)this.selfContacts();
          for(const a of this.order)for(const s of this.colliders)separate(a.x,this.r,s)
        }
        for(const a of this.order)a.v.subVectors(a.x,a.prev).multiplyScalar(1/h)
      }
    }
    for(const a of this.p)a.last.copy(a.goal);
    for(const a of this.order){
      a.object.position.copy(a.x);
      a.object.parent?.worldToLocal(a.object.position);
      a.object.updateMatrixWorld(true)
    }
  }
}
function depth(n){let d=0;while(n.parent){d++;n=n.parent}return d}
