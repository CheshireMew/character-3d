import {Matrix4,Mesh,Vector3,Quaternion} from 'three';

const matrix=new Matrix4(),blend=new Matrix4(),p=new Vector3(),q=new Quaternion(),v=new Vector3(),d=new Vector3(),cross=new Vector3();
const dq=new Float64Array(8);
function dualQuaternion(attr,i,palette){
  const first=attr.skinIndex.getX(i)*8;
  dq.fill(0);
  for(let k=0;k<4;k++){
    let w=attr.skinWeight.getComponent(i,k);
    if(!w)continue;
    const j=8*attr.skinIndex.getComponent(i,k);
    if(palette[first]*palette[j]+palette[first+1]*palette[j+1]+palette[first+2]*palette[j+2]+
       palette[first+3]*palette[j+3]<0)w=-w;
    for(let c=0;c<8;c++)dq[c]+=w*palette[j+c]
  }
  const length=Math.hypot(dq[0],dq[1],dq[2],dq[3]);
  if(!(length>1e-5))throw Error('Invalid dual quaternion');
  for(let c=0;c<8;c++)dq[c]/=length;
  q.fromArray(dq);v.fromArray(dq);d.fromArray(dq,4);
  cross.crossVectors(v,d).addScaledVector(d,dq[3]).addScaledVector(v,-dq[7]).multiplyScalar(2);
  return blend.makeRotationFromQuaternion(q).setPosition(cross)
}

