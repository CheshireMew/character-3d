// Deformed triangles in scene space. Connectivity is compiled just once.
// Distances here are in metres, in the glTF asset's coordinate system.
import {Vector3, Triangle, Box3} from 'three';

const a=new Vector3(),b=new Vector3(),c=new Vector3(),tmp=new Vector3();
const coord=(p,i,axis)=>p[i*3+axis];

// The scalar implementation below is also used for unsupported hosts,
// very large projections and small ad-hoc meshes.
async function loadKernel(){
  if(typeof WebAssembly==='undefined')return null;
  const url=new URL('./fit-query.wasm',import.meta.url);
  try{
    const bytes=url.protocol==='file:'?await (await import('node:fs/promises')).readFile(url):
      await (await fetch(url)).arrayBuffer();
    return await WebAssembly.compile(bytes)
  }catch{return null}
}
const kernel=await loadKernel();
function allocate(s,tree,sorted){
  if(!kernel||s.f.length<300)return null;
  const code=new WebAssembly.Instance(kernel).exports;
  let offset=Number(code.__heap_base);
  const reserve=n=>{const at=offset;offset+=Math.ceil(n/8)*8;return at};
  const nf=s.f.length/3,np=s.ids.length;
  const data=reserve(s.p.byteLength),faces=reserve(s.f.byteLength),ids=reserve(s.ids.byteLength);
  const temp=reserve(s.p.byteLength),io=reserve(72);
  let params,order,nodes;
  if(tree){
    const flat=[];
    const visit=n=>{
      const i=flat.length/4;
      flat.push(n.start,n.end,0,0);
      if(n.left){flat[4*i+2]=visit(n.left);flat[4*i+3]=visit(n.right)}
      return i
    };
    visit(tree);
    nodes=reserve(flat.length*4);order=reserve(sorted.byteLength);
    params=[nodes,flat.length/4,reserve(flat.length*12),reserve(nf*48),temp,order,io];
    tree=flat
  }else{
    const limit=nf*16+16384;
    params=[io,temp,reserve(nf*72),reserve(nf*16),reserve(limit*4),limit]
  }
  // Projection constraints sharing this support run in sequence. Keep one
  // scratch buffer and store each rule's immutable topology only once.
  const jobs=new Map();
  if(!tree&&code.probes&&s.projectors?.length){
    const q=reserve(22*8),src=reserve(Math.max(...s.projectors.map(r=>r.child.p.byteLength)));
    const n=Math.max(...s.projectors.map(r=>r.ids.length)),out=reserve(n*8),mask=reserve(n*4);
    for(const r of s.projectors){
      const fields=[r.ids,r.panel?.faces,r.panel?.edges].map(a=>a&&[reserve(a.byteLength),a]);
      jobs.set(r,{q,src,out,mask,fields})
    }
  }
  if(offset>256*1024*1024)return null;
  const pages=Math.ceil((offset-code.memory.buffer.byteLength)/65536);
  if(pages>0)code.memory.grow(pages);
  const buf=code.memory.buffer;
  for(const [r,v] of jobs){
    for(const entry of v.fields)if(entry)new Uint32Array(buf,entry[0],entry[1].length).set(entry[1]);
    v.cfg=new Float64Array(buf,v.q,22);
    v.positions=new Float64Array(buf,v.src,r.child.p.length);
    v.amount=new Float64Array(buf,v.out,r.ids.length);
    const [id,tri,edges]=v.fields;
    v.args=[v.q,v.src,id[0],r.ids.length,v.out,v.mask,tri?.[0],tri?.[1].length,edges?.[0],edges?.[1].length]
  }
  new Uint32Array(buf,faces,s.f.length).set(s.f);
  new Uint32Array(buf,ids,np).set(s.ids);
  if(tree){
    new Uint32Array(buf,nodes,tree.length).set(tree);
    new Uint32Array(buf,order,nf).set(sorted.map(j=>j/3))
  }
  const coords=new Float64Array(buf,data,s.p.length);
  // Sparse selection on a high-resolution face. Copy contiguous runs with
  // the same subarray views each frame. Small gaps cost less than a new copy.
  const runs=[];
  let first=s.ids[0],end=first;
  for(let i=1;i<s.ids.length;i++){
    const index=s.ids[i];
    if(index<end){first=0;end=s.p.length/3-1;runs.length=0;break}
    if(index>end+24){
      runs.push([3*first,s.p.subarray(3*first,3*end+3)]);first=index
    }
    end=index
  }
  runs.push([3*first,s.p.subarray(3*first,3*end+3)]);
  const fn=tree?code.refit:code.project;
  return {code,jobs,io:new Float64Array(buf,io,9),refit(x=0,y=0,r=0){
    for(let i=0;i<runs.length;i++)coords.set(runs[i][1],runs[i][0]);
    return fn(data,faces,nf,ids,np,...params,x,y,r)
  }}
}

