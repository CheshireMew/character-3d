import * as T from 'three';
import {smooth} from './reactions14.mjs';
import { v } from './reactionMath.mjs';
import { garmentShader } from './garmentShader.mjs';
import {stanceId} from './stance.mjs';
import {skirtShader} from './skirt.mjs';

// Where the two panels were separately skinned, match their bind-space
// weights too. The lining is the reference used to fit the fold shapes.
// Keep all UV, tangent, normal and material splits on the original vertices.
function stitchWeights(panels,welded){
  const revert=[];
  for(const key of ['skinIndex','skinWeight']){
    const raw=panels.map(g=>g.getAttribute(key)),lookup=new Map();
    for(let n=0;n<2;n++)for(let i=0;i<welded[n].length;i++)lookup.set(welded[n][i],n*65536+i);
    for(const [n,g] of panels.entries()){
      const src=raw[n];let copy;
      for(let i=0;i<welded[n].length;i++){
        const at=lookup.get(welded[n][i]),ref=raw[at>>16],j=at&65535;
        if(ref===src&&i===j)continue;
        for(let k=0;k<4;k++){
          const v=ref.getComponent(j,k);
          if(v===src.getComponent(i,k))continue;
          if(!copy)copy=src.clone();
          copy.setComponent(i,k,v)
        }
      }
      if(copy){g.setAttribute(key,copy);revert.push(()=>g.setAttribute(key,src))}
    }
  }
  return ()=>revert.forEach(f=>f())
}
// Both panels share a correction for each welded point, including UV splits.
// Each row stores the welded ID and three signed XYZ offsets in micrometres.
// The basis is evaluated after posing, in the character's horizontal frame.
// Build the two one-ring neighbourhoods around each vulnerable pair. UV
// splits have already been merged into the same node here. Adjacent pieces
// sharing a node form the actual seam, so their contact is intentional.
function seamPairs(panels,ids){
  const seeds=new Uint16Array(seamSeeds);
  const lookup=panels.map((g,n)=>{
    const adj=new Map();
    const key=new Set();
    for(let i=n*3;i<seeds.length;i+=6)
      for(let k=0;k<3;k++)key.add(seeds[i+k]);
    for(let k=0;k<g.index.count;k+=3){
      const a=ids[n][g.index.getX(k)],b=ids[n][g.index.getX(k+1)],c=ids[n][g.index.getX(k+2)];
      if(!key.has(a)&&!key.has(b)&&!key.has(c))continue;
      const face=[a,b,c];
      for(const id of face)if(key.has(id)){
        if(!adj.has(id))adj.set(id,[]);
        adj.get(id).push(face)
      }
    }
    return adj
  });
  const edges=new Map(),out=[];
  const add=(a,b)=>{
    if(b.includes(a[0])||b.includes(a[1])||b.includes(a[2]))return;
    const key=a[0]*4294967296+a[1]*65536+a[2];
    const other=b[0]*4294967296+b[1]*65536+b[2];
    if(!edges.has(key))edges.set(key,new Set());
    const e=edges.get(key);
    if(e.has(other))return;
    e.add(other);out.push([...a,...b])
  };
  for(let i=0;i<seeds.length;i+=6)add(seeds.subarray(i,i+3),seeds.subarray(i+3,i+6));
  const start=out.length;
  for(let i=0;i<seeds.length;i+=6){
    const near=lookup.map((adj,n)=>{
      const j=i+3*n;
      return new Set([...adj.get(seeds[j]),...adj.get(seeds[j+1]),...adj.get(seeds[j+2])])
    });
    for(const a of near[0])for(const b of near[1])add(a,b)
  }
  const extra=out.splice(start);
  extra.sort((a,b)=>{
    for(let k=0;k<6;k++)if(a[k]!==b[k])return a[k]-b[k];
    return 0
  });
  return out.concat(extra)
}
// Per-vertex corrections follow this role's exact vertex order. Share the
// buffers across takes. The WASM source is nyxieSeams18.cpp.
let foldOffsets,seamSeeds,seamKernel;
export async function loadContacts(load){
  [foldOffsets,seamSeeds,seamKernel]=await Promise.all(['foldOffsets','seamSeeds','seamKernel'].map(
    name=>load(name+'.bin','arrayBuffer')));
}
function seamMotion(actor,panels,welded,free,table,uniforms,compatible){
  const fields=panels.map(g=>{
    const attr=new T.BufferAttribute(new Float32Array(3*g.attributes.position.count),3);
    attr.setUsage(T.DynamicDrawUsage);g.setAttribute('nxPin',attr);
    return attr
  });
  if(!compatible)return ()=>{};
  const links=seamPairs(panels,welded);
  const slot=new Map();
  for(const row of links)for(const id of row)if(!slot.has(id))slot.set(id,slot.size);
  const kernel=actor.seamSolver??new WebAssembly.Module(seamKernel);
  const {memory,channel,solve}=new WebAssembly.Instance(kernel,{env:{sin:Math.sin}}).exports;
  if(slot.size>12000||links.length>200000)throw Error('Seam mesh exceeds contact capacity');
  const state=new Float32Array(memory.buffer,channel(0),11264+19);
  const inputs=new Float32Array(memory.buffer,channel(1),slot.size*21);
  const pairs=new Uint16Array(memory.buffer,channel(2),links.length*6);
  const delta=new Float32Array(memory.buffer,channel(3),slot.size*3);
  const visited=new Set();
  for(let i=0;i<links.length;i++)
    for(let j=0;j<6;j++)pairs[i*6+j]=slot.get(links[i][j]);
  const scatter=panels.map((g,n)=>{
    const attrs=g.attributes,refs=[],ids=welded[n];
    for(let i=0;i<ids.length;i++){
      const id=ids[i],j=slot.get(id);
      if(j===undefined)continue;
      refs.push(i*3,j*3);
      if(visited.has(id))continue;
      visited.add(id);
      const at=j*21;
      for(let k=0;k<3;k++)inputs[at+k]=attrs.position.getComponent(i,k);
      inputs[at+3]=n===0?free[i]:0;
      for(let k=0;k<4;k++){
        inputs[at+4+k]=attrs.skinIndex.getComponent(i,k);
        inputs[at+8+k]=attrs.skinWeight.getComponent(i,k)
      }
      inputs.set(table.subarray(id*9,id*9+9),at+12)
    }
    return new Int32Array(refs)
  });
  const joints=['Hips','Spine','Foot_L'].map(s=>actor.rig[s].userData.nxIndex);
  const controls=[uniforms.nxKnee,uniforms.nxOther,uniforms.nxRetreat,uniforms.nxPelvis,uniforms.nxReact];
  const num=slot.size,count=links.length;
  const job=actor.schedule?.bind({kernel,bindings:[[1,inputs],[2,pairs]],args:[num,count]});
  function commit(delta){
    for(let n=0;n<fields.length;n++){
      const refs=scatter[n],d=fields[n].array;
      for(let j=0;j<refs.length;j+=2){
        const i=refs[j],k=refs[j+1];
        d[i]=delta[k];d[i+1]=delta[k+1];d[i+2]=delta[k+2]
      }
      fields[n].needsUpdate=true
    }
  }
  // Local diagnostic playback uses the same solver. Count visits across
  // relaxation passes separately from any remaining intersection.
  const local=()=>{
    const corrections=solve(num,count);
    if(corrections<0)throw Error('裙衬接缝计算超过容量');
    if(actor.inspectSeams)actor.inspectSeams({constraints:count,corrections,delta});
    commit(delta);
    return delta
  };
  return jobs=>{
    // The seam kernel only consumes the original body rig. Hair joints follow
    // that prefix in the GPU palette and are never referenced by skirt seams.
    const bones=actor.skin.texture.image.data.subarray(0,actor.bones.length*8);
    if(bones.length>11264)return;
    state.set(bones);
    for(let k=0;k<5;k++)controls[k].value.toArray(state,11264+k*3);
    state.set(joints,11280);
    if(jobs)jobs.submit(job,state,delta.length,commit,local);
    else local()
  }
}
function trainSeam(actor,uniforms){
  const parts=actor.parts;
  const outer=parts.Train.geometry,inner=parts.Lining.geometry;
  const keys=new Map();
  const welded=[outer,inner].map(g=>{
    const p=g.attributes.position,ids=new Uint32Array(p.count);
    for(let i=0;i<p.count;i++){
      const xyz=p.getX(i)+','+p.getY(i)+','+p.getZ(i);
      if(!keys.has(xyz))keys.set(xyz,keys.size);
      ids[i]=keys.get(xyz)
    }
    return ids
  });
  const lining=new Set(welded[1]);
  const free=Uint8Array.from(welded[0],id=>lining.has(id)?0:1);
  outer.setAttribute('nxShell',new T.BufferAttribute(free,1));
  const table=new Float32Array(keys.size*9);
  const panels=actor.data.wardrobe;
  const compatible=panels ?
    keys.size===panels.seams&&[outer,inner].every((g,n)=>{
      const tag=g.attributes._nxseam;
      return tag&&tag.count===welded[n].length&&welded[n].every((value,i)=>tag.getX(i)===value)
    }) :
    keys.size===actor.legacyPanels?.seams&&welded[0].length===actor.legacyPanels.counts.Train&&
      welded[1].length===actor.legacyPanels.counts.Lining;
  if(!compatible)throw Error('长裙内外层已改变，请重新生成折痕和接缝数据');
  {
    const rows=new Int16Array(foldOffsets);
    for(let i=0;i<rows.length;i+=10){
      const at=(rows[i]&65535)*9;
      for(let j=0;j<9;j++)table[at+j]=rows[i+j+1]*1e-6
    }
  }
  for(const [n,g] of [outer,inner].entries()){
    const ids=welded[n],d=new Float32Array(ids.length*9);
    for(let i=0;i<ids.length;i++)
      for(let j=0;j<9;j++)d[i*9+j]=table[ids[i]*9+j];
    const buf=new T.InterleavedBuffer(d,9);
    for(const [slot,name] of ['nxRest','nxStride','nxFold'].entries())
      g.setAttribute(name,new T.InterleavedBufferAttribute(buf,3,slot*3))
  }
  const restore=compatible?stitchWeights([outer,inner],welded):()=>{};
  const sync=seamMotion(actor,[outer,inner],welded,free,table,uniforms,compatible);
  return {sync,restore}
}
export function stageLayers(actor,uniforms,inner,captureOnly=false){
  // Independent hems share the waist rig, not the legacy welded hem or
  // the index-based crease corrections baked for that cut.
  const freeHem=actor.data.wardrobe?.hem==='independent';
  const syncLining=freeHem?null:trainSeam(actor,uniforms);
  const surface=actor.cloth.skirt?.surface();
  const layers18=garmentShader(actor.rig);
  const standing=[];
  const sewn=actor.sewnOutfit;
  const fitted=sewn?[
    ['ElbowJoin',8,'suitClear'],['ElbowFacing',8,'suitClear'],['BackFacing',12,'dressSkirt'],
    ...['WaistStud45','WaistChain45','BackMoon45','BackChain45','BackGem45'].map(k=>[k,15,'suitClear'])
  ]:[];
  for(const [name,index,func] of [
    ...fitted,
    ['Inner',0,'fitLining'],['Cuffs',10,'fitCuff'],
    ['ShortSkirt',11,'dressSkirt'],['Ruffles',12,'dressSkirt'],['Train',13,'dressSkirt'],['Lining',14,'dressSkirt'],
    ['Chiffon',9,'suitClear'],['Coat',7,'suitClear'],['Lace',8,'suitClear'],
    ['Details',15,'suitClear'],['Hosiery',6,'suitClear'],['Shoes',16,'suitClear']
  ]){
    // The inner wrist band, three ruffles and return share their authored skin bind.
    if(sewn&&(index===10||index===0))continue;
    const obj=name==='Inner'?inner:actor.parts[name],mat=obj.material,prev=mat.onBeforeCompile,key=mat.customProgramCacheKey();
    const atelierCollar=index===7 && actor.data.atelier?.hair==='HairFlow41';
    const fittedAnkles=index===6&&actor.data.stance===stanceId;
    const drape=surface&&index>=11&&index<=15;
    // suitClear reads bind-space position. On the separate fittings the
    // front/back blend is constant across the entire mesh. Keep the general
    // blend for combined parts and any future cut spanning the transition.
    if(index===15){
      const geometry=obj.geometry;
      if(!geometry.boundingBox)geometry.computeBoundingBox();
      const {min,max}=geometry.boundingBox;
      if(min.z>.1181)mat.defines.NX_FRONT_TRIM=1;
      else if(max.z<.0419)mat.defines.NX_BACK_TRIM=1;
      if(min.y>1.0151)mat.defines.NX_ABOVE_DRAPE=1;
    }
    if(captureOnly&&index>=11&&index<=15){
      mat.defines.NX_STANDING=1;
      standing.push(mat);
    }
    const layered=drape&&actor.cloth.skirt.layered;
    const independent=freeHem&&(index===13||index===14);
    mat.customProgramCacheKey=()=>key+'-wardrobe18-'+name+(atelierCollar?'-collar41':'')+(fittedAnkles?'-'+stanceId:'')+(sewn?'-sewn':'')+(independent?'-freeHem':'')+(layered?'-layered':'');
    mat.onBeforeCompile=(s,r)=>{
      prev.call(mat,s,r);
      Object.assign(s.uniforms,uniforms);
      const call=func+'('+index+',position,transformed'+(func!=='dressSkirt'?',nxArms[position.x>0.?1:0]':'')+')';
      const group=index===7?'(nxCapePanel>.5?0:1)':index===6||index===15?'int(nxTrim)':'0';
      const finish=[6,7,9,10,15].includes(index)&&!(sewn&&(index===15||index===9))?
        'transformed=finishTrim('+index+',position,transformed,nxArms[position.x>0.?1:0],'+group+');\n':'';
      const puff=sewn&&index===9;
      const fit=puff?'sewnPuff(position,transformed,nxArms[position.x>0.?1:0])':call;
      if(drape)s.uniforms.nxDrape={value:surface.map};
      s.vertexShader=(layered?'#define NX_LAYERED\n':'')+(independent?'#define NX_FREE_HEM\n':'')+(drape?'#define NX_DRAPE\n':'')+(puff?'#define NX_SEWN_PUFF\n':'')+(fittedAnkles?'#define NX_FITTED_ANKLES\n':'')+
        (atelierCollar?'#define NX_ATELIER_COLLAR\n':'')+
        (actor.data.look?.fittedCollar!==false?'#define NX_FITTED_COLLAR\n':'')+'#define NX_GROUP '+index+'\n'+s.vertexShader
        .replace('void main() {',(drape?skirtShader:'')+layers18+'\nvoid main() {')
        .replace('#include <project_vertex>','transformed='+fit+';\n'+finish+'#include <project_vertex>');
    }
  }
  return {
    sync(jobs){
      // In the idle upper-body rig lift is exactly zero. Promote once, before
      // drawing, if either knee approaches the -0.266 m threshold in dressSkirt.
      if(standing.length&&Math.max(uniforms.nxKnee.value.y,uniforms.nxOther.value.y)-uniforms.nxPelvis.value.y>-.267){
        for(const mat of standing){delete mat.defines.NX_STANDING;mat.needsUpdate=true}
        standing.length=0;
      }
      surface?.sync();syncLining?.sync(jobs)
    },
    restore(){surface?.dispose();syncLining?.restore()}
  }
}

