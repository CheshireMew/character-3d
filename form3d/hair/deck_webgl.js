const $=id=>document.getElementById(id), canvas=document.querySelector('canvas');
const url=new URLSearchParams(location.search),sheet=url.get('sheet');
if(sheet)document.body.classList.add('sheet');
const gl=canvas.getContext('webgl2',{alpha:true,antialias:true,preserveDrawingBuffer:true});
if(!gl){$('titles').textContent='请在已开启硬件加速的浏览器中打开此文件。';throw Error('WebGL 2')}
const program=gl.createProgram();
function shader(kind,src,prog=program){
  const s=gl.createShader(kind);gl.shaderSource(s,'#version 300 es\nprecision highp float;\n'+src);gl.compileShader(s);
  if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
  gl.attachShader(prog,s);
}
shader(gl.VERTEX_SHADER,`
layout(location=0) in vec3 point;
layout(location=1) in vec3 tint;
layout(location=2) in vec2 uv;
out vec2 tex;
out vec3 c;
uniform vec3 origin;
uniform vec2 framing;
uniform mat3 turn;
uniform float shift;
uniform bool curve;
void main(){
 vec3 p=turn*(curve?point:point*1000.-origin);
 gl_Position=vec4(p.x*framing.x,(p.y+shift)*framing.y,-p.z/490.,1.);
 tex=uv;c=tint;
}`);
shader(gl.FRAGMENT_SHADER,`
uniform sampler2D atlas;
uniform int kind;
uniform vec3 pigment;
in vec2 tex;in vec3 c;out vec4 color;
void main(){
 vec3 rgb=pow(max(c,vec3(0.)),vec3(1./2.2));
 ${pigmentShader}
 color=vec4(rgb,1.);
}`);
gl.linkProgram(program);
if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
gl.useProgram(program);
const U=Object.fromEntries(['origin','framing','turn','shift','curve','kind','pigment'].map(n=>[n,gl.getUniformLocation(program,n)]));
gl.uniform3fv(U.origin,model.center);
gl.enable(gl.DEPTH_TEST);
function bytes(s){return Uint8Array.from(atob(s),c=>c.charCodeAt(0))}
function bind(target,data){
 const buffer=gl.createBuffer();gl.bindBuffer(target,buffer);gl.bufferData(target,data,gl.STATIC_DRAW);
}
function attr(i,n){gl.enableVertexAttribArray(i);gl.vertexAttribPointer(i,n,gl.FLOAT,false,0,0)}
const groups=['head','fringe','cheeks','side','back','lining'];
const palette=[[0,0,0],[.52,.31,.73],[.89,.47,.39],[.22,.57,.72],[.26,.32,.57],[.13,.10,.20]];
let textureReady;const maps=[];
function parse(source){
 const data=bytes(source),size=new DataView(data.buffer).getUint32(12,true);
 const doc=JSON.parse(new TextDecoder().decode(data.subarray(20,20+size)));
 function view(i){
  const v=doc.bufferViews[i],p=28+size+(v.byteOffset||0);
  return data.subarray(p,p+v.byteLength);
 }
 function read(i){return view(doc.accessors[i].bufferView)}
 if(doc.images)textureReady=Promise.all(doc.images.map((item,i)=>{
   const img=new Image();
   img.src=URL.createObjectURL(new Blob([view(item.bufferView)],{type:item.mimeType}));
   return img.decode().then(()=>{
     maps[i]=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,maps[i]);
     gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,img);
     gl.generateMipmap(gl.TEXTURE_2D);URL.revokeObjectURL(img.src);
   });
 }));
 return doc.nodes.map(node=>{
  const v=gl.createVertexArray();gl.bindVertexArray(v);
  const m=doc.meshes[node.mesh].primitives[0];
  ['POSITION','COLOR_0','TEXCOORD_0'].forEach((name,j)=>{bind(gl.ARRAY_BUFFER,read(m.attributes[name]));attr(j,j===2?2:3)});
  bind(gl.ELEMENT_ARRAY_BUFFER,read(m.indices));
  const spec=doc.accessors[m.indices];
  return {v,count:spec.count,type:spec.componentType,g:groups.indexOf(node.extras.region)};
 });
}
const lines=gl.createVertexArray();gl.bindVertexArray(lines);bind(gl.ARRAY_BUFFER,bytes(model.guides));attr(0,3);
function schedule(){if(!ref)ref=requestAnimationFrame(()=>{ref=0;draw()})}
function active(id,i){[...$(id).children].forEach((b,j)=>b.classList.toggle('on',i===j))}
