import {takes,reactionBeats} from './roles/nyxie/reactions14.mjs';
// Nyxie 11. Time is measured in zero-based frame offsets here, except for
// the public at/end fields. A thought may straddle several subtitle lines.
const clamp=(v,l=0,h=1)=>Math.max(l,Math.min(h,v));
const smooth=x=>{x=clamp(x);return x*x*(3-2*x)};
const choose=(seq,n)=>seq[Math.floor(n*seq.length)];
const set=s=>new Set(s.split(' '));
export const restCodes=set('idle settle sway inhale waitbeat');
const soloOnly=set('walk turn show pivot');
const protectedHand=set('think laugh thanks promise velvet');
const signatures=set('kitten paw laugh velvet lookback');
const central=set('unfold cup conclude narrow balance weave compare paw distance twobeats');
const high=set('hello one spark left right underline stairs kitten lookback');
const right=set('one listen doubt offer glide spark pausepalm no wonder kitten lookback laugh');
const sparse=set('yes no listen softbeat aside pausepalm promise wonder');
const peak={idle:62,hello:32,explain:35,compare:51,left:36,right:36,one:26,listen:34,think:40,doubt:31,yes:17,no:30,laugh:31,paw:34,thanks:39,pivot:44};
const startSide=code=>central.has(code)||restCodes.has(code)?0:right.has(code)?-1:1;
function generator(seed){
  let x=(0x71237713^(seed*7919))>>>0;
  return ()=>{x=(Math.imul(1664525,x)+1013904223)>>>0;return x/4294967296}
}
// Use the same scheduling and phase mapping as a two-beat narration.
export function transitionPair(bank,from,to,fps,variation=0){
  if(from===to||![from,to].every(k=>Object.hasOwn(bank.clips,k)))throw Error('切换需要两个不同的已登记动作 '+from+' / '+to);
  let start=0;
  const moves=[from,to].map(code=>{
    const n=bank.clips[code].length;
    const row={code,at:start+1,end:start+n,beat:start+(bank.peaks[code]??n*.5)-1};
    start+=n;return row
  });
  connect(moves,bank,fps,generator(variation));
  const [a]=moves;
  return {moves,fps,frames:start,code:'transition',kind:a.joinNext?'join':a.out?'blend':'cut'}
}
const words={scan:'lookback listen',inspect:'velvet lookback',fright:'recoil',ease:'recover',bluff:'retort',
  hello:'hello invite',thanks:'thanks promise',bye:'thanks promise',think:'think wonder waitbeat lookback',
  doubt:'doubt wonder listen think',ask:'listen invite wonder doubt think',care:'settle listen promise',
  comfort:'promise yes settle invite',sorrow:'waitbeat settle',deny:'no pausepalm softbeat',
  protest:'no pausepalm doubt',agree:'yes promise softbeat',whisper:'velvet settle invite',
  tease:'lookback kitten doubt invite',laugh:'laugh kitten lookback',notice:'spark listen wonder',
  paw:'paw kitten',cheer:'unfold spark yes cup',compare:'balance compare narrow distance',
  contrast:'weave compare balance',point:'one spark underline detail',warn:'pausepalm one softbeat',
  listen:'listen settle wonder',left:'left',right:'right'
};
// Concrete discourse cues take precedence over generic verbs and punctuation.
const topics=[
  [/先别|等等|先停|手别动|暂停|别着急|慢一点|放下|停下|停一停/,'pausepalm no softbeat'],
  [/一根手指|竖起|食指|一个问题|第一点|首先|记住/,'one spark detail'],
  [/远近|更远|离得远|离你近|远一点|远处|太远|近处|拉开|远一些|距离|伸直/,'distance balance compare'],
  [/一点点|小小|微小|变小|缩小|越小|收窄|小段|只差|细节|稍微|少一点/,'narrow detail softbeat'],
  [/放大|越来越|上升|逐渐|一步步|更高|增大|一层|抬高|升起/,'stairs unfold cup'],
  [/两边|两种|不同|相比|一个是|换一只|两只眼|一只眼|分别|一方面|一边|一高一低/,'balance compare weave'],
  [/第一|第二|第三|两点|一次|下一步|一排|连续|先后|轮流|依次/,'twobeats softbeat one'],
  [/再看|仔细看|对准|看清|指尖|画一条|划过|线条|方向|向前|滑过|溜过去|往前|身后/,'underline glide detail'],
  [/也就是说|所以|总结|答案|总之|最后|原因|来自|归纳|结论|结果|其实/,'conclude weave offer'],
  [/转头|回头|身后|抬头|再猜|是不是|奇怪/,'lookback wonder think'],
  [/试试|不妨|想象|想一想|请你|跟我|小实验|如果|有没有发现/,'invite cup wonder'],
  [/原来|居然|竟然|居然|发现了|好办法|有个名字|明白了/,'spark lookback'],
  [/陪着|告诉你|顺路|放心|我也|心里|相信|约定|我试过/,'promise settle'],
  [/比如|例如|譬如|举个|接着|接下来|换成|那么/,'offer aside weave'],
  [/慢慢|慢吞吞|安静|静静|轻轻|平稳/,'glide settle sway']
];
const hard=set('hello bye thanks deny warn protest care sorrow whisper paw laugh left right');
const lowChoices='settle inhale waitbeat sway idle'.split(' ');
const gestures='offer explain aside glide weave cup softbeat unfold conclude twobeats detail'.split(' ');
const inherit=set('continue agree explain');
const fallback={frightened:'recoil',relieved:'recover',defiant:'retort',sad:'waitbeat settle',warm:'promise offer settle',curious:'invite wonder listen',serious:'softbeat one pausepalm',secret:'velvet settle',cross:'no pausepalm',concern:'settle listen',bright:'cup unfold',ponder:'wonder think',sly:'lookback invite kitten',startled:'spark'};

