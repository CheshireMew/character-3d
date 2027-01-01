import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {readFile,stat} from 'node:fs/promises';
import {join} from 'node:path';
import {target,root,env} from './runtime.mjs';

const db=join(env.FORM3D_STUDIO_HOME||join(root,'artifacts/form3d-studio'),'style-library.sqlite3');
const originalSource=target.styleSource;
let previewing=false,stamp;

async function call(input){
  const job=spawn(env.FORM3D_PYTHON,['-X','utf8','-B','-m','form3d.studio.style_service'],
    {cwd:root,env,windowsHide:true,stdio:['pipe','pipe','pipe']});
  const text=[],errors=[];
  job.stdout.setEncoding('utf8').on('data',s=>text.push(s));
  job.stderr.setEncoding('utf8').on('data',s=>errors.push(s));
  job.stdin.on('error',()=>{});
  job.stdin.end(JSON.stringify(input));
  const [code]=await once(job,'close');
  const result=JSON.parse(text.join('')||'{}');
  if(code!==0||result.error)throw Error(result.error||errors.join('').slice(-1000)||'风格库不可用');
  return result
}
function sync(data){
  const current=data.defaults.realtime;
  if(!current)return;
  if(current.generation<(target.defaultGeneration??0))return;
  target.defaultGeneration=current.generation;
  target.defaultStyle=current.base;
  target.defaultEffects=current.settings;
  target.stylePreset=current.custom?{id:current.id,name:current.name,revision:current.revision}:undefined;
  target.styleSource=current.custom?'library':originalSource;
  env.FORM3D_SELECTION=JSON.stringify(target)
}
export async function refreshStyles(){
  // CLI changes should be visible after a reload, even in a long-lived Studio.
  const time=await stat(db,{bigint:true}).then(s=>s.mtimeNs,e=>{if(e.code!=='ENOENT')throw e;return null});
  if(stamp===time||time===null)return;
  sync(await call({action:'list'}));stamp=time
}
export async function styleRequest(input,res,reply){
  if(input.action==='preview'){
    if(previewing)throw Error('正在渲染静帧，请稍后再试');
    previewing=true;
    try{
      const {image}=await call(input);
      const png=await readFile(image);
      res.writeHead(200,{'Content-Type':'image/png','Cache-Control':'no-store'});
      res.end(png)
    }finally{previewing=false}
    return
  }
  const data=await call(input);
  if(data.defaults)sync(data);
  reply(res,data)
}
