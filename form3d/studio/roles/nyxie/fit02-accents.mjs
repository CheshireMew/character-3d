import * as T from 'three';

// Fit02's two large catchlights are painted directly onto the iris atlas.
// Extract only their light contribution. The original atlas, iris geometry,
// occlusion by the eyelids and the portrait shader all remain in place.
function glintPlate(T,map){
  const image=map.image;
  if(!image||image.width!==4096||image.height!==4096||map.flipY)
    throw Error('Fit02 眼部图集不匹配');
  const canvas=document.createElement('canvas');
  canvas.width=512;canvas.height=256;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  const linear=Array.from({length:256},(_,i)=>i<=10?i/(255*12.92):((i/255+.055)/1.055)**2.4);
  const plate=new Uint8Array(512*256*4);
  // Both crops start on 32 texel boundaries to match the source mip chain.
  for(const [cropX,cropY,x,y,side] of [[544,896,135,113,0],[1952,352,121,137,256]]){
    ctx.drawImage(image,cropX,cropY,256,256,side,0,256,256);
    const raw=ctx.getImageData(side,0,256,256).data;
    const at=(u,v)=>4*(Math.round(u)+256*Math.round(v));
    if(raw[at(x,y)+1]<190)throw Error('Fit02 眼睛亮点没有定位到原画');
    // Estimate the colour behind the white stroke from the surrounding
    // painted iris. Keep the small rim lights, pupil and iris grain fixed.
    const rim=Array.from({length:40},(_,j)=>{
      const a=j*Math.PI/20,u=x+59*Math.cos(a),v=y+59*Math.sin(a);
      return {u,v,k:at(u,v)};
    });
    for(let v=y-55;v<=y+55;v++)for(let u=x-55;u<=x+55;u++){
      const k=at(u,v);
      if(raw[k+1]<46||Math.hypot(u-x,v-y)>55)continue;
      let sum=0,red=0,green=0,blue=0;
      for(const r of rim){
        const wt=((u-r.u)**2+(v-r.v)**2+16)**-2;
        sum+=wt;red+=wt*linear[raw[r.k]];green+=wt*linear[raw[r.k+1]];blue+=wt*linear[raw[r.k+2]];
      }
      const j=4*(u+side+v*512);
      for(const [c,value] of [red,green,blue].entries())
        plate[j+c]=Math.round(255*Math.max(0,linear[raw[k+c]]-value/sum));
      plate[j+3]=255;
    }
  }
  const texture=new T.DataTexture(plate,512,256,T.RGBAFormat);
  texture.magFilter=T.LinearFilter;texture.minFilter=T.LinearMipmapLinearFilter;
  texture.generateMipmaps=true;texture.anisotropy=map.anisotropy;texture.needsUpdate=true;
  return texture;
}

function damped(w,z){
  let x=0,v=0;
  return (goal,dt)=>{
    if(!(dt>0)||dt>.16){x=goal;v=0;return x}
    const n=Math.ceil(dt*240),h=dt/n;
    for(let j=0;j<n;j++){
      v+=h*(w*w*(goal-x)-2*w*z*v);
      x+=h*v;
    }
    return x;
  };
}

export function installEyes(actor){
  const m=actor.parts.Eyes.material;
  const plate=glintPlate(T,m.map),offset=new T.Vector4(0,0,0,0);
  const old=m.onBeforeCompile,cache=m.customProgramCacheKey();
  m.customProgramCacheKey=()=>cache+'-fit02-catchlight';
  m.onBeforeCompile=function(s,r){
    old.call(m,s,r);
    s.uniforms.nxSpecPlate={value:plate};
    s.uniforms.nxSpecDrift={value:offset};
    const hook='#include <map_fragment>';
    if(!s.fragmentShader.includes(hook))throw Error('Fit02 Eyes 着色入口不存在');
    s.fragmentShader='uniform sampler2D nxSpecPlate; uniform vec4 nxSpecDrift;\n'+
      s.fragmentShader.replace(hook,hook+`
      {
        vec2 atlas=vMapUv*4096.;
        bool left=atlas.x<1400.;
        vec2 here=atlas-(left ? vec2(544.,896.) : vec2(1952.,352.));
        vec2 slide=left?nxSpecDrift.xy:nxSpecDrift.zw;
        vec2 size=vec2(512.,256.);
        vec2 tc=(here+vec2(left?0.:256.,0.))/size;
        vec2 gradX=dFdx(vMapUv)*4096./size,gradY=dFdy(vMapUv)*4096./size;
        if(max(abs(here.x-128.),abs(here.y-128.))<126.){
          vec3 baked=textureGrad(nxSpecPlate,tc,gradX,gradY).rgb;
          vec3 live=textureGrad(nxSpecPlate,tc-slide/size,gradX,gradY).rgb;
          diffuseColor.rgb=clamp(diffuseColor.rgb+diffuse*(live-baked),vec3(0.),diffuse);
        }
      }`);
  };
  m.needsUpdate=true;
  m.addEventListener('dispose',()=>plate.dispose());
  const dragX=damped(28,.53),dragY=damped(32,.54);
  const lids=[damped(45,.51),damped(45,.51)];
  return function eyes({active,dt,face,yaw=0,pitch=0,roll=0}){
    const x=(face.Look_X||0)*3.9+.035*yaw+.037*roll;
    const y=(face.Look_Up||0)*3.6-.05*pitch;
    const dx=1.6*Math.tanh((dragX(x,dt)-x-.025*yaw)/1.6);
    const up=dragY(y,dt)-y+.036*pitch;
    const coords=[];
    for(const [i,key] of ['Blink_L','Blink_R'].entries()){
      const blink=face[key]||0;
      const dy=2.6*Math.tanh((up-2.45*lids[i](blink,dt)-.9*blink)/2.6);
      // Measured tangent map of each UV island, texels per millimetre.
      const s=i===0?1:-1;
      coords.push(11.52*dx+s*17.14*dy,s*17.43*dx-10.45*dy);
    }
    if(active)offset.set(...coords);
    else offset.set(0,0,0,0);
  };
}

