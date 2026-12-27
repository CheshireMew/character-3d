import {createServer} from 'node:http';
import {readFileSync,statSync,createReadStream,existsSync,mkdirSync} from 'node:fs';
import {dirname,join,resolve,relative,isAbsolute} from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

export const code=dirname(fileURLToPath(import.meta.url)),root=resolve(code,'../..');
export const read=file=>JSON.parse(readFileSync(file,'utf8').replace(/^\uFEFF/,''));
export const config=existsSync(join(root,'local.json'))?read(join(root,'local.json')):{};
const py=process.env.FORM3D_PYTHON||'python';
const flags={cwd:root,encoding:'utf8',windowsHide:true};
function select(){
  if(process.env.FORM3D_SELECTION)return JSON.parse(process.env.FORM3D_SELECTION);
  return JSON.parse(execFileSync(py,['-X','utf8','-B','-c',
    'from form3d.studio.registry import selection,require_ready,json; s=selection(); require_ready(s); print(json.dumps(s))'],flags))
}
export const target=select(),native=target.adapter==='native',home=target.home;
export const temp=join(root,'artifacts','.temp','form3d-studio',target.character,target.version);
mkdirSync(temp,{recursive:true});
export const python=process.env.FORM3D_SPEECH_PYTHON||config.speechPython||'python';
export const env={...process.env,FORM3D_SELECTION:JSON.stringify(target),FORM3D_PYTHON:py,
  TEMP:temp,TMP:temp,PYTHONDONTWRITEBYTECODE:'1',PYTHONIOENCODING:'utf-8'};
export function identity(){
  const {character,version,label,capabilities,adapter,project,files}=target;
  const changed=Object.entries(files).filter(([name,f])=>{
    try{
      const s=statSync(f.path,{bigint:true});
      return Number(s.size)!==f.size||String(s.mtimeNs)!==f.mtime
    }catch{return true}
  }).map(([name])=>name);
  if(target.followActive&&target.activeFile){
    try{if(read(target.activeFile).version!==version)changed.push('当前角色已切换')}
    catch{changed.push('无法读取活动版本')}
  }
  if(project){
    try{
      const head=Number(execFileSync(py,['-X','utf8','-B','-c',
        'from form3d.studio.registry import revision;import sys;print(revision(sys.argv[1]))',project.path],flags));
      if(head!==project.rev)changed.push('revision')
    }catch{changed.push('project')}
  }
  return {character,version,label,adapter,capabilities,revision:project?.rev,followActive:!!target.followActive,
    quality:target.quality,changed,synchronized:!changed.length}
}
export function ensureCurrent(){
  const state=identity();
  if(!state.synchronized)throw Error('演播室资源已改变，请检查版本并重新启动 '+state.changed.join(', '));
}
const three=resolve(config.modules||root,'node_modules','three');
export async function serve(port,test){
  ensureCurrent();
  if(!existsSync(join(three,'build','three.module.js')))throw Error('请在 local.json 设置 Three.js 所在项目的 modules 路径');
  const server=createServer(async(req,res)=>{
    try{
      const path=new URL(req.url,'http://localhost').pathname;
      if(await test(req,res,path))return;
      if(/^\/three\/[\w./-]+\.(?:m?js)$/.test(path)){
        const file=resolve(three,path.slice(7)),rel=relative(three,file);
        if(!rel.startsWith('..')&&!isAbsolute(rel)&&existsSync(file)){
          res.writeHead(200,{'Content-Type':'text/javascript; charset=utf-8'});
          createReadStream(file).on('error',()=>res.destroy()).pipe(res);return
        }
      }
      res.writeHead(404);res.end()
    }catch(e){if(!res.headersSent)res.writeHead(500);res.end(e.message)}
  });
  await new Promise((ok,fail)=>{server.once('error',fail);server.listen(port,'127.0.0.1',ok)});
  return server
}
