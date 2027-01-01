// Derive absolute offsets once, using only the original clip. The active mixer
// remains untouched; a seek, a dropped frame and a normal tick use the same path.
import {AnimationMixer,LoopOnce,Matrix4,Vector3} from 'three';
import {walkTravel,lowestPatch} from './inspection.mjs';

const sides=['L','R'],vec=new Vector3();
const walkName=/walk|locomotion|gait|步行|行走|走路|步态|歩き/i;
const finite=v=>Array.isArray(v)&&v.length===3&&v.every(Number.isFinite);
const isAncestor=(a,b)=>{for(let n=b;n;n=n.parent)if(n===a)return true;return false};
function byName(root,name){
  const matches=[];
  root.traverse(n=>{if(n.name===name)matches.push(n)});
  if(matches.length!==1)throw Error('找不到唯一的地面动作节点 '+name);
  return matches[0]
}
function foot(asset,side,config){
  const long=side==='L'?'left':'right';
  const name=typeof config==='string'?config:config?.bone;
  if(name)return byName(asset.scene,name);
  const vrm=asset.userData?.vrm?.humanoid;
  const n=vrm?.getNormalizedBoneNode(long+'Foot');
  if(n)return n;
  const matches=[];
  asset.scene.traverse(node=>{
    const id=node.name.toLowerCase().replace(/^mixamorig/,'').replace(/[.:_ -]/g,'');
    if([long+'foot','foot'+long,'foot'+side.toLowerCase(),side.toLowerCase()+'foot',
        long+'ankle','ankle'+side.toLowerCase(),side==='L'?'左足':'右足'].includes(id))matches.push(node)
  });
  return matches.length===1?matches[0]:null
}
function points(cfg){
  return ['heelMM','toeMM'].map(k=>{
    const p=cfg?.[k]??[0,0,0];
    if(!finite(p))throw Error('鞋底偏移需为三个毫米数值');
    return new Vector3(...p).multiplyScalar(.001)
  })
}
export class GroundMotion {
  static from(asset,{nyxie,ground=asset.scene.userData.form3dGround}={}){
    if(ground===false||ground?.enabled===false)return null;
    const q=ground??{},scene=asset.scene;
    if(q.clips&&!Array.isArray(q.clips))throw Error('form3dGround.clips 需要动作名数组');
    const selected=(asset.animations??[]).filter(clip=>q.clips?q.clips.includes(clip.name):walkName.test(clip.name));
    if(q.clips?.some(k=>!selected.some(c=>c.name===k)))throw Error('找不到指定的行走动作');
    if(!selected.length)return null;
    const feet=sides.map(k=>nyxie?.rig['Foot_'+k]??foot(asset,k,q.feet?.[k]));
    if(feet.some(f=>!f)){
      if(ground)throw Error('需要指定左右脚踝节点 form3dGround.feet');
      return null
    }
    let root=nyxie?.rig.Root??(q.root?byName(scene,q.root):feet[0].parent);
    if(!q.root&&!nyxie)while(root&&!isAncestor(root,feet[1]))root=root.parent;
    if(!root||feet[0]===feet[1]||feet.some(f=>!isAncestor(root,f)))throw Error('根节点必须包含左右脚');
    return new GroundMotion(scene,root,feet,selected,q,nyxie)
  }
  constructor(scene,root,feet,clips,q,nyxie){
    this.scene=scene;this.root=root;this.feet=feet;this.paths=new Map();
    this.offset=new Vector3();this.before=new Vector3();this.enabled=true;this.applied=false;
    const pads=sides.map(k=>points(q.feet?.[k]));
    const ground=nyxie?lowestPatch(nyxie):null;
    const fps=q.fps??(nyxie?24:60),band=q.bandMM??2.5;
    if(!Number.isFinite(fps)||fps<=0||fps>240||!Number.isFinite(band)||band<=0||
       (q.floorMM!=null&&!Number.isFinite(q.floorMM)))throw Error('无效的步态采样率或高度');
    const mixer=new AnimationMixer(scene);
    try{
      for(const clip of clips){
        if(!(clip.duration>0))continue;
        const action=mixer.clipAction(clip).setLoop(LoopOnce,1);
        action.clampWhenFinished=true;action.reset().play();action.paused=true;
        const n=Math.max(2,Math.ceil(clip.duration*fps-1e-5)),samples=[],level=[Infinity,Infinity];
        const start=new Vector3(),net=new Vector3(),inverse=new Matrix4();
        // In model space, so metres and axes stay consistent under host transforms.
        scene.updateWorldMatrix(true,false);
        inverse.copy(scene.matrixWorld).invert();
        for(let i=0;i<=n;i++){
          nyxie?.before();
          action.time=clip.duration*i/n;mixer.update(0);scene.updateMatrixWorld(true);
          if(nyxie?.collision)nyxie.contacts.solve();
          net.setFromMatrixPosition(root.matrixWorld).applyMatrix4(inverse);
          if(!i)start.copy(net);
          if(ground)nyxie.skin.sync();
          const low=ground?.(),pose={};
          for(const [j,side] of sides.entries()){
            const m=new Matrix4().multiplyMatrices(inverse,feet[j].matrixWorld);
            const [heelMM,toeMM]=low?[low[side+'Heel'],low[side+'Toe']]:
              pads[j].map(p=>vec.copy(p).applyMatrix4(m).y*1000);
            level[j]=Math.min(level[j],Math.max(heelMM,toeMM));
            pose[side]={heelMM,toeMM,x:m.elements[12],z:m.elements[14]}
          }
          samples.push(pose)
        }
        for(const row of samples)for(const [j,k] of sides.entries()){
          const h=q.floorMM??(nyxie?0:level[j]);
          row[k].heelMM-=h;row[k].toeMM-=h
        }
        const path=walkTravel(samples,band);
        if(!path&&q.clips)throw Error('没有连续着地样本 '+clip.name);
        if(path){
          net.sub(start);
          const last=path.offsetsXZmm.at(-1);
          Object.assign(path,{clip:clip.name,root:root.name,duration:clip.duration,
            cycleXZmm:[net.x*1000+last[0],net.z*1000+last[1]],bandMM:band});
          this.paths.set(clip,path)
        }
        nyxie?.before();action.stop()
      }
    }finally{
      nyxie?.before();mixer.stopAllAction();mixer.uncacheRoot(scene);scene.updateMatrixWorld(true);
      if(ground)nyxie.skin.sync()
    }
  }
  restore(){
    if(this.applied)this.root.position.copy(this.before);
    this.applied=false;this.offset.set(0,0,0);this.current=null
  }
  apply(clip,seconds,cycles=0){
    this.restore();
    const p=this.paths.get(clip);
    if(!p||!this.enabled)return;
    const frames=p.offsetsXZmm;
    const f=Math.max(0,Math.min(1,seconds/p.duration))*(frames.length-1);
    const i=Math.floor(f),l=frames[i],r=frames[Math.min(i+1,frames.length-1)];
    const delta=k=>(l[k]+(r[k]-l[k])*(f-i)+cycles*p.cycleXZmm[k])*.001;
    this.offset.set(delta(0),0,delta(1));
    this.before.copy(this.root.position);
    this.root.updateWorldMatrix(true,false);
    const local=new Matrix4();
    if(this.root.parent)local.copy(this.root.parent.matrixWorld).invert();
    local.multiply(this.scene.matrixWorld);local.setPosition(0,0,0);
    this.root.position.add(vec.copy(this.offset).applyMatrix4(local));
    this.root.updateMatrixWorld(true);this.applied=true;this.current=p
  }
}
