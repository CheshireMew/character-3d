import {FaceInput,median,shapeWink} from './face-input.mjs';
import {ExpressionDrive} from './face-expression.mjs';
import {OneEuro} from './live-motion.mjs';

// The three angle channels are degrees, eyelid apertures and brow landmarks
// are ratios, and the remaining scores are in [0,1].
function channel(key){
  if(/^(yaw|pitch|roll)$/.test(key))return new OneEuro(1.05,.065,1.5,.17);
  if(/^(inner|outer|edge)[LR]$/.test(key))return new OneEuro(.95,28);
  if(/^iris/.test(key))return new OneEuro(1.65,17);
  if(/^(gap|mouthWidth)/.test(key))return new OneEuro(3.8,24);
  if(/^(jaw|round|press|pout|mouth(Upper|Lower|Stretch|Press))/.test(key))return new OneEuro(3.7,6);
  if(/^(open|eyeBlink)/.test(key))return new OneEuro(1.65,9);
  return new OneEuro(1.1,3.4);
}

function filterRow(obs,now,state){
  const row={...obs};
  for(const k in obs){
    const f=state[k]??=channel(k);
    if(/^(yaw|pitch|roll)$/.test(k)&&now-f.time<190&&Math.abs(obs[k]-f.raw)>24&&
       (f.pending==null||Math.abs(f.pending-obs[k])>=13)){
      f.pending=obs[k];row[k]=f.value;continue;
    }
    f.pending=null;
    // Let an actual closure and its release through on their first frame,
    // including a short unilateral blink between two WebGL redraws.
    const lid=/^(open|eyeBlink)/.test(k);
    const blink=lid&&(obs['eyeBlink'+k.at(-1)]>.46||Math.abs(obs[k]-f.raw)>(k.startsWith('open') ? .082 : .32));
    if(blink)f.time=undefined;
    row[k]=f.update(obs[k],now);
  }
  return row;
}

const clamp=(v,a=0,b=1)=>Math.min(b,Math.max(a,v));
function smooth(v,a,b){const t=clamp((v-a)/(b-a));return t*t*(3-2*t)}
const pair=(r,k)=>(r[k+'L']+r[k+'R'])*.5;
const validEyes=o=>o?.openL>.07&&o.openR>.07;

// Fit02's eight-expression mapping. Keep the actual lid and lip motion
// separate from the secondary effects of the automatic expression layer.
function respond(v,obs,base,drive,ms,{mirror=true,eyes=1,mouth=1},gates){
  const held=(key,amount)=>{
    gates[key]=amount>(gates[key] ? .045 : .13);
    return gates[key]?amount:0;
  };
  const delta=k=>obs[k]-base[k];
  const f={...v.face},raw={...v,face:f};
  const aperture=pair(obs,'open')/pair(base,'open');
  const shape=(pair(obs,'inner')-pair(base,'inner'))-(pair(obs,'outer')-pair(base,'outer'));
  const tense=smooth(pair(obs,'browDown'),.23,.69);
  const upturn=smooth(shape,.013,.039);
  const distress=held('distress',upturn*Math.max(tense,smooth(shape,.021,.047),smooth(aperture,1.04,1.15)));
  const scowl=held('scowl',tense*(1-smooth(shape,.010,.023))*(1-.72*smooth(pair(obs,'edge')-pair(base,'edge'),.027,.052)*(1-smooth(obs.gap,.01,.065))));
  const pinch=held('pinch',smooth(pair(obs,'eyeSquint'),.46,.71)*smooth(1-aperture,.10,.32));
  const wide=smooth(aperture,1.02,1.18);
  const grin=clamp((pair(obs,'mouthSmile')-.022)*1.15)*(1-.95*distress)*(1-.93*scowl)*(1-.70*pinch);
  const negative=clamp(Math.max(scowl,.96*distress,pinch*.86));
  f.Smile=clamp(.095+.95*grin-.74*negative-.18*wide,-.61,1);
  f.Smirk=clamp(.055+.31*Math.abs(obs.mouthSmileL-obs.mouthSmileR),0,.32)*(1-negative);
  const mouthOpen=smooth(obs.gap,.004,.048);
  f.Jaw_Open=clamp(.47*f.Jaw_Open+.53*mouth*clamp((obs.gap-.007)*3.33),0,.89)*mouthOpen;
  f.Seal=Math.max(f.Seal,.58*(1-mouthOpen))*(1-.83*mouthOpen);
  f.Round=clamp(.67*f.Round+.58*mouth*smooth(base.mouthWidth-obs.mouthWidth,.018,.10),0,.9);
  f.Stretch=clamp(.5*f.Stretch+.44*mouth*smooth(obs.mouthWidth-base.mouthWidth,.018,.17),0,.76);
  f.Pout=clamp(.74*f.Pout+.16*mouth*negative*(1-mouthOpen));
  for(const s of ['L','R']){
    const id=mirror?(s==='L'?'R':'L'):s;
    const ratio=obs['open'+id]/base['open'+id];
    const blink=clamp((.993-ratio)/.79);
    const tight=Math.max(smooth(obs['eyeBlink'+id],.42,.72),smooth(blink,.70,.97));
    const closed=clamp(eyes*Math.max(tight,blink,.48*pinch+.08*blink,.12*grin*(1-wide)));
    const joy=closed*grin*.89;
    f['Joy_'+s]=joy;
    f['Blink_'+s]=clamp((closed-joy)/(1-joy));
    f['Wide_'+s]=clamp(eyes*(.68*smooth(ratio,1.025,1.18)+.15*wide),0,.80)*(1-closed);
    f['Brow_'+s]=clamp(.43*f['Brow_'+s]+4.5*delta('inner'+id)+.21*distress+.26*wide-.35*scowl,-.6,.81);
    f['Arch_'+s]=clamp(.21*f['Arch_'+s]-12*(delta('inner'+id)-delta('outer'+id))-.3*distress+.47*scowl,-.6,.6);
  }
  shapeWink(f);
  const d=drive.apply(ms,raw,{live:true,auto:true,amount:.78}).detail;
  d.frown=clamp(.83*negative);
  d.slope=clamp(.9*scowl+.42*pinch-1.16*distress,-1,1);
  d.tiltLip=clamp((delta('edgeL')-delta('edgeR'))*(mirror?-12:12),-.68,.68);
  d.shade=.145*scowl+.205*pinch;
  d.shrink=Math.max(.62*wide,.63*d.shrink);
  d.blush=clamp(d.blush*.84+.15*distress+.08*scowl);
  d.puff*=.16*(1-mouthOpen);
  d.tears=0;
  for(const s of ['L','R']){
    d['ear'+s]=clamp(d['ear'+s]*.61-.62*distress-.42*pinch-.35*scowl+.23*wide,-1,1);
  }
  return {...raw,detail:d};
}

