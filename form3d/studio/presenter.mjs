import {readPixels} from './pixels.mjs';
import {studioLook} from './roles/nyxie/materials.mjs';
import {appearance} from './roles/nyxie/fusion02.mjs';
import {takes} from './roles/nyxie/reactions14.mjs';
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
export class Presenter {
  static async open(canvas,width,height,progress){
    const {actor,library,sheen}=await loadActor(progress);
    return new Presenter(canvas,width,height,actor,library,sheen)
  }
  constructor(canvas,width,height,actor,library,sheen) {
    this.actor=actor;
    this.seekPose=director(actor);

    this.library=library;
    this.options={...getPlan(),view:'auto',mouth:1,expression:1,collide:true,anchor:0,yaw:0};
    Object.assign(this,stage(actor,width,height,canvas));
    const body=makeLayer(actor);
    this.board=new Board();
    this.tracker=tracker(actor,this.camera);
    actor.poseLayer=p=>{body(p);this.tracker.apply(p.performanceFrame)};
    this.renderer.setClearColor(0x000000,0);
    this.gl=this.renderer.getContext();
    const gpu=this.gl.getExtension('WEBGL_debug_renderer_info');
    this.gpu=gpu?this.gl.getParameter(gpu.UNMASKED_RENDERER_WEBGL):this.gl.getParameter(this.gl.RENDERER);
    this.settings=studioLook(this);this.ground=stageContacts(actor,this.scene);
    this.appearance=appearance(actor,sheen);
    this.size(width,height);
  }
  size(w,h){
    this.width=w;this.height=h;
    this.renderer.setSize(w,h,false);
  }
  async load(id){
    const perf=await json('/api/performance/'+encodeURIComponent(id));
    await this.board.prepare(perf.direction?.interaction);
    this.setPerformance(perf);this.id=id;
    return this
  }
  setPerformance(perf){
    this.performance=perf;
    Object.assign(this.options,getPlan(perf.direction));
    this.planKey=null;this.direct(this.options);
    this.time=0;this.motion=null;
    this.last=null;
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
  solo(code){
    this.motion=code==='standby'?standby(this.library,this.options.variation):code?this.actor.catalog.find(x=>x.code===code):null;
    if(code&&!this.motion)throw Error('动作不可用 '+code);
    this.actor.cloth.reset();
    this.time=0;this.last=null;
  }
  draw(seconds,more={}) {
    const o={...this.options,...more};
    if(!this.motion)this.direct(o);
    const p=this.actor,t=this.timeline;
    this.time=clamp(seconds,0,this.duration);
    let f;
    if(this.motion?.code==='standby')f=waitPose(this.motion,this.time,this.library);
    else if(this.motion){
      const {code,frames,fps}=this.motion;
      f={face:takes[code]?Object.fromEntries(this.library.names.map((k,j)=>[k,this.library.clips[code][Math.min(frames-1,Math.floor(this.time*fps))][j]])):null,frame:this.time*fps+1,body:Math.min(frames-1,this.time*fps),code,shot:{at:1,end:frames,view:'full'}}
    }else f=sample(t,this.time,o);
    p.collision=o.collide!==false;
    f.viewYaw=(o.view==='auto'?f.shot.yaw??0:0)+o.yaw;
    f.standby=this.motion?.code==='standby';
    f.seconds=this.time;f.variation=o.variation??0;
    f.contact=f.standby?1:Math.min(1,o.acting??1);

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
    this.seekPose(f,this.time-(this.last??this.time));
    this.last=this.time;
    this.ground.frame(f);this.appearance.frame(f,this.camera);this.tracker.measure(f,this.width,this.height);
    this.current=f;
    if(!more.simulationOnly)this.board.render(this,this.motion?null:t.stagePlan,f,this.time);
    if(this.gl.isContextLost())throw Error('WebGL 上下文丢失，请关闭占用显存的其他渲染任务后重试');
    return f;
  }
  pixels(out){return readPixels(this,out)}
  dispose(){this.ground.dispose();this.board.dispose();this.appearance.dispose();this.actor.dispose();this.renderer.dispose()}
}

