import {TextureLoader} from 'three';
import {Nyxie} from './nyxie.mjs';
import {install} from './player11.mjs';
import {installActing,loadContacts} from './reactionRig14.mjs';
import {extend} from '../../shelf.mjs';

async function asset(name,mode='json'){
  const res=await fetch('/'+name);
  if(!res.ok)throw Error('不能载入 '+name);
  return res[mode]()
}
export async function loadActor(progress){
  const [actor,index,tracks,library,sheen]=await Promise.all([Nyxie.load('/actor.glb',progress),
    asset('gestures11.json'),asset('gestures11.bin','arrayBuffer'),asset('expressions.json'),
    new TextureLoader().loadAsync('/sheen.png'),loadContacts(asset)]);
  if(!actor.data.wardrobe){
    const profile=await asset('roles/nyxie/profile.json');
    const legacy=profile.compatibility;
    actor.legacyPanels={...legacy,facing:{...legacy.facing,count:legacy.counts.Coat}};
  }
  extend(library,index);install(actor,index,tracks);installActing(actor);
  return {actor,library,sheen}
}
