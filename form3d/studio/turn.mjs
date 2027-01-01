// One pose clock and one orthographic camera plan. Never refit a column to its head.
import {Presenter} from './presenter.mjs';
import {styles,fitLayers} from './roles/nyxie/styles.mjs';
import {sourceLabels,sourceViews} from './source-views.mjs';
import {Box3,Vector3} from 'three';
import {capture} from './capture.mjs';
import {post as request} from './clock.mjs';

const checks={'hair-gray':'头发灰模','hair-glint':'固定高光位置','hair-shape':'关发束修形',
  'face-shape':'关五官修形','face-color':'配色视角固定正面'};
const ease=(t,a,b)=>.5-.5*Math.cos(Math.PI*Math.max(0,Math.min(1,(t-a)/(b-a))));
const blink=(t,start)=>ease(t,start,start+.078)-ease(t,start+.108,start+.239);

function shot(n,count,aspect){
  const t=18*n/count;
  const yaw=58*(ease(t,2.26,4.03)-2*ease(t,4.34,7.48)+ease(t,7.75,9.52));
  const u=Math.min(1,Math.max(0,(t-9.88)/7.55));
  const orbit=360*(u<.16?u*u/.32:u>.84?.84-(1-u)**2/.32:u-.08)/.84;
  const zoom=ease(t,1.08,2.68),close=ease(t,8.52,10.18);
  const h=1/(1/1.89+zoom*(1/.867-1/1.89)+close*(1/.645-1/.867));
  // Reserve the same header above both views, including the full-height tuft.
  const base=Math.max(h,(.92-.25*zoom-.14*close)/aspect),span=base/.92;
  return {yaw,orbit,span,cy:1.835-.012*zoom-.001*close-h/2+(span-base)/2,
    lids:blink(t,1.54)+blink(t,5.83)+blink(t,9.44),
    nod:1.65*Math.sin(t*1.57)*Math.sin(Math.PI*t/18)**2*(1-ease(t,8.52,9.88))}
}

// Locked feet-to-tuft frame. Only the actor turns.
function fullBody(n,count,aspect){
  const t=6*n/(count-1),span=Math.max(1.93,.97/aspect)/.92;
  return {fixed:true,orbit:0,cy:.89+span*.04,span,
    yaw:30*(ease(t,.32,1.44)-2*ease(t,1.84,3.68)+ease(t,4.12,5.56)),
    nod:1.8*Math.sin(t*Math.PI)*Math.sin(t*Math.PI/6)**2,
    lids:blink(t,.53)+blink(t,2.63)+blink(t,4.75)}
}

// Front, quick turn and settle, down/up, then repeat the turn with an open smile.
function faceStudy(n,count,aspect){
  const t=6*n/count;
  const pulse=(a,b,c,d)=>ease(t,a,b)-ease(t,c,d);
  const yaw=-31*pulse(.32,.87,1.14,1.75)+32*pulse(1.17,1.79,2.14,2.71)
    -25*pulse(4.23,4.68,5.02,5.69);
  const nod=12*pulse(2.64,3.01,3.2,3.66)-10*pulse(3.24,3.7,3.95,4.45);
  const tilt=-3*pulse(.35,.95,1.24,1.78)+3.8*pulse(1.3,1.88,2.08,2.82)+3*pulse(4.16,4.71,5.14,5.79);
  const open=pulse(3.9,4.26,5.12,5.57),smile=pulse(3.62,4.21,5.39,5.95);
  return {yaw,nod,tilt,orbit:0,span:Math.max(.438,.443/aspect),cy:1.557,
    lids:blink(t,1.21)+blink(t,3.08)+blink(t,5.29),
    expression:{Look_X:-yaw*.006,Look_Up:nod*.007,Smile:smile*.53,
      Jaw_Open:open*.69,Tongue_Up:open*.33,Round:open*.13,
      Brow_L:smile*.17,Brow_R:smile*.17,Joy_L:smile*.12,Joy_R:smile*.12}}
}

function headStudy(n,stops,aspect){
  const j=stops.findIndex(s=>s.frame>=n+1),b=stops[j],a=stops[Math.max(0,j-1)];
  const u=j===0?0:((n+1)-a.frame)/(b.frame-a.frame);
  const t=b.yaw===a.yaw?ease(u,0,1):u;
  return {orbit:a.yaw+(b.yaw-a.yaw)*t,elevation:a.elevation+(b.elevation-a.elevation)*t,
    yaw:0,nod:0,lids:0,cy:1.54,span:Math.max(.49,.436/aspect)};
}

