import {Matrix4,Quaternion} from 'three';

// Rigid bones have affine transforms. Skip the fourth row and keep the
// original multiply order (space * world) * inverseBind, in double precision.
function affine(e){return e[3]===0&&e[7]===0&&e[11]===0&&e[15]===1}
function product(a,b,out){
  for(let j=0;j<16;j+=4){
    const x=b[j],y=b[j+1],z=b[j+2];
    out[j]=a[0]*x+a[4]*y+a[8]*z+(j===12?a[12]:0);
    out[j+1]=a[1]*x+a[5]*y+a[9]*z+(j===12?a[13]:0);
    out[j+2]=a[2]*x+a[6]*y+a[10]*z+(j===12?a[14]:0);
  }
}

// Full update after the mixer. For later local edits, prebind affected
// descendants in skeleton order, including joints shared by separate meshes.
export class DualQuaternionPalette {
  constructor(bones,inverses,buffer){
    this.bones=bones;this.inverses=inverses;this.buffer=buffer;
    this.space=new Matrix4();this.m=new Matrix4();this.q=new Quaternion();
    this.local=new Float64Array(16);
  }
  subtree(...roots){
    const changed=new Set();
    for(const node of roots)node.traverse(n=>changed.add(n));
    const ids=[];
    for(let i=0;i<this.bones.length;i++)if(changed.has(this.bones[i]))ids.push(i);
    return Uint32Array.from(ids)
  }
  sync(world,indices){
    const {bones,inverses,buffer,space,m,q,local}=this;
    space.copy(world).invert();
    const root=space.elements,e=m.elements,fast=affine(root);
    const size=indices?indices.length:bones.length;
    for(let k=0;k<size;k++){
      const i=indices?indices[k]:k;
      const bone=bones[i].matrixWorld,inv=inverses[i];
      if(fast&&affine(bone.elements)&&affine(inv.elements)){
        product(root,bone.elements,local);
        product(local,inv.elements,e)
      }else m.multiplyMatrices(space,bone).multiply(inv);
      q.setFromRotationMatrix(m).normalize();
      const at=i*8,x=e[12]*.5,y=e[13]*.5,z=e[14]*.5;
      const {x:u,y:v,z:w,w:s}=q;
      buffer[at]=u;buffer[at+1]=v;buffer[at+2]=w;buffer[at+3]=s;
      buffer[at+4]=x*s+y*w-z*v;
      buffer[at+5]=y*s+z*u-x*w;
      buffer[at+6]=z*s+x*v-y*u;
      buffer[at+7]=-x*u-y*v-z*w;
    }
  }
}
