// node form3d/studio/face-reel.mjs [sheet | movie | proof]
import {studio} from './server.mjs';
import {config,env,target,temp,code} from './runtime.mjs';
import {dirname,join} from 'node:path';
import {existsSync,mkdirSync,readFileSync,writeFileSync} from 'node:fs';
import {once} from 'node:events';
import {spawn} from 'node:child_process';
import {moods} from './face-expression.mjs';
import {fitEdition} from './roles/nyxie/styles.mjs';
const mode=process.argv[2]??'sheet';
const edition=fitEdition(target.version);
if(!['sheet','movie','proof'].includes(mode)||!edition)throw Error('需要选择夜希 41 Fit02 或 Fit03 和输出类型 sheet / movie / proof');
const job=join(temp,'expressions'),output=join(dirname(target.files.runtime.path),'面部捕捉');
const exe=env.FORM3D_WEBGL||env.NYXIE_WEBGL||config.headless||'D:/Tools/playwright/chromium_headless_shell-1234/chrome-headless-shell-win64/chrome-headless-shell.exe';
if(!existsSync(exe))throw Error('请用 FORM3D_WEBGL 指定 Chromium headless shell 路径');
const movie=mode==='movie',name=`夜希-${edition}-十二种表情`;
const dest=mode==='proof'?join(job,'proof.jpg'):join(output,name+(movie?'-自然过渡.mp4':'.png'));
const revise=process.argv.includes('--revise');
if(mode!=='proof'&&existsSync(dest)&&!revise)throw Error('已有成片 '+dest);
mkdirSync(job,{recursive:true});if(mode!=='proof')mkdirSync(output,{recursive:true});
const opts={env:{...env,TEMP:job,TMP:job},windowsHide:true,stdio:['pipe','ignore','pipe']};
let end,ff,count=0,log='',timer;
const finished=new Promise(resolve=>end=resolve);
const arm=()=>{clearTimeout(timer);timer=setTimeout(()=>end(Error('角色渲染超时')),150000)};
const fps=24;
// Frame counts include the reaction, its follow-through and a moment to read it.
const length={smile:31,happy:38,tease:37,shy:42,curious:35,angry:33,sad:41,shock:26,disgust:34,proud:35,sleepy:46,blank:34};
const frames=moods.reduce((n,key)=>n+length[key],0);
const server=await studio(0,async(req,res,path)=>{
 if(path==='/render-face'){
  res.writeHead(200,{'Content-Type':'text/html;charset=utf-8'});
  res.end('<!doctype html><script type="importmap">{"imports":{"three":"/three/build/three.module.js","three/addons/":"/three/examples/jsm/"}}</script><script type="module" src="/face-page.mjs"></script>');return true;
 }
 if(path==='/face-page.mjs'){
  res.writeHead(200,{'Content-Type':'text/javascript'});res.end(readFileSync(join(code,'face-page.mjs')));return true;
 }
 if(path==='/plan'){res.end(JSON.stringify({mode,edition,style:target.defaultStyle,defaultEffects:target.defaultEffects,fps,length}));return true}
 if(!path.startsWith('/send/'))return false;
 arm();
 try{
  const data=[];for await(const chunk of req)data.push(chunk);
  const b=Buffer.concat(data);
  const what=path.slice(6);
  if(what==='error')throw Error(b.toString());
  if(what==='log')console.log(b.toString());
  if(what==='image'){
   if(!movie){writeFileSync(dest,b)}
   else{
    if(!ff){
     ff=spawn(config.ffmpeg,['-v','error',revise?'-y':'-n','-nostdin','-f','image2pipe','-framerate',String(fps),'-c:v','mjpeg','-i','pipe:0','-vf','scale=in_color_matrix=bt601:out_color_matrix=bt709:in_range=pc:out_range=tv,format=yuv420p','-c:v','libx264','-preset','fast','-threads','5','-crf','14','-colorspace','bt709','-color_primaries','bt709','-color_trc','bt709','-an','-movflags','+faststart',dest],opts);
     ff.once('error',end);ff.stdin.on('error',end);ff.stderr.on('data',s=>log+=s);
    }
    if(!ff.stdin.write(b))await once(ff.stdin,'drain')
   }
   count++;
  }
  res.end();
  if(what==='done'){
   if(count!==(movie?frames:1))throw Error('帧数不符');
   if(ff){const done=once(ff,'exit');ff.stdin.end();if((await done)[0])throw Error('视频输出失败')}
   end(null);
  }
 }catch(e){res.end();end(e)}
 return true
});
const child=spawn(exe,['--headless','--no-first-run','--disable-extensions','--disable-background-networking','--enable-gpu','--use-angle=d3d11','--ignore-gpu-blocklist','--disable-renderer-backgrounding','--disable-background-timer-throttling','--user-data-dir='+join(job,'engine'),'--disk-cache-dir='+join(job,'cache'),'--disk-cache-size=1048576','http://127.0.0.1:'+server.address().port+'/render-face'],opts);
child.stderr.on('data',s=>log=(log+s).slice(-4200));
child.once('error',end);child.once('exit',()=>end(Error('渲染器已退出')));arm();
const error=await finished;
child.kill();server.closeAllConnections();server.close();clearTimeout(timer);
if(error){ff?.kill();console.error(log,error);process.exitCode=1}else console.log(dest)