function pose(p,shot,n,fps,reset,hold){
  const {yaw,orbit,span,cy,lids,nod}=shot;
  const c=p.camera,a=orbit*Math.PI/180,x=shot.fixed?0:(shot.expression ? -.004 : -.024)*Math.sin(yaw*Math.PI/180);
  const pitch=(shot.elevation??0)*Math.PI/180,r=5*Math.cos(pitch);
  c.position.set(x+r*Math.sin(a),cy+5*Math.sin(pitch),r*Math.cos(a));c.lookAt(x,cy,0);
  c.top=span/2;c.bottom=-c.top;c.left=-c.top*p.width/p.height;c.right=-c.left;
  c.updateProjectionMatrix();c.updateMatrixWorld(true);
  if(hold)return p.appearance.updateView(c);
  const face=Object.fromEntries(p.actor.data.faceControls.map(id=>[id,0]));
  if(shot.expression)Object.assign(face,shot.expression);
  face.Blink_L=face.Blink_R=lids;
  return p.drawPose({code:'idle',body:0,frame:n+1,seconds:n/fps,face,
    view:'close',shot:{view:'close',at:1},variation:0,contact:0,viewYaw:orbit,
    pose:{turn:yaw*.68/.92,twist:yaw*.32/.84,nod,tilt:shot.tilt??0,lean:0,roll:0,relax:0,reach:0,wrist:0}},
    {simulationOnly:true,reset});
}

// Keep the fitted material's skinning, morphs and original alpha. Replace only its light.
function grayHair(p){
  const m=p.actor.parts.Hair.material,prev=m.onBeforeCompile,key=m.customProgramCacheKey();
  const gray={value:false};
  m.customProgramCacheKey=()=>key+'-gray-inspection';
  m.onBeforeCompile=(s,r)=>{
    prev.call(m,s,r);
    s.uniforms.nxGray=gray;
    const tag='#include <opaque_fragment>';
    if(!s.fragmentShader.includes(tag))throw Error('头发着色器缺少颜色输出');
    s.fragmentShader='uniform bool nxGray;\n'+s.fragmentShader.replace(tag,
      'if(nxGray)outgoingLight=vec3(.25+.46*max(0.,dot(normal,normalize(vec3(-.38,.67,.8)))));\n'+tag)
  };
  m.needsUpdate=true;
  return gray
}

function diagnostic(p,mode,column){
  const gray=mode==='hair-gray';
  const skip={'face-shape':'skipFaceShape','hair-shape':'skipHairShape'}[mode];
  const input=gray?grayHair(p):p.appearance.viewInputs[skip??mode];
  if(!input)throw Error('本版没有这项处理 '+mode);
  const held=gray||skip?true:input.value.clone().set(0,0,1);
  return style=>{
    const old=input.value;
    try{input.value=held;p.drawCharacter(style,column)}
    finally{input.value=old}
  }
}

// Check the decoded GLB before wardrobe fitting and cloth initialization change the coat.
function loaded(scene,column){
  const rig=scene.userData.nyxie.look.id;
  if(rig!==column.rig)throw Error('加载的角色与登记记录不符 '+rig);
  const meshSpanMM={},parts={};
  scene.traverse(m=>{if(m.isSkinnedMesh)parts[m.userData.nyxiePart]=m});
  for(const [part,expected] of Object.entries(column.meshSpanMM)){
    const pos=parts[part].geometry.attributes.position;
    const size=new Box3().setFromBufferAttribute(pos).getSize(new Vector3());
    const sizes=size.multiplyScalar(1000).toArray().map(n=>+n.toFixed(3));
    if(!sizes.every((s,j)=>Math.abs(s-expected[j])<.003))
      throw Error(column.version+' '+part+' 的加载尺寸与预检不符 '+sizes+' / '+expected);
    meshSpanMM[part]=sizes
  }
  return {version:column.version,rig,meshSpanMM,hd:scene.userData.nyxie.atelier?.hd??null}
}

function label(column,spec,i){
  const prefix=spec.kind==='model'?(i?'候选  ':'基准  '):'';
  const text=[prefix+column.version,sourceLabels[column.style]??(column.style==='standard'?'演播室原版':styles[column.style])];
  if(column.diagnose)text.push(checks[column.diagnose]);
  if(column.whiteBorder&&column.style!=='anime-white')text.push('白边');
  if(column.withoutFit?.length)text.push('关闭'+column.withoutFit.map(k=>fitLayers[k]).join('、'));
  if(spec.proportions)text.push('发宽 '+(column.meshSpanMM.Hair[0]/10).toFixed(1)+' cm');
  return text.join('  ·  ')
}

function badge(ctx,x,w,h,title,i){
  ctx.save();
  const scale=Math.min(w/960,h/1080);
  ctx.translate(x,0);ctx.scale(scale,scale);
  ctx.font='bold 30px "Microsoft YaHei",sans-serif';
  const max=w/scale-100,sw=Math.min(max,ctx.measureText(title).width);
  ctx.fillStyle=i?'#634691':'#37334b';ctx.beginPath();ctx.roundRect(26,20,sw+44,56,28);ctx.fill();
  ctx.fillStyle='white';ctx.textBaseline='middle';ctx.fillText(title,48,49,sw);
  ctx.restore()
}

