import * as T from 'three';
import {stage} from './stage.mjs';
import {studioLook} from './roles/nyxie/materials.mjs';
import {augment,hairLight} from './roles/nyxie/fusion02.mjs';
import {portrait} from './roles/nyxie/portrait.mjs';
import {animePortrait,strandPrelude,strandLocks} from './roles/nyxie/anime-portrait.mjs';
import {outfitInk} from './roles/nyxie/outfit-ink.mjs';
import {capePanel} from './roles/nyxie/reactionRig14.mjs';

const loader=new T.TextureLoader();
async function colour(path){
  const map=await loader.loadAsync('/'+path);
  map.colorSpace=T.SRGBColorSpace;
  map.anisotropy=4;
  map.wrapS=map.wrapT=T.RepeatWrapping;
  return map
}

function geometry(row,buffer){
  const geo=new T.BufferGeometry();
  const corners=new T.InterleavedBuffer(new Float32Array(buffer,row.offset,row.count*9),9);
  const indices=new Uint32Array(buffer,row.offset+row.count*36,row.indices);
  geo.setIndex(new T.BufferAttribute(indices,1));
  for(const [key,size,offset] of [['position',3,0],['normal',3,3],['uv',2,6],['nxTrim',1,8]])
    geo.setAttribute(key,new T.InterleavedBufferAttribute(corners,size,offset));
  if(row.flow)geo.setAttribute('hdFlow',new T.BufferAttribute(new Float32Array(buffer,row.flow,row.count*3),3));
  if(row.pigment!=null){
    geo.setAttribute('nxPigment',new T.BufferAttribute(new Float32Array(buffer,row.pigment,row.count*3),3));
    geo.userData.tones=row.tones.map(t=>new T.Vector4(...t));
    if(row.remap)geo.userData.remap=row.remap;
  }
  if(row.name==='NX_Coat')capePanel(geo);
  return geo
}

function material(spec,map){
  const p=spec?.pbrMetallicRoughness;
  const m=new T.MeshStandardMaterial({map,emissiveMap:map,
    side:spec&&!spec.doubleSided?T.FrontSide:T.DoubleSide,
    roughness:p?.roughnessFactor??.8,metalness:0});
  m.color.fromArray(p?.baseColorFactor??[1,1,1]);
  m.emissive.fromArray(spec?.emissiveFactor??[0,0,0]);
  if(spec?.alphaMode==='BLEND'){m.transparent=true;m.depthWrite=false}
  return m
}

