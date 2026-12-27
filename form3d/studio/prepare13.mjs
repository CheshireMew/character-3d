import {env,python} from './runtime.mjs';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {readCharts} from './charts13.mjs';
import {arrange} from './lecture.mjs';
const here=fileURLToPath(new URL('.',import.meta.url));
export async function readPictures(files){
  if(!files.length)return [];
  const data=await new Promise((resolve,reject)=>{
    const child=spawn(python,['-B','-X','utf8','chart_reader.py'],
      {cwd:here,env:{...env,PYTHONDONTWRITEBYTECODE:'1'},windowsHide:true,stdio:'pipe'});
    let stdout='',err='';
    child.stdout.setEncoding('utf8');child.stderr.setEncoding('utf8');
    child.stdout.on('data',b=>stdout+=b);child.stderr.on('data',b=>err=(err+b).slice(-640));
    child.once('error',reject);
    child.stdin.on('error',reject);
    child.on('close',code=>{
      try{
        if(code!==0)throw Error(err.trim().split('\n').at(-1));
        resolve(JSON.parse(stdout.trim().split('\n').at(-1)))
      }catch(e){reject(Error('无法识别图片 '+e.message))}
    });
    child.stdin.end(JSON.stringify(files))
  });
  return data.map((p,i)=>({...p,type:'image',src:files[i].src,aliases:[files[i].name.replace(/\.\w+$/,'')]}))
}
export async function prepareLesson(perf,options,files=[],settings={}){
  const pictures=[],slots=[];
  for(const {name,text,src} of files){
    if(typeof name!=='string')throw Error('请检查图表文件名');
    if(text!=null)slots.push(...readCharts(text,name));
    else if(typeof src==='string'&&/^data:image\/(?:png|jpeg|webp);base64,/.test(src)&&src.length<=8000000){
      slots.push(pictures.length);pictures.push({name,src})
    }else throw Error('请选择 6 MB 以内的 PNG、JPG 或 WebP 图表')
  }
  if(!slots.length&&options.interaction?.slide){
    pictures.push({name:'图表',src:options.interaction.slide});slots.push(0)
  }
  const ocr=await readPictures(pictures);
  const pages=slots.length?slots.map(o=>typeof o==='number'?ocr[o]:o):undefined;
  const result=arrange(perf,options,pages,settings);
  if(Buffer.byteLength(JSON.stringify(result))>30000000)throw Error('图表合计过大，请先压缩图片');
  return result
}
export function outline(plan){
  const {lecture:q,targets}=plan;
  return {charts:q.pages.map(p=>({title:p.title,type:p.type,marks:p.marks.length})),
    shots:q.shots.map(({at,title,view,side})=>({at,title,view,side})),
    comparisons:q.compare,emphasis:q.emphasis.map(({line,word,at})=>({line,word,at})),
    targets:targets.map(({label,hit,start,end,x,y,mode,reason,source,auto})=>({label,hit,start,end,x,y,mode,reason,source,auto})),warnings:q.warnings}
}

