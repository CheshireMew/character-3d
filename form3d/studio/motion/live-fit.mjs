// Portable Three.js runtime. The data can be scene extras or a sidecar JSON.
// Time is optional and only used to damp the release after contact.
import {Matrix4,Vector3,Triangle} from 'three';
import {PoseMesh} from './fit-pose.mjs';
import {AreaConstraint} from './fit-area.mjs';
import {Projection,Nearest,triangles} from './fit-surface.mjs';

const xyz=()=>new Vector3(),a=xyz(),b=xyz(),c=xyz(),delta=xyz(),p=xyz(),axis=xyz(),up=xyz(),right=xyz();
const basis=new Matrix4();
const views={front:[0,0,1],side:[1,0,0],left:[-1,0,0],back:[0,0,-1],top:[0,1,0],three:[1,0,1]};
const check=(condition,msg)=>{if(!condition)throw Error('Live fit: '+msg)};
const integer=x=>Number.isInteger(x)&&x>=0;
const validId=(i,n)=>integer(i)&&i<n;
const number=(x,positive=false)=>Number.isFinite(x)&&(positive?x>0:x>=0);
const common='id part against primitive target_primitive count target_count vertices range target_bounds_mm method strength limit_mm';
const options={clearance:'gap_mm search_mm view anchor radius_mm rigid patch_mm smooth release_ms pull_mm',
  normal:'gap_mm search_mm cushion_mm smooth release_ms pull_mm',attach:'max_bind_mm',
  bend:'gap_mm search_mm chain radius_mm length_mm slope release_ms rim_mm'};
function validate(r){
  check(r&&typeof r==='object','expected a rule');
  const method=r.method??'clearance';
  check(Object.hasOwn(options,method),'unknown method');
  const keys=new Set((common+' '+options[method]).split(' '));
  for(const [k,value] of Object.entries(r)){
    check(keys.has(k),'unsupported field '+k);
    if(k.endsWith('_mm')&&k!=='target_bounds_mm')check(number(value,k!=='gap_mm'),'invalid '+k)
  }
  for(const k of ['part','against','anchor','id'])if(k in r)check(typeof r[k]==='string'&&r[k].length,k+' must be a node name');
  for(const k of ['primitive','target_primitive','count','target_count'])if(k in r)check(integer(r[k]),k);
  check(r.part&&r.against&&number(r.limit_mm,true),'part, against and positive limit_mm required');
  check(number(r.strength??1,true)&&(r.strength??1)<=1,'strength');
  check(!(r.vertices&&r.range),'use vertices or range');
  if(method==='attach')check(number(r.max_bind_mm,true),'max_bind_mm');
  else {
    check(number(r.release_ms??0),'invalid release_ms');
    if(method==='bend'){
      check(Array.isArray(r.chain)&&r.chain.length===3&&r.chain.every(k=>typeof k==='string'&&k)&&
        new Set(r.chain).size===3,'bend needs three joint names');
      check(number(r.radius_mm,true)&&number(r.length_mm,true)&&number(r.slope??.8,true),'bend zone dimensions')
    }
    check(number(r.gap_mm),'gap_mm');
    if(r.pull_mm!==undefined){
      check(r.pull_mm<=r.limit_mm&&r.search_mm>r.gap_mm,'pull_mm needs a sufficient limit_mm and explicit search_mm > gap_mm');
      check(!r.patch_mm&&!r.cushion_mm&&!r.radius_mm,'inward fitting needs direct surface hits')
    }
    check((r.search_mm??r.limit_mm+r.gap_mm)>=r.gap_mm+(r.cushion_mm??0),'search_mm too small');
    check(integer(r.smooth??0)&&(r.smooth??0)<=100,'smooth');
    check(typeof (r.rigid??false)==='boolean'&&!(r.rigid&&r.patch_mm)&&!((r.rigid||r.patch_mm)&&r.smooth),'incompatible spreading modes');
    if(r.view!==undefined)check(Object.hasOwn(views,r.view),'unsupported view '+r.view)
  }
  return method
}

