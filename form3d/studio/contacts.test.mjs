// node --test form3d/studio/contacts.test.mjs
import assert from 'node:assert/strict';
import test from 'node:test';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {pathToFileURL} from 'node:url';

const config=JSON.parse(readFileSync(new URL('../../local.json',import.meta.url),'utf8').replace(/^\uFEFF/,''));
const three=new URL('three.module.js',pathToFileURL(config.three)).href;
registerHooks({resolve:(s,c,next)=>s==='three'?{url:three,shortCircuit:true}:next(s,c)});
const T=await import('three');
const {Playback}=await import('./motion/playback.mjs');
const {MeshContacts}=await import('./motion/mesh-contacts.mjs');
const {checkNative}=await import('./motion/native-check.mjs');
const {contactReview}=await import('./motion/contact-audit.mjs');
const near=(x,y)=>assert.ok(Math.abs(x-y)<2e-6,x+' vs '+y);
function walker(authored=0,custom=false){
  const scene=new T.Scene(),root=new T.Bone(),L=new T.Bone(),R=new T.Bone();
  root.name='Base';L.name=custom?'soleA':'LeftFoot';R.name=custom?'soleB':'RightFoot';
  scene.add(root);root.add(L,R);
  const v=(n,values)=>new T.VectorKeyframeTrack(n.name+'.position',[0,.25,.5,.75,1],values);
  const walk=new T.AnimationClip(custom?'Step_A':'WalkForward',1,[
    v(L,[-.1,0,.1, -.1,0,0, -.1,0,-.1, -.1,.1,0, -.1,0,.1]),
    v(R,[.1,0,-.1, .1,.1,0, .1,0,.1, .1,0,0, .1,0,-.1]),
    new T.VectorKeyframeTrack('Base.position',[0,1],[0,0,0,0,0,authored])
  ]);
  if(custom)scene.userData.form3dGround={clips:['Step_A'],root:'Base',feet:{L:'soleA',R:'soleB'},fps:24};
  return {scene,L,R,root,walk,animations:[walk,new T.AnimationClip('idle',1,[])]}
}
test('loop, partial and existing travel, rotated host, seeking and switching',()=>{
  for(const authored of [0,.15,.4]){
    const a=walker(authored,authored===.15),host=new T.Group();
    host.scale.setScalar(2);host.rotation.y=Math.PI/2;host.add(a.scene);
    const player=new Playback(a);player.select(a.walk.name);
    for(const t of [0,.25,.5,1,2.25,.25]){
      player.frame(t);
      near(a.root.position.z,.4*t);
      near(a.L.getWorldPosition(new T.Vector3()).x,.2+Math.floor(t)*.8)
    }
    near(player.travel.current.cycleXZmm[1]/1000,.4);
    player.select('idle');player.frame(.5);near(a.root.position.z,0);
    player.dispose()
  }
});
test('new retargeted clip and native action check without rendering',async()=>{
  const a=walker(),player=new Playback({...a,animations:[]});
  const stage={clips:a.animations,player,options:{},select(i){
    this.index=i;this.duration=this.clips[i].duration;player.select(this.clips[i])
  }};
  const result=await checkNative(stage,{continuous:true},async()=>{});
  assert.equal(result.motion.frames,48);assert.equal(result.motion.coverage,'unconfigured');
  assert.equal(result.checked[0].travel.applied,true);assert.equal(result.checked[1].travel,undefined);
  player.travel.enabled=false;player.select(a.walk);player.frame(.25);near(a.root.position.z,0);
  player.dispose()
});
function mesh(name,coords){
  const m=new T.Mesh(new T.BufferGeometry().setAttribute('position',new T.Float32BufferAttribute(coords,3)));
  m.name=name;return m
}
const body=[-1,-1,0,1,-1,0,0,1,0],under=[-.2,-.2,-.002,.2,-.2,.002,0,.2,-.002];
test('contact groups measure registered pairs, including self, zero hits and split primitives',async()=>{
  const scene=new T.Scene(),trim=new T.Group();
  trim.name='花边';
  trim.add(mesh('part',under),mesh('part',under.map((v,i)=>i%3===2?v+.1:v)));
  scene.add(mesh('底',body),trim);
  const a={scene,animations:[]},q={layers:['底',{name:'花边',self:true}],mode:'detect'};
  const focus={id:'接缝',parts:['花边'],against:['底'],maxCrossings:0};
  assert.throws(()=>MeshContacts.from(a,{...q,watch:[focus]}),/不唯一/);
  assert.throws(()=>MeshContacts.from(a,{...q,watch:[{...focus,parts:['底']}]}),/未启用/);
  assert.throws(()=>MeshContacts.from(a,{...q,watch:[{...focus,parts:['其他']}]}),/不存在/);
  const indices=[0,1].map(primitive=>({name:'花边',primitive}));
  const watch=[{...focus,parts:indices},{id:'自交',parts:[indices[0]],against:[indices[0]]}];
  const player=new Playback(a,undefined,{contacts:{...q,watch}});
  player.frame(0);
  const {summary:r}=contactReview(player.contacts);
  assert.deepEqual(r.watch.map(w=>[w.pairs,w.final.crossings,w.failed]),[[2,1,true],[1,0,false]]);
  assert.ok(!('bound' in r));
  const {motion}=await checkNative({player,clips:[],duration:.1,options:{},select(){player.select(null)}},
    {continuous:true},async()=>{});
  assert.equal(motion.mesh.byPair.length,4);
  assert.equal(motion.mesh.watch[0].failedFrames,3);
  assert.equal(motion.mesh.watch[0].firstFailure.frame,1);
  player.dispose()
});
test('a gain on one panel cannot hide a new crossing on its neighbour',()=>{
  const scene=new T.Scene();
  scene.add(mesh('A',body),mesh('B',under),mesh('C',under));
  const q={layers:['A',['B','C']],solver:'realtime',watch:[{id:'both',parts:['B','C'],against:['A'],noRegression:true}]};
  const solver=MeshContacts.from({scene},q);
  solver.update();
  const sample=solver.audit();
  const high={crossings:3,inside:0},low={crossings:1,inside:0};
  sample.bound.details=[{pairIndex:0,after:high}];
  sample.final.details=[{pairIndex:1,after:low}];
  const w=contactReview(solver,sample).summary.watch[0];
  assert.deepEqual([w.bound.crossings,w.final.crossings,w.regressions,w.failed],[3,1,1,true]);
  solver.dispose()
});
test('optional full-mesh pass fixes a new crossing missed by patches and restores across seeks',()=>{
  const scene=new T.Scene(),sheet=mesh('Base',body),outer=mesh('Skirt',under);
  scene.add(sheet,outer);outer.position.z=.03;
  const q={layers:['Base','Skirt'],solver:'realtime',spacingMM:10,radiusMM:1,refinePasses:6,
    watch:[{id:'body',parts:['Skirt'],against:['Base'],maxCrossings:0}]};
  assert.throws(()=>MeshContacts.from({scene},{...q,watch:[{...q.watch[0],maxInside:0}]}),/封闭体/);
  const solver=MeshContacts.from({scene},q);
  const original=outer.geometry.attributes.position.array.slice();
  outer.position.z=0;solver.update({time:.5});
  const {summary:r}=contactReview(solver);
  assert.deepEqual([r.bound.inter,r.refinement.live.inter,r.final.inter,r.failed],[1,1,0,false]);
  assert.deepEqual(r.final,r.refinement.final);
  outer.position.z=.03;solver.update({time:0});
  assert.deepEqual(outer.geometry.attributes.position.array,original);
  solver.dispose()
});
test('upper hem following fades before the free tip, preserves pins, and resets with the leg',()=>{
  const scene=new T.Scene(),pelvis=new T.Bone(),hip=new T.Bone(),knee=new T.Bone();
  pelvis.name='P';hip.name='H';knee.name='K';knee.position.y=-.4;
  pelvis.add(hip);hip.add(knee);
  const panel=mesh('Trailing',[0,-.05,.09,.02,-.05,.09,0,-.6,.09]);
  const base=mesh('Fixed',body);base.position.z=-1;scene.add(pelvis,panel,base);
  const q={solver:'realtime',layers:['Fixed',{name:'Trailing',pinned:[1],hem:{dropMM:300,fadeMM:120}}],
    hem:{pelvis:'P',legs:[['H','K']],waistMM:80,frontMM:50,widthMM:150}};
  const arr=panel.geometry.attributes.position.array,initial=arr.slice();
  const solver=MeshContacts.from({scene},q);
  hip.rotation.x=-1.3;solver.update({time:.2});
  assert.ok(arr[2]>initial[2]);
  assert.deepEqual(arr.slice(3),initial.slice(3));
  hip.rotation.x=0;solver.update({time:0});
  assert.deepEqual(arr,initial);
  solver.dispose()
});
test('four-face packets and scalar tail see moving supports and coplanar contacts after a seek',()=>{
  const scene=new T.Scene();
  const surface=mesh('Support',[0,1,2,3,4].flatMap(i=>body.map((v,j)=>j%3?v:v+i*4)));
  const panel=mesh('Panel',under);
  scene.add(surface,panel);
  const s=MeshContacts.from({scene},{mode:'detect',layers:['Support','Panel']});
  for(const lane of [0,4,2,1,3]){
    surface.position.set(-4*lane,0,0);
    assert.equal(s.update().before,1);
    surface.position.z=.05;
    assert.equal(s.update().before,0);
  }
  surface.position.z=0;
  const points=panel.geometry.attributes.position;
  for(let i=0;i<3;i++)points.setZ(i,0);
  s.reset();
  assert.equal(s.update().before,1);
  s.dispose()
});
test('one crossing per fold, pinned half, welded neighbours and rollback',()=>{
  const scene=new T.Scene(),m=mesh('Fold',[...body,...under]);
  scene.add(m);
  const solver=MeshContacts.from({scene},{layers:[{name:'Fold',pinned:[0,1,2]}],self:true,verify:true});
  const r=solver.update();
  assert.deepEqual([r.selfChecked,r.selfBefore,r.selfAfter],[1,1,0]);
  near(m.geometry.attributes.position.getZ(1),0);solver.dispose();
  near(m.geometry.attributes.position.getZ(3),-.002);
  const seam=new T.Scene();
  seam.add(mesh('Seam',[...body,-1,-1,0,-.2,-.4,.02,.2,.4,-.02]));
  const weld=MeshContacts.from({scene:seam},{layers:['Seam'],self:true});
  assert.equal(weld.update().selfBefore,0);
  weld.dispose()
});
test('real-time layer contacts, morph-driven fold, reset, exact audit and disable',()=>{
  const scene=new T.Scene(),sheet=[0,0,0,.06,0,0,0,.06,0];
  const inner=mesh('Inner',sheet),cloth=mesh('Outer',[...sheet,...sheet.map((x,i)=>i%3===2?.06:x)]);
  cloth.position.z=.05;scene.add(inner,cloth);
  const g=cloth.geometry;
  g.morphTargetsRelative=true;
  g.morphAttributes.position=[new T.Float32BufferAttribute([...sheet.map(()=>0),...sheet.map((v,i)=>i%3===2?-.061:0)],3)];
  cloth.updateMorphTargets();
  const p=new Playback({scene,animations:[]},undefined,{contacts:{solver:'realtime',
    layers:['Inner',{name:'Outer',self:true,pinned:[0]}],spacingMM:12,radiusMM:9}});
  const c=p.contacts;
  p.frame(0);assert.equal(c.report.moved,0);
  cloth.position.z=.003;cloth.morphTargetInfluences[0]=1;
  p.frame(.016);assert.ok(c.report.inter&&c.report.self&&c.report.continuous);
  near(g.attributes.position.getZ(0),0);assert.ok(c.report.maxMM>0);
  const positions=g.attributes.position.array.slice();
  assert.ok(Number.isFinite(c.audit().final.after));assert.deepEqual(g.attributes.position.array,positions);
  p.frame(.005);assert.equal(c.report.continuous,false);
  const current=g.attributes.position.array.slice();
  p.frame(.005);assert.deepEqual(g.attributes.position.array,current);
  c.enabled=false;p.frame(.02);near(g.attributes.position.getZ(3),.06);
  p.dispose()
});
test('real-time rest repair is reversible when disabled and disposed',()=>{
  const scene=new T.Scene(),m=mesh('Fold',[...body,...under]);scene.add(m);
  const solver=MeshContacts.from({scene},{layers:['Fold'],self:true,solver:'realtime'});
  solver.update();const r=solver.audit();
  assert.deepEqual([r.raw.selfBefore,r.final.selfAfter],[1,0]);
  solver.enabled=false;solver.update();near(m.geometry.attributes.position.getZ(3),-.002);
  solver.enabled=true;solver.update();solver.dispose();near(m.geometry.attributes.position.getZ(3),-.002)
});
test('independent support queries may reuse one frame, never across a seek or a clip change',()=>{
  const scene=new T.Scene();
  scene.add(mesh('Support',body),mesh('Panel',under));
  const follow=[{id:'outside',part:'Panel',against:'Support',limit_mm:5,gap_mm:.2}];
  const p=new Playback({scene,animations:[]},{version:1,follow},{contacts:false});
  p.fit.stagger({groups:[['outside'],[]],holdMS:20});
  const a=p.frame(0),b=p.frame(.016),c=p.frame(.032);
  assert.equal(a[0].heldMS,undefined);near(b[0].heldMS,16);assert.equal(c[0].heldMS,undefined);
  assert.equal(p.frame(.001)[0].heldMS,undefined);
  p.select(null);assert.equal(p.frame(.002)[0].heldMS,undefined);
  p.fit.stagger({groups:[['outside'],[],[]],holdMS:40});
  p.readHeld=false;
  p.frame(0);
  const pos=scene.getObjectByName('Panel').geometry.attributes.position,first=pos.array.slice();
  near(p.frame(.016)[0].heldMS,16);assert.deepEqual(pos.array,first);
  near(p.frame(.032)[0].heldMS,32);assert.deepEqual(pos.array,first);
  assert.equal(p.frame(.048)[0].heldMS,undefined);
  p.frame(.07);assert.equal(p.frame(.093)[0].heldMS,undefined);p.dispose()
});
test('layer order, real deformed output, no accumulated offsets and rollback',()=>{
  const scene=new T.Scene(),base=mesh('Body',body),inner=mesh('Shirt',under);
  const coat=mesh('Coat',[-.12,-.15,.001,.15,-.15,.001,0,.16,.001]);
  scene.add(coat,inner,base);
  const solver=MeshContacts.from({scene},{verify:true});
  assert.equal(solver.pairs.length,3);
  const check=solver.update();assert.equal(check.before,2);assert.equal(check.after,0);
  assert.ok(inner.geometry.attributes.position.getZ(0)>0);
  assert.equal(base.geometry.attributes.position.getZ(0),0);
  assert.equal(solver.update().maxMM,check.maxMM);
  solver.mode='detect';assert.equal(solver.update().after,2);near(inner.geometry.attributes.position.getZ(0),-.002);
  solver.dispose();
  const locked=MeshContacts.from({scene},{layers:['Body',{name:'Shirt',pinned:[0,2]}]});
  assert.equal(locked.update().after,1);assert.equal(locked.report.needsReview,true);locked.dispose()
});
test('edge through a triangle with all corners outside, and seam-only contact',()=>{
  const scene=new T.Scene();
  scene.add(mesh('A',[-.01,-.01,0,.01,-.01,0,0,.01,0]),
    mesh('B',[-.2,0,-.002,.2,0,-.002,0,0,.002]),
    mesh('C',[-.01,-.01,0,.01,-.01,0,0,-.02,0]),
    mesh('D',[-.003,-.003,0,.003,-.003,0,0,.003,0]));
  const solver=MeshContacts.from({scene},{layers:['A',['B','C','D']]});
  const r=solver.update();
  assert.deepEqual(r.details.map(k=>k.part),['B','D']);assert.equal(r.after,0);solver.dispose()
});
test('fully enclosed cloth with no triangle crossings',()=>{
  const scene=new T.Scene(),box=new T.Mesh(new T.BoxGeometry(.5,.5,.5));
  box.name='Body';scene.add(box,mesh('Dress',[-.03,-.03,.249,.03,-.03,.249,0,.03,.249]));
  const solver=MeshContacts.from({scene});
  const r=solver.update();
  assert.equal(r.before,0);assert.equal(r.insideBefore,3);assert.equal(r.insideAfter,0);solver.dispose()
});
test('morph, skin and inverse correction operate in the same posed coordinates',()=>{
  const scene=new T.Scene(),joint=new T.Bone(),g=mesh('x',under).geometry;
  g.setAttribute('skinIndex',new T.Uint16BufferAttribute(new Array(12).fill(0),4));
  g.setAttribute('skinWeight',new T.Float32BufferAttribute([1,0,0,0,1,0,0,0,1,0,0,0],4));
  g.morphTargetsRelative=true;
  g.morphAttributes.position=[new T.Float32BufferAttribute([0,0,-.003,0,0,0,0,0,-.003],3)];
  const m=new T.SkinnedMesh(g,new T.MeshBasicMaterial());m.name='Blouse';
  scene.add(mesh('Skin',body),m,joint);m.bind(new T.Skeleton([joint]));
  joint.position.z=.003;
  const player=new Playback({scene,animations:[]},undefined,{contacts:{verify:true}});
  player.frame(0);assert.equal(player.contacts.report.before,0);
  m.morphTargetInfluences[0]=1;player.frame(.1);
  assert.equal(player.contacts.report.before,1);assert.equal(player.contacts.report.after,0);
  assert(m.getVertexPosition(0,new T.Vector3()).z>0);player.dispose();
  near(g.attributes.position.getZ(0),-.002)
});

