import test from 'node:test';
import assert from 'node:assert/strict';
import {FaceInput,observe,retarget,resting,shapeWink} from './face-input.mjs';
import {MediaPipeDrive} from './face-response.mjs';
import {captureTake,playback} from './face-take.mjs';
import {ExpressionDrive,expressions,moods,portraitFrame} from './face-expression.mjs';
import {UpperMotion,stride,contact} from './upper-motion.mjs';
import {DampedSpring,FrameSlot} from './live-motion.mjs';

test('follow starts on this frame, settles without overshoot and respects angular speed',()=>{
  const response=steps=>{
    const spring=new DampedSpring(40);
    let x=0;
    for(const dt of steps)x+=spring.step(1-x,dt);
    return x;
  };
  assert.ok(response([16])>0);
  assert.ok(response([33,33])>.7);
  assert.ok(Math.abs(response([9,21,36])-response([33,33]))<1e-10);
  const spring=new DampedSpring(34,45,.11,12);
  let x=0;
  for(const goal of [2.8,-.4,.3]){
    for(const dt of [16,34,0,45,25,50,80,42,66]){
      const d=spring.step(goal-x,dt);
      assert.ok(Math.abs(d)<=12*dt/1000+1e-10);
      assert.ok(d*(goal-x)>=0&&Math.abs(d)<=Math.abs(goal-x));
      x+=d;
    }
    assert.ok(Math.abs(x-goal)<.01);
  }
});

test('crossed wrists stay paired, mirror swaps hands, loss returns to rest, takes replay both layers',()=>{
  const m=new UpperMotion(),p=[],at=(x,y,z=0)=>({x,y,z,visibility:.98});
  for(const [i,x] of [[0,.7],[1,.3]]){
    p[11+i]=at(x,.36);p[13+i]=at(x,.7);p[15+i]=at(1-x,.48);
  }
  const hand=(x,d)=>{
    const points=[at(x,.48)];
    for(let i=0;i<5;i++)for(let j=0;j<4;j++)points.push(at(x+.025*(2-i),.48+d*(.06+j*.017)));
    return {points};
  };
  const source={points:p,palms:[hand(.7,1),hand(.3,-1)],aspect:1};
  m.accept(source,10,false);
  const a=m.sample(15);
  assert.ok(a[12]>0&&a[12+stride]<0);
  m.accept(source,55,true);
  const b=m.sample(65);
  assert.ok(b[12]<0&&b[12+stride]>0);
  const take=captureTake('Fit03');
  take.push(0,{...resting(),upper:a});
  take.push(100,{...resting(),upper:b,turn:15});
  const data=JSON.parse(take.json());
  const replay=playback(take.json()).sample(50);
  assert.equal(replay.turn,7.5);
  assert.ok(Math.abs(replay.upper[12])<.001);
  data.upper[0][0]=2;
  assert.throws(()=>playback(JSON.stringify(data)));
  for(let t=75;t<1180;t+=40)m.sample(t);
  assert.ok(m.sample(1200)[10]<.01);
  // Foreshortening can put an estimated shoulder above the actual eyes.
  // Preserve the palm observation and reach in front of the character.
  p[11]=at(.54,.30);p[12]=at(.46,.29);
  m.reset();
  m.accept({...source,anchor:{x:.5,y:.41,z:0,span:.45}},1300,false);
  const cropped=m.sample(1320);
  assert.equal(cropped[0],0);
  assert.ok(cropped[10]>0&&cropped[6]+cropped[9]>0);
});

const baseline={yaw:5,pitch:-1,roll:3,jaw:.03,press:0,round:0,pout:0,inner:0};
for(const side of ['L','R'])for(const k of ['iris','eyeBlink','eyeWide','eyeSquint','eyeLookUp','eyeLookDown',
  'browOuterUp','browDown','mouthSmile','mouthFrown','mouthStretch','mouthPress'])
  baseline[k+side]=k==='eyeBlink'?.11:0;