export function resolver(asset){
  const parser=asset.parser,nodes=parser?.json.nodes,objects=[];
  asset.scene.traverse(o=>objects.push(o));
  function named(name){
    return objects.filter(o=>o.name===name||o.userData.name===name||nodes?.[parser?.associations.get(o)?.nodes]?.name===name)
  }
  return (name,primitive,bone=false)=>{
    const matches=named(name);
    if(bone){
      check(matches.length===1,'missing or ambiguous anchor '+name);
      return matches[0]
    }
    const found=new Set();
    for(const obj of matches){
      const candidates=obj.isMesh?[obj]:obj.children.filter(c=>c.isMesh);
      for(const [i,child] of candidates.entries()){
        const slot=parser?.associations.get(child)?.primitives??i;
        if(primitive===undefined||slot===primitive)found.add(child)
      }
    }
    check(found.size===1,'missing or ambiguous mesh '+name+' (specify primitive for multi-material nodes)');
    const mesh=[...found][0];
    check(!mesh.isInstancedMesh&&!mesh.isBatchedMesh,'instanced or batched mesh '+name);
    return mesh
  }
}
function selection(r,count){
  if(r.vertices!==undefined){
    check(Array.isArray(r.vertices)&&r.vertices.length&&r.vertices.every(i=>validId(i,count))&&
      new Set(r.vertices).size===r.vertices.length,'invalid vertices');
    return Uint32Array.from(r.vertices)
  }
  const range=r.range??[0,count];
  check(Array.isArray(range)&&range.length===2&&validId(range[0],count)&&integer(range[1])&&
    range[1]<=count&&range[0]<range[1],'invalid vertex range');
  return Uint32Array.from({length:range[1]-range[0]},(_,i)=>range[0]+i)
}
function neighbours(child,ids){
  const local=new Map(),edges=Array.from(ids,()=>new Set());
  ids.forEach((i,k)=>local.set(i,k));
  const f=triangles(child.mesh);
  for(let j=0;j<f.length;j+=3)for(let t=0;t<3;t++){
    const i=local.get(f[j+t]),k=local.get(f[j+(t+1)%3]);
    if(i!==undefined&&k!==undefined){edges[i].add(k);edges[k].add(i)}
  }
  return edges.map(s=>Uint32Array.from(s))
}
function panel(child,ids){
  const local=new Int32Array(child.size).fill(-1);
  ids.forEach((id,i)=>local[id]=i);
  const f=triangles(child.mesh),out=[],edges=[],seen=new Set();
  for(let j=0;j<f.length;j+=3){
    const i=local[f[j]],k=local[f[j+1]],h=local[f[j+2]];
    if(i<0||k<0||h<0)continue;
    out.push(i,k,h);
    // An open cuff has no reverse half-edge. Keep each edge once regardless of winding.
    for(let t=0;t<3;t++){
      const x=local[f[j+t]],y=local[f[j+(t+1)%3]];
      const key=Math.min(x,y)*ids.length+Math.max(x,y);
      if(!seen.has(key)){seen.add(key);edges.push(x,y)}
    }
  }
  return {faces:Uint32Array.from(out),edges:Uint32Array.from(edges)}
}
function spread(rule,peak){
  const {r,ids,amount,child}=rule;
  if(!peak&&!r.pull_mm)return;
  if(rule.method==='bend'||r.patch_mm){
    // Upper envelope of cones. A seed covered by a taller cone is
    // redundant everywhere (triangle inequality). Unlike a binary contact
    // mask, a grazing hit cannot transmit the global maximum to a full patch.
    const pts=child.p,source=rule.temp,slope=r.patch_mm?peak/(2*r.patch_mm*.001):r.slope??.8;
    source.set(amount);
    const seeds=rule.seeds;
    let len=0;
    for(let k=0;k<ids.length;k++)if(amount[k]>0)seeds[len++]=k;
    seeds.subarray(0,len).sort((i,j)=>source[j]-source[i]);
    // Bin by current X for many seeds. The same cone envelopes are
    // evaluated, but cones cannot touch points outside their own span.
    const indexed=len>32&&ids.length>=500;
    let left=Infinity,scale=0;
    if(indexed){
      rule.head??=new Int32Array(128);
      rule.next??=new Int32Array(ids.length);
      rule.head.fill(-1);
      let right=-Infinity;
      for(let k=0;k<ids.length;k++){
        const x=pts[3*ids[k]];left=Math.min(left,x);right=Math.max(right,x)
      }
      scale=127/Math.max(1e-8,right-left);
      for(let k=0;k<ids.length;k++){
        const b=(pts[3*ids[k]]-left)*scale|0;
        rule.next[k]=rule.head[b];rule.head[b]=k
      }
    }
    for(let t=0;t<len;t++){
      const k=seeds[t];
      const h=source[k];
      if(amount[k]>h)continue;
      const i=ids[k]*3,range=h/slope;
      const lo=indexed?Math.max(0,Math.floor((pts[i]-left-range)*scale)-1):0;
      const hi=indexed?Math.min(127,Math.floor((pts[i]-left+range)*scale)+1):0;
      for(let b=lo;b<=hi;b++)for(let n=indexed?rule.head[b]:0;n>=0&&n<ids.length;n=indexed?rule.next[n]:n+1){
        if(amount[n]>=h)continue;
        const j=ids[n]*3,dx=pts[j]-pts[i];
        if(Math.abs(dx)>range)continue;
        const dy=pts[j+1]-pts[i+1],dz=pts[j+2]-pts[i+2],d=dx*dx+dy*dy+dz*dz;
        if(d<range*range)amount[n]=Math.max(amount[n],h-slope*Math.sqrt(d))
      }
    }
    return
  }
  if(r.rigid){amount.fill(peak);return}
  if(r.smooth){
    const {links,temp}=rule;
    for(let it=0;it<r.smooth;it++){
      for(let k=0;k<ids.length;k++){
        let sum=amount[k];
        for(const j of links[k])sum+=amount[j];
        temp[k]=Math.max(amount[k],sum/(links[k].length+1))
      }
      amount.set(temp)
    }
  }
}

