import {gestureContext} from './roles/nyxie/reactions14.mjs';
import {interaction} from './interaction.mjs';
// Separate conversational intent (what to do) from affect (how to play it).
// Clause IDs are line index . first syllable index, independent of frame rate.
export const moods={calm:'平静',curious:'好奇',ponder:'思索',sly:'俏皮',bright:'欣喜',startled:'惊讶',secret:'耳语',warm:'温柔',concern:'关切',sad:'低落',serious:'认真',cross:'轻恼',frightened:'受惊',relieved:'释然',defiant:'嘴硬'};
const clip=(v,a=0,b=1)=>Math.min(b,Math.max(a,v));
const avg=(list,alt=0)=>list.length?list.reduce((a,b)=>a+b,0)/list.length:alt;
const round=n=>Math.round(n*1000)/1000;
const known=(dict,key)=>Object.hasOwn(dict,key);
export function hasPendingDirection(options,saved){
  if(saved==null)return false;
  try{return JSON.stringify(settings(options))!==saved}
  catch{return true}
}
export function settings({acting=1,emotions={},flow=true,variation=0,gestures={},interaction:screen}={}){
  if(!Number.isFinite(acting)||acting<0||acting>1.5)throw Error('表演幅度范围为 0 到 1.5');
  if(!emotions||typeof emotions!=='object'||Array.isArray(emotions))throw Error('请按分句编号指定情绪');
  for(const [id,value] of Object.entries(emotions)){
    if(!/^\d+\.\d+$/.test(id)||!known(moods,value))throw Error('检查分句编号或情绪 '+id+' '+value)
  }
  if(!Number.isInteger(variation)||variation<0||variation>999999)throw Error('动作版本应在 0 至 999999 之间');
  if(!gestures||typeof gestures!=='object'||Array.isArray(gestures))throw Error('请按句号指定动作');
  for(const [i,code] of Object.entries(gestures)){
    if(!/^(0|[1-9]\d*)$/.test(i)||typeof code!=='string'||!/^[a-z]+$/.test(code))throw Error('检查动作编号 '+code)
  }
  return {acting,emotions,flow:flow!==false,variation,gestures,interaction:interaction(screen)}
}

