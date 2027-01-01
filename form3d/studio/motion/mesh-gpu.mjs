// The GPU rejects disjoint branches of the *input* pose only. A positive
// bit is never a contact. The ordered CPU pass still owns the predicates,
// self-pairs, ray parity, impulses, moving surfaces and validation.
const shader=`
struct Node {
  x:f32,y:f32,z:f32,X:f32,Y:f32,Z:f32,
  first:u32,last:u32,left:u32,right:u32,state:u32,coverage:u32
}
struct Task { face:u32,leaf:u32,first:u32,last:u32 }
@group(0) @binding(0) var<storage,read_write> tree:array<Node>;
@group(0) @binding(1) var<storage,read> xyz:array<f32>;
@group(0) @binding(2) var<storage,read> tri:array<u32>;
@group(0) @binding(3) var<storage,read> next:array<u32>;
@group(0) @binding(4) var<storage,read> tasks:array<Task>;
@group(0) @binding(5) var<storage,read> roots:array<vec2u>;
@group(0) @binding(6) var<storage,read_write> mask:array<atomic<u32>>;
// Pack only nonempty leaf masks. A second copy of the dense buffer
// remains available if an unusually dense contact set fills the packet.
struct Packet { count:atomic<u32>, records:array<vec2u> }
@group(0) @binding(7) var<storage,read_write> packet:Packet;
@compute @workgroup_size(128)
fn collect(@builtin(global_invocation_id) id:vec3u){
  let i=id.x+id.y*131072u;
  if(i>=arrayLength(&mask)){return;}
  let bits=atomicLoad(&mask[i]);
  if(bits==0u){return;}
  let k=atomicAdd(&packet.count,1u);
  if(k<arrayLength(&packet.records)){packet.records[k]=vec2u(i,bits);}
}
fn point(k:u32)->vec3f{
  let i=3u*tri[k];
  return vec3f(xyz[i],xyz[i+1u],xyz[i+2u]);
}
fn intersects(l:vec3f,h:vec3f,i:u32)->bool{
  let t=tree[i];
  return all(l<=vec3f(t.X,t.Y,t.Z)) && all(h>=vec3f(t.x,t.y,t.z));
}
fn possible(o:vec3f,u:vec3f,v:vec3f,k:u32,l:vec3f,h:vec3f)->bool{
  let p=point(k);
  let q=point(k+1u);
  let s=point(k+2u);
  if(any(max(p,max(q,s))<l)||any(min(p,min(q,s))>h)){return false;}
  let x=p-o;
  let y=q-o;
  let z=s-o;
  let n=cross(y-x,z-x);
  let d=vec3f(-dot(x,n),dot(u-x,n),dot(v-x,n));
  // Leave coplanar, tiny and ambiguous pairs to WASM. Bound cancellation
  // in the determinant by the cube of the greatest local coordinate.
  let size=max(max(abs(u),abs(v)),max(abs(x),max(abs(y),abs(z))));
  let a=max(size.x,max(size.y,size.z));
  let tol=1.1e-8*length(n)+0.000016*a*a*a+1e-28;
  if(all(d>vec3f(tol))||all(d<vec3f(-tol))){return false;}
  if(all(abs(d)<=vec3f(tol))){return true;}
  let m=cross(u,v);
  let e=vec3f(dot(m,x),dot(m,y),dot(m,z));
  let err=1.1e-8*length(m)+0.000016*a*a*a+1e-28;
  return !(all(e>vec3f(err))||all(e<vec3f(-err)));
}
// Evaluate each tree level once, leaves first, on the GPU while the CPU
// prepares its own boxes and per-face state for later solver iterations.
@compute @workgroup_size(64)
fn refit(@builtin(global_invocation_id) id:vec3u){
  let k=id.x+id.y*65536u;
  if(k>=arrayLength(&next)){return;}
  let i=next[k];
  let t=tree[i];
  var l=vec3f(3.4e38);
  var h=-l;
  if(t.left==0u){
    for(var j=3u*t.first;j<3u*t.last;j++){
      let p=point(j);l=min(l,p);h=max(h,p);
    }
  }else{
    let a=tree[t.left];
    let b=tree[t.right];
    l=min(vec3f(a.x,a.y,a.z),vec3f(b.x,b.y,b.z));
    h=max(vec3f(a.X,a.Y,a.Z),vec3f(b.X,b.Y,b.Z));
  }
  tree[i].x=l.x;tree[i].y=l.y;tree[i].z=l.z;
  tree[i].X=h.x;tree[i].Y=h.y;tree[i].Z=h.z;
}
@compute @workgroup_size(64)
fn scan(@builtin(global_invocation_id) id:vec3u){
  let index=id.x+id.y*65536u;
  if(index>=arrayLength(&tasks)){return;}
  let job=tasks[index];
  let k=job.face*3u;
  let o=point(k);
  let y=point(k+1u);
  let z=point(k+2u);
  let l=min(o,min(y,z))-vec3f(1e-9);
  let h=max(o,max(y,z))+vec3f(1e-9);
  var flags=0u;
  for(var rule=job.first;rule<job.last;rule++){
    let r=roots[rule];
    var i=r.y;
    let end=next[i];
    while(i<end){
      if(intersects(l,h,i)){
        if(tree[i].left!=0u){i++;continue;}
        for(var j=tree[i].first;j<tree[i].last;j++){
          if(possible(o,y-o,z-o,3u*j,l,h)){
            flags |= 1u<<(r.y%31u);
            atomicOr(&mask[i],1u<<(r.x%31u));
            break;
          }
        }
      }
      i=next[i];
    }
  }
  if(flags!=0u){atomicOr(&mask[job.leaf],flags);}
}`;
async function initialize(){
  if(!globalThis.navigator?.gpu)throw Error('WebGPU unavailable');
  const adapter=await navigator.gpu.requestAdapter({powerPreference:'high-performance'});
  if(!adapter||adapter.info?.isFallbackAdapter)throw Error('No hardware adapter');
  const device=await adapter.requestDevice();
  const module=device.createShaderModule({code:shader});
  const pipeline=await device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint:'scan'}});
  const refit=await device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint:'refit'}});
  const collect=await device.createComputePipelineAsync({layout:'auto',compute:{module,entryPoint:'collect'}});
  return {device,pipeline,refit,collect,vendor:adapter.info?.vendor??'hardware'}
}
// A static support or a small corrective usually leaves large vertex ranges
// untouched. Keep a copy per buffer and coalesce adjacent dirty ranges.
export function positionUploads(positions) {
  let previous;
  const block=3*2048;
  return function upload(write) {
    if(!previous) {
      previous=positions.slice();
      write(0,positions);
      return true
    }
    let start=-1,dirty=0;
    const ranges=[];
    for(let i=0;i<positions.length;i+=block){
      const end=Math.min(i+block,positions.length);
      let k=i;
      while(k<end&&positions[k]===previous[k])k++;
      if(k!==end){
        dirty+=end-i;
        if(start<0)start=i
      }else if(start>=0){ranges.push([start,i]);start=-1}
      if(dirty>positions.length*.55||ranges.length>16){
        previous.set(positions);write(0,positions);return true
      }
    }
    if(start>=0)ranges.push([start,positions.length]);
    for(const [a,b] of ranges){
      const data=positions.subarray(a,b);
      previous.set(data,a);write(a*4,data)
    }
    return dirty>0
  }
}
let shared;
export async function prepareGPU(s){
  const {treeWords:tree,indices,order,masks,positions}=s;
  const {device:d,pipeline,refit,collect,vendor}=await (shared??=initialize());
  const end=new Uint32Array(masks.length),tri=new Uint32Array(indices.length);
  // Each non-self layer dispatches one job per face, irrespective of
  // the number of supports. Avoid growing a JS array and converting it.
  let count=0;
  for(const n of s.nodes)if(n.targets.some(r=>r.item!==r.base))count+=n.f.length/3;
  if(!count)throw Error('No inter-layer pairs');
  const jobs=new Uint32Array(count*4),rules=[],levels=[],depth=new Uint32Array(end.length);
  let at=0;
  for(let i=end.length-1;i>0;i--){
    const a=tree[i*12+8];
    const k=depth[i]=a?Math.max(depth[a],depth[tree[i*12+9]])+1:0;
    (levels[k]??=[]).push(i)
  }
  for(let i=end.length-1;i>0;i--)end[i]=tree[i*12+8]?end[tree[i*12+9]]:i+1;
  for(const n of s.nodes){
    const first=rules.length/2;
    for(const r of n.targets)if(r.item!==r.base)rules.push(n.tree,r.base.tree);
    if(first===rules.length/2)continue;
    for(let i=n.tree;i<end[n.tree];i++)if(!tree[i*12+8])
      for(let j=tree[i*12+6];j<tree[i*12+7];j++){
        jobs[at++]=j;jobs[at++]=i;jobs[at++]=first;jobs[at++]=rules.length/2
      }
  }
  for(let j=0;j<order.length;j++)for(let k=0;k<3;k++)tri[j*3+k]=indices[order[j]*3+k];
  const groups=Math.ceil(jobs.length/256);
  const U=GPUBufferUsage,all=[];
  const buffer=(size,usage)=>{
    if(size>d.limits.maxStorageBufferBindingSize)throw Error('WebGPU storage limit');
    const b=d.createBuffer({size,usage});all.push(b);return b
  };
  let lost=false;
  d.lost.then(()=>{lost=true;shared=null});
  const free=()=>{for(const b of all)b.destroy()};
  d.pushErrorScope('validation');
  let bind,read;
  try{
    read=buffer(masks.byteLength,U.MAP_READ|U.COPY_DST);
    const entries=[tree,positions,tri,end,jobs,new Uint32Array(rules),masks].map((a,binding)=>{
      const b=buffer(a.byteLength,U.STORAGE|U.COPY_DST|(binding===6?U.COPY_SRC:0));
      if(binding!==1&&binding<6)d.queue.writeBuffer(b,0,a);
      return {binding,resource:{buffer:b}}
    });
    bind=d.createBindGroup({layout:pipeline.getBindGroupLayout(0),entries});
    const [,points,,,,,out]=all.slice(1);
    const upload=positionUploads(positions);
    const priorMask=new Uint32Array(masks.length);
    const packetBytes=196608;
    const packet=masks.byteLength>packetBytes?buffer(packetBytes,U.STORAGE|U.COPY_DST|U.COPY_SRC):null;
    const compact=packet&&d.createBindGroup({layout:collect.getBindGroupLayout(0),entries:[entries[6],{binding:7,resource:{buffer:packet}}]});
    const work=Math.ceil(masks.length/128);
    const passes=levels.map(list=>{
      const ids=new Uint32Array(list),b=buffer(ids.byteLength,U.STORAGE|U.COPY_DST);
      d.queue.writeBuffer(b,0,ids);
      const set=d.createBindGroup({layout:refit.getBindGroupLayout(0),entries:[...entries.slice(0,3),{binding:3,resource:{buffer:b}}]});
      return {set,n:Math.ceil(ids.length/64)}
    });
    return {vendor,free,async run(){
      if(lost)throw Error('GPU lost');
      d.pushErrorScope('validation');
      let checked;
      try{
        if(!upload((offset,data)=>d.queue.writeBuffer(points,offset,data))){
          masks.set(priorMask);
          return
        }
        const cmd=d.createCommandEncoder();
        cmd.clearBuffer(out);
        if(packet)cmd.clearBuffer(packet,0,4);
        const pass=cmd.beginComputePass();
        pass.setPipeline(refit);
        for(const {set,n} of passes){
          pass.setBindGroup(0,set);
          pass.dispatchWorkgroups(Math.min(n,1024),Math.ceil(n/1024))
        }
        pass.setPipeline(pipeline);pass.setBindGroup(0,bind);
        pass.dispatchWorkgroups(Math.min(groups,1024),Math.ceil(groups/1024));
        if(packet){
          pass.setPipeline(collect);pass.setBindGroup(0,compact);
          pass.dispatchWorkgroups(Math.min(work,1024),Math.ceil(work/1024))
        }
        pass.end();
        cmd.copyBufferToBuffer(packet||out,0,read,0,packet?packetBytes:masks.byteLength);
        d.queue.submit([cmd.finish()]);
      }finally{checked=d.popErrorScope()}
      const size=packet?packetBytes:masks.byteLength;
      await read.mapAsync(GPUMapMode.READ,0,size);
      try{
        const error=await checked;
        if(error||lost)throw Error(error?.message||'GPU lost');
        const data=new Uint32Array(read.getMappedRange(0,size));
        if(!packet){masks.set(data);priorMask.set(masks);return}
        const count=data[0];
        if(count<packetBytes/8){
          masks.fill(0);
          for(let k=2;k<2+2*count;k+=2)masks[data[k]]=data[k+1];
          priorMask.set(masks);
          return
        }
      }finally{read.unmap()}
      // Overflow changes transfer volume only, never the set of candidates.
      const cmd=d.createCommandEncoder();
      cmd.copyBufferToBuffer(out,0,read,0,masks.byteLength);
      d.queue.submit([cmd.finish()]);
      await read.mapAsync(GPUMapMode.READ);
      try{masks.set(new Uint32Array(read.getMappedRange()));priorMask.set(masks)}
      finally{read.unmap()}
    }}
  }catch(e){free();throw e}
  finally{
    const err=await d.popErrorScope();
    if(err){free();throw Error(err.message)}
  }
}
