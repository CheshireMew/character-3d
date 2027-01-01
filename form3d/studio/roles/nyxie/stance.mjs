// Gold10 / HairFlow41. Bind-space edits are shared by the studio and the
// editable GLB. The rest of the wardrobe and all other clips stay authored.
export const stanceId='ankles-turn-02';

// The source rig rolls each femur to place the knee pole. That roll can
// exceed 30 degrees while the sole stays planted. Keep the knee and foot
// trajectories, but use the shoe's forward direction for stocking rotation.
// Only the two parent-local tracks change. The shin skin is a child of Foot.
export function alignStockingRoll(T,actor){
  const {rig,clips}=actor;
  const inv=actor.meshes[0].skeleton.boneInverses;
  const bind=k=>inv[rig[k].userData.nxIndex].clone().invert();
  const rot=k=>new T.Quaternion().setFromRotationMatrix(bind(k)).normalize();
  const pos=k=>new T.Vector3().setFromMatrixPosition(bind(k));
  const root=rot('Root'),up=new T.Vector3(0,1,0);
  const read=(track,i)=>new T.Quaternion().fromArray(track.values,i*4).normalize();
  function write(track,i,q){
    if(i&&q.dot(read(track,i-1))<0)q.set(-q.x,-q.y,-q.z,-q.w);
    q.toArray(track.values,4*i)
  }
  for(const side of ['L','R']){
    const thigh='UpperLeg_'+side,shin='LowerLeg_'+side,foot='Foot_'+side;
    const axis=pos(shin).sub(pos(thigh)).normalize();
    const rest=rot(thigh),inverse=rest.clone().invert(),sole=rot(foot).invert();
    for(const [code,clip] of Object.entries(clips)){
      if(code==='turn')continue; // already solved in alignTurn
      const tracks=['Hips',thigh,shin,foot].map(k=>clip.tracks.find(t=>t.name===rig[k].name+'.quaternion'));
      const [hips,upper,lower,shoe]=tracks;
      if(!hips||!tracks.every(t=>t&&t.times.length===hips.times.length&&
        t.times.every((x,i)=>x===hips.times[i])))continue;
      // Multiple glTF channels may share an accessor.
      upper.values=upper.values.slice();lower.values=lower.values.slice();
      for(let i=0;i<hips.times.length;i++){
        const pelvis=root.clone().multiply(read(hips,i));
        const original=pelvis.clone().multiply(read(upper,i));
        const calf=original.clone().multiply(read(lower,i));
        const heading=new T.Vector3(0,0,1).applyQuaternion(calf.clone().multiply(read(shoe,i)).multiply(sole));
        const yaw=new T.Quaternion().setFromAxisAngle(up,Math.atan2(heading.x,heading.z));
        const bent=axis.clone().applyQuaternion(original.multiply(inverse));
        const solved=new T.Quaternion().setFromUnitVectors(axis.clone().applyQuaternion(yaw),bent)
          .multiply(yaw).multiply(rest).normalize();
        write(upper,i,pelvis.invert().multiply(solved));
        write(lower,i,solved.invert().multiply(calf))
      }
    }
  }
}

function ease(a,b,x){
  const t=Math.max(0,Math.min(1,(x-a)/(b-a)));
  return t*t*(3-2*t)
}

// Cross-sections in millimetres. Keep the original section widths, sole
// height, forefoot and toe box. Match the sock to the body through the heel.
function lateral(x,y,z){
  const heel=2.3*(1-ease(54,130,z));
  const ankle=5.6*ease(85,176,y)*(1-ease(192,322,y));
  const calf=3.5*ease(288,430,y)*(1-ease(465,574,y));
  return Math.sign(x)*(heel*(1-ease(110,176,y))+ankle-calf)
}
function shape({position,normal,tangent}){
  for(let i=0;i<position.length;i+=3){
    const x=1000*position[i],y=1000*position[i+1],z=1000*position[i+2];
    if(y>=575)continue;
    const offset=lateral(x,y,z);
    if(!offset)continue;
    const dy=lateral(x,y+.5,z)-lateral(x,y-.5,z);
    const dz=lateral(x,y,z+.5)-lateral(x,y,z-.5);
    position[i]+=offset*.001;
    // Shear tangents and use the inverse transpose for the split normals.
    const nx=normal[i],ny=normal[i+1]-nx*dy,nz=normal[i+2]-nx*dz;
    const n=Math.hypot(nx,ny,nz)||1;
    normal[i]=nx/n;normal[i+1]=ny/n;normal[i+2]=nz/n;
    if(tangent){
      const j=i/3*4,ty=tangent[j+1],tz=tangent[j+2],tx=tangent[j]+ty*dy+tz*dz;
      const t=Math.hypot(tx,ty,tz)||1;
      tangent[j]=tx/t;tangent[j+1]=ty/t;tangent[j+2]=tz/t;
    }
  }
}