// The crown texture already contains the artist's separate tapered strokes.
// Move their lit region in head space and keep the gaps and the contour pass.
const ribbon = `
 if(nxGlintPose.z>0.){
  float strokeX = p.x - nxGlintPose.x;
  float bandCenter = strokeX + .42*dart.y;
  float broad = 1.-smoothstep(5.,48.,abs(bandCenter));
  float gleam = 1.-smoothstep(2.,13.,abs(bandCenter+4.));
  float crestLight = (broad*.74 + gleam*.26) * nxGlintPose.z;
  vec3 pearl = vec3(.689,.629,.806);
  hi = mix(hi,pearl,crestLight*(.53+.36*peak));
  violet = clamp(violet*(.90+.42*broad)+.10*gleam*ribbon*group,0.,.98);
  // Keep the smaller brush marks on the rolled sides subordinate.
  ribbonSide *= .86+.64*broad;
 }
`;

// The unskinned coordinates anchor the reflection to each metal piece.
// Vertex positions, skinning, coverage and the translucent surroundings
// are never changed. Distances and antialiasing are in model millimetres.
function metal(moon){
  return `
  if(nxFitFinish){
    vec3 g=nxGlintAnchor;
    float stripe = ${moon ?
      '(g.y-1561.)+.68*(g.x-94.)-.20*(g.z-96.)-nxGlintPose.w' :
      '(g.y-1504.)+.58*(g.x-94.)+.33*(g.z-97.)-1.36*nxGlintPose.w'};
    float aa = clamp(.66*fwidth(stripe),.4,2.5);
    float tight = 1.-smoothstep(.64,2.25+aa,abs(stripe));
    float softEdge = 1.-smoothstep(1.6,6.7+aa,abs(stripe));
    float gleamStrength=(.39*tight+.28*softEdge)*nxGlintPose.z;
    vec3 honey=vec3(1.,.917,.636);
    outgoingLight = mix(outgoingLight,max(outgoingLight,honey),gleamStrength);
  }`;
}

export function installGlints(actor){
  const pose={value:new T.Vector4(-12,0,.8,2)};
  const hook=(name,edit)=>{
    const mat=actor.parts[name].material;
    const previous=mat.onBeforeCompile, key=mat.customProgramCacheKey();
    mat.customProgramCacheKey=()=>key+'-nyxie-glint-'+name;
    mat.onBeforeCompile=function(shader,renderer){
      previous.call(this,shader,renderer);
      shader.uniforms.nxGlintPose=pose;
      shader.fragmentShader='uniform vec4 nxGlintPose;\n'+shader.fragmentShader;
      edit(shader);
    };
    mat.needsUpdate=true;
  };
  hook('Hair',shader=>{
    const brush='dart.y*=1.14;';
    const paint='tone=mix(mix(body,tip,blue),hi,';
    if(!shader.fragmentShader.includes(brush)||!shader.fragmentShader.includes(paint))
      throw Error('未找到 Fit02 发束亮带');
    shader.fragmentShader=shader.fragmentShader
      .replace(brush,'dart.y=(dart.y-nxGlintPose.y*(.80+.20*roll))*1.14;')
      .replace(paint,ribbon+paint);
  });
  for(const name of ['HairMoon45','HairChain45']){
    hook(name,shader=>{
      const start='#include <begin_vertex>',end='#include <opaque_fragment>';
      if(!shader.vertexShader.includes(start)||!shader.fragmentShader.includes(end))
        throw Error('未找到金饰着色入口 '+name);
      const anchor='varying vec3 nxGlintAnchor;\n';
      shader.vertexShader=anchor+shader.vertexShader.replace(start,start+'\nnxGlintAnchor=position*1000.;');
      shader.fragmentShader=anchor+shader.fragmentShader.replace(end,metal(name==='HairMoon45')+'\n'+end);
    });
  }
  const target=new T.Vector4();
  return ({active,dt,yaw,pitch,roll,breath=.5,curious=0,joy=0})=>{
    if(!active)return pose.value.set(0,0,0,0);
    // No time-based shimmer. At a held pose the highlights settle too.
    const rise=breath-.5;
    target.set(-11+52*Math.tanh((-1.93*yaw+.94*roll+5*rise)/52),
      3.6*Math.tanh((-.49*pitch+.17*roll+1.7*rise)/3.6),
      Math.min(1.,.80+.12*curious+.18*joy+.07*rise),
      3+17*Math.tanh((.59*yaw-.92*roll+.65*pitch+4*rise)/17));
    pose.value.lerp(target,dt>0 ? 1-Math.exp(-dt/.058) : 1);
  };
}