test('an extended hand follows the visible fingers even when world XY disagrees',()=>{
  for(const mirror of [false,true]){
    const m=new UpperMotion(),points=[{x:.74,y:.47,z:0}];
    for(let i=0;i<5;i++)for(let j=0;j<4;j++){
      points.push({x:.74+(i-2)*.022,y:.55+.024*j,z:0});
    }
    const world=points.map(p=>({x:p.x,y:1-p.y,z:0}));
    let row;
    for(let t=0;t<=500;t+=40){
      m.accept({part:'hands',palms:[{points,world,label:'Left'}],aspect:4/3},t,mirror);
      row=m.sample(t);
    }
    const k=3+(mirror?stride:0);
    assert.ok(row[k+7]>.99&&row[k+9]<-.99);
    for(let j=3;j<15;j++)assert.ok(row[k+15+j*3]<-.99);
  }
});

test('paired contact needs both tips, survives a missed frame and replays with the pose',()=>{
  const m=new UpperMotion();
  const hand=side=>{
    const pt=(x,y)=>({x:.5+x*side,y,z:0}),points=[pt(.17,.55)];
    for(const [x,y] of [[.12,.6],[.08,.46],[.1,.43],[.13,.42],[.16,.45]]){
      for(let j=0;j<4;j++)points.push(pt(x-j*.016,y-j*.01));
    }
    points[4]=pt(0,.65);points[8]=pt(0,.48);
    return {points};
  };
  const both=[hand(1),hand(-1)];
  const tick=(t,palms=both)=>{
    m.accept({part:'hands',palms,aspect:1},t,true);
    return m.sample(t);
  };
  for(let t=0;t<400;t+=40)tick(t);
  const pose=tick(400);
  assert.equal(pose[contact],1);
  assert.equal(tick(440,[both[0]])[contact],1);
  const take=captureTake('Fit03');
  take.push(0,{...resting(),upper:pose});
  assert.equal(playback(take.json()).sample(0).upper[contact],1);
  const old=JSON.parse(take.json());
  old.format='form3d.nyxie.upper/1';old.upper[0].pop();
  assert.equal(playback(JSON.stringify(old)).sample(0).upper[contact],0);
  both[1].points[8].x-=.1;
  for(let t=480;t<=760;t+=40)tick(t);
  assert.equal(tick(800)[contact],0);
});

test('center and mirror head, gaze, eyebrow, wink while preserving nod',()=>{
  const obs={...baseline,yaw:24,pitch:9,roll:13,irisL:.08,irisR:.08,eyeBlinkL:.95,browOuterUpR:.7,jaw:.4};
  const plain=retarget(obs,baseline,{mirror:false}),flip=retarget(obs,baseline);
  assert.ok(plain.turn>17&&plain.nod>8&&plain.tilt>8&&plain.face.Look_X>.2);
  assert.equal(flip.turn,-plain.turn);
  assert.equal(flip.nod,plain.nod);
  assert.equal(flip.tilt,-plain.tilt);
  assert.equal(flip.face.Look_X,-plain.face.Look_X);
  assert.ok(flip.face.Blink_R>.96&&flip.face.Blink_L<.1&&flip.face.Brow_L>.3&&flip.face.Jaw_Open>.4);
});

test('unilateral closure curls only that lid and preserves the effective opening',()=>{
  const eye=resting().face;
  for(const side of ['L','R'])for(const level of [.4,.65,.8,.97,1]){
    const f=shapeWink({...eye,['Blink_'+side]:level});
    const joy=f['Joy_'+side];
    assert.ok(Math.abs(f['Blink_'+side]*(1-joy)+joy-level)<1e-6);
    if(level===1)assert.ok(joy>.9&&f['Brow_'+side]<0);
    assert.equal(f[side==='L'?'Joy_R':'Joy_L'],0);
  }
  const both={...eye,Blink_L:1,Blink_R:1};
  assert.deepEqual(shapeWink({...both}),both);
});

test('auto calibration, short blink between redraws, loss and neutral recovery',()=>{
  const t=new FaceInput();
  for(let i=0;i<12;i++)t.accept(baseline,i*50);
  assert.equal(t.status(550),'tracking');
  assert.deepEqual(t.sample(550),resting());
  t.accept({...baseline,eyeBlinkL:1},570);
  t.accept({...baseline,jaw:.6},604);
  const peak=t.sample(610);
  assert.ok(peak.face.Blink_R>.95&&peak.face.Jaw_Open>.6);
  t.accept(null,980);
  assert.equal(t.status(980),'lost');
  for(let now=980;now<1750;now+=32)t.sample(now);
  assert.ok(t.pose.face.Jaw_Open<.01&&t.pose.face.Blink_R<.04);
});

