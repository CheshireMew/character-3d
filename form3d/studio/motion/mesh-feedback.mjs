// Read the exact vertex path used by the presenter (including procedural
// sleeves and skirts). Capture the pose once. Preview can gather positions
// into a private integer buffer without touching the displayed image.
import {BufferAttribute,DynamicDrawUsage,Matrix4,Vector3} from 'three';

// Read active positions without converting their IEEE-754 bits. Pixel zero
// receives a sentinel from any non-finite vertex, including inactive ones.
function poseReader(gl,buffer,n){
  const program=gl.createProgram(),vao=gl.createVertexArray(),map=gl.createBuffer();
  const fb=gl.createFramebuffer(),target=gl.createRenderbuffer(),zero=new Uint32Array(4);
  const free=()=>{
    gl.deleteVertexArray(vao);gl.deleteBuffer(map);gl.deleteFramebuffer(fb);
    gl.deleteRenderbuffer(target);gl.deleteProgram(program)
  };
  function add(type,text){
    const shader=gl.createShader(type);
    gl.shaderSource(shader,'#version 300 es\n'+text);gl.compileShader(shader);
    gl.attachShader(program,shader);gl.deleteShader(shader)
  }
  add(gl.VERTEX_SHADER,`
    precision highp int;
    layout(location=0) in uvec3 xyz;
    layout(location=1) in uint slot;
    flat out uvec4 data;
    void main(){
      bool invalid=any(equal(xyz & uvec3(0x7f800000u),uvec3(0x7f800000u)));
      uint dst=invalid?0u:slot;
      vec2 pixel=vec2(dst&255u,dst>>8u);
      gl_Position=vec4((pixel+0.5)/128.-1.,0.,1.);
      if(!invalid && dst==0u)gl_Position.x=2.;
      gl_PointSize=1.;
      data=uvec4(xyz,uint(gl_VertexID)+1u);
    }`);
  add(gl.FRAGMENT_SHADER,`
    precision highp int;
    flat in uvec4 data;
    layout(location=0) out uvec4 pixel;
    void main(){pixel=data;}`);
  gl.linkProgram(program);
  // The rank table survives until the next full pose, including a retry.
  // Only the last third of best (4*n bytes) is available for packet data.
  let ready=false,slots,output,prepared=false,rows;
  function read(s,first){
    const {f}=s;
    if(!prepared){
      const ptr=f.planBegin(n);
      for(const seam of s.stitches)f.planSeams(seam.ptr,seam.links.length);
      const count=f.planSize(first,n);
      rows=1+(count>>8);
      if(count>=65535||rows*16*256>=(n-first)*12)return false;
      slots??=new Uint16Array(s.positions.buffer,ptr,n);
      output??=new Uint32Array(s.positions.buffer,ptr+n*4,65536*4)
    }
    const oldVA=gl.getParameter(gl.VERTEX_ARRAY_BINDING),oldBuffer=gl.getParameter(gl.ARRAY_BUFFER_BINDING);
    const draw=gl.getParameter(gl.DRAW_FRAMEBUFFER_BINDING),readTarget=gl.getParameter(gl.READ_FRAMEBUFFER_BINDING);
    const old=gl.getParameter(gl.CURRENT_PROGRAM),vp=gl.getParameter(gl.VIEWPORT),mask=gl.getParameter(gl.COLOR_WRITEMASK);
    const caps=[gl.BLEND,gl.SCISSOR_TEST,gl.DEPTH_TEST,gl.STENCIL_TEST,gl.SAMPLE_COVERAGE,gl.SAMPLE_ALPHA_TO_COVERAGE].filter(v=>gl.isEnabled(v));
    try{
      gl.bindVertexArray(vao);
      gl.bindFramebuffer(gl.FRAMEBUFFER,fb);
      if(!ready){
        if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
        const rb=gl.getParameter(gl.RENDERBUFFER_BINDING);
        gl.bindRenderbuffer(gl.RENDERBUFFER,target);
        gl.renderbufferStorage(gl.RENDERBUFFER,gl.RGBA32UI,256,256);
        gl.framebufferRenderbuffer(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.RENDERBUFFER,target);
        gl.bindRenderbuffer(gl.RENDERBUFFER,rb);
        if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE)throw Error('integer framebuffer');
        gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
        gl.vertexAttribIPointer(0,3,gl.UNSIGNED_INT,12,0);gl.enableVertexAttribArray(0);
        gl.bindBuffer(gl.ARRAY_BUFFER,map);gl.bufferData(gl.ARRAY_BUFFER,slots.byteLength,gl.STREAM_DRAW);
        gl.vertexAttribIPointer(1,1,gl.UNSIGNED_SHORT,2,0);gl.enableVertexAttribArray(1);
        ready=true
      }
      for(const cap of caps)gl.disable(cap);
      if(!prepared){
        gl.bindBuffer(gl.ARRAY_BUFFER,map);
        gl.bufferSubData(gl.ARRAY_BUFFER,first*2,slots,first);
        prepared=true
      }
      gl.viewport(0,0,256,256);gl.colorMask(true,true,true,true);
      gl.clearBufferuiv(gl.COLOR,0,zero);
      gl.useProgram(program);gl.drawArrays(gl.POINTS,first,n-first);
      gl.readPixels(0,0,256,rows,gl.RGBA_INTEGER,gl.UNSIGNED_INT,output);
      const error=gl.getError();
      if(error!==gl.NO_ERROR)throw Error('packed WebGL '+error);
      return !!f.unpackPose(first,n)
    }finally{
      gl.useProgram(old);gl.bindVertexArray(oldVA);gl.bindBuffer(gl.ARRAY_BUFFER,oldBuffer);
      gl.bindFramebuffer(gl.DRAW_FRAMEBUFFER,draw);gl.bindFramebuffer(gl.READ_FRAMEBUFFER,readTarget);
      gl.viewport(...vp);gl.colorMask(...mask);
      for(const cap of caps)gl.enable(cap)
    }
  }
  return {read,free,reset(){prepared=false}}
}

