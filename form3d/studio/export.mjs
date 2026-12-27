import {target,native,config,identity,home} from './runtime.mjs';
import {catalog} from './server.mjs';
import {studio,temp,env,find,defaultId,reply,candidates,library} from './server.mjs';
import {setup} from './timeline.mjs';
import {moods,settings} from './direction.mjs';
import {existsSync,readFileSync,writeFileSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {join} from 'node:path';
import {parseArgs} from 'node:util';
const options=Object.fromEntries(['action','seconds','id','format','size','frames','name','view','anchor','yaw','mouth','expression','benchmark','background','tag','acting','emotions','variation','gestures','interaction'].map(k=>[k,{type:'string'}]));
const {values:v}=parseArgs({options:{...options,continuous:{type:'boolean'},'check-actions':{type:'boolean'},catalog:{type:'boolean'},clean:{type:'boolean'},legacy:{type:'boolean'},plan:{type:'boolean'},list:{type:'boolean'},software:{type:'boolean'}}});
if(v.list||v.catalog){
  const items=v.list?candidates().map(({id,title})=>({id,title})):catalog();
  console.log(v.list&&!process.env.FORM3D_JSON?items.map(o=>o.id+'  '+o.title).join('\n'):JSON.stringify(items));process.exit(0)
}
if(native&&(v.plan||v.benchmark||v.gestures||v.emotions||v.interaction||v['check-actions']))throw Error('通用 GLB 播放仅支持自带动作、镜头和画面导出');
if(!native&&v.action&&(!v.frames||v.format||v.benchmark||v.plan))throw Error('--action 用于指定单动作预览帧，有声导出请使用 --id');
if(v['check-actions']&&(v.format||v.action||v.benchmark))throw Error('请单独运行全动作检查');
if(v.continuous&&!v['check-actions']&&!v.frames)throw Error('--continuous 用于逐帧动作检查或连续预览');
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
const cmd={id,continuous:v.continuous,action:v.action,seconds:v.seconds?Number(v.seconds):undefined,check:v['check-actions'],size:v.size?v.size.split('x').map(Number):perf.template.size,
  frames:v.frames?.split(',').map(Number),benchmark:Number(v.benchmark||0),
  options:{...direction,view:v.view,...Object.fromEntries(['anchor','yaw','mouth','expression'].filter(k=>v[k]!=null).map(k=>[k,+v[k]]))},
  format:v.format||(!v.frames&&!v.benchmark&&!v['check-actions']?'mp4':null),name:v.name,background:v.background};
if(!/^[\w-]+$/.test(tag)||cmd.size.length!==2||!cmd.size.every(n=>Number.isInteger(n)&&n>=320&&n<=3840)||cmd.frames?.some(n=>!Number.isInteger(n)||n<1||(!v.action&&n>perf.mouth.Jaw_Open.length)))throw Error('检查画幅、帧号或名称');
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
 reply(res,{ok:true});
 if(/^\/worker\/image\/\d+$/.test(path)){
   const out=join(temp,tag+'-'+path.split('/').at(-1)+'.png');
   writeFileSync(out,data);images.push(out)
 }else if(path==='/worker/progress')console.log(data.toString());
 else if(path==='/worker/fail')finish(data.toString());
 else if(path==='/worker/done'){
   const stats=JSON.parse(data.toString());stats.wallSeconds=+((performance.now()-started)/1000).toFixed(2);
   stats.selection=identity();stats.images=images;
   for(const f of stats.encode?.files||[])f.path=join(home,'outputs',f.name);
   console.log(JSON.stringify(stats,null,process.env.FORM3D_JSON?0:2));finish(null)
 }
 return true
});
const child=spawn(exe,['--headless','--no-first-run','--disable-background-networking','--disable-extensions','--autoplay-policy=no-user-gesture-required',
  '--enable-gpu','--ignore-gpu-blocklist','--use-angle='+(v.software?'swiftshader':'d3d11'),
  ...(v.software?['--enable-unsafe-swiftshader']:[]),'--disable-renderer-backgrounding','--disable-background-timer-throttling',
  '--window-size='+cmd.size.join(','),'--user-data-dir='+join(temp,'engine'),'--disk-cache-dir='+join(temp,'cache'),
  '--disk-cache-size=1048576','--disable-gpu-shader-disk-cache','http://127.0.0.1:'+server.address().port+(native?'/native-engine.html':'/engine.html')],
  {windowsHide:true,env,stdio:['ignore','ignore','pipe']});
child.stderr.on('data',b=>{const s=b.toString();processError=(processError+s).slice(-1200);if(/Uncaught|THREE.WebGLProgram|VALIDATE_STATUS/.test(s)){console.error(s.slice(-1700));finish('WebGL 程序加载失败')}});
child.on('error',e=>finish(e.message));
child.on('exit',code=>finish('渲染进程退出 '+code));
refresh();
const error=await wait;
clearTimeout(timer);
child.kill();server.closeAllConnections();server.close();
if(error){console.error(error,processError);process.exitCode=1}

