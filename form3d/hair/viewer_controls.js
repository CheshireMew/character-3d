function mark(id,i){
  Array.from($(id).children).forEach((el,j)=>{
    el.classList.toggle('active',i===j);
    el.setAttribute('aria-pressed',i===j);
  });
}
function draw(now){
  raf=0;
  if(play&&lastTime)yaw=(yaw+Math.min(now-lastTime,60)*.028)%360;
  lastTime=now;
  paint(canvas,models[current]);
  if(play)update();
}
function update(){if(!raf)raf=requestAnimationFrame(draw)}
function spin(on){
  play=on;lastTime=0;$('play').textContent=play?'暂停旋转':'自动旋转';
  if(on)mark('views',-1);
  update();
}
function selectView(i){
  spin(false);yaw=[0,45,90,180,0][i];tilt=i===4?90:0;
  zoom=1;panX=panY=0;mark('views',i);update();
}
function wire(id,fn){
  Array.from($(id).children).forEach((btn,i)=>btn.onclick=()=>fn(i));
}
wire('views',selectView);
function scale(a){zoom=Math.max(.33,Math.min(6,zoom*a));update()}

$('reset').onclick=canvas.ondblclick=()=>selectView(0);$('play').onclick=()=>spin(!play);
canvas.oncontextmenu=e=>e.preventDefault();
canvas.onwheel=e=>{e.preventDefault();scale(Math.exp(-e.deltaY*.0012))};
const points=new Map();
canvas.onpointerdown=e=>{
  spin(false);canvas.setPointerCapture(e.pointerId);points.set(e.pointerId,e);active=true;
};
canvas.onpointermove=e=>{
  const p=points.get(e.pointerId);if(!p)return;
  const dx=e.clientX-p.clientX,dy=e.clientY-p.clientY;
  if(points.size===2){
    const other=Array.from(points.values()).find(q=>q.pointerId!==p.pointerId);
    const dist=q=>Math.hypot(other.clientX-q.clientX,other.clientY-q.clientY);
    scale(dist(e)/Math.max(1,dist(p)));
  }else if(e.buttons===2||e.shiftKey){
    panX+=dx;panY+=dy;
  }else{
    yaw-=dx*.45;tilt=Math.min(90,Math.max(-90,tilt+dy*.42));mark('views',-1);
  }
  points.set(e.pointerId,e);update();
};
canvas.onlostpointercapture=e=>{points.delete(e.pointerId);active=points.size>0;update()};

const observer=new ResizeObserver(update);
observer.observe(canvas);
