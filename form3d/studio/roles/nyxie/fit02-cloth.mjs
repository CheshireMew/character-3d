import * as T from 'three';

// Fit02 only. The animated, skinned shell and lining share the same bend in
// metres. Insert it before Form3D samples the surface for contact correction.
function lag(hz,z) {
  const w=2*Math.PI*hz;
  let value=0,speed=0,prev;
  return (goal,dt)=>{
    if(!dt||prev===undefined){prev=value=goal;speed=0;return 0}
    const steps=Math.ceil(240*dt),h=dt/steps;
    for(let j=1;j<=steps;j++){
      const x=prev+(goal-prev)*j/steps;
      speed+=h*(w*w*(x-value)-2*z*w*speed);
      value+=h*speed;
    }
    prev=goal;
    return value-goal;
  };
}

const skirt=`
  // Flex increases below the fitted waist and again below the short skirt.
  // In the centre back the train can move, but keep the leg corridor clear.
  float r=abs(position.x);
  float edge=smoothstep(.124,.242,r);
  float freeSide=max(edge,1.-smoothstep(-.170,-.062,position.z));
  float low=(1.-smoothstep(.189,.862,position.y))*freeSide;
  float high=(1.-smoothstep(.756,.984,position.y))*(1.-low);
  float wave=mix(f12Train.x,f12Train.y,1.-smoothstep(.19,.69,position.y));
  float dx=high*f12Train.w+low*wave;
  float side=position.x/max(r,.160);
  float flare=low*(.25*abs(wave)+f12Train.z);
  transformed.x+=dx+side*flare;
  transformed.y+=low*(.27*side*wave+.32*abs(wave)+.34*flare)
                +high*(.44*abs(dx)+.52*side*dx);
  transformed.z+=low*(.41*side*wave-.48*flare);
`;

const sleeve=`
  // Cuff, elbow joint and fitted bodice remain anchored. The bound sleeve
  // axis goes from the Fit02 forearm pivot to the hand, mirrored on -X.
  float r=abs(position.x);
  float side=sign(position.x);
  vec2 response=side>0.?f12Sleeves.xy:f12Sleeves.zw;
  float rim=smoothstep(.121,.216,r)*(1.-smoothstep(1.188,1.300,position.y))
            *smoothstep(1.075,1.161,position.y);
  vec3 delta=rim*vec3(side*.55*abs(response.x),response.x,.24*abs(response.x));
  vec3 axis=normalize(vec3(side*.106,-.181,.014));
  vec3 v=position-vec3(side*.179,1.126,.037);
  float along=dot(v,axis);
  vec3 radial=v-along*axis;
  float puff=smoothstep(.012,.085,along)*(1.-smoothstep(.103,.155,along))
             *smoothstep(.031,.063,length(radial));
  delta+=puff*radial*response.y;
  transformed+=nxRotate(nxq,delta);
`;

