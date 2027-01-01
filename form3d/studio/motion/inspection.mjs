// Measurements are in the actor's bind frame (metres, +Y up, +Z forward).
// Only the diagnostic path reads vertices. Use the same dual quaternions as
// the skinning shader, including hemisphere alignment at 180 degrees.
import {Quaternion, Vector3} from 'three';

const deg=180/Math.PI;
const rounded=n=>Math.round(n*1000)/1000;
const sides=['L','R'];

export function lowestPatch(actor){
  const samples=[];
  for(const part of ['Shoes','Hands','Nails']){
    const {position,skinIndex,skinWeight}=actor.parts[part].geometry.attributes;
    for(let i=0;i<position.count;i++){
      const x=position.getX(i),y=position.getY(i),z=position.getZ(i);
      let key;
      if(part==='Shoes'){
        if(y>.025)continue;
        key=(x>0?'L':'R')+(z<.1?'Heel':'Toe');
      }else{
        const bone=actor.data.bones[skinIndex.getX(i)];
        if(!bone.endsWith('Distal_R')||skinWeight.getX(i)<.999)continue;
        key=bone==='IndexDistal_R'?'index':bone==='MiddleDistal_R'?'middle':'other'
      }
      const ids=[],weights=[];
      for(let k=0;k<4;k++){
        const w=skinWeight.getComponent(i,k);
        if(w>0){ids.push(8*skinIndex.getComponent(i,k));weights.push(w)}
      }
      if(!ids.length)throw Error('接触面没有蒙皮 '+part);
      samples.push({x,y,z,ids,weights,key})
    }
  }
  const keys=['LHeel','LToe','RHeel','RToe','index','middle','other'];
  if(!keys.every(k=>samples.some(p=>p.key===k)))throw Error('缺少鞋底或指尖的接触面');
  return ()=>{
    const buf=actor.skin.texture.image.data,low=Object.fromEntries(keys.map(k=>[k,Infinity]));
    for(const p of samples){
      const {ids,weights,x,y,z}=p,j=ids[0];
      let a=0,b=0,c=0,d=0,e=0,f=0,g=0,h=0;
      for(let k=0;k<ids.length;k++){
        const i=ids[k];
        const w=k&&buf[j]*buf[i]+buf[j+1]*buf[i+1]+buf[j+2]*buf[i+2]+buf[j+3]*buf[i+3]<0?-weights[k]:weights[k];
        a+=w*buf[i];b+=w*buf[i+1];c+=w*buf[i+2];d+=w*buf[i+3];
        e+=w*buf[i+4];f+=w*buf[i+5];g+=w*buf[i+6];h+=w*buf[i+7]
      }
      const height=y+2*(c*(b*z-c*y+d*x)-a*(a*y-b*x+d*z)+d*f-h*b+c*e-a*g)/(a*a+b*b+c*c+d*d);
      low[p.key]=Math.min(low[p.key],height*1000)
    }
    if(!Object.values(low).every(Number.isFinite))throw Error('接触面坐标异常');
    return low
  }
}

function legReader(actor,side){
  const bones=['UpperLeg','LowerLeg','Foot'].map(k=>actor.rig[k+'_'+side]);
  const [hip,knee,foot]=bones;
  const bind=bones.map(b=>actor.skin.palette.inverses[b.userData.nxIndex].clone().invert());
  const [h,k,a]=bind.map(m=>new Vector3().setFromMatrixPosition(m));
  const pitch=v=>Math.atan2(v.z,v.y)*deg;
  const lean=v=>Math.atan2(v.x,Math.hypot(v.y,v.z))*deg;
  const limb=k.clone().sub(a),basePitch=pitch(limb),baseLean=lean(limb);
  const baseRot=new Quaternion().setFromRotationMatrix(bind[2]),inv=new Quaternion();
  const thighAxis=k.clone().sub(h).normalize(),relative=new Quaternion();
  const thighRest=new Quaternion().setFromRotationMatrix(bind[0]).normalize().invert();
  const upper=new Vector3();
  return ()=>{
    h.setFromMatrixPosition(hip.matrixWorld);
    k.setFromMatrixPosition(knee.matrixWorld);
    a.setFromMatrixPosition(foot.matrixWorld);
    const kneeFlexion=upper.subVectors(k,h).angleTo(limb.subVectors(a,k))*deg;
    inv.setFromRotationMatrix(foot.matrixWorld).normalize().invert().premultiply(baseRot);
    // Project the thigh rotation in the shoe frame onto the bind thigh axis.
    // A whole-body turn cancels out, as does a pure swing of the knee.
    relative.setFromRotationMatrix(hip.matrixWorld).normalize().multiply(thighRest).premultiply(inv);
    const twist=relative.x*thighAxis.x+relative.y*thighAxis.y+relative.z*thighAxis.z;
    const thighRollDeg=2*Math.atan2(Math.abs(twist),Math.abs(relative.w))*deg;
    limb.negate().applyQuaternion(inv);
    return {pitch:pitch(limb)-basePitch,lean:lean(limb)-baseLean,kneeFlexion,thighRollDeg,
      x:a.x/actor.scale,z:a.z/actor.scale}
  }
}

