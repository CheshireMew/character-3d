import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
import {Playback} from './motion/playback.mjs';
export {expressionLayer} from './motion/playback.mjs';
import {stage} from './stage.mjs';
import {readPixels} from './pixels.mjs';


// Only whole, explicitly named prop/effect meshes can be switched off.
// Keep the attachment bone, animation and physics alive when doing so.
export function appearance(scene){
  const roles=scene.userData.form3d?.roles??{},groups=new Map(),outlines=[];
  const objects=new Map();
  scene.traverse(mesh=>{
    if(!mesh.isMesh)return;
    objects.set(mesh.userData.name??mesh.name,mesh);
    // VRM outlines are separate materials in the same draw group.
    if(Array.isArray(mesh.material))return;
    const style=mesh.material?.userData?.form3dOutline;
    if(!style||!(style.width_mm>0))return;
    const copy=mesh.clone(false);
    copy.name='';copy.userData={};copy.position.set(0,0,0);copy.quaternion.identity();copy.scale.setScalar(1);
    copy.updateMatrix();copy.morphTargetInfluences=mesh.morphTargetInfluences;
    copy.material=new T.MeshBasicMaterial({side:T.BackSide,color:style.color,toneMapped:false});
    copy.material.onBeforeCompile=shader=>{
      shader.uniforms.edgeMeters={value:style.width_mm*.001};
      shader.vertexShader='uniform float edgeMeters;\n'+shader.vertexShader.replace(
        '#include <begin_vertex>','#include <begin_vertex>\ntransformed += edgeMeters * normalize(normal);');
    };
    outlines.push([mesh,copy])
  });
  for(const [mesh,copy] of outlines)mesh.add(copy);
  for(const [key,r] of Object.entries(roles)){
    if(!['prop','effect'].includes(r.use))continue;
    if(r.parts.every(p=>typeof p==='string'&&objects.has(p)))groups.set(key,r.parts.map(n=>objects.get(n)))
  }
  const initial=new Map([...groups.values()].flat().map(mesh=>[mesh,mesh.visible]));
  return {
    apply(hidden=[],edges=true){
      if(!Array.isArray(hidden)||hidden.some(key=>!groups.has(key)))throw Error('只能隐藏完整的道具或特效组');
      for(const [mesh,value] of initial)mesh.visible=value;
      for(const key of hidden)for(const mesh of groups.get(key))mesh.visible=false;
      for(const [,copy] of outlines)copy.visible=edges
    },
    dispose(){for(const [mesh,copy] of outlines){mesh.remove(copy);copy.material.dispose()}}
  }
}

// The GLB keeps editable lock names. Batch only rigid/local skin meshes from
// our own generator. Morph targets, accessories and other scenes stay intact.
export function batchLocks(asset){
  const {scene,parser}=asset,doc=parser?.json,info=scene.userData.form3d;
  const batches=new Map(),created=[];
  if(doc?.asset.generator==='Form3D'&&info?.controls&&!scene.userData.form3dRevision&&!scene.userData.form3dLiveFit){
    const excluded=new Set(Object.values(info.roles).filter(r=>['prop','effect'].includes(r.use))
      .flatMap(r=>r.parts.map(x=>x.part??x)));
    for(const obj of scene.children){
      const index=parser.associations.get(obj)?.nodes,node=doc.nodes[index];
      if(!obj.isMesh||obj.children.length||obj.morphTargetInfluences||!node||excluded.has(node.name))continue;
      const part=info.controls[node.name];
      if(!['hair','parted','locks'].includes(part?.kind)||obj.material.transparent||Array.isArray(obj.material))continue;
      if(doc.animations?.some(a=>a.channels.some(c=>c.target.node===index)))continue;
      const primitive=doc.meshes[node.mesh].primitives[0];
      const {name,...material}=doc.materials[primitive.material];
      obj.updateMatrix();
      const key=JSON.stringify([part.collection,material,node.skin,obj.matrix.elements,obj.bindMatrix?.elements,
        Object.keys(primitive.attributes).sort(),obj.material.vertexColors]);
      if(!batches.has(key))batches.set(key,[]);
      batches.get(key).push([obj,node.name]);
    }
    for(const items of batches.values()){
      if(items.length<2)continue;
      const geometry=mergeGeometries(items.map(([m])=>m.geometry));
      if(!geometry)continue;
      const combined=items[0][0].clone(false);
      combined.geometry=geometry;combined.name='';combined.boundingBox=null;combined.boundingSphere=null;
      let first=0;
      const ranges=items.map(([mesh,part])=>{
        const start=first;first+=mesh.geometry.index.count/3;
        scene.remove(mesh);return {part,start,end:first}
      });
      combined.userData={form3dParts:ranges};scene.add(combined);created.push({combined,items})
    }
  }
  return {
    batches:created.map(({combined})=>combined),
    dispose(){
      for(const {combined,items} of created){
        scene.remove(combined);combined.geometry.dispose();
        for(const [mesh] of items)scene.add(mesh)
      }
    }
  }
}

export function sourceTriangle(mesh,triangle){
  const ranges=mesh.userData.form3dParts;
  if(!ranges)return {part:mesh.userData.name??mesh.name,triangle};
  const hit=ranges.find(r=>r.start<=triangle&&triangle<r.end);
  if(!hit)throw Error('播放三角面越界');
  return {part:hit.part,triangle:triangle-hit.start}
}

