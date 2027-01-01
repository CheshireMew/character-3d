import {Vector4} from 'three';

// Effects use the original skinned model and its own UVs. Everything is evaluated
// in millimetres before skinning so that strokes turn and foreshorten with the face.
const shared=`
 uniform vec4 nxMoodSkin, nxMoodEye, nxMoodLip, nxMoodCurve;
 varying vec3 nxMoodRest;
 varying vec3 nxMoodPoint;
 varying float nxMoodPart;
`;
function install(mesh,uniforms,vertex,fragment){
 const m=mesh.material,previous=m.onBeforeCompile,base=m.customProgramCacheKey();
 m.customProgramCacheKey=()=>base+'-nyxie-expression-'+mesh.name;
 m.onBeforeCompile=(s,renderer)=>{
  previous.call(m,s,renderer);
  Object.assign(s.uniforms,uniforms);
  const skin=s.vertexShader.includes('transformed=nxRotate(nxq,transformed)')?
    'transformed=nxRotate(nxq,transformed)':'#include <skinning_vertex>';
  const color='#include <opaque_fragment>';
  if(!s.vertexShader.includes(skin)||!s.fragmentShader.includes(color))throw Error('表情材质未找到挂接点 '+mesh.name);
  // The Fit02/03 face atlas has narrow gutters along the cheeks. Coarse
  // mip levels average neighbouring islands into a line beside the lips.
  // Bound the footprint only on this material and keep trilinear filtering.
  if(mesh.userData.nyxiePart==='Face'&&m.map)s.fragmentShader=s.fragmentShader.replace('#include <map_fragment>',`
    vec2 texels=vec2(textureSize(map,0));
    vec2 dx=dFdx(vMapUv),dy=dFdy(vMapUv);
    float k=4./max(4.,max(length(dx*texels),length(dy*texels)));
    diffuseColor*=textureGrad(map,vMapUv,dx*k,dy*k);
  `);
  s.vertexShader=shared+s.vertexShader.replace(skin,`
   nxMoodRest=position*1000.;
   nxMoodPart=0.;
   {
    vec3 v=transformed*1000.;
    vec3 b=nxMoodRest;
    ${vertex}
    nxMoodPoint=v;
    transformed=.001*v;
   }
   ${skin}`);
  s.fragmentShader=shared+s.fragmentShader.replace(color,`{
    vec3 v=nxMoodPoint;
    vec3 b=nxMoodRest;
    ${fragment}
   }
   ${color}`)
 };
 m.needsUpdate=true;
}
const lids=`
 float edgeX=abs(b.x);
 float line=smoothstep(1468.,1483.,b.y)*(1.-smoothstep(1511.,1537.,b.y));
 float arch=clamp((edgeX-41.)*.21,-4.6,4.8);
 float tone=nxMoodCurve.y*(1.-(b.x>0.?nxMoodCurve.z:nxMoodCurve.w));
 v.y+=tone*arch*line*smoothstep(64.,87.,b.z)*smoothstep(2.,18.,edgeX)*(1.-smoothstep(61.,80.,edgeX));
`;
const faceVertex=lids+`
 float x=abs(b.x);
 float cheek=(1.-smoothstep(.05,1.,length((vec2(x,b.y)-vec2(53.,1443.))/vec2(38.,29.))))*smoothstep(40.,82.,b.z);
 v.x+=sign(b.x)*nxMoodSkin.y*cheek*9.2;
 v.z+=nxMoodSkin.y*cheek*5.8;
 float corner=smoothstep(1.,15.,x)*(1.-smoothstep(17.,32.,x))*(1.-smoothstep(5.,16.,abs(b.y-1434.)))*smoothstep(91.,111.,b.z);
 v.y+=sign(b.x)*nxMoodLip.z*corner*3.3;
 float band=(1.-smoothstep(6.,18.,abs(b.y-1436.)))*(1.-smoothstep(16.,30.,x))*smoothstep(91.,111.,b.z);
 v.y+=nxMoodCurve.x*(2.45*band-6.2*corner)*(1.-.84*nxMoodLip.w);
 v.x*=1.-.24*band*nxMoodSkin.y;
 v.y+=.91*nxMoodSkin.y*band*sin(1.07*x+.62)*(1.-smoothstep(1.,9.,x));
 float flatness=smoothstep(.41,.70,nxMoodSkin.w)*(1.-smoothstep(.06,.23,nxMoodLip.w));
 v.y=mix(v.y,1436.,flatness*band*.82);
`;
const skinInk=`
 float x=abs(b.x),front=smoothstep(64.,98.,b.z);
 float zone=front*smoothstep(.43,.87,diffuseColor.r);
 vec2 cheek=(vec2(x,b.y)-vec2(49.,1460.))/vec2(34.,16.);
 float heat=1.-smoothstep(.07,1.25,length(cheek));
 float flush=nxMoodSkin.x*zone;
 float nose=(1.-smoothstep(3.,33.,x))*(1.-smoothstep(0.,13.,abs(b.y-1461.)));
 outgoingLight=mix(outgoingLight,vec3(1.,.166,.213),flush*(heat*.51+.19*nose));
 float pen=abs(fract((b.x-.41*b.y)*.18)-.5);
 float hatch=(1.-smoothstep(.035,.135,pen))*(1.-smoothstep(.38,.69,length(cheek*vec2(1.0,2.36))));
 outgoingLight*=1.-vec3(.03,.46,.32)*hatch*flush*flush;
 float shade=smoothstep(1464.,1507.,b.y)*zone*(1.-smoothstep(62.,85.,x));
 outgoingLight=mix(outgoingLight,outgoingLight*vec3(.39,.39,.64),nxMoodSkin.w*shade);
 // Tear beads at the lower outer corner, clipped by the real face.
 vec2 bead=(vec2(x,b.y)-vec2(58.,1470.))/vec2(4.3,4.4);
 float drop=1.-smoothstep(.72,1.11,length(bead));
 float wet=1.-smoothstep(.08,.43,length(bead+vec2(.3,-.3)));
 outgoingLight=mix(outgoingLight,vec3(.59,.84,.98)+wet*.59,nxMoodSkin.z*front*drop*.93);
 float flatness=smoothstep(.41,.70,nxMoodSkin.w)*(1.-smoothstep(.06,.23,nxMoodLip.w));
 float ink=(1.-smoothstep(.29,.86,abs(v.y-1436.)))*(1.-smoothstep(12.,15.,abs(v.x)));
 outgoingLight=mix(outgoingLight,vec3(.19,.042,.064),ink*front*.87*flatness);
`;
const eyeVertex=`
 if(gl_VertexID>=5948){
  nxMoodPart=1.;
  vec2 q=b.xy-vec2(sign(b.x)*43.36,1487.34);
  v.xy-=q*nxMoodEye.x*.32;
  v.z+=nxMoodEye.x*.44;
 }
`;
const eyeInk=`
 vec2 q=vec2(abs(b.x)-43.36,b.y-1487.34);
 float glint=1.-smoothstep(1.2,2.35,length(q-vec2(6.,3.5)));
 float pin=1.-smoothstep(.55,1.38,length(q-vec2(-5.,-4.5)));
 float lower=1.-smoothstep(.2,1.9,abs(q.y+8.-.027*q.x*q.x));
 float pool=lower*(1.-smoothstep(6.,12.,abs(q.x)));
 float strength=nxMoodPart*clamp((glint+.68*pin)*nxMoodEye.y+pool*nxMoodSkin.z*.95,0.,1.);
 outgoingLight=mix(outgoingLight,vec3(1.2,1.27,1.4),strength);
 outgoingLight*=1.-nxMoodSkin.w*vec3(.35,.32,.25);
`;
const mouthVertex=`
 if(gl_VertexID<1728){
  float point=1.-smoothstep(0.,3.25,abs(abs(b.x)-8.4));
  float edge=1.-smoothstep(1436.,1440.,b.y);
  v.y-=nxMoodLip.y*point*edge*3.6;
 }else if(gl_VertexID<2372 && nxMoodLip.x>.001){
  float t=nxMoodLip.x;
  float u=clamp((b.z-95.)/14.1,0.,1.);
  float z=mix(v.z,104.+33.*u,t);
  float exitLip=smoothstep(108.,116.,z),curl=clamp((z-118.)/19.,0.,1.);
  float dy=b.y-1431.15;
  v.x=mix(v.x,b.x*.82+nxMoodEye.z*5.*u,exitLip);
  v.y=mix(v.y,1434.1-2.9*nxMoodLip.w+dy*(.69-.47*curl)-(13.+5.2*nxMoodEye.w)*pow(curl,1.45),exitLip);
  v.z=z-11.6*curl*curl+dy*.68*curl;
 }
`;

