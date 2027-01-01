import * as T from 'three';
import {installActing} from './fit02-acting.mjs';
import {installCurls,installFringe} from './fit02-hair.mjs';
import {installCloth} from './fit02-cloth.mjs';
import {installEyes,installGlints,installEars} from './fit02-accents.mjs';
import {portraitOptions} from './styles.mjs';

// One pose clock per presenter. The camera, contact pass and colour pass all
// see the same joint rotations and material values. Never advance on a draw.
export function fitMotion(p){
  const {actor}=p,head=actor.rig.Head;
  const inverse=head.getWorldQuaternion(new T.Quaternion()).invert();
  const now=new T.Quaternion(),angles=new T.Euler();
  const state={active:false,follow:false,dt:0,breath:0,curious:0,joy:0};
  installActing(actor,state);
  installCurls(actor,state);
  let updates;
  function prepare(style){
    if(updates||style!=='anime-cel-fit')return;
    p.appearance.preparePortrait(portraitOptions(style));
    updates=[installEyes(actor),installFringe(actor),installGlints(actor),installEars(actor),installCloth(actor)];
  }
  return {
    prepare,
    begin(f,delta,style,look){
      prepare(style);
      const active=style==='anime-cel-fit',follow=active&&!look.withoutFit?.includes('follow');
      const continuous=active&&state.active&&state.follow===follow&&delta>0&&delta<=.11;
      Object.assign(state,{active,follow,dt:continuous?delta:0,time:f.seconds,listenWave:!!f.listenWave});
    },
    frame(f){
      if(!updates)return;
      angles.setFromQuaternion(head.getWorldQuaternion(now).multiply(inverse),'YXZ');
      const d=T.MathUtils.RAD2DEG;
      Object.assign(state,{yaw:angles.y*d,pitch:angles.x*d,roll:angles.z*d,face:f.face??{}});
      for(const update of updates)update(state);
    }
  };
}
