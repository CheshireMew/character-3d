// Mesh contacts are evaluated AFTER animation, expressions, skinning and live
// fitting. Ordinary assets use PoseMesh. Custom GPU clothing can supply its
// final positions and consume the same solution with a post-deform offset.
import {Vector3,Matrix4} from 'three';
import {PoseMesh} from './fit-pose.mjs';
import {triangles} from './fit-surface.mjs';
import {LayerFit} from './layer-fit.mjs';
import {watchPairs,accumulateWatch} from './contact-audit.mjs';

import {ContactSolver,allocate} from './mesh-kernel.mjs';
import {MeshPreview} from './mesh-preview.mjs';
import {StretchGuard} from './mesh-strain.mjs';
import {JointFit} from './joint-fit.mjs';
import {Drape} from './drape.mjs';
const vec=new Vector3(),round=x=>Math.round(1e4*x)/1e4;
const layers=[
  /body|face|torso|hands?|arms?|skin|legs?|feet|wrists?|身体|皮肤|素体|肌肤/,
  /underlayer|underwear|shorts|hosiery|socks?|stocking|tights|undergarment|内衣|袜|安全裤/,
  /bodice|shirt|blouse|sleeves?|chiffon|pants|trousers|内衫|袖|裤/,
  /lining|petticoat|underskirt|innerdress|裙衬|内裙|里衬/,
  /ruffles?|frill|褶边|荷叶/,
  /shoes?|boots?|鞋|靴/,
  /garment|pleats?|skirt|dress|robe|cloth|服装|裙|连衣/,
  /jacket|coat|cape|train|outer|cloak|外套|斗篷|披肩/,
  /ribbon|cuffs?|lace|collar|belt|gloves?|袖口|领饰|腰带|手套/
];
function classify(m){
  const layer=m.userData.form3dLayer??m.parent?.userData?.form3dLayer;
  if(layer!==undefined){
    if(!Number.isInteger(layer))throw Error('衣层编号应为整数 '+m.name);
    return layer
  }
  const key=(m.userData.nyxiePart??m.name).replace(/(skinnedmesh|mesh|object|primitive)|[.\d _-]/gi,'').toLowerCase();
  if(/hair|eyelash|brow|skeleton|hairpin|头发|眉/.test(key))return -1;
  // Clothing words take priority over body substrings (e.g. ArmSleeve).
  if(/glove|cuff|袖口/.test(key))return 8;
  if(/underskirt|petticoat|lining|裙衬/.test(key))return 3;
  if(/cape|jacket|outer|coat|披肩|外套/.test(key))return 7;
  if(/sleeve|shirt|pants|trousers|innerdress/.test(key))return 2;
  for(let i=1;i<layers.length;i++)if(layers[i].test(key))return i;
  return layers[0].test(key)?0:-1
}
function surfaceNames(m){
  return [m.name,m.userData.name,m.userData.nyxiePart,m.parent?.name,m.parent?.userData?.name].filter(Boolean)
}
export function contactPlan(root,spec){
  const all=[];
  root.traverse(m=>{if(m.isMesh&&m.geometry.attributes.position)all.push(m)});
  const ids=new Map(),nodes=[],pairs=[];
  const node=(mesh,options={})=>{
    if(!ids.has(mesh)){
      if(mesh.isBatchedMesh||mesh.isInstancedMesh)throw Error('网格接触需要独立网格 '+mesh.name);
      const name=mesh.userData.nyxiePart||mesh.name||'mesh#'+all.indexOf(mesh);
      const link={name,mesh,options,targets:[],rank:options.rank};
      nodes.push(link);ids.set(mesh,link)
    }
    return ids.get(mesh)
  };
  if(spec.layers){
    if(!Array.isArray(spec.layers)||!spec.layers.length)throw Error('至少需要一层接触网格');
    spec.layers.forEach((layer,rank)=>{
      for(const entry of Array.isArray(layer)?layer:[layer]){
        const r=typeof entry==='string'?{name:entry}:entry;
        const found=all.filter(m=>surfaceNames(m).includes(r.name)&&
          (r.primitive===undefined||m.parent.children.filter(x=>x.isMesh).indexOf(m)===r.primitive));
        if(!found.length)throw Error('接触网格不存在 '+r.name);
        for(const m of found){
          if(ids.has(m))throw Error('重复的接触网格 '+m.name);
          node(m,{...r,rank})
        }
      }
    })
  }else{
    for(const mesh of all){
      const rank=classify(mesh);
      if(Number.isInteger(rank)&&rank>=0)node(mesh,{rank})
    }
  }
  nodes.sort((a,b)=>a.rank-b.rank);
  if(spec.self!==undefined&&typeof spec.self!=='boolean')throw Error('self 应为布尔值');
  for(const item of nodes){
    if(item.options.self!==undefined&&typeof item.options.self!=='boolean')throw Error('self 应为布尔值');
    if(item.options.self??(spec.self&&(item.rank>0||spec.layers?.length===1))){
      const rule={item,base:item,side:0,self:true};
      pairs.push(rule);item.targets.push(rule)
    }
  }
  const byName=(name,primitive)=>nodes.filter(n=>surfaceNames(n.mesh).includes(name)&&
    (primitive===undefined||n.mesh.parent.children.filter(m=>m.isMesh).indexOf(n.mesh)===primitive));
  for(const [a,b] of spec.exclude??[]){
    if(!byName(a).length||!byName(b).length)throw Error('未识别的接触例外 '+a+' / '+b)
  }
  for(const item of nodes)for(const base of nodes){
    if(base.rank>=item.rank)continue;
    if(spec.exclude?.some(([a,b])=>byName(a).includes(item)&&byName(b).includes(base)))continue;
    const side=base.options.side??(base.rank===0?'outside':'nearest');
    if(!['outside','inside','nearest'].includes(side))throw Error('接触方向错误 '+side);
    const rule={item,base,side:side==='nearest'?0:side==='inside'?-1:1};
    pairs.push(rule);item.targets.push(rule)
  }
  // A flexible support can retreat locally as well. Its partner still gets
  // the final outward pass, measured against the updated inner surface.
  for(const n of nodes)n.relief=[];
  for(const r of pairs){
    const {base,item}=r;
    if(r.self||!base.rank||!base.targets.length||base.options.rigid||spec.relief===false)continue;
    const side=item.options.relief??'auto';
    if(!['outside','inside','nearest','auto',false].includes(side))throw Error('无效的反向贴合方向 '+item.name);
    if(side===false)continue;
    base.relief.push({item:base,base:item,forward:r,auto:side==='auto',
      side:side==='outside'?1:side==='inside'?-1:0,gapMM:Math.min(base.options.limitMM??spec.limitMM??6,Math.max(.45,spec.gapMM??.12))})
  }
  return {nodes,pairs,watch:watchPairs(spec.watch,pairs,byName)}
}
// Resolve collisions by comparing the actual attributes. Keep the first
// occurrence in triangle order as the weld representative, including +/-0.
function weld(n,pos){
  const count=pos.count,ids=new Uint32Array(Math.min(count,n.f.length));
  const active=n.active=new Uint8Array(count),groups=n.groups=new Uint32Array(count);
  const size=2**Math.ceil(Math.log2(2*ids.length)),slots=new Uint32Array(size);
  const coords=new Float64Array(3),bits=new Uint32Array(coords.buffer);
  let used=0;
  for(let j=0;j<n.f.length;j++){
    const i=n.f[j];
    if(i>=count)throw Error('接触网格索引越界 '+n.name);
    if(active[i])continue;
    active[i]=1;ids[used++]=i;
    const x=pos.getX(i),y=pos.getY(i),z=pos.getZ(i);
    coords[0]=x||0;coords[1]=y||0;coords[2]=z||0;
    const key=Math.imul(bits[0]^bits[1],73856093)^Math.imul(bits[2]^bits[3],19349663)^Math.imul(bits[4]^bits[5],83492791);
    let slot=(key^(key>>>16))&(size-1);
    while(slots[slot]){
      const other=slots[slot]-1;
      if(pos.getX(other)===x&&pos.getY(other)===y&&pos.getZ(other)===z)break;
      slot=(slot+1)&(size-1)
    }
    if(!slots[slot])slots[slot]=i+1;
    groups[i]=slots[slot]-1
  }
  n.ids=ids.subarray(0,used)
}
function topology(n,fast){
  const g=n.mesh.geometry,pos=g.attributes.position;
  n.index=g.index;n.attr=pos;n.count=pos.count;
  n.f=triangles(n.mesh);
  weld(n,pos)
  n.closed=false;
  if(n.options.closed!==false&&(n.rank===0||n.options.closed)){
    const edges=new Map();
    let volume=0;
    const x=new Vector3(),y=new Vector3(),z=new Vector3();
    for(let j=0;j<n.f.length;j+=3){
      for(let k=0;k<3;k++){
        const a=n.groups[n.f[j+k]],b=n.groups[n.f[j+(k+1)%3]];
        if(a===b)continue;
        const key=Math.min(a,b)*pos.count+Math.max(a,b);
        edges.set(key,(edges.get(key)??0)+1)
      }
      x.fromBufferAttribute(pos,n.f[j]);y.fromBufferAttribute(pos,n.f[j+1]);z.fromBufferAttribute(pos,n.f[j+2]);
      volume+=x.dot(y.cross(z))
    }
    n.closed=edges.size>0&&[...edges.values()].every(k=>k===2);
    if(n.options.closed&&!n.closed)throw Error('要求内部检测的网格未封闭 '+n.name);
    n.sign=volume<0?-1:1
  }
  if(!fast)n.pose=new PoseMesh(n.mesh,!!n.targets.length)
}
function validate(q){
  const {passes=8,gapMM=.12,limitMM=6}=q;
  if(!Number.isInteger(passes)||passes<1||passes>64||![gapMM,limitMM].every(k=>Number.isFinite(k)&&k>0)
    ||gapMM>limitMM)throw Error('无效的网格接触轮数、间隙或修正上限');
  return {passes,gapMM,limitMM}
}
export class MeshStats {
  frames=0;residualFrames=0;before=0;after=0;insideBefore=0;insideAfter=0;maxMM=0;checked=0;
  #index;
  constructor(byPair=false){
    if(byPair){this.byPair=[];this.#index=new Map()}
  }
  visit(m,code,frame){
    if(!m)return;
    if(m.mode==='preview'){
      this.previewFrames=(this.previewFrames??0)+1;
      this.maxLagSeconds=Math.max(this.maxLagSeconds??0,m.lagSeconds);
      return
    }
    if(m.solver==='realtime'){
      this.frames++;this.mode=m.mode;this.checked=m.checked;this.solver=m.solver;
      this.maxMM=Math.max(this.maxMM,m.maxMM);this.patches=m.patches;
      this.inter=(this.inter??0)+m.inter;this.self=(this.self??0)+m.self;
      this.residualFrames=null;this.before=this.after=this.insideBefore=this.insideAfter=null;
      return
    }
    this.frames++;this.mode=m.mode;this.checked=m.checked;
    if(m.refined)this.refined=(this.refined??0)+m.refined;
    if(m.drape){
      const d=this.drape??={frames:0,checked:m.drape.checked,after:0,residualFrames:0,removed:0,restarts:0};
      if(m.drapeRestarted)d.restarts++;
      d.frames++;d.removed+=m.drape.removed;d.after+=m.drape.after;
      if(m.drape.after)d.residualFrames++
    }
    if(m.bend){
      const b=this.bend??={frames:0,peakMM:0,clippedFrames:0,checked:m.bend.checked,after:0,residualFrames:0,restarts:0};
      if(m.restarted)b.restarts++;
      b.frames++;b.peakMM=Math.max(b.peakMM,m.bend.peakMM);
      b.after+=m.bend.after;
      if(m.bend.after)b.residualFrames++;
      if(m.bend.clipped)b.clippedFrames++
    }
    if(m.strain){
      const s=this.strain??={frames:0,raw:0,offsetMM:0,excessMM:0,localFrames:0,reducedFrames:0,rollbackFrames:0};
      if(m.strain.local)s.localFrames++;
      if(m.strain.affected&&m.strain.factor)s.frames++;
      s.raw+=m.strain.raw;
      if(m.strain.factor<1)s.reducedFrames++;
      if(!m.strain.factor)s.rollbackFrames++;
      s.offsetMM=Math.max(s.offsetMM,m.strain.offsetMM);
      s.excessMM=Math.max(s.excessMM,m.strain.excessMM)
    }
    this.maxMM=Math.max(this.maxMM,m.maxMM);
    if(m.writeErrorMM!=null)this.writeErrorMM=Math.max(this.writeErrorMM??0,m.writeErrorMM);
    if(m.continuous){
      this.continuousFrames=(this.continuousFrames??0)+1;
      this.maxChangeMM=Math.max(this.maxChangeMM??0,m.changeMM)
    }
    if(m.stitched){
      this.stitched=m.stitched;
      this.seamDriftMM=Math.max(this.seamDriftMM??0,m.seamDriftMM)
    }
    for(const key of ['before','after','insideBefore','insideAfter'])this[key]+=m[key];
    if(m.needsReview)this.residualFrames++;
    accumulateWatch(this,m,code,frame);
    if(this.#index)for(const {pairIndex,part,against,before,bound,after,regressed,worseThanRaw} of m.details){
      const key=JSON.stringify([pairIndex,part,against]);
      let pair=this.#index.get(key);
      if(!pair){
        pair={pairIndex,part,against,before:0,after:0,insideBefore:0,insideAfter:0,residualFrames:0};
        this.byPair.push(pair);this.#index.set(key,pair)
      }
      pair.before+=before.crossings;pair.after+=after.crossings;
      pair.insideBefore+=before.inside;pair.insideAfter+=after.inside;
      if(bound){
        pair.bound=(pair.bound??0)+bound.crossings;
        pair.insideBound=(pair.insideBound??0)+bound.inside
      }
      if(regressed||worseThanRaw){
        pair.regressionFrames=(pair.regressionFrames??0)+1;
        pair.firstRegression??={code,frame,before,bound,after}
      }
      if(after.crossings||after.inside){
        pair.residualFrames++;
        if(!pair.peak||pair.peak.crossings+pair.peak.inside<after.crossings+after.inside)
          pair.peak={code,frame,...after}
      }
    }
    if(!this.worst||this.worst.after+this.worst.insideAfter<m.after+m.insideAfter)
      this.worst={code,frame,...m}
  }
}

export class MeshContacts extends ContactSolver {
  static from(asset,spec=asset.scene.userData.form3dContacts,{capture,palette}={}){
    if(spec===false||spec?.enabled===false)return null;
    const q=spec??{},layout=contactPlan(asset.scene,q);
    if(!layout.pairs.length){
      if(q.layers)throw Error('没有可检测的衣层对');
      return null
    }
    if(!['exact','realtime'].includes(q.solver??'exact'))throw Error('未知衣层碰撞求解器');
    if(q.refinePasses!==undefined&&(q.solver!=='realtime'||!Number.isInteger(q.refinePasses)||q.refinePasses<0||q.refinePasses>64))
      throw Error('refinePasses 仅用于实时衣层之后的逐面精修，取 0 到 64 的整数');
    if(q.solver==='realtime'&&q.stitches?.length)throw Error('缝合边请使用 exact 和交互预览');
    if(q.stitches!=null&&(!Array.isArray(q.stitches)||q.stitches.some(a=>!Array.isArray(a)||a.length!==2)))
      throw Error('stitches 需要成对的外层和内层名称');
    const exact=new MeshContacts(asset.scene,layout,q,capture,palette);
    for(const group of layout.watch)if(group.maxInside!==undefined&&
      group.indices.some(i=>layout.pairs[i].side!==1||!layout.pairs[i].base.closed)){
      exact.dispose();
      throw Error('maxInside 需要启用封闭体外侧检查 '+group.id)
    }
    return q.solver==='realtime'?new LayerFit(exact,q):exact
  }
  constructor(root,{nodes,pairs,watch=[]},q,capture,palette){
    super();
    this.watch=watch;
    this.root=root;this.nodes=nodes;this.pairs=pairs;this.enabled=true;
    this.palette=palette;this.inverse=new Matrix4();this.settings=validate(q);
    this.strainMM=q.strainMM??0;
    if(!Number.isFinite(this.strainMM)||this.strainMM<0||this.strainMM&&q.solver==='realtime')
      throw Error('strainMM 需要非负毫米数和 exact 求解器');
    this.mode=q.mode??'correct';
    this.backend=q.backend??'auto';
    if(!['auto','cpu','gpu'].includes(this.backend))throw Error('未知网格接触后端');
    this.verify=!!q.verify;
    if(!['correct','detect','off'].includes(this.mode))throw Error('网格接触模式错误');
    this.copies=[];
    const uses=new Map();
    root.traverse(m=>{if(m.isMesh){const g=m.geometry;uses.set(g,(uses.get(g)??0)+1)}});
    for(const n of nodes){
      n.limit=n.options.limitMM??this.settings.limitMM;
      if(!Number.isFinite(n.limit)||n.limit<this.settings.gapMM)throw Error('无效的衣层位移上限 '+n.name);
      if(!capture&&n.targets.length&&uses.get(n.mesh.geometry)>1){
        const m=n.mesh;this.copies.push([m,m.geometry]);m.geometry=m.geometry.clone()
      }
      topology(n,!!capture)
    }
    const used=new Set();
    for(const names of q.stitches??[]){
      const [a,b]=names.map(name=>nodes.filter(n=>surfaceNames(n.mesh).includes(name)));
      if(names.length!==2||a.length!==1||b.length!==1||a[0]===b[0]||
        !pairs.some(r=>r.item===a[0]&&r.base===b[0])||!b[0].targets.length)
        throw Error('接缝需要唯一且分层的两块活动衣料，外层在前');
      const outer=a[0],inner=b[0],lookup=new Map(),links=[];
      for(const n of [inner,outer]){
        if(used.has(n))throw Error('衣料重复指定接缝 '+n.name);
        used.add(n);
        for(const i of n.ids)if(n.groups[i]===i){
          const p=n.attr,k=p.getX(i)+','+p.getY(i)+','+p.getZ(i);
          if(n===inner)lookup.set(k,i);
          else if(lookup.has(k))links.push(i,lookup.get(k))
        }
      }
      if(!links.length)throw Error('接缝没有共同的绑定顶点 '+names);
      outer.join={peer:nodes.indexOf(inner),links:Uint32Array.from(links)}
    }
    Object.assign(this,allocate(nodes));
    if(q.bend)this.configureBend(q.bend);
    if(q.drape)this.configureDrape(q.drape);
    if(capture)this.capture=capture(nodes,this.positions);
    this.report=null
  }
  restore(){
    if(!this.capture)for(const n of this.nodes)n.pose.restore()
  }
  // Measure after writing the correction back through the actual skin or
  // the GPU vertex program. A disabled attribute must not pass as a fix.
  verifyOutput(){
    this.expected??=new Float32Array(this.positions.length);
    if(this.packed){
      this.capture.full(this.firstRead);
      for(let i=3*this.firstRead;i<this.positions.length;i++)this.positions[i]+=this.delta[i];
      this.packed=false
    }
    this.expected.set(this.positions);
    if(this.capture)this.capture.read(true,this.firstRead);
    else for(const n of this.nodes){
      if(n.at<this.firstRead)continue;
      n.pose.read(n.ids);n.position.set(n.pose.p)
    }
    let peak=0;
    for(let i=3*this.firstRead;i<this.expected.length;i++)peak=Math.max(peak,Math.abs(this.positions[i]-this.expected[i]));
    if(!(peak<=.00001))throw Error('网格修正写入偏差超过 0.01 毫米 '+peak*1000);
    return round(peak*1000)
  }
  configureDrape(options){
    if(this.drape||this.mode!=='correct'||!this.strainMM)throw Error('衣层贴合需要 correct 和 strainMM，只能配置一次');
    this.drape=new Drape(this,options,name=>{
      const matches=this.nodes.filter(n=>surfaceNames(n.mesh).includes(name));
      if(matches.length!==1)throw Error('衣层不存在或不唯一 '+name);
      return matches[0]
    })
  }
  configureBend(options){
    if(this.bend||this.mode!=='correct'||!this.strainMM)throw Error('关节贴合需要 correct 和 strainMM，只能配置一次');
    this.bend=new JointFit(this,options,name=>{
      const matches=this.nodes.filter(n=>surfaceNames(n.mesh).includes(name));
      if(matches.length!==1)throw Error('关节部件不存在或不唯一 '+name);
      return matches[0]
    })
  }
  solve(frame){
    if(!this.strainMM||this.mode!=='correct')return super.solve(frame);
    const previous=this.previous;
    const raw=this.positions.slice();
    const bend=this.bend?.apply(this.positions);
    if(!this.stretchGuard||!previous||previous.clip!==frame?.clip||frame?.reset||
       !(frame?.time>previous.time&&frame.time-previous.time<=.1)){
      this.stretchGuard=new StretchGuard(this)
    }
    const posed=bend?this.positions.slice():raw;
    const strain=this.stretchGuard.project(this,this.strainMM/1000);
    let report;
    strain.factor=1;
    if(strain.affected||bend){
      const adjusted=this.positions.slice();
      this.positions.set(raw);this.begin();
      const original=this.pairs.map(r=>this.measure(r));
      strain.raw=original.reduce((sum,r)=>sum+r.crossings,0);
      this.positions.set(adjusted);this.begin();
      // A twist can restore room next to the support but crowd an outer
      // trim. Rebuild each alternative from the same unmodified pose.
      const refit=bend?([twistGain,arcGain])=>{
        this.positions.set(raw);
        const fit=this.bend.apply(this.positions,twistGain,arcGain);
        const projection=this.stretchGuard.project(this,this.strainMM/1000);
        return ()=>{
          Object.assign(bend,fit,{twistGain,arcGain});
          Object.assign(strain,projection)
        }
      }:null;
      report=this.resolve(frame,original,null,refit);
      // Retry around offending contact patches first. This keeps a local
      // collision from undoing an independent correction on a distant panel.
      let locked;
      for(let step=0;!report&&step<2;step++){
        locked=this.stretchGuard.protectContacts(this,original,locked);
        this.positions.set(posed);
        const local=this.stretchGuard.project(this,this.strainMM/1000,locked);
        this.begin();
        report=this.resolve(frame,original);
        if(report){strain.local=true;strain.offsetMM=local.offsetMM}
      }
      for(const factor of [.92,.7,.35,0]){
        if(report)break;
        strain.factor=factor;
        if(!factor)this.positions.set(raw);
        else for(let i=0;i<raw.length;i++)this.positions[i]=raw[i]+factor*(adjusted[i]-raw[i]);
        this.begin();
        report=this.resolve(frame,factor?original:null);
      }
      strain.offsetMM*=strain.factor;
      for(let i=0;i<raw.length;i++)this.delta[i]=this.positions[i]-raw[i];
    }else{
      report=super.solve(frame);
      strain.raw=report.before
    }
    if(bend){
      bend.checked=this.bend.coverage.length;
      bend.after=this.bend.coverage.reduce((s,r)=>s+r.after.crossings+r.after.inside,0);
      bend.peakMM*=strain.factor
    }
    return {...report,strain,...bend&&{bend}}
  }
  async solveAsync(frame,backend='auto'){
    if(!this.strainMM)return super.solveAsync(frame,backend);
    if(backend==='gpu')throw Error('连续拉伸修复使用 CPU 逐帧精算');
    this.lastBackend='cpu';
    return this.solve(frame)
  }
  preparePreview(){
    if(this.strainMM)return false;
    if(!this.enabled||this.mode!=='correct'||this.verify||this.take||this.N<2500||
       typeof Worker==='undefined'||this.noWorker)return false;
    if(!this.live){
      try{this.live=new MeshPreview(this)}
      catch(e){this.noWorker=true;console.warn('接触预览使用逐帧计算',e);return false}
    }
    return !this.live.failed
  }
  update(frame){
    this.restore();this.report=null;
    if(!this.enabled||this.mode==='off'){this.reset();this.capture?.clear();return null}
    const commit=report=>{
      this.report=report;
      if(this.capture){
        const sparse=report.mode==='preview'&&this.f.previewBlocks;
        if(sparse)this.blocks??=new Uint8Array(this.positions.buffer,this.f.previewBlocks(),Math.ceil(this.N/512));
        this.capture.commit(false,sparse?this.blocks:null)
      }
      else for(const n of this.nodes){
        if(!n.targets.length)continue;
        const d=n.delta;
        for(const i of n.ids)if(d[i*3]||d[i*3+1]||d[i*3+2])n.pose.move(i,vec.fromArray(d,i*3));
        n.pose.commit()
      }
      if(this.verify&&this.mode==='correct')report.writeErrorMM=this.verifyOutput();
      return report
    };
    const fail=e=>{this.reset();this.restore();this.capture?.clear();throw e};
    try{
      for(const n of this.nodes){
        const g=n.mesh.geometry;
        if(g.index!==n.index||g.attributes.position!==n.attr||n.attr.count!==n.count)
          throw Error('接触网格拓扑已改变 '+n.name)
      }
      const preview=frame?.realtime&&Number.isFinite(frame.time)&&this.preparePreview();
      this.firstRead=preview&&this.live&&!this.live.failed?this.live.firstNeeded(frame):0;
      const cached=this.take?.fast;
      this.packed=false;
      if(this.capture){
        if(cached)this.capture.transform();
        else{
          const gather=this.firstRead&&this.capture.full&&this.live.indexed===this.live.sample;
          const packed=this.capture.read(false,this.firstRead,gather?this:null);
          this.packed=!!gather&&packed===true
        }
      }
      else{
        this.root.updateWorldMatrix(true,false);this.root.updateMatrixWorld(true);
        this.inverse.copy(this.root.matrixWorld).invert();
        for(const n of this.nodes){
          if(n.at<this.firstRead)continue;
          n.pose.prepare(this.inverse,this.palette);
          if(cached)continue;
          n.pose.read(n.ids);
          n.position.set(n.pose.p)
        }
      }
      if(cached)return commit(this.take.replayMesh(this,frame));
      const saved=!!preview&&!!this.live&&!this.live.failed&&this.firstRead===this.live.first;
      if(!this.packed&&!this.f.finitePositions(this.firstRead,this.N,saved))throw Error('接触顶点坐标无效');
      if(preview&&this.live&&!this.live.failed){
        this.report=this.live.step(frame,saved)
      }else{
        if(this.live?.last)this.reset();
        const save=Number.isFinite(frame?.time)&&!this.verify&&this.mode==='correct';
        if(save)this.source.set(this.positions);
        if(this.take){
          return this.take.solve(this,frame).then(report=>{
            if(save){this.solution.set(this.delta);this.previous.shift=frame.shift}
            return commit(report)
          }).catch(fail)
        }
        this.report=this.solve(frame);
        if(save){
          this.solution.set(this.delta);
          this.previous.shift=frame.shift
        }
      }
      return commit(this.report)
    }catch(e){return fail(e)}
  }
  dispose(){
    this.gpu?.free();this.gpu=null;
    this.live?.dispose();this.live=null;
    this.restore();this.capture?.dispose();
    for(const [m,g] of this.copies){m.geometry.dispose();m.geometry=g}
    this.copies.length=0
  }
}