// Evaluate morphs first. Invert only the linear part of the current skin
// when converting a solved displacement back to a POSITION attribute delta.
export class PoseMesh {
  constructor(mesh,editable){
    this.mesh=mesh;
    this.position=mesh.geometry.attributes.position;
    this.size=this.position.count;
    this.index=mesh.geometry.index;
    this.morphs=mesh.geometry.morphAttributes.position??[];
    this.plain=[this.position,...this.morphs].every(attr=>!attr.isInterleavedBufferAttribute&&!attr.normalized)&&
      (!this.morphs.length||mesh.geometry.morphTargetsRelative);
    this.active=[];this.weights=[];
    if(mesh.isSkinnedMesh){
      const {skinIndex,skinWeight}=mesh.geometry.attributes;
      const used=new Set();
      this.joints=new Uint32Array(4*this.size);this.skin=new Float64Array(4*this.size);
      for(let i=0;i<this.size;i++)for(let k=0;k<4;k++){
        this.joints[4*i+k]=skinIndex.getComponent(i,k);
        this.skin[4*i+k]=skinWeight.getComponent(i,k);
        if(this.skin[4*i+k])used.add(this.joints[4*i+k])
      }
      // A complete skeleton can be shared by dozens of small primitives.
      // Allocate and update only the joints that influence this primitive.
      this.used=Uint32Array.from(used);
      this.bones=new Array(mesh.skeleton.bones.length);
      for(const j of this.used)this.bones[j]=new Matrix4()
    }
    if(editable&&(this.position.normalized||!(this.position.array instanceof Float32Array)||
        (mesh.geometry.morphAttributes.position?.length&&!mesh.geometry.morphTargetsRelative)))
      throw Error('Live fit requires float positions and relative morphs: '+mesh.name);
    this.p=new Float64Array(3*this.size);
    this.pre=new Matrix4();this.post=new Matrix4();
    this.changed=[];this.saved=editable?new Float32Array(this.size*3):null;
    this.written=editable?new Uint8Array(this.size):null;
    this.culled=mesh.frustumCulled
  }
  prepare(rootInverse,palette){
    const m=this.mesh;
    if(m.geometry.index!==this.index||m.geometry.attributes.position!==this.position||
       this.size!==this.position.count)throw Error('Live fit topology changed: '+m.name);
    this.post.multiplyMatrices(rootInverse,m.matrixWorld);
    this.active.length=this.weights.length=0;
    for(let j=0;j<this.morphs.length;j++){
      const w=m.morphTargetInfluences[j];
      if(w){this.active.push(this.morphs[j].array);this.weights.push(w)}
    }
    this.palette=palette;
    if(!m.isSkinnedMesh||palette)return;
    this.post.multiply(m.bindMatrixInverse);
    this.pre.copy(m.bindMatrix);
    const {bones,boneInverses}=m.skeleton;
    for(let k=0;k<this.used.length;k++){
      const i=this.used[k];
      this.bones[i].multiplyMatrices(bones[i].matrixWorld,boneInverses[i])
        .multiply(this.pre).premultiply(this.post)
    }
  }
  transform(i){
    if(!this.mesh.isSkinnedMesh)return this.post;
    const attr=this.mesh.geometry.attributes;
    if(this.palette)return matrix.multiplyMatrices(this.post,dualQuaternion(attr,i,this.palette));
    const offset=i*4,idx=this.joints,weights=this.skin;
    if(weights[offset]===1&&!weights[offset+1]&&!weights[offset+2]&&!weights[offset+3])return this.bones[idx[offset]];
    const e=blend.elements;e.fill(0);
    for(let k=offset;k<offset+4;k++){
      const w=weights[k];
      if(!w)continue;
      const h=this.bones[idx[k]].elements;
      for(let j=0;j<16;j++)e[j]+=w*h[j]
    }
    e[15]=1;
    return blend
  }
  read(ids){
    const {active,weights,position}=this;
    if(this.plain&&!this.palette){
      // Blend transformed points directly. The inverse blend matrix is only
      // necessary for points that actually need a correction.
      const raw=position.array,out=this.p,skin=this.skin,bones=this.bones,joints=this.joints;
      for(let k=0;k<ids.length;k++){
        const i=ids[k],j=i*3;
        let x=raw[j],y=raw[j+1],z=raw[j+2];
        for(let t=0;t<active.length;t++){
          const w=weights[t],m=active[t];
          x+=m[j]*w;y+=m[j+1]*w;z+=m[j+2]*w
        }
        const off=i*4;
        if(!skin||skin[off]===1&&!skin[off+1]&&!skin[off+2]&&!skin[off+3]){
          const e=skin?bones[joints[off]].elements:this.post.elements;
          out[j]=x*e[0]+y*e[4]+z*e[8]+e[12];
          out[j+1]=x*e[1]+y*e[5]+z*e[9]+e[13];
          out[j+2]=x*e[2]+y*e[6]+z*e[10]+e[14]
        }else{
          let a=0,b=0,c=0;
          for(let t=off;t<off+4;t++){
            const w=skin[t];if(!w)continue;
            const e=bones[joints[t]].elements;
            a+=w*(x*e[0]+y*e[4]+z*e[8]+e[12]);
            b+=w*(x*e[1]+y*e[5]+z*e[9]+e[13]);
            c+=w*(x*e[2]+y*e[6]+z*e[10]+e[14])
          }
          out[j]=a;out[j+1]=b;out[j+2]=c
        }
      }
      return
    }
    for(let k=0;k<ids.length;k++){
      const i=ids[k],j=i*3;
      if(this.plain){
        p.fromArray(position.array,j);
        for(let t=0;t<active.length;t++){
          const w=weights[t],m=active[t];
          p.x+=m[j]*w;p.y+=m[j+1]*w;p.z+=m[j+2]*w
        }
      }else Mesh.prototype.getVertexPosition.call(this.mesh,i,p);
      p.applyMatrix4(this.transform(i)).toArray(this.p,i*3)
    }
  }
  move(i,offset){
    const world=this.transform(i);
    // Affine displacement: solve the 3x3 linear system without translations.
    const e=world.elements,{x,y,z}=offset;
    const a=e[5]*e[10]-e[6]*e[9],b=e[6]*e[8]-e[4]*e[10],c=e[4]*e[9]-e[5]*e[8];
    const det=e[0]*a+e[1]*b+e[2]*c;
    if(Math.abs(det)<1e-12)throw Error('Cannot invert live skin: '+this.mesh.name+' #'+i);
    p.set((a*x+b*y+c*z)/det,
      ((e[2]*e[9]-e[1]*e[10])*x+(e[0]*e[10]-e[2]*e[8])*y+(e[1]*e[8]-e[0]*e[9])*z)/det,
      ((e[1]*e[6]-e[2]*e[5])*x+(e[2]*e[4]-e[0]*e[6])*y+(e[0]*e[5]-e[1]*e[4])*z)/det);
    if(!Number.isFinite(p.lengthSq()))throw Error('Non-finite displacement: '+this.mesh.name);
    const pos=this.position;
    const j=i*3,s=this.saved;
    if(!this.written[i]){
      this.written[i]=1;this.changed.push(i);
      s[j]=pos.getX(i);s[j+1]=pos.getY(i);s[j+2]=pos.getZ(i)
    }
    pos.setXYZ(i,pos.getX(i)+p.x,pos.getY(i)+p.y,pos.getZ(i)+p.z);
    this.p[3*i]+=offset.x;this.p[3*i+1]+=offset.y;this.p[3*i+2]+=offset.z
  }
  commit(){
    if(!this.changed.length)return;
    this.position.needsUpdate=true;this.mesh.frustumCulled=false
  }
  restore(){
    if(!this.changed.length)return;
    const {position,saved,changed,written,plain}=this,arr=position.array;
    for(let k=0;k<changed.length;k++){
      const i=changed[k],j=3*i;
      written[i]=0;
      if(plain){
        arr[j]=saved[j];arr[j+1]=saved[j+1];arr[j+2]=saved[j+2]
      }else position.setXYZ(i,saved[j],saved[j+1],saved[j+2])
    }
    this.position.needsUpdate=true;
    this.mesh.frustumCulled=this.culled;this.changed.length=0
  }
}
