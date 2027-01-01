'use strict';
const $=id=>document.getElementById(id), meta=JSON.parse($('data').textContent);
const V=(...v)=>new T.Vector3(...v), clamp=(x,l,h)=>Math.max(l,Math.min(x,h));
const views=[0,90,180], labels=['正面','侧面','背面'], viewKeys=['front','side','back'];
const short=s=>s?.replace(/^hair\./,'')||'未选择';
const parts=new Map(), scene=new T.Scene(), camera=new T.OrthographicCamera();
const ray=new T.Raycaster(), mouse=new T.Vector2();
let renderer, a, b, chosen='a', family, cam, tab='note', scope='all', wire=false, leak=false, clip=false;
let plain=false,before=false,drag=false,orbiting=false,spot=null,active=false,busy=false,timer,thumbTimer;
const blue=0x12a89c, violet=0x9069ce, teal=0x68ccc0;
let trial,history=[];
const idle=()=>({radius:.25,delta_mm:[0,0,0],width_pct:0,depth_pct:0,preserve_front:false});
const different=t=>!!(t&&(t.delta_mm.some(Boolean)||t.width_pct||t.depth_pct));

function warn(t){$('toast').textContent=t;$('toast').hidden=false;clearTimeout(timer);timer=setTimeout(()=>$('toast').hidden=true,3200)}
function binary(str,Type=Float32Array){
  const raw=atob(str),bytes=new Uint8Array(raw.length);
  for(let i=0;i<raw.length;i++)bytes[i]=raw.charCodeAt(i);
  return new Type(bytes.buffer);
}
function createPart(info){
  const pos=binary(info.xyz), idx=binary(info.index,Uint32Array);
  const g=new T.BufferGeometry();
  g.setAttribute('position',new T.BufferAttribute(pos,3));
  g.setIndex(new T.BufferAttribute(idx,1));
  g.computeVertexNormals();
  const mat=new T.MeshStandardMaterial({roughness:.83,side:T.DoubleSide});
  if(info.png){
    g.setAttribute('uv',new T.BufferAttribute(binary(info.uv),2));
    mat.map=new T.TextureLoader().load('data:image/png;base64,'+info.png,renderMain);
    mat.map.flipY=false;
    mat.map.colorSpace=T.SRGBColorSpace;
    mat.alphaTest=info.cutoff;
  }
  const mesh=new T.Mesh(g,mat);
  const p={name:info.name,role:info.role,editable:info.editable,wire:info.wire,
    pos,base:pos.slice(),idx,mesh,color:info.color,mat,owner:info.owner||info.name,
    flat:new T.MeshBasicMaterial({side:T.DoubleSide}),edges:info.edges};
  for(let k of ['flow','width','normal','center'])if(info[k])p[k]=binary(info[k]);
  mesh.userData.part=p;
  parts.set(p.name,p);scene.add(mesh);
}
function showEdges(p,on){
  if(!on){if(p.line)p.line.visible=false;return}
  if(!p.line){
    const g=new T.BufferGeometry();
    g.setAttribute('position',p.mesh.geometry.attributes.position);
    if(p.edges)g.setIndex(new T.BufferAttribute(binary(p.edges,Uint32Array),1));
    else{
      const lines=new Uint32Array(2*p.idx.length);
      for(let i=0;i<p.idx.length;i+=3){
        const [x,y,z]=p.idx.subarray(i,i+3);lines.set([x,y,y,z,z,x],2*i);
      }
      g.setIndex(new T.BufferAttribute(lines,1));
    }
    p.line=new T.LineSegments(g,new T.LineBasicMaterial({color:0x172d44,transparent:true,opacity:.7}));
    p.line.frustumCulled=false;
    p.mesh.add(p.line);
  }
  p.line.visible=true;
}
function cameraAt(c,aspect){
  const y=c.yaw_deg*Math.PI/180,e=c.elevation_deg*Math.PI/180;
  const v=V(Math.sin(y)*Math.cos(e),-Math.cos(y)*Math.cos(e),Math.sin(e)),target=V(...c.center_mm);
  camera.up.copy(V(-Math.sin(y)*Math.sin(e),Math.cos(y)*Math.sin(e),Math.cos(e)));
  const half=c.height_mm*.5/Math.min(1,aspect);
  camera.top=half;camera.bottom=-half;camera.right=half*aspect;camera.left=-camera.right;
  const d=Math.max(2000,meta.camera.height_mm*5);
  camera.position.copy(target).addScaledVector(v,d);camera.near=.1;camera.far=d*3;
  camera.lookAt(target);camera.updateProjectionMatrix();camera.updateMatrixWorld();
}
function palette(compare=false){
  for(const p of parts.values()){
    const main=a.p===p, other=b?.p===p, member=family.has(p.name);
    const gap=leak&&!compare,colour=plain&&!compare;
    p.mesh.visible=compare?p.role!=='extra':scope==='all'?(p.role!=='extra'||(clip&&!gap)):
      main||(scope==='pair'&&(member||other));
    const lines=p.mesh.visible&&wire&&(main||other)&&!compare&&!gap;
    showEdges(p,lines);
    let mat=gap||p.role==='head'?p.flat:p.mat;
    let color=gap?(p.role==='head'?0xe34257:0x252b43):p.color;
    if(!gap&&!colour&&p.role==='lock'){
      color=main?blue:other?violet:member?teal:0x9da3bf;
      if(compare)color=main||member?blue:other?0xb1a3d3:0xd1d3e0;
    }
    if(!gap&&!colour&&p.role==='head'&&p.name.includes('Visage'))color=0xffede6;
    mat.color.set(color);mat.polygonOffset=lines;mat.polygonOffsetFactor=1;mat.polygonOffsetUnits=1;
    p.mesh.material=mat;
  }
  $('legend').hidden=!leak;
}
function hitPoint(p,tri,w,raw=false){
  const point=V(),v=raw?p.base:p.pos;
  for(let i=0;i<3;i++)point.addScaledVector(V().fromArray(v,p.idx[tri*3+i]*3),w[i]);
  return point;
}
function anchor(p,tri,w){
  const vertices=[...p.idx.subarray(tri*3,tri*3+3)];
  const at=p.flow?w.reduce((s,v,k)=>s+v*p.flow[vertices[k]],0):null;
  return {p,tri,w,at,data:{part:p.name,triangle:tri,vertices,barycentric:w,point_mm:hitPoint(p,tri,w,true).toArray()}};
}
function mid(p){
  if(!p)return null;
  let i=0;
  if(p.flow){for(let j=3;j<p.idx.length;j+=3)if(Math.abs(p.flow[p.idx[j]]-.64)<Math.abs(p.flow[p.idx[i]]-.64))i=j}
  else i=3*Math.floor(p.idx.length/6);
  return anchor(p,i/3,[1/3,1/3,1/3]);
}
function loadAnchor(v,role='lock'){
  if(!v)return null;
  const p=parts.get(v.part);
  if(!p||p.role!==role||!Number.isInteger(v.triangle)||v.triangle<0||3*v.triangle>=p.idx.length||
     v.barycentric.length!==3||!v.barycentric.every(x=>Number.isFinite(x)&&x>=-1e-6&&x<=1.000001)||
     Math.abs(v.barycentric.reduce((x,y)=>x+y,0)-1)>1e-6)throw Error('标记无效');
  const t=anchor(p,v.triangle,v.barycentric);
  if(!t.data.vertices.every((id,i)=>id===v.vertices[i])||!t.data.point_mm.every((x,i)=>Math.abs(x-v.point_mm[i])<.002))
    throw Error('网格与原标记不同');
  return t;
}
function clickAt(ev){
  const box=$('main').getBoundingClientRect();
  mouse.set(2*(ev.clientX-box.left)/box.width-1,1-2*(ev.clientY-box.top)/box.height);
  ray.setFromCamera(mouse,camera);
  const objects=[...parts.values()].filter(p=>p.mesh.visible).map(p=>p.mesh);
  const hit=ray.intersectObjects(objects,false)[0];
  if(!hit)return null;
  const p=hit.object.userData.part;
  if(p.role!=='lock'&&!(leak&&p.role==='head')){warn(p.role==='extra'?'请先隐藏发饰':'这里是头部，请点旁边的发束边缘');return null}
  const t=hit.faceIndex;
  const [x,y,z]=[0,1,2].map(i=>V().fromArray(p.pos,p.idx[3*t+i]*3));
  const w=T.Triangle.getBarycoord(hit.point,x,y,z,V());
  if(!w)return null;
  const row=anchor(p,t,w.toArray());
  if(p.role==='head'){
    const prior=spot?.row.data;
    spot={row,camera:pose()};nearby();refresh();
    if(prior){
      const d=V(...prior.point_mm).distanceTo(V(...row.data.point_mm));
      warn('与上次标记的头部点相距 '+d.toFixed(2)+' mm · 已记录新点')
    }else warn('已记录红点的头部位置和观察角度');
    return null;
  }
  return row;
}
function select(row,slot=chosen){
  if(!row)return;
  if(slot==='a'&&different(trial)){warn('请先保存当前试调，再还原后换本束');return}
  if(slot==='a'){
    if(!family.has(row.p.name))family=new Set([row.p.name]);
    a=row;if(a.p===b?.p)b=null;
    trial=idle();history=[];drag=before=false;
  }else{
    if(row.p===a.p){warn('请选另一束');return}
    b=row;
  }
  chosen=slot;
  levelInit();
  refresh();
}
function resize(canvas,w,h){
  if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
}
function renderMain(){
  if(!active||busy)return;
  const box=$('main'),w=box.clientWidth,h=box.clientHeight;if(!w||!h)return;
  const ratio=Math.min(devicePixelRatio,2), W=Math.round(w*ratio),H=Math.round(h*ratio);
  if(box.width!==W||box.height!==H)renderer.setSize(W,H,false);cameraAt(cam,w/h);
  renderer.render(scene,camera);
  const c=$('pins');resize(c,W,H);
  const ctx=c.getContext('2d');ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);
  if(tab==='slice'){
    const z=+$('level').value;
    ctx.strokeStyle='#264052';ctx.lineWidth=1.6;
    for(const row of [a,b])if(row&&row.p.mesh.visible){
      ctx.beginPath();
      for(const seg of segments(row.p,z)){
        for(let i=0;i<2;i++){
          const v=V(...seg[i],z).project(camera);
          ctx[i?'lineTo':'moveTo']((v.x+1)*w/2,(1-v.y)*h/2);
        }
      }
      ctx.stroke()
    }
  }
  if(spot&&spot.row.p.mesh.visible){
    const v=V(...spot.row.data.point_mm).project(camera);
    ctx.strokeStyle='#ffbc46';ctx.lineWidth=2.5;ctx.beginPath();
    ctx.arc((v.x+1)*w/2,(1-v.y)*h/2,10,0,Math.PI*2);ctx.stroke();
  }
  if(!orbiting&&!leak&&!plain&&!before)for(const [row,letter,color] of [[b,'B','#794cb9'],[a,'A','#036c68']]){
    if(!row||!row.p.mesh.visible)continue;
    const point=hitPoint(row.p,row.tri,row.w),v=point.clone().project(camera);
    const x=(v.x+1)*w/2,y=(1-v.y)*h/2,offset=letter==='A'?24:-24;
    // Surface markers occluded by other layers are shown as hollow pins.
    ray.setFromCamera(v,camera);
    const top=ray.intersectObjects([...parts.values()].filter(p=>p.mesh.visible).map(p=>p.mesh),false)[0];
    const hidden=!!(top&&top.point.distanceTo(point)>.25);
    ctx.fillStyle=hidden?'#ffffffed':color;ctx.lineWidth=1.6;ctx.strokeStyle=color;
    ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x+offset,y-24);ctx.stroke();
    for(let [dx,dy,r] of [[x,y,4],[x+offset,y-24,11]]){
      ctx.beginPath();ctx.arc(dx,dy,r,0,Math.PI*2);ctx.fill();ctx.strokeStyle=hidden?color:'#ffffff';ctx.stroke();
    }
    ctx.font='bold 12px Segoe UI';ctx.fillStyle=hidden?color:'white';ctx.textAlign='center';ctx.fillText(letter,x+offset,y-20);
  }
  $('angle').textContent=(cam.yaw_deg.toFixed(1)+'°  ·  '+(cam.elevation_deg<0?'仰视 ':'俯视 ')+Math.abs(cam.elevation_deg).toFixed(1)+'°');
}
function viewCanvas(canvas,angle,n){
  renderer.setSize(n,n,false);
  cameraAt({...meta.camera,yaw_deg:angle,elevation_deg:0},1);
  renderer.render(scene,camera);
  resize(canvas,n,n);const ctx=canvas.getContext('2d');
  ctx.fillStyle='#ffffff';ctx.fillRect(0,0,n,n);ctx.drawImage(renderer.domElement,0,0);
}
function thumbnails(){
  busy=true;
  $('below').querySelectorAll('canvas').forEach((c,i)=>viewCanvas(c,views[i],308));
  busy=false;renderMain();
}
function refresh(){
  if(!active)return;
  palette();ui();
  if(tab==='slice')section();
  renderMain();
  clearTimeout(thumbTimer);thumbTimer=setTimeout(thumbnails,120);
  if(!$('compare').hidden)board();
}
function pose(){
  return {yaw_deg:cam.yaw_deg,elevation_deg:cam.elevation_deg,center_mm:cam.center_mm.slice(),height_mm:cam.height_mm};
}
function zoom(k){cam.height_mm=clamp(cam.height_mm*k,meta.camera.height_mm*.025,meta.camera.height_mm*4);renderMain()}
function moveXY(dx,dy){
  const mm=2*camera.top/$('main').clientHeight;
  return V().setFromMatrixColumn(camera.matrixWorld,0).multiplyScalar(dx*mm)
    .addScaledVector(V().setFromMatrixColumn(camera.matrixWorld,1),-dy*mm);
}
function controls(){
  const el=$('main');
  let hold=null;
  el.oncontextmenu=e=>e.preventDefault();
  el.onwheel=e=>{e.preventDefault();zoom(Math.exp(e.deltaY*.001))};
  el.onpointerdown=e=>{
    if(hold||!active)return;
    el.setPointerCapture(e.pointerId);
    hold={x:e.clientX,y:e.clientY,id:e.pointerId,shift:e.shiftKey,rot:pose(),trial:structuredClone(trial),
      mode:e.button!==0||e.altKey?'pan':drag&&tab==='edit'&&a.p.editable?'edit':'orbit'};
  };
  el.onpointermove=e=>{
    if(!hold||hold.id!==e.pointerId)return;
    let dx=e.clientX-hold.x,dy=e.clientY-hold.y;
    if(!hold.moved&&Math.hypot(dx,dy)<3)return;
    if(!hold.moved&&hold.mode==='edit')remember();
    hold.moved=true;orbiting=true;
    if(hold.mode==='orbit'){
      cam.yaw_deg=((hold.rot.yaw_deg+dx*.37+540)%360+360)%360-180;
      cam.elevation_deg=clamp(hold.rot.elevation_deg+dy*.32,-90,90)
    }else if(hold.mode==='pan'){
      cam.center_mm=V(...hold.rot.center_mm).sub(moveXY(dx,dy)).toArray();
    }else{
      const v=moveXY(dx,dy);
      trial.delta_mm=hold.trial.delta_mm.map((n,i)=>clamp(n+v.getComponent(i),-15,15));
      if(trial.preserve_front)trial.delta_mm=[0,trial.delta_mm[1],0];
      preview();return;
    }
    renderMain()
  };
  el.onpointerup=e=>{
    if(!hold||hold.id!==e.pointerId)return;
    const state=hold;hold=null;orbiting=false;
    if(state.moved)renderMain();
    if(!state.moved&&state.mode!=='pan')select(clickAt(e),state.shift?'b':chosen);
  };
  el.onlostpointercapture=el.onpointercancel=()=>{if(hold){hold=null;orbiting=false;renderMain()}};
}
function segments(p,z){
  const v=p.pos,idx=p.idx,rows=[];
  for(let t=0;t<idx.length;t+=3){
    const first=v[3*idx[t]+2]>z;
    if(first===(v[3*idx[t+1]+2]>z)&&first===(v[3*idx[t+2]+2]>z))continue;
    let line=[];
    for(let k=0;k<3;k++){
      const i=3*idx[t+k],j=3*idx[t+(k+1)%3];
      if((v[i+2]>z)===(v[j+2]>z))continue;
      const f=(z-v[i+2])/(v[j+2]-v[i+2]);
      line.push([v[i]+f*(v[j]-v[i]),v[i+1]+f*(v[j+1]-v[i+1])]);
    }
    if(line.length===2&&(Math.abs(line[0][0]-line[1][0])+Math.abs(line[0][1]-line[1][1]))>1e-9)rows.push(line);
  }
  return rows;
}
function witness(A,B){
  let record={d:Infinity};
  function test(p,x,y){
    const dx=y[0]-x[0],dy=y[1]-x[1];
    const t=clamp(((p[0]-x[0])*dx+(p[1]-x[1])*dy)/(dx*dx+dy*dy),0,1);
    const X=x[0]+t*dx,Y=x[1]+t*dy,d=(X-p[0])**2+(Y-p[1])**2;
    if(d<record.d)record={d,p,q:[X,Y]};
  }
  for(const [p,r] of A)for(const [q,s] of B){
    const x=r[0]-p[0],y=r[1]-p[1],u=s[0]-q[0],v=s[1]-q[1],dx=q[0]-p[0],dy=q[1]-p[1],den=x*v-y*u;
    if(Math.abs(den)>1e-14){
      const t=(dx*v-dy*u)/den,h=(dx*y-dy*x)/den;
      if(t>=0&&t<=1&&h>=0&&h<=1){const a=[p[0]+t*x,p[1]+t*y];return {d:0,p:a,q:a}}
    }
    test(p,q,s);test(r,q,s);test(q,p,r);test(s,p,r);
  }
  record.d=Math.sqrt(record.d);return record;
}
function projected(A,B){
  function union(segments){
    const spans=segments.map(([a,b])=>[Math.min(a[1],b[1]),Math.max(a[1],b[1])]).sort((a,b)=>a[0]-b[0]);
    let ranges=[];
    for(const [l,h] of spans){
      let prev=ranges.at(-1);
      if(prev&&l<=prev[1])prev[1]=Math.max(prev[1],h);
      else ranges.push([l,h])
    }
    return ranges;
  }
  let d=0;
  const other=union(B);
  for(const [l,h] of union(A))for(const [u,v] of other)d+=Math.max(0,Math.min(h,v)-Math.max(l,u));
  return d;
}
function levelInit(){
  const z=a.data.point_mm[2], e=$('level');
  let lo=Infinity,hi=-Infinity;
  for(const row of [a,b])if(row){
    for(let i=2;i<row.p.pos.length;i+=3){lo=Math.min(lo,row.p.pos[i]);hi=Math.max(hi,row.p.pos[i])}
  }
  e.min=Math.floor(lo);e.max=Math.ceil(hi);e.value=z.toFixed(1);
}
function section(){
  const z=+$('level').value;
  $('levelText').textContent=z.toFixed(1)+' mm';
  const A=segments(a.p,z),B=b?segments(b.p,z):[];
  const ctx=$('cutPlot').getContext('2d');ctx.clearRect(0,0,578,348);
  const all=A.concat(B).flat();
  $('numbers').textContent=!b?'选邻束 B 可比较边距':!A.length||!B.length?'本层没有同时切到两束':'';
  if(!all.length){$('numbers').textContent='本层没有切到所选网格';return}
  let l=Infinity,r=-Infinity,t=Infinity,bot=-Infinity;
  for(const [x,y] of all){l=Math.min(l,x);r=Math.max(r,x);t=Math.min(t,y);bot=Math.max(bot,y)}
  const k=Math.min(500/Math.max(1,r-l),278/Math.max(1,bot-t));
  const uv=p=>[289+(p[0]-(l+r)*.5)*k,174-(p[1]-(bot+t)*.5)*k];
  ctx.font='20px Segoe UI';ctx.fillStyle='#666d7d';ctx.fillText('前',15,328);ctx.fillText('后',15,32);
  ctx.save();ctx.beginPath();ctx.rect(35,5,538,332);ctx.clip();
  ctx.lineWidth=1.8;ctx.strokeStyle='#b9c0d3';ctx.beginPath();
  for(const p of parts.values()){
    if(p===a.p||p===b?.p||!p.mesh.visible||p.role!=='lock')continue;
    const g=p.mesh.geometry;
    if(!g.boundingBox)g.computeBoundingBox();
    const {min,max}=g.boundingBox,pad=60/k;
    if(max.z<z||min.z>z||min.x>r+pad||max.x<l-pad||min.y>bot+pad||max.y<t-pad)continue;
    for(const [q,u] of segments(p,z)){ctx.moveTo(...uv(q));ctx.lineTo(...uv(u))}
  }
  ctx.stroke();ctx.restore();
  for(const [lines,c] of [[A,'#00857b'],[B,'#8050bf']]){
    ctx.beginPath();ctx.strokeStyle=c;ctx.lineWidth=3;ctx.lineCap='round';
    for(const [p,q] of lines){ctx.moveTo(...uv(p));ctx.lineTo(...uv(q))}
    ctx.stroke();
  }
  if(!A.length||!B.length)return;
  const w=witness(A,B);
  ctx.strokeStyle='#dc5d24';ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=2;
  ctx.beginPath();ctx.moveTo(...uv(w.p));ctx.lineTo(...uv(w.q));ctx.stroke();
  for(const p of [w.p,w.q]){ctx.beginPath();ctx.arc(...uv(p),5,0,Math.PI*2);ctx.fill()}
  $('numbers').innerHTML='截面边界最近距离　<strong>'+w.d.toFixed(2)+' mm</strong><br>侧面投影重叠　'+projected(A,B).toFixed(2)+' mm'+(w.d<1e-6?' · 相接或相交':'');
}
function smooth(x){x=clamp(x,0,1);return x*x*x*(10+x*(-15+x*6))}
function preview(){
  if(spot)$('near').replaceChildren();
  if(a.p.editable)for(const p of parts.values()){
    if(p.owner===a.p.owner&&p.editable)deformPart(p);
  }
  refresh()
}
function deformPart(p){
  const t=trial,d=t.delta_mm;
  if(before||!different(t))p.pos.set(p.base);
  else{
    for(let i=0;i<p.flow.length;i++){
      const j=i*3,k=smooth(1-Math.abs(p.flow[i]-a.at)/t.radius)*smooth(p.flow[i]/.08);
      if(!p.normal){for(let e=0;e<3;e++)p.pos[j+e]=p.base[j+e]+k*d[e];continue}
      let u=0,n=0;
      for(let e=0;e<3;e++){
        let x=p.base[j+e]-p.center[j+e];
        u+=p.width[j+e]*(d[e]+x*t.width_pct/100);
        n+=p.normal[j+e]*(d[e]+x*t.depth_pct/100)
      }
      for(let e=0;e<3;e++)p.pos[j+e]=p.base[j+e]+k*(u*p.width[j+e]+n*p.normal[j+e]);
    }
  }
  const g=p.mesh.geometry;
  g.attributes.position.needsUpdate=true;g.computeVertexNormals();g.computeBoundingSphere();g.computeBoundingBox();
}
const limits=[['左右',-15,15,.1,'mm'],['前后',-15,15,.1,'mm'],['上下',-15,15,.1,'mm'],
              ['影响范围',2,85,1,'%'],['宽度',-50,50,1,'%'],['厚度',-50,50,1,'%']];