export function installCloth(actor) {
  const {rig,parts}=actor;
  const train={value:new T.Vector4(0,0,0,0)},sleeves={value:new T.Vector4(0,0,0,0)};
  function couple(name,field){
    const m=parts[name].material,old=m.onBeforeCompile,key=m.customProgramCacheKey();
    m.customProgramCacheKey=()=>key+'-f12-fabric-'+name;
    m.onBeforeCompile=function(shader,renderer){
      old.call(this,shader,renderer);
      const raw='vec3 f3dRaw=transformed;';
      const at=shader.vertexShader.includes(raw)?raw:'#include <project_vertex>';
      if(!shader.vertexShader.includes(at))throw Error('Fit02 missing cloth hook '+name);
      Object.assign(shader.uniforms,{f12Train:train,f12Sleeves:sleeves});
      shader.vertexShader='uniform vec4 f12Train,f12Sleeves;\n'+
        shader.vertexShader.replace(at,'{\n'+field+'\n}\n'+at);
    };
    m.needsUpdate=true;
  }
  for(const n of ['Train','Lining','ShortSkirt','Ruffles','BackFacing'])couple(n,skirt);
  for(const n of ['Coat','Lace','ElbowJoin','ElbowFacing','Chiffon'])couple(n,sleeve);
  const upper=lag(1.64,.48),lower=lag(1.06,.44),hem=lag(2.42,.46),loft=lag(1.50,.56);
  const arms=['L','R'].map(s=>({
    elbow:rig['LowerArm_'+s],wrist:rig['Hand_'+s],
    cuff:lag(2.02,.52),silk:lag(1.68,.44)
  }));
  const cap=(x,r)=>r*Math.tanh(x/r);
  const chest=new T.Matrix4(),inverse=parts.Train.skeleton.boneInverses[rig.Chest.userData.nxIndex];
  const edge=installHem(actor);
  let breath=0;
  return state=>{
    const dt=state.dt;
    const c=chest.multiplyMatrices(rig.Chest.matrixWorld,inverse).elements;
    // A twist or sideways shift travels down the train in two waves. The
    // measured chest basis includes the gesturing arm's counterbalance.
    const drive=.38*c[8]+.48*c[4]+.66*rig.Chest.matrixWorld.elements[12];
    const rise=loft(.034*breath+.12*c[9],dt);
    train.value.set(cap(upper(drive,dt),.025),cap(lower(drive,dt),.042),
      cap(Math.abs(rise),.012),cap(hem(drive,dt)*.31,.006));
    const values=[];
    for(const a of arms){
      const elbow=a.elbow.matrixWorld.elements,wrist=a.wrist.matrixWorld.elements;
      const signed=.55*elbow[13]+.11*wrist[13]+.07*elbow[14]+.018*breath;
      const billow=.62*wrist[13]+.22*wrist[14]+.48*wrist[12]+.034*breath;
      values.push(cap(a.cuff(signed,dt),.006),cap(.92*Math.abs(a.silk(billow,dt)),.145));
    }
    sleeves.value.set(...values);
    edge(dt,c);
    breath=state.breath;
  };
}

// Both faces of the long skirt sample one field before Form3D resolves
// knee and ankle contacts. The return at the back follows the edges later.
const sweep=`
   {
     float rim=smoothstep(.144,.254,abs(p.x));
     float rear=1.-smoothstep(-.202,-.080,p.z);
     float freeHem=(1.-smoothstep(.165,.711,p.y))*max(rim,rear);
     float depth=1.-smoothstep(.092,.580,p.y+.108*(rim-rear));
     float bend=mix(nxHem.x,nxHem.y,depth);
     float sideHem=p.x*inversesqrt(p.x*p.x+.012);
     float arcHem=sqrt(bend*bend+.000001)-.001;
     float air=mix(nxHem.z,nxHem.w,depth);
     float spreadHem=.22*arcHem+.31*air;
     slip+=freeHem*vec3(bend+sideHem*spreadHem,
        .295*(arcHem+sideHem*bend)+.65*air,
        .33*sideHem*bend-.64*spreadHem);
   }
`;

function installHem({parts,rig}){
  const hem={value:new T.Vector4(0,0,0,0)};
  for(const id of ['Train','Lining']){
    const mat=parts[id].material,prev=mat.onBeforeCompile,key=mat.customProgramCacheKey();
    mat.customProgramCacheKey=()=>key+'-hem18';
    mat.onBeforeCompile=function(shader,renderer){
      prev.call(this,shader,renderer);
      const hook='slip.y=max(slip.y,min(.0,.006-fitted.y));';
      if(!shader.vertexShader.includes(hook)||!shader.uniforms.nxDrape)
        throw Error('Fit02 skirt surface missing on '+id);
      shader.uniforms.nxHem=hem;
      shader.vertexShader='uniform vec4 nxHem;\n'+shader.vertexShader.replace(hook,hook+sweep);
    };
    mat.needsUpdate=true;
  }

  let upper,middle,lower,air,fall;
  return (dt,c)=>{
    const drive=.39*c[8]+.26*c[4]+.52*rig.Hips.matrixWorld.elements[12];
    if(!dt||upper===undefined){
      upper=middle=lower=drive;
      air=fall=0;
      hem.value.set(0,0,0,0);
      return;
    }
    // Successive time constants propagate the actual turn down the train.
    // When the pose is held, each stage converges without another swing.
    const follow=(x,target,tau)=>x+(target-x)*-Math.expm1(-dt/tau);
    upper=follow(upper,drive,.043);
    middle=follow(middle,upper,.109);
    lower=follow(lower,middle,.134);
    const mid=.017*Math.tanh((middle-upper)/.022);
    const tip=.031*Math.tanh((lower-upper)/.035);
    air=follow(air,.40*(Math.hypot(.001,tip)-.001),.079);
    fall=follow(fall,air,.121);
    hem.value.set(mid,tip,air,fall);
  };
}