// Cross-layer tests cannot catch a single surface folding over its own
// print. Track sudden elongation of short edges in the final fitted mesh.
// The first pose of each shot is the reference, so fixed tailoring and
// unit conversions in an imported bind mesh do not produce false alarms.
export function clothReader(nodes,limits){
  const parts=nodes.filter(n=>n.rank>0&&!n.options.rigid);
  const risks=new Map();
  let start;
  function visit(frame,cut){
    if(start==null||cut){
      start=frame;
      for(const n of parts){
        const buf=reference.get(n)??new Float32Array(n.position.length);
        buf.set(n.position);reference.set(n,buf)
      }
      return
    }
    for(const n of parts){
      const {position:v,f}=n,base=reference.get(n);
      let max=0,edge;
      for(let j=0;j<f.length;j++){
        const a=3*f[j],b=3*f[j%3===2?j-2:j+1];
        const now=(v[a]-v[b])**2+(v[a+1]-v[b+1])**2+(v[a+2]-v[b+2])**2;
        if(now<min2)continue;
        const was=(base[a]-base[b])**2+(base[a+1]-base[b+1])**2+(base[a+2]-base[b+2])**2;
        if(was<.003**2||was>.04**2||now<was*ratio2||now<=was*max)continue;
        const beforeMM=1000*Math.sqrt(was),afterMM=1000*Math.sqrt(now);
        if(afterMM-beforeMM<limits.edgeGrowthMM)continue;
        max=now/was;
        edge={part:n.name,frame,referenceFrame:start,vertices:[a/3,b/3],
          beforeMM:rounded(beforeMM),afterMM:rounded(afterMM),ratio:rounded(Math.sqrt(max))}
      }
      if(!edge)continue;
      const prev=risks.get(n);
      if(!prev||prev.ratio<edge.ratio)risks.set(n,{...edge,samples:(prev?.samples??0)+1});
      else prev.samples++
    }
  }
  const reference=new Map(),min2=(.003+limits.edgeGrowthMM/1000)**2,ratio2=limits.edgeStretch**2;
  return {visit,result:()=>[...risks.values()]}
}

export function probes(actor){
  const ground=lowestPatch(actor),legs=sides.map(s=>legReader(actor,s));
  let seam=null;
  actor.inspectSeams=({constraints,corrections,delta})=>{
    let pin=0;
    for(let j=0;j<delta.length;j+=3)pin=Math.max(pin,delta[j]**2+delta[j+1]**2+delta[j+2]**2);
    seam={constraints,corrections,offset:Math.sqrt(pin)*1000}
  };
  return ()=>{
    const low=ground(),measures={seam,fingerMM:Math.min(low.index,low.middle,low.other),
      supportGapMM:Math.max(low.index,low.middle)};
    seam=null;
    for(let i=0;i<2;i++){
      const side=sides[i];
      measures[side]={...legs[i](),heelMM:low[side+'Heel'],toeMM:low[side+'Toe']}
    }
    return measures
  }
}

