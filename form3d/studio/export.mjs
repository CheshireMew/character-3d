import {target,native,config,identity,home,requireStatic} from './runtime.mjs';
import {catalog} from './server.mjs';
import {savedLooks,supported as canDress} from './dressing-server.mjs';
import {studio,temp,env,find,defaultId,reply,candidates,library} from './server.mjs';
import {setup} from './timeline.mjs';
import {moods,settings} from './direction.mjs';
import {isStyle,styles,effects} from './roles/nyxie/styles.mjs';
import {existsSync,readFileSync,writeFileSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {dirname,join,resolve} from 'node:path';
import {parseArgs} from 'node:util';
const options=Object.fromEntries(['physics','bake','rebake','contact-map','ground','mesh-contacts','action','seconds','id','format','size','frames','name','view','style','anchor','yaw','mouth','expression','benchmark','background','tag','acting','emotions','variation','gestures','interaction','transitions','reel','trace'].map(k=>[k,{type:'string'}]));
options['white-border']={type:'boolean'};
options['strain-mm']={type:'string'};
options.bend={type:'string'};
options.drape={type:'string'};
options['without-fit']={type:'string'};
options.look={type:'string'};
const {values:v}=parseArgs({options:{...options,'bake-only':{type:'boolean'},'contact-profile':{type:'string'},expressions:{type:'string'},hide:{type:'string'},'no-outlines':{type:'boolean'},continuous:{type:'boolean'},'check-actions':{type:'boolean'},catalog:{type:'boolean'},clean:{type:'boolean'},legacy:{type:'boolean'},plan:{type:'boolean'},list:{type:'boolean'},software:{type:'boolean'}}});
if(v.physics&&!['auto','cpu','gpu'].includes(v.physics))throw Error('--physics auto|cpu|gpu');
if(v.bend!=null&&!v['strain-mm'])throw Error('--bend 需要 --strain-mm');
if(v.drape!=null&&!v['strain-mm'])throw Error('--drape 需要 --strain-mm');
if(v['strain-mm']!=null&&(!Number.isFinite(+v['strain-mm'])||+v['strain-mm']<=0||
   !v.continuous||v['mesh-contacts']!=='correct'||v['bake-only']))
  throw Error('--strain-mm 需要正数、--continuous 和 --mesh-contacts correct');
if(v.bake&&!['auto','refresh','off'].includes(v.bake))throw Error('--bake auto|refresh|off');
if(v.rebake&&!/^[1-9]\d*-[1-9]\d*$/.test(v.rebake))throw Error('--rebake 起始帧-结束帧');
if(v['bake-only']&&(v.frames||v.benchmark||v['check-actions']||v.bake==='off'))throw Error('单独烘焙需要启用缓存，不能同时录制、测速或检查');
if(v.ground!=null&&!['auto','in-place'].includes(v.ground))throw Error('--ground 请选择 auto 或 in-place');
if(v['mesh-contacts']!=null&&!['correct','detect','off'].includes(v['mesh-contacts']))throw Error('--mesh-contacts 请选择 correct、detect 或 off');
if(v['mesh-contacts']!=null&&v['contact-profile']==='authored')throw Error('原版回放不能同时指定 --mesh-contacts');
if(v['contact-map']!=null&&!native)throw Error('--contact-map 适用于通用 GLB 和 VRM 角色');
const mapping=v['contact-map']==null?{}:JSON.parse(readFileSync(v['contact-map'],'utf8').replace(/^\uFEFF/,''));
if(!mapping||typeof mapping!=='object'||Array.isArray(mapping)||Object.keys(mapping).some(k=>!['ground','contacts'].includes(k)))
  throw Error('接触配置只接受 ground 和 contacts');
for(const row of Object.values(mapping))if(row!==false&&(!row||typeof row!=='object'||Array.isArray(row)))
  throw Error('接触配置必须是对象或 false');
if(v['contact-profile']!=null&&(native||!v.reel||!['authored','default'].includes(v['contact-profile'])))
  throw Error('--contact-profile authored|default 仅用于带表演绑定的 --reel 对照测试');
if(v.expressions&&!native)throw Error('夜希请使用角色专用表情控制');
const preset=v.style?null:target.renderPreset??target.stylePreset;
const inherited=v.style?{}:target.renderPreset?.settings??target.defaultEffects??{};
if(!native)v.style??=target.renderPreset?.base??target.defaultStyle??'standard';
if(v.style!=null&&(native||!isStyle(v.style)))throw Error('夜希人物风格可选 '+Object.keys(styles).join('、'));
if(native&&(v['white-border']||v['without-fit']!=null))throw Error('人物白边与精修分项仅适用于夜希演播室');
const overlays=native?inherited:effects(v.style,{whiteBorder:v['white-border']??inherited.whiteBorder,
  withoutFit:v['without-fit']?.split(',')??inherited.withoutFit});
if((v.hide||v['no-outlines'])&&!native)throw Error('仅通用角色支持道具分组和描边开关');
if(v.list||v.catalog){
  const items=v.list?candidates().map(({id,title})=>({id,title})):catalog();
  console.log(v.list&&!process.env.FORM3D_JSON?items.map(o=>o.id+'  '+o.title).join('\n'):JSON.stringify(items));process.exit(0)
}
requireStatic();
let actions;
if(v.reel!=null){
  if(!Number.isFinite(+v.reel)||+v.reel<=0||v.id||v.frames||v.benchmark||v.plan||v.seconds||v['check-actions']||
     (v.format&&v.format!=='capture60'))throw Error('--reel 需要每个动作的采样秒数，仅用于独立 60 帧无声录制');
  actions=v.action?.split(',').map(c=>c.trim());
  v.action=undefined;v.format='capture60'
}
if(v.trace!=null&&(!/\.json$/i.test(v.trace)||existsSync(v.trace)||!existsSync(dirname(v.trace))||
   (!v.benchmark&&!v['bake-only']&&v.format!=='capture60')))
  throw Error('--trace 用于实时测速、单独烘焙或 capture60，请指定新的 JSON 路径');
if(v.benchmark!=null&&(!Number.isFinite(+v.benchmark)||+v.benchmark<=.15))throw Error('播放测速时长应超过 0.15 秒');
if(v.benchmark&&(v.frames||v.format||v.plan||v.seconds||v['check-actions']||v.rebake||v.bake))
  throw Error('--benchmark 单独测实时播放，不能同时录制、取帧、烘焙或检查');
if(native&&(v.plan||v.gestures||v.emotions||v.interaction||v.transitions||v['check-actions']&&v.id))throw Error('通用角色请使用自带动作名或序号 --action');
if(!v['check-actions']&&!native&&v.action&&(!v.frames||v.format||v.benchmark||v.plan))throw Error('--action 用于指定单动作预览帧，有声导出请使用 --id');
if(v.transitions&&!v['check-actions'])throw Error('--transitions 仅用于动作检查');
if(v['check-actions']&&(v.format||v.benchmark||v.frames||v.plan||[v.action,v.id,v.transitions].filter(Boolean).length>1))throw Error('动作检查请在 --id、--action、--transitions 中至多选择一项');
if(v.continuous&&!v['check-actions']&&!v.frames)throw Error('--continuous 用于逐帧动作检查或连续预览');
const comparison=process.env.FORM3D_TURN?JSON.parse(process.env.FORM3D_TURN):null;
const started=performance.now();
const id=v.id||defaultId,{perf}=find(id);
const file=v.interaction?JSON.parse(readFileSync(v.interaction,'utf8').replace(/^\uFEFF/,'')):null;
const interaction={...(file?.interaction??file??perf.direction?.interaction)};
if(v.clean)interaction.art=false;
const direction=settings({...perf.direction,interaction,flow:v.legacy?false:perf.direction?.flow,
  variation:v.variation==null?perf.direction?.variation:Number(v.variation),
  gestures:v.gestures?JSON.parse(v.gestures):perf.direction?.gestures,acting:v.acting!=null?Number(v.acting):perf.direction?.acting,emotions:v.emotions!=null?JSON.parse(v.emotions):perf.direction?.emotions});
if(v.plan){
  const t=setup(perf,library,direction);
  if(direction.interaction.slide)direction.interaction.slide='[本机图片]';
  for(const page of direction.interaction.lecture?.pages??[])if(page.src)page.src='[本机图片]';
  const clauses=t.clauses.map(c=>({id:c.id,text:c.text,start:c.on,end:c.off,meaning:c.meaning,emotion:c.mood,label:moods[c.mood],source:c.manual?'manual':'auto',
    stress:c.stress.char,at:c.stress.time,pause:c.gap,...c.tone}));
  console.log(JSON.stringify({id,narration:perf.narration,seconds:t.duration,fps:t.fps,...direction,shots:t.shots,moves:t.moves.map(({at,end,code,in:fade,strike,lead})=>({at,end,code,lead,overlap:fade?+(2*fade/t.fps).toFixed(3):0,strike})),clauses},null,2));
  process.exit(0)
}
const tag=v.tag||'proof';
const cmd={id,performanceCheck:!!(v['check-actions']&&v.id),transitions:v.transitions,continuous:v.continuous||!!(v['check-actions']&&v.id),action:v.action,seconds:v.seconds?Number(v.seconds):undefined,check:v['check-actions'],size:v.size?v.size.split('x').map(Number):perf.template.size,
  frames:v.frames?.split(',').map(Number),benchmark:Number(v.benchmark||0),reel:v.reel?+v.reel:undefined,actions,trace:!!v.trace,
  backend:v.physics??'auto',bake:v.bake??'auto',rebake:v.rebake?.split('-').map(Number),bakeOnly:!!v['bake-only'],
  contactProfile:v['contact-profile']??'default',
  ground:v.ground,meshMode:v['mesh-contacts'],strainMM:Number(v['strain-mm']??0),mapping,
  bend:v.bend==null?undefined:JSON.parse(v.bend),
  drape:v.drape==null?undefined:JSON.parse(v.drape),
  options:{...direction,...overlays,view:v.view,...(v.style?{style:v.style}:{}),...(v.hide?{hide:v.hide.split(',')}:{}),...(v['no-outlines']?{outlines:false}:{}),
    ...(v.expressions?{expressions:JSON.parse(v.expressions)}:{}),...Object.fromEntries(['anchor','yaw','mouth','expression'].filter(k=>v[k]!=null).map(k=>[k,+v[k]]))},
  format:v.format||(!v.frames&&!v.benchmark&&!v['check-actions']?'mp4':null),name:v.name,background:v.background};
if(comparison)cmd.turn=comparison.spec;
if(v.look){
  if(!canDress||comparison)throw Error('--look 仅适用于夜希 Fit02 或 Fit03 单角色渲染');
  const {current,looks}=savedLooks();
  cmd.dressing=v.look.startsWith('{')?JSON.parse(v.look):v.look==='current'?current:looks.find(item=>item.name===v.look)?.recipe;
  if(!cmd.dressing)throw Error('没有这套搭配 '+v.look)
}
const frameLimit=cmd.turn?.count??perf.mouth.Jaw_Open.length;
if(!/^[\w-]+$/.test(tag)||cmd.size.length!==2||!cmd.size.every(n=>Number.isInteger(n)&&n>=320&&n<=3840)||cmd.frames?.some(n=>!Number.isInteger(n)||n<1||(!v.action&&n>frameLimit)))throw Error('检查画幅、帧号或名称');
const exe=process.env.FORM3D_WEBGL||process.env.NYXIE_WEBGL||config.headless||'';
if(!existsSync(exe))throw Error('请用 FORM3D_WEBGL 指定 Chromium headless shell 路径');
let finish,timer,processError='';
const wait=new Promise(r=>{finish=r});
function refresh(){clearTimeout(timer);timer=setTimeout(()=>finish('引擎在 4 分钟内没有返回进度'),240000)}
const images=[];
const server=await studio(0,async(req,res,path)=>{
 if(!path.startsWith('/worker/'))return false;
 refresh();
 if(path==='/worker/request'){reply(res,cmd);return true}
 const all=[];for await(const part of req)all.push(part);
 const data=Buffer.concat(all);
 if(/^\/worker\/image\/\d+$/.test(path)){
   const out=join(temp,tag+'-'+path.split('/').at(-1)+'.png');
   writeFileSync(out,data);images.push(out);
   reply(res,{ok:true});return true
 }
 reply(res,{ok:true});
 if(path==='/worker/progress')console.log(data.toString());
 else if(path==='/worker/fail')finish(data.toString());
 else if(path==='/worker/done'){
   if(comparison){
     try{
       requireStatic();
       if(comparison.other)requireStatic(comparison.other,comparison.root)
     }catch(error){finish(error.message);return true}
   }
   const stats=JSON.parse(data.toString());stats.wallSeconds=+((performance.now()-started)/1000).toFixed(2);
   stats.selection=identity();stats.images=images;
   if(preset&&!cmd.turn)stats.preset={id:preset.id,revision:preset.revision};
   if(stats.encode||stats.playback){
     stats.workload={kind:cmd.benchmark?'live':cmd.bakeOnly?'bake':cmd.format,size:cmd.size,
       seconds:cmd.benchmark||cmd.seconds,reel:cmd.reel,actions:cmd.actions,
       clip:native?stats.clip:cmd.reel?undefined:cmd.id,action:cmd.action,
       ground:cmd.ground,contactMap:cmd.mapping,contactProfile:cmd.contactProfile,meshContacts:stats.meshContacts,
       software:!!v.software,background:cmd.background,view:cmd.options.view,
       ...(cmd.turn?{columns:stats.loaded,seconds:cmd.turn.seconds}:{style:cmd.options.style,...overlays,preset:stats.preset}),
       yaw:cmd.options.yaw,hidden:cmd.options.hide,outlines:cmd.options.outlines,expressions:cmd.options.expressions,
       acting:cmd.options.acting,variation:cmd.options.variation,flow:cmd.options.flow,
       customInteraction:!!v.interaction,anchor:cmd.options.anchor,mouth:cmd.options.mouth,expression:cmd.options.expression};
     stats.requestedBackend=cmd.backend
   }
   for(const f of stats.encode?.files||[])f.path=join(cmd.turn?.outputDir??join(home,'outputs'),f.name);
   if(v.trace){
     try{
       const profile=stats.playback??stats.encode?.capture?.profile;
       if(!cmd.bakeOnly&&(!profile?.rows||profile.rows.length!==(stats.playback??stats.encode).frames))
         throw Error('逐帧记录缺失');
       writeFileSync(v.trace,JSON.stringify(stats),{flag:'wx'});
       if(profile)delete profile.rows;
       stats.trace=resolve(v.trace)
     }catch(e){finish('逐帧记录保存失败 '+e.message);return true}
   }
   console.log(JSON.stringify(stats,null,process.env.FORM3D_JSON?0:2));finish(null)
 }
 return true
},comparison);
// A simultaneous pose check must not take over the recorder's Chromium profile.
const profile=cmd.format==='capture60'?'recorder':'engine';
const child=spawn(exe,['--headless','--no-first-run','--disable-background-networking','--disable-extensions','--autoplay-policy=no-user-gesture-required',
  // Some Windows headless-shell builds omit dxil.dll. Use the built-in
  // compiler for compute there, leaving desktop Chromium unchanged.
  ...(process.platform==='win32'&&!existsSync(join(dirname(exe),'dxil.dll'))?['--disable-dawn-features=use_dxc']:[]),
  '--enable-gpu','--ignore-gpu-blocklist','--use-angle='+(v.software?'swiftshader':'d3d11'),
  ...(v.software?['--enable-unsafe-swiftshader']:[]),'--disable-renderer-backgrounding','--disable-background-timer-throttling',
  '--window-size='+cmd.size.join(','),'--user-data-dir='+join(temp,profile),'--disk-cache-dir='+join(temp,profile==='engine'?'cache':'recorder-cache'),
  '--disk-cache-size=1048576','http://127.0.0.1:'+server.address().port+(native?'/native-engine.html':'/engine.html')],
  {windowsHide:true,env,stdio:['ignore','ignore','pipe']});
child.stderr.on('data',b=>{const s=b.toString();processError=(processError+s).slice(-1200);if(/Uncaught|THREE.WebGLProgram|VALIDATE_STATUS/.test(s)){console.error(s.slice(-1700));finish('WebGL 程序加载失败')}});
child.on('error',e=>finish(e.message));
child.on('exit',code=>finish('渲染进程退出 '+code));
refresh();
const error=await wait;
clearTimeout(timer);
child.kill();server.closeAllConnections();server.close();
if(error){console.error(error,processError);process.exitCode=1}