// Additional ear acting on Fit02. The original clip, expression morphs and
// turn-driven settling are left intact. Use a single field for shell, trim
// and white tufts so detail never needs to be reattached during a flick.
const pinna = `
  {
    float side = sign(position.x);
    vec2 cue = side > 0. ? nxListen.xy : nxListen.zw;
    float freeTip = smoothstep(1.591,1.638,position.y);
    vec3 baseEar = vec3(.103*side,1.594,-.004);
    vec3 arm = position-baseEar;
    vec3 bend = arm;
    float a = cue.x*side*freeTip;
    float b = cue.y*freeTip;
    bend.xy = mat2(cos(a),sin(a),-sin(a),cos(a))*bend.xy;
    bend.xz = mat2(cos(b),-sin(b),sin(b),cos(b))*bend.xz;
    transformed += bend-arm;
  }
`;

// Ear tip response to an active muscle cue. The material's original inertial
// twitch still responds to head speed, without being re-applied here.
function muscle(hz){
  const w=2*Math.PI*hz;
  let value=0,rate=0,last=0;
  return (target,dt)=>{
    if(!(dt>0)||dt>.15){rate=0;return last=value=target}
    const n=Math.ceil(dt*240),h=dt/n;
    for(let i=1;i<=n;i++){
      const x=last+(target-last)*i/n;
      rate+=h*(w*w*(x-value)-1.31*w*rate);
      value+=rate*h;
    }
    last=target;
    return value;
  };
}

export function installEars(actor){
  const m=actor.parts.Ears.material;
  const cue=new T.Vector4(0,0,0,0);
  const prev=m.onBeforeCompile,key=m.customProgramCacheKey();
  m.customProgramCacheKey=()=>key+'-fit02-ear-acting';
  m.onBeforeCompile=function(shader,renderer){
    prev.call(this,shader,renderer);
    const hook='#include <morphtarget_vertex>';
    if(!shader.vertexShader.includes(hook))throw Error('Fit02 猫耳顶点入口不匹配');
    shader.uniforms.nxListen={value:cue};
    shader.vertexShader='uniform vec4 nxListen;\n'+
      shader.vertexShader.replace(hook,hook+pinna);
  };
  m.needsUpdate=true;
  const sides=[1,-1].map(s=>({s,bend:muscle(s>0?5.75:6.45),swivel:muscle(4.7)}));
  const {smoothstep,degToRad,clamp}=T.MathUtils;
  return ({listenWave,follow,time:t,dt,curious=0,joy=0,face={},yaw=0})=>{
    if(!follow)return cue.set(0,0,0,0);
    const out=[];
    for(const {s,bend,swivel} of sides){
      if(!listenWave){
        // Mood morphs are already driven by the face rig. Add only a
        // directional response to the actual turn and eye line.
        const direction=Math.tanh(.045*yaw+1.2*(face.Look_X||0));
        out.push(degToRad(bend(s*direction*(3.6+1.4*curious),dt)),degToRad(swivel(3.1*direction,dt)));
        continue;
      }
      // +X is screen right on a forward-facing Fit02. The listening ear
      // pricks up first; the opposite ear relaxes a short beat later.
      const at=(a,b,c,d)=>smoothstep(t,a,b)-smoothstep(t,c,d);
      const pulse=(a,w)=>Math.exp(-.5*((t-a)/w)**2);
      const r=s>0;
      const first=at(.25,.43,1.48,1.81),second=at(1.97,2.17,3.12,3.46);
      const hear=r?second:first;
      const far=r?at(.38,.65,1.54,1.86):at(2.12,2.38,3.19,3.55);
      const prick=pulse(r?2.18:.455,.073)-.55*pulse(r?2.34:.60,.073);
      const settle=at(3.36,3.85,5.32,5.84);
      const shift=r?0:.094;
      const greeting=pulse(3.88+shift,.115)-.58*pulse(4.17+shift,.135);
      const earSmile=-pulse(4.98+shift,.118)+.82*pulse(5.24+shift,.095);
      const mood=clamp(.62*joy+.38*(face.Smile??0),0,1);
      const tilt=(8.55+2.45*curious)*hear-6.65*far+3.6*prick+
        settle*((4.9+2.3*mood)*greeting+(6.3+3.7*mood)*earSmile-1.8*mood);
      const turn=(second-first)*(2.3+3.4*hear)+.065*yaw*(first+second);
      out.push(degToRad(clamp(bend(tilt,dt),-12,13)),degToRad(swivel(turn,dt)));
    }
    cue.set(...out);
  };
}
