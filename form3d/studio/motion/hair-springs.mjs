import {Bone,Group,Matrix4,Skeleton,Uint16BufferAttribute,Float32BufferAttribute,Vector3} from 'three';
import {fitHair} from './hair-fit.mjs';
import {shape} from './contact.mjs';
import {advanceSprings,springOrder} from './springs.mjs';

const bindings=new WeakMap();

// Keep the performance joint array immutable. The hair alone gets a longer
// skeleton. The added joints occupy the tail of the same rendering palette.
export function hairSprings(actor){
  const {Hair,Face,Eyes}=actor.parts;
  if(!Hair||!actor.data.look?.hairControls?.length&&!actor.data.look?.id?.startsWith('Fusion10'))return null;
  if(bindings.has(Hair))return bindings.get(Hair);
  const {rig,bones}=actor,inv=Hair.skeleton.boneInverses;
  const head=rig.Head.userData.nxIndex;
  const {skinIndex,skinWeight}=Hair.geometry.attributes;
  for(let i=0;i<skinIndex.count;i++)for(let j=0;j<4;j++)
    if(skinIndex.getComponent(i,j)!==head&&skinWeight.getComponent(i,j)>1e-6)return null;
  const rest=b=>new Vector3().setFromMatrixPosition(inv[b.userData.nxIndex].clone().invert()).toArray();
  const positions=m=>m.geometry.attributes.position.array;
  let fit;
  try{
    fit=fitHair({hair:positions(Hair),face:positions(Face),eyes:positions(Eyes),
      head:rest(rig.Head),neck:rest(rig.Neck),left:rest(rig.UpperArm_L),right:rest(rig.UpperArm_R),
      clip:rig.Moon?rest(rig.Moon):null})
  }catch(error){
    console.warn('本版头发保留原有动作。'+error.message);
    return null
  }
  const anchor=new Group(),extended=[...bones],inverse=[...inv],specs=[];
  anchor.matrixAutoUpdate=false;
  anchor.matrix.copy(inv[head]);
  const colliders=fit.colliders.map(({bone,pos,radius})=>{
    const joint=rig[bone];
    const offset=new Vector3(...pos).applyMatrix4(inv[joint.userData.nxIndex]).toArray();
    return shape(joint,{offset,radius})
  });
  for(const c of fit.chains){
    let parent=anchor;
    for(let k=0;k<c.points.length;k++){
      const bone=new Bone(),p=c.points[k];
      bone.name='HairSpring_'+c.name+'_'+k;
      bone.position.fromArray(p);
      if(k)bone.position.sub(new Vector3(...c.points[k-1]));
      parent.add(bone);
      if(k)specs.push({node:parent,child:bone,center:rig.Chest,
        stiffness:c.stiffness,drag:c.drag,radius:c.radius});
      if(k<c.points.length-1){
        extended.push(bone);
        inverse.push(new Matrix4().makeTranslation(-p[0],-p[1],-p[2]))
      }
      parent=bone
    }
  }
  const joints=springOrder(specs,n=>n,()=>colliders);
  const skeleton=new Skeleton(extended,inverse);
  for(let i=0;i<fit.indices.length;i++){
    const id=fit.indices[i];
    fit.indices[i]=id?bones.length+id-1:head
  }
  const original=Hair.skeleton;
  rig.Head.add(anchor);
  Hair.skeleton=skeleton;
  Hair.geometry.setAttribute('skinIndex',new Uint16BufferAttribute(fit.indices,4));
  Hair.geometry.setAttribute('skinWeight',new Float32BufferAttribute(fit.weights,4));
  const result={skeleton,joints,stats:fit.stats,
    step(dt){
      for(const j of joints)j.node.quaternion.identity();
      advanceSprings(joints,dt,!(dt>0&&dt<=.1))
    },
    dispose(){
      anchor.removeFromParent();
      Hair.skeleton=original;
      Hair.geometry.setAttribute('skinIndex',skinIndex);
      Hair.geometry.setAttribute('skinWeight',skinWeight);
      skeleton.dispose();bindings.delete(Hair)
    }
  };
  bindings.set(Hair,result);
  return result
}
