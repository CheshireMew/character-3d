// Model-space, in metres. Shared by the presenter and the offline VRM writer.
// One continuous cap with a fringe and optional tuft. Never key weights to a
// vertex number, UV island, or the number of samples on a particular lock.
const tau=2*Math.PI;
const clamp=x=>Math.max(0,Math.min(1,x));
function smooth(x){x=clamp(x);return x*x*(3-2*x)}
function quantile(values,f){
  values.sort((a,b)=>a-b);
  return values[Math.floor((values.length-1)*f)]
}
function bounds(p){
  const low=[Infinity,Infinity,Infinity],high=[-Infinity,-Infinity,-Infinity];
  if(!p?.length||p.length%3)throw Error('发型拟合需要完整的三维坐标');
  for(let i=0;i<p.length;i++){
    if(!Number.isFinite(p[i]))throw Error('头部坐标无效');
    const k=i%3;low[k]=Math.min(low[k],p[i]);high[k]=Math.max(high[k],p[i])
  }
  return [low,high]
}

// Only use the upper accent if a distinct narrow neck separates it from the cap.
function crest(p,top,faceTop,r){
  const rows=[];
  for(let y=faceTop;y<top-.16*r;y+=r*.04){
    let lo=Infinity,hi=-Infinity;
    for(let i=0;i<p.length;i+=3)if(Math.abs(p[i+1]-y)<.032*r){
      lo=Math.min(lo,p[i]);hi=Math.max(hi,p[i])
    }
    rows.push([y,hi-lo])
  }
  const at=rows.findIndex(([,w],i)=>i>0&&w>0&&w<.58*r&&rows[i-1][1]>.65*r);
  if(at<0||top-rows[at][0]<.25*r)return null;
  const base=rows[at][0],points=[];
  for(let j=0;j<=2;j++){
    const y=base+(top-base)*j/2;
    let x=0,z=0,n=0;
    for(let i=0;i<p.length;i+=3)if(Math.abs(p[i+1]-y)<.09*r){
      x+=p[i];z+=p[i+2];n++
    }
    if(!n)return null;
    points.push([x/n,y,z/n])
  }
  return {name:'Crest',points,stiffness:1.72,drag:.43,radius:.028*r}
}

