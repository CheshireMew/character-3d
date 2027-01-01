import * as T from 'three';
import {smooth} from './reactions14.mjs';
import { v, M, R } from './reactionMath.mjs';

// A fitted opaque upper sleeve under the split cape. Cut the panel on the
// upper-arm loops, reuse their DQ weights and corrective deltas, and end
// inside the sheer puff. The source body and its textures remain intact.
export function innerSleeves(actor){
  const skin=actor.parts.Body,src=skin.geometry,att=src.attributes;
  const neck=v(.094,1.305,.038),axis=v(.085,-.179,-.001).normalize();
  const geo=new T.BufferGeometry(),offset=new Float32Array(att.position.count);
  const tmp=v(),indices=[];
  for(let i=0;i<offset.length;i++){
    tmp.fromBufferAttribute(att.position,i);tmp.x=Math.abs(tmp.x);
    // The medial shoulder shares positions with the torso. Begin the
    // lining at the armhole so it cannot extend through the bodice.
    if(tmp.x<.106)continue;
    const along=tmp.sub(neck).dot(axis);
    const radius=tmp.addScaledVector(axis,-along).length();
    if(radius>.048||along<-.043||along>.181)continue;
    const head=smooth((along+.043)/.022),cuff=smooth((.176-along)/.016);
    offset[i]=head*cuff*(.0028+.0008*smooth((along-.139)/.016))
  }
  for(let i=0;i<src.index.count;i+=3){
    const a=src.index.getX(i),b=src.index.getX(i+1),c=src.index.getX(i+2);
    if(offset[a]&&offset[b]&&offset[c])indices.push(a,b,c)
  }
  for(const key of ['position','normal','skinIndex','skinWeight'])geo.setAttribute(key,att[key]);
  geo.setAttribute('easeOut',new T.BufferAttribute(offset,1));
  geo.setIndex(indices);geo.morphAttributes=src.morphAttributes;
  geo.morphTargetsRelative=src.morphTargetsRelative;
  const mat=new T.MeshStandardMaterial({color:0x1b1925,roughness:.97,side:T.DoubleSide});
  const coat=actor.parts.Coat.material;
  // Capture DQ and material styling before the separate cape pass is installed.
  const compileInner=coat.onBeforeCompile.bind(coat);
  mat.customProgramCacheKey=()=> 'nx-upper-sleeve-17';
  mat.onBeforeCompile=(shader,renderer)=>{
    compileInner(shader,renderer);
    shader.vertexShader='attribute float easeOut;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\ntransformed+=normal*easeOut;')
  };
  const obj=new T.SkinnedMesh(geo,mat);
  obj.name='NX_InnerSleeves';obj.frustumCulled=false;
  obj.bind(skin.skeleton,skin.bindMatrix);
  obj.morphTargetInfluences=skin.morphTargetInfluences;
  obj.visible=false;skin.parent.add(obj);
  return obj
}
// The cape and blouse share an atlas and a draw call. Join the split UV
// seams for classification only; only the island reaching the shoulder
// tips may ride up with the sleeve. No dependence on GLB vertex ordering.
export function capePanel(geo){
  const p=geo.attributes.position,tri=geo.index.array,roots=new Int32Array(p.count);
  const canonical=new Map();
  let tip=0;
  function root(i){
    while(roots[i]!==i){roots[i]=roots[roots[i]];i=roots[i]}
    return i
  }
  for(let i=0;i<p.count;i++){
    const x=Math.round(p.getX(i)*1e5),y=Math.round(p.getY(i)*1e5),z=Math.round(p.getZ(i)*1e5);
    const key=x+65536*(y+262144*z);
    roots[i]=canonical.get(key)??i;
    if(roots[i]===i)canonical.set(key,i);
    if(p.getX(i)>p.getX(tip))tip=i
  }
  for(let i=0;i<tri.length;i+=3){
    const a=root(tri[i]);roots[root(tri[i+1])]=a;roots[root(tri[i+2])]=a
  }
  const selected=root(tip),mask=new Uint8Array(p.count);
  for(let i=0;i<p.count;i++)mask[i]=+(root(i)===selected);
  geo.setAttribute('nxCapePanel',new T.BufferAttribute(mask,1))
}

