import {bakeStore} from './physics-store.mjs';
import {prepareLesson} from './prepare13.mjs';
import {serve,code,home,env,config,temp,python,read,target,identity,ensureCurrent,currentIdentity,native} from './runtime.mjs';
export {home,env,config,temp} from './runtime.mjs';
import {linkSync,unlinkSync,existsSync,statSync,readFileSync,writeFileSync,createReadStream,readdirSync,mkdirSync} from 'node:fs';
import {dirname,join,resolve,extname,basename} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn,execFileSync} from 'node:child_process';
import {once} from 'node:events';
import {randomUUID} from 'node:crypto';
import {extend} from './shelf.mjs';
import {analyseVoice} from './prosody.mjs';
import {settings} from './direction.mjs';
import {commitDirection,fileVersion} from './direction-store.mjs';
import {effects,fitEdition,listenWave} from './roles/nyxie/styles.mjs';
import {setup,views} from './timeline.mjs';
import {checkExportSources} from './export-guard.mjs';
import {dressingRoom,supported as canDress,savedLooks} from './dressing-server.mjs';
import {styleRequest,refreshStyles} from './style-server.mjs';

const voice=target.voice;
export const library=native?null:extend(read(target.files['expressions.json'].path),read(target.files['gestures11.json'].path));
const projects=join(home,'projects');
export const ff=config.ffmpeg||'ffmpeg';
export const defaultId=native?'native':basename(target.files['reference.face.json'].path,'.face.json');
// The browser allowlist and physics cache must include the same role modules.
const reactionFiles = [
  'reactionMath', 'reactionActing', 'reactionTouch', 'reactionSleeves', 'garmentShader', 'reactionTrim', 'reactionSeams', 'reactionRig14'
].map(name => 'roles/nyxie/' + name + '.mjs');
const allowed=new Set([...reactionFiles,
  'index.html','studio.css','studio.mjs','engine.html','worker.mjs','clock.mjs','capture.mjs','capture-worker.mjs',
  'capture-clock.mjs','recording.mjs','timeline.mjs','stage.mjs','finish.mjs','presenter.mjs','turn.mjs','source-views.mjs','behavior.mjs','continuity.mjs','direction.mjs','shelf.mjs',
  'editor.mjs','charts13.mjs','lecture.mjs','lessonEditor.mjs','interaction.mjs','board.mjs',
  'motion/springs.mjs','motion/hair-fit.mjs','motion/hair-springs.mjs','motion/palette.mjs','motion/rig.mjs','motion/cloth.mjs','motion/contact.mjs',
  'motion/bounds.mjs','motion/schedule.mjs','motion/solver-worker.mjs',
  'motion/inspection.mjs','motion/check.mjs','motion/mesh-strain.mjs','motion/joint-fit.mjs','motion/drape.mjs',
  'motion/ground.mjs',
  'motion/mesh-gpu.mjs','motion/physics-take.mjs','motion/mesh-contact.wasm','motion/mesh-contacts.mjs','motion/layer-fit.mjs','motion/mesh-feedback.mjs',
  'motion/native-check.mjs','motion/contact-audit.mjs','motion/mesh-kernel.mjs','motion/mesh-preview.mjs','motion/mesh-worker.mjs',
  'motion/live-fit.mjs','motion/fit-area.mjs','motion/fit-query.wasm','motion/fit-surface.mjs','motion/fit-pose.mjs','motion/playback.mjs',
  'pixels.mjs','native.html','native.mjs','viewer.mjs','native-worker.mjs','native-engine.html',
  'style-panel.mjs','style-panel.css',
  ...['fit02-motion','fit02-acting','fit02-hair','fit02-cloth','fit02-accents'].map(name=>'roles/nyxie/'+name+'.mjs'),
  ...['materials','styles','anime','anime-portrait','illustration','cel-hair','fit02-illustration','outfit-ink','hand-drawn','actor','nyxie','skirt','stance','trimFit','fusion02','portrait','hairpin','tracking','body','player11','reactions14'].map(name=>'roles/nyxie/'+name+'.mjs')]);
