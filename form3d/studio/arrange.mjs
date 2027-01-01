import {code,python,requireStatic} from './runtime.mjs';
import {parseArgs} from 'node:util';
import {readFileSync,writeFileSync} from 'node:fs';
import {extname,basename,resolve} from 'node:path';
import {execFileSync} from 'node:child_process';
import {find,home,env,saveDirection,library} from './server.mjs';
import {prepareLesson,outline} from './prepare13.mjs';
import {settings} from './direction.mjs';
import {setup} from './timeline.mjs';
requireStatic();
const {values:v}=parseArgs({options:{
  id:{type:'string'},voice:{type:'string'},script:{type:'string'},chart:{type:'string',multiple:true},
  layout:{type:'string'},style:{type:'string'},out:{type:'string'},save:{type:'boolean'}
}});
try{
  if(!!v.id===!!v.script)throw Error('请传入 --id 已有片名 或 --script 新文稿.txt');
  const files=(v.chart??[]).map(file=>{
    const name=basename(file),ext=extname(file).toLowerCase().slice(1);
    if(['json','csv','tsv'].includes(ext))return {name,text:readFileSync(file,'utf8')};
    if(!['png','jpeg','jpg','webp'].includes(ext))throw Error('不支持的图表 '+name);
    const src='data:image/'+(ext==='jpg'?'jpeg':ext)+';base64,'+readFileSync(file).toString('base64');
    return {name,src}
  });
  if(v.script){
    const output=execFileSync(python,['-B','-X','utf8',resolve(code,'compose.py'),resolve(v.script),...(v.voice?['--voice',v.voice]:[])],
      {cwd:home,env,encoding:'utf8',windowsHide:true,stdio:['ignore','pipe','inherit'],maxBuffer:40e6});
    v.id=JSON.parse(output.trim().split('\n').at(-1)).id
  }
  const {id,perf}=find(v.id),direction=settings(perf.direction);
  direction.interaction=await prepareLesson(perf,direction,files,{layout:v.layout,style:v.style});
  const plan=setup(perf,library,direction);
  if(v.save)saveDirection(id,perf,direction);
  if(v.out)writeFileSync(v.out,JSON.stringify(direction.interaction,null,2)+'\n',{flag:'wx',encoding:'utf8'});
  console.log(JSON.stringify({id,saved:!!v.save,seconds:plan.duration,...outline(direction.interaction)},null,2))
}catch(e){console.error(e.message);process.exitCode=1}