function leadOf(group){
  let best=null,bestScore=-Infinity;
  for(const c of group){
    const score=c.rank+(c.manual?2.7:0)+(hard.has(c.intent)?2:0)+.35*c.tone.words;
    if(score>bestScore){best=c;bestScore=score}
  }
  return best
}
// Split only at a syllable boundary. Long silences get their own breathing
// room rather than stretching a single accent through the entire silence.
function fragments(clauses,start,end,fps){
  let out=[],cursor=start;
  const emit=(right,c,quiet=false)=>{
    right=clamp(Math.round(right),cursor,end);
    if(right<=cursor)return;
    if(quiet){
      while(right-cursor>7.5*fps){
        const at=cursor+Math.round(4.3*fps);
        out.push({a:cursor,b:at,c,quiet});cursor=at
      }
    }
    out.push({a:cursor,b:right,c,quiet});cursor=right;
  };
  for(const [i,c] of clauses.entries()){
    const before=c.on*fps-cursor;
    if(before>=1.65*fps)emit(c.on*fps-.22*fps,c,true);
    let until=i+1<clauses.length?(c.off+clauses[i+1].on)*fps*.5:end;
    if((clauses[i+1]?.on??end/fps)-c.off>1.8)until=c.off*fps+.23*fps;
    while(until-cursor>6.4*fps){
      const mid=cursor+Math.min(4.1*fps,(until-cursor)/2);
      const beats=c.ranked.filter(b=>b.time*fps>cursor+2.15*fps&&b.time*fps<until-2.05*fps);
      const pick=beats.sort((x,y)=>Math.abs(x.time*fps-mid)-Math.abs(y.time*fps-mid))[0];
      const bound=pick?(pick.time-.066)*fps:mid;
      const stress=c.ranked.find(w=>w.time*fps>=cursor&&w.time*fps<bound)??c.stress;
      emit(bound,{...c,stress})
    }
    emit(until,c.stress.time*fps<cursor?{...c,stress:c.ranked.find(w=>w.time*fps>=cursor)??c.stress}:c)
  }
  if(cursor<end)emit(end,clauses.at(-1),true);
  return out
}
function linesOfThought(frag,fps,rand){
  // Minimise compression of neighbouring hand actions while favouring
  // phrase releases and leaving space for sustained quiet / listening beats.
  const N=frag.length,score=Array(N+1).fill(Infinity),next=[];
  score[N]=0;
  for(let i=N-1;i>=0;i--){
    const a=frag[i],goal=a.quiet?4.9:3.27+rand()*1.39;
    for(let j=i;j<N;j++){
      const b=frag[j],after=frag[j+1],sec=(b.b-a.a)/fps;
      if(j>i&&(sec>6.55||b.quiet!==a.quiet))break;
      const end=(!after||after.c.line!==b.c.line),strong=hard.has(b.c.intent);
      let cost=.22+.4*(sec-goal)**2+(sec<1.95?2.45*(2-sec+.7):0);
      if(!end)cost+=.72-Math.min(.57,b.c.gap);
      if(after?.quiet!==b.quiet||b.c.gap>.59)cost-=.45;
      if(after&&strong&&b.c.intent!==after.c.intent)cost-=.67;
      if(j>i&&a.c.line!==b.c.line&&(hard.has(a.c.intent)||strong))cost+=1.6;
      if(j>i&&a.c.line!==b.c.line&&inherit.has(b.c.intent)&&!strong)cost-=.29;
      if(cost+score[j+1]<score[i]){score[i]=cost+score[j+1];next[i]=j+1}
    }
  }
  const beats=[];
  for(let i=0;i<N;){
    const j=next[i]??i+1;
    beats.push({a:frag[i].a,b:frag[j-1].b,group:frag.slice(i,j).map(o=>o.c),quiet:frag[i].quiet});
    i=j
  }
  return beats
}
function select(beat,prior,fps,rand,bank){
  const {group,quiet,a,b}=beat,lead=leadOf(group),intent=lead.intent;
  const text=group.map(c=>c.text).join('');
  const sec=(b-a)/fps,drive=lead.tone.drive;
  const stressed=group.find(c=>c.manual&&c.auto!==c.mood);
  const topic=topics.find(([re])=>re.test(lead.text))||topics.find(([re])=>re.test(text));
  const directive=/停下|手别动|放下|暂停/.test(text)&&(!hard.has(intent)||intent==='warn');
  const demonstrate=/伸直|变小|缩小/.test(text);
  const personal=/我试过|我也|顺路|陪着你/.test(lead.text);
  const invitation=/一根手指|竖起|伸出手指/.test(text);
  const weigh=/让我猜猜|让我想想/.test(text);
  const affinity=(intent==='ask'||intent==='think'||intent==='doubt')&&!/手指|距离|抬头|位置/.test(lead.text);
  const feature=weigh?'think wonder':invitation?'one spark detail':directive?'pausepalm no softbeat':
    demonstrate?(/伸直/.test(text)?'distance unfold':'narrow detail'):affinity?words[intent]:null;
  const message=stressed?fallback[stressed.mood]||'aside offer':feature||(hard.has(intent)?words[intent]:topic?.[1]||words[intent]||'');
  const preferred=message.split(' ').filter(Boolean);
  const sinceRest=prior.slice().reverse().find(x=>restCodes.has(x.code))?.end??0;
  const allowRest=!hard.has(intent)&&!stressed;
  const easeOff=quiet||sec<1.1||allowRest&&!directive&&!demonstrate&&!personal&&((a-sinceRest)/fps>11.2+rand()*6.8||drive<.32);
  const short=sec<1.75;
  const allowed=quiet?lowChoices:short?['yes','softbeat','inhale','idle']:Array.from(new Set([
    ...preferred,...(allowRest?gestures:[]),...(allowRest||easeOff?lowChoices:[]),
    ...(fallback[lead.mood]||'').split(' ').filter(Boolean),lead.code
  ]));
  const last=prior.at(-1);
  const proposals=[];
  for(const code of allowed){
    if(!bank.clips[code])continue;
    const resting=restCodes.has(code),index=preferred.indexOf(code);
    const recent=prior.findLastIndex(x=>x.code===code),age=recent<0?Infinity:(a-prior[recent].end)/fps;
    const gap=recent<0?Infinity:prior.length-recent;
    const repeats=prior.reduce((sum,m)=>sum+(m.code===code),0);
    const recurringPair=prior.slice(1).some((m,i)=>m.code===code&&prior[i].code===last?.code);
    let score=rand()*1.82+Math.min(1.6,age/24)-repeats*.19;
    if(index>=0)score+=Math.max(1.3,4.3-index*.67);
    if(invitation&&code==='one')score+=14;
    if(weigh&&code==='think')score+=5;
    if(directive&&code==='pausepalm')score+=6;
    if(demonstrate&&index===0)score+=7;
    if(!invitation&&code==='one'&&prior.slice(-6).some(m=>m.code==='one'))score-=4;
    if(code==='promise'&&personal)score+=2.6;
    if((code==='balance'||code==='compare')&&/还是能|还是会|还是要/.test(text))score-=8;
    if(code==='promise'&&/顺路|陪着你/.test(text))score+=3.4;
    if(code==='balance'&&prior.slice(-5).some(m=>['distance','compare','balance'].includes(m.code)))score-=2.4;
    if(code===lead.code&&hard.has(intent))score+=1.5;
    if(code==='left'||code==='right')score+=14;
    if(stressed&&index>=0)score+=3;
    if(!quiet&&lead.mood==='secret'&&code==='velvet')score+=1.8;
    if(resting){
      score+=easeOff?5.55:(a-sinceRest)/fps<6?-5:-.78;
      if(code==='idle')score-=.83
    }else if(easeOff)score-=1.73;
    if(sparse.has(code))score+=(.59-drive)*2.7;
    if(central.has(code)||high.has(code))score+=(drive-.47)*2.9;
    const baseLength=bank.clips[code].length/fps;
    score-=.78*Math.abs(Math.log(sec/baseLength));
    if(baseLength>sec*1.65&&!resting)score-=3.1;
    if(baseLength<sec*.46)score-=2;
    if(last){
      if(last.code===code)score-=80;
      if(resting&&restCodes.has(last.code)&&!quiet)score-=6;
      if(startSide(code)&&startSide(last.code)===startSide(code))score-=1.25;
      if(central.has(last.code)&&central.has(code))score-=1.95;
      if(high.has(last.code)&&high.has(code))score-=1.6;
      if(central.has(code)&&prior.slice(-2).every(m=>central.has(m.code)))score-=2;
      if(recurringPair)score-=2.6
    }
    // Salient cat gestures and full arm silhouettes need a longer refractory
    // period than a small beat. Unambiguous instructions may take priority.
    if(gap<6)score-=(6-gap)*1.96;
    if(age<21)score-=(21-age)*.11;
    if(signatures.has(code)&&prior.some(m=>signatures.has(m.code)&&(a-m.end)<fps*23))score-=7;
    if((code==='paw'||code==='kitten')&&intent!=='paw'&&lead.mood!=='sly')score-=15;
    proposals.push({code,score})
  }
  return proposals.sort((x,y)=>y.score-x.score)[0]?.code||'idle'
}
// Blend only while the feet of an independently played step are home.
// Adjacent authored takes already meet on a shared, possibly low, stance.
const stepping=set('scanstep lowlook spring');
function connect(moves,bank,fps,rand){
  for(let i=0;i<moves.length-1;i++){
    const a=moves[i],b=moves[i+1];
    const l=takes[a.code],r=takes[b.code];
    if(l&&r&&l.end===r.start){a.joinNext=b.joinPrev=true;continue}
    if(a.code===b.code||soloOnly.has(a.code)||soloOnly.has(b.code)||a.fixed||b.fixed)continue;
    const repose=restCodes.has(a.code)||restCodes.has(b.code);
    const room=Math.min((a.end-a.at+1)*.29,(b.end-b.at+1)*.29);
    const steppingAcross=stepping.has(a.code)||stepping.has(b.code);
    const size=Math.min(room,fps*(steppingAcross?.16+rand()*.035:(repose?.59:.425)+rand()*.195));
    if(size<2)continue;
    a.out=b.in=size
  }
  for(const m of moves){
    const n=bank.clips[m.code].length-1;
    const planted=stepping.has(m.code);
    const first=m.at-1+(m.in?(planted?m.in-.5:-m.in):0);
    const last=m.end-1+(m.out?(planted?.5-m.out:m.out):0);
    const take=takes[m.code];
    if(take){
      const from=m.joinPrev?take.pre:0,to=m.joinNext||m===moves.at(-1)&&m.code==='retort'?n-take.post:n;
      const center=(take.peak-1-from)/(to-from);
      const target=m.scored||m.joinPrev||m.joinNext||m.code==='spring'||m.code==='lowlook'?center:
        clamp((m.beat-first)/(last-first),Math.max(.2,center-.09),Math.min(.8,center+.09));
      m.curve={from,to,first,last,center,target};m.strike=(first+target*(last-first))/fps;
      continue
    }
    const contact=protectedHand.has(m.code);
    const cut=(contact?.052:restCodes.has(m.code)?.083:.102)+.046*rand();
    // Let the farewell land. Keep the palm on the brooch through the
    // final breath instead of rushing through the return-to-home keys.
    const ending=m===moves.at(-1)&&m.code==='promise'&&!m.fixed;
    const from=m.in?n*cut:0,to=ending?n*.58:m.out?n*(1-cut):n;
    // The hand is already rising as it takes over. A mild time warp places
    // the stroke on the syllable without abrupt changes to playback speed.
    const center=clamp(((bank.peaks[m.code]??peak[m.code]??n*.5)-1-from)/(to-from),.23,.77);
    const speed=(to-from)/Math.max(1,last-first);
    const margin=clamp(.81*(1.74/speed-1),0,.6);
    const lo=Math.max(.19,center-.19,center/(1+margin)),hi=Math.min(.81,center+.19,1-(1-center)/(1+margin));
    const target=m.fixed?center:ending?clamp((m.beat-first)/(last-first),.66,.80):clamp((m.beat-first)/Math.max(1,last-first),lo,hi);
    const quiet=restCodes.has(m.code);
    m.curve={from,to,first,last,center,ending,target:quiet?clamp(.45+.135*rand(),lo,hi):target};
    m.strike=(first+m.curve.target*(last-first))/fps
  }
  return moves
}
export function planMotion(perf,base,clauses,bank,options){
  const {fps,script}=perf;
  const rand=generator(options.variation+clauses.length*11+Math.round(clauses[0].on*100));
  const moves=[];
  function emit(block){
    const {group,a,b,forced}=block;
    const lead=leadOf(group);
    let code=forced||select(block,moves,fps,rand,bank);
    const schedule=options.interaction;
    if(!forced&&schedule?.enabled&&schedule.lecture){
      const showing=schedule.targets.filter(t=>t.auto&&t.end*fps>a&&t.start*fps<b);
      const point=showing.some(t=>t.mode==='point');
      if(showing.length){
        // Reserve the gesturing shoulder and keep the other hand quiet.
        // Allow the coat and idle motion to breathe between data points.
        const quiet=point?['inhale','settle','sway','waitbeat','idle']:['explain','aside','softbeat','settle','waitbeat'];
        const choices=quiet.filter(k=>!moves.slice(-3).some(m=>m.code===k));
        code=choose(choices.length?choices:quiet.filter(k=>moves.at(-1)?.code!==k),rand())
      }
    }
    const fixed=!!forced&&!block.pinned;
    if(!bank.clips[code])throw Error('未知动作 '+code);
    const possible=group.flatMap(c=>c.ranked).filter(k=>k.time*fps>=a&&k.time*fps<b);
    const aim=lead.stress.time*fps;
    const cueRE={one:/手指|第一|首先|记住/,pausepalm:/停|等|放下|别动/,promise:/陪|顺路|放心|我试过/,distance:/远|近|距离|伸直/,detail:/一点|细节|指尖/,underline:/方向|条|对准|指尖|滑|溜|走/,glide:/慢慢|线|走|退/,narrow:/变小|一点|一小/,thanks:/安|再见|谢谢/,paw:/猫|爪|肉垫/,twobeats:/一次|第二|依次/,lookback:/回头|抬头|转头|奇怪/}[code];
    const highlight=cueRE&&group.find(c=>cueRE.test(c.text));
    let target=highlight?.stress.time*fps;
    if(highlight){
      const word=highlight.word+highlight.text.slice(0,highlight.text.search(cueRE)).replace(/[^\u3400-\u9fff]/g,'').length;
      target=(highlight.ranked.find(b=>b.index===word)?.time??highlight.stress.time)*fps
    }
    let beat=block.quiet?(a+b)*.5:possible.length&&(!Number.isFinite(aim)||aim<a||aim>=b)?
      possible.sort((x,y)=>y.force-x.force)[0].time*fps:aim;
    const ideal=a+(b-a)*.5;
    if(target>=a&&target<b)beat=target;
    else if(possible.length&&Math.abs(beat-ideal)>.38*(b-a)&&!hard.has(lead.intent)){
      const value=w=>w.force-.86*Math.abs(w.time*fps-ideal)/(b-a);
      beat=possible.sort((x,y)=>value(y)-value(x))[0].time*fps
    }
    moves.push({code,at:a+1,end:b,lead:lead.id,beat,fixed,quiet:block.quiet||false})
  }
  let pending=[],first=0;
  function flush(end){
    if(!pending.length)return;
    const cells=fragments(pending,first,end,fps);
    for(const block of linesOfThought(cells,fps,rand))emit(block);
    pending=[]
  }
  const accents=reactionBeats(perf,base,clauses,options);
  let skip=0;
  for(const [i,original] of base.entries()){
    if(i<skip)continue;
    const bump=accents.find(b=>b.i===i);
    if(bump){
      flush(bump.a);
      emit({...bump,forced:bump.code,pinned:true});
      moves.at(-1).scored=bump.focus;
      first=bump.b;skip=bump.j;continue
    }
    const list=clauses.filter(c=>c.line===i),a=original.at-1,b=original.end;
    const forced=options.gestures[i]||script[i].code||(original.fixed?original.code:null);
    if(forced){
      flush(a);emit({a,b,group:list,forced,pinned:!!options.gestures[i]});first=b
    }else pending.push(...list)
  }
  flush(base.at(-1).end);
  return connect(moves,bank,fps,rand)
}
function at(m,x){
  const {from,to,first,last,center,target,ending}=m.curve;
  let pos=clamp((x-first)/Math.max(1,last-first));
  if(ending&&pos>.8){const t=(pos-.8)*5;pos=.8+.2*(t+t*t*(1-t))}
  const q=pos<target?pos/target:(1-pos)/(1-target);
  const curve=q<.8?q/.9:1-(1-q)**2/.36;
  const u=from+(to-from)*clamp(pos+(center-target)*curve);
  return {code:m.code,body:u}
}
export function between(moves,i,offset){
  let a=moves[i],b,mid;
  if(a.in&&offset<a.at-1.5+a.in){b=a;a=moves[i-1];mid=a.end-.5}
  else if(a.out&&offset>=a.end-.5-a.out){b=moves[i+1];mid=a.end-.5}
  if(!b)return {a:at(a,offset),r:0};
  const r=smooth(.5+(offset-mid)/(2*a.out));
  return {a:at(a,offset),b:at(b,offset),r}
}