export function triangles(mesh,bounds){
  const {index,attributes:{position}}=mesh.geometry;
  const n=index?.count??position.count;
  if(n%3)throw Error('Live fit requires triangles: '+mesh.name);
  // The whole mesh is the common case. Still take a snapshot: some
  // callers temporarily change the geometry after constructing the surface.
  if(!bounds){
    if(!n)throw Error('Empty live fit surface: '+mesh.name);
    if(!index){
      const ids=new Uint32Array(n);
      for(let i=0;i<n;i++)ids[i]=i;
      return ids
    }
    if(!index.isInterleavedBufferAttribute&&!index.normalized&&index.itemSize===1&&index.array.length===n)
      return new Uint32Array(index.array);
  }
  const ids=[];
  if(bounds&&(!Array.isArray(bounds)||bounds.length!==6||!bounds.every(Number.isFinite)||
    bounds.slice(0,3).some((x,i)=>x>=bounds[i+3])))throw Error('Invalid target_bounds_mm');
  const keep=i=>position.getX(i)*1000>=bounds[0]&&position.getY(i)*1000>=bounds[1]&&
    position.getZ(i)*1000>=bounds[2]&&position.getX(i)*1000<=bounds[3]&&
    position.getY(i)*1000<=bounds[4]&&position.getZ(i)*1000<=bounds[5];
  for(let i=0;i<n;i+=3){
    const x=index?index.getX(i):i,y=index?index.getX(i+1):i+1,z=index?index.getX(i+2):i+2;
    if(!bounds||keep(x)||keep(y)||keep(z))ids.push(x,y,z)
  }
  if(!ids.length)throw Error('Empty live fit surface: '+mesh.name);
  return Uint32Array.from(ids)
}