function triangleAt(surface,j){
  const {p,f}=surface;
  a.fromArray(p,3*f[j]);b.fromArray(p,3*f[j+1]);c.fromArray(p,3*f[j+2])
}
function frame(){
  right.subVectors(b,a).normalize();up.subVectors(c,a);
  axis.crossVectors(right,up);
  if(axis.lengthSq()<1e-22)return false;
  axis.normalize();up.crossVectors(axis,right);return true
}
function bind(rule){
  const {ids,surface,child,r}=rule;
  const tree=surface.near??=new Nearest(surface);
  rule.bindings=Array.from(ids,i=>{
    p.fromArray(child.p,3*i);
    check(tree.query(p,r.max_bind_mm*.001),r.part+' vertex '+i+' outside attachment range');
    triangleAt(surface,tree.face);
    check(frame(),'degenerate attachment');
    const weights=Triangle.getBarycoord(tree.point,a,b,c,xyz());
    delta.subVectors(p,tree.point);
    return {face:tree.face,weights,u:delta.dot(right),v:delta.dot(up),w:delta.dot(axis)}
  })
}
function displacement(rule,k){
  const {bindings,surface}=rule,{face,weights,u,v,w}=bindings[k];
  triangleAt(surface,face);
  if(!frame())return false;
  delta.copy(a).multiplyScalar(weights.x).addScaledVector(b,weights.y).addScaledVector(c,weights.z)
    .addScaledVector(right,u).addScaledVector(up,v).addScaledVector(axis,w).sub(p);
  return true
}
const origin=xyz(),limbA=xyz(),limbB=xyz();
function fade(x){return x<=0?0:x>=1?1:x*x*(3-2*x)}
function bendFrame(joints,space){
  origin.setFromMatrixPosition(joints[1].matrixWorld).applyMatrix4(space);
  limbA.setFromMatrixPosition(joints[0].matrixWorld).applyMatrix4(space).sub(origin).normalize();
  limbB.setFromMatrixPosition(joints[2].matrixWorld).applyMatrix4(space).sub(origin).normalize();
  // The inner elbow/knee has two opposing nearest surfaces. Project out
  // along their bisector, which moves continuously with the current pose.
  axis.addVectors(limbA,limbB).normalize();
  up.subVectors(limbB,limbA).normalize();
  right.crossVectors(axis,up).normalize();
  return right.lengthSq()>.5?fade((limbA.dot(limbB)+.98)/.22):0
}
function bendWeight(r,mask,index){
  delta.subVectors(p,origin);
  const dx=delta.dot(right),y=delta.dot(axis),dz=delta.dot(up);
  const width=r.radius_mm*.001,len=r.length_mm*.001;
  const code=(dx>width?1:dx< -width?2:0)|(dz>.78*width?4:dz< -.78*width?8:0)|(y>len?16:y<.04*width?32:0);
  if(mask)mask[index]=code;
  if(code)return 0;
  const x=Math.abs(dx),z=Math.abs(dz);
  return fade((width-x)/(.22*width))*fade((.78*width-z)/(.22*width))*
    fade((y-.04*width)/(.38*width))*fade((len-y)/(.2*len))
}
function bendDepth(rule,reach){
  const {projection}=rule.surface;
  const depth=projection.query(p,reach);
  if(!rule.r.rim_mm)return depth;
  // At a silhouette, a ray can change from a miss to a deep hit in one
  // frame. Start to lift the fabric while the edge approaches the point.
  const d=delta.subVectors(origin,p).dot(right);
  const step=Math.sign(d)*Math.min(.001*rule.r.rim_mm,Math.abs(d))*.5;
  if(!step)return depth;
  delta.copy(p).addScaledVector(right,step);
  const near=projection.query(delta,reach)-Math.abs(step)*1.6;
  delta.addScaledVector(right,step);
  return Math.max(depth,near,projection.query(delta,reach)-Math.abs(step)*3.2)
}
function bendSamples(rule,bend,reach,gap){
  // Coarse sleeves can cut the elbow even when all three vertices clear it.
  // Transfer each edge and face sample's required shift to its endpoints.
  const {panel:{faces:f,edges},r,amount,ids,child,surface,mask}=rule;
  const sample=(i,j,k=-1)=>{
    p.addVectors(a.fromArray(child.p,3*ids[i]),b.fromArray(child.p,3*ids[j]));
    if(k>=0)p.add(c.fromArray(child.p,3*ids[k]));
    p.multiplyScalar(k>=0?1/3:.5);
    const weight=bendWeight(r)*bend;
    if(!weight)return;
    const h=weight*(gap+bendDepth(rule,reach));
    if(h>0){
      amount[i]=Math.max(amount[i],h);amount[j]=Math.max(amount[j],h);
      if(k>=0)amount[k]=Math.max(amount[k],h)
    }
  };
  for(let j=0;j<f.length;j+=3)if(!(mask[f[j]]&mask[f[j+1]]&mask[f[j+2]]))sample(f[j],f[j+1],f[j+2]);
  for(let j=0;j<edges.length;j+=2)if(!(mask[edges[j]]&mask[edges[j+1]]))sample(edges[j],edges[j+1])
}
function direction(rule,space){
  const {anchor,rest,r}=rule;
  basis.multiplyMatrices(space,anchor.matrixWorld);
  if(rest)basis.multiply(rest);
  axis.fromArray(views[r.view??'front']).transformDirection(basis);
  up.set(0,1,0);
  if(Math.abs(axis.y)>.98)up.set(0,0,-1);
  right.crossVectors(up,axis).normalize();up.crossVectors(axis,right);
  if(r.radius_mm){
    // Move the probe cross with the head even at large roll angles.
    up.set(0,1,0).transformDirection(basis);
    if(Math.abs(axis.dot(up))<.98){right.crossVectors(up,axis).normalize();up.crossVectors(axis,right)}
  }
}
function solve(rule,space,gain,dt){
  const {r,method,child,ids,surface,amount,dirs}=rule;
  const reach=(r.search_mm??r.limit_mm+r.gap_mm)*.001,limit=r.limit_mm*.001;
  const gap=(r.gap_mm??0)*.001,radius=(r.radius_mm??0)*.001,weight=gain*(r.strength??1);
  let peak=0,missed=0,minimum=Infinity,excluded=0;
  const projected=method==='clearance'||method==='bend';
  const bend=method==='bend'?bendFrame(rule.joints,space):1;
  if(method==='bend')rule.bendDirection=axis.toArray();
  if(projected&&bend){
    if(method==='clearance'){
      direction(rule,space);
      rule.direction=axis.toArray()
    }
    const projection=surface.projection??=new Projection(surface);
    if(method==='bend'||projection.windowed||!surface.projected||!projection.z.equals(axis)||!projection.x.equals(right)){
      projection.refit(right,up,axis,origin,method==='bend'?radius:0);surface.projected=true
    }
  }
  const batch=projected&&bend&&surface.projection.probe(rule,origin,reach,radius,gap,method==='bend'?bend:0);
  if(batch){
    peak=batch[18];minimum=batch[19];missed=batch[20];excluded=batch[21]
  }else for(let k=0;k<ids.length;k++){
    p.fromArray(child.p,3*ids[k]);
    let need=-Infinity;
    if(method==='attach'){
      if(displacement(rule,k)){need=delta.length();delta.normalize().toArray(dirs,k*3)}
    }else if(projected){
      const factor=method==='bend'?bend*bendWeight(r,rule.mask,k):1;
      if(method==='bend'&&(!bend||rule.mask[k])){excluded++;amount[k]=-Infinity;continue}
      if(factor>0){
        const depth=method==='bend'?bendDepth(rule,reach):surface.projection.query(p,reach,radius);
        need=(gap+depth)*factor;minimum=Math.min(minimum,-depth)
      }
    }else{
      const t=surface.near;
      if(t.query(p,reach,rule.hint[k])){
        rule.hint[k]=t.face/3+1;
        delta.subVectors(p,t.point);
        const normal=t.smooth(up);
        const sign=delta.dot(normal)<0?-1:1,dist=sign*Math.sqrt(t.best);
        if(r.smooth||Math.abs(dist)<=1e-10)delta.copy(normal);else delta.multiplyScalar(1/dist);
        delta.toArray(dirs,3*k);
        minimum=Math.min(minimum,dist);need=gap-dist
      }else dirs.fill(0,k*3,k*3+3)
    }
    if(!Number.isFinite(need))missed++;
    amount[k]=need;peak=Math.max(peak,need)
  }
  if(!batch&&method==='bend'&&bend)bendSamples(rule,bend,reach,gap);
  const cushion=Math.min((r.cushion_mm??0)*.001,peak*2.5);
  // Loose cloth can optionally follow the support inward. Misses never
  // attract. The largest signed correction keeps a rigid piece planar.
  const pull=(r.pull_mm??0)*.001;
  let top=-pull,atLimit=0;
  for(let k=0;k<ids.length;k++){
    const h=cushion?Math.max(0,cushion-Math.abs(amount[k])):0;
    const u=pull&&Number.isFinite(amount[k])?amount[k]:Math.max(0,amount[k])+(h?h*h/(4*cushion):0);
    if(u>limit||(pull&&u< -pull))atLimit++;
    amount[k]=Math.min(limit,Math.max(-pull,u));top=Math.max(top,amount[k])
  }
  spread(rule,top);
  if(rule.history){
    // Critically damped return toward the CURRENT constraint. A stronger
    // constraint is always applied immediately. Re-evaluating a timestamp
    // starts from the same previous sample, with no accumulated drift.
    if(dt!==0){
      rule.previous.set(rule.history);rule.velocity0.set(rule.velocity);
      rule.elapsed=dt>0&&dt<=.1?dt:0
    }
    const t=rule.elapsed,omega=2600/r.release_ms,decay=Math.exp(-omega*t);
    for(let k=0;k<ids.length;k++){
      const excess=rule.previous[k]-amount[k];
      if(!t||excess<=0){rule.velocity[k]=0;continue}
      const v=rule.velocity0[k],c=v+omega*excess;
      const h=(excess+c*t)*decay;
      if(h>1e-6){
        amount[k]+=Math.min(h,excess);
        rule.velocity[k]=Math.min(0,(v-omega*c*t)*decay)
      }else rule.velocity[k]=0
    }
    rule.history.set(amount)
  }
  let moved=0,max=0;
  for(let k=0;k<ids.length;k++){
    const h=amount[k]*weight;
    if(Math.abs(h)<=1e-9)continue;
    if(projected)delta.copy(axis);else delta.fromArray(dirs,3*k);
    if(!delta.lengthSq())continue;
    child.move(ids[k],delta.multiplyScalar(h));moved++;max=Math.max(max,Math.abs(h))
  }
  return {id:rule.id,part:r.part,method,vertices:ids.length,moved,missed,excluded,at_limit:atLimit,
    min_before_mm:Number.isFinite(minimum)?minimum*1000:null,peak_mm:max*1000}
}

