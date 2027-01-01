import {MotionSchedule} from './motion/schedule.mjs';
import {MeshContacts} from './motion/mesh-contacts.mjs';
import {meshFeedback} from './motion/mesh-feedback.mjs';
import {readPixels} from './pixels.mjs';
import {studioLook} from './roles/nyxie/materials.mjs';
import {AnimeLook} from './roles/nyxie/anime.mjs';
import {fitMotion} from './roles/nyxie/fit02-motion.mjs';
import {listenFrame} from './roles/nyxie/fit02-acting.mjs';
import {effects,portraitOptions,listenWave} from './roles/nyxie/styles.mjs';
import {appearance} from './roles/nyxie/fusion02.mjs';
import {takes} from './roles/nyxie/reactions14.mjs';
import {gestureFace,gestureExpression} from './behavior.mjs';
import {stageContacts} from './roles/nyxie/reactionRig14.mjs';
import {screenPoint} from './charts13.mjs';
import {Board} from './board.mjs';
import {buildInteraction,targeting} from './interaction.mjs';
import {tracker} from './roles/nyxie/tracking.mjs';
import * as T from 'three';
import {loadActor} from './roles/nyxie/actor.mjs';
import {stage} from '/stage.mjs';
import {director,standby,waitPose} from './roles/nyxie/player11.mjs';
import {settings as getPlan} from './direction.mjs';
import {makeLayer} from './roles/nyxie/body.mjs';
import {setup,sample,optics,clamp} from './timeline.mjs';

async function json(url){
  const res=await fetch(url,{cache:'no-cache'});
  if(!res.ok)throw Error('无法读取 '+url);
  return res.json()
}
// The partial portrait pass samples only the depth attachment. Ask Three to
// reuse the screen program (including skinning, clipping and alpha discard).
// Its WebGL backend uses the XR flag to select display output for an FBO.
// Limit this hint to drawing, after allocation and before restoring the target.
function drawPortrait(stage,portrait){
  const {renderer,appearance}=stage;
  if(!portrait.partial||renderer.getRenderTarget()||renderer.xr.isPresenting)
    return appearance.drawPortrait(stage,portrait);
  const render=renderer.render;
  renderer.render=function(scene,camera){
    const target=renderer.getRenderTarget();
    if(!target?.depthTexture||target.isXRRenderTarget||target.samples)
      return render.call(this,scene,camera);
    const space=target.texture.colorSpace,xr=target.isXRRenderTarget;
    try{
      target.isXRRenderTarget=true;
      target.texture.colorSpace=renderer.outputColorSpace;
      return render.call(this,scene,camera);
    }finally{
      target.texture.colorSpace=space;
      target.isXRRenderTarget=xr;
    }
  };
  try{return appearance.drawPortrait(stage,portrait)}
  finally{renderer.render=render}
}