function intention(s,previous,tone){
  // A negative imperative often comforts the listener. Test it before the
  // embedded affect word or question particle. Narrow scope at conjunctions.
  const has=re=>re.test(s);
  if(has(/别(?:再|太)?(?:不开心|不高兴|不快乐|难受)|不要(?:再|太)?(?:不开心|难过)|不是不(?:高兴|开心)|别(?:再|太|那么|这么)?(?:害怕|怕|担心|紧张|着急|急|难过|伤心|哭|慌|自责|生气|失望)|不用(?:怕|担心|紧张|着急)|不要(?:担心|怕|着急|难过|紧张|哭)|放心|没关系|没事的|没事[啦呀哦]|慢慢来|没什么大不了|陪(?:着)?你|我在呢|抱抱|辛苦了|我懂|不怪你/))return ['comfort','warm'];
  if(has(/(?:不|没有|没|别|不要|不许|不能)(?:会|是|想|要|敢|准|能|再|在|真的|该|去){0,3}(?:嘲笑|取笑|笑|逗|怪你|生气|讨厌|恨你|开玩笑)/))
    return has(/不许|不要|别笑|开玩笑/)?['warn','serious']:['deny','warm'];
  if(has(/再见|拜拜|下次见|晚安|回头见|好梦|明天见|再会/))return ['bye','warm'];
  if(has(/谢谢|感谢|多亏|感激/))return ['thanks','warm'];
  if(has(/不太顺利|不顺心|不舒服|怎么了|发生什么|不开心|不高兴|不太好|心情不好|不快乐|伤心|难过|失落|累了|好累|糟糕|遗憾|想哭|孤单|害怕|担心|失望|抱歉|对不起|可惜|失败了|好痛|心疼|沮丧/))
    return has(/你|[?？]|不太顺利|担心|心疼/)?['care','concern']:['sorrow','sad'];
  if(has(/不许|小心|别忘|警惕|当心|千万|危险|风险|务必|不能忽视|严重|警告|停下|注意安全/))return ['warn','serious'];
  if(has(/生气|真烦|别闹|可恶|气死|讨厌|过分|坏蛋|哼[！。]/))return ['protest','cross'];
  if(has(/嘘|悄悄|偷偷|秘密|保密|靠近|凑近|小声|只告诉|轻一点|别告诉/))return ['whisper','secret'];
  if(has(/猫爪|肉垫|小爪|爪子|伸爪|喵|猫咪的手/))return ['paw','sly'];
  if(has(/指向左|看左|左边|左侧/)&&!has(/右/))return ['left','calm'];
  if(has(/指向右|看右|右边|右侧/)&&!has(/左/))return ['right','calm'];
  if(has(/两种|比较|相比|区别|哪个|还是|一边|一方面|相反|对比|两边/)&&!has(/怎么还是/))return ['compare','ponder'];
  if(has(/注意|记住|最重要|一定要|关键|重点|首先|第一|唯一|核心|尤其|仔细看/))return ['point','serious'];
  if(has(/^(?:不对|等等|慢着|不是|不行|不可以|不一定|不能|不要|别急着)|才没有|并非|并不|错了/))return ['deny','serious'];
  if(has(/^(?:你们好|你好[呀啊！。，]|嗨|大家好|早安|早上好|晚上好|欢迎|哈喽|我是夜希)|打招呼/))return ['hello','bright'];
  if(has(/笑死|好好笑|哈哈|嘿嘿|嘻嘻|笑了|好笑|逗你|开玩笑|笑出|忍不住笑/))return ['laugh','bright'];
  if(has(/猜中了|被你发现|被我发现|小笨|才不告诉|你以为|魔法|逗你的|骗你的|才怪|上当|眨眨眼/))return ['tease','sly'];
  if(has(/^(?:咦|哇|诶|啊[！?？]|哎呀)|居然|竟然|想不到|没想到|天哪|天啊|原来如此/))return ['notice','startled'];
  if(has(/太好了|好棒|厉害|开心|高兴|喜欢|好耶|好消息|恭喜|成功了|好可爱|真棒|做到了|终于/))return ['cheer','bright'];
  if(has(/想想|想一想|让我想|我想想|猜|^嗯[……，。]|思考|想过|想知道|或许|也许|到底/))return ['think','ponder'];
  if(has(/难道|真的[吗嘛么？]|不信|怎么可能|确定吗|不会吧|对吗/))return ['doubt','curious'];
  if(has(/[?？]|为什么|怎么|多少|什么|哪里|是不是|有没有|知道吗|好不好|听见|听到吗/))return ['ask','curious'];
  if(has(/^(?:没错|对的|好呀|好啊|可以|当然|确实|对[，。！]|是的|没问题|没错|嗯嗯|好啦|好吧)/))return ['agree','warm'];
  if(has(/你听|听听|听你|等你|请说/))return ['listen','curious'];
  if(has(/因为|所以|看[，、]|比如|来说|举个|原因|也就是|换句话|结果|其实|答案|接下来|最后|来看|方法/))return ['explain','calm'];
  if(has(/^(?:但|不过|然而|可是|尽管|反过来)/))return ['contrast','serious'];
  if(previous&&previous.gap<.72&&!/[。！？?!]$/.test(previous.text)&&
    ['comfort','whisper','care','sorrow','protest','think','tease','warn','bye'].includes(previous.intent))return ['continue',previous.mood];
  if(tone.energy>.37&&tone.note>.24&&has(/[!！]/))return ['cheer','bright'];
  if(tone.rise>.45&&tone.note>.1&&tone.words>2)return ['ask','curious'];
  return ['explain','calm']
}
const verbs={scan:'察觉动静',inspect:'俯身探看',fright:'受惊',ease:'松口气',bluff:'逞强',
  comfort:'安慰',deny:'否认',care:'关心',sorrow:'倾诉',bye:'道别',thanks:'致谢',warn:'提醒',protest:'抗议',whisper:'轻声说',
  paw:'探爪',left:'示意左侧',right:'示意右侧',compare:'比较',point:'强调',hello:'招呼',laugh:'窃笑',
  tease:'打趣',notice:'察觉',cheer:'赞许',think:'思考',doubt:'反问',ask:'询问',agree:'肯定',listen:'倾听',
  explain:'讲解',contrast:'转折',continue:'承接'
};
const gesture={scan:'lookback',inspect:'velvet',fright:'recoil',ease:'recover',bluff:'retort',
  comfort:'yes',deny:'no',care:'listen',sorrow:'idle',bye:'thanks',thanks:'thanks',warn:'one',protest:'no',whisper:'listen',
  paw:'paw',left:'left',right:'right',compare:'compare',point:'one',hello:'hello',laugh:'laugh',tease:'doubt',
  notice:'listen',cheer:'yes',think:'think',doubt:'doubt',ask:'listen',agree:'yes',listen:'listen',explain:'explain',contrast:'compare',continue:'idle'
};
const fromMood={frightened:'recoil',relieved:'recover',defiant:'retort',calm:'explain',warm:'yes',concern:'listen',sad:'idle',serious:'one',cross:'no',secret:'listen',sly:'doubt',bright:'yes',ponder:'think',curious:'listen',startled:'listen'};
const priority={scan:7,inspect:9,fright:12,ease:10,bluff:11,paw:12,left:11,right:11,point:9,compare:9,hello:9,bye:9,thanks:8,deny:8,protest:8,think:7,warn:7,tease:6,laugh:8,cheer:5,doubt:6,whisper:5,ask:5,care:5,comfort:5,listen:5,sorrow:5,explain:3,notice:4,agree:3,contrast:4,continue:0};
const peaks={hello:32,explain:35,compare:51,left:36,right:36,one:26,listen:34,think:40,doubt:31,yes:17,no:30,laugh:31,paw:34,thanks:39,pivot:44};
const ends=/[，、：；。…！？，,.:;?!]/;
function pieces(line,timing,voice){
  const tokens=[];let i=0;
  for(const ch of line.text){
    if(/[\u3400-\u9fff]/.test(ch)&&timing[i]){
      tokens.push({...timing[i],...voice?.[i],idx:i,text:ch});i++
    }else if(tokens.length)tokens.at(-1).text+=ch
  }
  if(!tokens.length)throw Error('需要中文台词的发音时间');
  const parts=[];let start=0;
  for(let j=0;j<tokens.length;j++){
    const a=tokens[j],b=tokens[j+1];
    a.at??=a.t;a.power??=0;a.note??=0;a.rise??=0;a.gap??=b?Math.max(0,b.on-a.off):0;
    const right=tokens.slice(j+1,j+5).map(w=>w.char).join('');
    const turn=j-start>=1&&/^(?:但[是我你]|可是|不过|然而|其实|别担心|没关系|反而|只不过)/.test(right);
    const pause=a.gap>=.36&&j-start>=1&&tokens.length-j>=3;
    if(!b||ends.test(a.text)||turn||pause){parts.push(tokens.slice(start,j+1));start=j+1}
  }
  return parts
}
function describe(words){
  const first=words[0],last=words.at(-1),on=first.on,off=last.off;
  const voiced=words.filter(w=>w.voiced),tail=voiced.at(-1);
  const note=avg(voiced.map(w=>w.note)),energy=avg(words.map(w=>w.power));
  // Avoid treating an isolated Mandarin lexical tone as the sentence melody.
  const trend=tail?clip(.54*tail.rise+.46*(tail.note-avg(voiced.slice(-4,-1).map(w=>w.note),tail.note)),-1,1):0;
  const rate=words.length/Math.max(.2,off-on),tempo=clip((rate-5)/3,-1,1);
  const drive=clip(.53+.28*energy+.13*note+.11*tempo+.09*Math.abs(trend),.14,1);
  const tone={energy:round(energy),note:round(note),rise:round(trend),tempo:round(tempo),drive:round(drive),words:words.length};
  const phrase=words.map(w=>w.text).join('');
  const ranked=words.map((w,j)=>{
    const local=words.slice(j,j+3).map(x=>x.char).join('');
    const mark=/^(?:重点|关键|注意|最|第一|重要|真的|竟然|猫爪|秘密|好棒|不许|放心|晚安|猜|陪|别|没事|没关系|左边|右边|肉垫|一定)/.test(local);
    const weak=/[的了着过们吗呢嘛吧呀是我你个和啊哦]/.test(w.char);
    const weight=.32*w.power+.16*Math.abs(w.note-note)+.12*Math.abs(w.rise)+.17*clip((w.off-w.on-.09)/.24)+
      .1*(j===words.length-1&&words.length>2)+.41*mark-.23*weak;
    return {time:w.at,char:w.char,score:round(weight),index:w.idx,force:round(clip(.43+.53*weight+.16*energy,.1,1)),note:w.note,rise:w.rise}
  }).sort((a,b)=>b.score-a.score);
  return {on,off,text:phrase,tone,gap:last.gap,word:first.idx,stress:ranked[0],ranked}
}
export function readClauses(perf,options={}){
  const {emotions}=settings(options),result=[];
  for(const [line,ln] of perf.script.entries()){
    const list=pieces(ln,perf.timing[line],perf.prosody?.syllables[line]);
    for(const piece of list){
      const c=describe(piece);
      const prev=result.at(-1);
      if(prev)prev.gap=round(Math.max(prev.gap,c.on-prev.off,0));
      const id=line+'.'+c.word;
      const [intent,auto]=gestureContext(c.text,result,c.tone,c.on)??intention(c.text,prev,c.tone);
      const mood=emotions[id]??ln.emotion??auto;
      if(!known(moods,mood))throw Error('未知情绪 '+mood);
      const hint=ln.emphasis;
      if(hint!=null&&piece.some(x=>x.idx===hint-1))c.stress=c.ranked.find(b=>b.index===hint-1);
      const code=mood!==auto?fromMood[mood]:gesture[intent];
      result.push({...c,id,line,index:result.length,intent,meaning:verbs[intent],auto,mood,code,manual:emotions[id]!=null||ln.emotion!=null,
        rank:(priority[intent]??0)+c.tone.drive+.09*Math.min(6,c.tone.words)+(c.stress.index===hint-1?2:0)})
    }
  }
  for(const key of Object.keys(emotions))if(!result.some(c=>c.id===key))throw Error('找不到分句 '+key);
  return result
}