export class LiveFit {
  static from(asset,spec=asset.scene.userData.form3dLiveFit,options){
    return spec?new LiveFit(asset,spec,options):null
  }
  constructor(asset,spec,{palette=null}={}){
    const areas=spec.areas??[];
    check(spec.version===1&&Array.isArray(spec.follow)&&Array.isArray(areas)&&(spec.follow.length||areas.length),'expected version 1 and at least one constraint');
    this.root=asset.scene;this.palette=palette;
    this.inverse=new Matrix4();this.enabled=true;this.strength=1;this.report=[];
    const resolve=resolver(asset);
    const jobs=spec.follow.map((r,i)=>{
      const method=validate(r);
      const mesh=resolve(r.part,r.primitive),target=resolve(r.against,r.target_primitive);
      const n=mesh.geometry.attributes.position.count,t=target.geometry.attributes.position.count;
      check((r.count===undefined||r.count===n)&&(r.target_count===undefined||r.target_count===t),'vertex count changed: '+r.part);
      return {r,method,mesh,target,ids:selection(r,n),id:r.id??String(i)}
    });
    const owners=new Map(),uses=new Map(),names=new Set();
    this.root.traverse(m=>{
      if(!m.isMesh)return;
      const attr=m.geometry.attributes.position;
      uses.set(attr,(uses.get(attr)??0)+1)
    });
    for(const {mesh,ids,id} of jobs){
      check(!names.has(id),'duplicate rule id '+id);names.add(id);
      check(uses.get(mesh.geometry.attributes.position)===1,'shared geometry on '+mesh.name+'; make the primitive unique');
      if(!owners.has(mesh))owners.set(mesh,new Set());
      const used=owners.get(mesh);
      for(const i of ids){check(!used.has(i),'overlapping rules on '+mesh.name);used.add(i)}
    }
    this.meshes=new Map();
    this.areas=[];
    const guarded=new Set();
    for(const r of areas){
      const mesh=resolve(r.part,r.primitive);
      check(!guarded.has(mesh)&&uses.get(mesh.geometry.attributes.position)===1,'area constraints need unique geometry');
      guarded.add(mesh);
      const source=new PoseMesh(mesh,true);
      this.meshes.set(mesh,source);this.areas.push(new AreaConstraint(source,r))
    }
    for(const mesh of new Set(jobs.flatMap(j=>[j.mesh,j.target])))
      if(!this.meshes.has(mesh))this.meshes.set(mesh,new PoseMesh(mesh,owners.has(mesh)));
    this.rules=[];this.surfaces=[];this.prepare();
    while(jobs.length){
      const i=jobs.findIndex(j=>!jobs.some(k=>k.mesh===j.target));
      check(i>=0,'cyclic support graph');
      const job=jobs.splice(i,1)[0],{r,ids,mesh,target,method}=job;
      const child=this.meshes.get(mesh),parent=this.meshes.get(target);
      const key=JSON.stringify(r.target_bounds_mm??null);
      let surface=this.surfaces.find(s=>s.parent===parent&&s.key===key);
      if(!surface){
        const f=triangles(target,r.target_bounds_mm);
        surface={key,parent,p:parent.p,f,ids:Uint32Array.from(new Set(f)).sort()};
        parent.read(surface.ids);this.surfaces.push(surface)
      }
      const anchor=r.anchor?resolve(r.anchor,null,true):target;
      let rest=null;
      if(r.anchor){
        const sk=target.skeleton,idx=sk?.bones.indexOf(anchor)??-1;
        rest=idx>=0?sk.boneInverses[idx].clone():new Matrix4().multiplyMatrices(this.inverse,anchor.matrixWorld).invert()
      }
      const rule={...job,child,surface,anchor,rest,amount:new Float64Array(ids.length),
        dirs:new Float64Array(ids.length*3)};
      if(r.smooth){rule.links=neighbours(child,ids);rule.temp=rule.amount.slice()}
      if(r.release_ms){
        rule.previous=rule.amount.slice();rule.history=rule.amount.slice();
        rule.velocity=rule.amount.slice();rule.velocity0=rule.amount.slice();rule.elapsed=0
      }
      if(method==='bend'||r.patch_mm){
        rule.temp=rule.amount.slice();rule.seeds=new Uint32Array(ids.length)
      }
      if(method==='bend'){
        rule.joints=r.chain.map(name=>resolve(name,null,true));
        rule.panel=panel(child,ids);rule.mask=new Uint8Array(ids.length)
      }
      if(method==='clearance'||method==='bend')(surface.projectors??=[]).push(rule);
      if(method==='attach'){child.read(ids);bind(rule)}
      if(method==='normal'){
        rule.hint=new Uint32Array(ids.length);
        surface.near??=new Nearest(surface);
        surface.near.normals??=new Float64Array(surface.p.length)
      }
      this.rules.push(rule)
    }
  }
  // Optional scheduling for costly, independent leaf constraints. Reuse the
  // last local displacement for one or two short frames. Morphing and
  // skinning still use the current pose. Do not reuse a support in a chain.
  stagger({groups,holdMS=22}){
    check(Array.isArray(groups)&&groups.length>=2&&groups.length<=3&&groups.every(Array.isArray)&&
      number(holdMS,true)&&holdMS<=40,'invalid stagger groups or holdMS');
    const seen=new Set();
    for(const [phase,ids] of groups.entries())for(const name of ids){
      const rule=this.rules.find(r=>r.id===name);
      check(rule&&!seen.has(name)&&!this.rules.some(r=>r.target===rule.mesh||r.mesh===rule.target)&&
        !this.areas.length&&rule.method!=='attach','stagger requires independent leaf rules '+name);
      seen.add(name);
      // Subtract in double precision. Reapplying a rounded float delta can
      // toggle a near-coplanar vertex between two values on alternate frames.
      rule.cache={phase,hold:holdMS*.001,delta:new Float64Array(rule.ids.length*3),
        indices:new Uint32Array(rule.ids.length),count:0}
    }
    this.phases=groups.length;
    this.reset()
  }
  prepare(){
    this.root.updateWorldMatrix(true,false);
    this.root.updateMatrixWorld(true);
    this.inverse.copy(this.root.matrixWorld).invert();
    for(const m of this.meshes.values())m.prepare(this.inverse,this.palette)
  }
  restore(){for(const m of this.meshes.values())m.restore()}
  reset(){this.time=undefined;this.phase=0;this.restore()}
  setEnabled(on){this.enabled=!!on;if(!on)this.reset();return this}
  update(seconds,readHeld=true){
    this.restore();this.report=[];
    if(!this.enabled||this.strength===0){this.time=undefined;return this.report}
    const dt=Number.isFinite(seconds)&&Number.isFinite(this.time)?seconds-this.time:-1;
    check(number(this.strength)&&this.strength<=1,'invalid global strength');
    try{
      this.prepare();
      this.phase=dt>0?(this.phase+1)%(this.phases??1):0;
      for(const s of this.surfaces){s.ready=s.projected=false}
      for(const rule of this.rules){
        const {surface,child,ids,cache}=rule;
        if(cache&&dt>0&&this.phase!==cache.phase&&seconds-cache.time<=cache.hold&&
            cache.strength===this.strength&&cache.report){
          const pos=child.position,arr=child.plain?pos.array:null,s=child.saved;
          for(let k=0;k<cache.count;k++){
            const a=3*k,x=cache.delta[a],y=cache.delta[a+1],z=cache.delta[a+2];
            const i=cache.indices[k],j=3*i;
            child.changed.push(i);child.written[i]=1;
            if(arr){
              s[j]=arr[j];s[j+1]=arr[j+1];s[j+2]=arr[j+2];
              arr[j]+=x;arr[j+1]+=y;arr[j+2]+=z
            }else{
              s[j]=pos.getX(i);s[j+1]=pos.getY(i);s[j+2]=pos.getZ(i);
              pos.setXYZ(i,s[j]+x,s[j+1]+y,s[j+2]+z)
            }
          }
          // Stagger only accepts leaves. Rendering uses the actual attribute
          // and the current skin. No dependent constraint needs this CPU copy.
          if(readHeld)child.read(ids);
          this.report.push({...cache.report,heldMS:(seconds-cache.time)*1000});
          continue
        }
        if(!surface.ready){
          surface.parent.read(surface.ids);surface.near?.refit();surface.ready=true
        }
        const elapsed=cache&&dt>0&&Number.isFinite(cache.time)?seconds-cache.time:dt;
        const start=child.changed.length;
        child.read(ids);const report=solve(rule,this.inverse,this.strength,elapsed);
        this.report.push(report);
        if(cache){
          cache.time=seconds;cache.strength=this.strength;cache.report=report;
          const pos=child.position;
          cache.count=child.changed.length-start;
          for(let k=0;k<cache.count;k++){
            const i=cache.indices[k]=child.changed[start+k],j=i*3,a=3*k;
            cache.delta[a]=pos.getX(i)-child.saved[j];
            cache.delta[a+1]=pos.getY(i)-child.saved[j+1];
            cache.delta[a+2]=pos.getZ(i)-child.saved[j+2]
          }
        }
      }
      for(const area of this.areas)this.report.push(area.update(this.strength));
      for(const m of this.meshes.values())m.commit();
      this.time=seconds;
      return this.report
    }catch(err){this.reset();this.report=[];throw err}
  }
  dispose(){this.setEnabled(false);this.areas.length=this.rules.length=this.surfaces.length=this.report.length=0;this.meshes.clear()}
}