// Project the registered Cycles response onto its own evaluated surface. Use the
// actual shaded pass for optically complex parts, high frequencies for cloth and
// skin. Never add low-frequency studio shadows a second time to the face.
function relief(mesh,uniforms,details){
  const name=mesh.name.slice(3);
  const fromMaster=mesh.userData.blenderColor;
  const nativeHair=mesh.userData.hairFlow && (fromMaster||details?.glint===0);
  const tones=mesh.geometry.userData.tones;
  const finish={
    Hair:nativeHair&&mesh.userData.whiteHair?`
      // The old brightness cutoff rejects white hair. Mask warm skin and gold
      // along the reprojected fringe, keeping the fallback in the lock palette.
      float warm=smoothstep(.051,.19,hd.r-hd.b);
      float contour=1.-smoothstep(.015,.31,abs(dot(normal,normalize(vViewPosition))));
      vec3 silver=mix(vec3(.59,.575,.70),vec3(.85,.85,.91),smoothstep(.15,.87,abs(normal.z)));
      outgoingLight=mix(hd,silver,warm)*(1.-.28*contour);
    `:nativeHair?`
      // The master already shades each lock, including its painted glint.
      // Fall back to the ink pass across the skin, brooch and sky fringes.
      // Violet hair can be brighter than the old red threshold. Keep its
      // reflections while rejecting bright paper, warm skin and the brooch.
      float bleed=max(smoothstep(${fromMaster?'.32,.55':'.14,.28'},hd.r),smoothstep(.028,.10,hd.r-hd.b));
      float contour=1.-smoothstep(.02,.30,abs(dot(normal,normalize(vViewPosition))));
      outgoingLight=mix(hd*(1.-.16*contour),outgoingLight,bleed);`:'',
    Chiffon:'', Lace:'', Lining:'', Ruffles:'',
    Face:`outgoingLight+=hdDelta*.78;
          if(hdTag>.5) outgoingLight=hd;`,
    Eyes:'outgoingLight=mix(outgoingLight,hd,.72)+.23*hdDelta;',
    Lids:'outgoingLight=mix(outgoingLight,hd,.28)+.48*hdDelta;',
    Mouth:'outgoingLight=hd;',
    Ruby:'outgoingLight=hd;',Slit:'outgoingLight=hd;',
    Details:`float jewel=max(1.-step(.5,hdTag),smoothstep(.03,.13,hd.r-hd.b));
      outgoingLight=mix(outgoingLight+hdDelta*.6,hd,jewel);`,
    Shoes:'outgoingLight=mix(outgoingLight,hd,.70)+.23*hdDelta;',
    Hosiery:'outgoingLight=mix(outgoingLight,hd,.22)+.63*hdDelta;',
    Coat:`outgoingLight+=hdDelta*.52;
       float whiteBraid=smoothstep(.32,.67,min(hd.r,hd.g));
       outgoingLight=mix(outgoingLight,hd,whiteBraid);`
  };
  // On translucent cloth, retain the original anime colour and alpha. Only
  // the high frequency response of the enabled weave is carried over.
  const fabric={Chiffon:'chiffon',Lace:'lace',Ruffles:'ruffles',Lining:'lining'}[name];
  if(fabric && details?.[fabric]>0)
    finish[name]='outgoingLight+=hdDelta*.35;';
  const effect=mesh.name.startsWith('NX_')?(finish[name]??'outgoingLight+=hdDelta*.56;'):'outgoingLight=hd;';
  augment(mesh,s=>{
    Object.assign(s.uniforms,uniforms);
    if(tones){
      // Read Blender's base colour before any light, ink or transparency.
      s.uniforms.nxTones={value:tones};
      const remap=mesh.geometry.userData.remap;
      if(remap){
        s.uniforms.nxStops={value:remap.map(stop=>stop[0])};
        s.uniforms.nxCoat={value:remap.map(stop=>new T.Vector4(...stop.slice(1)))};
      }
      s.vertexShader='attribute vec3 nxPigment; varying vec3 nxTint;\n'+
        s.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nnxTint=nxPigment;');
      s.fragmentShader=`varying vec3 nxTint;
        uniform vec4 nxTones[${tones.length}];
        ${remap?`uniform float nxStops[${remap.length}]; uniform vec4 nxCoat[${remap.length}];`:''}
        vec3 nxPalette(vec3 c){
          float v=sqrt(max(0.,dot(c,vec3(.2126,.7152,.0722))));
          vec3 gain=nxTones[0].rgb;
          for(int i=1;i<${tones.length};i++){
            vec4 a=nxTones[i-1],b=nxTones[i];
            gain=mix(gain,b.rgb,clamp((v-a.w)/max(1.e-6,b.w-a.w),0.,1.));
          }
          vec3 pigment=c*gain*nxTint;
          ${remap?`
          vec4 layer=nxCoat[0];
          for(int i=1;i<${remap.length};i++){
            float t=clamp((v-nxStops[i-1])/max(1.e-6,nxStops[i]-nxStops[i-1]),0.,1.);
            layer=mix(layer,nxCoat[i],t);
          }
          pigment=mix(pigment,layer.rgb,layer.a);`:''}
          return pigment;
        }
      `+s.fragmentShader.replace('#include <map_fragment>',
        '#include <map_fragment>\ndiffuseColor.rgb=nxPalette(texture2D(map,vMapUv).rgb);');
    }
    const panel=name==='Coat'?'attribute float nxCapePanel;':'';
    s.vertexShader=panel+'attribute float nxTrim;varying float hdTag;\n'+
      s.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nhdTag=nxTrim;');
    if(!effect&&!tones)return;
    // Project from the original surface, before the anime pose adjusts the
    // bangs for a turned head. Otherwise they can sample the skin behind them.
    if(nativeHair){
      s.vertexShader='varying vec2 nxFlowUV;\n'+s.vertexShader.replace('#include <begin_vertex>',
        '#include <begin_vertex>\nnxFlowUV=(projectionMatrix*modelViewMatrix*vec4(position,1.)).xy*.5+.5;');
      s.fragmentShader='varying vec2 nxFlowUV;\n'+s.fragmentShader;
    }
    const end='#include <opaque_fragment>';
    s.fragmentShader='uniform sampler2D hdTex; uniform vec2 hdSize; varying float hdTag;\n'+
      s.fragmentShader.replace(end,`
      {
        vec2 coord=${nativeHair?'nxFlowUV':'gl_FragCoord.xy/hdSize'};
        vec3 hd=textureLod(hdTex,coord,0.).rgb;
        vec3 soft=textureLod(hdTex,coord,2.).rgb;
        vec3 hdDelta=clamp(hd-soft,-.28*hd,.34*hd);
        ${effect}
        outgoingLight=max(vec3(0.),outgoingLight);
      }
      ${end}`);
  });
}