const assets=new Map([['actor.glb',target.files.runtime.path]]);
// Only expose the vision runtime, never an entire dependency or models directory.
if(!native){
  allowed.add('dressing.mjs');
  allowed.add('closet.mjs');
  for(const page of ['facetrack.html','facetrack.css','facetrack.mjs','face-worker.mjs','face-input.mjs','face-take.mjs',
    'face-expression.mjs','face-response.mjs','live-motion.mjs','upper-worker.mjs','upper-capture.mjs','upper-motion.mjs',
    'roles/nyxie/upper-rig.mjs','roles/nyxie/expressive-fit.mjs'])
    allowed.add(page);
  const {vision=join(config.modules||resolve(code,'../..'),'node_modules/@mediapipe/tasks-vision'),
    model=join(vision,'face_landmarker.task')}=config.faceCapture??{};
  assets.set('face-assets/face_landmarker.task',model);
  for(const [key,name] of [['pose','pose_landmarker_lite.task'],['hands','hand_landmarker.task']]){
    const path=config.faceCapture?.[key]||join(dirname(model),name);
    if(existsSync(path))assets.set('face-assets/'+name,path);
  }
  assets.set('face-assets/vision_bundle.mjs',join(vision,'vision_bundle.mjs'));
  for(const variant of ['','nosimd_','module_'])for(const ext of ['js','wasm']){
    const path='wasm/vision_wasm_'+variant+'internal.'+ext;
    assets.set('face-assets/'+path,join(vision,path));
  }
}
if(native)assets.set('three-vrm.mjs',resolve(config.modules||join(code,'../..'),'node_modules/@pixiv/three-vrm/lib/three-vrm.module.js'));
if(!native)assets.set('roles/nyxie/profile.json',join(code,'roles/nyxie/profile.json'));
if(!native)assets.set('roles/nyxie/fusion02-fit.mjs',join(code,'../../assets/presenter/fusion02-fit.mjs'));
if(!native)for(const name of ['expressions.json','gestures11.json','sheen.png'])
  assets.set(name,target.files[name].path);
if(!native)for(const key of ['gestures11','ears','foldOffsets','seamSeeds','seamKernel'])
  assets.set('api/actor-data/'+key,target.files[key+'.bin'].path);
if(!native)for(const key of ['nyxieSeams18','nyxieEyeContact'])
  assets.set('roles/nyxie/'+key+'.wasm',join(code,'roles/nyxie',key+'.wasm'));