test('MediaPipe eye and lip measurements are independent of frame aspect and roll',()=>{
  const points=Array.from({length:478},()=>({x:0,y:0}));
  for(const [id,x,y] of [[33,-1,0],[133,-.4,0],[362,.4,0],[263,1,0],[13,0,.5],[14,0,.7],
    [160,-.9,-.1],[144,-.9,.1],[159,-.7,-.1],[145,-.7,.1],[158,-.5,-.1],[153,-.5,.1]])
    points[id]={x,y};
  const coefficients={jawOpen:0,mouthFunnel:0,mouthPucker:0,mouthClose:0,browInnerUp:0};
  for(const k of Object.keys(baseline))if(/[LR]$/.test(k))
    coefficients[k.slice(0,-1)+(k.endsWith('L')?'Left':'Right')]=0;
  for(const aspect of [1,16/9,9/16]){
    const landmarks=points.map(({x,y})=>({x:.5+(.8*x-.6*y)*.15/aspect,y:.5+(.6*x+.8*y)*.15}));
    const obs=observe({faceLandmarks:[landmarks],facialTransformationMatrixes:[{data:[1,0,0,0,0,1,0,0,0,0,1]}],
      faceBlendshapes:[{categories:Object.entries(coefficients).map(([categoryName,score])=>({categoryName,score}))}]},aspect);
    assert.ok(Math.abs(obs.openR-1/3)<1e-6&&Math.abs(obs.gap-.10)<1e-6);
  }
});

test('measured Fit02 live gestures retain open eyes, mirror a wink and preserve the recorded expression',()=>{
  const rest={...baseline,openL:.34,openR:.34,innerL:.21,innerR:.21,outerL:.23,outerR:.23,
    mouthWidth:.54,gap:0,edgeL:0,edgeR:0};
  const drive=new MediaPipeDrive({camera:false});
  let t=0;
  function hold(patch,options={}){
    let p;
    for(let i=0;i<24;i++){
      drive.accept({...rest,...patch},t);
      p=drive.sample(t,options);
      t+=33;
    }
    return p;
  }
  hold({});
  const smile=hold({mouthSmileL:.97,mouthSmileR:.97,eyeSquintL:.4,eyeSquintR:.4,gap:.21,jaw:.4});
  assert.ok(smile.face.Smile>.9&&smile.face.Jaw_Open>.45&&smile.face.Joy_L<.2&&smile.face.Blink_L<.1);
  const wink=hold({eyeBlinkL:1,openL:.01,edgeL:.03});
  assert.ok(wink.face.Joy_R>.9&&wink.face.Blink_L<.1&&wink.detail.tiltLip<-.25);
  const scowl=hold({browDownL:.86,browDownR:.86,innerL:.16,innerR:.16,openL:.23,openR:.23});
  assert.ok(scowl.face.Smile<-.4&&scowl.detail.earR<-.3);
  const take=captureTake('Fit02');
  take.push(t,scowl);
  const saved=playback(take.json()).sample(0);
  assert.ok(Math.abs(saved.detail.earR-scowl.detail.earR)<.0001);
  const silent=hold({gap:.2,jaw:.5,eyeBlinkR:.9,openR:.01},{mouth:0,eyes:0,earGain:0,earL:.25});
  assert.ok(silent.face.Jaw_Open<1e-6&&silent.face.Blink_L<.1&&silent.detail.earL===.25);
  const plain=hold({mouthSmileL:1,mouthSmileR:1},{auto:false});
  assert.ok(plain.face.Smile>.8&&plain.detail.earL===0&&plain.detail.blush===0);
  const tease=hold({gap:.17,jaw:.4},{manual:'tease'});
  assert.ok(tease.detail.tongue>.7&&tease.face.Jaw_Open>.42);
  drive.center();
  assert.equal(drive.status(t),'lost');
  hold({});
  assert.equal(drive.status(t),'tracking');
  const noLayer=hold({browDownL:.9,browDownR:.9},{strength:0});
  assert.ok(noLayer.detail.frown===0&&noLayer.detail.earR===0);
});

