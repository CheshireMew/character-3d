import {spawn} from 'node:child_process';
import {existsSync,mkdirSync,writeFileSync,renameSync} from 'node:fs';
import {dirname,join} from 'node:path';
import {randomUUID} from 'node:crypto';
import {env,read,root,target,currentIdentity} from './runtime.mjs';
import {fitEdition} from './roles/nyxie/styles.mjs';

export const supported=target.adapter==='nyxie'&&target.character==='nyxie'&&
  !!fitEdition(target.version);
const defaultFile=join(env.FORM3D_STUDIO_HOME||join(root,'artifacts/form3d-studio'),target.character,'looks',target.version+'.json');
export function savedLooks(file=defaultFile){
  return existsSync(file)?read(file):{current:{},looks:[]}
}

// A single lazy, in-memory fitter per Studio. stdout carries length-prefixed
// packets so large meshes never become JSON lists or temporary model files.
function worker(){
  const proc=spawn(env.FORM3D_PYTHON,['-B','-X','utf8','-m','form3d.studio.dressing'],
    {cwd:root,env,windowsHide:true,stdio:['pipe','pipe','pipe']});
  let tail='',pending=null,closed=false;
  proc.stderr.setEncoding('utf8');
  proc.stderr.on('data',s=>{tail=(tail+s).slice(-600)});
  function stop(err){
    closed=true;
    pending?.reject(err??Error(tail||'换装服务已结束'));
    pending=null;
    if(proc.exitCode===null&&!proc.killed)proc.kill()
  }
  proc.on('error',stop);
  proc.stdin.on('error',stop);
  proc.on('close',()=>stop());
  proc.stdout.on('data',chunk=>{
    if(!pending)return;
    const p=pending;
    p.chunks.push(chunk);p.total+=chunk.length;
    if(p.total<4)return;
    if(!p.length){
      const head=p.chunks[0].length>=4?p.chunks[0]:Buffer.concat(p.chunks,4);
      p.length=head.readUInt32LE(0)+4
    }
    if(p.total<p.length)return;
    pending=null;
    try{
      const packet=Buffer.concat(p.chunks).subarray(4);
      const meta=JSON.parse(packet.toString('utf8',4,4+packet.readUInt32LE(0)));
      if(meta.error)throw Error(meta.error);
      p.resolve({packet,meta})
    }catch(e){p.reject(e)}
  });
  return {stop,get closed(){return closed},send(input){
    const line=JSON.stringify(input)+'\n';
    return new Promise((resolve,reject)=>{
      pending={resolve,reject,total:0,chunks:[]};
      proc.stdin.write(line)
    })
  }}
}

export function dressingRoom(file=defaultFile){
  let service,queue=Promise.resolve(),last=null,stopped=false;
  const run=async input=>{
    if(stopped)throw Error('演播室已关闭');
    if(!(await currentIdentity()).synchronized)throw Error('角色资源已变化，请重启演播室');
    const key=input.op==='fit'&&JSON.stringify(input.recipe);
    if(key&&key===last?.key)return last;
    if(!service||service.closed)service=worker();
    const result=await service.send(input);
    if(key)last={key,...result};
    return result
  };
  function send(input){
    const next=queue.then(()=>run(input));
    queue=next.catch(()=>{});
    return next
  }
  return {
    close(){stopped=true;service?.stop()},
    async handle(op,input,res,reply){
      if(!supported)throw Error('此角色版本暂不支持换装');
      if(op==='catalog'){
        const {meta}=await send({op});
        reply(res,{...meta,...savedLooks(file)});return
      }
      const {recipe}=input;
      if(!recipe||typeof recipe!=='object'||Array.isArray(recipe))throw Error('请选择造型');
      const {packet}=await send({op:'fit',recipe});
      if(op==='fit'){
        res.writeHead(200,{'Content-Type':'application/octet-stream','Content-Length':packet.length,'Cache-Control':'no-store'});
        res.end(packet);return
      }
      if(op!=='save')throw Error('未知换装操作');
      const db=savedLooks(file),name=String(input.name??'').trim();
      if(name.length>32)throw Error('搭配名称最多 32 个字');
      if(name){
        const existing=db.looks.find(x=>x.name===name);
        if(existing)existing.recipe=recipe;
        else db.looks.push({name,recipe})
      }
      db.current=recipe;
      mkdirSync(dirname(file),{recursive:true});
      const tmp=file+'.'+randomUUID()+'.tmp';
      writeFileSync(tmp,JSON.stringify(db,null,2)+'\n');
      renameSync(tmp,file);
      reply(res,db)
    }
  }
}