// Use the deformed volume's growth direction for the two broad reflection lobes.
// This layer is absent on older masters and never replaces the drawn crown glint.
function fibreLight(mesh,details){
  if(!mesh.geometry.hasAttribute('hdFlow'))return;
  const strength=mesh.name==='NX_Hair'?(details?.glint??100)/100:.44*(details?.ear??100)/100;
  if(strength<=0)return;
  augment(mesh,s=>{
    s.vertexShader='attribute vec3 hdFlow; varying vec3 hdAxis;\n'+
      s.vertexShader.replace('#include <begin_vertex>','#include <begin_vertex>\nhdAxis=normalMatrix*hdFlow;');
    const end='#include <opaque_fragment>';
    s.fragmentShader='varying vec3 hdAxis;\n'+s.fragmentShader.replace(end,`
      {
        vec3 axis=normalize(hdAxis+vec3(1.e-6));
        float a=dot(axis,normalize(vec3(-.385,.63,1.55)));
        float b=dot(axis,normalize(vec3(.81,.24,1.14)));
        float gloss=exp(-44.*(a-.092)*(a-.092))+.34*exp(-24.*(b+.165)*(b+.165));
        float face=abs(dot(normal,normalize(vViewPosition)));
        float side=smoothstep(.12,.92,abs(normal.x))*.55+.45;
        float shape=smoothstep(.04,.37,face)*(.43+.57*side);
        outgoingLight+=${strength.toFixed(2)}*shape*gloss*(vec3(.006,.0043,.0084)+.072*outgoingLight);
      }
      ${end}`);
  })
}