test('recorded controls interpolate by time and reject out-of-range input',()=>{
  const take=captureTake('Fit02'),open=resting();
  open.face.Jaw_Open=.5;
  take.push(500,resting());take.push(600,open);
  const track=playback(take.json());
  assert.equal(track.sample(50).face.Jaw_Open,.25);
  const bad=JSON.parse(take.json());bad.frames[1][1]=80;
  assert.throws(()=>playback(JSON.stringify(bad)));
});

test('Fit02 presets settle, blend without changing the input, and release to neutral',()=>{
  assert.equal(moods.length,12);
  const drive=new ExpressionDrive(),base=resting();
  let t=0;
  for(const key of moods){
    let p;
    for(let j=0;j<50;j++){
      p=drive.apply(t+=30,base,{manual:key});
      for(const v of Object.values(p.face))assert.ok(Number.isFinite(v)&&Math.abs(v)<=1);
      for(const v of Object.values(p.detail))assert.ok(Number.isFinite(v)&&Math.abs(v)<=3);
    }
    assert.ok(Math.abs(p.tilt-expressions[key].tilt)<.02);
    assert.ok(Math.abs(p.detail.earL-expressions[key].detail.earL)<.01);
    assert.ok(Math.abs(p.face.Jaw_Open-expressions[key].face.Jaw_Open)<.01);
    assert.ok(Object.values(portraitFrame(p,t/1000).pose).every(Number.isFinite));
  }
  let p;
  for(let i=0;i<70;i++)p=drive.apply(t+=30,base);
  assert.deepEqual(p.face,resting().face);
  assert.ok(Object.values(p.detail).every(x=>x===0));
  assert.deepEqual(base,resting());
});

test('manual expressions keep live speech and blinks, neutral blinking does not fold ears or extend tongue',()=>{
  const drive=new ExpressionDrive(),src=resting();
  src.face.Blink_L=src.face.Blink_R=1;
  src.face.Jaw_Open=.61;
  const p=drive.apply(10,src,{live:true,instant:true});
  assert.equal(p.detail.tongue,0);
  assert.equal(p.detail.earL,0);
  const shy=drive.apply(50,src,{live:true,instant:true,manual:'shy'});
  assert.equal(shy.face.Jaw_Open,.61);
  assert.equal(shy.face.Blink_R,1);
  assert.ok(shy.detail.blush>.9);
  assert.ok(shy.face.Seal<.01);
  src.face.Smile=1;
  const glad=drive.apply(80,src,{live:true,instant:true});
  assert.ok(glad.face.Joy_R>.99&&glad.detail.fang>.9);
  assert.equal(glad.detail.tongue,0);
});

test('head and ear lag behind gaze and the new recording format carries local expression effects',()=>{
  const drive=new ExpressionDrive();
  const take=captureTake('Fit02');
  const start=drive.apply(0,resting(),{manual:'tease'});
  assert.ok(start.face.Look_X>0&&start.turn===0&&start.detail.earL===0);
  take.push(0,start);
  const end=drive.apply(900,resting(),{manual:'tease',instant:true});
  take.push(900,end);
  const replay=playback(take.json());
  assert.ok(replay.sample(450).detail.tongue>.4&&replay.sample(900).detail.earL<-.6);
  const zero=drive.apply(930,resting(),{manual:'tease',instant:true,amount:0});
  assert.equal(zero.detail.tongue,0);
});

test('Fit02 turns ease into motion and changing the selection starts from the visible pose',()=>{
  const drive=new ExpressionDrive();
  let p=drive.apply(0,undefined,{manual:'disgust',instant:true});
  for(let i=0;i<=24;i++){
    const next=drive.apply(1000*i/24,undefined,{manual:'proud'});
    assert.ok(Math.abs(next.turn-p.turn)<2.2);
    p=next;
  }
  assert.equal(p.turn,expressions.proud.turn);
  drive.apply(1100,undefined,{manual:'shy'});
  const partial=drive.apply(1280,undefined,{manual:'shy'});
  const redirected=drive.apply(1280,undefined,{manual:'curious'});
  assert.deepEqual(redirected,partial);
  const released=drive.apply(1280,undefined);
  assert.deepEqual(released,partial);
  assert.deepEqual(drive.apply(2680,undefined).face,resting().face);
});

