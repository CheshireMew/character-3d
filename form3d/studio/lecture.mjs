// All times resolve to recorded syllables, not text length. No case-specific
// script, page number, or hand-authored timing goes into the director.
import {readClauses,settings} from './direction.mjs';
import {screenPoint,round} from './charts13.mjs';
import {clamp,buildInteraction} from './interaction.mjs';

const digits='零一二三四五六七八九';
const spoken=s=>String(s??'').replace(/[0-9]/g,d=>digits[+d]).replace(/星期|礼拜/g,'周')
  .replace(/[〇○]/g,'零').replace(/两/g,'二').replace(/[^\u3400-\u9fff]/gu,'');
const clean=s=>String(s).replace(/[〇○]/g,'零').replace(/两/g,'二').replace(/[^\u3400-\u9fff]/gu,'');
const units={十:10,百:100,千:1000,万:1e4,亿:1e8};
function number(s){
  const neg=s.startsWith('负')?-1:1;
  const [part,decimal='']=s.replace(/^负/,'').split('点');
  let value=0,group=0,digit=0;
  for(const char of part){
    if(char in units){
      const multiple=units[char];
      if(multiple>=1e4){value+=(group+digit||1)*multiple;digit=group=0}
      else{group+=(digit||1)*multiple;digit=0}
    }else digit=digit*10+digits.indexOf(char)
  }
  return neg*(value+group+digit+Number('0.'+[...decimal].map(a=>digits.indexOf(a)).join('')))
}
function quantities(source,unit,known=[]){
  const list=[];
  // Keep a punctuation boundary between a category ending in a digit and
  // the following quantity, e.g. 周一，十七分钟.
  const raw=String(source).replace(/[〇○]/g,'零').replace(/两/g,'二')
    .replace(/[^\u3400-\u9fff]/g,' ')
    .replace(/(周|星期|礼拜)([一二三四五六日天])(?=[零一二三四五六七八九十百千万亿])/g,'$1$2 ');
  const s=clean(raw);
  for(const m of raw.matchAll(/(百分之)?(负?[零一二三四五六七八九十百千万亿]+(?:点[零一二三四五六七八九]+)?)/gu)){
    const j=clean(raw.slice(0,m.index)).length,end=j+m[0].length;
    if(/(周|星期|礼拜|第)$/.test(raw.slice(0,m.index)))continue;
    const suffix=s.slice(end),actual=m[1]?'%':known.find(k=>k&&suffix.startsWith(k));
    const hasUnit=!!unit&&(unit==='%'?!!m[1]:suffix.startsWith(unit))&&(!actual||actual===unit);
    const wrongUnit=!!unit&&!!actual&&unit!==actual;
    if(!hasUnit&&!m[1]&&/^(张|幅|页图|号图|种|次看|个|道|本书|下|样|定|[年月日])/.test(suffix))continue;
    const delta=/(多|少|多读了|多了|少了|相差|差了|增加了|减少了|相差了|高出|低了|提高了|下降了|翻了|降低了)$/.test(s.slice(0,j));
    list.push({j,end:end+(hasUnit&&unit!=='%'?unit.length:0),value:number(m[2]),hasUnit,wrongUnit,delta})
  }
  return list
}
const guide=/看图|看这|看第|再看|看看|先看|看向|这张|这幅|换一|换到|下一张|图里|图上|图中|注意|对比|看看|切换|回到|对照/;
const bridge=/相比|比较|反[而倒]|所以|也就是说|因此|说明|相差|合计|一共|关键|这就是|意味着|少了|区别|结论/;
const audience=/你猜|猜一猜|猜猜|猜到|猜对|猜到了|怎么回事|你觉得|对吧|对吗|真的是|为什么|好奇|有没有想过/;
const titleWords=p=>[p.title,...(p.aliases??[])].map(clean).filter(s=>s.length>1);
function spellings(o){
  const out=new Set();
  for(const s of [o.label,...(o.aliases??[])]){
    const k=spoken(s);
    if(k)out.add(k);
    if(k.startsWith('周')){out.add('星期'+k.slice(1));out.add('礼拜'+k.slice(1))}
    if(/^\d{2}(?:月|日|号|年)$/.test(s)&&+s.slice(0,2)>=10){
      const n=+s.slice(0,2);
      out.add((n<20?'':digits[Math.floor(n/10)])+'十'+(n%10?digits[n%10]:'')+s.slice(-1))
    }
  }
  return [...out]
}
function namedPage(s,list){
  const m=s.match(/第([一二三四五六七八九十]+)(?:张|幅|个|页)(?:图|表)?/);
  return m&&number(m[1])<=list.length?number(m[1])-1:null
}
function match(page,line){
  const {s}=line,unit=clean(page.unit)||page.unit;
  const txt=titleWords(page).filter(k=>s.includes(k)).sort((a,b)=>b.length-a.length)[0];
  const title=txt?{j:s.indexOf(txt),end:s.indexOf(txt)+txt.length}:null;
  const numeric=quantities(line.text,unit,line.units).filter(o=>!o.delta),found=[],notes=[],marks=page.marks;
  for(const [i,m] of marks.entries()){
    if(/^[\d.,%+-]+$/.test(m.label))continue;
    const variants=spellings(m).filter(k=>k.length>=2||s===k||s.includes(k+'是')||s.includes(k+'有')||s.includes(k+'为'));
    for(const k of variants){
      const j=s.indexOf(k);
      if(j<0||title&&j>=title.j&&j+k.length<=title.end)continue;
      if(/[零一二三四五六七八九十]$/.test(k)&&/^[零一二三四五六七八九十]/.test(s.slice(j+k.length))&&k.length>2)continue;
      found.push({i,j,end:j+k.length,k})
    }
  }
  // Prefer "十月" over "月". Identical names survive until the local
  // number has disambiguated a column or a repeated category.
  found.sort((a,b)=>a.j-b.j||b.end-a.end);
  const groups=[];
  for(const x of found){
    const g=groups.at(-1);
    if(!g||x.j>=g.end)groups.push({...x,ids:[x.i]});
    else if(x.j===g.j&&x.end===g.end&&!g.ids.includes(x.i))g.ids.push(x.i)
  }
  const hits=[];
  function add(i,j,end,focus,kind,score){
    const mark=marks[i];
    if((mark.score??1)<.79){notes.push('识别不清 '+mark.label);return}
    if(!hits.some(h=>h.i===i&&Math.abs(h.j-j)<3))hits.push({i,j,end,focus,kind,score})
  }
  for(const [n,g] of groups.entries()){
    const nums=numeric.filter(o=>o.j>=g.end&&o.end<=(groups[n+1]?.j??s.length)&&o.j-g.end<=13);
    const q=nums.find(o=>o.hasUnit)??nums[0];
    let candidates=g.ids;
    if(q){
      const exact=candidates.filter(i=>!q.wrongUnit&&marks[i].value===q.value);
      if(exact.length)candidates=exact;
      else if(candidates.every(i=>marks[i].value!=null)){
        notes.push(g.k+'的口播数值与图表不一致');continue
      }
    }
    if(candidates.length!==1){notes.push('同名标签 '+g.k);continue}
    const i=candidates[0],agrees=q&&q.value===marks[i].value;
    if(agrees)add(i,g.j,q.end,q.j,'标签和数值',9+Number(q.hasUnit));
    else add(i,g.j,g.end,g.j,'标签',4+Number(guide.test(s)))
  }
  if(!groups.length){
    for(const q of numeric){
      if(q.wrongUnit)continue;
      if(!q.hasUnit&&!guide.test(s)&&!/(达到|等于|高达|降到|只有|在|正好|涨到|从|到|为)$/.test(s.slice(0,q.j)))continue;
      const exact=marks.flatMap((m,i)=>m.value===q.value?[i]:[]);
      if(exact.length===1)add(exact[0],q.j,q.end,q.j,'数值',q.hasUnit?6:3);
      else if(exact.length>1)notes.push('数值重复 '+q.value)
    }
    const high=s.match(/最高|峰值|最多|最大|顶点|最长/),low=s.match(/最低|谷底|最少|最小|最低点|最短/);
    if(!hits.length&&!!high!==!!low&&marks.length>=2&&marks.every(m=>Number.isFinite(m.value)&&m.shape!=='text')){
      const extreme=(high?Math.max:Math.min)(...marks.map(m=>m.value));
      const ids=marks.flatMap((m,i)=>m.value===extreme?[i]:[]);
      const token=high||low;
      if(ids.length===1)add(ids[0],token.index,token.index+token[0].length,token.index,high?'最高值':'最低值',4);
      else notes.push('多个数据点并列')
    }
  }
  return {title,hits,notes,score:(title?12:0)+Math.min(16,hits.reduce((a,h)=>a+h.score,0))+
    (unit&&s.includes(unit)&&hits.length?2:0)}
}
function readLines(pages,perf,pins){
  const pageUnits=[...new Set([...pages.map(p=>clean(p.unit)||p.unit),'分钟','小时','页','公里','米','元','秒','千克','本','人','件','次','天'])].filter(Boolean).sort((a,b)=>b.length-a.length);
  const rows=perf.timing.map((words,i)=>{
    const s=clean(words.map(w=>w.char).join('')),text=perf.script[i].text;
    const line={i,words,text,s,units:pageUnits,on:words[0].on,off:words.at(-1).off,page:null,hits:[]};
    line.guide=guide.test(s);
    line.talk=!line.guide&&(audience.test(s)||/[？?]/.test(text)&&/猜|会不会|吗|对不对|难道/.test(s));
    return line
  });
  const warnings=[];
  let last=null;
  const warn=(l,message)=>warnings.push({line:l.i,time:round(l.on),message});
  for(const l of rows){
    if(!pages.length)continue;
    const pin=pins[l.i];
    if(pin!=null){
      if(pin===-1){l.talk=true;continue}
      if(!Number.isInteger(pin)||!pages[pin])throw Error('请检查第 '+(l.i+1)+' 句的图表');
      const r=match(pages[pin],l);
      l.page=last=pin;l.hits=r.hits;l.title=r.title;
      for(const message of r.notes)warn(l,message);
      continue
    }
    if(l.talk)continue;
    const named=namedPage(l.s,pages),next=/下一[张幅页]|换一[张幅]|换到下一/.test(l.s);
    const rank=pages.map((page,i)=>{
      const r=match(page,l);
      const explicit=named===i||named===null&&next&&i===(last??-1)+1;
      return {...r,i,explicit,rank:r.score+(explicit?18:0)+(last===i&&r.score?2:0)}
    }).sort((a,b)=>b.rank-a.rank);
    const best=rank[0];
    if(best.rank&&rank[1]?.rank===best.rank){
      warn(l,'多张图都匹配，请核对图名');continue
    }
    if(best.rank&&best.hits.every(h=>h.kind==='标签')&&!l.guide&&!best.title&&!best.explicit&&l.i>0&&rows[l.i-1].page===null&&pages.length>1)continue;
    if(best.rank){
      l.page=last=best.i;l.hits=best.hits;l.title=best.title;
      for(const msg of best.notes)warn(l,msg)
    }else if(last!==null&&rank.find(r=>r.i===last).notes.length&&rows[l.i-1]?.page===last){
      l.page=last
    }else if(l.guide&&!next&&pages.length===1){
      l.page=last=0;
      if(!best.notes.length&&!/这张|图表|图上/.test(l.s))warn(l,'未找到可靠对应位置，仅展示图表')
    }else if(bridge.test(l.s)&&last!==null&&rows[l.i-1]?.page===last&&l.off-l.on<5)l.page=last;
    else if(l.guide&&pages.length>1)warn(l,'未确定对应图表');
    if(!best.rank)for(const msg of rank.find(e=>e.i===(last??0))?.notes??[])warn(l,msg)
  }
  for(let i=1;i<rows.length-1;i++){
    const l=rows[i];
    if(l.page===null&&!l.talk&&rows[i-1].page!==null&&rows[i-1].page===rows[i+1].page&&l.off-l.on<3.65)l.page=rows[i-1].page
  }
  for(const [i,o] of pages.entries())if(!rows.some(l=>l.page===i))warnings.push({message:'未匹配图表「'+o.title+'」'});
  return {rows,warnings}
}