// Resolve the sleeve in the current arm's bending plane, not along a
// camera axis. Distances below are metres on the Nyxie-06 bind mesh.
const sleeveShader=`
struct NxArm {
  mat4 motion;
  vec3 root,axis,shoulder,elbow,upper,fore,bend,lag;
  float angle;
};
uniform NxArm nxArms[2];
uniform vec2 nxCapeFit;
#ifdef NX_CAPE
attribute float nxCapePanel;
#endif
vec3 nxSafeUnit(vec3 a){return a*inversesqrt(max(1e-14,dot(a,a)));}
float nxPositive(float x,float width2){return .5*(sqrt(x*x+width2)+x);}
#ifdef NX_ROLLED_HEM
  attribute float _nxhem;
#endif
vec3 nxDressArm(NxArm a,vec3 p,vec3 point){
  #ifdef NX_CAPE
    if(nxCapePanel<.5)return point;
  #endif
  vec3 offset=p-a.root;
  float along=dot(offset,a.axis);
  float radius=length(offset-a.axis*along);
  float flex=smoothstep(29.,99.,a.angle);
  float lean=nxCapeFit.y;
  vec3 carry=(a.motion*vec4(p,1.)).xyz;

  #ifdef NX_PUFF
    // Keep the sewn ring on the upper arm. Gather only the inside of
    // the elbow and the part of the bell sweeping past the front panel.
    float seam=1.-smoothstep(.127,.192,along);
    float front=dot(carry-a.shoulder,a.bend);
    point=mix(point,carry,seam)-a.upper*(.073*flex*smoothstep(-.021,.067,front)*seam);
    vec3 radial=point-a.shoulder;
    radial-=a.upper*dot(radial,a.upper);
    float r=length(radial);
    point-=radial*.74*max(0.,r-.034)/max(.001,r)*(1.-smoothstep(.183,.223,along));
    vec3 sleeve=point-a.elbow;
    sleeve-=a.fore*dot(sleeve,a.fore);
    float d=length(sleeve);
    float inside=smoothstep(.227,.322,along)*(1.-smoothstep(.124,.20,r))
                *smoothstep(.001,.038,-dot(sleeve,a.upper));
    float gather=smoothstep(.170,.225,along)*smoothstep(32.,75.,a.angle)
                *max(1.-smoothstep(.076,.140,r),inside);
    point-=sleeve*.878*max(0.,d-.038)/max(.001,d)*gather;
  #else
    #ifdef NX_CAPE
      // Carry the hem when the torso tips over. Keep the collar fixed.
      float panel=smoothstep(.022,.085,along)*smoothstep(.042,.094,abs(p.x))
                  *(1.-smoothstep(.097,.183,radius));
      point=mix(point,carry,panel*(.09+.84*lean));
      // Apply inertia before arm clearance, only below the anchored shoulder seam.
      point+=a.lag*panel*smoothstep(.042,.148,along);
    #endif
    vec3 local=point-a.shoulder;
    float t=dot(local,a.upper);
    vec3 radial=local-a.upper*t;
    float r=length(radial);
    float follow=1.;
    float clearance;
    #ifdef NX_CAPE
      follow=smoothstep(.035,.071,abs(p.x))*smoothstep(-.014,.094,along);
      // Preserve separation between the piping and the dark facing.
      float wall=(.071+.48*clamp(radius-.070,-.021,.026))*smoothstep(.012,.111,t)+.002;
      vec3 axis=nxSafeUnit(carry-a.shoulder-a.upper*along);
      float edge=lean*smoothstep(.073,.14,p.z)*(1.-smoothstep(.084,.174,abs(p.x)));
      axis=nxSafeUnit(mix(axis,nxSafeUnit(a.motion[2].xyz),.83*edge));
      float pressure=smoothstep(.001,.040,r)*(1.-lean);
      axis=nxSafeUnit(mix(axis,nxSafeUnit(radial),pressure));
      point+=axis*follow*nxPositive(wall-dot(axis,radial),.00006);
      clearance=.064+.48*clamp(.152-along,-.019,.034);
    #else
      // Both ruffles are inside the cape but outside the sheer sleeve.
      float medial=smoothstep(.017,.055,along*.429+.094-abs(p.x));
      float spread=.58;
      #ifdef NX_ROLLED_HEM
        // Leave the attachment exactly on the facing. Let the two flounces
        // open out, without pinching the crests flat against the upper arm.
        float freeEdge=smoothstep(.04,.89,_nxhem);
        spread+=.32*freeEdge*(1.-.55*medial);
      #endif
      float goal=(.051+spread*(r-.048))*(1.-.22*medial);
      point+=radial*(goal/max(.0001,r)-1.);
      float deep=smoothstep(112.,134.,a.angle);
      clearance=.056-.008*deep+(.35-.225*deep)*clamp(.176-along,-.022,.050);
    #endif
    // Distance from the front of the opening to the swept forearm.
    // The rim rolls up the upper arm. Its two frills turn in underneath.
    float c=dot(a.upper,a.fore),s=sqrt(max(.2,1.-c*c));
    float forward=dot(point-a.shoulder,a.bend),u=dot(point-a.elbow,a.fore);
    vec3 q=point-a.elbow;
    float span2=max(0.,dot(q,q)-(t-.198)*(t-.198)-forward*forward);
    float distanceToFold=(.198-t)*s+c*forward;
    float lift=min(.15,nxPositive(clearance-7.5*span2-distanceToFold,.00013)/s);
    lift*=flex*smoothstep(-.028,.012,u)*smoothstep(-.038,.01,forward);
    #ifdef NX_FRILL
      lift=max(lift,.038*flex*smoothstep(-.06,.081,forward)*smoothstep(.024,.148,t));
      #ifdef NX_SEWN_FRILL
        // The second gathered edge sits below the dark cape hem, even in a wave.
        float hem=smoothstep(.106,.178,along);
        lift*=1.-.51*hem;
        lift-=.016*flex*hem;
        #ifdef NX_ROLLED_HEM
          // Shorten the inside of the bend. Keep the outside free to flare.
          lift+=.009*freeEdge*flex*smoothstep(-.031,.057,forward);
        #endif
      #endif
    #endif
    point-=a.upper*lift*follow;
    #ifdef NX_CAPE
      // Let the embroidered corner hang from the straight arm in a
      // deep fold so the facing cannot roll over the silver piping.
      float hang=lean*(1.-flex)*smoothstep(.061,.114,p.z)*smoothstep(.014,.110,along);
      point=mix(point,carry,.91*hang);
    #endif
  #endif
  return point;
}`;
export function fitSleeves(actor){
  const inverse=actor.meshes[0].skeleton.boneInverses;
  const bind=b=>inverse[b.userData.nxIndex];
  const rest=b=>v().setFromMatrixPosition(bind(b).clone().invert());
  const arms=['R','L'].map(side=>{
    const joint=name=>actor.rig[name+'_'+side];
    const shoulder=joint('UpperArm'),elbow=joint('LowerArm'),wrist=joint('Hand');
    const root=rest(shoulder),axis=rest(elbow).sub(root).normalize();
    const state={root,axis,motion:new M(),shoulder:v(),elbow:v(),upper:v(),fore:v(),bend:v(),lag:v(),angle:0};
    return {shoulder,elbow,wrist,state,previous:v(),velocity:v(),ready:false}
  });
  const space=new M(),local=new M(),up=v(),blend=new T.Vector2();
  const nxArms={value:arms.map(a=>a.state)},nxCapeFit={value:blend};
  capePanel(actor.parts.Coat.geometry);
  const sewn=actor.sewnOutfit;
  const panels=[['Coat','CAPE'],['Lace','FRILL']];
  if(sewn)panels.push(['ElbowJoin','FRILL'],['ElbowFacing','FRILL']);
  else panels.push(['Chiffon','PUFF']);
  for(const [part,type] of panels){
    const mat=actor.parts[part].material,prev=mat.onBeforeCompile,key=mat.customProgramCacheKey();
    const rolled=part==='Lace'&&actor.parts[part].geometry.hasAttribute('_nxhem');
    mat.customProgramCacheKey=()=>key+'-sleeve16-'+part+(sewn?'-sewn':'')+(rolled?'-rolled':'');
    mat.onBeforeCompile=(shader,renderer)=>{
      prev.call(mat,shader,renderer);
      Object.assign(shader.uniforms,{nxArms,nxCapeFit});
      // The final fit against torso and skirt runs after this arm fit.
      shader.vertexShader=(rolled?'#define NX_ROLLED_HEM\n':'')+
        (sewn&&type==='FRILL'?'#define NX_SEWN_FRILL\n':'')+
        '#define NX_'+type+'\n'+sleeveShader+'\n'+shader.vertexShader.replace(
        '#include <displacementmap_vertex>',`#include <displacementmap_vertex>
        if(nxCapeFit.x>0.){
          vec3 draped=nxDressArm(nxArms[position.x>0.?1:0],position,transformed);
          transformed=mix(transformed,draped,nxCapeFit.x);
        }`)
    }
  }
  const cap=(actor.data.wardrobe?.motion?.capeLagMM??0)*.001;
  const prepare=(amount,dt)=>{
    blend.x=amount;
    if(!amount)return;
    space.copy(actor.scene.matrixWorld).invert();
    const chest=actor.rig.Chest;
    local.multiplyMatrices(space,chest.matrixWorld).multiply(bind(chest));
    blend.y=1-smooth((up.set(0,1,0).transformDirection(local).y-.31)/.41);
    for(const arm of arms){
      const {shoulder,elbow,wrist,state:s}=arm;
      s.motion.multiplyMatrices(space,shoulder.matrixWorld).multiply(bind(shoulder));
      s.shoulder.copy(s.root).applyMatrix4(s.motion);
      s.elbow.setFromMatrixPosition(elbow.matrixWorld).applyMatrix4(space);
      s.upper.subVectors(s.elbow,s.shoulder).normalize();
      s.fore.setFromMatrixPosition(wrist.matrixWorld).applyMatrix4(space).sub(s.elbow).normalize();
      s.bend.copy(s.fore).addScaledVector(s.upper,-s.upper.dot(s.fore)).normalize();
      s.angle=s.upper.angleTo(s.fore)/R;
      function integrate(){
        if(!arm.ready||actor.cloth.cold){
          arm.velocity.set(0,0,0);s.lag.set(0,0,0)
        }else if(cap&&dt>0){
          const speed=v().subVectors(s.elbow,arm.previous).multiplyScalar(1/dt);
          const impulse=speed.clone().sub(arm.velocity).clampLength(0,20*dt);
          s.lag.multiplyScalar(Math.exp(-dt*16)).addScaledVector(impulse,-.0055).clampLength(0,cap);
          arm.velocity.copy(speed)
        }
        arm.previous.copy(s.elbow)
      }
      const take=actor.cloth.take;
      if(take)take.integrate('sleeve'+arms.indexOf(arm),[arm.velocity,arm.previous,s.lag],integrate);
      else integrate();
      arm.ready=true
    }
  }
  return Object.assign(prepare,{nxArms,nxCapeFit})
}