// When the user has not supplied any camera keys, let a shot cover a
// complete idea. Explicit views, anchored layouts and V08 shots are retained.
export function holdShots(perf,original,moves,variation){
  const {fps,script}=perf;
  if(script.length<7||original.length!==script.length||script.some(c=>['view','anchor','yaw','push'].some(k=>k in c)))return original;
  const rand=generator(1881+variation),shots=[];
  const total=original.at(-1).end;
  let i=0,side=1;
  const wide=set('underline left right balance hello unfold compare explain stairs distance paw');
  while(i<original.length){
    const at=original[i].at;
    let j=i;
    const sec=6.8+rand()*4.4;
    while(j<original.length-1&&original[j].end-at<sec*fps)j++;
    if(total-original[j].end<fps*4.05)j=original.length-1;
    const end=original[j].end;
    const actions=moves.filter(m=>m.at<=end&&m.end>=at).map(m=>m.code);
    const hand=actions.some(c=>wide.has(c));
    let view=hand?'waist':actions.every(c=>restCodes.has(c)||['listen','wonder','think'].includes(c))?'close':'host';
    if(shots.length>1&&shots.at(-1).view===view&&shots.at(-2).view===view)view=view==='waist'?'host':'waist';
    if(j===original.length-1&&actions.at(-1)==='promise')view='host';
    const yaw=!i||end===total?0:side*(3+Math.floor(rand()*5));
    shots.push({at,end,view,yaw,anchor:.5,push:rand()<.45?.032:0});side*=-1;i=j+1
  }
  return shots
}
export function idlePlan(bank,seconds=300,variation=0){
  const fps=24,rand=generator(4567+variation),moves=[];
  let at=0;
  const total=Math.round(seconds*fps);
  while(at<total){
    const options=lowChoices.filter(c=>!moves.slice(-2).some(m=>m.code===c));
    const unused=options.filter(c=>!moves.slice(-10).some((m,i,trail)=>i&&trail[i-1].code===moves.at(-1)?.code&&m.code===c));
    const code=choose(unused.length?unused:options,rand()),length=bank.clips[code].length;
    let end=Math.min(total,at+Math.floor(length*(.93+.43*rand())));
    if(total-end<fps*2.85)end=total;
    moves.push({at:at+1,end,code,quiet:true,beat:(at+end)*.5});at=end
  }
  return connect(moves,bank,fps,rand)
}