// Estimate an additive root translation for an in-place walk. Derive each
// increment only from feet flat in BOTH frames. Interpolate unobserved
// increments across the short roll between heel strike and toe off.
export function walkTravel(poses,band){
  const steps=[];
  for(let i=1;i<poses.length;i++){
    const flat=p=>Math.max(Math.abs(p.heelMM),Math.abs(p.toeMM))<=band;
    let x=0,z=0,n=0;
    for(const side of sides){
      const a=poses[i-1][side],b=poses[i][side];
      if(!flat(a)||!flat(b))continue;
      x+=a.x-b.x;z+=a.z-b.z;n++
    }
    steps.push(n?[x/n,z/n]:null)
  }
  const observed=steps.filter(Boolean).length;
  if(!observed)return null;
  let x=0,z=0;
  const offsetsXZmm=[[0,0]];
  for(let i=0;i<steps.length;){
    let j=i;
    while(j<steps.length&&!steps[j])j++;
    const a=steps[i-1]??steps[j],b=steps[j]??a;
    for(let k=i;k<=j&&k<steps.length;k++){
      const t=(k-i+1)/(j-i+1);
      x+=(a[0]+(b[0]-a[0])*t)*1000;
      z+=(a[1]+(b[1]-a[1])*t)*1000;
      offsetsXZmm.push([rounded(x),rounded(z)])
    }
    i=j+1
  }
  return {observed,inferred:steps.length-observed,offsetsXZmm}
}

// These are rig-specific review thresholds, never targets for clamping a pose.
export function audit(limits){
  const peaks={},warnings={};
  const stance={};
  let samples=0,prev=null,supportFrames=0,seamFrames=0,constraints=0;
  function record(key,value,frame,limit=Infinity){
    if(!Number.isFinite(value))throw Error('姿势读数异常 '+key+' / '+frame);
    if(!peaks[key]||peaks[key].value<value)peaks[key]={value,frame};
    if(value>limit){
      const warning=warnings[key]??={first:frame,count:0,limit};
      warning.count++;warning.last=frame
    }
  }
  function visit(m,frame,dt,support=0){
    samples++;
    if(m.seam){
      constraints=m.seam.constraints;seamFrames++;
      record('seamCorrectionMM',m.seam.offset,frame);
      record('seamCorrections',m.seam.corrections,frame)
    }
    if(support>=.995){
      supportFrames++;
      record('fingerGapMM',Math.max(0,m.supportGapMM),frame,limits.fingerGapMM)
    }
    record('fingerBelowMM',Math.max(0,-m.fingerMM),frame,limits.belowMM);
    for(const side of sides){
      const {pitch,lean,kneeFlexion,heelMM,toeMM,x,z}=m[side];
      const put=(key,v)=>record(side+'.'+key,v,frame,limits[key]);
      put('backDeg',Math.max(0,-pitch));put('forwardDeg',Math.max(0,pitch));
      put('sideDeg',Math.abs(lean));put('kneeDeg',kneeFlexion);
      put('belowMM',Math.max(0,-Math.min(heelMM,toeMM)));
      // Ground a foot only while BOTH patches touch. A rolling toe, a jump,
      // a skipped sample or a fresh clip ends the previous support interval.
      if(dt<=0||!prev)stance[side]=null;
      if(Math.max(Math.abs(heelMM),Math.abs(toeMM))<=limits.flatBandMM){
        if(kneeFlexion<35 && m[side].thighRollDeg!=null)put('thighRollDeg',m[side].thighRollDeg);
        const ref=stance[side]??={x,z,at:frame};
        if(frame-ref.at>=2)put('flatDriftMM',1000*Math.hypot(x-ref.x,z-ref.z))
      }else stance[side]=null;
      if(prev&&dt>0)put('ankleDegPerSecond',Math.hypot(lean-prev[side].lean,pitch-prev[side].pitch)/dt)
    }
    prev=m
  }
  function result(){
    const maxima=Object.fromEntries(Object.entries(peaks).map(([k,v])=>[k,{frame:v.frame,value:rounded(v.value)}]));
    return {samples,maxima,warnings,supportFrames,seamFrames,constraints}
  }
  return {visit,result,visitAim:(distance,frame)=>record('aimPx',distance,frame),
    visitContacts:(c,frame)=>{
      record('initialOverlapMM',c.beforeMM,frame);
      record('residualMM',c.afterMM,frame,limits.residualMM)
    }}
}
