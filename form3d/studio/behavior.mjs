// Nyxie's delivery. Face targets are in the rig's native control space.
// Angles are world-space degrees relative to the animated pose, never the bind pose.
const clip=(v,a=0,b=1)=>Math.min(b,Math.max(a,v));
const ease=(x,a,b)=>{if(x<=a)return 0;if(x>=b)return 1;const f=clip((x-a)/(b-a));return f*f*(3-2*f)};
const mix=(a,b,q)=>a+(b-a)*q;
const pulse=(x,t,s)=>Math.exp(-.5*((x-t)/s)**2);
const defaults={
  frightened:   [-.23,  .01, .00, .91, .84, .46, .03, .00, .23,       .02,-.19,    1.3,-1.5,-4.1],
  relieved:     [ .38,  .05, .17, .01, .07, .04, .06, .13, .04,       .09,-.29,   -3.2, .41, 2.1],
  defiant:      [ .32,  .34, .04, .09, .06, .22, .29, .06, .12,      -.25,-.06,    3.0,-.59,-2.0],
  //              smile smirk joy  open brow  arch  bias  lid   focus    glance x/y    tilt lean nod
  calm:         [ .20,  .03, .01, .09, .07, .04, .035, 0,   .02,       .08,-.04,    1.0, .24,  .1],
  bright:       [ .68,  .07, .24, .16, .29, .12, .05,  0,   .05,       .08, .06,   -2.5,-.28,-1.6],
  curious:      [ .08,  .08, .01, .26, .24, .24, .145, 0,   .08,       .18, .12,    3.3, .87,-.74],
  ponder:       [-.06,  .04,   0, .14, .08, .17, .11, .01, .02,      -.29, .16,   -2.4,-.13,-1.4],
  sly:          [ .54,  .32, .10, .14, .14, .17, .15, .04, .09,      -.15, .07,   -3.4,1.07, .7],
  startled:     [-.12,  .03,   0, .52, .66, .27, .075,   0, .11,       .23, .09,   -2.8,-.87,-3.2],
  secret:       [ .32,  .10, .02, .15, .12, .12, .07, .028,.08,       .14,-.02,    2.6,1.85,  .9],
  warm:         [ .48,  .04, .16, .08, .14, .21, .04, .034,.08,       .05,-.08,    2.2,1.03,  .9],
  concern:      [-.21,  .03,   0, .04,-.09, .59, .085, .12, .16,       .09,-.18,    3.5,1.47, 1.9],
  sad:          [-.54,    0,   0,   0,-.17, .69, .055, .24, .07,      -.19,-.36,   -2.7,1.18, 4.2],
  serious:      [-.19,  .03,   0, .02,-.22,-.27, .065, .09, .08,       .11,-.12,     .8, .82,  .7],
  cross:        [-.43,  .11,   0,   0,-.45,-.52, .085, .19, .04,       .31, .03,   -3.1,-.48,-1.5]
};
function prepare(cues){
  const accents=[];
  for(const c of cues){
    const next=cues[c.index+1];
    // Hold across a breath, then let the eyes arrive 3 frames before the head.
    c.change=next?Math.max((c.on+next.on)*.5,Math.min(next.on-.06,c.off+.49)):Infinity;
    if(next&&next.on-c.off>.66)c.change=next.on-.13;
    const candidates=[c.stress,...c.ranked.filter(w=>w!==c.stress)];
    const max=c.off-c.on>1.85?Math.min(4,Math.floor((c.off-c.on)/1.15)+1):1;
    let used=0;
    for(const k of candidates){
      if(used>=max||used&&k.force<.44)break;
      const width=clip(.139-.028*c.tone.tempo,.102,.19);
      const strength=k.force*(used?.71:1)*(c.mood==='secret'||c.mood==='sad'?.59:1);
      if(accents.slice(-5).some(b=>Math.abs(b.at-k.time)<.52))continue;
      accents.push({at:k.time,width,strength,rise:k.rise,note:k.note});used++
    }
  }
  return accents.sort((a,b)=>a.at-b.at)
}
function intentAt(c,t){
  const [smile,smirk,joy,open,brow,arch,bias,lid,focus,gx,gy,tilt,lean,nod]=defaults[c.mood];
  const {drive,rise,note,energy}=c.tone;
  const surprise=c.mood==='startled'||c.mood==='frightened',intimate=['secret','warm','concern','sad'].includes(c.mood);
  const emphasis=c.stress.time;
  const attack=ease(t,c.on-.28,c.on+.065);
  const release=1-ease(t,c.off+.04,c.off+.62);
  const hold=attack*release;
  const affect=(.62+.38*hold)*(.8+.35*drive)*(surprise?1-.57*ease(t,c.on+.19,c.on+.59):1);
  const tail=pulse(t,c.off-.07,.205);
  const asking=c.intent==='ask'||c.intent==='doubt'||/[?？]/.test(c.text);
  const question=asking&&c.mood!=='concern'?.105:0;
  const side=c.index%2?-1:1;
  // A single planned glance has a point of departure, a fixation and a
  // return. Direct address and reassurance hold eye contact for longer.
  const indicate=c.intent==='left'?-1:c.intent==='right'?1:0;
  const duration=c.off-c.on;
  const dwell=indicate?clip(duration*.57,.2,1.21):clip(duration*(intimate?.26:.41),.18,.73);
  const leave=c.on-(c.mood==='ponder'?.13:.075);
  const back=Math.min(c.off+.03,Math.max(leave+.19,c.on+dwell));
  const look=(s)=>ease(s,leave-.04,leave+.085)*(1-ease(s,back-.05,back+.16));
  const fixed=c.mood==='defiant'||c.mood==='ponder'||c.mood==='sad'||c.mood==='sly';
  const horizontal=indicate?.5*indicate:gx*(fixed?1:side);
  const glance=look(t)*(.72+.43*drive);
  const drift=duration>2.15?.055*side*pulse(t,c.on+1.62,.23):0;
  const shift=ease(t,leave-.027,leave+.31)*(1-ease(t,back+.03,back+.39));
  const reach=clip((emphasis-c.on)/Math.max(.36,duration),0,1);
  const agree=c.intent==='agree'||c.intent==='comfort';
  const assent=agree?1.65*(pulse(t,emphasis+.098,.167)-.48*pulse(t,emphasis-.144,.154)):0;
  const size=.55+.76*drive;
  const tailLift=rise*.12+question;
  // Let the smile lead the eye crease. Keep a playful corner lift for a
  // short beat, then return to an even mouth for the next syllable.
  const grin=pulse(t,emphasis+.12,.24);
  const crease=joy>.08?.46+.54*grin:1;
  return {
    smile:mix(.18,smile,affect)+joy*energy*.12,smirk:smirk*affect*(.38+.62*grin),
    joy:joy*affect*crease,open:open*affect+.08*note*hold,brow:brow*affect+tail*tailLift+.085*note*hold,
    arch:arch*affect+.34*tailLift*tail,bias:bias*affect,lid:lid*affect,
    focus:focus*(.72+.28*hold)+.06*energy*hold,
    eyeX:horizontal*glance+drift,eyeY:gy*glance+.082*note*hold+(.058*rise+(asking?.043:0))*tail,
    nod:nod*affect+assent-(rise*1.45+(asking?.7:0))*tail-.72*note*hold,
    turn:horizontal*7.1*shift*size+drift*5,tilt:tilt*affect*size+.66*side*rise*tail,
    lean:lean*affect+.47*energy*hold,twist:horizontal*2.7*shift+side*.49*hold,
    roll:.24*tilt*affect,relax:(intimate?-.45:.04)+.72*drive*hold,
    wrist:1.13*side*hold*size,reach:(.38+.38*reach)*drive*hold
  }
}
function planBlinks(frames,cues,fps){
  const closed=[],choices=[];
  // Preserve the authored single-eye wink and the long closed-eye bow. Retire
  // the old short clip blinks, whose rate used to change with clip stretching.
  let start=-1;
  for(let i=0;i<=frames.length;i++){
    const f=frames[i]?.face;
    if(f&&Math.max(f.Blink_L,f.Blink_R)>.32){if(start<0)start=i;continue}
    if(start<0)continue;
    const block=frames.slice(start,i);
    if(block.some(({face:g})=>Math.abs(g.Blink_L-g.Blink_R)>.70)||(i-start)/fps>.29&&block.some(s=>s.face.Blink_L>.84)){
      closed.push((start+i-1)/2/fps);
    }else if(block.some(s=>s.face.Blink_L>.52)){
      for(let j=Math.max(0,start-2);j<Math.min(frames.length,i+2);j++)frames[j].restLids=true
    }
    start=-1
  }
  const duration=frames.length/fps;
  for(const c of cues){
    if(c.gap>.17)choices.push({at:c.off+clip(c.gap*.39,.085,.26),soft:['warm','sad','concern','secret'].includes(c.mood),priority:Math.min(.8,c.gap)});
    else if(c.off-c.on>1.15)choices.push({at:c.off+.008,soft:false,priority:.1})
  }
  const blinks=[];
  for(const item of choices.sort((a,b)=>b.priority-a.priority)){
    if(item.at<.86||item.at>duration-.37||closed.some(t=>Math.abs(t-item.at)<1.62))continue;
    blinks.push(item);closed.push(item.at)
  }
  for(let t=3.53;t<duration-.36;t+=3.95){
    if(closed.every(x=>Math.abs(t-x)>1.94)){closed.push(t);blinks.push({at:t,soft:false})}
  }
  return blinks
}
function blink(t,events){
  let value=0;
  for(const {at,soft} of events){
    const w=soft?1.27:1;
    if(t<at-.1*w||t>at+.174*w)continue;
    value=Math.max(value,ease(t,at-.092*w,at-.009*w)*(1-ease(t,at+.017*w,at+.151*w)))
  }
  return value
}
// Sample at the render time, including between the authored 24 Hz frames.
// Do not rewrite the clip bank: speech, previews and scrubbing share it.
export function gestureFace(bank,code,frame){
  const clip=bank.clips[code],i=Math.floor(frame),q=frame-i;
  const a=clip[i],b=clip[Math.min(i+1,clip.length-1)],face={};
  bank.names.forEach((key,k)=>{face[key]=mix(a[k],b[k],q)});
  return face
}
const aimedGestures=new Set(['left','right','compare','underline','distance','lookback','pivot','turn','scanstep','lowlook','spring','recover','retort','recoil']);
function lidPose(value,strength){
  // Ease out a held half-lid without weakening a wink or a full blink.
  return value*mix(1,.26+.74*ease(value,.22,.62),strength)
}
export function gestureExpression(face,code,strength){
  const q=clip(strength);
  if(!aimedGestures.has(code)){
    face.Look_X*=1-.34*q;face.Look_Up*=1-.29*q
  }
  face.Smirk*=1-.66*q;
  for(const side of ['L','R']){
    const b='Blink_'+side,w='Wide_'+side,j='Joy_'+side;
    face[b]=lidPose(face[b],q);
    const open=(1-face[b])*(1-face[j]);
    face[w]=clip(face[w]+q*.065*open*(1-face[w]));
  }
}
function faceAt(f,v,strength,closing,reset,move){
  const influence=Math.min(1,strength);
  const originalSmile=f.Smile,originalSmirk=f.Smirk;
  const locked=['left','right','compare','walk','pivot','turn','scanstep','lowlook','spring','recover','retort','recoil'].includes(move);
  const preserve=locked?.88:.22;
  f.Look_X=clip(f.Look_X*mix(1,preserve,influence)+strength*v.eyeX*(locked?.25:1),-.87,.87);
  f.Look_Up=clip(f.Look_Up*mix(1,locked?.9:.25,influence)+strength*v.eyeY,-.7,.7);
  f.Focus=clip(mix(f.Focus,v.focus,influence),-.28,.42);
  const guarded=v.smile<.01;
  const blend=(guarded?.97:.77)*influence;
  // Keep the recorded onset, closure and vowel timing. An open jaw already
  // spreads the corners, so don't add a full sideways grin on top of it.
  const speaking=ease(f.Jaw_Open,.035,.42)*(1-f.Seal);
  const clear=1-.47*f.Round-.19*f.Seal-.26*f.Jaw_Open;
  f.Smile=clip(mix(originalSmile,(.18+(v.smile-.18)*Math.max(1,strength))*clear,blend),-.86,.93);
  f.Smirk=clip(mix(originalSmirk,v.smirk*clear*Math.max(1,strength),influence*.91),-.78,.88)
    *(1-.66*speaking*influence);
  f.Stretch*=1-influence*(.15+.23*speaking);
  f.Jaw_Open*=1-.1*influence*speaking*(1-f.Round);
  for(const [side,direction] of [['L',-1],['R',1]]){
    const b='Blink_'+side,w='Wide_'+side,j='Joy_'+side,r='Brow_'+side,a='Arch_'+side;
    const wink=reset?0:lidPose(f[b],influence);
    const lid=v.lid*strength*(1-direction*v.bias*.6);
    const shut=Math.max(wink,closing,lid);
    f[b]=clip(shut);
    f[w]=clip(mix(f[w],strength*v.open*(1+.48*direction*v.bias),influence*.77)*(1-shut));
    f[j]=clip(mix(f[j],strength*v.joy,blend)*(1-shut));
    f[r]=clip(mix(f[r],strength*(v.brow+direction*v.bias),influence*.8),-.86,.9);
    f[a]=clip(mix(f[a],strength*(v.arch+.56*direction*v.bias),influence*.81),-.86,.91)
  }
}
// Compile once per take or edit. The renderer only interpolates between two
// fully specified samples. Forward play, random seek and export use this plan.
export function perform(frames,cues,fps,strength){
  const impulses=prepare(cues);
  if(!strength)return;
  const eyes=planBlinks(frames,cues,fps).sort((a,b)=>a.at-b.at);
  let ix=0,k=0,l=0;
  for(let i=0;i<frames.length;i++){
    const frame=frames[i],t=i/fps;
    while(ix<cues.length-1&&t>cues[ix].change)ix++;
    const active=cues[ix];
    // Blend across boundaries using a shared centre, even when the active
    // phrase has already advanced. The eyes change ahead of the shoulders.
    const prev=cues[ix-1],next=cues[ix+1];
    const left=prev&&(!next||t-prev.change<active.change-t)?prev:active;
    const right=cues[left.index+1];
    const v=intentAt(left,t);
    if(right){
      const other=intentAt(right,t);
      const w=Math.min(.248,(right.on-left.on)*.44,(right.change-left.change)*.45,(left.change-(cues[left.index-1]?.change??-1))*.44);
      for(const key in v){
        const gaze=/^(eye|focus)/.test(key);
        const shift=gaze?.093:/^(nod|turn|tilt|lean|twist|roll)$/.test(key)?-.024:.016;
        const width=gaze?Math.min(.105,w):w;
        v[key]=mix(v[key],other[key],ease(t+shift,left.change-width,left.change+width))
      }
    }
    while(k<impulses.length&&impulses[k].at<t-.94)k++;
    while(l<eyes.length&&eyes[l].at<t-.3)l++;
    let hit=0;
    for(let j=k;j<impulses.length&&impulses[j].at<t+.86;j++){
      const {at,width:s,strength:g,rise,note}=impulses[j];
      const stress=g*pulse(t,at-.065,s*.79);
      v.brow+=stress*(.22+.055*note);v.arch+=stress*.086;v.open+=stress*.117;
      v.eyeY+=stress*(.05*rise+.032*note);
      v.smirk+=stress*v.smirk*.14;
      const tap=g*(pulse(t,at+.07,s)-.58*pulse(t,at-.118,s*.89)-.26*pulse(t,at+.302,s*1.15));
      v.nod+=tap*(2.08-.86*rise);v.lean+=tap*.42;
      v.tilt+=.54*tap*(note+.28);
      const hand=g*(pulse(t,at-.03,s*1.05)-.47*pulse(t,at-.229,s));
      v.reach+=hand*2.42;v.wrist+=hand*3.84;
      hit=Math.max(hit,stress)
    }
    const breath=.52*Math.sin(1.59*t-.52)+.18*Math.sin(2.25*t+.7);
    const rest=ease(t,active.off-.06,active.off+.12)*(1-ease(t,active.change-.18,active.change));
    v.lean-=.47*breath+.25*rest;v.nod+=.28*breath+.33*rest;
    v.eyeX+=.012*Math.sin(4.72*t)+.006*Math.sin(8.21*t);
    v.eyeY+=.01*Math.sin(3.38*t+.8);
    let close=blink(t,eyes.slice(l,l+1));
    // Carry the startle into the silence. Let the eyes settle before the
    // shoulders when breathing out, and give the denial a late half-smile.
    const z=t-active.on,tail=t-active.off;
    if(active.mood==='frightened'){
      const peak=ease(z,-.13,.072)*(1-ease(tail,.11,.83));
      v.open=Math.max(v.open,.87*peak);v.brow+=.27*peak;
      v.smile-=.16*peak;v.relax+=1.08*peak;
      close*=1-peak;
      if(peak>.4)frame.restLids=true;
    }else if(active.mood==='relieved'){
      const sigh=/^呼|松了口气/.test(active.text);
      const soften=ease(z,-.18,.08)*(1-ease(tail,-.03,sigh?.45:.18));
      close=Math.max(close,(sigh?.97:.19)*soften);
      v.relax-=.81*soften;v.nod+=1.8*soften;
      v.smile+=.13*ease(z,.09,.58);v.eyeY-=soften*.14
    }else if(active.mood==='defiant'){
      const cover=ease(z,-.06,.09)*(1-ease(z,.25,.53));
      v.eyeX-=cover*.145;v.nod-=1.15*cover;v.smirk+=.23*ease(z,.24,.72);
      v.smile+=.18*ease(tail,-.15,.38);
    }
    faceAt(frame.face,v,strength,close,frame.restLids,frame.move.code);
    // Non-lexical breaths do not have a reliable vowel nucleus. Keep lips
    // shaped through the audible hiss or sigh, with a short silent release.
    const mouth=frame.face,feedback=Math.min(1,strength);
    const articulated=(anticipate,settle)=>feedback*ease(z,-anticipate,.04)*(1-ease(tail,-.02,Math.max(.06,Math.min(active.gap*.75,settle))));
    if(/^(嘘|呼)[…。，！!~～]*$/.test(active.text)){
      const hush=active.text.startsWith('嘘'),q=articulated(.11,hush?.23:.51);
      mouth.Round=mix(mouth.Round,hush?.74:.88,q);
      mouth.Pout=mix(mouth.Pout,hush?.24:.17,q);
      mouth.Stretch*=1-.84*q;mouth.Smile*=1-.79*q;
      mouth.Jaw_Open=mix(mouth.Jaw_Open,hush?.204:.28,q);
      mouth.Seal*=1-q
    }else if(active.mood==='frightened'&&/^(呀|啊|哎呀|哇呀)[！!。…]*$/.test(active.text)){
      const q=articulated(.085,.58);
      mouth.Jaw_Open=Math.max(mouth.Jaw_Open,q*(.48+.32*pulse(z,.19,.16)));
      mouth.Round=Math.max(mouth.Round,.47*q);
      mouth.Smile=mix(mouth.Smile,-.69,q);mouth.Smirk*=1-q;
      mouth.Seal*=1-q
    }
    const factors={nod:6.8,turn:5,tilt:5.6,lean:3.25,twist:2.58,roll:1.28,relax:1.16,reach:3.65,wrist:5.6};
    frame.pose={};
    for(const [name,cap] of Object.entries(factors))frame.pose[name]=clip(strength*v[name],-cap,cap);
    frame.cue=active;frame.hit=hit;frame.blink=close;
  }
}