export function catalog(){
  return native?target.nativeClips.map((name,i)=>({code:String(i),title:name})):
    [...(fitEdition(target.version)?[listenWave]:[]),
     ...Object.keys(library.clips).map(code=>({code,kind:library.kinds[code],peak:library.peaks[code]}))]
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
function takeFiles(id){
  const p=candidates().find(e=>e.id===id);
  if(!p)throw Error('没有这段有声表演 '+id);
  const inputs=[join(p.base,id+'.face.json'),join(p.base,id+'.wav')];
  return {title:p.title,inputs,notes:join(projects,id+'.acting.json')}
}
export function find(id){
  if(native){
    if(id!==defaultId)throw Error('此角色尚未绑定有声表演');
    return {id,perf:{template:{size:[1280,720]},direction:{},mouth:{Jaw_Open:{length:14400}}}}
  }
  const {inputs,notes,title}=takeFiles(id),wav=inputs[1];
  const files=[...inputs,notes];
  const versions=files.map(fileVersion);
  const perf=read(inputs[0]);
  delete perf.wav;
  const sig=JSON.stringify([inputs,...versions.slice(0,2)]);
  if(analysed.get(id)?.sig!==sig){
    if(analysed.size>=16)analysed.delete(analysed.keys().next().value);
    analysed.set(id,{sig,data:analyseVoice(readFileSync(wav),perf.timing)})
  }
  perf.prosody=analysed.get(id).data;
  let revision='';
  if(versions[2]!=='-'){
    const old=read(notes);
    revision=old._revision??'';
    if(old.lines?.every((line,i)=>line===perf.script[i]?.text)&&old.lines.length===perf.script.length)
      perf.direction=settings(old)
  }
  if(files.some((file,i)=>fileVersion(file)!==versions[i]))throw Error('表演资料已改变，请重新载入');
  perf.directionVersion=[...versions,revision];
  return {perf,wav,title,id,inputs}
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
  const mime={'.wasm':'application/wasm','.glb':'model/gltf-binary','.png':'image/png','.bin':'application/x-form3d-buffer','.html':'text/html; charset=utf-8','.css':'text/css; charset=utf-8','.mjs':'text/javascript; charset=utf-8','.json':'application/json; charset=utf-8','.wav':'audio/wav','.mp4':'video/mp4','.mov':'video/quicktime','.srt':'application/x-subrip'};
  const n=statSync(filename).size;
  mime['.js']='text/javascript; charset=utf-8';
  mime['.task']='application/octet-stream';
  const headers={'Content-Type':mime[extname(filename)],'Accept-Ranges':'bytes','Cache-Control':'no-cache'};
  if(extname(filename)==='.bin'){
    headers['Content-Disposition']='inline';
    headers['X-Content-Type-Options']='nosniff';
  }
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
  opt.style=o.style??target.defaultStyle??'standard';
  Object.assign(opt,effects(opt.style,o.style==null?{...target.defaultEffects,...o}:o));
  if(opt.view!=='auto'&&!Object.hasOwn(views,opt.view))throw Error('机位错误');
  return opt
}
const defaultOutputDir=join(home,'outputs');

// Cache namespace changes with model revision or physical solver semantics.
const physicsVersion=JSON.stringify(['take-1',target.project?.rev,
  Object.entries(target.files).map(([name,f])=>[name,f.size,f.mtime]),
  ['motion/mesh-contact.wasm','motion/mesh-kernel.mjs','motion/rig.mjs','motion/springs.mjs',
   'motion/cloth.mjs','motion/physics-take.mjs',
   ...(!native?['roles/nyxie/nyxie.mjs','roles/nyxie/skirt.mjs',...reactionFiles]:[])
  ].map(path=>statSync(join(code,path)).mtimeMs)]);
const engineVersion=JSON.stringify([...allowed].filter(n=>n.endsWith('.mjs')||n.endsWith('.wasm'))
  .map(n=>[n,statSync(join(code,n),{throwIfNoEntry:false})?.mtimeMs]));
const jobs=new Map();
// Input consists of complete H.264 access units, without B-frame reordering.
// Use a rational MP4 timebase so minute-long takes keep exact 60 Hz timing.
export function captureArgs(path,wav,count){
  return ['-nostdin','-n','-hide_banner','-loglevel','error','-r','60','-f','h264','-i','pipe:0',
    ...(wav?['-i',wav]:[]),'-map','0:v:0','-c:v','copy','-video_track_timescale','60000',
    '-bsf:v','h264_metadata=video_full_range_flag=0:colour_primaries=1:transfer_characteristics=1:matrix_coefficients=1',
    ...(wav?['-map','1:a:0','-af','apad','-ar','48000','-c:a','aac','-b:a','192k']:['-an']),
    '-t',String(count/60),path]
}
function createExport(input,outputDir=defaultOutputDir,comparison=null){
  if(jobs.size)throw Error('已有任务正在导出');
  const {perf,wav,id,inputs}=find(input.id);
  if(input.directionVersion && JSON.stringify(input.directionVersion)!==JSON.stringify(perf.directionVersion))
    throw Error('表演资料已改变，请重新载入');
  const sources={comparison,inputs,version:perf.directionVersion};
  const options=native?{...target.defaultEffects,...input.options}:cleanOptions({...perf.direction,...input.options});
  const spec=native?{fps:24,count:Math.ceil(input.seconds*24)}:setup(perf,library,options);
  const fmt=input.format??'mp4';
  const recording=fmt==='capture60';
  const fps=recording?60:spec.fps;
  const reel=input.reelFrames!=null;
  if(reel&&(!recording||!Number.isInteger(input.reelFrames)||input.reelFrames>36000))throw Error('动作采样长度或格式无效');
  const count=reel?input.reelFrames:recording?Math.ceil((native?input.seconds:spec.duration)*fps-1e-8):spec.count;
  const duration=count/fps;
  if(!Number.isInteger(count)||count<1||(native&&duration>600))throw Error('导出时长无效');
  const [w,h]=input.size??perf.template.size;
  const bg=input.background??perf.template.background??'#FFFFFF';
  if(!['mp4','mov','both','capture60'].includes(fmt)||![w,h].every(v=>Number.isInteger(v)&&v%2===0&&v>=320&&v<=3840)||!/^#[0-9a-f]{6}$/i.test(bg))throw Error('导出格式有误');
  if(recording&&(Math.max(w,h)>1920||Math.min(w,h)>1080))throw Error('实时录制支持最高 1920 × 1080 或竖屏 1080 × 1920');
  if(input.bakeOnly)return {size:[w,h],format:fmt,count,fps,options,bakeOnly:true};
  const key=randomUUID(),started=performance.now();
  const name=input.name||(id===defaultId?target.character+'-'+target.version:id);
  if(!/^[\p{L}\p{N}_-]{1,74}$/u.test(name))throw Error('请用文字、数字或短横线命名');
  mkdirSync(outputDir,{recursive:true});
  let stem=name;
  for(let i=2;['.mp4','-alpha.mov'].some(end=>existsSync(join(outputDir,stem+end)));i++)stem=name+'-'+String(i).padStart(2,'0');
  const paths=[];
  if(recording){
    paths.push(join(outputDir,stem+'.mp4'));
    return launchExport(captureArgs(paths[0],reel?null:wav,count),{key,id,w,h,options,paths,count,fps,started,fmt,bg,recording,reel,sources})
  }
  const filters=[],args=['-nostdin','-n','-hide_banner','-loglevel','error','-filter_complex_threads','3',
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
  return launchExport(args,{key,id,w,h,options,paths,count,fps,started,fmt,bg,recording,sources})
}
function launchExport(args,spec){
  const {key,count,fps,options,w,h,fmt,bg}=spec;
  const staged=spec.paths.map(path=>join(dirname(path),'.'+key+'.part'+extname(path)));
  const command=args.map(value=>spec.paths.includes(value)?staged[spec.paths.indexOf(value)]:value);
  const child=spawn(ff,command,{env,windowsHide:true,stdio:['pipe','ignore','pipe']});
  const job={...spec,child,staged,expected:0,errors:'',busy:false};
  child.stderr.on('data',b=>job.errors=(job.errors+b.toString()).slice(-1600));
  child.stdin.on('error',e=>{job.errors+=' '+e.message});
  job.done=new Promise(ok=>{child.on('error',e=>{job.errors+=e.message});child.on('close',ok)});
  jobs.set(key,job);
  ping(job);
  return {key,count,fps,options,size:[w,h],format:fmt,background:bg}
}
function release(job){
  clearTimeout(job.timer);
  if(!jobs.delete(job.key))return;
  for(const path of job.staged){
    try{unlinkSync(path)}catch(e){if(e.code!=='ENOENT')console.warn('临时视频清理失败',e.message)}
  }
}
async function stop(job){
  clearTimeout(job.timer);
  if(!job.cancelled){
    job.cancelled=true;
    if(job.child.exitCode===null)job.child.kill()
  }
  await job.done;
  release(job)
}
function ping(job){
  clearTimeout(job.timer);
  job.timer=setTimeout(()=>stop(job),120000);job.timer.unref()
}
async function append(job,req,frame){
  if(job.cancelled||job.finishing||job.busy||frame!==job.expected||frame>=job.count)throw Error('视频帧顺序不正确');
  const length=Number(req.headers['content-length']);
  const total=job.recording?length:job.w*job.h*4;
  if(length!==total||total<1||total>job.w*job.h*4)throw Error('画面尺寸有误');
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
    if(job.cancelled)throw Error('任务已停止');
    job.expected++;ping(job);
    return {received:job.expected}
  }catch(e){await stop(job);throw e}
  finally{job.busy=false}
}
async function finish(job){
  if(job.cancelled||job.finishing||job.expected!==job.count||job.busy)throw Error('导出任务已停止、正在收尾或帧不完整');
  job.finishing=true;
  job.child.stdin.end();
  const status=await job.done;
  try{
    if(job.cancelled)throw Error('导出已停止');
    if(status!==0)throw Error(job.errors||'编码失败');
    return await publishFilm(job)
  }finally{release(job)}
}
async function publishFilm(job){
  const duration=job.count/job.fps,files=[],written=(performance.now()-job.started)/1000;
  for(const [i,path] of job.staged.entries()){
    const {streams}=JSON.parse(execFileSync(config.ffprobe||'ffprobe',['-v','error','-show_streams','-of','json',path],{windowsHide:true}));
    const v=streams.find(t=>t.codec_type==='video'),a=streams.find(t=>t.codec_type==='audio');
    const audioExpected=!native&&!job.reel;
    if(audioExpected!==!!a||!v||+v.nb_frames!==job.count||v.width!==job.w||v.height!==job.h||(job.recording&&v.avg_frame_rate!=='60/1')||(audioExpected&&Math.abs(+a.duration-duration)>.03)||Math.abs(+v.duration-duration)>.001||
       (path.endsWith('.mov')?!v.pix_fmt.startsWith('yuva444'):v.codec_name!=='h264'))throw Error('导出的视频规格或音画长度不一致');
    files.push({name:basename(job.paths[i]),codec:v.codec_name,pixel:v.pix_fmt,bytes:statSync(path).size,rate:a?.sample_rate})
  }
  await checkExportSources(job,ensureCurrent,find);
  // Verify both streams before making either visible. No replacement on collision.
  const linked=[];
  try{
    for(const [i,path] of job.paths.entries()){
      linkSync(job.staged[i],path);linked.push(path)
    }
  }catch(error){
    for(const path of linked)unlinkSync(path);
    throw error
  }
  return {files,seconds:(performance.now()-job.started)/1000,frames:job.count,duration,width:job.w,height:job.h,
    ...(job.recording?{writeSeconds:written}:null)}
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

export function saveDirection(id,perf,direction,expected=perf.directionVersion){
  setup(perf,library,direction);
  return commitDirection(env,takeFiles(id),expected,{...direction,lines:perf.script.map(c=>c.text)})
}
export async function studio(port=0,special,comparison=null){
  const dressing=dressingRoom();
  const outputDir=comparison?.spec?.outputDir??defaultOutputDir;
  const physics=bakeStore(join(process.env.FORM3D_STUDIO_HOME||join(code,'../../artifacts/form3d-studio'),target.character,'physics',target.version));
  const server=await serve(port,async(req,res,pathname)=>{
    try{
      const p=decodeURIComponent(pathname);
      if(/^\/api\/(compose|lecture|direction|performance)(\/|$)/.test(p))await ensureCurrent();
      if(special&&await special(req,res,p))return true;
      if(p.startsWith('/api/physics/')&&await physics(req,res,p))return true;
      if(req.method==='POST'){
        if(req.headers.origin&&req.headers.origin!=='http://'+req.headers.host)throw Error('本地请求来源不符');
        if(p==='/api/styles'){
          const query=await request(req,128000);
          await styleRequest(query,res,reply);
          return true
        }
        if(p==='/api/dressing/fit'||p==='/api/dressing/save'){
          await dressing.handle(p.split('/').pop(),await request(req,2000000),res,reply);
          return true
        }
        if(native&&/^\/api\/(compose|lecture|direction)$/.test(p))throw Error('此角色未绑定表演配置');
        if(p==='/api/export'){
          const input=await request(req);
          await ensureCurrent();
          if(comparison?.other)await ensureCurrent(comparison.other,comparison.root);
          reply(res,{...createExport(input,outputDir,comparison),physicsVersion,engineVersion});return true
        }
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
          if(!Array.isArray(input.directionVersion))throw Error('请刷新工作台后再保存编排');
          const directionVersion=saveDirection(id,perf,direction,input.directionVersion);
          reply(res,{id,...direction,directionVersion});return true
        }
        if(p==='/api/compose'){reply(res,await compose(await request(req)));return true}
        const [,key,task]=p.match(/^\/api\/export\/([a-z0-9-]+)\/(finish|cancel|\d+)$/)||[];
        const job=jobs.get(key);
        if(!job)throw Error('没有对应的导出任务');
        if(task==='cancel'){await stop(job);reply(res,{cancelled:true})}
        else if(task==='finish')reply(res,await finish(job));
        else reply(res,await append(job,req,+task));
        return true
      }
      const page=p==='/'?(native?'native.html':'index.html'):p.slice(1);
      const other=comparison?.other;
      if(other&&p==='/comparison/actor.glb'){
        await ensureCurrent(other,comparison.root);
        file(req,res,other.files.runtime.path);
        return true
      }
      if(p==='/api/actor-data/face-fair'||(other&&p==='/comparison/api/actor-data/face-fair')){
        const source=p.startsWith('/comparison/')?other:target;
        const path=join(dirname(source.files.runtime.path),'Nyxie-Fusion02.fair.bin');
        if(!native&&source.version==='Fusion02'&&basename(source.files.runtime.path)==='Nyxie-Fusion02.glb'&&existsSync(path)){
          if(source===other)await ensureCurrent(other,comparison.root);
          await ensureCurrent();file(req,res,path)
        }else{res.writeHead(204);res.end()}
        return true
      }
      if(p==='/api/studio')await refreshStyles();
      if(p==='/api/dressing/catalog')await dressing.handle('catalog',{},res,reply);
      else if(p==='/api/studio')reply(res,{...await currentIdentity(),styleLibrary:true,actions:catalog(),take:native?null:defaultId,
        dressing:canDress?savedLooks().current:null});
      else if(assets.has(page)){
        await ensureCurrent();file(req,res,assets.get(page))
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
  server.on('close',()=>{dressing.close();for(const j of jobs.values())stop(j)});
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
