import * as T from 'three';

const V=T.Vector3,M=T.Matrix4,Q=T.Quaternion,S=Math.SQRT1_2;
const outward=new V(S,0,S),across=new V(S,0,-S),down=new V(0,-1,0);
// The pivots are the intersections of adjacent rings, in Fusion02 bind space.
const pivots=[
  new V(.10655,1.54483,.12193),new V(.10705,1.52624,.11782),
  new V(.10745,1.50155,.11205),new V(.107042,1.46005,.103471)
];

// Rasterise only the section under the fastening and the hanging chain.
// The highest triangle carries both its rest depth and its hair morph weights.
function fringe(Hair){
  const {index,attributes:{position:p},morphAttributes:{position:shapes}}=Hair.geometry;
  const dx=.004,width=33,rows=36,top=1.572,n=width*rows;
  const depth=new Float32Array(n),ids=new Uint32Array(n*3),wt=new Float32Array(n*3);
  const {array:idx}=index;
  const x=i=>(p.getX(i)-p.getZ(i))*S/dx+16, y=i=>(top-p.getY(i))/dx;
  const z=i=>(p.getX(i)+p.getZ(i))*S;
  for(let f=0;f<idx.length;f+=3){
    const a=idx[f],b=idx[f+1],c=idx[f+2];
    if(Math.max(z(a),z(b),z(c))<.085)continue;
    const ax=x(a),ay=y(a),bx=x(b),by=y(b),cx=x(c),cy=y(c);
    const left=Math.max(0,Math.ceil(Math.min(ax,bx,cx))),right=Math.min(width-1,Math.floor(Math.max(ax,bx,cx)));
    const start=Math.max(0,Math.ceil(Math.min(ay,by,cy))),end=Math.min(rows-1,Math.floor(Math.max(ay,by,cy)));
    if(left>right||start>end)continue;
    const u=bx-ax,v=by-ay,s=cx-ax,t=cy-ay,d=u*t-v*s;
    if(Math.abs(d)<1e-9)continue;
    for(let j=start;j<=end;j++)for(let i=left;i<=right;i++){
      const B=((i-ax)*t-(j-ay)*s)/d,C=((j-ay)*u-(i-ax)*v)/d,A=1-B-C;
      if(Math.min(A,B,C)<-1e-6)continue;
      const k=j*width+i,r=z(a)*A+z(b)*B+z(c)*C;
      if(r<=depth[k])continue;
      depth[k]=r;ids.set([a,b,c],k*3);wt.set([A,B,C],k*3);
    }
  }
  const anchor=12; // Inside the lock pierced by the two tines of the clip.
  if(depth[anchor]<.12)throw Error('未找到 Fusion02 发夹固定点');
  const deltas=shapes.map(shape=>{
    const v=new V(),total=new V(),dz=new Float32Array(n),mount=new V();
    for(let k=0;k<n;k++){
      total.set(0,0,0);
      for(let j=3*k;j<3*k+3;j++)total.addScaledVector(v.fromBufferAttribute(shape,ids[j]),wt[j]);
      dz[k]=total.dot(outward);
      if(k===anchor)mount.copy(total);
    }
    return {dz,mount};
  });
  const active=depth.slice(),move=new V();
  return {
    update(){
      move.set(0,0,0);active.set(depth);
      for(const [i,{dz,mount}] of deltas.entries()){
        const w=Hair.morphTargetInfluences[i];if(!w)continue;
        move.addScaledVector(mount,w);
        for(let k=0;k<n;k++)active[k]+=w*dz[k];
      }
      return move;
    },
    surface(local){
      const x=local.dot(across)/dx+16,y=(top-local.y)/dx;
      if(x<0||x>=width-1||y<0||y>=rows-1)return 0;
      const i=Math.floor(x),j=Math.floor(y),u=x-i,v=y-j,k=i+width*j;
      // Keep the collision surface continuous across very narrow gaps between strands.
      const a=active[k],b=active[k+1],c=active[k+width],d=active[k+width+1];
      if(!a||!b||!c||!d)return Math.max(a,b,c,d);
      return (1-v)*(a*(1-u)+b*u)+v*(c*(1-u)+d*u);
    }
  };
}

