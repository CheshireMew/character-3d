// V14. All offsets are 24 Hz pose samples, independent of speech rate.
// start/end are shared boundary poses. Handles make each take playable alone.
const keys=[
  ['scanstep','探步察觉','全身',0,84,0,14,37],
  ['lowlook','俯身探看','全身',84,150,13,44,124],
  ['spring','受惊跃起','全身',150,198,44,19,163],
  ['recover','抚胸释然','回应',198,280,20,14,219],
  ['retort','叉腰反问','招牌',280,360,16,20,317],
  ['recoil','惊觉缩手','回应',384,438,0,15,398]
];
export const takes=Object.fromEntries(keys.map(([code,title,kind,start,end,pre,post,hit])=>
  [code,{code,title,kind,start,end,pre,post,fps:24,peak:pre+hit-start+1,frames:end-start+pre+post+1}]));
const sat=x=>Math.max(0,Math.min(1,x));
export const smooth=x=>{x=sat(x);return x*x*(3-2*x)};
export function portion(m,frame){
  const index=frame-m.pre,n=m.end-m.start;
  let u=m.start+Math.max(0,Math.min(n,index)),strength=1;
  if(index<0){
    strength=smooth(frame/m.pre);
    if(m.code==='spring'){u=80+70*frame/m.pre;strength=smooth((u-80)/16)}
  }else if(index>n){
    strength=smooth(1-(index-n)/m.post);
    if(m.code==='lowlook'){u=150-70*(index-n)/m.post;strength=smooth((u-80)/16)}
  }
  return {u,strength}
}
const pulse=(t,c,s)=>Math.exp(-.5*((t-c)/s)**2);
export function reactionFace(t){
  const fade=(a,b,c,d)=>smooth((t-a)/(b-a))*(1-smooth((t-c)/(d-c)));
  const blink=Math.max(...[29,81,276,321,429].map(f=>pulse(t,f,1.28)));
  const relief=fade(199,207,231,244),shock=fade(151,158,172,193)+fade(387,395,400,417);
  const doubt=fade(37,54,73,93),curious=fade(89,117,142,154),shy=fade(258,273,285,302);
  const confident=fade(281,295,345,360),smile=fade(233,254,269,288)+fade(315,336,358,367);
  const close=Math.max(blink,relief*.994);
  const f={Look_X:-.41*doubt+.19*curious-.33*shy+.07*confident,Look_Up:-.18*doubt-.33*curious+.12*shock-.19*shy,Focus:.29*curious+.17*doubt,
    Smile:.175+.34*smile-.36*shock+.12*confident-.13*doubt,Smirk:.08+.41*confident+.12*doubt,
    Jaw_Open:.45*shock+.117*relief,Round:.57*shock+.44*relief};
  for(const side of ['L','R']){
    const r=side==='R'?1:-1;
    f['Blink_'+side]=close;f['Wide_'+side]=.81*shock+.12*doubt;
    f['Arch_'+side]=.41*shock+(.23+.14*r)*doubt+.14*confident;
    f['Brow_'+side]=.71*shock+.17*doubt-.1*curious+.18*confident*r;
    f['Joy_'+side]=.14*smile+.08*relief
  }
  return f
}
export function registerReactions(bank){
  for(const m of Object.values(takes)){
    bank.peaks[m.code]=m.peak;bank.kinds[m.code]=m.kind;
    bank.clips[m.code]=Array.from({length:m.frames},(_,i)=>{
      const {u,strength}=portion(m,i),pose=reactionFace(u);
      return bank.names.map((key,j)=>strength*(pose[key]??0)+(1-strength)*bank.clips.idle[0][j])
    })
  }
}
export function gestureContext(s,history,tone,start){
  // Only a recent, personal reaction may carry into apparent denials.
  const recent=(intent,span)=>{for(let i=history.length-1;i>=0;i--){
    const p=history[i];if(start-p.off>span||['bye','thanks','hello','compare','point','warn'].includes(p.intent))break;
    if(intent.includes(p.intent))return true
  }return false};
  const fear=recent(['fright','ease','bluff'],7);
  const question=/谁(?:说我)?怕|我怕什么|谁(?:说我)?紧张|我哪有(?:怕|紧张)|你说我怕/.test(s);
  if(question||(/才没有|才没(?:怕|有|紧张)|我没(?:有)?(?:怕|被吓|紧张)|一点(?:儿)?也不怕|我才不怕|我只是|只是给.*让/.test(s)&&fear))
    return ['bluff','defiant'];
  if((/^(?:呀[！!。…]|哇呀|啊呀|哎哟|吓了我一跳|吓我一跳|吓死我|吓到我|妈呀|好险[！!])/.test(s)||
    /(?:把我|真是|可)?吓(?:了我|了|我)一跳/.test(s)&&!/(?:没|不会|别|不|差点)/.test(s)||
    /^(?:啊|哎呀)[！!]/.test(s)&&recent(['scan','whisper','inspect'],4))&&
    !/好棒|好耶|太好/.test(s))return ['fright','frightened'];
  if(/^(?:呼[！!。…，~～]|松了口气|总算(?:是)?没事|虚惊一场|好在没事|好险啊|幸好没事|原来没事)/.test(s)||
    (fear&&/^(?:还好|原来|幸好|没事|只不过|其实只是|不过是|只是)/.test(s)))return ['ease','relieved'];
  if(/^(?:让我|我来|我去|咱们|我们)?(?:蹲下|弯下腰|俯下身|低头找|凑近地面)|脚(?:边|下).*(?:找|看|什么|躲|藏|声音|动静)/.test(s))return ['inspect','curious'];
  if(recent(['whisper','inspect'],1.35)&&/让我看|仔细看|藏在哪|别出声|别动|躲在哪/.test(s))return ['continue','secret'];
  if(/(?:什么东西|什么声音|动静|刚才|刚刚).*(?:动了|响了|过去|跑过|闪过|飞过|声音|动静)|^嗯[？?]/.test(s))return ['scan','curious'];
  return null
}
// Short interjections and their responses share one action. Do not give
// presentation data, a tracked fingertip, or a manual edit to the body layer.
const auto={scan:'scanstep',inspect:'lowlook',fright:'recoil',ease:'recover',bluff:'retort'};
const byMood={frightened:'recoil',relieved:'recover',defiant:'retort'};
const spans={scanstep:4.8,lowlook:4.4,spring:3.1,recoil:2.6,recover:4.4,retort:4.6};
export function reactionBeats(perf,base,clauses,opt){
  const fps=perf.fps,limit=base.at(-1).end,out=[];
  if(opt.interaction?.enabled&&opt.interaction.lecture)return out;
  const lines=perf.script.map((ln,i)=>({ln,i,group:[]}));
  for(const c of clauses)lines[c.line].group.push(c);
  const lock=i=>opt.gestures[i]||lines[i].ln.code||base[i].fixed;
  for(let i=0;i<lines.length;){
    const entry=lines[i],cue=entry.group.find(c=>c.manual?byMood[c.mood]:auto[c.intent])??entry.group[0];
    if(!cue){i++;continue}
    const focus=entry.ln.actionAt!=null&&entry.ln.code&&takes[entry.ln.code]&&!opt.gestures[i];
    let code=focus?entry.ln.code:cue.manual?byMood[cue.mood]:auto[cue.intent];
    const next=entry.group[entry.group.indexOf(cue)+1]??lines[i+1]?.group[0];
    if(!code&&cue.intent==='whisper'&&next&&
       (next.intent==='inspect'||next.intent==='continue'&&/让我看|脚边|躲在|藏在/.test(next.text)))code='lowlook';
    if(lock(i)&&!focus||!code){i++;continue}
    let j=i+1;
    const group=[...entry.group];
    const prev=out.at(-1);
    if(code==='recoil'&&prev?.code==='lowlook'&&prev.j===i)code='spring';
    while(j<lines.length&&!lock(j)){
      const c=lines[j].group[0];
      if(!c)break;
      if(focus){group.push(...lines[j].group);j++;continue}
      if(c.manual||lines[j].group.some(x=>x.manual))break;
      const same=auto[c.intent]===code||code==='spring'&&c.intent==='fright'||code==='lowlook'&&c.intent==='inspect';
      if((!same&&!['continue','explain'].includes(c.intent))||c.off-cue.on>spans[code])break;
      group.push(...lines[j].group);j++
    }
    let a=base[i].at-1,b=base[j-1].end;
    if(!focus&&['spring','recoil'].includes(code)){
      const when=Math.round((cue.on-(code==='spring'?.09:.26))*fps);
      if(prev&&prev.j===i&&when>prev.a+fps*1.75&&when<b-1.1*fps&&!opt.interaction?.targets?.length){a=when;prev.b=a}
    }
    if(!focus&&code==='lowlook'&&b-a<1.75*fps){i++;continue}
    if(!focus&&code==='spring'&&b-a<1.1*fps)code='recoil';
    if(!focus&&b-a<fps*(code==='recoil'?.82:1.08)){i++;continue}
    if(a<0||a>=b||b>limit||out.length&&prev.b>a)throw Error('动作起止时间不正确');
    if(opt.interaction?.enabled&&opt.interaction.targets?.some(t=>t.start*fps<b&&t.end*fps>a)){i++;continue}
    if(!focus&&code==='scanstep'&&cue.text==='嗯？'&&!group.some(x=>/动静|什么|过去|飞过|跑过/.test(x.text))){i++;continue}
    out.push({a,b,i,j,group,code,focus});i=j
  }
  return out
}