test('tease extends the tongue after opening and retracts it before closing the mouth',()=>{
  const drive=new ExpressionDrive();
  const cue=(t,manual)=>drive.apply(t,undefined,{manual});
  cue(0,'tease');
  const early=cue(221,'tease');
  assert.ok(early.face.Jaw_Open>.25&&early.detail.tongue===0);
  assert.ok(cue(1050,'tease').detail.tongue>.90);
  cue(1230,'shy');
  const blink=cue(1390,'shy');
  for(const side of ['L','R']){
    const f=blink.face;
    assert.ok((1-f['Blink_'+side])*(1-f['Joy_'+side])<.001);
  }
  const retract=cue(1430,'shy');
  assert.ok(retract.face.Jaw_Open>.55&&retract.detail.tongue===0);
  assert.ok(cue(1900,'shy').face.Jaw_Open<.01);
});

test('a slow detector consumes only the latest frame and drops stale work',()=>{
  const sent=[];
  const q=new FrameSlot(30,t=>sent.push(t));
  for(const t of [0,33,66,99])q.offer(t);
  q.done(110);
  assert.deepEqual(sent,[0,99]);
  q.offer(142);q.done(400);
  assert.deepEqual(sent,[0,99]);
  q.offer(410);q.done(415);q.offer(420);
  assert.deepEqual(sent,[0,99,410]);
});

test('one raised hand keeps one arm through missed wrists, label flips and duplicate detections',()=>{
  const at=(x,y)=>({x,y,z:0,visibility:.98});
  const hand=(x,label,d=-1)=>{
    const points=[at(x,.63)];
    for(let f=0;f<5;f++)for(let j=0;j<4;j++)points.push(at(x+d*(.04+j*.021),.63+.022*(f-2)));
    return {points,label};
  };
  for(const mirror of [true,false]){
    const m=new UpperMotion(),points=[];
    points[11]=at(.68,.75);points[12]=at(.20,.81);points[13]=at(.99,.78);
    const on=mirror?stride:0,off=stride-on;
    for(let i=0;i<30;i++){
      const ms=i*40;
      points[15]=i===0||i%6===1?at(.67,.607):null;
      const palms=[hand(.729,i%3===2?'Left':'Right')];
      if(i%5===4)palms.push(hand(.726,'Left'));
      m.accept({part:'pose',points,aspect:4/3},ms,mirror);
      m.accept({part:'hands',points,palms,aspect:4/3},ms+6,mirror);
      const row=m.sample(ms+12);
      assert.equal(row[10+off],0);
      assert.equal(row[3+off],0);
      if(i>5)assert.ok(row[10+on]>.9);
    }
    // Two hands with touching wrists but opposing fingertips are distinct.
    m.accept({palms:[hand(.73,'Left'),hand(.73,'Right',1)],aspect:4/3},1200,mirror);
    const both=m.sample(1230);
    assert.ok(both[10]>.35&&both[10+stride]>.35);
  }
});

