import {prepareLesson} from './prepare13.mjs';
import {serve,code,home,env,config,temp,python,read,target,identity,ensureCurrent,native} from './runtime.mjs';
export {home,env,config,temp} from './runtime.mjs';
import {existsSync,statSync,readFileSync,writeFileSync,createReadStream,readdirSync,mkdirSync} from 'node:fs';
import {dirname,join,resolve,extname,basename} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn,execFileSync} from 'node:child_process';
import {once} from 'node:events';
import {randomUUID} from 'node:crypto';
import {extend} from './shelf.mjs';
import {analyseVoice} from './prosody.mjs';
import {settings} from './direction.mjs';
import {setup,views} from './timeline.mjs';

const voice=target.voice;
export const library=native?null:extend(read(target.files['expressions.json'].path),read(target.files['gestures11.json'].path));
const projects=join(home,'projects');
export const ff=config.ffmpeg||'ffmpeg';
export const defaultId=native?'native':basename(target.files['reference.face.json'].path,'.face.json');
const allowed=new Set(['index.html','studio.css','studio.mjs','engine.html','worker.mjs','clock.mjs',
  'timeline.mjs','stage.mjs','presenter.mjs','behavior.mjs','continuity.mjs','direction.mjs','shelf.mjs',
  'editor.mjs','charts13.mjs','lecture.mjs','lessonEditor.mjs','interaction.mjs','board.mjs',
  'pixels.mjs','native.html','native.mjs','viewer.mjs','native-worker.mjs','native-engine.html',
  ...['materials','actor','nyxie','fusion02','tracking','body','player11','reactionRig14','reactions14'].map(name=>'roles/nyxie/'+name+'.mjs')]);
const assets=new Map([['actor.glb',target.files.runtime.path]]);
if(!native)assets.set('roles/nyxie/profile.json',join(code,'roles/nyxie/profile.json'));
if(!native)assets.set('roles/nyxie/fusion02-fit.mjs',join(code,'../../assets/presenter/fusion02-fit.mjs'));
if(!native)for(const name of ['expressions.json','gestures11.json','gestures11.bin','ears.bin','sheen.png','foldOffsets.bin','seamSeeds.bin','seamKernel.bin'])
  assets.set(name,target.files[name].path);
export function catalog(){
  return native?target.nativeClips.map((name,i)=>({code:String(i),title:name})):
    Object.keys(library.clips).map(code=>({code,kind:library.kinds[code],peak:library.peaks[code]}))
}
export function candidates(){
  if(native)return [{id:defaultId,title:target.label}];
  const entries=[{id:defaultId,base:voice,title:defaultId}];
  for(const dir of [voice,projects]) {
    if(!existsSync(dir))continue;
    for(const filename of readdirSync(dir)){
      if(!filename.endsWith('.face.json'))continue;
      const id=filename.slice(0,-10);
      if(!/^[\p{L}\p{N}_-]+$/u.test(id)||entries.some(e=>e.id===id))continue;
      if(existsSync(join(dir,id+'.wav')))entries.push({id,base:dir,title:id})
    }
  }
  return entries
}
const analysed=new Map();
export function find(id){
  if(native){
    if(id!==defaultId)throw Error('此角色尚未绑定有声表演');
    return {id,perf:{template:{size:[1280,720]},direction:{},mouth:{Jaw_Open:{length:14400}}}}
  }
  const p=candidates().find(e=>e.id===id);
  if(!p)throw Error('没有这段有声表演 '+id);
  const perf=read(join(p.base,id+'.face.json'));
  const wav=join(p.base,id+'.wav');
  delete perf.wav;
  const sig=[statSync(wav).mtimeMs,statSync(join(p.base,id+'.face.json')).mtimeMs].join(':');
  if(analysed.get(id)?.sig!==sig){
    if(analysed.size>=16)analysed.delete(analysed.keys().next().value);
    analysed.set(id,{sig,data:analyseVoice(readFileSync(wav),perf.timing)})
  }
  perf.prosody=analysed.get(id).data;
  const notes=join(projects,id+'.acting.json');
  if(existsSync(notes)){
    const old=read(notes);
    if(old.lines?.every((line,i)=>line===perf.script[i]?.text)&&old.lines.length===perf.script.length)
      perf.direction=settings(old)
  }
  return {perf,wav,title:p.title,id}
}
export function reply(res,data,code=200){
  res.writeHead(code,{'Content-Type':'application/json;charset=utf-8','Cache-Control':'no-store'});
  res.end(JSON.stringify(data))
}
async function request(req,max=33000000){
  const parts=[];let size=0;
  for await(const b of req){size+=b.length;if(size>max)throw Error('请求体过大');parts.push(b)}
  return JSON.parse(Buffer.concat(parts).toString('utf8'))
}
function file(req,res,filename){
  const mime={'.glb':'model/gltf-binary','.png':'image/png','.bin':'application/octet-stream','.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.json':'application/json; charset=utf-8','.wav':'audio/wav','.mp4':'video/mp4','.mov':'video/quicktime','.srt':'application/x-subrip'};
  const n=statSync(filename).size;
  const headers={'Content-Type':mime[extname(filename)],'Accept-Ranges':'bytes','Cache-Control':'no-cache'};
  const range=/^bytes=(\d+)-(\d*)$/.exec(req.headers.range||'');
  const start=range?Number(range[1]):0,end=range?.[2]?Math.min(n-1,Number(range[2])):n-1;
  if(start>end){res.writeHead(416);res.end();return}
  if(range)headers['Content-Range']='bytes '+start+'-'+end+'/'+n;
  res.writeHead(range?206:200,{...headers,'Content-Length':end-start+1});
  if(req.method==='HEAD')res.end();
  else createReadStream(filename,{start,end}).on('error',()=>res.destroy()).pipe(res)
}
export function cleanOptions(o={}){
  const opt=settings(o);
  for(const [k,v,low,high] of [['anchor',0,-.33,.33],['yaw',0,-70,70],['mouth',1,0,1.75],['expression',1,0,1.75]]){
    opt[k]=o[k]??v;
    if(!Number.isFinite(opt[k])||opt[k]<low||opt[k]>high)throw Error('参数超出范围 '+k)
  }
  opt.view=o.view??'auto';opt.collide=o.collide!==false;
  if(opt.view!=='auto'&&!Object.hasOwn(views,opt.view))throw Error('机位错误');
  return opt
}
const outputDir=join(home,'outputs');