export function meshFeedback(stage,nodes,positions){
  const {gl,renderer,scene,camera,actor}=stage;
  const link=gl.linkProgram,programs=new WeakMap(),byId=new Map(),seen=new Set();
  const buffer=gl.createBuffer(),relative=new Matrix4(),v=new Vector3();
  gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER,buffer);
  gl.bufferData(gl.TRANSFORM_FEEDBACK_BUFFER,positions.byteLength,gl.DYNAMIC_READ);
  gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER,null);
  const undo=[],verify={value:0};
  for(const [i,n] of nodes.entries()){
    const {geometry:g,material:m}=n.mesh;
    const varying='f3dSurface'+i;
    const attr=n.attrDelta=new BufferAttribute(new Float32Array(n.count*3),3).setUsage(DynamicDrawUsage);
    n.localDelta=attr.array;
    attr.onUpload(()=>{n.uploaded=attr.version});
    n.toModel=new Matrix4();n.toLocal=new Matrix4();
    g.setAttribute('f3dOffset',attr);
    const compile=m.onBeforeCompile,key=m.customProgramCacheKey,base=key.call(m);
    byId.set(varying,n);
    m.customProgramCacheKey=()=>base+'-'+varying;
    m.onBeforeCompile=function(s,r){
      compile.call(this,s,r);
      const marker='#include <project_vertex>';
      if(!s.vertexShader.includes(marker))throw Error('缺少最终顶点位置 '+n.name);
      s.uniforms.f3dVerify=verify;
      s.vertexShader='attribute vec3 f3dOffset;\nuniform float f3dVerify;\nvarying vec3 '+varying+';\n'+
        s.vertexShader.replace(marker,'vec3 f3dRaw=transformed;\ntransformed+=f3dOffset;\n'+
          varying+'=f3dVerify>0.5?transformed:f3dRaw;\n'+marker)
    };
    m.needsUpdate=true;
    undo.push(()=>{m.onBeforeCompile=compile;m.customProgramCacheKey=key;m.needsUpdate=true;g.deleteAttribute('f3dOffset')})
  }
  gl.linkProgram=function(program){
    for(const shader of gl.getAttachedShaders(program)){
      if(gl.getShaderParameter(shader,gl.SHADER_TYPE)!==gl.VERTEX_SHADER)continue;
      const name=gl.getShaderSource(shader).match(/varying vec3 (f3dSurface\d+);/)?.[1];
      if(name&&byId.has(name)){
        gl.transformFeedbackVaryings(program,[name],gl.INTERLEAVED_ATTRIBS);
        programs.set(program,byId.get(name))
      }
    }
    link.call(gl,program)
  };
  let reader,disabled=false;
  function full(first){
    reader?.reset();
    gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER,buffer);
    try{gl.getBufferSubData(gl.TRANSFORM_FEEDBACK_BUFFER,first*12,positions,first*3)}
    finally{gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER,null)}
    const error=gl.getError();
    if(error!==gl.NO_ERROR)throw Error('读取服装网格失败 WebGL '+error);
    transform(first,true)
  }
  function read(final=false,first=0,solver=null){
    verify.value=final?1:0;
    seen.clear();
    const previous=gl.drawElements,arrays=gl.drawArrays,auto=renderer.autoClear;
    const bg=scene.background;
    const capture=()=>{
      const n=programs.get(gl.getParameter(gl.CURRENT_PROGRAM));
      if(!n||n.at<first||seen.has(n))return;
      seen.add(n);
      gl.bindBufferRange(gl.TRANSFORM_FEEDBACK_BUFFER,0,buffer,n.at*12,n.count*12);
      gl.beginTransformFeedback(gl.POINTS);
      try{arrays.call(gl,gl.POINTS,0,n.count)}
      finally{gl.endTransformFeedback();gl.bindBufferBase(gl.TRANSFORM_FEEDBACK_BUFFER,0,null)}
    };
    try{
      renderer.autoClear=false;scene.background=null;
      gl.drawElements=gl.drawArrays=capture;
      gl.enable(gl.RASTERIZER_DISCARD);
      renderer.render(scene,camera);
      if(nodes.some(n=>n.at>=first&&!seen.has(n)))throw Error('没有读取到服装最终顶点 '+nodes.filter(n=>n.at>=first&&!seen.has(n)).map(n=>n.name));
      const error=gl.getError();
      if(error!==gl.NO_ERROR)throw Error('读取服装网格失败 WebGL '+error)
    }finally{
      verify.value=0;
      gl.bindBuffer(gl.TRANSFORM_FEEDBACK_BUFFER,null);gl.disable(gl.RASTERIZER_DISCARD);
      gl.drawElements=previous;gl.drawArrays=arrays;
      scene.background=bg;renderer.autoClear=auto
    }
    if(solver&&!disabled&&solver.N>=262144&&solver.f.planBegin){
      transform(first);
      if(nodes.every(n=>n.at<first||n.identity)){
        try{
          reader??=poseReader(gl,buffer,solver.N);
          if(reader.read(solver,first))return true
        }catch(e){
          reader?.free();reader=null;disabled=true;
          console.warn('Compact pose feedback unavailable',e)
        }
      }
    }
    full(first);
    return false
  }
  function transform(first=0,apply=false){
    relative.copy(actor.scene.matrixWorld).invert();
    for(const n of nodes){
      if(n.at<first)continue;
      n.toModel.multiplyMatrices(relative,n.mesh.matrixWorld);
      n.toLocal.copy(n.toModel).invert().setPosition(0,0,0);
      const e=n.toModel.elements;
      n.identity=e[0]===1&&e[5]===1&&e[10]===1&&!e[12]&&!e[13]&&!e[14]&&
        !e[1]&&!e[2]&&!e[4]&&!e[6]&&!e[8]&&!e[9];
      if(apply&&!n.identity)for(const i of n.ids)v.fromArray(n.position,3*i).applyMatrix4(n.toModel).toArray(n.position,3*i)
    }
  }
  // A block that just became zero must be uploaded once to clear its old
  // displacement. If a draw was skipped, the next upload must be complete.
  function changedRanges(n,a,blocks){
    const first=n.at>>9,end=n.at+n.count,last=Math.ceil(end/512);
    const previous=n.blocks,partial=previous&&n.uploaded===a.version;
    n.blocks??=new Uint8Array(last-first);
    let start=-1;
    for(let k=first;k<last;k++){
      const changed=partial&&(previous[k-first]||blocks[k]);
      n.blocks[k-first]=blocks[k];
      if(changed&&start<0)start=Math.max(k*512,n.at);
      if(start>=0&&(!changed||k+1===last)){
        const stop=changed?end:k*512;
        a.addUpdateRange(3*(start-n.at),3*(stop-start));start=-1
      }
    }
    return !partial||a.updateRanges.length
  }
  function commit(clear=false,blocks=null){
    for(const n of nodes){
      if(!n.targets.length)continue;
      const a=n.attrDelta;
      // The WASM arena has a fixed size after allocation. Three uploads the
      // current array when needsUpdate changes. Keep clears and non-identity
      // transforms in separate storage so they never overwrite solver data.
      a.clearUpdateRanges();
      if(n.identity&&!clear&&blocks){
        if(!changedRanges(n,a,blocks))continue
      }else n.blocks=null;
      if(n.identity&&!clear)a.array=n.delta;
      else{
        a.array=n.localDelta;
        if(clear)a.array.fill(0);
        else for(const i of n.ids)v.fromArray(n.delta,3*i).applyMatrix4(n.toLocal).toArray(a.array,3*i);
      }
      a.needsUpdate=true
    }
  }
  return {read,full,transform,commit,clear:()=>commit(true),dispose(){
    for(const restore of undo)restore();
    reader?.free();gl.linkProgram=link;gl.deleteBuffer(buffer)
  }}
}