test('unmatched face and chin detections never create a second arm, confirmed touches still work',()=>{
  const at=(x,y,visibility=.98)=>({x,y,z:0,visibility});
  const palm=(x,y,label)=>{
    const points=[at(x,y)];
    for(let f=0;f<5;f++)for(let j=0;j<4;j++)points.push(at(x+.022*(f-2),y-.085-j*.025));
    return {points,label};
  };
  const real=palm(.49,.55,'Left'),chin=palm(.402,.765,'Right'),face=palm(.426,.51,'Right');
  for(const mirror of [false,true]){
    const m=new UpperMotion(),points=[];
    points[0]=at(.40,.42);points[11]=at(.59,.70);points[12]=at(.216,.74);
    points[13]=at(.845,.83);points[14]=at(.04,1.12);
    points[15]=at(.54,.54);points[16]=at(.25,.705,.12);
    let t=0;
    const tick=(palms,anchor)=>{
      const data={aspect:4/3,points,anchor};
      m.accept({...data,part:'pose'},t,mirror);
      m.accept({...data,palms,part:'hands'},t+5,mirror);
      t+=45;
      return m.sample(t-30);
    };
    const other=mirror?0:stride;
    const eyes=at(.415,.39);eyes.span=.65;
    for(let i=0;i<30;i++){
      const extra=i<15?chin:face;
      const row=tick(i%2?[extra,real]:[real,extra],i<15?undefined:eyes);
      assert.equal(row[10+other],0);
      assert.equal(row[3+other],0);
      if(i>1)assert.deepEqual(m.accepted,[real]);
    }
    // The same chin position is legitimate once a second wrist arrives.
    points[14]=at(.13,.88);points[16]=at(.402,.765);
    assert.equal(tick([real,chin],eyes)[10+other],0);
    for(let i=0;i<7;i++)tick([real,chin],eyes);
    assert.ok(tick([real,chin],eyes)[10+other]>.9);
    assert.equal(m.accepted.length,2);
    // A stationary false prediction must not feed its own track forever.
    points[16]=null;
    for(let i=0;i<32;i++)tick([real,chin],eyes);
    assert.ok(tick([real,chin],eyes)[10+other]<.02);
    assert.deepEqual(m.accepted,[real]);
  }
});

test('a single wrist flip or reversed digit does not twist the hand, a deliberate curl settles',()=>{
  const m=new UpperMotion();
  function detect(ms,bend,flip=false){
    const points=[{x:.77,y:.57,z:0}];
    for(let f=0;f<5;f++){
      const x=.77+(f-2)*.023*(flip?-1:1);
      points.push({x,y:.48,z:0});
      for(let j=0;j<3;j++){
        const angle=f===1?bend:0,p=points.at(-1);
        points.push({x,y:p.y-.02*Math.cos(angle),z:p.z-.02*Math.sin(angle)});
      }
    }
    m.accept({part:'hands',palms:[{points,label:'Left'}],aspect:1},ms,false);
    const a=m.sample(ms);
    assert.ok(a.every(Number.isFinite));
    return a;
  }
  const start=detect(0,0);
  const flipped=detect(65,2.6,true);
  assert.equal(flipped[14],start[14]);
  const spike=detect(131,2.6);
  assert.ok(spike[27]>.99);
  for(let t=190;t<580;t+=64)detect(t,1.24);
  const bent=m.sample(600);
  assert.ok(bent[28]>.90&&bent[10]>.95);
  m.accept({part:'pose',aspect:1,palms:[]},720,false);
  assert.ok(m.sample(730)[10]>.95);
  for(let t=800;t<=1700;t+=32)m.sample(t);
  assert.ok(m.sample(1740)[10]<.01);
});
test('low-rate noise filtering keeps a one-frame wink and speech without a head snap',()=>{
  const rest={...baseline,openL:.34,openR:.34,innerL:.21,innerR:.21,outerL:.23,outerR:.23,
    mouthWidth:.54,gap:0,edgeL:0,edgeR:0};
  const drive=new MediaPipeDrive({camera:false});
  const samples=[];
  for(let i=0;i<48;i++){
    const d=i>6?(i%2?1:-1):0;
    drive.accept({...rest,mouthSmileL:.36+d*.05,mouthSmileR:.36+d*.05,innerL:.21+d*.006},i*75);
    const {face}=drive.sample(i*75);
    if(i>24)samples.push(face.Smile);
  }
  assert.ok(Math.max(...samples)-Math.min(...samples)<.04);
  drive.accept({...rest,yaw:58,eyeBlinkR:1,openR:.01,jaw:.55,gap:.19},3600);
  const {face,turn}=drive.sample(3610);
  assert.ok(Math.abs(turn)<2);
  assert.ok(face.Joy_L>.9&&face.Blink_R<.1&&face.Jaw_Open>.5);
  drive.accept({...rest,mouthSmileL:.95,mouthSmileR:.95},3680);
  drive.sample(3700);
  const before=drive.sample(3890);
  const after=drive.sample(3892);
  assert.ok(Math.abs(before.face.Smile-after.face.Smile)<.02);
  for(let ms=3920;ms<4900;ms+=35)drive.sample(ms);
  const neutral=drive.sample(4900);
  assert.ok(Math.abs(neutral.face.Smile-resting().face.Smile)<.003);
});
