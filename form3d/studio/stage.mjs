import * as T from 'three';
export function stage(p,w,h,canvas){
 const renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true,powerPreference:'high-performance'});
 renderer.setSize(w,h,false);renderer.setClearColor(0xffffff,canvas?0:1);
 const scene=new T.Scene();
 scene.add(p.scene);
 scene.add(new T.HemisphereLight(0xfff9ff,0xe9def7,1.67));
 function light(x,y,z,color,value){
   const l=new T.DirectionalLight(color,value);l.position.set(x,y,z);scene.add(l)
 }
 light(-3,4,5,0xfff6f5,1.37);light(3,1,3,0xe5ebff,.66);light(1,2,-4,0xe4d9ff,1.44);
 const camera=new T.OrthographicCamera(-.96*w/h,.96*w/h,.96,-.96,.02,20);
 camera.position.set(0,.876,4);camera.lookAt(0,.876,.05);
 return {renderer,scene,camera}
}