// The two cuffs can slide back from the wrists. The hand and forearm
// are separate materials with different edge counts. Join their open
// loops with a narrow strip, carrying each edge's own weights and morphs.
export function wristSeams(actor){
  if(actor.sewnOutfit&&actor.data.look?.integratedFit?.wrists)
    return {sync(){},dispose(){}};
  const {Body,Hands}=actor.parts,rows=[],faces=[];
  function boundary(mesh,cuff=false){
    const g=mesh.geometry,p=g.attributes.position,idx=g.index;
    const ids=new Int32Array(p.count).fill(-1),points=new Map(),edges=new Set();
    for(let i=0;i<p.count;i++){
      if(cuff){
        const distance=.505*(Math.abs(p.getX(i))-.285)-.861*(p.getY(i)-.945)+.067*(p.getZ(i)-.051);
        if(distance<-.100||distance>-.038)continue;
      }else if(Math.abs(p.getX(i))<.247||p.getY(i)<.932||p.getY(i)>.985)continue;
      const key=p.getX(i)+','+p.getY(i)+','+p.getZ(i);
      if(!points.has(key))points.set(key,i);
      ids[i]=points.get(key)
    }
    for(let i=0;i<idx.count;i+=3)for(let k=0;k<3;k++){
      const a=ids[idx.getX(i+k)],b=ids[idx.getX(i+(k+1)%3)];
      if(a<0||b<0||a===b)continue;
      const key=Math.min(a,b)*p.count+Math.max(a,b);
      if(edges.has(key))edges.delete(key);else edges.add(key)
    }
    const rim=new Set();
    for(const edge of edges){rim.add(Math.floor(edge/p.count));rim.add(edge%p.count)}
    return [...rim].map(i=>({mesh,i,point:v().fromBufferAttribute(p,i)}))
  }
  // Gather the two open fabric edges onto the same wrist ring. A short
  // falloff into each panel preserves the folds and the loose wrist frill.
  for(const mesh of [actor.parts.Chiffon,actor.parts.Cuffs]){
    const rim=boundary(mesh,true),g=mesh.geometry,p=g.attributes.position;
    const weight=new Float32Array(p.count),point=v();
    for(let i=0;i<p.count;i++){
      point.fromBufferAttribute(p,i);
      if(point.y>1.045||point.y<.936)continue;
      let d=.024*.024;
      for(const r of rim)d=Math.min(d,point.distanceToSquared(r.point));
      weight[i]=1-smooth(Math.sqrt(d)/.024)
    }
    g.setAttribute('nxWristHem',new T.BufferAttribute(weight,1))
  }
  // The fabric still needs hem weights even when the wrist joins are
  // already part of the skinned body.
  const clearHems=()=>{
    for(const part of [actor.parts.Chiffon,actor.parts.Cuffs])part.geometry.deleteAttribute('nxWristHem');
  };
  if(actor.data.look?.integratedFit?.wrists)return {sync(){},dispose:clearHems};
  const rims=[Body,Hands].map(m=>boundary(m));
  for(const side of [-1,1]){
    const loops=rims.map(r=>r.filter(o=>o.point.x*side>0));
    const center=loops[0].reduce((c,o)=>c.add(o.point),v()).divideScalar(loops[0].length);
    const [arm,palm]=loops.map(loop=>{
      for(const o of loop){
        const q=o.point.clone().sub(center);
        o.angle=Math.atan2(q.z,side*q.x*.877+q.y*.48);
        o.index=rows.push(o)-1
      }
      return loop.sort((a,b)=>a.angle-b.angle)
    });
    const ring=(loop,i)=>loop[(i+loop.length)%loop.length].index;
    let i=0,j=0;
    while(i<arm.length||j<palm.length){
      const a=ring(arm,i-1),b=ring(palm,j-1);
      if((arm[i]?.angle??Infinity)<(palm[j]?.angle??Infinity))faces.push(a,b,arm[i++].index);
      else faces.push(a,b,palm[j++].index)
    }
  }
  const geo=new T.BufferGeometry(),src=Body.geometry;
  geo.setIndex(faces);
  for(const key of ['position','normal','skinIndex','skinWeight','uv','color']){
    const base=src.attributes[key];if(!base)continue;
    const att=new T.Float32BufferAttribute(new Float32Array(rows.length*base.itemSize),base.itemSize);
    for(const [j,{mesh,i}] of rows.entries()){
      const from=mesh.geometry.attributes[key],bodySample=key==='uv'||!from;
      for(let d=0;d<att.itemSize;d++)att.setComponent(j,d,bodySample?base.getComponent(rows[0].i,d):from.getComponent(i,d))
    }
    geo.setAttribute(key,att)
  }
  const controls=[];
  geo.morphTargetsRelative=true;geo.morphAttributes.position=[];
  for(const mesh of [Body,Hands])for(const [k,morph] of mesh.geometry.morphAttributes.position.entries()){
    const delta=new Float32Array(3*rows.length);
    for(const [j,r] of rows.entries())if(r.mesh===mesh)v().fromBufferAttribute(morph,r.i).toArray(delta,j*3);
    if(!delta.some(x=>x!==0))continue;
    controls.push([mesh,k]);geo.morphAttributes.position.push(new T.BufferAttribute(delta,3))
  }
  const mat=Body.material.clone(),compile=Body.material.onBeforeCompile.bind(Body.material);
  mat.side=T.DoubleSide;mat.customProgramCacheKey=()=> 'nx-wrist-17';
  mat.onBeforeCompile=(sh,r)=>{
    compile(sh,r);
    // The strip is almost planar. Use its interpolated skin normals on
    // both faces, even where a bent wrist reverses the winding.
    sh.fragmentShader=sh.fragmentShader.replace('#include <normal_fragment_begin>','#undef DOUBLE_SIDED\n#include <normal_fragment_begin>')
  };
  const seam=new T.SkinnedMesh(geo,mat);
  seam.name='NX_Wrists';seam.frustumCulled=false;seam.bind(Body.skeleton,Body.bindMatrix);
  Body.parent.add(seam);
  return {
    sync(){controls.forEach(([mesh,k],j)=>seam.morphTargetInfluences[j]=mesh.morphTargetInfluences[k])},
    dispose(){
      clearHems();
      seam.removeFromParent();geo.dispose();mat.dispose()
    }
  }
}
