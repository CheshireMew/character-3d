import {resting} from './face-input.mjs';

const clamp=(x,lo=0,hi=1)=>Math.min(hi,Math.max(lo,x));
const mix=(a,b,t)=>a+(b-a)*t;
const curve=(n,a,b)=>{const t=clamp((n-a)/(b-a));return t*t*(3-2*t)};
const neutral=resting();
const still=neutral.face;
const pair=(name,l,r=l)=>({[name+'_L']:l,[name+'_R']:r});
const brows=(l,r,al,ar=al)=>({...pair('Brow',l,r),...pair('Arch',al,ar)});
const blink=(l,r=l)=>pair('Blink',l,r);
const joy=(l,r=l)=>pair('Joy',l,r);
const wide=(l,r=l)=>pair('Wide',l,r);
const look=(Look_X,Look_Up)=>({Look_X,Look_Up});
const lips=(Smile,Jaw_Open=0,Round=0,Smirk=0)=>({Smile,Jaw_Open,Round,Smirk});
const detail={earL:0,earR:0,blush:0,puff:0,tears:0,spark:0,shrink:0,tongue:0,side:0,down:0,fang:0,tiltLip:0,frown:0,slope:0,shade:0,lean:0,twist:0,lift:0};
export const detailKeys=Object.keys(detail);
const pose=(title,turn,nod,tilt,face,earL,earR,extra)=>({
 title,turn,nod,tilt,face:{...still,...face},detail:{...detail,...extra,earL,earR}
});
// Positive ear values raise a tip, negative values fold it. Head angles are degrees.
export const expressions={
 smile:pose('浅笑',-3,.7,3,{...lips(.71,.115,0,.17),...joy(.19,.23),...brows(.13,.09,-.1),...look(.1,.02)},.14,.24,{blush:.28,spark:.28,lean:.6}),
 happy:pose('开心',3,-3.6,-5,{...lips(1,.78,0,.06),...joy(1),...blink(0),...brows(.42,.44,.12),Stretch:.32},.74,.63,{blush:.58,fang:1,lift:.78,lean:-.5}),
 tease:pose('调皮',-7,.1,-10,{...lips(.86,.74,0,.47),...blink(0,.03),...joy(1,.07),...brows(-.22,.36,-.24,.33),...wide(0,.16),...look(.22,.08)},-.72,.55,{blush:.47,spark:.45,tongue:.935,down:.59,tiltLip:.44,twist:-1.7,lift:.4}),
 shy:pose('害羞',12,7.6,5,{...lips(.24,0,0,.13),...blink(.31,.26),...look(-.65,-.47),...brows(.05,.12,-.42),Pout:.22,Seal:.45},-.69,-.87,{blush:1,lean:2.45,lift:.92,twist:2.2}),
 curious:pose('疑惑',-6,1.6,13,{...lips(-.03,.31,.66,.04),...blink(.05,.34),...wide(.65,0),...brows(.77,-.23,.49,-.28),...look(.34,.16)},.92,-.53,{spark:.33,shrink:.12,tiltLip:.33,lean:1.15,twist:-2.35}),
 angry:pose('生气',-2,5,-2,{...lips(-.56),...brows(-.60,-.60,.59),...blink(.21),...look(.02,.21),Pout:.94,Seal:.67},-.95,-.95,{blush:.59,puff:1,frown:.76,slope:1,shade:.16,lean:2.56,lift:.74}),
 sad:pose('委屈',2,5.8,-5,{...lips(-.57,.18,.12),...brows(.08,.1,-.6),...blink(.11,.09),...look(-.07,.25),Pout:.25},-1,-.94,{blush:.49,tears:1,spark:.91,puff:.09,frown:1,slope:-1,lean:1.45}),
 shock:pose('惊讶',0,-4.7,0,{...lips(-.17,.85,.94),...brows(.81,.81,.34),...wide(.95),...blink(0),Pout:.42},.99,1,{shrink:1,spark:.24,lean:-2.9,lift:.72}),
 disgust:pose('嫌弃',-13,-5.6,6,{...lips(-.54,.08,.06,.28),...brows(-.42,.62,.20,.34),...blink(.57,.33),...look(.78,-.31),Pout:.11},-.56,-.22,{tiltLip:-.98,frown:.77,shade:.36,lean:-2.1,twist:-3}),
 proud:pose('得意',10,-8,-7,{...lips(.88,.13,0,.48),...brows(.33,.06,.32,-.13),...blink(.37,.20),...look(-.36,-.25)},.39,.83,{tiltLip:.82,fang:.67,spark:.24,blush:.24,lean:-1.9,twist:2.9}),
 sleepy:pose('困倦',-5,7.3,9,{...lips(-.15,.57,.81),...blink(.84,.75),...look(.02,-.34),...brows(.08,.07,-.26)},-.84,-.6,{blush:.21,tears:.33,lean:2.7}),
 blank:pose('无语',0,0,0,{...lips(-.102,0,0,0),...blink(.56,.56),...brows(-.14,-.14,-.12),...look(0,-.055),Seal:.55,Stretch:.12},-.59,-.59,{shade:.71,shrink:.27,frown:.49,slope:-.29})
};
export const moods=Object.keys(expressions);
export const shortcuts='1234567890-=';
const closure=(f,k)=>1-(1-f['Blink_'+k])*(1-f['Joy_'+k]);
const sample=(x)=>({...x,face:{...x.face},detail:{...detail,...x.detail}});
export function automatic(f){
 const smile=clamp((f.Smile-still.Smile)/(1-still.Smile));
 const raised=(f.Brow_L+f.Brow_R)*.5,wide=(f.Wide_L+f.Wide_R)*.5;
 const browGap=Math.abs(f.Brow_L-f.Brow_R);
 const surprise=curve(wide+.65*raised,.19,.77)*curve(f.Jaw_Open,.08,.42);
 const frown=curve(-f.Smile,.05,.42);
 const angry=curve(-raised,.17,.51)*clamp(frown+.97*f.Pout);
 // A wink alone and a short bilateral blink must not synthesize a tongue or a grin.
 const curious=curve(browGap,.24,.68)*(1-surprise)*(1-smile)*.74;
 const happy=curve(smile,.39,.96);
 return {smile:curve(smile,.025,.46)*(1-happy),happy,shock:surprise,
   angry,curious,sad:frown*(1-angry)*curve(-f.Arch_L-f.Arch_R,.07,.53)*.62};
}
// Filtering for continuously sampled input. Manual selections have their own
// trajectories, so changing a preset cannot flush stale samples into the face.
const timing={gaze:[0,43],brows:[42,48],ear:[85,64],mouth:[32,51],head:[122,83],body:[196,112],skin:[60,111],lid:[17,47],
 tilt:[122,83],tongue:[32,51],puff:[60,111],tears:[60,111]};