// Orthographic depth buffer with analytic triangle tests at the actual query
// locations. There is no camera, GPU readback or fixed depth quantization.
export class Projection {
  constructor(surface){
    this.s=surface;
    this.fast=allocate(surface);
    this.x=new Vector3();this.y=new Vector3();this.z=new Vector3()
  }
  col(x){return Math.min(95,Math.max(0,Math.floor((x-this.left)*this.sx)))}
  row(y){return Math.min(95,Math.max(0,Math.floor((y-this.bottom)*this.sy)))}
  refit(x,y,z,origin=null,radius=0){
    this.windowed=radius>0;
    this.x.copy(x);this.y.copy(y);this.z.copy(z);
    if(this.fast){
      const io=this.fast.io;
      x.toArray(io);y.toArray(io,3);z.toArray(io,6);
      this.accelerated=this.fast.refit(origin?.dot(x),origin?.dot(y),radius);
      if(this.accelerated)return
    }
    this.xyz??=new Float64Array(this.s.p.length);
    this.linear??=new Float64Array(3*this.s.f.length);
    this.buckets??=Array.from({length:96*96},()=>[]);
    const {s:{p,ids,f},xyz:v,buckets,linear:w}=this;
    let l=Infinity,r=-Infinity,d=Infinity,u=-Infinity;
    for(const id of ids){
      const i=id*3;
      const px=p[i],py=p[i+1],pz=p[i+2];
      const X=v[i]=px*x.x+py*x.y+pz*x.z,Y=v[i+1]=px*y.x+py*y.y+pz*y.z;
      v[i+2]=px*z.x+py*z.y+pz*z.z;
      if(X<l)l=X;if(X>r)r=X;if(Y<d)d=Y;if(Y>u)u=Y
    }
    this.left=l;this.bottom=d;this.sx=96/Math.max(1e-8,r-l);this.sy=96/Math.max(1e-8,u-d);
    for(const list of buckets)list.length=0;
    for(let j=0;j<f.length;j+=3){
      const i=3*f[j],k=3*f[j+1],h=3*f[j+2];
      const ux=v[k]-v[i],uy=v[k+1]-v[i+1],vx=v[h]-v[i],vy=v[h+1]-v[i+1];
      const det=ux*vy-vx*uy;
      if(Math.abs(det)<1e-18)continue;
      const o=3*j;
      w[o]=v[i];w[o+1]=v[i+1];w[o+2]=v[i+2];
      w[o+3]=vy/det;w[o+4]=-vx/det;w[o+5]=-uy/det;w[o+6]=ux/det;
      w[o+7]=v[k+2]-v[i+2];w[o+8]=v[h+2]-v[i+2];
      const x0=this.col(Math.min(v[i],v[k],v[h])),x1=this.col(Math.max(v[i],v[k],v[h]));
      const y0=this.row(Math.min(v[i+1],v[k+1],v[h+1])),y1=this.row(Math.max(v[i+1],v[k+1],v[h+1]));
      for(let row=y0;row<=y1;row++)for(let col=x0;col<=x1;col++)buckets[96*row+col].push(o)
    }
  }
  depth(x,y,z,reach){
    const v=this.linear,list=this.buckets[96*this.row(y)+this.col(x)];
    let best=-Infinity;
    for(let t=0;t<list.length;t++){
      const i=list[t],dx=x-v[i],dy=y-v[i+1];
      const q=dx*v[i+3]+dy*v[i+4],w=dx*v[i+5]+dy*v[i+6];
      if(q< -1e-7||w< -1e-7||q+w>1.0000001)continue;
      const depth=v[i+2]+q*v[i+7]+w*v[i+8]-z;
      if(depth>best&&Math.abs(depth)<=reach)best=depth
    }
    return best
  }
  query(point,reach,radius=0){
    const x=this.x.dot(point),y=this.y.dot(point),z=this.z.dot(point);
    if(this.accelerated)return this.fast.code.depth(x,y,z,reach,radius);
    let depth=this.depth(x,y,z,reach);
    if(radius)depth=Math.max(depth,this.depth(x-radius,y,z,reach),this.depth(x+radius,y,z,reach),
      this.depth(x,y-radius,z,reach),this.depth(x,y+radius,z,reach));
    return depth
  }
  probe(rule,origin,reach,radius,gap,bend){
    const v=this.accelerated&&this.fast.jobs.get(rule);
    if(!v)return null;
    const {cfg}=v;
    this.x.toArray(cfg);this.y.toArray(cfg,3);this.z.toArray(cfg,6);origin.toArray(cfg,9);
    cfg[12]=reach;cfg[13]=radius;cfg[14]=gap;cfg[15]=bend;
    cfg[16]=(rule.r.length_mm??0)*.001;cfg[17]=(rule.r.rim_mm??0)*.001;
    v.positions.set(rule.child.p);
    this.fast.code.probes(...v.args);
    rule.amount.set(v.amount);
    return cfg
  }
}

function build(s,order,start,end){
  const node={box:new Box3(),start,end};
  if(end-start<=8)return node;
  const {p,f}=s;
  for(let i=start;i<end;i++)node.box.expandByPoint(a.fromArray(p,f[order[i]]*3));
  node.box.getSize(a);
  const axis=a.x>a.y?(a.x>a.z?0:2):(a.y>a.z?1:2);
  const center=j=>coord(p,f[j],axis)+coord(p,f[j+1],axis)+coord(p,f[j+2],axis);
  order.subarray(start,end).sort((i,j)=>center(i)-center(j));
  const mid=(start+end)>>1;
  node.left=build(s,order,start,mid);node.right=build(s,order,mid,end);
  return node
}
function refit(node,p,f,order){
  const {box,left,right}=node;
  if(left)return box.copy(refit(left,p,f,order)).union(refit(right,p,f,order));
  box.makeEmpty();
  for(let i=node.start;i<node.end;i++){
    const j=order[i];
    for(let k=j;k<j+3;k++)box.expandByPoint(a.fromArray(p,3*f[k]))
  }
  return box
}
function distance2(p,box){
  const {min:l,max:h}=box;
  const dx=Math.max(0,l.x-p.x,p.x-h.x),dy=Math.max(0,l.y-p.y,p.y-h.y),dz=Math.max(0,l.z-p.z,p.z-h.z);
  return dx*dx+dy*dy+dz*dz
}