const onWord=(line,k)=>line.words[clamp(k,0,line.words.length-1)];
function focus(l,clauses){
  const h=l.hits.slice().sort((a,b)=>b.score-a.score)[0],chosen=h||l.title;
  let j=h?.focus??chosen?.j;
  const emphasis=l.emphasis;
  if(emphasis!=null)j=emphasis-1;
  const preferred=l.s.match(/关键|重要|结论|记住|注意|其实|相反|不同|区别|反而|秘密|最[高低多少长短]|千万|一定|为什么|记得|结果|所以|居然|竟然/);
  if(j==null&&preferred)j=preferred.index;
  const clause=clauses.find(c=>j>=c.word&&j<c.word+c.ranked.length)||
    clauses.slice().sort((a,b)=>b.rank-a.rank)[0];
  const beat=clause.ranked.find(v=>v.index===j)??clause.stress;
  const phrase=emphasis!=null?beat.char:chosen?l.s.slice(j,chosen.end):preferred?.[0]??clause.text.replace(/[，、。！？；]/g,'');
  return {line:l.i,clause:clause.id,index:beat.index,word:phrase,at:round(beat.time,3),
    reason:emphasis!=null?'手动重读':h?.kind??(chosen?'图表标题':preferred?'语义重点':'录音重音')}
}
function groupShots(rows,perf,pages,layout){
  const fps=perf.fps,groups=[];
  for(const l of rows){
    const prev=groups.at(-1);
    if(!prev||prev.page!==l.page||l.page===null&&l.on-prev.lines[0].on>7.5&&rows.at(-1).off-l.on>2.05)
      groups.push({page:l.page,lines:[l]});
    else prev.lines.push(l)
  }
  // Keep a brief aside on the existing shot. Do not cut to the host simply
  // because the speaker paused for a breath between data points.
  for(let j=0;j<groups.length;j++){
    const g=groups[j],a=groups[j-1],b=groups[j+1];
    if(g.page==null&&g.lines.at(-1).off-g.lines[0].on<1.58&&!g.lines.some(l=>l.talk)&&a?.page!=null&&b?.page!=null){
      a.lines.push(...g.lines);
      if(a.page===b.page){a.lines.push(...b.lines);groups.splice(j,2)}
      else groups.splice(j,1);
      j--
    }
  }
  let lastSide=null;
  for(const [n,g] of groups.entries()){
    const l=g.lines[0],page=pages[g.page];
    g.at=n===0?1:1+Math.round((l.on+rows[l.i-1].off)*fps/2);
    g.start=(g.at-1)/fps;
    if(page){
      // A successful point matters more than keeping her on one side.
      // A distant value can still be called out with gaze and a highlight.
      const options=['left','right'].map(side=>{
        const anchor=side==='left'?.286:.714;
        let score=side===lastSide?.38:0;
        for(const line of g.lines)for(const hit of line.hits){
          const p=screenPoint(page,side,page.marks[hit.i]);
          const d=reachCost(p,anchor);
          score+=(d<.493?2.4:d<.515?1:0)-d
        }
        return {side,score,anchor}
      });
      const side=options.find(o=>o.side===layout)??options.sort((a,b)=>b.score-a.score)[0];
      lastSide=side.side;
      g.shot={at:g.at,page:g.page,side:side.side,view:'host',push:0,yaw:0,anchor:side.anchor,title:page.title}
    }else{
      const brief=g.lines.at(-1).off-l.on<7.2;
      const close=l.talk&&brief&&g.lines.length<=2;
      g.shot={at:g.at,view:close?'close':brief||n%2?'host':'waist',anchor:.5,yaw:close?0:n%2?-3:3,push:close?.02:.024,title:close?'提问':'回看观众'}
    }
  }
  return groups
}
function reachCost(p,anchor){
  return Math.hypot((Math.abs(p.x-anchor)-.075)*1.36,(p.y-.658)*.765)
}
function arrangeTargets(groups,pages,duration,style,manual,warnings){
  const out=[],auto=[],reserved=manual.slice();
  for(const [n,g] of groups.entries()){
    if(g.page==null)continue;
    const page=pages[g.page],end=groups[n+1]?.start??duration;
    for(const l of g.lines){
      const hits=l.hits.slice().sort((a,b)=>a.j-b.j);
      if(!hits.length&&l.title&&l.off-l.on>1.05){
        hits.push({...l.title,j:l.title.j,focus:l.title.j,kind:'图表标题',score:0,i:-1});
      }
      for(const h of hits){
        const m=page.marks[h.i],title=h.i===-1;
        const mark=m??{u:.39,v:.109};
        const point=screenPoint(page,g.shot.side,mark);
        const startWord=onWord(l,h.j),finish=onWord(l,h.end-1);
        const next=onWord(l,h.focus??h.j),hit=round(next.t??next.on,3);
        const score=reachCost(point,g.shot.anchor);
        const last=auto.at(-1);
        const held=last&&last.page===g.page;
        const strong=!title&&(h.score>=5||l.guide||/最高|最低/.test(h.kind));
        const order=auto.filter(o=>o.mode==='point'&&o.page===g.page).length;
        const overactive=style==='quiet'&&order>0&&last?.mode==='point'&&hit-last.hit<4.9;
        const pointable=strong&&score<.512&&!overactive&&(m.score??1)>=.88;
        let mode=pointable?'point':'look';
        // Let the eyes read the category while the arm is already rising.
        // The value itself lands on its recorded vowel, then a short hold.
        let start=Math.max(g.start+(title?.38:.7),startWord.on-.02,hit-(title?.12:.57));
        let stop=Math.min(end-.14,Math.max(finish.off+.18,hit+(mode==='point'?.59:.41)),start+(title?1.05:2.26));
        if(stop-start<.38&&end-g.start>=1.2){
          start=Math.max(g.start+.37,Math.min(hit-.14,end-.75));stop=Math.min(end-.24,Math.max(start+.4,hit+.35));mode='look'
        }
        if(stop-start<.25||hit>end-.05)continue;
        if(held&&last.mark===h.i&&start-last.end<1.2&&!reserved.some(o=>o.end>last.end&&o.start<stop)){
          last.end=round(stop,3);continue
        }
        if(held&&last.end>start-.08){
          const mid=(hit+last.hit)/2;
          if(mid-last.start<.36||stop-mid<.36){
            if(last.strength>=h.score)continue;
            auto.pop()
          }else{
            last.end=round(Math.min(last.end,mid-.04),3);
            start=Math.max(start,last.end+.08)
          }
        }
        const label=title?page.title:m.label+(m.value!=null&&m.shape!=='text'?' · '+m.value+page.unit:'');
        const event={auto:true,page:g.page,mark:h.i,line:l.i,label:label.slice(0,40),
          ...point,start:round(start,3),end:round(stop,3),hit,mode,hand:'auto',marker:title?'none':'ring',
          reason:h.kind,source:page.type==='image'?(m?.shape==='bar'?'识别柱顶':'图片文字'):'图表数据',strength:h.score};
        if(reserved.some(o=>o.end>event.start&&o.start<event.end)){
          warnings.push({line:l.i,time:round(l.on),message:'已保留该时段的手动互动'});continue
        }
        auto.push(event)
      }
    }
  }
  for(const a of auto){
    const prev=out.at(-1);
    if(prev&&a.start<prev.end+.025)a.start=round(prev.end+.025,3);
    if(a.end-a.start>.19)out.push(a)
  }
  return [...reserved,...out].sort((a,b)=>a.start-b.start)
}
// A spoken difference is not a new point on the chart. Only connect two
// already identified values if the amount, direction and unit agree.
function comparisons(groups,pages,warnings){
  const events=[];
  for(const g of groups){
    const p=pages[g.page];
    if(!p||!p.unit)continue;
    let pair=[];
    for(const l of g.lines){
      for(const h of l.hits){
        const mark=p.marks[h.i];
        if(!Number.isFinite(mark.value)||mark.shape==='text'||mark.score<.87)continue;
        if(pair.at(-1)!==h.i)pair=[...pair.slice(-1),h.i]
      }
      if(pair.length!==2)continue;
      const a=p.marks[pair[0]],b=p.marks[pair[1]],delta=b.value-a.value;
      for(const q of quantities(l.text,p.unit,l.units).filter(n=>n.delta&&n.hasUnit)){
        const word=l.s.slice(0,q.j);
        const direction=/多|增加|高出|提高/.test(word.slice(-4))?1:/少|减少|下降|降低/.test(word.slice(-4))?-1:0;
        if(Math.abs(Math.abs(delta)-q.value)>1e-6||direction&&direction*delta<0){
          warnings.push({line:l.i,time:round(l.on),message:'差值与图中两项不符，未标出差值'});continue
        }
        const first=onWord(l,q.j),last=onWord(l,q.end-1);
        events.push({page:g.page,marks:pair.slice(),start:round(Math.max(l.on,first.on-.55),3),
          end:round(last.off+.31,3),line:l.i,word:q.j,label:(delta>0?'+':delta<0?'−':'')+q.value+' '+p.unit})
      }
    }
  }
  return events
}
export function arrange(perf,raw,inputs,opts={}){
  const prior=settings(raw),old=prior.interaction;
  const pages=inputs??old.lecture?.pages??[];
  const style=opts.style??old.lecture?.style??'natural';
  const layout=opts.layout??old.lecture?.layout??'auto';
  if(!['natural','quiet'].includes(style)||!['auto','left','right'].includes(layout))throw Error('请检查自动编排的风格和站位');
  const duration=perf.mouth.Jaw_Open.length/perf.fps;
  const pins=opts.pins??(inputs?{}:old.lecture?.pins??{});
  const {rows,warnings}=readLines(pages,perf,pins);
  const clauses=readClauses(perf,prior);
  const emphasis=rows.map(l=>focus({...l,emphasis:perf.script[l.i].emphasis},clauses.filter(c=>c.line===l.i)));
  const groups=groupShots(rows,perf,pages,layout);
  const compare=comparisons(groups,pages,warnings);
  for(const event of compare){
    const c=clauses.find(o=>o.line===event.line&&o.ranked.some(v=>v.index===event.word));
    const beat=c?.ranked.find(v=>v.index===event.word);
    if(beat&&!rows[event.line].emphasis&&!perf.script[event.line].emphasis)
      emphasis[event.line]={line:event.line,clause:c.id,index:beat.index,word:event.label,reason:'两项差值',at:round(beat.time,3)}
  }
  const manual=old.targets.filter(o=>!o.auto);
  const targets=arrangeTargets(groups,pages,duration,style,manual,warnings);
  const lecture={version:13,style,layout,pins,compare,assignment:rows.map(l=>l.page),pages,shots:groups.map(g=>g.shot),emphasis,warnings};
  const interaction={...old,layout:'auto',enabled:true,art:true,slide:null,targets,lecture};
  buildInteraction(interaction,duration);
  return interaction
}
// Apply the same resolved emphasis to facial acting, timing and the script panel.
export function emphasize(clauses,lecture){
  if(!lecture)return;
  for(const c of clauses){
    if(!c.manual&&/才没|我才不|嘿|哼|才不是|不告诉你/.test(c.text)){c.mood='sly';c.auto='sly'}
  }
  const index=new Map(clauses.map(c=>[c.id,c]));
  for(const o of lecture.emphasis){
    const c=index.get(o.clause);
    if(!c)continue;
    const stress=c.ranked.find(w=>w.index===o.index);
    if(stress){c.stress=stress;c.rank+=o.reason==='录音重音'?.3:2.6;c.keyword=o.word}
  }
}

