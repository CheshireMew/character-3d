import * as T from 'three';
import {advanceSprings,springOrder} from './motion/springs.mjs';
import {shape} from './motion/contact.mjs';

// Group by independent Fit02 pieces. Several of the master's gold ornaments
// share one draw call. Filter only their triangles at draw time.
const groups={
  hair:['Hair'],pin:['HairMoon45','HairChain45','HairClip45'],ears:['Ears'],
  top:['Coat','Inner41','Neckband41','Chiffon','Lace','Cuffs','WristReturn','ElbowJoin','ElbowFacing'],
  skirt:['ShortSkirt','Ruffles','Train','Lining','BackFacing'],
  belt:['WaistChain45','WaistStud45','BackChain45','BackMoon45','BackGem45'],
  bow:['Bow41'],brooch:['Ruby','Slit'],socks:['Hosiery','GarterGold45','GarterFold45'],
  shoes:['Tongue41','Backing41','Sapphire41','ShoeGold41']
};

function originalParts(actor,{slots,skinFrom,boot}){
  const off=new Set(slots);
  if(off.has('top')){off.add('bow');off.add('brooch')}
  if(off.has('top')||off.has('skirt'))off.add('belt');
  const hide=[...off].flatMap(k=>groups[k]??[]).map(key=>actor.parts[key]).filter(Boolean);
  const filters=[];
  function filter(part,keep){
    const mesh=actor.parts[part],g=mesh.geometry,index=g.index.array,pos=g.attributes.position;
    const ids=[];
    for(let i=0;i<index.length;i+=3){
      const h=(pos.getY(index[i])+pos.getY(index[i+1])+pos.getY(index[i+2]))/3;
      if(keep(h))ids.push(index[i],index[i+1],index[i+2])
    }
    if(!ids.length)hide.push(mesh);
    else if(ids.length!==index.length){
      const copy=g.clone().setIndex(ids);
      filters.push({mesh,copy,original:g})
    }
  }
  filter('Details',h=>h>1.425?!off.has('pin'):h<1.2?!off.has('belt'):
    !off.has('top')&&(h>1.35||!off.has('bow')&&!off.has('brooch')));
  filter('Shoes',h=>h>.4?!off.has('socks'):!off.has('shoes'));
  if(boot&&!off.has('socks'))filter('Hosiery',h=>h>=boot);
  const body=actor.parts.Body.geometry,originalIndex=body.index;
  let skinIndex;
  if(off.has('socks')||off.has('top')||off.has('skirt')){
    const indices=actor.fullBodyIndex.array,skin=[],pos=body.attributes.position;
    for(let i=0;i<indices.length;i+=3){
      const a=indices[i],b=indices[i+1],c=indices[i+2];
      const h=(pos.getY(a)+pos.getY(b)+pos.getY(c))/3;
      const x=Math.abs(pos.getX(a)+pos.getX(b)+pos.getX(c))/3;
      if(Math.max(pos.getY(a),pos.getY(b),pos.getY(c))<skinFrom)continue;
      if(h>.86&&h<1.31&&x<.1)continue;
      if(h>.89&&h<1.296&&x<.139&&!off.has('top'))continue;
      skin.push(a,b,c)
    }
    skinIndex=new T.BufferAttribute(new indices.constructor(skin),1)
  }
  return {
    paint(fn){
      const visible=hide.map(m=>m.visible);
      try{
        for(const m of hide)m.visible=false;
        if(skinIndex)body.index=skinIndex;
        for(const f of filters)f.mesh.geometry=f.copy;
        return fn()
      }finally{
        hide.forEach((m,i)=>m.visible=visible[i]);
        if(skinIndex)body.index=originalIndex;
        for(const f of filters)f.mesh.geometry=f.original
      }
    },
    dispose(){for(const f of filters)f.copy.dispose()}
  }
}

