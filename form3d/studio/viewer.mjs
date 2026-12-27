import * as T from 'three';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {stage} from './stage.mjs';
import {readPixels} from './pixels.mjs';

export class NativeStage {
  static async open(canvas,width,height,progress){
    const asset=await new GLTFLoader().loadAsync('/actor.glb',progress);
    return new NativeStage(asset,canvas,width,height)
  }
  constructor(asset,canvas,w,h){
    this.id='native';this.options={yaw:0,pitch:0,zoom:1};this.time=0;
    Object.assign(this,stage(asset,w,h,canvas));
    this.gl=this.renderer.getContext();
    this.asset=asset;
    this.mixer=new T.AnimationMixer(asset.scene);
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
    this.mixer.stopAllAction();
    if(i>=0)this.mixer.clipAction(this.clips[i]).reset().play();
    this.index=i;this.duration=this.clips[i]?.duration||3;
    this.time=0
  }
  size(w,h){this.width=w;this.height=h;this.renderer.setSize(w,h,false)}
  draw(seconds,more={}){
    this.time=seconds;this.mixer.setTime(seconds);
    const {yaw,pitch,zoom}={...this.options,...more};
    if(![yaw,pitch,zoom].every(Number.isFinite)||zoom<=0)throw Error('镜头参数错误');
    const ar=this.width/this.height,d=this.radius,cam=this.camera;
    const half=0.58*Math.max(this.extent.y,Math.hypot(this.extent.x,this.extent.z)/ar,d*.5)/zoom;
    Object.assign(cam,{left:-ar*half,right:ar*half,top:half,bottom:-half,near:.01*d,far:10*d});
    cam.position.setFromSphericalCoords(4*d,(90-pitch)*Math.PI/180,yaw*Math.PI/180).add(this.center);
    cam.lookAt(this.center);cam.updateProjectionMatrix();this.renderer.render(this.scene,cam);
    if(this.gl.isContextLost())throw Error('WebGL 上下文丢失')
  }
  pixels(out){return readPixels(this,out)}
  dispose(){this.mixer.stopAllAction();this.renderer.dispose()}
}
