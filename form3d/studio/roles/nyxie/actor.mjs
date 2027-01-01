import {TextureLoader} from 'three';
import {Nyxie} from './nyxie.mjs';
import {install} from './player11.mjs';
import {installActing,loadContacts} from './reactionRig14.mjs';
import {extend} from '../../shelf.mjs';

// Download managers can intercept even headless localhost requests ending in .bin.
function fetchAsset(name,root=''){
  return fetch(root+(name.endsWith('.bin')?'/api/actor-data/'+name.slice(0,-4):'/'+name))
}
async function asset(name,mode='json'){
  const res=await fetchAsset(name);
  if(!res.ok)throw Error('不能载入 '+name);
  return res[mode]()
}
// The selected neutral surface uses the original expression deltas, UVs and weights.
async function neutralSurface(actor,root){
  if(actor.data.look?.id!=='Fusion02'||actor.parts.Face?.geometry.attributes.position.count!==87012)return;
  const response=await fetchAsset('face-fair.bin',root);
  if(response.status===204||response.status===404)return;
  if(!response.ok)throw Error('无法读取夜希曲面数据');
  const buf=await response.arrayBuffer(),ids=new Uint32Array(buf),v=new Float32Array(buf);
  if(new TextDecoder().decode(new Uint8Array(buf,0,8))!=='NXFAIR01')throw Error('夜希曲面数据格式错误');
  let j=2;
  for(const part of ['Face','Eyes','Lids']){
    const {position,normal}=actor.parts[part].geometry.attributes;
    const count=ids[j++],n=ids[j++],offset=j+n;
    if(count!==position.count||n>count||offset+6*n>ids.length)throw Error('夜希曲面版本不匹配 '+part);
    for(let i=0;i<n;i++){
      const vertex=ids[j+i],k=offset+6*i;
      if(vertex>=count)throw Error('夜希曲面顶点无效');
      position.setXYZ(vertex,v[k],v[k+1],v[k+2]);
      normal.setXYZ(vertex,v[k+3],v[k+4],v[k+5]);
    }
    j=offset+6*n;
    position.needsUpdate=normal.needsUpdate=true;
  }
  actor.neutralSurface='Eyes06 Fair';
}
async function solver(key){
  try{return await WebAssembly.compile(await asset('roles/nyxie/'+key+'.wasm','arrayBuffer'))}
  catch(err){
    console.warn(key+' 加速模块不可用，沿用原计算方式',err);
    return null
  }
}
export async function loadActor(progress,root='',inspectSource,captureOnly=false){
  // Start the small kernels alongside the GLB, sharing the server's in-flight
  // revision check. The live page drives idle directly, without a gesture reel.
  const [actor,library,sheen,seams,eyes,gestures]=await Promise.all([
    Nyxie.load(root+'/actor.glb',progress,inspectSource,captureOnly),
    asset('expressions.json'),new TextureLoader().loadAsync('/sheen.png'),
    solver('nyxieSeams18'),solver('nyxieEyeContact'),
    captureOnly?null:Promise.all([asset('gestures11.json'),asset('gestures11.bin','arrayBuffer')]),
    loadContacts(asset)
  ]);
  actor.liveFit?.restore();
  if(!actor.data.wardrobe){
    const profile=await asset('roles/nyxie/profile.json');
    const legacy=profile.compatibility;
    actor.legacyPanels={...legacy,facing:{...legacy.facing,count:legacy.counts.Coat}};
  }
  await neutralSurface(actor,root);
  // Compiled solvers belong to the presenter. Leave the original per-model
  // kernel and its registered path intact for previous rigs and rollback.
  if(actor.data.look?.hairControls?.length){
    actor.seamSolver=seams;
    actor.eyeSolver=eyes;
  }
  if(gestures){
    const [index,tracks]=gestures;
    extend(library,index);install(actor,index,tracks);
  }
  installActing(actor,captureOnly);
  return {actor,library,sheen}
}