function fastening(mesh,rotation,mount){
  // The crescent, the hair clasp on its back and the eyelet are all head-bound.
  const n=466,{position,normal,tangent}=mesh.geometry.attributes;
  const v=new V();
  const attrs=[position,normal,tangent].filter(Boolean).map(att=>{
    const src=att.array.slice(0,n*att.itemSize),dst=src.slice();
    for(let i=0;i<n;i++){
      v.fromBufferAttribute(att,i);
      if(att===position)v.sub(pivots[0]);
      v.applyQuaternion(rotation);
      if(att===position)v.add(mount);
      v.toArray(dst,i*att.itemSize);
    }
    return {att,src,dst};
  });
  let active=false;
  return (on,offset)=>{
    for(const {att,src,dst} of attrs){
      if(on===active&&(!on||att!==position))continue;
      att.array.set(on?dst:src);
      if(on&&att===position){
        const a=att.array;
        for(let i=0;i<dst.length;i+=3){a[i]+=offset.x;a[i+1]+=offset.y;a[i+2]+=offset.z}
      }
      att.clearUpdateRanges?.();att.addUpdateRange?.(0,src.length);att.needsUpdate=true;
    }
    active=on;
  };
}

export function hairpin(actor){
  const {Details,Hair}=actor.parts,{Head,Moon,Star,Cross}=actor.rig;
  if(actor.data.look?.id!=='Fusion02'||!Details||!Head||!Moon||!Star||!Cross||
     Details.geometry.attributes.position.count!==25351||Hair.geometry.attributes.position.count!==130798)return null;
  const {skinIndex,skinWeight}=Details.geometry.attributes;
  const joints=[Moon,Star,Cross],stops=[0,466,903,1344,1765];
  for(const [j,b] of [Head,...joints].entries())for(let i=stops[j];i<stops[j+1];i++)
    if(skinIndex.getX(i)!==b.userData.nxIndex||skinWeight.getX(i)<.9999)return null;
  const inv=Details.skeleton.boneInverses;
  const clipTurn=new Q().setFromAxisAngle(new V(0,1,0),T.MathUtils.degToRad(6.5));
  const mount=new V(0,pivots[0].y,0).addScaledVector(outward,.14435).addScaledVector(across,.001);
  const hair=fringe(Hair),clip=fastening(Details,clipTurn,mount);
  const changed=actor.skin.palette.subtree(...joints);
  const links=joints.map((bone,i)=>{
    const line=pivots[i+1].clone().sub(pivots[i]);
    return {bone,len:line.length(),dir:line.normalize(),
       rest:new M().makeTranslation(-pivots[i].x,-pivots[i].y,-pivots[i].z)
        .multiply(inv[bone.userData.nxIndex].clone().invert())};
  });
  const H=new M(),inverse=new M(),local=new V(),normal=new V(),anchor=new V(),previous=new V();
  const v=new V(),w=new V(),axis=new V(),correction=new V(),size=new V(),origin=new V(),rotation=new Q(),aim=new Q();
  const world=new M(),parent=new M(),scale=new V(),headTurn=new Q();
  const pts=pivots.map(()=>new V()),last=pts.map(()=>new V()),velocity=pts.map(()=>new V());
  let stamp=NaN,wasOn=false;
  // Project contact in head space, but integrate the free links in world space.
  function constrain(s){
    for(let i=1;i<=3;i++){
      const start=pts[i-1],end=pts[i],length=links[i-1].len*s;
      v.subVectors(end,start);
      if(v.lengthSq()<1e-15)v.copy(down);
      v.setLength(length);
      // A star is widest between its rings. Check the middle as well as the tip.
      for(const t of [.55,1]){
        local.copy(start).addScaledVector(v,t).applyMatrix4(inverse);
        const hit=hair.surface(local)+(t===1?.0015:.0029)-local.dot(outward);
        if(hit<=0)continue;
        const vz=Math.min(.995*length,v.dot(normal)+s*hit/t);
        v.addScaledVector(normal,-v.dot(normal));
        v.setLength(Math.sqrt(Math.max(0,length*length-vz*vz))).addScaledVector(normal,vz);
      }
      end.copy(start).add(v);
    }
  }
  function step(dt,s){
    for(let i=1;i<=3;i++){
      last[i].copy(pts[i]);
      velocity[i].multiplyScalar(Math.exp(-8.5*dt)).addScaledVector(down,9.81*s*dt);
      pts[i].addScaledVector(velocity[i],dt);
    }
    // Neighboring pendulums share load. Finish with exact rigid link lengths.
    for(let j=0;j<8;j++)for(let i=1;i<=3;i++){
      correction.subVectors(pts[i],pts[i-1]);
      const amount=(1-links[i-1].len*s/Math.max(1.e-10,correction.length()))*(i===1?1:.5);
      pts[i].addScaledVector(correction,-amount);
      if(i>1)pts[i-1].addScaledVector(correction,amount);
    }
    constrain(s);
    for(let i=1;i<=3;i++)velocity[i].subVectors(pts[i],last[i]).divideScalar(dt).clampLength(0,2.2*s);
  }
  function frame(seconds){
    if(!pin.enabled){
      if(wasOn){
        clip(false);
        for(const bone of joints){
          const original=actor.restore.get(bone);
          if(original){bone.position.copy(original.p);bone.quaternion.copy(original.q)}
          bone.updateWorldMatrix(true,false);
        }
        actor.skin.sync(changed);
      }
      wasOn=false;return;
    }
    wasOn=true;
    const shift=hair.update();
    clip(true,shift);
    H.multiplyMatrices(Head.matrixWorld,inv[Head.userData.nxIndex]);
    inverse.copy(H).invert();H.decompose(origin,headTurn,size);
    const s=size.y;
    normal.copy(outward).applyQuaternion(headTurn);
    anchor.copy(mount).add(shift).applyMatrix4(H);
    const delta=seconds-stamp,travel=pts[0].distanceTo(anchor)/s;
    function integrate(){
      if(!Number.isFinite(delta)||delta<0||delta>.2||travel>.10||(delta===0&&travel>1.e-6)){
        pts[0].copy(anchor);
        for(let i=1;i<=3;i++){
          pts[i].copy(pts[i-1]).addScaledVector(down,links[i-1].len*s);
          velocity[i].set(0,0,0);
        }
        constrain(s);
      }else if(delta>0){
        const count=Math.max(1,Math.ceil(delta*144-1e-7));
        previous.copy(pts[0]);
        for(let j=1;j<=count;j++){
          pts[0].lerpVectors(previous,anchor,j/count);
          step(delta/count,s);
        }
      }
    }
    const take=actor.cloth?.take;
    if(take)take.integrate('pendant',[...pts,...velocity],integrate);
    else integrate();
    stamp=seconds;
    rotation.copy(headTurn).multiply(clipTurn);
    for(const [i,{bone,dir,rest}] of links.entries()){
      actor.snapshot(bone);
      axis.copy(dir).applyQuaternion(rotation);
      w.subVectors(pts[i+1],pts[i]).normalize();
      aim.setFromUnitVectors(axis,w).multiply(rotation);
      world.compose(pts[i],aim,size).multiply(rest);
      parent.copy(bone.parent.matrixWorld).invert().multiply(world).decompose(bone.position,bone.quaternion,scale);
      bone.updateWorldMatrix(false,false);
    }
    actor.skin.sync(changed);
  }
  const pin={enabled:true,frame,points:pts,reset(){stamp=NaN}};
  return pin;
}
