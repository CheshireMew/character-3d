import {Scene,Skeleton,MeshBasicMaterial,MeshStandardMaterial} from 'three';

export const sourceLabels=Object.freeze({
  'head-clay':'去发头部灰模','head-base-color':'去发底色','head-glb':'去发原材质',
  clay:'整装灰模','base-color':'GLB 底色',glb:'GLB 原材质'
});
const head=new Set(['Face','Lids','Eyes','Mouth']);

// Capture GLTFLoader output before the actor fits clothes, replaces skinning,
// remaps the throat or installs view-dependent shaders. Only pose inputs are shared.
export function sourceViews(root,passes){
  const scene=new Scene(),rows=[],textures=new Map(),skeletons=new Map(),materials=new Set();
  const onlyHead=passes.every(k=>k.startsWith('head-'));
  root.traverse(m=>{
    if(!m.isMesh)return;
    const part=m.userData.nyxiePart;
    if(onlyHead&&!head.has(part))return;
    const plain=m.clone(false);
    plain.geometry=m.geometry.clone();
    plain.matrixAutoUpdate=false;
    plain.frustumCulled=false;
    if(m.isSkinnedMesh){
      const sk=m.skeleton;
      if(!skeletons.has(sk))
        skeletons.set(sk,new Skeleton([...sk.bones],sk.boneInverses.map(mat=>mat.clone())));
      plain.skeleton=skeletons.get(sk);
    }
    function material(src,pass){
      const {color,map,alphaMap,alphaTest,transparent,opacity,side,vertexColors,depthWrite}=src;
      const alpha={alphaTest,transparent,opacity,side,depthWrite};
      let mat;
      if(pass==='glb'||pass==='head-glb')mat=src.clone();
      else if(pass==='base-color'||pass==='head-base-color')mat=new MeshBasicMaterial({...alpha,color,map,alphaMap,vertexColors});
      else{
        const line=pass==='head-clay'&&(part==='Lids'||part==='Mouth');
        mat=new MeshStandardMaterial({...alpha,color:line?0x433947:0xbcbac1,roughness:1,
          alphaMap,map:alphaTest||transparent?map:null});
        // A cutout still needs its alpha. Discard only the colour of the texture.
        if(mat.map)mat.onBeforeCompile=sh=>{
          sh.fragmentShader=sh.fragmentShader.replace('#include <map_fragment>',
            '#include <map_fragment>\ndiffuseColor.rgb=diffuse;');
        };
      }
      for(const [key,value] of Object.entries(mat)){
        if(!value?.isTexture)continue;
        if(!textures.has(value))textures.set(value,value.clone());
        mat[key]=textures.get(value);
      }
      materials.add(mat);
      return mat;
    }
    const looks=new Map();
    for(const pass of passes){
      if(pass.startsWith('head-')&&!head.has(part))continue;
      looks.set(pass,Array.isArray(m.material)?m.material.map(v=>material(v,pass)):material(m.material,pass));
    }
    scene.add(plain);
    rows.push({m,plain,part,looks});
  });
  if(!rows.some(row=>row.part==='Face'))throw Error('未找到原始脸部网格');
  let lit=false;
  return {
    draw(stage,pass){
      if(!lit){
        for(const light of stage.scene.children)if(light.isLight)scene.add(light.clone());
        lit=true;
      }
      stage.actor.scene.updateMatrixWorld(true);
      for(const {m,plain,looks} of rows){
        plain.visible=looks.has(pass);
        if(!plain.visible)continue;
        plain.material=looks.get(pass);
        plain.matrix.copy(m.matrixWorld);
        plain.matrixWorldNeedsUpdate=true;
        if(m.morphTargetInfluences)plain.morphTargetInfluences=m.morphTargetInfluences;
      }
      stage.renderer.render(scene,stage.camera);
    },
    dispose(){
      for(const {plain} of rows)plain.geometry.dispose();
      for(const resource of [materials,textures.values(),skeletons.values()])
        for(const item of resource)item.dispose();
    }
  };
}
