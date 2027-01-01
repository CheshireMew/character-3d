import * as T from 'three';
import {finishMaterial} from './finish.mjs';
export function setupLighting(scene,root){
 const rig=root.userData?.form3d?.lighting??{};
 root.traverse(o=>{
   if(o.isMesh) for(const m of [o.material].flat())finishMaterial(m);
 });
 scene.add(new T.HemisphereLight(0xfff9ff,0xe9def7,1.67));
 function light(slot,direction,color,value){
   const cfg=rig[slot]??{};
   const l=new T.DirectionalLight(cfg.color??color,cfg.intensity??value);
   l.position.fromArray(cfg.direction??direction);scene.add(l)
 }
 light('key',[-3,4,5],0xfff6f5,1.37);
 light('fill',[3,1,3],0xe5ebff,.66);
 light('rim',[1,2,-4],0xe4d9ff,1.44);
}
export function stage(p,w,h,canvas){
 const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true,powerPreference:'high-performance'});
 renderer.setSize(w,h,false);renderer.setClearColor(0xffffff,canvas?0:1);
 const scene=new T.Scene();
 scene.add(p.scene);
 setupLighting(scene,p.scene);
 const camera=new T.OrthographicCamera(-.96*w/h,.96*w/h,.96,-.96,.02,20);
 camera.position.set(0,.876,4);camera.lookAt(0,.876,.05);
 return {renderer,scene,camera}
}

