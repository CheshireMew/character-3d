// Studio's offline WebGL process, with the evaluated Blender master as the only geometry.
import {spawn} from 'node:child_process';
import {existsSync,createReadStream,writeFileSync} from 'node:fs';
import {join,basename} from 'node:path';
import {studio} from './server.mjs';
import {code,config,env,read,temp,target} from './runtime.mjs';

const work=join(temp,'still'),dest=process.argv[2];
const plan=read(join(work,'shot.json')),parts=read(join(work,'parts.json'));
const exe=process.env.FORM3D_WEBGL||process.env.NYXIE_WEBGL||config.headless;
if(!exe||!existsSync(exe))throw Error('找不到演播室 WebGL 渲染器');
if(plan.style!==target.defaultStyle||plan.style!=='anime-partial')throw Error('Gold10 上色设置不一致');
const frames=new Set(Object.keys(plan.shots));
const files=new Map([['/worker.mjs',[join(code,'still-worker.mjs'),'text/javascript']],
                     ['/mesh.bin',[join(work,'mesh.bin'),'application/octet-stream']]]);
for(const key of [...frames].map(k=>k+'.png').concat(parts.map(p=>p.atlas).filter(Boolean)))
  files.set('/'+key,[join(work,key),'image/png']);
let finish,timer,child,log='';
const done=new Promise(r=>{finish=r});
const server=await studio(0,async(req,res,path)=>{
  if(files.has(path)){
    const [file,type]=files.get(path);
    res.writeHead(200,{'Content-Type':type,'Cache-Control':'no-store'});
    createReadStream(file).on('error',err=>{res.destroy();finish(err.message)}).pipe(res);
    return true;
  }
  if(path==='/proof.json'){
    res.setHeader('Content-Type','application/json');
    res.end(JSON.stringify({...plan,source:undefined,parts}));return true
  }
  if(!path.startsWith('/worker/'))return false;
  try{
    if(req.method!=='POST'||req.headers.origin!=='http://'+req.headers.host)throw Error('静帧来源不符');
    const chunks=[];for await(const c of req)chunks.push(c);
    const data=Buffer.concat(chunks),key=path.slice(8);
    if(key==='fail')throw Error(data.toString().slice(-1800));
    if(!frames.has(key))throw Error('机位不符 '+key);
    const [w,h]=plan.shots[key];
    if(data.toString('ascii',1,4)!=='PNG'||data.readUInt32BE(16)!==w||data.readUInt32BE(20)!==h)
      throw Error('静帧尺寸不符 '+key);
    writeFileSync(join(dest,basename(plan.source,'.blend')+'-'+key+'.png'),data);
    frames.delete(key);res.end('ok');if(!frames.size)finish();
  }catch(err){res.writeHead(400);res.end();finish(err.message)}
  return true;
});
try{
  child=spawn(exe,['--headless','--no-first-run','--disable-extensions','--disable-background-networking',
    '--enable-gpu','--ignore-gpu-blocklist','--use-angle=d3d11','--disable-renderer-backgrounding',
    '--user-data-dir='+join(work,'engine'),'--disk-cache-dir='+join(work,'cache'),'--disk-cache-size=1048576',
    'http://127.0.0.1:'+server.address().port+'/engine.html'],
    {windowsHide:true,env,stdio:['ignore','ignore','pipe']});
  child.stderr.on('data',buf=>{log=(log+buf).slice(-1600)});
  child.on('error',err=>finish(err.message));
  child.on('exit',code=>finish('静帧进程退出 '+code));
  timer=setTimeout(()=>finish('静帧未完成 '+[...frames].join(', ')),120000);
  const error=await done;if(error)throw Error(log+'\n'+error);
}finally{
  clearTimeout(timer);child?.kill();server.closeAllConnections();server.close();
}
