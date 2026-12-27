// Screen coordinates use the visible output, origin at top left. Key times
// are absolute seconds on the audio clock. Both art and rig sample this code.
export const clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v));
export const ease=v=>{v=clamp(v);return v*v*(3-2*v)};
const unit=v=>Number.isFinite(v)&&v>=0&&v<=1;
const positive=v=>Number.isFinite(v)&&v>=0;
const check=(v,msg)=>{if(!v)throw Error(msg)};
const xy=(x,y)=>unit(x)&&unit(y);
export function interaction(value={}){
  const {enabled=true,art=true,targets=[],items=[],layout="auto",slide=null,lecture=null}=value;
  check(Array.isArray(targets)&&Array.isArray(items),'请检查互动目标和图形');
  check(['auto','left','right'].includes(layout),'请检查站位');
  check(slide===null||typeof slide==='string'&&slide.length<8000000&&/^data:image\/(png|jpeg|webp);base64,/.test(slide),'请用 PNG、JPG 或 WebP 图表，文件小于 6 MB');
  return {enabled:enabled!==false,art:art!==false,targets,items,layout,slide,lecture}
}
function validate(o,duration){
  if(o.keys){
    check(Array.isArray(o.keys)&&o.keys.length,'轨迹需要关键帧');
    let prev=-1;
    for(const k of o.keys){
      check(Array.isArray(k)&&k.length===3&&positive(k[0])&&k[0]>prev&&k[0]<=duration&&xy(k[1],k[2]),'轨迹请按秒数递增，画面横纵坐标在 0 和 1 之间');
      prev=k[0]
    }
  }else check(xy(o.x,o.y),'目标需要画面坐标，范围从 0 到 1');
}
const types=['text','dot','star','spark','line','arrow','trail','ring'];
export function buildInteraction(value,duration){
  const plan=interaction(value),lookup=new Map();
  if(plan.lecture){
    const l=plan.lecture;
    check(l.version===13&&[l.pages,l.shots,l.warnings,l.emphasis].every(Array.isArray)&&l.shots.length,'请检查自动编排计划');
    for(const page of l.pages){
      check(Array.isArray(page.marks)&&page.ratio>0&&['image','bar','line'].includes(page.type),'请检查图表类型');
      if(page.type==='image')check(/^data:image\/(png|jpeg|webp);base64,/.test(page.src),'请用本机图表');
      check(page.marks.every(m=>xy(m.u,m.v)),'图表目标超出范围')
    }
    for(const shot of l.shots)if(shot.page!=null)check(l.pages[shot.page]&&['left','right'].includes(shot.side),'图表镜头缺少对应图表')
  }
  for(const o of plan.items){
    check(types.includes(o.type),'未知图形 '+o.type);
    if(o.id){check(typeof o.id==='string'&&!lookup.has(o.id),'图形名称不能重复');lookup.set(o.id,o)}
    if(o.type==='line'||o.type==='arrow'){
      check(Array.isArray(o.points)&&o.points.length>1&&o.points.every(k=>Array.isArray(k)&&xy(k[0],k[1])),'连线至少需要两个点')
    }else if(o.type==='trail')check(o.keys?.length>1,'轨迹线需要两个以上的关键帧');
    if(o.type!=='line'&&o.type!=='arrow')validate(o,duration);
    check(positive(o.start??0)&&positive(o.end??duration)&&(o.start??0)<(o.end??duration)&&(o.end??duration)<=duration+.00001,'检查图形的出现和结束时间');
    if(o.draw)check(Array.isArray(o.draw)&&positive(o.draw[0])&&o.draw[0]<o.draw[1]&&o.draw[1]<=duration,'检查线条绘制时间');
    if(o.size!=null)check(Number.isFinite(o.size)&&o.size>0&&o.size<=256,'请检查图形尺寸');
    if(o.color)check(/^#[a-f0-9]{6}$/i.test(o.color),'图形颜色请写成六位色值');
    if(o.type==='text')check(typeof o.text==='string'&&o.text.trim(),'图形缺少文字');
    if(o.opacity!=null)check(unit(o.opacity),'请检查图形透明度')
  }
  let end=0;
  const events=plan.targets.map((o,i)=>{
    check(positive(o.start)&&positive(o.end)&&o.start>=end&&o.end>o.start&&o.end<=duration+.00001,'第 '+(i+1)+' 个互动的时段重叠或超出片长');
    check(['look','point'].includes(o.mode??'point')&&['auto','L','R'].includes(o.hand??'auto'),'请指定视线或指向，以及使用的手');
    check(['none','star','ring'].includes(o.marker??'ring'),'请检查标记类型');
    check(!o.label||typeof o.label==='string'&&o.label.length<=40,'互动名称过长');
    const track=o.bind?lookup.get(o.bind):o;
    check(track&&!['line','arrow'].includes(track.type),'未找到可跟随的图形 '+o.bind);
    validate(track,duration);
    end=o.end;
    return {...o,i,track,mode:o.mode??'point',hand:o.hand??'auto',marker:o.marker??'ring'}
  });
  return {...plan,events}
}
// Shape-preserving Hermite slopes. Resting on a key keeps it exactly still.
function slope(a,b,c,j){
  if(!a||!c)return 0;
  const l=(b[j]-a[j])/(b[0]-a[0]),r=(c[j]-b[j])/(c[0]-b[0]);
  return l*r>0?2*l*r/(l+r):0
}
export function position(o,t){
  const k=o.keys;
  if(!k)return {x:o.x,y:o.y};
  if(t<=k[0][0])return {x:k[0][1],y:k[0][2]};
  const i=k.findIndex(key=>key[0]>t);
  if(i<0)return {x:k.at(-1)[1],y:k.at(-1)[2]};
  const a=k[i-1],b=k[i],h=b[0]-a[0],u=(t-a[0])/h;
  function at(j){
    if(o.linear)return a[j]+u*(b[j]-a[j]);
    const left=slope(k[i-2],a,b,j),right=slope(a,b,k[i+1],j);
    return a[j]+ease(u)*(b[j]-a[j])+h*u*(1-u)*((1-u)*left-u*right)
  }
  return {x:at(1),y:at(2)}
}
const lerp=(a,b,t)=>({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t});
const at=(e,t)=>position(e.track,clamp(t,e.start,e.end));
const side=(e,anchor)=>e.hand==='auto'?(at(e,e.start).x>=anchor?'L':'R'):e.hand;
// At short gaps continue the gesture across the pause. With no idle time
// between two cues, use a brief glide instead of switching the rig in one tick.
export function targeting(plan,t,anchor){
  if(!plan?.enabled||!plan.events.length)return null;
  const list=plan.events;
  let k=list.findIndex(e=>e.end>=t);
  if(k<0)k=list.length-1;
  if(k>0&&t<list[k].start&&(list[k].start-t>t-list[k-1].end))k--;
  const e=list[k],a=list[k-1],b=list[k+1];
  if(t<e.start-.91||t>e.end+(e.auto?.91:.76))return null;
  const hand=side(e,anchor),point=e.mode==='point';
  const same=o=>o?.mode==='point'&&point&&side(o,anchor)===hand;
  let target=at(e,t),eyes=at(e,t+.06),head=at(e,t-.065);
  const connected=o=>o&&(o===a?e.start-o.end:o.start-e.end)<(e.auto&&o.auto&&e.page===o.page?1.79:1.46);
  const prior=connected(a),next=connected(b);
  const incoming=a?(e.start-a.end)/2:Infinity,outgoing=b?(b.start-e.end)/2:Infinity;
  const up=(wait,span,skip=false)=>skip?1:ease((t-e.start+Math.min(wait,incoming))/Math.min(span,Math.max(.1,incoming)));
  const down=(wait,span,skip=false)=>skip?1:ease((e.end+Math.min(wait,outgoing)-t)/Math.min(span,Math.max(.1,outgoing)));
  const fade=(gap,other,distance,duration)=>{
    if(gap<(e.auto&&other?.auto ? .71 : .4)&&same(other))return 1;
    const slope=Math.min(duration,Math.max(gap,.32));
    return ease((distance+Math.min(gap,duration))/slope)
  };
  const reach=point?fade(incoming,a,t-e.start,.67)*fade(outgoing,b,e.end-t,.72):0;
  const focus=up(.82,.24,prior)*down(.38,.27,next);
  const turn=up(.7,.58,prior)*down(.74,.67,next);
  let moving=false;
  for(const [l,r,active] of [[a,e,prior],[e,b,next]]){
    if(!active)continue;
    const extend=Math.max(0,.22-(r.start-l.end)*.5);
    const begin=l.end-Math.min(extend,(l.end-l.start)/2);
    const finish=r.start+Math.min(extend,(r.end-r.start)/2);
    const glide=(s,v)=>s<begin||s>finish?v:lerp(at(l,begin),at(r,finish),ease((s-begin)/(finish-begin)));
    if(t>=begin&&t<=finish){
      target=glide(t,target);moving=true;
    }
    if(t>=begin-.08&&t<=finish+.08){
      const gaze=s=>s<begin?at(l,s):s>finish?at(r,s):glide(s,target);
      eyes=gaze(t+.06);head=gaze(t-.065)
    }
  }
  if(Math.max(reach,focus,turn)<1e-5)return null;
  return {event:e,hand,target,eyes,head,reach,focus,turn,moving,hold:t>=e.start&&t<=e.end&&!moving}
}