// Tessellate the Blender curves at draw time. The real radii are retained in
// millimetres, with fractional pixel coverage for strands below a pixel wide.
function filaments(rows,buffer,view,hdSize){
  const layer=new T.Scene(),tex={value:null};
  for(const row of rows){
    const hair=row.surface==='NX_Hair',geo=new T.BufferGeometry();
    const offsets=new Uint32Array(buffer,row.offset,row.curves+1);
    const line=new Float32Array(buffer,row.offset+offsets.byteLength,row.points*11);
    const packed=new Float32Array(line.length*2),indices=new Uint32Array((row.points-row.curves)*6);
    for(let p=0;p<row.points;p++){
      for(let j=0;j<11;j++)packed[p*22+j]=packed[p*22+11+j]=line[p*11+j];
    }
    for(let i=0,k=0;i<row.curves;i++){
      for(let p=offsets[i]*2;p<2*(offsets[i+1]-1);p+=2){
        indices[k++]=p;indices[k++]=p+1;indices[k++]=p+2;
        indices[k++]=p+1;indices[k++]=p+3;indices[k++]=p+2;
      }
    }
    const strip=new T.InterleavedBuffer(packed,11);
    for(const [key,n,j] of [['position',3,0],['growth',3,3],['dye',3,6],['lustre',1,9],['radius',1,10]])
      geo.setAttribute(key,new T.InterleavedBufferAttribute(strip,n,j));
    geo.setIndex(new T.BufferAttribute(indices,1));
    const common=`
      uniform vec2 hdSize;
      varying vec3 shade;
      varying float along,edge,gain,cover;
    `;
    const mat=new T.ShaderMaterial({
      transparent:true,forceSinglePass:true,depthWrite:false,side:T.DoubleSide,
      uniforms:{hdSize,ink:tex,nxInkEnabled:{value:hair},nxInkShapeView:view},
      vertexShader:common+strandPrelude+`
        attribute vec3 growth,dye;
        attribute float lustre,radius;
        void main(){
          vec3 transformed=position;
          ${hair?strandLocks:''}
          vec3 axis=normalize(mat3(modelViewMatrix)*growth);
          float side=float(gl_VertexID & 1)*2.-1.;
          vec4 clip=projectionMatrix*modelViewMatrix*vec4(transformed,1.);
          vec2 dir=normalize(vec2(-axis.y,axis.x)+vec2(.000001));
          float halfPx=radius*projectionMatrix[1][1]*hdSize.y*.0005;
          float hw=max(halfPx+.29,.85);
          clip.xy+=2.*hw*side*dir/hdSize;
          edge=side;
          cover=min(1.,halfPx/(.69*hw));
          float primary=dot(axis,normalize(vec3(-.385,.63,1.55)));
          float secondary=dot(axis,normalize(vec3(.81,.24,1.14)));
          float shift=.087+.063*(lustre-.5);
          along=exp(-56.*(primary-shift)*(primary-shift))+.36*exp(-34.*(secondary+.127)*(secondary+.127));
          gain=lustre;
          shade=max(vec3(0.),1.055*pow(dye,vec3(1./2.4))-.055);
          gl_Position=clip;
        }`,
      fragmentShader:common+`
        uniform sampler2D ink;
        void main(){
          vec3 ground=texture2D(ink,gl_FragCoord.xy/hdSize).rgb;
          // At a silhouette take the pigment from the strand itself, never the background.
          float match=1.-smoothstep(.20,.46,length(ground-shade));
          vec3 root=mix(shade,ground,match*.87);
          float signTone=(gain-.53)*2.;
          vec3 pigment=root*(1.+.43*signTone);
          pigment+=vec3(.096,.080,.132)*along*(.14+.86*gain);
          pigment+=vec3(.092,.075,.12)*pow(gain,5.);
          float alpha=cover*(1.-smoothstep(.19,1.,abs(edge)));
          gl_FragColor=vec4(pigment,alpha*${hair?'.87':'.74'});
        }`
    });
    layer.add(new T.Mesh(geo,mat));
  }
  return (renderer,camera)=>{
    if(!layer.children.length)return;
    const {x,y}=hdSize.value;
    const plate=new T.FramebufferTexture(x,y);
    const old=renderer.autoClear;
    try{
      renderer.copyFramebufferToTexture(plate);
      tex.value=plate;
      renderer.autoClear=false;
      renderer.render(layer,camera)
    }finally{renderer.autoClear=old;tex.value=null;plate.dispose()}
  }
}

