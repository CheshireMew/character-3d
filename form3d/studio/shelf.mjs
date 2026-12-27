import {registerReactions} from './roles/nyxie/reactions14.mjs';
// Both the HTTP exporter and the realtime player use this exact pose index.
export function extend(bank,index){
  if(index.version!==11||bank.names.join('|')!==index.names.join('|'))throw Error('表情通道与动作库不兼容');
  bank.peaks={};bank.kinds={};
  for(const m of index.clips){
    if(m.face.length!==m.frames||bank.clips[m.code])throw Error('动作资源不匹配 '+m.code);
    bank.clips[m.code]=m.face;bank.peaks[m.code]=m.peak;bank.kinds[m.code]=m.kind
  }
  registerReactions(bank);return bank
}