test('two garments can resolve a penetration deeper than one layer budget',()=>{
  const scene=new T.Scene();
  const base=mesh('body',[-1,-1,-.1,1,-1,-.1,0,1,-.1]);
  const inner=mesh('layer',[-.2,-.2,0,.2,-.2,0,0,.2,0]);
  const top=mesh('trim',[-.2,-.2,-.009,.2,-.2,.009,0,.2,-.009]);
  scene.add(base,inner,top);
  const solver=MeshContacts.from({scene},{layers:['body',{name:'layer',side:'outside'},
    {name:'trim',relief:'inside'}],limitMM:6,verify:true});
  const r=solver.update({time:0,clip:'step'});
  assert.equal(r.before,1);assert.equal(r.after,0);assert(r.maxMM<=6.001);
  assert(inner.geometry.attributes.position.getZ(0)<-.003);
  assert(top.geometry.attributes.position.getZ(0)>inner.geometry.attributes.position.getZ(0));
  near(base.geometry.attributes.position.getZ(0),-.1);
  solver.dispose();near(inner.geometry.attributes.position.getZ(0),0);near(top.geometry.attributes.position.getZ(0),-.009)
});
test('a shared hinge rotates the movable panel and respects a pinned corner',()=>{
  const scene=new T.Scene();
  scene.add(mesh('support',[-.07,0,0,-.04,.01,0,-.04,0,.01,.04,0,0,.05,.01,0,.07,0,.01]),
    mesh('panel',[.02,.002,0,.03,.002,0,.03,.003,.002]));
  const solver=MeshContacts.from({scene},{layers:['support',{name:'panel',pinned:[2]}],strainMM:12,
    bend:{support:'support',parts:['panel'],chains:[{points_mm:[[-100,0,0],[0,0,0],[100,0,0]]}],
      radius_mm:40,half_mm:60,fade_mm:10,anchor_mm:30,limit_mm:70}});
  const support=solver.nodes[0].position,panel=solver.nodes[1].position;
  for(let i=9;i<support.length;i+=3){
    const x=support[i];support[i]=-support[i+1];support[i+1]=x
  }
  const r=solver.bend.apply(solver.positions);
  assert.equal(r.clipped,0);
  near(panel[0],-.002);near(panel[1],.02);
  near(panel[6],.03);near(panel[7],.003);
  solver.dispose()
});
test('axial twist compensation is bounded and can be reduced without changing the support',()=>{
  const scene=new T.Scene();
  scene.add(mesh('support',[-.07,0,0,-.04,.01,0,-.04,0,.01,.04,0,0,.05,.01,0,.07,0,.01]),
    mesh('band',[.02,.002,0,.02,.018,0,.03,.003,.002]));
  const solver=MeshContacts.from({scene},{layers:['support','band'],strainMM:12,
    bend:{support:'support',parts:['band'],chains:[{points_mm:[[-100,0,0],[0,0,0],[100,0,0]]}],
      radius_mm:40,half_mm:60,fade_mm:10,anchor_mm:30,limit_mm:70}});
  const support=solver.nodes[0].position,panel=solver.nodes[1].position;
  for(let i=9;i<support.length;i+=3){
    const y=support[i+1];support[i+1]=-support[i+2];support[i+2]=y
  }
  const pose=solver.positions.slice(),reference=support.slice();
  for(const gain of [1,.5,0]){
    solver.positions.set(pose);
    solver.bend.apply(solver.positions,gain);
    near(Math.hypot(panel[1],panel[2]),.002*(1+gain*(Math.SQRT2-1)));
    near(Math.hypot(panel[4],panel[5]),.018+.006*gain);
    assert.deepEqual(support,reference)
  }
  solver.dispose()
});
test('continuous strain correction respects pins, the displacement cap and clip cuts',()=>{
  const scene=new T.Scene();
  scene.add(mesh('base',body),mesh('panel',[0,0,.1,.01,0,.1,0,.01,.1]));
  const solver=MeshContacts.from({scene},{layers:['base',{name:'panel',pinned:[0,2]}],strainMM:12});
  const panel=solver.nodes[1].position;
  solver.solve({time:0,clip:'a'});
  panel[3]=.08;
  const result=solver.solve({time:1/24,clip:'a'});
  assert.ok(result.strain.affected>0);
  near(result.strain.offsetMM,12);
  near(panel[0],0);near(panel[7],.01);
  assert.ok(panel[3]<.08);
  near(Math.hypot(panel[3]-.08,panel[4],panel[5]-.1),.012);
  panel[3]=.08;
  const cut=solver.solve({time:0,clip:'b'});
  assert.equal(cut.strain.affected,0);
  near(panel[3],.08);solver.dispose()
});
test('a failed contact trial protects its own patch and lets another one relax',()=>{
  const scene=new T.Scene();
  scene.add(mesh('base',body),mesh('panel',[...under, 1,0,.2, 1.01,0,.2, 1,.01,.2]));
  const solver=MeshContacts.from({scene},{layers:['base','panel'],strainMM:20});
  const panel=solver.nodes[1];
  solver.solve({time:0,clip:'trial'});
  panel.position.set([...under, 1,0,.2, 1.09,0,.2, 1,.01,.2]);
  solver.begin();
  const rule=solver.pairs[0];
  rule.after=solver.measure(rule);
  assert.ok(rule.after.crossings);
  const guard=solver.stretchGuard;
  const locked=guard.protectContacts(solver,[{crossings:0,inside:0}]);
  assert.deepEqual([...locked.slice(panel.at,panel.at+6)],[1,1,1,0,0,0]);
  guard.project(solver,.02,locked);
  assert.ok(panel.position[12]<1.09);
  near(panel.position[2],under[2]);
  solver.dispose()
});
test('a pinned shell can release a movable support without exceeding the local step',()=>{
  for(const limit_mm of [1,4]){
    const scene=new T.Scene();
    scene.add(mesh('fixed',body.map((x,i)=>i%3===2?-.1:x)),
      mesh('support',body.map(x=>x*.01)),mesh('outer',under.map((x,i)=>i%3===2?x:x*.01)));
    const solver=MeshContacts.from({scene},{layers:['fixed',{name:'support',side:'outside'},
      {name:'outer',pinned:[0,1,2],relief:false}],strainMM:10,verify:true,
      drape:{pairs:[{part:'outer',against:'support',move:'against',radius_mm:40,limit_mm}]}});
    const raw=solver.nodes[2].position.slice();
    const report=solver.update({time:0,clip:'pose'});
    assert.equal(report.before,1);
    assert.equal(report.drape.checked,1);
    assert.equal(report.drape.after,limit_mm===1?1:0);
    assert.equal(report.drape.removed,limit_mm===1?0:1);
    assert.ok(report.maxMM<=limit_mm+.001);
    assert.deepEqual(solver.nodes[2].position,raw);
    assert.ok(report.writeErrorMM<.001);
    solver.dispose()
  }
});
test('drape samples include sub-threshold edge growth and reset the reference on a cut',()=>{
  const scene=new T.Scene();
  scene.add(mesh('fixed',body),mesh('panel',[0,0,.1,.01,0,.1,0,.01,.1]));
  const solver=MeshContacts.from({scene},{layers:['fixed','panel'],strainMM:10,
    drape:{sample_frames:[2,3],pairs:[{part:'panel',against:'fixed',gap_mm:.4,radius_mm:12,limit_mm:3}]}});
  const stats={drape:{}};
  solver.drape.sample(stats,'move',1);
  solver.nodes[1].position[3]=.012;
  solver.drape.sample(stats,'move',2);
  solver.drape.sample(stats,'move',3,true);
  const [pose,cut]=stats.drape.samples;
  assert.equal(stats.drape.samples.length,2);
  near(pose.peak.ratio,1.2);near(pose.peak.beforeMM,10);
  near(cut.peak.ratio,1);assert.equal(cut.referenceFrame,3);
  assert.equal(solver.pairs[0].gapMM,.4);
  solver.dispose()
});
test('a stitched tip stays together through a turn and resets on cuts or seeks',()=>{
  const scene=new T.Scene(),base=mesh('base',[-1,-1,-.1,1,-1,-.1,0,1,-.1]);
  const lining=mesh('lining',[0,.4,0,-.3,-.2,0,.3,-.2,0]);
  const shell=mesh('shell',[0,.4,0,-.3,-.2,-.003,.3,-.2,.003]);
  scene.add(base,lining,shell);
  const solver=MeshContacts.from({scene},{layers:['base','lining','shell'],stitches:[['shell','lining']],verify:true});
  const initial=solver.update({time:0,clip:'turn'});
  assert.equal(initial.before,1);assert.equal(initial.after,0);assert.equal(initial.stitched,1);
  for(let i=1;i<5;i++){
    lining.rotation.y=shell.rotation.y=i*.15;
    const r=solver.update({time:i/24,clip:'turn'});
    assert(r.continuous);assert(r.seamDriftMM<.001);assert(r.after<=r.before);
    assert(r.changeMM<1);assert(r.writeErrorMM<.001)
  }
  assert(!solver.update({time:5/24,clip:'cut'}).continuous);
  assert(!solver.update({time:0,clip:'cut'}).continuous);
  assert(!solver.update({time:.04,clip:'cut',reset:true}).continuous);
  solver.dispose()
});
test('very fine triangles cannot flip when a fold is pressed against the body',()=>{
  const scene=new T.Scene(),sleeve=mesh('shirt',[-.001,-.001,-.004,.001,-.001,.001,0,.001,-.004]);
  scene.add(mesh('Body',body),sleeve);
  const geometry=sleeve.geometry.attributes.position;
  const normal=()=>new T.Triangle(...[0,1,2].map(i=>new T.Vector3().fromBufferAttribute(geometry,i))).getNormal(new T.Vector3());
  const before=normal(),solver=MeshContacts.from({scene});
  const r=solver.update();
  assert.equal(r.before,1);assert(before.dot(normal())>0);assert(r.after<=r.before);
  solver.dispose()
});