export function fitHair({hair,face,eyes,head,neck,left,right,clip}){
  const [low,high]=bounds(hair),[a,b]=bounds(face),[e,f]=bounds(eyes);
  const r=(b[0]-a[0])/2,x=(a[0]+b[0])/2,y=(e[1]+f[1])/2,z=head[2]-.35*r;
  const n=hair.length/3;
  if(!(r>.025&&r<.25&&n>=300&&y>head[1]&&y<b[1]&&high[1]>b[1]&&
      low[1]<y+.2*r&&low[0]<x-r*.82&&high[0]>x+r*.82))
    throw Error('无法定位发根，请检查头发、眼睛和头部的单位与相对位置');
  if(low[1]<Math.max(left[1],right[1])-.7*r||high[0]-low[0]>5.7*r||
     high[1]>b[1]+1.95*r||high[2]-low[2]>5.6*r)
    throw Error('发型超出短发范围，长发或独立马尾需重新划分发束及肩背碰撞区');

  const count=14,step=tau/count;
  const bands=Array.from({length:count},()=>[]);
  const az=new Float64Array(n),radial=new Float64Array(n);
  for(let i=0;i<n;i++){
    const dx=hair[3*i]-x,dz=hair[3*i+2]-z;
    const t=az[i]=(Math.atan2(dx,dz)+tau)/step%count;
    radial[i]=Math.hypot(dx,dz);
    if(radial[i]>.72*r&&hair[3*i+1]<y+1.08*r)bands[Math.round(t)%count].push(i)
  }
  let joints=1; // slot 0 remains rigidly attached to Head
  const chains=bands.map((ids,k)=>{
    const angle=k*step,front=smooth((Math.cos(angle)-.47)/.38);
    const root=y+(.74+.22*front)*r;
    if(ids.length<8)return null;
    const end=quantile(ids.map(i=>hair[3*i+1]),.018);
    if(root-end<.36*r)return null;
    const links=Math.min(5,Math.max(2,Math.round((root-end)/(.58*r))));
    const points=[];
    for(let j=0;j<=links;j++){
      const h=root+(end-root)*j/links;
      const ring=ids.filter(i=>Math.abs(hair[3*i+1]-h)<.33*r).map(i=>radial[i]);
      const rho=Math.max(1.07*r,quantile(ring.length?ring:ids.map(i=>radial[i]),.58));
      points.push([x+rho*Math.sin(angle),h,z+rho*Math.cos(angle)])
    }
    const first=joints;joints+=links;
    const group=front>.5?'Fringe':Math.cos(angle)<-.4?'Back':'Side';
    return {name:group+'_'+k,first,points,
      stiffness:(1.48+front*1.45)*(group==='Back'?1.62:1.38),drag:.47+.14*front,radius:.046*r}
  });
  const top=crest(hair,high[1],b[1],r);
  if(top){top.first=joints;joints+=top.points.length-1}
  const groups=chains.filter(Boolean);
  if(groups.length<6)throw Error('可识别的发束太少，需要确认分区');
  if(top)groups.push(top);
  const indices=new Uint16Array(n*4),weights=new Float32Array(n*4);
  let moving=0,locked=0,unfitted=0;
  // Include the parent on the first segment. Interpolate continuously between
  // adjacent angular bands; the same point on both sides of a UV cut agrees.
  function bind(i,c,share,slot){
    if(!c){weights[slot]=share;return}
    const pts=c.points,last=pts.length-1;
    const depth=(hair[3*i+1]-pts[0][1])/(pts[last][1]-pts[0][1]);
    let t=clamp(depth)*last;
    if(c!==top){
      // Pin the scalp, the inner lining near the cheeks and the hair clip.
      const inside=smooth((radial[i]/r-.67)/.57);
      const pin=clip?smooth((Math.hypot(hair[3*i]-clip[0],hair[3*i+1]-clip[1],
        hair[3*i+2]-clip[2])/r-.24)/.44):1;
      t*=inside*pin
    }
    const j=Math.min(last-1,Math.floor(t)),blend=smooth(t-j);
    indices[slot]=j?c.first+j-1:0;weights[slot]=share*(1-blend);
    indices[slot+1]=c.first+j;weights[slot+1]=share*blend
  }
  for(let i=0;i<n;i++){
    const k=Math.floor(az[i]),u=smooth(az[i]-k),slot=i*4;
    if(top&&hair[3*i+1]>top.points[0][1])bind(i,top,1,slot);
    else {
      bind(i,chains[k],1-u,slot);bind(i,chains[(k+1)%count],u,slot+2);
      if(!chains[Math.round(az[i])%count]&&hair[3*i+1]<y-.3*r)unfitted++
    }
    let w=0;
    for(let j=slot;j<slot+4;j++)if(indices[j])w+=weights[j];
    if(w>.03)moving++;
    if(!w)locked++
  }
  if(locked<n*.04||moving<n*.09||unfitted>n*.02)
    throw Error('发根或发梢覆盖异常，需要调整发型分区');
  const colliders=[];
  // Limit each sphere by its clearance from all simulated tails at rest.
  // This avoids a jump on load even if the new cut sits closer to the face.
  function sphere(bone,pos,radius){
    for(const c of groups)for(const p of c.points.slice(1))
      radius=Math.min(radius,Math.hypot(...p.map((v,j)=>v-pos[j]))-c.radius-.018*r);
    if(radius>.12*r)colliders.push({bone,pos,radius})
  }
  sphere('Head',[x,y,z],1.04*r);
  sphere('Head',[x,y+.57*r,z],1.08*r);
  sphere('Head',[x,y-.24*r,z+.54*r],.74*r);
  sphere('Neck',[neck[0],(head[1]+neck[1])/2,neck[2]],.50*r);
  sphere('UpperArm_L',left,.73*r);sphere('UpperArm_R',right,.73*r);
  return {chains:groups,colliders,indices,weights,stats:{vertices:n,moving,locked,unfitted,
    strands:groups.length,joints:joints-1,lengthMM:Math.round((high[1]-low[1])*1000)}}
}
