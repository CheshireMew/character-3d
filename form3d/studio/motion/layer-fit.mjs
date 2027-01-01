// A reusable rest-space binding for dense garments. No clip or pose cache.
// The triangle solver owns topology and can independently audit any frame.
import {Vector3,Matrix4} from 'three';

const displacement=new Vector3();
const stride=21; // sizeof(Patch)/4 in mesh-contact.cpp
const mm=x=>Math.round(x*1e6)/1000;
function patches(n,points,step,fields){
  const {position:p,count,groups:g,f,ids}=n;
  const parent=Uint32Array.from({length:count},(_,i)=>g[i]);
  const find=i=>{
    while(i!==parent[i]){parent[i]=parent[parent[i]];i=parent[i]}
    return i
  };
  for(let i=0;i<f.length;i+=3)for(let j=1;j<3;j++)parent[find(f[i+j])]=find(f[i]);
  // By default each connected panel has its own field. A sewn facing can
  // share the field of an earlier layer without duplicating its impulses.
  const field=n.options.field??n;
  const bins=fields.get(field)??new Map(),locked=new Set((n.options.pinned??[]).map(i=>g[i]));
  fields.set(field,bins);
  const panel=i=>n.options.field?0:find(i);
  const key=(x,y,z)=>x+8192*(y+8192*z);
  const start=points.length;
  n.start=start;
  const samples=[];
  for(const i of ids){
    if(g[i]!==i)continue;
    const root=panel(i);
    if(!bins.has(root))bins.set(root,new Map());
    const bin=bins.get(root);
    const x=p[i*3]/step,y=p[i*3+1]/step,z=p[i*3+2]/step;
    const a=Math.floor(x),b=Math.floor(y),c=Math.floor(z),k=key(a,b,c);
    const score=(x-a-.5)**2+(y-b-.5)**2+(z-c-.5)**2;
    if(!bin.has(k)){
      bin.set(k,points.length);points.push({n,i,score});samples.push(i)
    }else{
      const j=bin.get(k);
      if(j>=start&&score<points[j].score){points[j]={n,i,score};samples[j-start]=i}
    }
  }
  n.samples=Uint32Array.from(samples);
  n.links=new ArrayBuffer(count*24);
  const index=new Uint32Array(n.links),weight=new Float32Array(n.links);
  const nearest=new Uint32Array(3),dist=new Float64Array(3);
  for(const i of ids){
    if(locked.has(g[i])||!n.targets.length)continue;
    const bin=bins.get(panel(i)),x=p[i*3],y=p[i*3+1],z=p[i*3+2];
    const a=Math.floor(x/step),b=Math.floor(y/step),c=Math.floor(z/step);
    dist.fill(Infinity);
    for(let u=a-1;u<=a+1;u++)for(let v=b-1;v<=b+1;v++)for(let w=c-1;w<=c+1;w++){
      const j=bin.get(key(u,v,w));
      if(j===undefined)continue;
      const t=points[j].i*3,q=points[j].n.position,d=(x-q[t])**2+(y-q[t+1])**2+(z-q[t+2])**2;
      let h=2;
      if(d>=dist[h])continue;
      while(h>0&&d<dist[h-1]){dist[h]=dist[h-1];nearest[h]=nearest[h-1];h--}
      dist[h]=d;nearest[h]=j
    }
    let sum=0;
    for(let j=0;j<3;j++){
      index[i*6+j]=nearest[j];
      sum+=weight[i*6+3+j]=1/(dist[j]+1e-13)
    }
    for(let j=0;j<3;j++)weight[i*6+3+j]/=sum
  }
  n.locked=locked
}
function check(x,lo,hi,name){
  if(!Number.isFinite(x)||x<lo||x>hi)throw Error('Invalid cloth '+name);
  return x
}
const smooth=x=>x<=0?0:x>=1?1:x*x*(3-2*x);
// Thin shells cannot tell which side of the thigh a panel belonged to
// after a deep crossing. Transport the front hem with the leg first.
// Use a pelvis-relative hinge, with axes taken from the bind pose.
class Hem {
  constructor(e,q){
    const bone=name=>{
      const node=e.root.getObjectByName(name);
      if(!node?.isBone)throw Error('Missing hem joint '+name);
      return node
    };
    this.base=bone(q.pelvis);
    this.rest=new Matrix4().multiplyMatrices(e.inverse,this.base.matrixWorld).invert();
    this.transform=new Matrix4();this.inv=new Matrix4();
    this.height=check(q.waistMM,10,600,'waistMM')*.001;
    this.front=check(q.frontMM,10,400,'frontMM')*.001;
    this.width=check(q.widthMM,10,600,'widthMM')*.001;
    this.offset=check(q.freeAngle??.3,0,1.4,'freeAngle');
    this.hinge=check(q.hinge??1,0,1,'hinge');
    this.wrap=check(q.wrapMM??0,0,400,'wrapMM')*.001;
    if(!Array.isArray(q.legs)||!q.legs.length)throw Error('Expected hip and knee joints');
    this.legs=q.legs.map(([a,b])=>{
      const hip=bone(a),knee=bone(b);
      const center=new Vector3().setFromMatrixPosition(hip.matrixWorld).applyMatrix4(e.inverse);
      return {hip,knee,center,angle:0}
    });
    if(!e.nodes.some(n=>n.options.hem))throw Error('hem needs a participating garment');
    for(const n of e.nodes)if(n.options.hem){
      // Transport the overlapping upper part of a long panel with the short
      // skirt. Fade out below the hip so the free end can keep its own motion.
      const profile=n.options.hem;
      if(!n.targets.length||profile!==true&&(!profile||typeof profile!=='object'||Array.isArray(profile)))
        throw Error('Invalid hem panel '+n.name);
      const band=profile!==true?check(profile.dropMM,1,3000,'hem.dropMM')*.001:Infinity;
      const fade=profile!==true?check(profile.fadeMM??profile.dropMM/2,1,profile.dropMM,'hem.fadeMM')*.001:1;
      const fixed=new Set((n.options.pinned??[]).map(i=>n.groups[i]));
      const ids=[];
      n.hingeWeights=new Float32Array(n.count*this.legs.length);
      n.bindPosition=n.position.slice();
      for(const i of n.ids){
        if(fixed.has(n.groups[i]))continue;
        const y=n.position[i*3+1],z=n.position[i*3+2];
        const x=n.position[i*3];
        let active=false;
        for(const [j,{center:c}] of this.legs.entries()){
          const weight=smooth(1.6-Math.abs(x-c.x)/this.width)*smooth((z-c.z+this.wrap)/(this.front+this.wrap))
            *smooth((y-c.y+band)/fade);
          if(weight&&y<c.y+this.height+.04){n.hingeWeights[i*this.legs.length+j]=weight;active=true}
        }
        if(active)ids.push(i)
      }
      n.hemIds=Uint32Array.from(ids)
    }
  }
  update(e){
    this.transform.multiplyMatrices(e.inverse,this.base.matrixWorld).multiply(this.rest);
    this.inv.copy(this.transform).invert().multiply(e.inverse);
    let active=false;
    for(const leg of this.legs){
      const v=displacement.setFromMatrixPosition(leg.knee.matrixWorld).applyMatrix4(this.inv).sub(leg.center);
      leg.angle=Math.max(0,Math.min(1.8,Math.atan2(v.z,-v.y))-this.offset);
      active||=leg.angle>0
    }
    return active
  }
  apply(n){
    const {hemIds,pose,lift,bindPosition:rest}=n;
    const m=this.transform.elements;
    pose.read(hemIds);
    let peak=0;
    for(let k=0;k<hemIds.length;k++){
      const j=3*hemIds[k],x=rest[j],y=rest[j+1],z=rest[j+2];
      let angle=0,cy=0,cz=0;
      for(let v=0;v<this.legs.length;v++){
        const leg=this.legs[v];
        const c=leg.center;
        const h=leg.angle*n.hingeWeights[hemIds[k]*this.legs.length+v];
        if(h>angle){angle=h;cy=c.y+this.height;cz=c.z+this.front*this.hinge}
      }
      if(!angle)continue;
      const w=smooth(angle/.55)*smooth((cy+.04-y)/.09);
      cy-=this.height*(1-this.hinge);
      const co=Math.cos(angle),si=Math.sin(angle);
      const Y=cy+(y-cy)*co+(z-cz)*si,Z=cz+(z-cz)*co-(y-cy)*si;
      const a=lift[j]=(x*m[0]+Y*m[4]+Z*m[8]+m[12]-pose.p[j])*w;
      const b=lift[j+1]=(x*m[1]+Y*m[5]+Z*m[9]+m[13]-pose.p[j+1])*w;
      const c=lift[j+2]=(x*m[2]+Y*m[6]+Z*m[10]+m[14]-pose.p[j+2])*w;
      peak=Math.max(peak,a*a+b*b+c*c)
    }
    return Math.sqrt(peak)
  }
  accelerate(n,wasm){
    for(let k=0;k<2;k++){
      const {center,angle}=this.legs[k];
      n.params[k*3]=angle;
      n.params[k*3+1]=center.y+this.height*this.hinge;
      n.params[k*3+2]=center.z+this.front*this.hinge
    }
    const e=this.transform.elements;
    for(let a=0;a<4;a++)for(let b=0;b<3;b++)n.params[6+a*3+b]=e[4*a+b];
    n.input.set(n.attr.array);
    return wasm.hemLift(n.hemIds.length,n.props,n.input.byteOffset,n.skinPtr,n.bonePtr,n.translation.byteOffset,
      n.liftPtr,n.params.byteOffset,n.params.byteOffset+24,this.trig,.04+this.height*(1-this.hinge),n.hemPtr)
  }
}
function skinPalette(n){
  const {pose,boneData,translation}=n;
  for(let k=0;k<pose.used.length;k++){
    const j=pose.used[k],e=pose.bones[j].elements;
    for(let a=0;a<3;a++)for(let b=0;b<3;b++)boneData[9*j+3*a+b]=e[4*a+b];
    if(translation)for(let b=0;b<3;b++)translation[3*j+b]=e[12+b]
  }
}
export class LayerFit {
  constructor(exact,spec){
    const {nodes,pairs,f}=exact;
    if(exact.capture)throw Error('Realtime patches require native mesh positions');
    const step=check(spec.spacingMM??22,1,250,'spacingMM')*.001;
    this.radius=check(spec.radiusMM??step*850,.1,250,'radiusMM')*.001;
    this.speed=check(spec.speedMMs??105,1,10000,'speedMMs')*.001;
    this.tau=check(spec.releaseMS??55,0,1000,'releaseMS')*.001;
    this.limit=check(spec.dynamicMM??exact.settings.limitMM,.01,100,'dynamicMM')*.001;
    this.mode=exact.mode;this.enabled=true;this.exact=exact;this.nodes=nodes;this.pairs=pairs;
    this.watch=exact.watch;
    this.refinePasses=spec.refinePasses??0;
    this.selfChecked=pairs.filter(r=>r.self).length;
    if(nodes.length>1024)throw Error('Too many garment parts');
    // Retain original values only for edited vertices. The bind repair is
    // applied before LiveFit and can be removed independently on disable.
    const points=[],fields=new Map();
    try{
      this.bind=exact.update();
      if(spec.hem)this.hem=new Hem(exact,spec.hem);
      else if(nodes.some(n=>n.options.hem))throw Error('Missing hem configuration');
      for(const [part,n] of nodes.entries()){
        n.part=part;
        const pose=n.pose;
        n.repair=Uint32Array.from(pose.changed);
        n.original=pose.saved?.slice();n.fitted=new Float32Array(3*n.count);
        for(const i of n.repair)displacement.fromBufferAttribute(n.attr,i).toArray(n.fitted,3*i);
        pose.changed.length=0;pose.written?.fill(0);
        patches(n,points,step,fields)
      }
      this.applied=true;
      const total=this.count=points.length;
      let size=1;
      while(size<2*total)size*=2;
      this.mask=size-1;
      // Grow a separate instance for the patch workspace. Growing the exact
      // instance would detach all the persistent BVH views.
      const wasm=this.wasm=exact.workspace();
      let off=wasm.__heap_base.value;
      const space=bytes=>{const a=off;off+=bytes;return a};
      if(spec.hem?.accelerate&&this.hem.legs.length===2)this.hem.trig=space(1025*8);
      this.ptr=space(total*stride*4);this.table=space(size*4);
      this.matrix=space(nodes.length**2*4);this.out=space(24);
      const max=Math.max(...nodes.map(n=>n.count));
      this.shifts=space(max*12);this.active=space(max*4);
      this.bits=space(Math.ceil(max/32)*4);
      for(const n of nodes){
        n.map=space(n.links.byteLength);
        if(n.targets.length)n.dependents=space((total+1+n.count*3)*4);
        if(n.hemIds){n.liftPtr=space(n.count*12);n.hemPtr=space(n.hemIds.byteLength)}
        if(n.pose.skin&&n.targets.length&&!exact.palette&&n.pose.plain){
          n.skinPtr=space(32*n.count);n.bonePtr=space(n.pose.bones.length*36)
          if(n.hemIds&&this.hem.trig&&!n.pose.morphs.length){
            n.props=space(20*n.count);n.base=space(12*n.count);
            n.trans=space(n.pose.bones.length*12);n.parameters=space(18*4)
          }
        }
      }
      const pages=Math.ceil((off-wasm.memory.buffer.byteLength)/65536);
      if(pages>0)wasm.memory.grow(pages);
      const buf=wasm.memory.buffer;
      if(this.hem?.trig){
        const trig=new Float32Array(buf,this.hem.trig,2050);
        for(let i=0;i<=1024;i++){trig[i*2]=Math.cos(i/512);trig[i*2+1]=Math.sin(i/512)}
      }
      for(const n of nodes)if(n.props){
        const props=new Float32Array(buf,n.props,n.count*5);
        n.input=new Float32Array(buf,n.base,n.count*3);
        n.params=new Float32Array(buf,n.parameters,18);
        n.translation=new Float32Array(buf,n.trans,n.pose.bones.length*3);
        for(const i of n.hemIds){
          for(let k=0;k<3;k++)props[5*i+k]=n.bindPosition[3*i+k];
          props[5*i+3]=n.hingeWeights[2*i];props[5*i+4]=n.hingeWeights[2*i+1]
        }
      }
      for(const n of nodes)if(n.hemIds){
        n.lift=new Float32Array(buf,n.liftPtr,3*n.count);
        new Uint32Array(buf,n.hemPtr,n.hemIds.length).set(n.hemIds)
      }
      this.stats=new Float32Array(buf,this.out,6);this.hits=new Uint32Array(buf,this.out,2);
      this.moves=new Float32Array(buf,this.shifts,3*max);this.dirty=new Uint32Array(buf,this.active,max);
      const float=this.data=new Float32Array(buf,this.ptr,stride*total);
      const id=new Uint32Array(buf,this.ptr,stride*total),allowed=new Uint32Array(buf,this.matrix,nodes.length**2);
      for(const {item,base} of pairs)allowed[item.part*nodes.length+base.part]=1;
      for(const n of nodes){
        new Uint8Array(buf,n.map,n.links.byteLength).set(new Uint8Array(n.links));n.links=null;
        if(n.dependents)wasm.dependents(n.map,n.count,n.dependents,total)
      }
      for(const n of nodes)if(n.skinPtr){
        const joints=new Uint32Array(buf,n.skinPtr,n.count*8),weights=new Float32Array(buf,n.skinPtr,n.count*8);
        for(let i=0;i<n.count;i++)for(let k=0;k<4;k++){
          joints[8*i+k]=n.pose.joints[4*i+k];weights[8*i+k+4]=n.pose.skin[4*i+k]
        }
        n.boneData=new Float32Array(buf,n.bonePtr,n.pose.bones.length*9)
      }
      for(const [k,{n,i}] of points.entries()){
        const j=k*stride;
        for(let t=0;t<3;t++)float[j+t]=n.position[3*i+t];
        id[j+15]=n.part;
        float[j+20]=n.locked.has(n.groups[i])?0:Math.min(this.limit,check(n.options.dynamicMM??100,0,100,'dynamicMM')*.001)
      }
    }catch(e){this.dispose();throw e}
  }
  setBind(on){
    if(this.applied===on)return;
    for(const n of this.nodes){
      if(!n.repair?.length)continue;
      const values=on?n.fitted:n.original;
      for(const i of n.repair)n.attr.setXYZ(i,values[3*i],values[3*i+1],values[3*i+2]);
      n.attr.needsUpdate=true;n.mesh.frustumCulled=on?false:n.pose.culled
    }
    this.applied=on
  }
  restore(){this.exact.restore()}
  reset(){this.previous=null}
  prepare(){
    this.setBind(this.enabled&&this.mode==='correct')
  }
  update({time,clip,reset=false,prepared}={}){
    this.restore();this.prepare();
    if(!this.enabled||this.mode==='off'){this.reset();return this.report=null}
    const {exact,nodes,data,wasm}=this,prev=this.previous;
    const dt=!reset&&prev?.clip===clip&&prev?.mode===this.mode?time-prev.time:0;
    this.reset();
    try{
      if(prepared)exact.inverse.copy(prepared);
      else{
        exact.root.updateWorldMatrix(true,false);exact.root.updateMatrixWorld(true);
        exact.inverse.copy(exact.root.matrixWorld).invert()
      }
      const lift=this.hem?.update(exact)&&this.mode==='correct';
      let hem=0;
      for(const n of nodes){
        n.pose.prepare(exact.inverse,exact.palette);n.pose.read(n.samples);
        if(n.lift&&lift){
          if(n.props){
            skinPalette(n);
            hem=Math.max(hem,this.hem.accelerate(n,wasm))
          }else{
            for(const i of n.hemIds)n.lift[3*i]=n.lift[3*i+1]=n.lift[3*i+2]=0;
            hem=Math.max(hem,this.hem.apply(n))
          }
        }
        let j=n.start*stride+3;
        const p=n.pose.p;
        for(let k=0;k<n.samples.length;k++,j+=stride){
          const i=3*n.samples[k];
          data[j]=p[i];data[j+1]=p[i+1];data[j+2]=p[i+2];
          if(n.lift&&lift){data[j]+=n.lift[i];data[j+1]+=n.lift[i+1];data[j+2]+=n.lift[i+2]}
          if(!Number.isFinite(data[j]+data[j+1]+data[j+2]))throw Error('Invalid patch position '+n.name)
        }
      }
      const moving=wasm.patchStep(this.ptr,this.count,this.table,this.mask,this.matrix,nodes.length,this.radius,
        dt,this.tau,this.speed,this.out,this.mode==='correct');
      let moved=0;
      if(this.stats[3]>0||hem>0)for(const n of nodes){
        if(!n.targets.length)continue;
        const {pose,boneData}=n;
        if(boneData&&!(n.props&&lift))skinPalette(n);
        const count=wasm.scatter(this.ptr,n.map,n.count,this.shifts,this.active,n.skinPtr,n.bonePtr,lift?n.liftPtr:0,
          n.dependents,this.count,this.bits,n.hemPtr,n.hemIds?.length??0,this.table,moving);
        if(boneData){
          const arr=n.attr.array,saved=pose.saved,offset=this.moves;
          for(let k=0;k<count;k++){
            const i=this.dirty[k],j=i*3;
            pose.changed.push(i);pose.written[i]=1;
            saved[j]=arr[j];saved[j+1]=arr[j+1];saved[j+2]=arr[j+2];
            arr[j]+=offset[j];arr[j+1]+=offset[j+1];arr[j+2]+=offset[j+2]
          }
        }else for(let k=0;k<count;k++){
          const i=this.dirty[k];
          pose.move(i,displacement.fromArray(this.moves,i*3))
        }
        moved+=count;n.pose.commit()
      }
      const refinement=this.refinePasses&&this.mode==='correct'?this.refine():null;
      if(Number.isFinite(time))this.previous={time,clip,mode:this.mode};
      return this.report={mode:this.mode,solver:'realtime',checked:this.pairs.length,selfChecked:this.selfChecked,
        patches:this.count,inter:this.hits[0],self:this.hits[1],moved,depthMM:mm(this.stats[2]),
        hemMM:mm(hem),maxMM:mm(this.stats[3]),changeMM:mm(this.stats[4]),reversalMM:mm(this.stats[5]),
        continuous:dt>0&&dt<=.125,needsReview:true,details:[],...refinement&&{refinement}}
    }catch(e){this.restore();throw e}
  }
  // Optional final-frame pass. Start from the actual animated cloth rather
  // than calling exact.update(), which would first undo the sparse solution.
  refine(){
    const e=this.exact,mode=e.mode,passes=e.settings.passes;
    const read=()=>{
      for(const n of this.nodes){
        n.pose.read(n.ids);n.position.set(n.pose.p)
      }
      return e.solve()
    };
    try{
      e.mode='correct';e.settings.passes=this.refinePasses;
      const trial=read(),pending=new Map();
      for(const n of this.nodes){
        const {pose,attr,delta:d}=n;
        if(!n.targets.length)continue;
        const ids=[],previous=[];
        for(const i of n.ids){
          if(!d[3*i]&&!d[3*i+1]&&!d[3*i+2])continue;
          ids.push(i);previous.push(attr.getX(i),attr.getY(i),attr.getZ(i));
          pose.move(i,displacement.fromArray(d,3*i))
        }
        if(!ids.length)continue;
        pose.commit();
        pending.set(n,()=>{
          for(let j=0;j<ids.length;j++)attr.setXYZ(ids[j],previous[j*3],previous[j*3+1],previous[j*3+2]);
          attr.needsUpdate=true
        })
      }
      // Quantizing back to POSITION after inverse skinning can re-introduce
      // intersections. Check each pair independently, including zero baselines.
      const baseline=new Map(trial.details.map(d=>[d.pairIndex,d.before]));
      e.mode='detect';
      let result=read(),rolledBack=0;
      for(;;){
        const bad=new Set();
        for(const {pairIndex,after} of result.details){
          const before=baseline.get(pairIndex);
          if(after.crossings<=(before?.crossings??0)&&after.inside<=(before?.inside??0))continue;
          const {item,base}=this.pairs[pairIndex];
          bad.add(item);bad.add(base)
        }
        if(!bad.size)break;
        const size=pending.size;
        for(const part of bad)if(pending.has(part)){
          pending.get(part)();pending.delete(part);rolledBack++
        }
        if(size===pending.size)throw Error('精修后的网格无法恢复原接触状态');
        result=read()
      }
      return {passes:this.refinePasses,rolledBack,retained:pending.size,
        live:{inter:trial.before-trial.selfBefore,self:trial.selfBefore,inside:trial.insideBefore},
        final:{inter:result.after-result.selfAfter,self:result.selfAfter,inside:result.insideAfter}}
    }finally{e.mode=mode;e.settings.passes=passes}
  }
  // Untimed full-resolution comparison. Preserve skin, morph and other
  // fitting deltas identically across all three measurements.
  audit(){
    const e=this.exact,mode=e.mode;
    const read=phase=>{
      for(const n of this.nodes){
        const {pose,attr}=n;
        const set=(i,x,y,z)=>attr.setXYZ(i,x,y,z);
        const save=phase!==2?new Float32Array(n.count*3):null;
        if(save)for(const i of n.ids)displacement.fromBufferAttribute(attr,i).toArray(save,i*3);
        try{
          if(phase!==2)for(const i of pose.changed)set(i,...pose.saved.subarray(3*i,3*i+3));
          if(!phase&&this.applied)for(const i of n.repair){
            displacement.fromBufferAttribute(attr,i);
            displacement.x+=n.original[3*i]-n.fitted[3*i];
            displacement.y+=n.original[3*i+1]-n.fitted[3*i+1];
            displacement.z+=n.original[3*i+2]-n.fitted[3*i+2];
            set(i,displacement.x,displacement.y,displacement.z)
          }
          pose.read(n.ids);n.position.set(pose.p)
        }finally{
          if(save)for(const i of n.ids)set(i,save[3*i],save[3*i+1],save[3*i+2])
        }
      }
      return e.solve()
    };
    try{e.mode='detect';return {raw:read(0),bound:read(1),final:read(2)}}finally{e.mode=mode}
  }
  dispose(){this.restore();this.setBind(false);this.exact.dispose();this.reset()}
}
