import {Presenter} from './presenter.mjs';
import {expressions,moods,ExpressionDrive,portraitFrame} from './face-expression.mjs';
import {expressionRig} from './roles/nyxie/expressive-fit.mjs';

const report=(key,body)=>fetch('/send/'+key,{method:'POST',body});
function page(w,h=w){const c=document.createElement('canvas');c.width=w;c.height=h;return c}
const image=(c,mime)=>new Promise((ok,fail)=>c.toBlob(b=>b?ok(b):fail(Error('空图像')),mime,.986));
const colors=['#f5e6ec','#fff1dc','#f7e4ea','#fde7e3','#e5eef9','#fce3df','#deeaf6','#ffefd6','#e8e6f5','#fff0df','#e9e8fa','#e4ebf1'];
const ink='#302938',gold='#b08243',paper='#fcfaf7';
const font='"Microsoft YaHei UI","Microsoft YaHei",sans-serif';
function say(g,s,x,y,size,weight=600,color=ink,align='left',family=font){
 g.fillStyle=color;g.textAlign=align;g.textBaseline='middle';g.font=weight+' '+size+'px '+family;g.fillText(s,x,y)
}
function star(g,x,y,r,c){
 g.beginPath();g.moveTo(x,y-r);
 for(let i=0;i<4;i++){
  const a=i*Math.PI/2-Math.PI/2,b=a+Math.PI/2;
  g.quadraticCurveTo(x+r*.11*(Math.cos(a)+Math.cos(b)),y+r*.11*(Math.sin(a)+Math.sin(b)),x+r*Math.cos(b),y+r*Math.sin(b))
 }
 g.fillStyle=c;g.fill()
}
function backdrop(g,x,y,n,i){
 const t=g.createRadialGradient(x+n*.5,y+n*.47,0,x+n*.5,y+n*.55,n*.76);
 t.addColorStop(0,'#fffdfb');t.addColorStop(1,colors[i]);g.fillStyle=t;g.fillRect(x,y,n,n);
}
function heading(g,w,edition){
 g.fillStyle=paper;g.fillRect(0,0,w,g.canvas.height);
 g.fillStyle=ink;g.beginPath();g.arc(110,108,46,0,2*Math.PI);g.fill();
 g.fillStyle=paper;g.beginPath();g.arc(129,94,41,0,2*Math.PI);g.fill();
 star(g,136,95,19,gold);star(g,166,70,8,gold);
 say(g,'夜希',202,109,72,700);say(g,'/  十二种表情',382,112,48,500,'#645965');
 say(g,'NYXIE',w-291,112,43,700,ink,'right','Georgia');
 g.fillStyle='#d3c4ae';g.fillRect(w-246,90,2,37);
 say(g,edition.replace('Fit','FIT '),w-76,111,40,600,gold,'right','Georgia');
}
function label(g,i,x,y,n){
 const sizing=n/700;
 say(g,String(i+1).padStart(2,'0'),x+n*.5-74*sizing,y,34*sizing,500,gold,'right','Georgia');
 say(g,expressions[moods[i]].title,x+n*.5+15*sizing,y-1,42*sizing,700,ink,'center');
 star(g,x+n*.5+99*sizing,y,9*sizing,gold);
}
async function main(){
 const {style,defaultEffects,fps,length,mode,edition}=await (await fetch('/plan')).json();
 const movie=mode==='movie',proof=mode==='proof',size=movie?1280:960;
 // Match the live page's material variants before the first compile.
 let rig;
 const c=page(size),p=await Presenter.open(c,size,size,null,{
   defaultStyle:style,defaultEffects,contactProfile:'authored',captureOnly:true,
   prepareMaterials:actor=>{rig=expressionRig(actor)}
 });
 p.motion={code:'idle',frames:120,fps:24};
 if(!rig)throw Error('当前模型与 '+edition+' 表情绑定不匹配');
 const camera=p.camera,span=movie?.536:.478,cy=1.763-span*.5;
 Object.assign(camera,{top:span/2,bottom:-span/2,left:-span/2,right:span/2});
 camera.position.set(0,cy,5);camera.lookAt(0,cy,0);camera.updateProjectionMatrix();camera.updateMatrixWorld(true);
 const driver=new ExpressionDrive();
 const tile=700,gutter=28,margin=60,step=824;
 const canvas=movie?page(size,size):page(4*tile+3*gutter+margin*2,214+3*step+2);
 const g=canvas.getContext('2d',{alpha:false});g.imageSmoothingQuality='high';
 if(!movie)heading(g,canvas.width,edition);
 let index=0;
 for(let i=0;i<moods.length;i++){
  const key=moods[i];
  await report('log',key);
  for(let j=0;j<(movie?length[key]:1);j++,index++){
   const seconds=index/fps;
   const v=driver.apply(seconds*1000,undefined,{manual:key,instant:!movie});
   const f=portraitFrame(v,seconds);
   await p.drawPose(f,{simulationOnly:true,reset:!movie||index===0});
   rig(v);p.drawCharacter(style);
   if(p.gl.isContextLost()||p.gl.getError()!==p.gl.NO_ERROR)throw Error('WebGL '+key);
   if(movie){
    const d=(1-Math.cos(Math.PI*Math.min(1,j/19)))*.5,previous=Math.max(i-1,0);
    backdrop(g,0,0,size,previous);g.globalAlpha=d;backdrop(g,0,0,size,i);g.globalAlpha=1;
    g.drawImage(c,0,0);
    g.fillStyle='rgba(255,254,252,.95)';g.beginPath();g.roundRect(440,1144,400,98,49);g.fill();
    // Keep the outgoing caption until the character starts to react.
    const alpha=i?Math.min(1,Math.max(0,(j-3)/7)):1;
    g.globalAlpha=1-alpha;label(g,previous,135,1192,1010);
    g.globalAlpha=alpha;label(g,i,135,1192,1010);g.globalAlpha=1;
    await report('image',await image(canvas,'image/jpeg'));
   }else{
    const x=margin+(i%4)*(tile+gutter),y=214+Math.floor(i/4)*step;
    g.save();g.beginPath();g.roundRect(x,y,tile,tile,30);g.clip();backdrop(g,x,y,tile,i);g.drawImage(c,x,y,tile,tile);g.restore();
    label(g,i,x,y+tile+53,tile);
   }
  }
 }
 if(!movie){
  const out=proof?page(1502,1344):canvas;
  if(proof){const reduced=out.getContext('2d');reduced.imageSmoothingQuality='high';reduced.drawImage(canvas,0,0,out.width,out.height)}
  await report('image',await image(out,proof?'image/jpeg':'image/png'));
 }
 await report('done');
}
main().catch(e=>report('error',e.stack||String(e)))
