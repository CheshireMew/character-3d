// Preserve a minimum triangle area after morphing and skinning, in posed coordinates.
// Only selected vertices can move. Include neighbouring triangles in the solve.
import {Vector3} from 'three';
const v=()=>new Vector3(),a=v(),b=v(),c=v(),ab=v(),ac=v(),n=v(),ga=v(),gb=v(),gc=v(),offset=v();
export class AreaConstraint {
  constructor(source,spec){
    this.source=source;
    const {index,position,size}=source;
    if(!index||index.count%3||size!==spec.count||!(spec.limit_mm>0&&Number.isFinite(spec.limit_mm)))
      throw Error('Invalid area constraint on '+spec.part);
    const active=new Set();
    for(const t of spec.triangles){
      if(!Number.isInteger(t)||t<0||3*t+2>=index.count)throw Error('Invalid face on '+spec.part);
      for(let j=0;j<3;j++)active.add(index.getX(3*t+j))
    }
    if(!active.size)throw Error('Empty constraint on '+spec.part);
    this.limit=spec.limit_mm*.001;
    this.part=spec.part;
    const local=new Map(),ids=[],faces=[],rest=[],move=[];
    for(let t=0;t<index.count;t+=3){
      const i=index.getX(t),j=index.getX(t+1),k=index.getX(t+2);
      if(!active.has(i)&&!active.has(j)&&!active.has(k))continue;
      for(const id of [i,j,k]){
        if(!local.has(id)){
          local.set(id,ids.length);ids.push(id);move.push(active.has(id))
        }
        faces.push(local.get(id))
      }
      a.fromBufferAttribute(position,i);b.fromBufferAttribute(position,j);c.fromBufferAttribute(position,k);
      n.crossVectors(ab.subVectors(b,a),ac.subVectors(c,a));
      // A correction smaller than a POSITION float32 step disappears on upload.
      const size=n.length(),precision=Math.max(a.length(),b.length(),c.length())*2**-23;
      const rounding=precision*2*Math.max(ab.length(),ac.length(),b.distanceTo(c));
      const goal=Math.min(.72*size,.185*size+rounding);
      rest.push(goal,...n.normalize().toArray())
    }
    this.ids=Uint32Array.from(ids);this.movable=move;
    this.faces=Uint32Array.from(faces);this.rest=Float64Array.from(rest);
    this.points=new Float64Array(ids.length*3)
  }
  update(strength){
    const {source:m,ids,faces:f,rest,points:x,movable}=this;
    m.read(ids);
    for(let k=0;k<ids.length;k++)a.fromArray(m.p,3*ids[k]).toArray(x,k*3);
    const project=(i,step,t)=>{
      if(!movable[i])return;
      const p=a.fromArray(m.p,3*ids[i]);
      offset.fromArray(x,3*i).addScaledVector(step,t).sub(p).clampLength(0,this.limit).add(p).toArray(x,3*i)
    };
    let unresolved=0;
    for(let pass=0;pass<48;pass++){
      unresolved=0;
      for(let t=0,r=0;t<f.length;t+=3,r+=4){
        const i=f[t],j=f[t+1],k=f[t+2];
        a.fromArray(x,3*i);b.fromArray(x,3*j);c.fromArray(x,3*k);
        n.crossVectors(ab.subVectors(b,a),ac.subVectors(c,a));
        const size=n.length(),target=rest[r];
        if(size>=.999*target)continue;
        unresolved++;
        if(size>1e-18)n.multiplyScalar(1/size);
        else n.fromArray(rest,r+1).transformDirection(m.transform(ids[i]));
        gb.crossVectors(ac,n);gc.crossVectors(n,ab);ga.addVectors(gb,gc).negate();
        const sum=(movable[i]?ga.lengthSq():0)+(movable[j]?gb.lengthSq():0)+(movable[k]?gc.lengthSq():0);
        if(sum<1e-20)continue;
        const factor=1.04*(target-size)/sum;
        project(i,ga,factor);project(j,gb,factor);project(k,gc,factor)
      }
      if(!unresolved)break
    }
    let peak=0,changed=0;
    for(let i=0;i<ids.length;i++){
      if(!movable[i])continue;
      offset.fromArray(x,3*i).sub(a.fromArray(m.p,3*ids[i])).multiplyScalar(strength);
      if(offset.lengthSq()<=1e-22)continue;
      peak=Math.max(peak,offset.length());changed++;m.move(ids[i],offset)
    }
    return {part:this.part,method:'area',changed,peak_mm:peak*1000,iterations_pending:unresolved}
  }
}
