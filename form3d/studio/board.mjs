import {drawPage} from './charts13.mjs';
import * as T from 'three';
import {position,ease,clamp} from './interaction.mjs';
const violet='#7955bd',ink='#302542',gold='#d78a32';
const fade=(o,t)=>Math.min(o.start==null?1:ease((t-o.start)/.24),o.end==null?1:ease((o.end-t)/.21));
function circle(ctx,x,y,r){
  ctx.beginPath();ctx.arc(x,y,r,0,2*Math.PI)
}
function spark(ctx,x,y,r,fill){
  ctx.beginPath();
  for(let i=0;i<8;i++){
    const phi=Math.PI*i/4,dist=i%2?.28*r:r;
    ctx.lineTo(x+Math.cos(phi)*dist*.78,y+Math.sin(phi)*dist)
  }
  ctx.closePath();ctx.fillStyle=fill;ctx.fill()
}
function star(c,x,y,r,t,tint){
  c.save();c.translate(x,y);c.rotate(-.13+.15*Math.sin(2.55*t));
  const halo=c.createRadialGradient(0,0,r*.45,0,0,r*2.5);
  halo.addColorStop(0,'#ffc46169');halo.addColorStop(1,'#ffc46100');
  c.fillStyle=halo;circle(c,0,0,r*2.5);c.fill();
  const g=c.createLinearGradient(0,-r,0,r);
  g.addColorStop(0,'#fff4ab');g.addColorStop(.52,'#ffcb53');g.addColorStop(1,tint||'#e98532');
  c.beginPath();
  for(let i=0;i<10;i++){
    const a=i*Math.PI*.2-Math.PI/2,d=i%2?r*.55:r;
    c.lineTo(d*Math.cos(a),d*Math.sin(a))
  }
  c.closePath();c.fillStyle=g;c.lineJoin='round';
  c.strokeStyle='white';c.lineWidth=r*.33;c.stroke();
  c.strokeStyle=tint||'#cb792e';c.lineWidth=r*.12;c.stroke();c.fill();
  spark(c,-.23*r,-.18*r,.28*r,'white');
  spark(c,.99*r,-.84*r,r*(.23+.10*Math.sin(t*5)),'#efaf3e');
  spark(c,1.36*r,-.42*r,r*(.15-.06*Math.sin(t*5)),'#facc83');
  c.restore()
}
function ring(c,x,y,r,t,color=violet){
  c.strokeStyle=color;c.lineWidth=3.4;
  circle(c,x,y,r);c.stroke();
  c.save();c.globalAlpha*=.14;c.fillStyle=color;c.fill();
  c.globalAlpha*=1.8;circle(c,x,y,r+7+3*Math.sin(t*4.2));c.stroke();c.restore()
}
function line(c,points,color,size,dash=false,arrow=false){
  if(points.length<2)return;
  c.save();c.strokeStyle=c.fillStyle=color;c.lineWidth=size;
  c.lineJoin='round';c.lineCap='round';
  if(dash)c.setLineDash([size*.7,size*2.55]);
  c.beginPath();
  for(const [x,y] of points)c.lineTo(x,y);
  c.stroke();
  if(arrow){
    const [x,y]=points.at(-1),[u,v]=points.at(-2);
    const h=Math.min(size*3.5,Math.hypot(x-u,y-v)*.86);
    c.translate(x,y);c.rotate(Math.atan2(y-v,x-u));c.lineWidth=size*.64;
    c.setLineDash([]);c.beginPath();c.moveTo(0,0);c.lineTo(-h,-h*.54);
    c.lineTo(-h*.75,0);c.lineTo(-h,h*.54);c.closePath();c.fill();c.stroke()
  }
  c.restore()
}
function trace(c,o,t,W,H,color,width,dashed){
  const points=[];
  const first=o.keys[0][0],until=Math.min(t,o.keys.at(-1)[0]);
  if(until<=first)return;
  const add=s=>{const {x,y}=position(o,s);points.push([x*W,y*H])};
  for(let i=1;i<o.keys.length;i++){
    const a=o.keys[i-1],b=o.keys[i];
    if(a[0]>=until)break;
    if(a[1]===b[1]&&a[2]===b[2])continue;
    for(let j=0;j<18;j++){
      const time=a[0]+(b[0]-a[0])*j/18;if(time>=until)break;
      add(time)
    }
  }
  add(until);
  line(c,points,color,width,dashed)
}
function item(c,o,t,W,H){
  const alpha=fade(o,t)*(o.opacity??1);
  if(alpha<.001)return;
  const p=position(o,t),x=p.x*W,y=p.y*H,s=o.size;
  c.save();c.globalAlpha=alpha;
  if(o.trace&&o.keys)trace(c,o,t,W,H,o.trace,o.width||7,o.dashed);
  if(o.type==='text'){
    const size=s||36;
    c.font=(o.bold===false?'400 ':'700 ')+size+'px "Microsoft YaHei UI", "Microsoft YaHei", sans-serif';
    c.fillStyle=o.color||ink;
    c.textAlign=o.align||'center';c.textBaseline='middle';
    c.fillText(o.text,x,y+(1-alpha)*7);
  }else if(o.type==='star')star(c,x,y,s||29,t,o.color);
  else if(o.type==='spark')spark(c,x,y,(s||12)*(.91+.1*Math.sin(t*2.3+x)),o.color||gold);
  else if(o.type==='ring')ring(c,x,y,s||20,t,o.color);
  else if(o.type==='dot'){
    c.fillStyle=o.color||violet;circle(c,x,y,s||9);c.fill();
  }else if(o.type==='trail')trace(c,o,o.live?t:o.draw?o.keys[0][0]+(o.keys.at(-1)[0]-o.keys[0][0])*ease((t-o.draw[0])/(o.draw[1]-o.draw[0])):Infinity,W,H,o.color||violet,s||6,o.dashed);
  else if(o.points){
    const points=o.points.map(([u,v])=>[u*W,v*H]);
    if(o.draw){
      const k=ease((t-o.draw[0])/(o.draw[1]-o.draw[0]))*(points.length-1);
      const j=Math.floor(k);
      if(j<points.length-1){
        const u=k-j;
        points.splice(j+1,points.length,[points[j][0]*(1-u)+points[j+1][0]*u,points[j][1]*(1-u)+points[j+1][1]*u])
      }
    }
    line(c,points,o.color||violet,s||6,o.dashed,o.type==='arrow')
  }
  c.restore()
}
// Draw a transparent board behind the model. All editor handles are DOM
// elements outside this pass. The exported alpha uses the same WebGL buffer.
export class Board {
  async prepare(plan){
    const pages=plan?.lecture?.pages??[];
    const decode=async src=>{
      const ready=this.pictures?.get(src);
      if(ready)return ready;
      const pic=new Image();pic.src=src;
      try{await pic.decode()}catch{throw Error('图片图表无法解码')}
      return pic
    };
    const images=new Map();
    for(const p of pages)if(p.type==='image')images.set(p.src,await decode(p.src));
    this.pictures=images;
    const src=plan?.slide;
    if(!src){this.photo=null;this.source=null;return}
    if(src===this.source)return;
    const photo=new Image();photo.src=src;
    try{await photo.decode()}catch{throw Error('无法读取图表，请检查图片')}
    this.photo=photo;this.source=src
  }
  init(){
    const canvas=document.createElement('canvas');
    this.ctx=canvas.getContext('2d');
    const tex=this.tex=new T.CanvasTexture(canvas);
    tex.generateMipmaps=false;tex.minFilter=T.LinearFilter;tex.colorSpace=T.SRGBColorSpace;
    this.cam=new T.OrthographicCamera(-1,1,1,-1,0,2);
    this.cam.position.z=1;
    this.plane=new T.Mesh(new T.PlaneGeometry(2,2),new T.MeshBasicMaterial({map:tex,depthTest:false,depthWrite:false,transparent:true,toneMapped:false}));
    this.scene=new T.Scene();this.scene.add(this.plane)
  }
  render(stage,plan,f,t,style,look){
    const {width:w,height:h,renderer:r}=stage;
    const a=f.aim,e=a?.event;
    const marker=e&&e.marker!=='none'&&a.hold;
    if(!plan?.enabled||!plan.art||(f.shot.page==null&&!plan.slide&&!plan.items.length&&!marker&&!a?.limited))return stage.drawCharacter(style,look);
    if(!this.ctx)this.init();
    const c=this.ctx,W=1080*w/h,H=1080;
    if(c.canvas.width!==w||c.canvas.height!==h){c.canvas.width=w;c.canvas.height=h}
    c.setTransform(h/1080,0,0,h/1080,0,0);c.clearRect(0,0,W,H);
    if(f.shot.page!=null){
      const page=plan.lecture.pages[f.shot.page];
      drawPage(c,f.shot,plan.lecture,a,this.pictures?.get(page.src),W,H,t)
    }
    if(plan.slide){
      if(this.source!==plan.slide)throw Error('请先载入图表');
      const pic=this.photo,layout=plan.layout;
      const scale=Math.min(W*(layout==='auto'?1:.53)/pic.naturalWidth,H*(layout==='auto'?1:.9)/pic.naturalHeight);
      const dw=scale*pic.naturalWidth,dh=scale*pic.naturalHeight;
      const center=layout==='auto'?.5:layout==='left'?.705:.295;
      c.drawImage(pic,W*center-dw/2,(H-dh)/2,dw,dh)
    }
    for(const o of plan.items)item(c,o,t,W,H);
    if(marker||a?.limited){
      const x=a.target.x*W,y=a.target.y*H;
      if(a.limited)line(c,[[a.tip.x*W,a.tip.y*H],[x,y]],'#9a83c3',3.3,true);
      if(e.marker==='star')star(c,x,y,25,t);
      else if(marker||a.limited){
        const m=plan.lecture?.pages[e.page]?.marks[e.mark];
        if(m?.shape!=='text'||a.limited)ring(c,x,y,19,t,e.auto?'#d28b25':violet)
      }
    }
    this.tex.needsUpdate=true;
    r.render(this.scene,this.cam);
    const clear=r.autoClear;
    try{r.autoClear=false;stage.drawCharacter(style,look)}finally{r.autoClear=clear}
  }
  dispose(){this.plane?.geometry.dispose();this.plane?.material.dispose();this.tex?.dispose()}
}