// The stocking and foot have different tessellation. Measure the medial and
// lateral edges on horizontal cuts (mm), including triangles spanning a cut.
// Fit both edges, never just the midpoint. Protect toes, heel and calf.
function taper({position:p,index,normal,tangent},sock){
  const low=sock?86:100,high=314;
  for(const sign of [-1,1]){
    const lo=new Float64Array(high+1).fill(Infinity),hi=new Float64Array(high+1).fill(-Infinity);
    for(let j=0;j<index.length;j++){
      const a=3*index[j],b=3*index[j%3===2?j-2:j+1];
      const y0=p[a+1]*1000,y1=p[b+1]*1000;
      if(y1<=y0||y0>high||y1<low||p[a]*sign<=0)continue;
      const first=Math.max(low,Math.ceil(y0)),last=Math.min(high,Math.floor(y1));
      for(let y=first;y<=last;y++){
        const x=sign*1000*(p[a]+(p[b]-p[a])*(y-y0)/(y1-y0));
        lo[y]=Math.min(lo[y],x);hi[y]=Math.max(hi[y],x)
      }
    }
    const scale=new Float64Array(high+1),bias=new Float64Array(high+1);
    for(let y=low;y<=high;y++){
      let left=0,right=0,sum=0;
      for(let h=Math.max(low,y-6);h<=Math.min(high,y+6);h++){
        const w=7-Math.abs(h-y);
        left+=w*lo[h];right+=w*hi[h];sum+=w
      }
      const center=(right+left)/(2*sum),half=(right-left)/(2*sum);
      if(!Number.isFinite(half)||half<1)throw Error('Missing ankle section');
      const target=45.15+.007*(y-134);
      const radius=sock?20.2+Math.max(0,y-153)**2/3550:16.75+Math.max(0,y-186)**2/3000;
      const mix=ease(low,sock?138:123,y)*(1-ease(242,high,y));
      scale[y]=1+mix*(radius/half-1);
      bias[y]=sign*mix*(target-center*radius/half)
    }
    for(let i=0;i<p.length;i+=3){
      const x=p[i]*1000,y=p[i+1]*1000;
      if(sign*x<=0||y<=low||y>=high)continue;
      const j=Math.floor(y),t=y-j;
      const sx=scale[j]*(1-t)+scale[j+1]*t;
      const sy=x*(scale[j+1]-scale[j])+bias[j+1]-bias[j];
      p[i]=(x*sx+bias[j]*(1-t)+bias[j+1]*t)*.001;
      const nx=normal[i]/sx,ny=normal[i+1]-nx*sy,nz=normal[i+2],n=Math.hypot(nx,ny,nz)||1;
      normal[i]=nx/n;normal[i+1]=ny/n;normal[i+2]=nz/n;
      if(tangent){
        const k=i/3*4,ty=tangent[k+1],tz=tangent[k+2],tx=tangent[k]*sx+ty*sy;
        const r=Math.hypot(tx,ty,tz)||1;
        tangent[k]=tx/r;tangent[k+1]=ty/r;tangent[k+2]=tz/r
      }
    }
  }
}

