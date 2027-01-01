// The player, turn comparison and both export entry points use these same IDs.
export const styles=Object.freeze({
  standard:'原版',
  'anime-partial':'二次元 · 部分开启',
  'anime-illustration':'插画动态',
  'anime-cel-hair':'插画动态 · 发束线稿',
  'anime-cel-fit':'插画动态 · 发束线稿精修',
  'anime-portrait':'二次元',
  'hand-drawn':'手绘动画',
  anime:'Anime Style',
  'anime-white':'Anime Style · 白边'
});

export function isStyle(value){
  return typeof value==='string'&&Object.hasOwn(styles,value)
}

// Fit03 changes the skirt, retaining the Fit02 face, rig and hair layout.
// The release name is separate from the GLB's atelier.fit topology key.
export function fitEdition(version){
  return /^Fusion10-Gold10-HairFlow41-(Fit0[23])$/.exec(version)?.[1]
}

export const listenWave=Object.freeze({code:'listen-wave',title:'侧听与招手',kind:'回应',frames:360,fps:60});

// Optional refinements belong to a draw, never to the model or the motion clip.
export const fitLayers=Object.freeze({
  seams:'衣装结构线',glint:'发束亮带',cloth:'衣料分色',finish:'饰品与漆皮反光',follow:'发梢、耳尖与吊坠跟随'
});
export function effects(style,{whiteBorder=false,withoutFit=[]}={}){
  if(!isStyle(style))throw Error('人物风格不可用 '+style);
  if(typeof whiteBorder!=='boolean')throw Error('人物白边需要开关值');
  if(!Array.isArray(withoutFit)||withoutFit.some(k=>typeof k!=='string'||!Object.hasOwn(fitLayers,k))||
     new Set(withoutFit).size!==withoutFit.length)
    throw Error('精修分项请从以下选项中选择且不要重复 '+Object.keys(fitLayers).join('、'));
  if(withoutFit.length&&style!=='anime-cel-fit')throw Error('只有发束线稿精修可以关闭精修分项');
  return {whiteBorder:whiteBorder||style==='anime-white',withoutFit};
}

// Both the warmup and the live draw must enable the same portrait layers.
export function portraitOptions(style){
  switch(style){
    case 'anime-portrait':return {partial:false};
    case 'anime-partial':return {partial:true};
    case 'anime-illustration':return {partial:true,dynamic:true};
    case 'anime-cel-hair':return {partial:true,dynamic:true,cel:true};
    case 'anime-cel-fit':return {partial:true,dynamic:true,cel:true,refined:true};
  }
}