export class NativeStage {
  static async open(canvas,width,height,progress,fit,mapping){
    const data=await new T.FileLoader().setResponseType('arraybuffer').loadAsync('/actor.glb',progress);
    const length=new DataView(data).getUint32(12,true);
    const loader=new GLTFLoader();
    if(new TextDecoder().decode(new Uint8Array(data,20,length)).includes('"VRMC_vrm"')){
      const {VRMLoaderPlugin}=await import('/three-vrm.mjs');
      loader.register(parser=>new VRMLoaderPlugin(parser))
    }
    const asset=await loader.parseAsync(data,'/');
    return new NativeStage(asset,canvas,width,height,fit,mapping)
  }
  constructor(asset,canvas,w,h,fit,mapping={}){
    this.id='native';this.options={yaw:0,pitch:0,zoom:1};this.time=0;
    Object.assign(this,stage(asset,w,h,canvas));
    this.gl=this.renderer.getContext();
    this.asset=asset;
    if(fit)asset.scene.userData.form3dLiveFit=fit;
    this.locks=batchLocks(asset);
    const params=new URLSearchParams(globalThis.location?.search);
    const mode=mapping.mode??params.get('contacts');
    const mapped=mapping.contacts??asset.scene.userData.form3dContacts;
    const contacts=mode==='off'?false:mode?{...mapped,enabled:true,mode}:mapped;
    this.player=new Playback(asset,undefined,{motion:params.get('motion')!=='off',contacts,ground:mapping.ground,readHeld:false});
    if(this.player.travel&&params.get('ground')==='in-place')this.player.travel.enabled=false;
    if(this.player.vrm){
      // MToon uses irradiance directly. The glTF material lighting blows out
      // skin and erases the eyebrow shading on light-coloured VRM materials.
      for(const light of this.scene.children)if(light.isLight)light.intensity*=.51
    }
    this.liveFit=this.player.fit;
    if(params.get('fit')==='off')this.liveFit?.setEnabled(false);
    this.appearance=appearance(asset.scene);
    this.clips=asset.animations;
    const box=new T.Box3().setFromObject(asset.scene,true);
    if(box.isEmpty())throw Error('播放版没有可见几何体');
    this.center=box.getCenter(new T.Vector3());this.extent=box.getSize(new T.Vector3());
    this.radius=Math.max(this.extent.length()/2,.00001);
    this.size(w,h);this.select(this.clips.length?0:-1)
  }
  select(value){
    let i=/^-?\d+$/.test(String(value))?Number(value):this.clips.findIndex(c=>c.name===value);
    if(i<0&&String(value)!=='-1'||i>=this.clips.length)throw Error('不存在此动作 '+value);
    this.player.select(this.clips[i]);
    this.index=i;this.duration=this.clips[i]?.duration||3;
    this.time=0
  }
  size(w,h){this.width=w;this.height=h;this.renderer.setSize(w,h,false)}
  draw(seconds,more={}){
    if(this.timing)this.timing.motionStart=performance.now();
    this.time=seconds;
    const pending=this.player.frame(seconds,{realtime:more.realtime,expressions:more.expressions??this.options.expressions,pose:more.pose??this.options.pose});
    const finish=()=>this.finishDraw(seconds,more);
    return pending?.then?pending.then(finish):finish()
  }
  finishDraw(seconds,more){
    this.appearance.apply(more.hide??this.options.hide,more.outlines??this.options.outlines);
    if(this.timing)this.timing.motionEnd=performance.now();
    const {yaw,pitch,zoom}={...this.options,...more};
    if(![yaw,pitch,zoom].every(Number.isFinite)||zoom<=0)throw Error('镜头参数错误');
    const ar=this.width/this.height,d=this.radius,cam=this.camera;
    const half=0.58*Math.max(this.extent.y,Math.hypot(this.extent.x,this.extent.z)/ar,d*.5)/zoom;
    Object.assign(cam,{left:-ar*half,right:ar*half,top:half,bottom:-half,near:.01*d,far:10*d});
    const center=this.center.clone(),walk=this.player.travel?.current;
    if(walk&&(more.follow??this.options.follow??true)){
      // Track the long-term stride only after it leaves the framing margin.
      // Never subtract travel from the actor or follow individual hip swings.
      const [x,z]=walk.cycleXZmm;
      const drift=new T.Vector3(x,0,z).multiplyScalar(seconds/walk.duration/1000);
      this.asset.scene.updateWorldMatrix(true,false);
      drift.applyMatrix3(new T.Matrix3().setFromMatrix4(this.asset.scene.matrixWorld));
      const length=drift.length(),margin=Math.min(ar*half*.22,d*.35);
      if(length>margin)center.addScaledVector(drift,1-margin/length)
    }
    cam.position.setFromSphericalCoords(4*d,(90-pitch)*Math.PI/180,yaw*Math.PI/180).add(center);
    cam.lookAt(center);cam.updateProjectionMatrix();
    if(this.timing)this.timing.submit=this.timing.ready=performance.now();
    if(!more.simulationOnly)this.renderer.render(this.scene,cam);
    if(this.gl.isContextLost())throw Error('WebGL 上下文丢失')
  }
  pixels(out){return readPixels(this,out)}
  dispose(){this.player.dispose();this.appearance.dispose();this.locks.dispose();this.renderer.dispose()}
}