export function fitStance(T,{meta,parts,bind,tracks}){
  if(meta.atelier?.master!=='Nyxie-Gold10-HairFlow41.blend'||meta.stance===stanceId)return;
  if(meta.stance!=='ankles-turn-01'){
    alignTurn(T,bind,tracks);
    for(const key of ['Body','Hosiery','Shoes'])shape(parts[key]);
  }
  taper(parts.Body,false);
  taper(parts.Hosiery,true);
  meta.stance=stanceId
}
function alignTurn(T,bind,tracks){
  const V=T.Vector3,Q=T.Quaternion;
  const pos=k=>new V().setFromMatrixPosition(bind[k]);
  const rot=k=>new Q().setFromRotationMatrix(bind[k]).normalize();
  const track=(k,p='quaternion')=>tracks[k+'.'+p];
  const read=(k,i)=>new Q().fromArray(track(k),4*i).normalize();
  const sample=(k,i)=>new V().fromArray(track(k,'position'),3*i);
  const count=track('Hips').length/4;
  const hips0=sample('Hips',0),rootQ=rot('Root');
  for(const side of ['R','L']){
    const thigh='UpperLeg_'+side,shin='LowerLeg_'+side,foot='Foot_'+side,skin='ShinSkin_'+side;
    const hip0=pos(thigh),knee0=pos(shin),ankle0=pos(foot);
    const upper=knee0.clone().sub(hip0),lower=ankle0.clone().sub(knee0);
    const a=upper.length(),b=lower.length();
    const pivot=hip0.clone().sub(pos('Hips'));
    const hipQ=rot('Hips'),u0=rot(thigh),l0=rot(shin),f0=rot(foot),s0=rot(skin);
    const unitX=new V(1,0,0);
    // Preserve the knee's lateral offset in the rest bend plane. Additional
    // flexion goes forward, without spinning the femur about its own axis.
    function plane(axis){
      const front=unitX.clone().cross(axis).negate().normalize();
      return [front,front.clone().cross(axis).normalize()]
    }
    const [,right0]=plane(ankle0.clone().sub(hip0).normalize());
    const offset=upper.dot(right0);
    const put=(name,i,q)=>{
      const data=track(name);
      q.normalize();
      if(i&&q.dot(new Q().fromArray(data,4*(i-1)))<0)q.set(-q.x,-q.y,-q.z,-q.w);
      q.toArray(data,4*i)
    };
    for(let i=0;i<count;i++){
      const hipsQ=rootQ.clone().multiply(read('Hips',i));
      const delta=hipsQ.clone().multiply(hipQ.clone().invert());
      const hip=pos('Hips').add(sample('Hips',i).sub(hips0).applyQuaternion(rootQ))
        .add(pivot.clone().applyQuaternion(delta));
      const originalU=hipsQ.clone().multiply(read(thigh,i));
      const originalL=originalU.clone().multiply(read(shin,i));
      const raw=hip.clone().add(upper.clone().applyQuaternion(u0.clone().invert()).applyQuaternion(originalU))
        .add(lower.clone().applyQuaternion(l0.clone().invert()).applyQuaternion(originalL));
      // Keep the authored lift envelope. Rock over the instep, not sideways.
      const lift=side==='R'?Math.max(0,raw.y-ankle0.y-.00002):0;
      const goal=ankle0.clone().add(new V(0,lift,.43*lift));
      const axis=goal.clone().sub(hip),d=axis.length();
      if(d>a+b+.00001||d<=Math.abs(a-b))throw Error('Unreachable turn support');
      axis.normalize();
      const along=(d*d+a*a-b*b)/(2*d),h=Math.sqrt(Math.max(0,a*a-along*along));
      const [front,right]=plane(axis);
      const lateralBend=offset*Math.min(1,h/.014)*(1-.65*ease(.016,.114,h));
      const bend=hip.clone().addScaledVector(axis,along).addScaledVector(right,lateralBend)
        .addScaledVector(front,Math.sqrt(Math.max(0,h*h-lateralBend*lateralBend)));
      const swing=(from,to)=>new Q().setFromUnitVectors(from.clone().normalize(),to.normalize());
      const upperSwing=swing(upper,bend.clone().sub(hip));
      const lowerSwing=swing(lower,goal.clone().sub(bend));
      const thighQ=upperSwing.multiply(u0);
      const shinQ=lowerSwing.clone().multiply(l0);
      const footQ=new Q().setFromAxisAngle(unitX,2.55*lift).multiply(f0);
      put(thigh,i,hipsQ.invert().multiply(thighQ));
      put(shin,i,thighQ.clone().invert().multiply(shinQ));
      put(foot,i,shinQ.invert().multiply(footQ));
      const local=footQ.invert();
      put(skin,i,local.clone().multiply(lowerSwing).multiply(s0));
      bend.sub(goal).applyQuaternion(local).toArray(track(skin,'position'),3*i)
    }
  }
}
