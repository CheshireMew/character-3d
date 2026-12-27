// The ink contours are visibility boundaries of actual 3D locks.
function sweepLocks(p,sections){
  const vertices=[],indices=[],sides=16;
  for(let i=0;i<regions.length;i++){
    if(!model.drawLocks[i])continue;
    const key=model.rear[i]?Number(model.rear[i].slice(1)):0;
    const swatch=['','lilac','peach','blue'].indexOf(model.palette[i]||'');
    const tag=i+1+256*(regions[i]+4*swatch+16*key);
    const root=vertices.length/10;
    for(let j=0;j<N;j++){
      const base=i*N+j,c=base*3,d=base*10;
      const x=sections[d],y=sections[d+1],z=sections[d+2];
      const nx=sections[d+3],ny=sections[d+4],nz=sections[d+5];
      const h=Math.max(.006,sections[d+8]),bias=sections[d+9];
      for(let k=0;k<sides;k++){
        const a=2*Math.PI*k/sides,u=Math.cos(a),v=Math.sin(a);
        const r=Math.max(.01,sections[d+(u>0?6:7)]),b=u*r,f=bias+v*h;
        const t=h/r*u,m=1/Math.max(1e-5,Math.hypot(t,v));
        vertices.push(p[c]+b*x+f*nx,p[c+1]+b*y+f*ny,p[c+2]+b*z+f*nz,
          (v*nx+t*x)*m,(v*ny+t*y)*m,(v*nz+t*z)*m,u,j/(N-1),tag,r);
        if(j<N-1){
          const l=root+j*sides+k,q=root+j*sides+(k+1)%sides;
          indices.push(l,q,l+sides,l+sides,q,q+sides);
        }
      }
    }
  }
  return mesh(new Float32Array(vertices),new Uint32Array(indices),[3,3,4]);
}
const solids=model.stages.map((v,i)=>sweepLocks(decode(v),decode(model.sections[i])));
// The short hair under the part follows the fitted head. Finish the front
// above the brows, then extend down around the temples to the nape.
function lining(){
  const v=[],tri=[],M=144,K=58;
  const ease=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x)};
  for(let i=0;i<=M;i++){
    const a=2*Math.PI*i/M,c=Math.cos(a),d=Math.sin(a);
    const end=1.30+.055*c+.14*Math.cos(5*a)+1.02*ease((.65-c)/.79)+.61*ease((-c-.37)/.62)+.24*ease((-c-.94)/.06);
    for(let j=0;j<=K;j++){
      const q=end*j/K,h=Math.cos(q),z=(R[2]+1.35)*h;
      const w=Math.sin(Math.min(Math.PI*.5,q))*(1-.15*ease((-z-42)/80)-.35*ease((-z-104)/26));
      const x=(R[0]+2.2)*w*d,y=-(R[1]+2.6)*w*c;
      v.push(x,y,z,d*w,-c*w,Math.max(h,-.3),0,j/K,240+256*3,10);
      if(i<M&&j<K){
        const u=i*(K+1)+j;
        tri.push(u,u+1,u+K+1,u+K+1,u+1,u+K+2);
      }
    }
  }
  return mesh(new Float32Array(v),new Uint32Array(tri),[3,3,4]);
}
const undercoat=lining();
const lockVS=common+`
layout(location=0) in vec3 pos;
layout(location=1) in vec3 normal;
layout(location=2) in vec4 options;
uniform vec4 shown;
flat out int id,region,palette,label;
out vec3 surface;out vec4 local;
void main(){
  int code=int(options.z+.5);
  id=code%256;region=(code/256)%4;palette=(code/1024)%4;label=code/4096;
  if(shown[region]<.5){gl_Position=vec4(2.,2.,2.,1.);return;}
  surface=cam*normal;
  local=vec4(options.xy,pos.z,options.w);
  gl_Position=vec4(view(pos)*scale,1.);
}`;
const maskShader=program(lockVS,`
flat in int id;
out vec4 color;
void main(){color=vec4(float(id)/255.,0.,0.,1.);}
`);
const lockShader=program(lockVS,`
flat in int id,region,palette,label;
in vec3 surface;in vec4 local;
uniform int ink,style;
uniform float px;
uniform highp sampler2D labels;
out vec4 color;
float other(ivec2 d){
  ivec2 c=ivec2(gl_FragCoord.xy)+d;
  return int(texelFetch(labels,c,0).r*255.+.5)==id?0.:1.;
}
float stripe(float x,float w,float b){return 1.-smoothstep(w-b,w+b,abs(x));}
void main(){
  float u=local.x,s=local.y,z=local.z,r=local.w;
  vec3 n=normalize(surface);if(n.z<0.)n=-n;
  float variant=cos(float(id)*4.01);
  float l=dot(n,normalize(vec3(-.37,.72,.65)));
  float facing=clamp(n.z,0.,1.);
  float light=smoothstep(-.30,.77,l)*.79+.21*smoothstep(.32,.37,l);
  float end=smoothstep(.70,1.,s);
  float sides=smoothstep(.68,1.,abs(u));
  float core=1.-sides;
  float atHem=(1.-smoothstep(-129.,-49.,z))*smoothstep(.5,.9,s);
  float shadow=.4*smoothstep(.54,.85,s)+.30*sides+.30*(1.-light);
  vec3 base=mix(vec3(.082,.063,.126),vec3(.212,.178,.269),light);
  base+=vec3(.027,.021,.036)*variant;
  base+=vec3(.028,.024,.038)*core;
  base-=.041*shadow+.031*(1.-smoothstep(.05,.29,s));
  base=mix(base,vec3(.131,.187,.432)+vec3(.147,.185,.237)*(light+.18*variant),atHem*.98);
  if(ink==1)
    base=(region==0?vec3(.93,.54,.40):region==1?vec3(.57,.40,.75):region==2?vec3(.26,.67,.66):vec3(.39,.51,.78))*(.64+.36*light);
  if(ink==2)
    base=label==0?vec3(.55,.54,.62):vec3(.54,.51,.69)+vec3(.25,.24,.25)*cos(3.83*float(label)+vec3(0.,2.1,4.2));
  if(ink==3)
    base=(palette==1?vec3(.81,.71,.98):palette==2?vec3(1.,.79,.69):vec3(.59,.73,.98))*(.73+.27*light);
  float y=z-63.-5.*variant-2.5*u+6.*u*u;
  float d=abs(u+.12*variant);
  float spec=stripe(y,7.8-4.*d+1.5*cos((7.+variant)*u+4.*variant),1.6)*.49+
             stripe(y,13.,10.)*.26+stripe(y,27.,26.)*.20;
  float gloss=(.29+.69*core)*smoothstep(.13,.93,l)*(.76+.25*variant);
  float rim=pow(1.-facing,3.);
  vec3 body=base+spec*gloss*vec3(.252,.175,.28)+rim*vec3(.087,.084,.14);
  if(id==240)body=mix(vec3(.081,.068,.119),vec3(.19,.147,.255),smoothstep(54.,132.,z))+vec3(.051,.095,.227)*atHem;
  float glint=stripe(u+.48-.18*sin(s*4.),.025,.025);
  body+=vec3(.12,.083,.129)*glint*(spec+.10)*smoothstep(4.,14.,r);
  body+=vec3(.035,.055,.106)*stripe(z+106.-variant*7.+4.*u,11.,10.)*core*max(0.,n.z);
  vec3 stroke=vec3(.067,.048,.114)+vec3(.01,.042,.08)*atHem;
  if(style==1){
    body=vec3(1.,.995,1.)-vec3(.041,.049,.028)*(shadow+.12*(1.-core));
    stroke=vec3(.094,.067,.15);
  }
  float a=other(ivec2(1,0))+other(ivec2(-1,0))+other(ivec2(0,1))+other(ivec2(0,-1));
  float b=other(ivec2(1,1))+other(ivec2(-1,1))+other(ivec2(1,-1))+other(ivec2(-1,-1));
  float edge=min(1.,a*.49+b*.21);
  float wide=other(ivec2(2,0))+other(ivec2(-2,0))+other(ivec2(0,2))+other(ivec2(0,-2));
  edge=max(edge,min(1.,wide*.58)*smoothstep(1.,2.4,.54/px));
  float cut=1.-smoothstep(0.,.42*px+.22,(1.-abs(u))*r);
  edge=max(edge,cut*.65);
  color=vec4(mix(body,stroke,edge),1.);
}`);
const ids=gl.createTexture(), depthBuffer=gl.createRenderbuffer(), idPass=gl.createFramebuffer();
let mapW=0,mapH=0;
function drawLocks(s,k,pixel,activate){
  gl.activeTexture(gl.TEXTURE1);gl.bindTexture(gl.TEXTURE_2D,ids);
  gl.bindFramebuffer(gl.FRAMEBUFFER,idPass);
  if(mapW!==canvas.width||mapH!==canvas.height){
    mapW=canvas.width;mapH=canvas.height;
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,mapW,mapH,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.NEAREST);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.NEAREST);
    gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,ids,0);
    gl.bindRenderbuffer(gl.RENDERBUFFER,depthBuffer);
    gl.renderbufferStorage(gl.RENDERBUFFER,gl.DEPTH_COMPONENT24,mapW,mapH);
    gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,depthBuffer);
  }
  gl.disable(gl.DITHER);
  gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
  activate(maskShader);gl.uniform4fv(maskShader.shown,s.visible);
  if(s.visible.every(x=>x))part(undercoat);
  part(solids[k]);
  gl.bindFramebuffer(gl.FRAMEBUFFER,null);
  gl.enable(gl.DITHER);
  activate(lockShader);gl.uniform4fv(lockShader.shown,s.visible);
  gl.uniform1i(lockShader.labels,1);
  gl.uniform1i(lockShader.ink,s.ink);gl.uniform1i(lockShader.style,s.density);
  gl.uniform1f(lockShader.px,pixel);
  if(s.visible.every(x=>x))part(undercoat);
  part(solids[k]);
  gl.activeTexture(gl.TEXTURE0);
}