function remember(){
  if(!history.length||JSON.stringify(trial)!==JSON.stringify(history.at(-1)))history.push(structuredClone(trial));
  if(history.length>60)history.shift();before=false;
}
function sliders(){
  limits.forEach(([name,l,h,step],i)=>{
    const div=document.createElement('div');
    div.innerHTML='<label class="flex" for="s'+i+'">'+name+'<output id="o'+i+'"></output></label><input type="range" id="s'+i+'" min="'+l+'" max="'+h+'" step="'+step+'">';
    $('sliders').append(div);
    const input=$('s'+i);
    input.onpointerdown=remember;
    input.onkeydown=e=>{if(!e.repeat)remember()};
    input.oninput=()=>{
      before=false;
      if(i<3)trial.delta_mm[i]=+input.value;
      else if(i===3)trial.radius=input.value/100;
      else trial[i===4?'width_pct':'depth_pct']=+input.value;
      preview()
    };
  });
}
function syncSliders(){
  const vals=[...trial.delta_mm,trial.radius*100,trial.width_pct,trial.depth_pct];
  for(let i=0;i<vals.length;i++){
    $('s'+i).value=vals[i];$('s'+i).disabled=trial.preserve_front&&i!==1&&i!==3;
    $('s'+i).parentElement.hidden=i>=4&&!a.p.normal;
    $('o'+i).textContent=Number(vals[i].toFixed(2))+' '+limits[i][4];
  }
  $('front').checked=trial.preserve_front;
  $('front').parentElement.hidden=!!a.p.normal;
  $('editHint').textContent=a.p.normal?'局限在发束横截面内。调宽厚时保留尖端与发根。':'沿发流逐渐衰减，发根固定。前后向为正时移向脑后。';
}
function on(id,val){$(id).classList.toggle('on',!!val);$(id).setAttribute('aria-pressed',!!val)}
function ui(){
  for(const [row,n] of [[a,'a'],[b,'b']]){
    $(n+'Name').textContent=short(row?.p.name);
    $(n+'Pos').textContent=row?.at!=null?'根 → 梢  '+(100*row.at).toFixed(1)+'%':row?'面 '+row.tri:n==='b'?'选邻束':'';
    on('slot'+n.toUpperCase(),chosen===n)
  }
  const group=[...family].filter(k=>k!==a.p.name);
  $('alias').textContent=group.length?'同组  '+group.map(short).join('、'):'同组只标归属，调整仅影响 A。';
  $('tools').hidden=!a.p.editable;$('disabled').hidden=a.p.editable;
  $('disabled').textContent='此网格没有可调发流或已锁定，仍可在表面标记、量截面和保存意见。';
  $('status').textContent=(wire&&!leak?'布线显示'+a.p.wire+'。':'')+(leak?'点红色可记录露肤位置。正常的脸部也会显示为红色。':'空心标记表示该点被遮住。')+(different(trial)?' 已试调，未改动工程。':'');
  $('spot').hidden=!spot;
  $('subtitle').textContent=spot&&scope==='all'?'黄圈定位已记录的头部点，可能被遮住':'';
  $('message').textContent=different(trial)?'仅在本页试调':'';
  $('undo').disabled=!history.length;$('undoView').disabled=!different(trial);
  $('hint').textContent=drag?'拖动调整 A · 关闭拖动后可旋转':'拖动旋转 · 滚轮缩放 · 右键平移 · 单击选点';
  $('help').textContent=different(trial)?'保存会带上试调参数，工程保持不变。':'保存后可载入意见，恢复选点和视角。';
  $('clip').disabled=scope!=='all'||leak;
  $('tone').disabled=leak;
  $('wire').disabled=leak;
  for(const [id,v] of Object.entries({wire,leak,clip:clip&&!leak,tone:plain,drag,undoView:before}))on(id,v);
  for(let id of ['note','edit','slice'])$(id).hidden=id!==tab;
  for(let [id,val] of [['scope',scope],['tabs',tab]])for(const btn of $(id).children)btn.classList.toggle('on',btn.dataset.id===val);
  syncSliders()
}
function list(){
  const field=$('search'),el=$('list');
  el.replaceChildren();el.hidden=false;
  for(const [name,p] of parts){
    if(p.role!=='lock'||!name.toLowerCase().includes(field.value.trim().toLowerCase()))continue;
    const btn=document.createElement('button'),label=document.createElement('span');
    const group=$('family').classList.contains('on');
    btn.textContent=short(name);label.textContent=group?(family.has(name)?'✓ 已在组内':'＋ 加入'):(p===a.p?'A':p===b?.p?'B':'');
    btn.append(label);el.append(btn);
    btn.onclick=()=>{
      if(group){
        if(name!==a.p.name)family.has(name)?family.delete(name):family.add(name);
        list();refresh();return;
      }
      select(mid(p));el.hidden=true;field.value='';
    };
  }
}
function packet(){
  return {format:meta.format,project:meta.project,base:meta.base,a:a.data,b:b?.data||null,
    family:[...family],intent:$('intent').value,note:$('memo').value,camera:pose(),
    display:{scope,tab,wire,leak,clip,plain,level_mm:+$('level').value},
    exposed:spot?{pick:spot.row.data,camera:spot.camera}:null,trial:different(trial)?trial:null};
}
function valid(d){
  if(!meta.intents[d.intent]||!d.a)throw Error('请标记本束');
  if(['follow','cover','join','separate'].includes(d.intent)&&!d.b)throw Error('请选相邻发束 B');
  if(d.trial&&d.intent==='protect')throw Error('保留不动时请先还原试调');
  return d;
}
function restore(d){
  valid(d);
  if(d.base!==meta.base||d.format!==meta.format||d.project!==meta.project)throw Error('与当前工程或版本不匹配');
  const A=loadAnchor(d.a),B=loadAnchor(d.b),c=d.camera,t=d.trial;
  if(B?.p===A.p||!d.family.every(k=>parts.get(k)?.role==='lock')||
     c.center_mm.length!==3||![...c.center_mm,c.height_mm,c.yaw_deg,c.elevation_deg].every(Number.isFinite)||
     c.height_mm<=0||Math.abs(c.elevation_deg)>90)throw Error('标记内容无效');
  if(t&&(!A.p.editable||t.delta_mm.length!==3||![t.radius,...t.delta_mm,t.width_pct,t.depth_pct].every(Number.isFinite)||
    t.radius<.02||t.radius>.85||t.delta_mm.some(x=>Math.abs(x)>15)||typeof t.preserve_front!=='boolean'||Math.abs(t.width_pct)>50||Math.abs(t.depth_pct)>50||
    (t.preserve_front&&(A.p.normal||t.delta_mm[0]||t.delta_mm[2]))||
    (!A.p.normal&&(t.width_pct||t.depth_pct))))throw Error('试调数据无效');
  const v=d.display||{scope:'all',tab:'note'};
  if(!['all','pair','single'].includes(v.scope)||!['note','edit','slice'].includes(v.tab)||!d.family.includes(A.p.name)||new Set(d.family).size!==d.family.length)throw Error('检查范围无效');
  let S=null;
  if(d.exposed){
    const pc=d.exposed.camera;
    if(!d.exposed.pick||pc.center_mm.length!==3||![...pc.center_mm,pc.height_mm,pc.yaw_deg,pc.elevation_deg].every(Number.isFinite)||
       pc.height_mm<=0||Math.abs(pc.elevation_deg)>90)throw Error('露肤位置无效');
    S={row:loadAnchor(d.exposed.pick,'head'),camera:pc};
  }
  if(a&&different(trial)){trial=idle();preview()}
  a=A;b=B;cam=c;family=new Set(d.family);trial=t||idle();history=[];chosen='a';scope=v.scope;tab=v.tab;spot=S;
  wire=!!v.wire;leak=!!v.leak;clip=!!v.clip;plain=!!v.plain;
  before=drag=false;$('memo').value=d.note||'';$('intent').value=d.intent;
  levelInit();if(Number.isFinite(v.level_mm))$('level').value=v.level_mm;preview();nearby()
}
function download(blob,name){
  const link=document.createElement('a'),url=URL.createObjectURL(blob);link.href=url;
  link.download=name;link.click();setTimeout(()=>URL.revokeObjectURL(url),5000)
}
// Encode evaluated object IDs in an unlit pass. At a contour the frontmost
// object wins, even when the two pieces belong to the same visual lock.
function objectMap(n){
  const target=new T.WebGLRenderTarget(n,n,{minFilter:T.NearestFilter,magFilter:T.NearestFilter});
  const items=[null],pixels=new Uint8Array(n*n*4);
  try{
    for(const p of parts.values()){
      if(!p.mesh.visible)continue;
      let id=items.length;
      if(!p.mask){
        p.mask=new T.MeshBasicMaterial({side:T.DoubleSide,toneMapped:false});
      }
      p.mask.color.setRGB((id&255)/255,((id>>8)&255)/255,((id>>16)&255)/255);
      items.push(p);p.shown=p.mesh.material;p.mesh.material=p.mask;
      if(p.line){p.wired=p.line.visible;p.line.visible=false}
    }
    renderer.setRenderTarget(target);renderer.render(scene,camera);
    renderer.readRenderTargetPixels(target,0,0,n,n,pixels);
    const codes=new Uint32Array(n*n);
    for(let j=0;j<codes.length;j++){
      const i=j*4;codes[j]=pixels[i]+pixels[i+1]*256+pixels[i+2]*65536;
    }
    return {codes,items}
  }finally{
    renderer.setRenderTarget(null);target.dispose();
    for(const p of items.slice(1)){
      p.mesh.material=p.shown;if(p.line)p.line.visible=p.wired;
    }
  }
}
function ink(canvas,angle){
  const n=1540;
  cameraAt({...meta.camera,yaw_deg:angle,elevation_deg:0},1);
  const {codes,items}=objectMap(n),tmp=document.createElement('canvas');
  resize(tmp,n,n);resize(canvas,1000,1000);
  const ctx=tmp.getContext('2d'),data=ctx.createImageData(n,n);
  const colors=items.map(p=>p&&family.has(p.name)?[87,204,193]:[255,255,255]);
  for(let y=0;y<n;y++)for(let x=0;x<n;x++){
    const j=y*n+x,id=codes[j],off=4*((n-1-y)*n+x);
    const border=(x&&codes[j-1]!==id)||(x<n-1&&codes[j+1]!==id)||
      (y&&codes[j-n]!==id)||(y<n-1&&codes[j+n]!==id)||
      (x&&y&&codes[j-1-n]!==id)||(x<n-1&&y<n-1&&codes[j+1+n]!==id)||
      (x&&y<n-1&&codes[j-1+n]!==id)||(x<n-1&&y&&codes[j+1-n]!==id);
    const c=border?[42,37,58]:colors[id];
    data.data[off]=c[0];data.data[off+1]=c[1];data.data[off+2]=c[2];data.data[off+3]=255;
  }
  ctx.putImageData(data,0,0);
  const out=canvas.getContext('2d');out.imageSmoothingQuality='high';out.drawImage(tmp,0,0,1000,1000);
}
function nearby(){
  const el=$('near');el.replaceChildren();
  if(!spot)return;
  const n=256,center=spot.row.data.point_mm;
  const local={...spot.camera,center_mm:center,height_mm:meta.camera.height_mm*.09};
  // Search in the recorded view, not the user's current orbit or isolation mode.
  const saved=[...parts.values()].map(p=>[p,p.mesh.visible]);
  let map;
  try{
    for(const [p] of saved)p.mesh.visible=p.role!=='extra';
    cameraAt(local,1);map=objectMap(n);
  }finally{
    for(const [p,on] of saved)p.mesh.visible=on;
    cameraAt(cam,$('main').clientWidth/$('main').clientHeight);
  }
  const {items,codes}=map,found=new Map();
  for(let j=0;j<codes.length;j++){
    const p=items[codes[j]];
    if(!p||p.role!=='lock')continue;
    let x=j%n+.5-n/2,y=Math.floor(j/n)+.5-n/2,d=x*x+y*y;
    if(d<n*n/4&&(!found.has(p)||found.get(p).d>d))found.set(p,{x,y,d});
  }
  if(!found.size){el.textContent='标记附近没有可见发束';return}
  el.append('附近可见');
  for(const [p,pt] of [...found].sort((a,b)=>a[1].d-b[1].d).slice(0,4)){
    const btn=document.createElement('button');btn.textContent=short(p.name);
    btn.title='按当前选择设为 A 或 B';
    btn.onclick=()=>{
      cameraAt(local,1);
      ray.setFromCamera({x:pt.x*2/n,y:pt.y*2/n},camera);
      const hit=ray.intersectObject(p.mesh,false)[0];
      cameraAt(cam,$('main').clientWidth/$('main').clientHeight);
      if(!hit){warn('该边缘已改变，请重新点红色');return}
      const i=hit.faceIndex;
      const tri=[0,1,2].map(k=>V().fromArray(p.pos,p.idx[3*i+k]*3));
      const weights=T.Triangle.getBarycoord(hit.point,...tri,V());
      if(weights){leak=plain=false;scope='all';select(anchor(p,i,weights.toArray()));refresh()}
    };
    el.append(btn)
  }
}