// Causal equivalent of the reel's centered smoothing: filter new input
// samples once (not each redraw) and give the ears their own slower response.
export class MediaPipeDrive extends FaceInput{
  constructor({camera=true,manualDrive=new ExpressionDrive()}={}){
    super(camera);
    this.videoStart=camera?null:undefined;
    this.manualDrive=manualDrive;
    this.secondary=new ExpressionDrive();
    this.clearTracking();
  }
  clearTracking(){
    this.channels={};this.gates={};
    this.layer=null;
    this.secondary.reset();
  }
  center(){
    super.center();
    this.videoStart=null;
    this.clearTracking();
  }
  accept(obs,now){
    if(!obs)return super.accept(null,now);
    if(now-this.last>260){
      this.channels={};this.gates={};this.secondary.reset();
    }
    // A video should move from its first frame. Estimate its resting pose
    // from the opening samples without waiting on the camera's one-second cue.
    if(this.videoStart!==null){
      this.videoStart??=now;
      if(now-this.videoStart>350&&this.rows.length){
        this.videoStart=null;
        this.rows.length=0;
      }else if(validEyes(obs)&&Math.max(obs.eyeBlinkL,obs.eyeBlinkR)<.55&&obs.jaw<.35){
        this.rows.push(obs);
        this.base=median(this.rows);
      }
    }
    // Calibrate with the original measurements, not filtered duplicates.
    super.accept(this.base?filterRow(obs,now,this.channels):obs,now);
  }
  sample(now,options={}){
    const {manual='',auto=true,strength=1,earGain,earL,earR}=options;
    const dt=this.time==null?16:clamp(now-this.time,0,120);
    const tracked=super.sample(now,{...options,lips:true});
    const age=now-this.last;
    const active=auto&&strength>0&&validEyes(this.base)&&this.obs;
    let pose=tracked;
    if(active&&age<=210){
      const layer=respond(tracked,this.obs,this.base,this.secondary,now,options,this.gates);
      const {face,detail}=layer;
      const blend=(a,b,ms)=>a+(b-a)*(-Math.expm1(-dt/ms));
      // Interpolate only the automatic response. The blink peak and lip
      // timing must survive, and manual presets are applied exactly once.
      for(const k in face){
        const ms=/^(Brow|Arch|Smile|Smirk)/.test(k)?52:k.startsWith('Wide')?32:0;
        if(ms)face[k]=blend(this.layer?.face[k]??tracked.face[k],face[k],ms);
      }
      for(const k in detail){
        detail[k]=blend(this.layer?.detail[k]??0,detail[k],k.startsWith('ear')?74:43);
      }
      this.layer=layer;
    }
    if(active&&this.layer&&age<450){
      const amount=strength*(1-smooth(age,210,450));
      const face={...tracked.face},detail={};
      for(const k in face)face[k]+=(this.layer.face[k]-face[k])*amount;
      for(const [k,v] of Object.entries(this.layer.detail))detail[k]=v*amount;
      pose={...tracked,face,detail};
    }else if(this.layer){
      this.layer=null;
      this.gates={};
      this.secondary.reset();
    }
    // Untracked/manual sessions and recorded takes use this same manual
    // control layer. The automatic layer has already run on our measurements.
    return this.manualDrive.apply(now,pose,{live:true,manual,auto:false,amount:strength,earGain,earL,earR});
  }
}
