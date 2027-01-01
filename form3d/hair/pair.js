"use strict";
const $=id=>document.getElementById(id);
const config=JSON.parse($("data").textContent);
const labels={front:"正面",three:"斜侧",side:"侧面",rear_three:"后斜",back:"背面",left:"另一侧",top:"正顶",high:"斜俯 55°"};
const vector=(...v)=>new T.Vector3(...v);
const canvas=$("canvas"), scenes=[new T.Scene(),new T.Scene()],items=[new Map(),new Map()];
const camera=new T.OrthographicCamera(-1,1,1,-1,.01,1e5);
const center=vector(), pan=vector(), ray=new T.Raycaster();
let renderer,view,az,el,zoom=1,span=1,focus=config.focus||"",solo=false,wire=false,tint=false,clip=true,layer="",frameId=0;
const key=$("key"),stage=$("stage"),art=$("art");
let clay=false;
const linemat=new T.LineBasicMaterial({color:0x163544,transparent:true,opacity:.58,depthWrite:false});
function array(data,Type){
  const bin=atob(data), buf=new Uint8Array(bin.length);
  for(let i=0;i<bin.length;i++)buf[i]=bin.charCodeAt(i);
  return new Type(buf.buffer);
}
function add(row){
  const n=row.copy?1:row.side;
  const original=items[0].get(row.name);
  let geom,source=row;
  if(row.copy){geom=original.geometry;source=original.userData}
  else{
    geom=new T.BufferGeometry();
    geom.setAttribute("position",new T.BufferAttribute(array(row.xyz,Float32Array),3));
    geom.setIndex(new T.BufferAttribute(array(row.index,Uint32Array),1));
    if(row.shading)geom.setAttribute("normal",new T.BufferAttribute(array(row.shading,Float32Array),3));
    else geom.computeVertexNormals();
    if(row.rgb)geom.setAttribute("color",new T.BufferAttribute(array(row.rgb,Float32Array),3));
    geom.computeBoundingBox();
  }
  const mat=new T.MeshStandardMaterial({side:T.DoubleSide,roughness:.69,metalness:.03,polygonOffset:true,polygonOffsetFactor:1,polygonOffsetUnits:1});
  if(row.copy){
    mat.map=original.material.map;
    mat.alphaTest=original.material.alphaTest;
  }else if(row.png){
    geom.setAttribute("uv",new T.BufferAttribute(array(row.uv,Float32Array),2));
    mat.map=new T.TextureLoader().load("data:image/png;base64,"+row.png,schedule);
    mat.map.flipY=false;
    mat.map.colorSpace=T.SRGBColorSpace;
    mat.alphaTest=row.cutoff;
  }
  const obj=new T.Mesh(geom,mat);
  obj.name=row.name;
  obj.userData={wire:source.wire,color:source.color,edges:source.edges,map:mat.map};
  items[n].set(obj.name,obj);scenes[n].add(obj);
}
function showEdges(mesh,on){
  if(on&&!mesh.userData.lines){
    const geom=mesh.geometry;
    let lines;
    if(mesh.userData.edges){
      lines=new T.BufferGeometry();
      lines.setAttribute("position",geom.getAttribute("position"));
      lines.setIndex(new T.BufferAttribute(array(mesh.userData.edges,Uint32Array),1));
    }else lines=new T.WireframeGeometry(geom);
    mesh.userData.lines=new T.LineSegments(lines,linemat);
    mesh.add(mesh.userData.lines);
  }
  if(mesh.userData.lines)mesh.userData.lines.visible=on;
}
function refresh(fit=false){
  const box=new T.Box3(),shown=[0,0],kinds=new Set();
  items.forEach((set,index)=>set.forEach(mesh=>{
    const isExtra=config.accessories.includes(mesh.name),selected=mesh.name===focus;
    const host=config.hosts[mesh.name];
    const original=index===0&&config.spread?.[focus]?.source===mesh.name;
    const visible=name=>solo?name===focus||original:!layer||config.layers[layer].includes(name);
    mesh.visible=isExtra?clip&&(host?visible(host):!solo&&!layer):visible(mesh.name);
    if(!mesh.visible)return;
    const delta=index===1&&config.spread?.[host||mesh.name]?.delta;
    if(delta)mesh.position.fromArray(delta).multiplyScalar(Number($("spread").value)/100);
    const neutral=clay||selected||(tint&&!isExtra);
    const map=neutral?null:mesh.userData.map;
    const rgb=!neutral&&mesh.geometry.hasAttribute("color");
    if(map!==mesh.material.map||rgb!==mesh.material.vertexColors){
      mesh.material.map=map;mesh.material.vertexColors=rgb;mesh.material.needsUpdate=true;
    }
    mesh.material.color.set(clay?"#d1ced6":selected?"#30bcb0":mesh.userData.color);
    if(tint&&!clay&&!isExtra&&!selected)mesh.material.color.setHSL((.59+config.keys.indexOf(mesh.name)*.618034)%1,.42,.52);
    const draw=wire&&(focus?selected:!isExtra);
    showEdges(mesh,draw);
    if(draw)kinds.add(mesh.userData.wire);
    if(!isExtra){
      shown[index]++;
      if(fit)box.union(mesh.geometry.boundingBox.clone().translate(mesh.position));
    }
  }));
  if(fit&&!box.isEmpty()){
    box.getCenter(center);const size=box.getSize(vector());
    span=Math.max(...size.toArray())*1.105;
    pan.set(0,0,0);zoom=1;
  }
  key.value=focus;
  $("layer").value=layer;
  $("solo").disabled=!focus;
  if(config.spread){
    $("rightTitle").textContent=Number($("spread").value)?"拉开展示":"合拢";
    $("leftTitle").textContent="拆分前";
  }
  for(const [name,on] of Object.entries({solo,wire,clip,tint,clay})){
    $(name).classList.toggle("on",on);$(name).setAttribute("aria-pressed",on);
  }
  $("base").textContent="r"+config.base+"　"+shown[0]+" 束";
  $("rev").textContent="r"+config.rev+"　"+shown[1]+" 束";
  $("info").textContent=[focus,...kinds,shown.includes(0)?"有一侧缺少该部件":""].filter(Boolean).join(" · ");
  schedule();
}
function angle(k){
  const v=config.views[k];
  view=k;az=(v.yaw_deg??v)*Math.PI/180;el=(v.elevation_deg??0)*Math.PI/180;
  pan.set(0,0,0);zoom=1;
  syncView();
}
function syncView(){
  const ref=config.refs[view];
  stage.classList.toggle("free",!ref);
  if(ref){art.src=ref.src;$("refName").textContent=labels[view]}
  for(const button of $("views").children)button.classList.toggle("on",button.dataset.key===view);
  $("status").textContent=ref?"":(labels[view]||"自由视角")+" · 无同角度线稿";
  schedule();
}
function schedule(){if(!frameId)frameId=requestAnimationFrame(render)}
function render(){
  frameId=0;
  const frame=stage.getBoundingClientRect(),a=$("before").getBoundingClientRect(),b=$("after").getBoundingClientRect();
  const top=$("before").firstElementChild.getBoundingClientRect().bottom;
  const width=Math.round(b.right-a.left),height=Math.max(1,Math.round(a.bottom-top-4));
  canvas.style.left=a.left-frame.left+"px";canvas.style.top=top-frame.top+"px";
  if(canvas.clientWidth!==width||canvas.clientHeight!==height)renderer.setSize(width,height);
  const w=Math.floor(a.width),ref=config.refs[view];
  const matched=ref?.width&&art.naturalWidth;
  const imageWidth=matched?Math.min(art.clientWidth-10,(art.clientHeight-8)*art.naturalWidth/art.naturalHeight):0;
  const extent=(imageWidth>0?ref.width*Math.min(w,height)/imageWidth:span)/zoom*.5;
  camera.right=extent*Math.max(1,w/height);camera.left=-camera.right;
  camera.top=extent*Math.max(1,height/w);camera.bottom=-camera.top;
  camera.updateProjectionMatrix();
  const target=(matched?vector(...ref.center):center.clone()).add(pan);
  camera.position.copy(target).addScaledVector(vector(Math.sin(az)*Math.cos(el),-Math.cos(az)*Math.cos(el),Math.sin(el)),span*3+center.distanceTo(target));
  // Keep image right = +X and up = +Y at the pole, as in geometry.basis("top").
  camera.up.set(-Math.sin(az)*Math.sin(el),Math.cos(az)*Math.sin(el),Math.cos(el));
  camera.lookAt(target);camera.updateMatrixWorld();
  renderer.setScissorTest(false);renderer.clear();
  renderer.setScissorTest(true);
  scenes.forEach((scene,n)=>{
    const x=n?width-w:0;
    renderer.setViewport(x,0,w,height);renderer.setScissor(x,0,w,height);
    scene.userData.key.position.copy(vector(-.6,.9,1).applyQuaternion(camera.quaternion));
    scene.userData.rim.position.copy(vector(1,.5,-.5).applyQuaternion(camera.quaternion));
    renderer.render(scene,camera);
  });
}
function pick(e){
  const a=$("before").getBoundingClientRect(),b=$("after").getBoundingClientRect(),r=canvas.getBoundingClientRect();
  const n=e.clientX>=b.left?1:0, col=n?b:a;
  ray.setFromCamera(new T.Vector2((e.clientX-col.left)/col.width*2-1,1-(e.clientY-r.top)/r.height*2),camera);
  const meshes=[...items[n].values()].filter(m=>m.visible&&!config.accessories.includes(m.name));
  return ray.intersectObjects(meshes,false)[0]?.object.name;
}
function controls(){
  let drag=null;
  canvas.oncontextmenu=e=>e.preventDefault();
  canvas.onpointerdown=e=>{
    canvas.setPointerCapture(e.pointerId);
    drag={x:e.clientX,y:e.clientY,pan:e.button===2||e.shiftKey,moved:false};
  };
  canvas.onpointermove=e=>{
    if(!drag)return;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(!drag.moved&&Math.hypot(dx,dy)<3)return;
    drag.moved=true;drag.x=e.clientX;drag.y=e.clientY;
    if(drag.pan){
      pan.add(vector(-dx,dy,0).applyQuaternion(camera.quaternion).multiplyScalar(2*camera.top/canvas.clientHeight));
    }else{
      az-=dx*.009;el=Math.max(-1.55,Math.min(1.55,el+dy*.009));
      if(view){view=null;syncView()}
    }
    schedule();
  };
  canvas.onpointerup=e=>{
    if(drag&&!drag.moved&&!drag.pan){
      const hit=pick(e);
      if(hit||!solo){focus=hit||"";refresh()}
    }
    drag=null;
  };
  canvas.onpointercancel=()=>drag=null;
  canvas.ondblclick=e=>{
    const hit=pick(e);
    if(hit){focus=hit;solo=!solo;refresh(true)}
  };
  canvas.onwheel=e=>{
    e.preventDefault();zoom=Math.max(.4,Math.min(18,zoom*Math.exp(-.0012*e.deltaY)));schedule();
  };
  key.onchange=()=>{focus=key.value;if(!focus)solo=false;layer="";refresh(true)};
  $("layer").onchange=e=>{layer=e.target.value;solo=false;focus="";refresh()};
  $("solo").onclick=()=>{solo=!solo;refresh(true)};
  $("wire").onclick=()=>{wire=!wire;refresh()};
  $("tint").onclick=()=>{tint=!tint;clay=false;refresh()};
  $("clay").onclick=()=>{clay=!clay;tint=false;refresh()};
  $("spread").oninput=()=>refresh();
  $("clip").onclick=()=>{clip=!clip;refresh()};
  $("reset").onclick=()=>{focus=layer="";solo=wire=tint=clay=false;clip=true;$("spread").value=0;angle(config.view);refresh(true)};
  art.onload=schedule;
  new ResizeObserver(schedule).observe(stage);
}
async function start(){
  document.title=$("title").textContent=config.title;
  for(const [k,name] of Object.entries(labels)){
    const btn=document.createElement("button");btn.textContent=name;btn.dataset.key=k;
    btn.onclick=()=>angle(k);$("views").append(btn);
  }
  key.add(new Option("选中发束",""));
  config.keys.forEach(k=>key.add(new Option(k,k)));
  for(const name of Object.keys(config.layers))$("layer").add(new Option(name,name));
  $("layer").hidden=!Object.keys(config.layers).length;
  $("clip").hidden=!config.accessories.length;
  $("splitTools").hidden=!config.spread;
  renderer=new T.WebGLRenderer({canvas,antialias:true,alpha:true});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));renderer.autoClear=false;
  for(const scene of scenes){
    const key=new T.DirectionalLight(0xfff9f1,2.12),rim=new T.DirectionalLight(0xc6eeff,1.65);
    scene.add(new T.HemisphereLight(0xf4f7ff,0x777794,1.25),key,rim);
    scene.userData={key,rim};
  }
  const zipped=array($("geometry").textContent,Uint8Array);
  const stream=new Blob([zipped]).stream().pipeThrough(new DecompressionStream("gzip"));
  const rows=JSON.parse(await new Response(stream).text());
  rows.forEach(add);
  controls();angle(config.view);refresh(true);
  $("load").hidden=true;
}
start().catch(err=>{$("load").textContent="无法显示网格 · "+err.message;console.error(err)});