export class Nearest {
  constructor(s){
    this.s=s;this.point=new Vector3();this.normal=new Vector3();this.tri=new Triangle();
    this.order=Uint32Array.from({length:s.f.length/3},(_,i)=>3*i);
    this.root=build(s,this.order,0,this.order.length);
    this.fast=allocate(s,this.root,this.order);
    this.refit()
  }
  refit(){
    const {p,f}=this.s;
    if(this.fast){this.fast.refit();return}
    refit(this.root,p,f,this.order);
    if(!this.normals)return;
    // Edge/vertex contacts cannot be signed with an arbitrary incident
    // triangle. Accumulate area vectors, so tiny flipped slivers do not win.
    const n=this.normals;n.fill(0);
    for(let j=0;j<f.length;j+=3){
      const i=3*f[j],k=3*f[j+1],h=3*f[j+2];
      const x=p[k]-p[i],y=p[k+1]-p[i+1],z=p[k+2]-p[i+2];
      const u=p[h]-p[i],v=p[h+1]-p[i+1],w=p[h+2]-p[i+2];
      const nx=y*w-z*v,ny=z*u-x*w,nz=x*v-y*u;
      for(let t=j;t<j+3;t++){
        const r=f[t]*3;n[r]+=nx;n[r+1]+=ny;n[r+2]+=nz
      }
    }
  }
  smooth(out){
    if(this.fast)out.fromArray(this.fast.io,6);
    else{
      const {f,p}=this.s,j=this.face,n=this.normals;
      const i=f[j]*3,k=f[j+1]*3,h=f[j+2]*3;
      Triangle.getBarycoord(this.point,a.fromArray(p,i),b.fromArray(p,k),c.fromArray(p,h),tmp);
      out.fromArray(n,i).normalize().multiplyScalar(tmp.x)
        .addScaledVector(b.fromArray(n,k).normalize(),tmp.y).addScaledVector(c.fromArray(n,h).normalize(),tmp.z)
    }
    return out.lengthSq()>1e-14?out.normalize():out.copy(this.normal)
  }
  visit(node,q){
    const {left,right}=node;
    if(left){
      const u=distance2(q,left.box),v=distance2(q,right.box);
      if(Math.min(u,v)<=this.best)this.visit(u<v?left:right,q);
      if(Math.max(u,v)<=this.best)this.visit(u<v?right:left,q);
      return
    }
    const {s:{p,f},tri}=this;
    for(let i=node.start;i<node.end;i++){
      const j=this.order[i];
      a.fromArray(p,3*f[j]);b.fromArray(p,3*f[j+1]);c.fromArray(p,3*f[j+2]);
      tri.set(a,b,c).closestPointToPoint(q,tmp);
      const d=q.distanceToSquared(tmp);
      if(d<=this.best&&tri.getNormal(a).lengthSq()>.5){
        this.best=d;this.face=j;this.point.copy(tmp);this.normal.copy(a)
      }
    }
  }
  query(point,reach,hint=0){
    if(this.fast){
      const idx=this.fast.code.query(point.x,point.y,point.z,reach,hint);
      if(idx<0)return false;
      this.face=idx*3;this.point.fromArray(this.fast.io);
      this.normal.fromArray(this.fast.io,3);this.best=point.distanceToSquared(this.point);
      return true
    }
    this.best=reach*reach;this.face=-1;
    if(distance2(point,this.root.box)<=this.best)this.visit(this.root,point);
    return this.face>=0
  }
}