const group=k=>k.startsWith('Look')?'gaze':/Brow|Arch/.test(k)?'brows':/Blink|Joy|Wide/.test(k)?'lid':'mouth';
const skinGroup=k=>k.startsWith('ear')?'ear':['lean','twist','lift'].includes(k)?'body':
 ['tongue','side','down'].includes(k)?'tongue':['puff','tears'].includes(k)?k:['fang','tiltLip','frown'].includes(k)?'mouth':'skin';

// Offsets are in milliseconds from the cue. Look first, turn next and let
// the shoulder and the sideways tilt catch up. Big head turns need more time.
function paths(key,from){
 const dest=expressions[key]??neutral;
 const delta=(id,k)=>Math.abs(dest[k]-moods.reduce((n,m)=>n+(from[id]?.[m]||0)*expressions[m][k],0));
 const distance=Math.max(delta('head','turn'),delta('head','nod'),delta('tilt','tilt'));
 const surprise=key==='shock',heavy=key==='sleepy',avert=key==='shy',laugh=key==='happy';
 const turning=distance>14&&!heavy&&!surprise;
 const pace=heavy?1.34:surprise?.78:avert||key==='sad'?1.12:1;
 const turnTime=Math.max(28*distance,pace*(304+17*distance));
 const leavingTongue=from.tongue?.tease>.1&&key!=='tease';
 const mouthStart=leavingTongue?135:laugh?0:heavy?188:surprise?51:74;
 return {
  blink:turning&&(avert||key==='proud'||key==='disgust'||!key),
  ranges:{
   gaze:[0,heavy?290:surprise?119:turning?216:158],
   lid:[laugh?66:12,heavy?640:surprise?166:avert?330:255],
   brows:[surprise?8:38,surprise?185:pace*328],
   mouth:[mouthStart,heavy?620:surprise?224:pace*341],
   tongue:key==='tease'?[243,257]:[0,183],
   head:[surprise?56:avert?85:101,turnTime],
   tilt:[surprise?84:154,turnTime*1.07],
   ear:[surprise?51:142,pace*(turning?453:334)],
   body:[surprise?127:212,turnTime*1.09],
   skin:[avert?182:81,pace*(avert?570:421)],
   puff:key==='angry'?[318,343]:[0,279],
   tears:key==='sad'?[438,617]:[0,360]
  }
 };
}

