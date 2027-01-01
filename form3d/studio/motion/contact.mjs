import {Vector3} from 'three';
const segment=new Vector3(),from=new Vector3(),delta=new Vector3();
export function scalar(n,min=0,max=Infinity){
  if(!Number.isFinite(n)||n<min||n>max)throw Error('Invalid motion parameter '+n);
  return n
}
export function vec(v){
  if(!Array.isArray(v)||v.length!==3||!v.every(Number.isFinite))throw Error('Expected a 3D vector');
  return new Vector3().fromArray(v)
}
export function shape(node,s){
  const a=vec(s.offset??[0,0,0]),b=vec(s.tail??s.offset??[0,0,0]),size=scalar(s.radius);
  return {a:new Vector3(),b:new Vector3(),r:0,node,
    refit(){
      const m=node.matrixWorld;
      this.a.copy(a).applyMatrix4(m);this.b.copy(b).applyMatrix4(m);
      this.r=size*m.getMaxScaleOnAxis()
    }
  }
}
export function separate(p,r,s){
  segment.subVectors(s.b,s.a);from.subVectors(p,s.a);
  const k=segment.lengthSq(),t=k?Math.max(0,Math.min(1,segment.dot(from)/k)):0;
  delta.copy(from).addScaledVector(segment,-t);
  const dist=delta.length(),span=s.r+r;
  if(dist>=span)return false;
  if(dist<1e-12){
    delta.set(0,0,1);
    if(k>0){
      if(Math.abs(segment.z)>.8*Math.sqrt(k))delta.set(1,0,0);
      delta.cross(segment).normalize()
    }
    p.addScaledVector(delta,span)
  }else p.addScaledVector(delta,span/dist-1);
  return true
}