import * as T from 'three';
// Stable PBR parameters, shared by the interactive player and both export formats.
export function studioLook({actor,scene}){
  const parts=actor.parts;
  const adjust=(name,rgb,bounce,roughness)=>{
    const m=parts[name].material;
    const layer=actor.data.look?.fabric?.[name];
    m.color.setRGB(...rgb.map((v,i)=>v*(layer?.tint?.[i]??1)));
    m.emissive.copy(m.color).multiplyScalar(bounce);
    if(roughness!=null)m.roughness=Math.min(1,Math.max(0,roughness*(layer?.roughness??1)))
  };
  adjust('Face',[.935,.901,.881],.255,.96);
  adjust('Hands',[.957,.946,.939],.29,.83);
  adjust('Body',[.96,.909,.894],.25,.83);
  adjust('Eyes',[.775,.727,.746],.403,.89);
  adjust('Ears',[.89,.88,.96],.195,.84);
  adjust('Train',[.929,.926,.97],.132,.94);
  adjust('Lining',[.651,.632,.805],.133,.96);
  adjust('Chiffon',[.332,.211,.421],.09,.99);
  adjust('Ruffles',[.84,.781,.92],.105,.97);
  adjust('ShortSkirt',[.968,.95,.999],.135,.92);
  for(const name of ['Coat','Details','ShortSkirt','Chiffon','Train']){
    const mat=parts[name].material;
    if(mat.normalMap)mat.normalScale.multiplyScalar(.57);
  }
  finishMaterials(parts);
  return {parts}
}

function style(mat,name,code){
  const skin=mat.onBeforeCompile;
  mat.onBeforeCompile=(shader,renderer)=>{
    skin.call(mat,shader,renderer);
    shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',code+'\n#include <opaque_fragment>')
  };
  mat.customProgramCacheKey=()=>('nx09-'+name);
  mat.needsUpdate=true;
}

function finishMaterials(parts){
  for(const item of ['Face','Hands','Body','Nails']){
    const isFace=item==='Face';
    const m=parts[item].material;
    style(m,item,`
      float nxSkin=smoothstep(0.1,0.43,diffuseColor.r);
      vec3 nxBase=diffuseColor.rgb*${isFace?'vec3(1.24,1.17,1.105)':'vec3(1.21,1.24,1.20)'};
      outgoingLight=mix(outgoingLight,nxBase,${isFace?'.72':'.36'}*nxSkin);
      outgoingLight+=nxSkin*vec3(.028,.012,.009);
    `);
  }
  for(const item of ['Coat','Train','ShortSkirt','Chiffon','Details','Lids','Shoes','Cuffs']){
    const m=parts[item].material;
    const metal=['Details','Lids','Shoes','Coat'].includes(item);
    const fabric=['Coat','Train','ShortSkirt','Cuffs'].includes(item);
    let code='';
    if(fabric)code+=`
      float nxFabric=(1.0-metalnessFactor)*smoothstep(.28,.6,roughnessFactor);
      vec3 nxMatte=diffuseColor.rgb*(1.00+.36*max(dot(normal,normalize(vec3(-.5,.7,.62))),0.0));
      outgoingLight=mix(outgoingLight,nxMatte+min(totalSpecular,vec3(.002)),.59*nxFabric);`;
    if(metal)code+=`
      float nxGold=smoothstep(.08,.32,diffuseColor.r-diffuseColor.b)*smoothstep(.08,.27,diffuseColor.g);
      vec3 refl=reflect(vec3(0.,0.,-1.),normal);
      float band=pow(max(dot(refl,normalize(vec3(-.48,.74,.42))),0.),5.)+.56*pow(max(dot(refl,normalize(vec3(.74,-.37,.18))),0.),10.);
      vec3 nxMetal=diffuseColor.rgb*(.56+band*1.86)+band*vec3(.46,.27,.14);
      outgoingLight=mix(outgoingLight,nxMetal+.18*totalSpecular,nxGold*.82);`;
    if(item==='Chiffon')code+=`
      diffuseColor.a=min(1.,diffuseColor.a*1.38);
      outgoingLight*=vec3(.94,.95,.99);`;
    if(code)style(m,item,code)
  }
}