async function render(){
  const spec=await (await fetch('/proof.json')).json();
  if(spec.style!=='anime-partial')throw Error('仅接受 Gold10 部分开启');
  const atlas=new Map(),buffer=await (await fetch('/mesh.bin')).arrayBuffer();
  const sheen=await loader.loadAsync('/sheen.png');
  const blenderColor=spec.baseColorSource==='blender';
  const actor={scene:new T.Group(),parts:{},data:{look:spec.look,blenderColor}};
  for(const row of spec.parts){
    if(row.surface)continue;
    const key=row.name.slice(3);
    if(row.atlas&&!atlas.has(row.atlas))atlas.set(row.atlas,await colour(row.atlas));
    const map=atlas.get(row.atlas)??null;
    if(key==='Body'&&map)map.name='body-C';
    const mesh=new T.Mesh(geometry(row,buffer),material(spec.materials[row.name],map));
    if(blenderColor){
      mesh.userData.blenderColor=true;
      mesh.material.color.setScalar(1);
      mesh.material.emissive.setScalar(0);
    }
    if(key==='Hair' && row.hairFlow){
      mesh.userData.hairFlow=true;
      mesh.userData.whiteHair=!!row.whiteHair;
    }
    mesh.name=row.name;
    if(mesh.material.transparent)mesh.renderOrder=({Lining:2,Ruffles:3,Lace:4,Chiffon:5})[key]??1;
    if(row.name.startsWith('NX_'))actor.parts[key]=mesh;
    actor.scene.add(mesh)
  }
  const canvas=document.querySelector('canvas');
  const ctx=stage(actor,1,1,canvas),{renderer,camera}=ctx;
  renderer.debug.onShaderError=(gl,pr,v,f)=>{throw Error([gl.getProgramInfoLog(pr),gl.getShaderInfoLog(v),gl.getShaderInfoLog(f)].join(' '))};
  renderer.setClearColor(spec.background,1);
  if(!blenderColor)studioLook({actor,scene:ctx.scene});
  const view={value:new T.Vector3()},keep={value:true};
  const inputs={'face-shape':view,'face-color':view,'hair-glint':view};
  if(!blenderColor)hairLight(actor.parts.Hair,sheen,view);
  portrait(actor,inputs,augment,keep);
  const paint=animePortrait(actor,view.value,inputs,augment,keep);
  const outfit=outfitInk(actor,augment);
  const uniforms={hdTex:{value:null},hdSize:{value:new T.Vector2()}};
  for(const mesh of actor.scene.children){relief(mesh,uniforms,spec.details);fibreLight(mesh,spec.details)}
  const drawHair=filaments(spec.parts.filter(row=>row.surface),buffer,view,uniforms.hdSize);
  for(const [key,[w,h,x,z,span,yaw,tilt]] of Object.entries(spec.shots)){
    const az=T.MathUtils.degToRad(yaw),el=T.MathUtils.degToRad(tilt);
    view.value.set(Math.sin(az)*Math.cos(el),Math.sin(el),Math.cos(az)*Math.cos(el));
    const target=new T.Vector3(x/100,z/100,.10);
    camera.position.copy(target).addScaledVector(view.value,3);
    camera.lookAt(target);
    const k=span/200/Math.max(w,h);
    camera.top=h*k;camera.bottom=-h*k;camera.left=-w*k;camera.right=w*k;
    camera.updateProjectionMatrix();camera.updateMatrixWorld(true);
    renderer.setSize(w,h,false);
    uniforms.hdSize.value.set(w,h);
    const tex=await colour(key+'.png');
    tex.wrapS=tex.wrapT=T.ClampToEdgeWrapping;
    uniforms.hdTex.value=tex;
    outfit.draw(ctx,paint);
    drawHair(renderer,camera);
    const gl=renderer.getContext();
    if(gl.isContextLost()||gl.getError()!==gl.NO_ERROR)throw Error('WebGL 未能渲染 '+key);
    const png=await new Promise(r=>canvas.toBlob(r,'image/png'));
    if(!png)throw Error('无法输出 '+key);
    const result=await fetch('/worker/'+key,{method:'POST',body:png});
    if(!result.ok)throw Error('无法保存 '+key);
    tex.dispose()
  }
  outfit.dispose();renderer.dispose();
}
render().catch(e=>fetch('/worker/fail',{method:'POST',body:e.stack||String(e)}));
