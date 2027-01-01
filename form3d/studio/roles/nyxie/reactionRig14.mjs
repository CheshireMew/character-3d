import * as T from 'three';
import {takes,portion,smooth} from './reactions14.mjs';
import {fitCapeTrim} from './trimFit.mjs';
import { V, v, clamp } from './reactionMath.mjs';
import { load, curve, plantedSupport } from './reactionActing.mjs';
import { fingertipSupport, cheekContacts } from './reactionTouch.mjs';
import { innerSleeves, fitSleeves } from './reactionSleeves.mjs';
import { fitTrim, coverSkin } from './reactionTrim.mjs';
import { wristSeams, stageLayers } from './reactionSeams.mjs';

export { installActing } from './reactionActing.mjs';
export { capePanel } from './reactionSleeves.mjs';
export { loadContacts } from './reactionSeams.mjs';

export function stageContacts(actor,scene,captureOnly=false){
  const elbow={value:new V()};
  const sleeves=actor.sewnOutfit?null:innerSleeves(actor);
  const support=fingertipSupport(actor),cheek=cheekContacts(actor);
  const layer=actor.poseLayer,plant=plantedSupport(actor);
  actor.poseLayer=(a,dt)=>{layer?.(a,dt);plant(a.performanceFrame);cheek(a.performanceFrame)};
  const retreat={value:new V()};
  const fabric={value:new T.Vector4()},hips={value:new V()},knee={value:new V()},other={value:new V()};
  const seams=wristSeams(actor);
  const garment=fitSleeves(actor);
  const restoreCapeTrim=fitCapeTrim(actor);
  const restoreTrim=fitTrim(actor.parts,actor.legacyPanels,actor.rig,actor.data.look?.integratedFit);
  // Preserve the uncut skin for the changing room. The original costume
  // omits the legs under the stockings and the torso under the jacket.
  actor.fullBodyIndex=actor.parts.Body.geometry.index;
  const uncover=coverSkin(actor.parts.Body,
    actor.parts.Lace.geometry.hasAttribute('_nxhem')?garment.nxArms.value:null);
  const syncLining=stageLayers(actor,{nxArms:garment.nxArms,nxCapeFit:garment.nxCapeFit,nxReact:fabric,nxElbow:elbow,nxRetreat:retreat,nxPelvis:hips,nxKnee:knee,nxOther:other},sleeves,captureOnly);
  const pads=[];
  for(let i=0;i<4;i++){
    const mat=new T.ShaderMaterial({
      transparent:true,depthWrite:false,uniforms:{amount:{value:0}},
      vertexShader:'varying vec2 loc;void main(){loc=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
      fragmentShader:'varying vec2 loc;uniform float amount;void main(){float r=dot(loc,loc);gl_FragColor=vec4(.13,.09,.205,max(0.,exp(-r*4.9)-.008)*amount);}'});
    const pad=new T.Mesh(new T.PlaneGeometry(1,1),mat);pad.visible=false;pad.renderOrder=-2;
    scene.add(pad);pads.push(pad)
  }
  const pad=(i,x,y,w,h,alpha)=>{
    const o=pads[i];o.visible=alpha>.0001;
    o.position.set(x,y,-1.26);o.scale.set(w,h,1);o.material.uniforms.amount.value=alpha
  };
  function frame(f,jobs){
    let pressure=0,fade=0,sway=0,fan=0,trail=0;
    for(const [part,a] of (f.mix?.b?[[f.mix.a,1-f.mix.r],[f.mix.b,f.mix.r]]:[[f,1]])){
      const m=takes[part.code];if(!m||actor.pose)continue;
      const {u,strength}=portion(m,part.body);
      const [x,y]=curve(load,u),old=curve(load,u-5);
      const pulse=(c,s)=>Math.exp(-.5*((u-c)/s)**2);
      pressure+=a*strength*smooth((u-116)/3)*(1-smooth((u-149)/2));
      fade+=a;sway+=a*strength*((old[0]-x)*.63+.025*Math.sin((u-1)/4.6)*pulse(22,17)+.011*Math.sin(u/8));
      fan+=a*strength*(.035*pulse(14,6)+.042*pulse(114,12)+.05*pulse(153,7)+.105*pulse(171,5)+.045*pulse(179,7));
      trail+=a*strength*(clamp((old[1]-y)*.4,-.063,.093)+.065*pulse(172,5)+.016*pulse(23,6));
    }
    if(sleeves)sleeves.visible=true;
    fabric.value.set(fade,sway,fan,trail);
    f.fingerSupport=pressure;
    if(pressure>0)support(pressure);
    // All clips and blends drive the garment, including ordinary idle.
    garment(1,f.motionDelta);seams.sync();
    const rig=actor.rig,H=rig.Hips.getWorldPosition(hips.value);
    rig.LowerArm_L.getWorldPosition(elbow.value);
    rig.Foot_R.getWorldPosition(retreat.value);
    rig.LowerLeg_L.getWorldPosition(knee.value);rig.LowerLeg_R.getWorldPosition(other.value);
    syncLining.sync(jobs);
    if(!fade){pads.forEach(p=>p.visible=false);return}
    const low=smooth((.77-H.y)/.39);
    const shadow=f.view==='full'&&Math.abs(f.viewYaw)<16?fade:0;
    pad(0,H.x,.004,.98+.88*low,.147+.07*low,shadow*(.135+.12*low));
    for(const [i,side] of ['R','L'].entries()){
      const p=rig['Foot_'+side].getWorldPosition(v()),h=Math.max(p.y-.128,0);
      pad(i+1,p.x,-.002,.29+h*.4,.046+h*.14,shadow*.46*Math.exp(-18*h))
    }
    pad(3,rig.Hand_R.getWorldPosition(v()).x+.003,.001,.225,.027,shadow*.32*pressure)
  }
  return {frame,dispose(){
    seams.dispose();syncLining.restore();restoreTrim();restoreCapeTrim();uncover();actor.poseLayer=layer;cheek(null);
    if(sleeves){sleeves.removeFromParent();sleeves.geometry.dispose();sleeves.material.dispose()}
    pads.forEach(o=>{scene.remove(o);o.geometry.dispose();o.material.dispose()})
  }}
}
