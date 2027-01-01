import {mkdir,readFile,writeFile,rename,statfs} from 'node:fs/promises';
import {promisify} from 'node:util';
import {gzip,gunzip} from 'node:zlib';
import {join} from 'node:path';
import {randomUUID} from 'node:crypto';

const pack=promisify(gzip),unpack=promisify(gunzip);
const limit=128*1024*1024;
export function bakeStore(dir){
  return async function route(req,res,path){
    const key=path.match(/^\/api\/physics\/([0-9a-f]{64})$/)?.[1];
    if(!key)return false;
    const folder=join(dir,key.slice(0,2)),file=join(folder,key+'.gz');
    res.setHeader('Cache-Control','no-store');
    if(req.method==='GET'){
      let data;
      try{data=await readFile(file)}catch(e){if(e.code!=='ENOENT')throw e}
      if(data){
        try{
          const raw=await unpack(data,{maxOutputLength:limit+64});
          if(raw.subarray(0,64).toString()===key){
            res.writeHead(200,{'Content-Type':'application/octet-stream','Content-Length':raw.length-64});
            res.end(raw.subarray(64));return true
          }
        }catch(e){if(!['Z_BUF_ERROR','Z_DATA_ERROR','ERR_BUFFER_TOO_LARGE'].includes(e.code))throw e}
      }
      res.writeHead(204);res.end();return true
    }
    if(req.method!=='POST')throw Error('Unsupported physics request');
    if(req.headers.origin&&req.headers.origin!=='http://'+req.headers.host)throw Error('本地请求来源不符');
    const chunks=[Buffer.from(key)];let size=0;
    for await(const data of req){
      size+=data.length;
      if(size>limit)throw Error('单帧物理数据过大');
      chunks.push(data)
    }
    if(!size)throw Error('物理帧为空');
    const bytes=await pack(Buffer.concat(chunks),{level:1});
    await mkdir(folder,{recursive:true});
    const space=await statfs(folder);
    if(space.bavail*space.bsize<bytes.length+268435456)throw Error('磁盘剩余容量不足，已保存的帧可继续使用');
    // Only fully persisted records are reachable. Interrupted writes cannot
    // masquerade as completed frames, even with simultaneous readers.
    const pending=join(folder,randomUUID()+'.part');
    await writeFile(pending,bytes,{flag:'wx'});
    await rename(pending,file);
    res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify({bytes:bytes.length}));return true
  }
}