const jobs=new Map();
function createExport(input){
  if(jobs.size)throw Error('已有任务正在导出');
  ensureCurrent();
  const {perf,wav,id}=find(input.id);
  const options=native?(input.options||{}):cleanOptions({...perf.direction,...input.options});
  const spec=native?{fps:24,count:Math.ceil(input.seconds*24)}:setup(perf,library,options);
  const {count,fps}=spec,duration=count/fps;
  if(!Number.isInteger(count)||count<1||(native&&count>14400))throw Error('导出时长无效');
  const [w,h]=input.size??perf.template.size;
  const fmt=input.format??'mp4';
  const bg=input.background??perf.template.background??'#FFFFFF';
  if(!['mp4','mov','both'].includes(fmt)||![w,h].every(v=>Number.isInteger(v)&&v%2===0&&v>=320&&v<=3840)||!/^#[0-9a-f]{6}$/i.test(bg))throw Error('导出格式有误');
  const key=randomUUID(),started=performance.now();
  const name=input.name||(id===defaultId?target.character+'-'+target.version:id);
  if(!/^[\p{L}\p{N}_-]{1,74}$/u.test(name))throw Error('请用文字、数字或短横线命名');
  mkdirSync(outputDir,{recursive:true});
  let stem=name;
  for(let i=2;['.mp4','-alpha.mov'].some(end=>existsSync(join(outputDir,stem+end)));i++)stem=name+'-'+String(i).padStart(2,'0');
  const paths=[],filters=[],args=['-nostdin','-n','-hide_banner','-loglevel','error','-filter_complex_threads','3',
    '-f','rawvideo','-pix_fmt','rgba','-s',w+'x'+h,'-framerate',String(fps),'-i','pipe:0'];
  if(wav)args.push('-i',wav);
  if(fmt==='both')filters.push('[0:v]vflip,split=2[plain][cut]');
  else filters.push('[0:v]vflip'+(fmt==='mp4'?'[plain]':'[cut]'));
  if(fmt!=='mov'){
    filters.push('color=c=0x'+bg.slice(1)+':s='+w+'x'+h+':r='+fps+',format=rgb24[bg]',
      '[bg][plain]overlay=format=rgb:alpha=straight:shortest=1,format=rgb24,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[opaque]')
  }
  if(fmt!=='mp4')filters.push('[cut]scale=out_color_matrix=bt709:out_range=tv,format=yuva444p10le[alpha]');
  args.push('-filter_complex',filters.join(';'));
  for(const alpha of [false,true]){
    if(alpha?fmt==='mp4':fmt==='mov')continue;
    const filepath=join(outputDir,stem+(alpha?'-alpha.mov':'.mp4'));
    paths.push(filepath);
    args.push('-map',alpha?'[alpha]':'[opaque]',...(wav?['-map','1:a:0','-af','apad','-ar','48000']:['-an']),'-t',String(duration),
      '-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-color_range','tv','-threads','5');
    if(alpha)args.push('-c:v','prores_ks','-profile:v','4','-alpha_bits','16','-vendor','apl0','-c:a','pcm_s24le');
    else args.push('-c:v','libx264','-crf','15','-preset','veryfast','-movflags','+faststart','-c:a','aac','-b:a','192k');
    args.push(filepath)
  }
  const child=spawn(ff,args,{env,windowsHide:true,stdio:['pipe','ignore','pipe']});
  const job={key,child,id,w,h,options,paths,count,fps,started,expected:0,errors:'',busy:false};
  child.stderr.on('data',b=>job.errors=(job.errors+b.toString()).slice(-1600));
  child.stdin.on('error',e=>{job.errors+=' '+e.message});
  job.done=new Promise(ok=>{child.on('error',e=>{job.errors+=e.message;ok(-1)});child.on('close',ok)});
  jobs.set(key,job);
  ping(job);
  return {key,count,fps,options,size:[w,h],format:fmt}
}
function stop(job){
  clearTimeout(job.timer);jobs.delete(job.key);
  if(job.child.exitCode===null)job.child.kill();
}
function ping(job){
  clearTimeout(job.timer);
  job.timer=setTimeout(()=>stop(job),120000);job.timer.unref()
}
async function append(job,req,frame){
  if(job.busy||frame!==job.expected||frame>=job.count)throw Error('视频帧顺序不正确');
  const total=job.w*job.h*4;
  if(Number(req.headers['content-length'])!==total)throw Error('画面尺寸有误');
  job.busy=true;
  try{
    const pipe=job.child.stdin;
    let seen=0;
    for await(const block of req){
      if(pipe.destroyed)throw Error(job.errors||'编码器已关闭');
      seen+=block.length;
      if(!pipe.write(block))await once(pipe,'drain');
    }
    if(seen!==total)throw Error('帧数据未传完');
    job.expected++;ping(job);
    return {received:job.expected}
  }catch(e){stop(job);throw e}
  finally{job.busy=false}
}
async function finish(job){
  if(job.expected!==job.count||job.busy)throw Error('帧不完整');
  job.child.stdin.end();
  const status=await job.done;
  clearTimeout(job.timer);jobs.delete(job.key);
  if(status!==0)throw Error(job.errors||'编码失败');
  const duration=job.count/job.fps,files=[];
  for(const path of job.paths){
    const {streams}=JSON.parse(execFileSync(config.ffprobe||'ffprobe',['-v','error','-show_streams','-of','json',path],{windowsHide:true}));
    const v=streams.find(t=>t.codec_type==='video'),a=streams.find(t=>t.codec_type==='audio');
    if((!native&&!a)||!v||+v.nb_frames!==job.count||v.width!==job.w||v.height!==job.h||(!native&&Math.abs(+a.duration-duration)>.03)||Math.abs(+v.duration-duration)>.001||
       (path.endsWith('.mov')?!v.pix_fmt.startsWith('yuva444'):v.codec_name!=='h264'))throw Error('导出的视频规格或音画长度不一致');
    files.push({name:basename(path),codec:v.codec_name,pixel:v.pix_fmt,bytes:statSync(path).size,rate:a?.sample_rate})
  }
  return {files,seconds:(performance.now()-job.started)/1000,frames:job.count,duration,width:job.w,height:job.h}
}
let composing=false;
export async function compose({name='',text,voice='silverwolf'}){
  if(composing)throw Error('已有台词正在合成');
  if(typeof text!=='string'||!/[\u3400-\u9fff]/u.test(text))throw Error('请先写一段中文台词');
  if(/[a-zA-Z0-9]/.test(text))throw Error('请把数字和外语改写成中文读法');
  name=name.trim()||('Nyxie-'+Date.now());
  if(!/^[\p{L}\p{N}_-]{1,72}$/u.test(name))throw Error('请用文字、数字或短横线为片段命名');
  if(candidates().some(e=>e.id===name))throw Error('已有同名表演，请更换片名');
  composing=true;
  try{
    const script=join(temp,'text-'+randomUUID()+'.json');
    writeFileSync(script,JSON.stringify({name,text,voice}),'utf8');
    const sub=spawn(python,['-X','utf8','-B',join(code,'compose.py'),script],{cwd:home,windowsHide:true,env,stdio:['ignore','pipe','pipe']});
    let tail='';
    for(const pipe of [sub.stdout,sub.stderr]){
      pipe.setEncoding('utf8');
      pipe.on('data',s=>{tail=(tail+s).slice(-750)});
    }
    const [status]=await once(sub,'close');
    if(status!==0)throw Error('配音失败。'+tail.trim().split('\n').slice(-2).join(' '));
    const prepared=find(name);
    return {id:prepared.id,seconds:prepared.perf.mouth.Jaw_Open.length/prepared.perf.fps}
  }finally{composing=false}
}

export function saveDirection(id,perf,direction){
  setup(perf,library,direction);
  mkdirSync(projects,{recursive:true});
  writeFileSync(join(projects,id+'.acting.json'),JSON.stringify({...direction,lines:perf.script.map(c=>c.text)},null,2)+'\n','utf8')
}
export async function studio(port=0,special){
  const server=await serve(port,async(req,res,pathname)=>{
    try{
      const p=decodeURIComponent(pathname);
      if(special&&await special(req,res,p))return true;
      if(req.method==='POST'){
        if(req.headers.origin&&req.headers.origin!=='http://'+req.headers.host)throw Error('本地请求来源不符');
        if(native&&/^\/api\/(compose|lecture|direction)$/.test(p))throw Error('此角色未绑定表演配置');
        if(p==='/api/export'){reply(res,createExport(await request(req)));return true}
        if(p==='/api/lecture'){
          const {id,options,files,preferences}=await request(req);
          const {perf}=find(id);
          const base=settings(options??perf.direction);
          const result=await prepareLesson(perf,base,files,preferences);
          reply(res,result);return true
        }
        if(p==='/api/direction'){
          const input=await request(req),{perf,id}=find(input.id);
          const direction=settings(input);
          saveDirection(id,perf,direction);
          reply(res,{id,...direction});return true
        }
        if(p==='/api/compose'){reply(res,await compose(await request(req)));return true}
        const [,key,task]=p.match(/^\/api\/export\/([a-z0-9-]+)\/(finish|cancel|\d+)$/)||[];
        const job=jobs.get(key);
        if(!job)throw Error('没有对应的导出任务');
        if(task==='cancel'){stop(job);reply(res,{cancelled:true})}
        else if(task==='finish')reply(res,await finish(job));
        else reply(res,await append(job,req,+task));
        return true
      }
      const page=p==='/'?(native?'native.html':'index.html'):p.slice(1);
      if(p==='/api/studio')reply(res,{...identity(),actions:catalog(),take:native?null:defaultId});
      else if(assets.has(page)){
        ensureCurrent();file(req,res,assets.get(page))
      }
      else if(allowed.has(page))file(req,res,join(code,page));
      else if(p==='/api/list')reply(res,candidates().map(({id,title})=>({id,title})));
      else if(p.startsWith('/api/performance/'))reply(res,find(p.slice(17)).perf);
      else if(p.startsWith('/api/voice/'))file(req,res,find(p.slice(11)).wav);
      else if(/^\/outputs\/[\p{L}\p{N}_-]+\.(mp4|mov)$/u.test(p))file(req,res,join(outputDir,basename(p)));
      else return false;
      return true
    }catch(e){if(!res.headersSent)reply(res,{error:e.message},400);else res.destroy();return true}
  });
  server.on('close',()=>{for(const j of jobs.values())stop(j)});
  return server
}
if(process.argv[1]&&resolve(process.argv[1])===fileURLToPath(import.meta.url)){
  const port=Number(process.argv[2]??config.studioPort??8420);
  let server;
  try{server=await studio(port)}
  catch(error){
    if(error.code!=='EADDRINUSE'||process.argv[2]!==undefined)throw error;
    server=await studio(0)
  }
  const status=identity(),url='http://127.0.0.1:'+server.address().port+'/';
  if(process.env.FORM3D_LAUNCHER==='1')console.log(status.label+' · '+status.version+'\n'+url);
  else console.log(JSON.stringify({...status,url}))
}