// Brief actions between the reference poses. These only play without an
// input source. A tracked take supplies its own blinks, speech and head motion.
function acting(key,t,turnBlink){
 const beat=(a,b,c,d)=>curve(t,a,b)*(1-curve(t,c,d));
 const v={};
 if(turnBlink)v.blink=beat(51,143,181,329);
 switch(key){
  case 'smile':
   v.Look_X=.16*beat(48,164,330,591);v.Smile=.11*beat(225,443,556,950);
   v.blink=beat(804,900,927,1070);break;
  case 'happy':
   v.Jaw_Open=.12*beat(180,394,450,611)-.29*beat(452,634,660,812)-.16*beat(904,1077,1110,1417);
   v.nod=2.2*beat(401,639,675,889)+1.04*beat(827,1019,1045,1340);
   v.earR=-.24*beat(546,724,767,973);break;
  case 'tease':
   v.Look_X=-.25*beat(167,338,486,702);v.side=.38*beat(350,605,765,1103);
   v.earL=.37*beat(616,755,772,1008);v.Smirk=.16*beat(432,670,839,1238);break;
  case 'shy':
   v.Look_Up=-.23*beat(41,255,610,961)+.29*beat(888,1033,1172,1440);
   v.Look_X=.36*beat(872,1059,1195,1450);v.nod=1.6*beat(386,737,832,1215);
   v.Smile=.14*beat(801,1054,1203,1461);break;
  case 'curious':
   v.Brow_L=.18*beat(106,393,547,888);v.earL=-.26*beat(463,630,662,914);
   v.Look_X=-.32*beat(762,892,1080,1390);v.Jaw_Open=-.13*beat(728,976,1071,1443);break;
  case 'angry':
   v.nod=-1.3*beat(0,180,220,508);v.Brow_R=-.18*beat(306,569,743,1074);
   v.earR=.25*beat(703,848,882,1122);break;
  case 'sad':
   v.Look_Up=-.48*beat(46,245,562,1016);v.blink=beat(283,416,456,650);
   v.Jaw_Open=.14*beat(593,790,869,1162);v.nod=1.75*beat(208,567,715,1275);break;
  case 'shock':
   v.nod=-1.7*beat(96,372,386,704);v.Jaw_Open=.13*beat(139,304,391,639)-.18*beat(605,830,951,1310);
   v.Look_X=.19*beat(597,709,829,1036);break;
  case 'disgust':
   v.blink=beat(72,169,224,386);v.Look_X=.18*beat(249,467,608,931);
   v.Brow_R=.18*beat(244,488,651,1030);break;
  case 'proud':
   v.Smirk=.29*beat(125,381,503,996);v.nod=-1.68*beat(432,732,817,1271);
   v.earR=-.26*beat(815,951,984,1230);break;
  case 'sleepy':
   v.blink=beat(420,754,1042,1430);v.Jaw_Open=.29*beat(496,961,1096,1450);
   v.nod=-3.9*beat(230,635,811,1365);break;
  case 'blank':
   v.Look_X=.28*beat(158,368,580,809);v.blink=beat(764,898,976,1150);break;
 }
 if(key&&t>1750){
  const u=(t-1750)%11300;
  const move=(a,b,c,d)=>curve(u,a,b)*(1-curve(u,c,d));
  if(!['happy','tease'].includes(key))v.blink=move(1750,1840,1886,2033)+move(6480,6583,6611,6784);
  v.Look_X=.116*move(784,965,1640,2011)-.09*move(6764,7011,8101,8333);
  v.earR=(expressions[key].detail.earR>0?-.18:.18)*move(3403,3580,3620,3940);
 }
 return v;
}