// This rig is specific to the original Fit02 topology. Older roles stay on
// their authored animation when a face recording is played in another studio.
export function expressionRig(actor){
 const {Face,Eyes,Mouth,Ears}=actor.parts;
 if(actor.data.atelier?.fit!=='Fit02'||Eyes.geometry.attributes.position.count!==7870||
    Mouth.geometry.attributes.position.count!==3720||Face.geometry.attributes.position.count!==24187)return null;
 const skin=new Vector4(),eye=new Vector4(),lip=new Vector4(),curve=new Vector4();
 const uniforms={nxMoodSkin:{value:skin},nxMoodEye:{value:eye},nxMoodLip:{value:lip},nxMoodCurve:{value:curve}};
 install(Face,uniforms,faceVertex,skinInk);
 install(actor.parts.Lids,uniforms,lids,'');
 install(Eyes,uniforms,eyeVertex,eyeInk);
 install(Mouth,uniforms,mouthVertex,'');
 return ({face,detail:d={}})=>{
  const closure=side=>1-(1-face['Blink_'+side])*(1-face['Joy_'+side]);
  curve.set(d.frown||0,d.slope||0,closure('L'),closure('R'));
  const tears=(d.tears||0)*(1-Math.min(closure('R'),closure('L'))*.63);
  skin.set(d.blush||0,d.puff||0,tears,d.shade||0);
  eye.set(d.shrink||0,d.spark||0,d.side||0,d.down??.64);
  lip.set(d.tongue||0,(d.fang||0)*Math.min(1,face.Jaw_Open*3),d.tiltLip||0,face.Jaw_Open);
  const w=Ears.morphTargetInfluences,idx=Ears.morphTargetDictionary;
  for(const s of ['L','R']){
   const t=d['ear'+s]||0;
   for(const k of ['up','half','down'])w[idx[k+s]]*=1-Math.abs(t);
   if(t)w[idx[(t>0?'up':'down')+s]]+=Math.abs(t);
  }
 }
}