function selectClip(group,seconds,prev){
  const lead=group.reduce((best,c)=>c.rank>best.rank?c:best);
  let code=lead.code;
  if(code===prev&&code!=='idle'){
    const alt={think:'doubt',listen:'idle',doubt:'listen',explain:'idle',yes:'idle',paw:'yes',hello:'yes',thanks:'yes',one:'explain',laugh:'yes',compare:'explain',no:'idle'};
    code=alt[code]||code
  }
  // A half-second interjection gets the face and a small impulse, never a
  // whole 3-second arm flourish compressed into a handful of frames.
  if(seconds<1.02)code='idle';
  else if(seconds<1.5&&!['yes','idle'].includes(code))code=['warm','bright'].includes(lead.mood)?'yes':'idle';
  else if(seconds<1.81&&['compare','hello','paw','think','thanks','explain','laugh'].includes(code))code=['warm','bright'].includes(lead.mood)?'yes':'listen';
  return {code,lead}
}
export function choreograph(perf,base,clauses,library){
  const fps=perf.fps,result=[],groups=perf.script.map(()=>[]);
  for(const c of clauses)groups[c.line].push(c);
  function emit(start,end,list,locked){
    const sec=(end-start)/fps,{code,lead}=selectClip(list,sec,result.at(-1)?.code);
    const key=locked??code;
    if(!known(library.clips,key))throw Error('找不到动作 '+key);
    const length=library.clips[key].length;
    const center=((peaks[key]??(length*.5))-1)/(length-1);
    const peak=lead.stress.time*fps;
    const ratio=(length-1)/Math.max(1,end-start-1);
    // Bound speed on both sides of the accent, including the quicker recovery.
    const free=.91*Math.max(0,1.94/ratio-1);
    const lo=Math.max(.22,center-.16,center/(1+free)),hi=Math.min(.78,center+.16,1-(1-center)/(1+free));
    const target=clip((peak-start)/Math.max(1,end-start-1),lo,hi);
    result.push({at:start+1,end,code:key,target,center,lead:lead.id,warp:peaks[key]!=null&&!locked,locked:!!locked,fixed:!!locked&&locked!=='idle'})
  }
  // A continuous take (V08 show) already has timed simultaneous gestures.
  // Preserve its original frame grid and every deliberately keyed clip.
  const sequence=perf.template.action==='sequence'&&base.length===groups.length;
  if(!sequence)return base.map(m=>({...m,locked:true,fixed:true}));
  for(const [i,move] of base.entries()){
    const ln=perf.script[i],list=groups[i],end=move.end;
    let at=move.at-1;
    if(ln.code||move.fixed){emit(at,end,list,move.code);result.at(-1).fixed=true;continue}
    const cut=k=>Math.round(fps*(list[k-1].off+list[k].on)*.5);
    let first=0;
    for(let k=1;k<list.length;k++){
      const mid=cut(k),a=list[k-1],b=list[k];
      const spans=Math.min(mid-at,end-mid)/fps;
      if(spans>=1.86&&b.intent!=='continue'&&
         (b.mood!==a.mood||b.code!==a.code||a.gap>.5||end-at>fps*5)){
        emit(at,mid,list.slice(first,k));at=mid;first=k
      }
    }
    const group=list.slice(first),chosen=selectClip(group,(end-at)/fps,result.at(-1)?.code);
    const lead=chosen.lead;
    if(group.length>1&&lead!==group[0]&&['paw','hello','laugh','one','thanks','think','left','right'].includes(chosen.code)){
      // Leave room for an earlier aside. Hold a resting pose until the arm
      // can reach the actual word without racing through the second half.
      const mid=Math.round(Math.min(lead.on*fps-.31*fps,end-2.13*fps));
      if(mid>at+.86*fps&&lead.stress.time*fps>at+.69*(end-at)){
        emit(at,mid,group.slice(0,group.indexOf(lead)),'idle');
        at=mid
      }
    }
    emit(at,end,group)
  }
  return result
}
export function gestureTime(move,progress,amount){
  if(move.code==='idle'&&amount>0&&!move.fixed&&move.end-move.at<92){
    // One quiet inhale and return. Never squeeze five seconds of breathing,
    // side glances and blinks into a short aside.
    return Math.sin(progress*Math.PI)**2*(move.end-move.at)/(119*Math.PI)
  }
  if(!move.warp)return progress;
  // Smooth monotone shift with fixed endpoints. No discontinuity in velocity
  // at the stress; the original anticipation and recovery remain intact.
  const {center,target}=move;
  const t=progress<target?progress/target:(1-progress)/(1-target);
  const curve=t<.82?t/.91:1-(1-t)**2/(2*.18*.91);
  return clip(progress+(center-target)*curve*Math.min(1,amount))
}