class Gesture{
 constructor(){this.key='';this.positions={};this.accents={}}
 sample(ms,key,instant,live){
  if(this.key!==key||instant||!this.plan){
   this.key=key;
   this.start=ms-(instant?1500:this.plan?0:8);
   this.from=this.positions;
   this.release=this.accents;
   this.plan=paths(key,this.from);
  }
  const t=ms-this.start;
  const positions={},weights={};
  for(const [id,[delay,duration]] of Object.entries(this.plan.ranges)){
   const u=instant?1:curve(t,delay,delay+duration);
   const row=positions[id]={};
   weights[id]=0;
   for(const m of moods){
    const w=mix(this.from[id]?.[m]||0,Number(m===key),u);
    if(w>0){row[m]=w;weights[id]+=w}
   }
  }
  const accents=live||instant?{}:acting(key,t,this.plan.blink);
  if(!live&&!instant&&t<270){
   for(const [name,old] of Object.entries(this.release)){
    accents[name]=(accents[name]||0)+old*(1-curve(t,0,name==='blink'?146:270));
   }
  }
  this.positions=positions;
  this.accents=accents;
  return {positions,weights,accents};
 }
}

export class ExpressionDrive{
 constructor(){this.reset()}
 reset(){this.last=null;this.layers={};this.filters={};this.gesture=new Gesture();this.winkTime={L:0,R:0};this.history=[]}
 // A manual expression is an artistic layer over the performance. The base
 // gaze, spoken jaw movements and blinks keep updating independently.
 apply(ms,base=neutral,{manual='',auto=true,amount=1,live=false,earGain=1,earL=0,earR=0,instant=false}={}){
  if(this.last!=null&&ms<this.last)this.reset();
  const dt=this.last==null?16:clamp(ms-this.last,0,130);
  this.last=ms;
  const input=sample(base),f=input.face;
  const desired=auto&&live?automatic(f):{};
  const {positions,weights,accents}=this.gesture.sample(ms,manual,instant,live);
  const offset=k=>(accents[k]||0)*amount;
  const total=Math.max(1,Object.values(desired).reduce((a,b)=>a+b,0));
  for(const k of moods)desired[k]=clamp((desired[k]||0)*amount/total);
  this.history.push({ms,desired,turn:input.turn,nod:input.nod,tilt:input.tilt});
  while(this.history.length>1&&this.history[1].ms<ms-260)this.history.shift();
  for(const [id,[delay,tau]] of Object.entries(timing)){
   const layer=this.filters[id]??={};
   const target=instant?desired:this.history.findLast(h=>h.ms<=ms-delay)?.desired;
   for(const k of moods){
    const a=layer[k]??0,b=target?.[k]??0;
    const t=instant?1:1-Math.exp(-dt/(b>=a?tau:tau*1.26));
    layer[k]=mix(a,b,t);
    if(layer[k]<.0001)layer[k]=0;
   }
   const scale=Math.max(1,Object.values(layer).reduce((n,x)=>n+x,0));
   if(scale>1)for(const key of moods)layer[key]/=scale;
   const combined=this.layers[id]??={};
   for(const k of moods)combined[k]=layer[k]*(1-weights[id])+amount*(positions[id][k]||0);
  }
  const sum=(id,fn)=>moods.reduce((n,k)=>n+this.layers[id][k]*fn(expressions[k],k),0);
  const out=sample(input);
  for(const k of ['turn','nod','tilt']){
   const bound={turn:32,nod:18,tilt:23}[k];
   const id=k==='tilt'?'tilt':'head';
   out[k]=clamp(input[k]+sum(id,e=>e[k])*(live?mix(.33,.76,weights[id]):1)+offset(k),-bound,bound)
  }
  for(const k of Object.keys(f)){
   const id=group(k);
   const value=still[k]+sum(id,e=>e.face[k]-still[k]);
   const w=clamp(sum(id,()=>1));
   let z=mix(f[k],still[k],w)+value-still[k];
   if(live&&w>0){
    if(k==='Jaw_Open'){
     const held=mix(.18,.45,weights.mouth)+.55*(positions.mouth.tease||0);
     z=Math.max(f[k],value*held);
    }else if(k==='Seal')z=Math.max(f[k],value)*(1-curve(f.Jaw_Open,.05,.36));
    else if(k==='Round'||k==='Pout'||k==='Stretch')z=Math.max(f[k],value*(1-.7*curve(f.Jaw_Open,.08,.5)));
    else if(k.startsWith('Look'))z=f[k]+value*mix(.24,.84,weights.gaze);
    else if(k==='Smile')z=mix(mix(f[k],value,.44*w),z,weights.mouth);
    else if(k.startsWith('Brow')||k.startsWith('Arch'))z=mix(f[k],z,mix(.4,.86,weights.brows));
    else if(k.startsWith('Wide'))z=Math.max(f[k],value);
   }
   out.face[k]=clamp(z+offset(k),/Look|Brow|Arch|Smile/.test(k)?-1:0,1);
  }
  for(const k of detailKeys){
   const limit=['lean','twist','lift'].includes(k)?3:1;
   const id=skinGroup(k);
   // A manual expression takes over the matching measured details at its
   // own pace instead of adding two full-strength sets of ear/skin offsets.
   const captured=input.detail[k]*(1-weights[id]*amount);
   out.detail[k]=clamp(captured+sum(id,e=>e.detail[k])+offset(k),-limit,limit);
  }
  if(live&&auto&&amount){
   const follow=this.history.findLast(h=>h.ms<=ms-108);
   if(follow){
    const t=clamp(follow.turn*.105*amount,-2,2),n=clamp(follow.nod*.094*amount,-1.45,1.45);
    out.detail.twist=clamp(out.detail.twist+t,-3,3);
    out.detail.lean=clamp(out.detail.lean+n,-3,3);
   }
  }
  for(const side of ['L','R']){
   const other=side==='L'?'R':'L',bk='Blink_'+side,jk='Joy_'+side;
   if(weights.lid>0||offset('blink')>0){
    // Interpolate total closure, then recover the blink channel. Otherwise
    // moving from a wink to a blink briefly reopens the closed eye.
    const baseClose=closure(f,side);
    const shut=clamp(baseClose+sum('lid',e=>closure(e.face,side)-baseClose));
    const amountClosed=mix(shut,1,clamp(offset('blink')));
    const joy=Math.min(out.face[jk],amountClosed);
    out.face[jk]=joy;
    out.face[bk]=joy>.999?0:clamp((amountClosed-joy)/(1-joy));
    out.face['Wide_'+side]*=1-clamp(offset('blink'));
   }
   if(live){
    const baseline=closure(f,side);
    const joy=clamp(Math.max(f[jk],out.face[jk]));
    const amount=Math.max(baseline,joy,closure(out.face,side));
    out.face[jk]=joy;
    out.face[bk]=joy>.999?0:clamp((amount-joy)/(1-joy));
    if(sum('lid',()=>1)>0)out.face['Wide_'+side]*=1-curve(amount,.22,.76);
    const wink=baseline-closure(f,other);
    this.winkTime[side]=wink>.48?this.winkTime[side]+dt:0;
    if(auto)out.detail['ear'+side]-=curve(this.winkTime[side],83,194)*.51*(1-weights.ear);
   }
   const k='ear'+side;
   out.detail[k]=clamp(out.detail[k]*earGain+(side==='L'?earL:earR),-1,1);
  }
  if(sum('mouth',()=>1)>0||weights.tongue>0)out.detail.tongue=clamp(out.detail.tongue)*curve(out.face.Jaw_Open,.09,.4);
  return out;
 }
}
export function portraitFrame(v,seconds){
 const {lean,twist,lift}=v.detail??detail;
 return {seconds,code:'idle',frame:1,body:0,contact:0,variation:0,viewYaw:0,
  view:'waist',shot:{view:'waist',at:1,end:120},face:{...v.face},
  pose:{turn:(v.turn-twist*.62)/.92,nod:(v.nod-lean*.72)/.92,tilt:v.tilt/.92,
   twist:twist/.84,lean:lean/.84,roll:0,reach:0,wrist:0,relax:lift*5.2}}
}