function strands(actor,meta){
  if(!meta.joints.length)return null;
  const body=actor.parts.Body.skeleton,head=actor.rig.Head;
  const bones=[...body.bones],inverse=[...body.boneInverses],anchor=new T.Group();
  anchor.matrixAutoUpdate=false;
  anchor.matrix.copy(inverse[head.userData.nxIndex]);
  const parents=new Map([['Head',anchor]]),rest=new Map();
  for(const spec of meta.joints){
    const b=new T.Bone(),p=new T.Vector3(...spec.pos);
    b.name=spec.name;
    b.position.copy(p);
    if(rest.has(spec.parent))b.position.sub(rest.get(spec.parent));
    parents.get(spec.parent).add(b);
    parents.set(spec.name,b);rest.set(spec.name,p);
    bones.push(b);inverse.push(new T.Matrix4().makeTranslation(-p.x,-p.y,-p.z))
  }
  const colliders=[shape(anchor,{offset:[0,1.514,.033],radius:.094}),
    shape(anchor,{offset:[0,1.414,.042],radius:.057})];
  const springs=springOrder(meta.springs,n=>parents.get(n),()=>colliders);
  const skeleton=new T.Skeleton(bones,inverse);
  return {skeleton,attach(){head.add(anchor);anchor.updateWorldMatrix(true,true)},
    step(dt){
      for(const j of springs)j.node.quaternion.identity();
      advanceSprings(springs,dt,!(dt>0&&dt<=.1))
    },
    dispose(){anchor.removeFromParent();skeleton.dispose()}}
}

async function assemble(actor,packet){
  const length=new DataView(packet).getUint32(0,true);
  const meta=JSON.parse(new TextDecoder().decode(new Uint8Array(packet,4,length)));
  const data=([offset,n],type=Float32Array)=>new type(packet,4+length+offset,n);
  const group=new T.Group(),body=actor.parts.Body;
  group.name='Form3D Designer';
  const rig=strands(actor,meta),source=originalParts(actor,meta);
  function dispose(){
    group.removeFromParent();rig?.dispose();source.dispose();
    for(const m of group.children){
      m.geometry.dispose();m.material.map?.image.close();m.material.map?.dispose();m.material.dispose()
    }
  }
  try{
    const maps=[];
    for(const row of meta.pieces){
      const geo=new T.BufferGeometry();
      geo.setAttribute('position',new T.BufferAttribute(data(row.pos),3));
      geo.setAttribute('skinIndex',new T.BufferAttribute(data(row.skin,Uint16Array),4));
      geo.setAttribute('skinWeight',new T.BufferAttribute(data(row.weights),4));
      geo.setIndex(new T.BufferAttribute(data(row.faces,Uint32Array),1));
      if(row.tint)geo.setAttribute('color',new T.BufferAttribute(data(row.tint),3));
      if(row.normal)geo.setAttribute('normal',new T.BufferAttribute(data(row.normal),3));
      else geo.computeVertexNormals();
      const mat=new T.MeshStandardMaterial({color:row.color,side:T.DoubleSide,vertexColors:!!row.tint,
        roughness:row.rough,metalness:row.metal,opacity:row.opacity,transparent:row.opacity<1,
        depthWrite:row.opacity===1});
      if(row.map){
        geo.setAttribute('uv',new T.BufferAttribute(data(row.uv),2));
        maps.push(createImageBitmap(new Blob([data(row.map,Uint8Array)],{type:'image/png'})).then(image=>{
          const map=mat.map=new T.Texture(image);
          map.flipY=false;map.colorSpace=T.SRGBColorSpace;map.anisotropy=4;map.needsUpdate=true
        }))
      }
      const mesh=new T.SkinnedMesh(geo,mat);
      mesh.name=row.name;
      mesh.frustumCulled=false;
      if(mat.transparent)mesh.renderOrder=4;
      const dynamic=rig&&row.name.startsWith('hair.');
      mesh.bind(dynamic?rig.skeleton:body.skeleton,body.bindMatrix);
      if(!dynamic)actor.skin.applyMaterial(mat);
      group.add(mesh)
    }
    const textures=await Promise.allSettled(maps);
    if(textures.some(t=>t.status==='rejected'))throw Error('发束贴图载入失败');
    return {dispose,paint:source.paint,step:dt=>rig?.step(dt),
      attach(){body.parent.add(group);rig?.attach()}}
  }catch(e){dispose();throw e}
}

// Build off stage. A slow response may never overwrite a later choice or reset.
export async function dressActor(actor,recipe){
  const ticket=actor.fitTicket=(actor.fitTicket??0)+1;
  let next;
  if(recipe.strands||Object.keys(recipe.wardrobe??{}).length){
    const response=await fetch('/api/dressing/fit',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({recipe})});
    if(!response.ok)throw Error((await response.json()).error||'试穿失败');
    const packet=await response.arrayBuffer();
    if(ticket!==actor.fitTicket)return false;
    next=await assemble(actor,packet)
  }
  if(ticket!==actor.fitTicket){next?.dispose();return false}
  actor.dressing?.dispose();
  actor.dressing=next;
  next?.attach();
  return true
}