let drawn=[];
function board(){
  const el=$('board');el.replaceChildren();drawn=[];clearTimeout(thumbTimer);
  const paired=refs.size>0,same=meta.family.length===family.size&&meta.family.every(k=>family.has(k));
  busy=true;palette(true);
  for(const role of (paired?['reference','model']:['model'])){
    for(let i=0;i<3;i++){
      const tile=document.createElement('div'),title=document.createElement('span'),c=document.createElement('canvas');
      tile.className='tile '+role;
      title.textContent=(role==='model'?'网格投影':'参考')+' · '+labels[i]+(role==='reference'&&refs.has(viewKeys[i])?(same&&refs.get(viewKeys[i]).path?' · 示意范围':' · 未标色'):'');
      tile.append(title,c);el.append(tile);drawn.push({c,title:title.textContent});
      if(role==='model')ink(c,views[i]);
      else{
        resize(c,1000,1000);const ctx=c.getContext('2d'),ref=refs.get(viewKeys[i]);
        ctx.fillStyle='#fff';ctx.fillRect(0,0,1000,1000);
        if(!ref){ctx.fillStyle='#62667d';ctx.font='32px Segoe UI';ctx.fillText('没有这个角度的原图',350,510);continue}
        const {image,path}=ref,w=image.naturalWidth,h=image.naturalHeight,k=1000/Math.max(w,h);
        ctx.setTransform(k,0,0,k,(1000-w*k)/2,(1000-h*k)/2);ctx.drawImage(image,0,0);
        if(path&&same){ctx.fillStyle='rgba(0,184,161,.47)';ctx.fill(new Path2D(path),'evenodd')}
      }
    }
  }
  $('refState').textContent=(paired?(same?'参考图标色仅示意录入的范围。':'选区已变，参考图保留原样。'):'未载入参考图。')+' 模型青色为整组可见区域，隐藏附件。';
  busy=false;palette();renderMain();
}
function exportBoard(){
  const c=document.createElement('canvas'),n=drawn.length/3;
  resize(c,3000,n*1070);
  const ctx=c.getContext('2d');
  drawn.forEach(({title,c},i)=>{
    const x=i%3*1000,y=Math.floor(i/3)*1070;
    ctx.fillStyle=i<3&&n>1?'#f0eff6':'#dcf2ef';ctx.fillRect(x,y,1000,70);
    ctx.fillStyle='#28374f';ctx.font='bold 30px Segoe UI';ctx.textAlign='center';
    ctx.fillText(meta.title+'   /   '+[...family].map(short).join(' + ')+'   /   '+title+(i<3&&n>1?'':before?' · 原形':different(trial)?' · 试调':''),x+500,y+46,950);
    ctx.drawImage(c,x,y+70);
  });
  c.toBlob(blob=>download(blob,short(a.p.name)+'-三视对照.png'));
}
function hook(){
  controls();sliders();
  for(const [id,text] of Object.entries(meta.intents))$('intent').append(new Option(text,id));
  $('intent').value='inspect';
  $('returnSpot').onclick=()=>{cam=structuredClone(spot.camera);scope='all';leak=true;tab='note';before=drag=false;preview();nearby()};
  $('clearSpot').onclick=()=>{spot=null;nearby();refresh()};
  $('slotA').onclick=()=>{chosen='a';ui()};$('slotB').onclick=()=>{chosen='b';ui()};
  $('search').onfocus=$('search').oninput=list;
  $('family').onclick=()=>{const open=$('family').classList.toggle('on');$('list').hidden=!open;if(open)list()};
  document.addEventListener('pointerdown',e=>{
    if(!e.target.closest('#search,#list,#family')){$('list').hidden=true;on('family',false)}
  });
  $('scope').onclick=e=>{if(e.target.dataset.id){scope=e.target.dataset.id;leak=false;refresh()}};
  $('tabs').onclick=e=>{if(e.target.dataset.id){tab=e.target.dataset.id;drag=false;plain=leak=before=false;preview()}};
  $('wire').onclick=()=>{wire=!wire;refresh()};
  $('leak').onclick=()=>{leak=!leak;if(leak){scope='all';drag=before=false;tab='note'}preview()};
  $('clip').onclick=()=>{clip=!clip;refresh()};
  $('tone').onclick=()=>{plain=!plain;refresh()};
  $('level').oninput=()=>{section();renderMain()};
  $('drag').onclick=()=>{drag=!drag;before=false;preview()};
  $('front').onchange=()=>{
    remember();trial.preserve_front=$('front').checked;
    if(trial.preserve_front){trial.delta_mm=[0,trial.delta_mm[1],0];cam.yaw_deg=90;cam.elevation_deg=0}
    preview()
  };
  $('undo').onclick=()=>{if(history.length){trial=history.pop();before=false;preview()}};
  $('clear').onclick=()=>{remember();trial=idle();preview()};
  $('undoView').onclick=()=>{before=!before;preview()};
  $('fit').onclick=()=>{cam.center_mm=hitPoint(a.p,a.tri,a.w).toArray();cam.height_mm=meta.camera.height_mm*.32;renderMain()};
  $('reset').onclick=()=>{cam=structuredClone(meta.camera);renderMain()};
  $('grid').onclick=()=>{$('compare').hidden=false;board()};
  $('close').onclick=()=>{$('compare').hidden=true;thumbnails()};
  $('download').onclick=exportBoard;
  $('open').onclick=()=>$('input').click();
  $('input').onchange=async e=>{
    try{if(e.target.files[0]){restore(JSON.parse(await e.target.files[0].text()));warn('已恢复两侧标记和视角')}}
    catch(error){warn(error.message)}finally{e.target.value=''}
  };
  $('save').onclick=()=>{
    try{
      const note=valid(packet());
      download(new Blob([JSON.stringify(note,null,2)],{type:'application/json'}),short(a.p.name)+'-r'+meta.base+'.json');
      warn(different(trial)?'已导出标记和试调参数':'已导出标记，模型未变')
    }catch(error){warn(error.message)}
  };
  new ResizeObserver(()=>renderMain()).observe($('viewport'));
}
const refs=new Map();
async function start(){
  $('project').textContent=meta.title;$('rev').textContent='r'+meta.base;
  renderer=new T.WebGLRenderer({canvas:$('main'),antialias:true,alpha:true,preserveDrawingBuffer:true});
  scene.add(new T.HemisphereLight(0xfffaff,0xe1e3ff,1.78));
  const key=new T.DirectionalLight(0xfffaf5,1.95),rim=new T.DirectionalLight(0xececff,.95);
  key.position.set(-3,-5,6);rim.position.set(3,4,4);scene.add(key,rim);
  const buf=binary($('geometry').textContent,Uint8Array);
  const mesh=await new Response(new Blob([buf]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
  for(const info of mesh)createPart(info);
  $('geometry').remove();$('data').remove();
  for(const [k,ref] of Object.entries(meta.refs)){
    const image=new Image();image.src=ref.src;await image.decode();refs.set(k,{image,path:ref.outline});
  }
  $('count').textContent=mesh.filter(p=>p.role==='lock').length+' 个网格';
  $('clip').hidden=!mesh.some(p=>p.role==='extra');$('leak').hidden=!mesh.some(p=>p.role==='head');
  family=new Set(meta.family);a=mid(parts.get(meta.focus));b=mid(parts.get(meta.neighbor));
  cam=structuredClone(meta.camera);trial=idle();
  views.forEach((angle,i)=>{
    const btn=document.createElement('button');btn.innerHTML='<span>'+labels[i]+'</span><canvas></canvas>';
    btn.onclick=()=>{cam={...meta.camera,yaw_deg:angle,elevation_deg:0};renderMain()};
    $('below').append(btn)
  });
  levelInit();hook();
  if(meta.mark)restore(meta.mark);
  active=true;refresh();$('load').hidden=true;
}
start().catch(error=>{console.error(error);$('load').textContent='无法显示网格。请使用支持 WebGL 2 的浏览器。 '+error.message});