async function movie(cmd,out,draw,progress){
  const {count,fps,background,size}=cmd.turn;
  const job=await request('/api/export',{id:cmd.id,size,format:'capture60',reelFrames:count,
    name:cmd.name,options:{view:'close',style:cmd.options.style},background});
  const root='/api/export/'+job.key+'/';
  try{
    await capture({canvas:out,count,fps,background,draw,destination:root,
      onprogress:n=>{if(n%60===0)progress('progress',{n,count})}});
    return await request(root+'finish')
  }catch(error){
    await request(root+'cancel').catch(()=>{});throw error
  }
}

export async function renderTurn(cmd,post){
  const spec=cmd.turn,{columns,count,fps,kind}=spec;
  const [width,h]=spec.size,w=width/columns.length;
  const scale=w*h>1300000?1:1.5;
  const actors=[],sources=[],originals=[];
  const out=document.createElement('canvas');
  out.width=width;out.height=h;
  const ctx=out.getContext('2d',{alpha:false});ctx.imageSmoothingQuality='high';
  try{
    for(let i=0;i<(kind==='model'?2:1);i++){
      const shared=kind==='model'?[columns[i]]:columns;
      const passes=shared.filter(c=>c.pipeline==='gltf').map(c=>c.style);
      const defaultStyle=shared.find(c=>c.pipeline==='studio')?.style??'standard';
      const p=await Presenter.open(document.createElement('canvas'),w*scale,h*scale,undefined,
        {modelRoot:i?'/comparison':'',defaultStyle,inspectSource:scene=>{
          sources[i]=loaded(scene,columns[i]);
          if(passes.length)originals[i]=sourceViews(scene,passes);
        }});
      actors.push(p);
      p.renderer.debug.onShaderError=(gl,pr,v,f)=>{throw Error([gl.getProgramInfoLog(pr),gl.getShaderInfoLog(v),gl.getShaderInfoLog(f)].join(' '))};
      await p.load(cmd.id);p.solo('idle');
      await post('progress',{actor:i+1})
    }
    const rows=columns.map((column,i)=>{
      const p=actors[i]??actors[0];
      const info={...(sources[i]??sources[0]),style:column.style,pipeline:column.pipeline,diagnose:column.diagnose,
        whiteBorder:column.whiteBorder,withoutFit:column.withoutFit};
      const paint=column.pipeline==='gltf'?style=>originals[kind==='model'?i:0].draw(p,style):
        column.diagnose?diagnostic(p,column.diagnose,column):style=>p.drawCharacter(style,column);
      return {info,p,paint,title:label(info,spec,i)}
    });
    const independent=cmd.frames&&!spec.continuous;
    const result={loaded:rows.map(row=>({...row.info,label:row.title})),sampling:spec.headStudy?'held':independent?'poses':'continuous'};
    if((spec.headStudy||spec.fullBody)&&cmd.frames)result.views=[];
    await post('progress',result);
    const still=spec.orbitStartFrame==null?count:spec.orbitStartFrame-1;
    let posed=false;
    async function draw(n,output=true){
      const view=spec.headStudy?headStudy(n,spec.cameraStops,w/h):(spec.faceStudy?faceStudy:spec.fullBody?fullBody:shot)(n,count,w/h);
      for(const p of actors){
        if(spec.headStudy){
          // Always initialize from the same neutral, front-facing pose, even if only a profile is requested.
          if(!posed)await pose(p,headStudy(0,spec.cameraStops,w/h),0,fps,true,false);
          await pose(p,view,0,fps,false,true);
        }else await pose(p,view,Math.min(still,n),fps,!!independent||n===0,!independent&&n>still);
      }
      posed=true;
      if(!output)return;
      if(result.views)result.views.push(spec.fullBody?{frame:n+1,headYaw:view.yaw,cameraYaw:0}:{frame:n+1,yaw:view.orbit,elevation:view.elevation});
      ctx.fillStyle=spec.background;ctx.fillRect(0,0,width,h);
      for(const [i,row] of rows.entries()){
        row.paint(row.info.style);
        ctx.drawImage(row.p.renderer.domElement,w*i,0,w,h);
        if(row.p.gl.getError()!==row.p.gl.NO_ERROR)throw Error('转头绘制失败 '+row.title);
        badge(ctx,w*i,w,h,row.title,i)
      }
      ctx.fillStyle='#ffffff';
      for(let i=1;i<columns.length;i++)ctx.fillRect(w*i-1,0,2,h);
    }
    if(cmd.frames){
      let next=0;
      for(const n of cmd.frames){
        if(spec.continuous)for(;next<n-1;next++){
          await draw(next,false);
          if((next+1)%120===0)await post('progress',{n:next+1,count});
        }
        await draw(n-1);
        next=n;
        const image=await new Promise(resolve=>out.toBlob(resolve,'image/png'));
        if(!image)throw Error('转头预览帧生成失败');
        const response=await post('image/'+n,image);
        if(!response.ok)throw Error('无法保存转头预览帧')
      }
    }else{
      await draw(0);
      for(const p of actors){p.gl.finish();if(!spec.headStudy)p.solo('idle')}
      result.encode=await movie(cmd,out,draw,post)
    }
    return result
  }finally{
    for(const original of originals)original?.dispose();
    for(const p of actors)p.dispose()
  }
}