export class Presenter {
  static async open(canvas,width,height,progress,settings){
    const {actor,library,sheen}=await loadActor(progress,settings?.modelRoot,settings?.inspectSource,settings?.captureOnly);
    const presenter=new Presenter(canvas,width,height,actor,library,sheen,settings);
    // Warm up the selected shaders before showing the first frame.
    const portrait=portraitOptions(presenter.options.style);
    if(portrait)presenter.appearance.preparePortrait(portrait);
    presenter.fitMotion?.prepare(presenter.options.style);
    settings?.prepareMaterials?.(actor);
    // Include initially hidden materials (for instance the ground contacts).
    // Never advance the animation or the cloth simulation for shader warmup.
    const pending=presenter.renderer.compileAsync(presenter.scene,presenter.camera);
    presenter.gl.flush();
    const textures=new Set();
    for(const mesh of actor.meshes){
      for(const value of Object.values(mesh.material))if(value?.isTexture)textures.add(value);
    }
    for(const texture of textures)presenter.renderer.initTexture(texture);
    await pending;
    return presenter
  }
  constructor(canvas,width,height,actor,library,sheen,{contactProfile='default',defaultStyle='standard',defaultEffects={},captureOnly=false}={}) {
    this.actor=actor;
    actor.deferLiveFit=true;
    actor.liveFit?.restore();
    this.schedule=actor.schedule=new MotionSchedule();
    this.parallel=new URLSearchParams(globalThis.location?.search).get('motion')!=='sync';
    this.seekPose=director(actor);

    this.library=library;
    this.options={...getPlan(),view:'auto',style:defaultStyle,whiteBorder:false,withoutFit:[],...defaultEffects,mouth:1,expression:1,collide:true,anchor:0,yaw:0};
    Object.assign(this,stage(actor,width,height,canvas));
    const body=makeLayer(actor);
    this.board=new Board();
    this.tracker=tracker(actor,this.camera);
    actor.poseLayer=p=>{body(p);this.tracker.apply(p.performanceFrame)};
    this.renderer.setClearColor(0x000000,0);
    this.gl=this.renderer.getContext();
    const gpu=this.gl.getExtension('WEBGL_debug_renderer_info');
    this.gpu=gpu?this.gl.getParameter(gpu.UNMASKED_RENDERER_WEBGL):this.gl.getParameter(this.gl.RENDERER);
    this.settings=studioLook(this);this.ground=stageContacts(actor,this.scene,captureOnly);
    this.appearance=appearance(actor,sheen);
    this.fitMotion=this.appearance.canRefine?fitMotion(this):null;
    this.installContacts(contactProfile);
    if(actor.groundMotion&&new URLSearchParams(globalThis.location?.search).get('ground')==='in-place')actor.groundMotion.enabled=false;
    this.size(width,height);
  }
  installContacts(contactProfile){
    const {actor}=this;
    // Regression reels can reproduce a previous rig's authored solver stack.
    // Explicit mesh rules on an asset always take precedence.
    const sewn=actor.sewnOutfit;
    const layered=actor.cloth?.skirt?.layered;
    const contacts=actor.scene.userData.form3dContacts??(contactProfile==='authored'?false:{
      passes:8,gapMM:.12,limitMM:6,stitches:actor.data.wardrobe?.hem==='independent'?[]:[['Train','Lining']],
      layers:[['Body','Hands','Nails','Face',...(actor.data.look?.integratedFit?.wrists?[]:['NX_Wrists'])],'Hosiery',
        sewn?'Inner41':'NX_InnerSleeves','Shoes','Chiffon','Coat',
        sewn?['Lace','ElbowJoin','ElbowFacing']:'Lace',sewn?['Cuffs','WristReturn']:'Cuffs',
        'Lining','Ruffles','ShortSkirt','Train','Details']
        .map(name=>layered&&name==='Ruffles'?{name,side:'outside',limitMM:10,
          dampRefinement:actor.data.atelier?.release!=='Fit03'}:
          name==='Details'?{name,relief:'outside'}:
          Array.isArray(name)||['Shoes','Cuffs','Lining'].includes(name)?name:{name,side:'outside'})
    });
    this.meshContacts=MeshContacts.from({scene:actor.scene},contacts,
      {capture:(nodes,positions)=>meshFeedback(this,nodes,positions)});
    // A thin allowance at the inner lace prevents the stocking strap
    // from crossing back between two successive poses.
    if(layered&&this.meshContacts&&!actor.scene.userData.form3dContacts){
      this.meshContacts.settings.unfoldHem=true;
      // Identify the waistband in bind space, independent of the current
      // pose. Keep the flared lower part and the short skirt's trim fixed.
      const waist=this.meshContacts.pairs.findIndex(r=>r.item.name==='Train'&&r.base.name==='ShortSkirt');
      if(waist>=0){
        const {attr,count}=this.meshContacts.pairs[waist].base;
        const band=new Float32Array(count);
        let top=-Infinity;
        for(let i=0;i<count;i++)top=Math.max(top,attr.getY(i));
        for(let i=0;i<count;i++)band[i]=Math.min(1,Math.max(0,(attr.getY(i)-top+.05)/.018));
        this.meshContacts.settings.waist={pair:waist,band}
      }
      for(const pair of this.meshContacts.pairs){
        if(pair.item.name==='Ruffles'&&pair.base.name==='Hosiery')pair.gapMM=.42;
      }
    }
    const flags=new URLSearchParams(globalThis.location?.search);
    if(this.meshContacts&&['off','detect','correct'].includes(flags.get('contacts')))this.meshContacts.mode=flags.get('contacts');
  }
  // Face tracking normally frames only the head. Lazily prepare the layered
  // outfit on the first full shot, then reuse the worker and its GPU buffers.
  showLayeredPreview(full){
    if(!this.actor.cloth?.skirt?.layered||this.actor.scene.userData.form3dContacts!=null)return;
    if(full){
      if(!this.meshContacts)this.installContacts('default');
      this.meshContacts?.preparePreview();
      this.contactsPaused=false;
    }else if(this.meshContacts&&!this.contactsPaused){
      this.meshContacts.reset();
      this.meshContacts.restore();
      this.meshContacts.capture?.clear();
      this.contactsPaused=true;
    }
  }
  size(w,h){
    this.width=w;this.height=h;
    this.renderer.setSize(w,h,false);
  }
  async load(id,clock){
    // Prepare every fallible input before switching the displayed performance.
    const performance=await json('/api/performance/'+encodeURIComponent(id));
    const options={...this.options,...getPlan(performance.direction)};
    const timeline=setup(performance,this.library,options);
    const board=new Board();
    await board.prepare(options.interaction);
    const {interaction,...direction}=getPlan(options);
    const planKey=JSON.stringify(direction);
    if(clock)await clock.load(id,timeline.duration);
    const {pictures,photo,source}=board;
    Object.assign(this.board,{pictures,photo,source});
    Object.assign(this,{id,performance,options,timeline,planKey,layout:interaction,time:0,motion:null,last:null});
    return this
  }
  direct(options){
    const {interaction,...direction}=getPlan(options);
    const k=JSON.stringify(direction);
    if(this.planKey!==k||this.layout?.lecture!==interaction.lecture||
       (interaction.lecture&&this.layout?.enabled!==interaction.enabled)){
      this.timeline=setup(this.performance,this.library,options);
      this.planKey=k;
    }else if(this.layout!==options.interaction){
      this.timeline.stagePlan=buildInteraction(interaction,this.timeline.duration);
      this.timeline.direction.interaction=interaction
    }
    this.layout=options.interaction;
  }
  get duration(){return this.motion?this.motion.frames/this.motion.fps:this.timeline.duration}
  get soloActions(){return this.fitMotion?[listenWave,...this.actor.catalog]:this.actor.catalog}
  solo(code){
    this.motion=code==='standby'?standby(this.library,this.options.variation):code?this.soloActions.find(x=>x.code===code):null;
    if(code&&!this.motion)throw Error('动作不可用 '+code);
    this.actor.cloth.reset();
    this.meshContacts?.reset();
    this.time=0;this.last=null;
  }
  motionStats(){
    const c=this.actor.contacts,t=c.queries.get(c.pairs);
    return {workers:this.schedule.stats(),pairs:t?.total,culled:t?.skipped}
  }
  drawAsync(seconds,more={}){return this.draw(seconds,more,true)}
  draw(seconds,more={},parallel=false) {
    const jobs=this.schedule.begin(parallel&&this.parallel,this.timing);
    const o={...this.options,...more};
    if(!this.motion)this.direct(o);
    const p=this.actor,t=this.timeline;
    this.time=clamp(seconds,0,this.duration);
    let f;
    if(this.motion===listenWave)f=listenFrame(this,this.time);
    else if(this.motion?.moves)f=waitPose(this.motion,this.time,this.library);
    else if(this.motion){
      const {code,frames,fps}=this.motion;
      const body=Math.min(frames-1,this.time*fps);
      const face=takes[code]||o.acting?gestureFace(this.library,code,body):null;
      f={face,frame:this.time*fps+1,body,code,shot:{at:1,end:frames,view:'full'}}
    }else f=sample(t,this.time,o);
    if(this.motion&&!f.listenWave&&o.acting&&f.face)gestureExpression(f.face,f.code,o.acting);
    p.collision=o.collide!==false;
    f.viewYaw=(o.view==='auto'?f.shot.yaw??0:0)+o.yaw;
    f.standby=this.motion?.code==='standby';
    f.seconds=this.time;f.variation=o.variation??0;
    f.contact=f.standby?1:Math.min(1,o.acting??1);
    if(f.listenWave)f.variation=f.contact=0;

    const shot={...f.shot};
    if(o.view!=='auto')Object.assign(shot,{view:o.view,push:0,anchor:.5,yaw:0});
    const plan=t.stagePlan;
    if(!this.motion&&plan.enabled&&plan.layout!=='auto'){
      if(o.view==='auto')Object.assign(shot,{view:'host',push:0,yaw:0});
      shot.anchor=plan.layout==='left'?.25:.75;
    }
    shot.anchor=(shot.anchor??.5)+o.anchor;
    shot.yaw=(shot.yaw??0)+o.yaw;
    f.viewYaw=shot.yaw;f.view=shot.view;
    const aspect=this.width/this.height;
    const portrait=aspect<1.28&&shot.page!=null;
    if(portrait)shot.anchor=.5+o.anchor;
    if(!portrait&&shot.page!=null&&o.view==='auto')shot.chartFrame=true;
    const opticsFrame=optics(shot,f.frame,aspect);
    if(shot.view==='full'&&(this.motion?this.motion.code==='spring':t.jumpRoom)){
      opticsFrame.h+=.047;opticsFrame.target[1]+=.022;opticsFrame.eye[1]+=.022
    }
    if(portrait){
      const h=opticsFrame.h=Math.max(1.20,opticsFrame.h);
      opticsFrame.target[1]=opticsFrame.eye[1]=1.81-.045*h;
    }
    const {h,eye,target}=opticsFrame;
    const c=this.camera;
    c.left=-h*aspect*.5;c.right=-c.left;c.top=h*.5;c.bottom=-c.top;
    c.position.fromArray(eye);c.lookAt(...target);c.updateProjectionMatrix();
    c.updateMatrixWorld(true);
    if(!this.motion&&!p.pose){
      const auto=plan.lecture&&plan.enabled;
      const events=auto?plan.events.filter(e=>!e.auto||e.page===shot.page):null;
      let active=auto?{enabled:true,events}:plan;
      if(auto&&shot.page!=null&&Math.abs(aspect-16/9)>.003){
        const page=plan.lecture.pages[shot.page];
        active.events=events.map(e=>{
          if(!e.auto)return e;
          const m=page.marks[e.mark]??{u:.39,v:.109};
          const pt=screenPoint(page,shot.side,m,aspect);
          const mode=portrait?'look':e.mode;
          return {...e,mode,track:pt}
        })
      }
      f.aim=targeting(active,this.time,shot.anchor)
    }
    return this.drawPose(f,{jobs,plan:this.motion?null:plan,style:o.style,look:o,realtime:more.realtime,simulationOnly:more.simulationOnly})
  }
  // A transparent take supplies its own camera and evaluated face/body controls.
  // Both paths share the same motion, appearance and final render pass.
  drawPose(f,{jobs=null,plan=null,style=this.options.style,look=this.options,realtime=false,simulationOnly=false,reset=false}={}){
    if(reset){
      this.last=null;
      this.actor.cloth.reset();
      this.appearance.pin?.reset()
    }
    this.time=f.seconds;
    const cut=reset||this.last==null;
    const timing=this.timing;
    if(timing){
      timing.motionStart=performance.now();
      this.actor.phaseTimes=timing;
    }
    const finish=()=>this.finishPose(f,{jobs,plan,style,look,realtime,simulationOnly,cut,timing});
    let pending;
    const delta=this.time-(this.last??this.time);
    this.fitMotion?.begin(f,delta,style,look);
    try{pending=this.seekPose(f,delta)}
    catch(e){this.actor.phaseTimes=null;throw e}
    if(pending)return pending.finally(()=>{this.actor.phaseTimes=null}).then(finish);
    if(timing)this.actor.phaseTimes=null;
    return finish()
  }
  finishPose(f,{jobs,plan,style,look,realtime,simulationOnly,cut,timing}){
    if(timing)timing.motionEnd=performance.now();
    this.last=this.time;
    this.ground.frame(f,jobs);
    if(timing)timing.groundEnd=performance.now();
    this.appearance.frame(f,this.camera,cut);
    this.fitMotion?.frame(f);
    this.tracker.measure(f,this.width,this.height);
    if(this.timing)this.timing.ready=performance.now();
    const render=()=>{
      if(timing)timing.joinEnd=performance.now();
      this.actor.liveFit?.update();
      if(timing)timing.fitEnd=performance.now();
      const pending=this.contactsPaused?null:this.meshContacts?.update({time:f.seconds,clip:this.motion??this.timeline,reset:cut,
        realtime,shift:this.actor.groundMotion?.offset.toArray()});
      return pending?.then?pending.then(paint):paint()
    };
    const paint=()=>{
      this.current=f;
      if(this.timing)this.timing.submit=performance.now();
      if(!simulationOnly){
        this.board.render(this,plan,f,this.time,style,look);
        // Submit now so the GPU can finish this image while the CPU poses
        // the next one, before transform feedback needs a synchronous read.
        if(realtime&&this.meshContacts?.capture)this.gl.flush();
      }
      if(this.gl.isContextLost())throw Error('WebGL 上下文丢失，请关闭占用显存的其他渲染任务后重试');
      return f;
    };
    return jobs?jobs.finish(render):render()
  }
  drawCharacter(style=this.options.style,look=this.options){
    if(this.actor.dressing)return this.actor.dressing.paint(()=>this.paintCharacter(style,look));
    return this.paintCharacter(style,look)
  }
  paintCharacter(style,look){
    const {whiteBorder,withoutFit}=effects(style,look);
    const portrait=portraitOptions(style);
    if(style==='standard'||portrait){
      this.anime?.disable();
      const paint=()=>portrait?drawPortrait(this,{...portrait,withoutFit}):this.renderer.render(this.scene,this.camera);
      if(!whiteBorder)return paint();
      this.anime??=new AnimeLook(this);
      return this.anime.render(this,style,true,paint)
    }
    this.anime??=new AnimeLook(this);
    this.anime.render(this,style,whiteBorder)
  }
  pixels(out){return readPixels(this,out)}
  dispose(){this.meshContacts?.dispose();this.schedule.dispose();this.ground.dispose();this.board.dispose();this.anime?.dispose();this.appearance.dispose();this.actor.dispose();this.renderer.dispose()}
}
