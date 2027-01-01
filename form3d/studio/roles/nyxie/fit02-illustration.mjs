import {Vector4} from 'three';
import {fitLayers} from './styles.mjs';

// The pose sampler supplies the head's angular displacement, including its
// parent bones. Drawing two styles or moving the camera never advances it.
function spring(hz,damping){
  const w=2*Math.PI*hz;
  let x=0,v=0;
  return (rate,dt)=>{
    if(!dt)return x=v=0;
    const steps=Math.ceil(dt*150),h=dt/steps;
    for(let i=0;i<steps;i++){
      v-=h*(.96*w*rate+2*damping*w*v+w*w*x);
      x+=v*h;
    }
    return x;
  };
}

const limit=(x,r)=>Math.tanh(x/r)*r;
const twitch=t=>t>0&&t<1?Math.sin(19*t)*Math.exp(-6.9*t):0;

export function fit02Illustration(actor){
  const data=actor.data.atelier;
  if(!actor.sewnOutfit||data?.fit!=='Fit02'||data.hair!=='HairFlow41'||data.hd)return null;
  const layers=Object.fromEntries(Object.keys(fitLayers).map(key=>[key,{value:false}]));
  function enable(on,without=[]){
    for(const key in layers)layers[key].value=on&&!without.includes(key);
  }
  // The fourth component is the other ear's tilt, not a homogeneous coordinate.
  const lag={value:new Vector4(0,0,0,0)};
  const tips=spring(1.75,.59),pendant=spring(1.58,.39);
  let armed=0,elapsed=1,direction=0,installed=false;
  function step(dt,dx){
    if(!dt){
      tips(0,0);pendant(0,0);
      armed=direction=0;elapsed=1;
      lag.value.set(0,0,0,0);
      return;
    }
    const rate=dx/dt,hair=tips(rate,dt),chain=pendant(rate,dt);
    // One small, staggered ear response as a distinct turn settles.
    // Existing ear expressions stay on the rig. No animation at rest.
    elapsed+=dt;
    if(armed&&rate*armed<.42){
      direction=armed;armed=0;elapsed=0;
    }
    if(Math.abs(rate)>.75)armed=Math.sign(rate);
    const lead=.16*twitch(elapsed),echo=.11*twitch(elapsed-.12);
    const left=(direction>0?lead:-echo)+hair*.28;
    const right=(direction<0?lead:-echo)-hair*.28;
    lag.value.set(limit(hair*.108,.016),limit(chain*1.45,.29),
      Math.max(-.105,Math.min(.105,left)),Math.max(-.105,Math.min(.105,right)));
  }
  function install(augment){
    if(installed)return;
    const output='#include <opaque_fragment>',morph='#include <morphtarget_vertex>';
    for(const name of additional){
      const mesh=actor.parts[name],paint=paints(name),move=secondary(name);
      if(!mesh)throw Error('Fit02 缺少部件 '+name);
      augment(mesh,s=>{
        s.uniforms.nxFitFinish=['Bow41','BackFacing'].includes(name)?layers.seams:layers.finish;
        if(paint){
          if(!s.fragmentShader.includes(output))throw Error('缺少插画反光入口 '+name);
          s.fragmentShader='uniform bool nxFitFinish;\n'+s.fragmentShader.replace(output,paint+'\n'+output);
        }
        if(name==='Hair'){
          // Only the fringe shader needs the switch. The bob follows its joints.
          s.uniforms.nxFitFollow=layers.follow;
          s.vertexShader='uniform bool nxFitFollow;\n'+s.vertexShader;
        }else if(move){
          if(!s.vertexShader.includes(morph))throw Error('缺少插画动态入口 '+name);
          s.uniforms.nxFitLag=lag;
          s.uniforms.nxFitFollow=layers.follow;
          s.vertexShader='uniform bool nxFitFollow; uniform vec4 nxFitLag;\n'+
            s.vertexShader.replace(morph,morph+'\nif(nxFitFollow){\n'+move+'\n}\n');
        }
      });
    }
    installed=true;
  }
  return {layers,enable,step,install,glint,cloth:name=>wardrobe.includes(name)?dye+'\n'+line:''};
}

const line=`if(nxFitInk){
 // Draw the nearer edge of an overlap. Subtract the opposite slope on a flat plane.
 float pxPerMM=one.y*wsSize.y;
 float br=clamp(.86+.73*pxPerMM,1.,3.8);
 vec2 dx=vec2(br,0.)/wsSize,dy=vec2(0.,br)/wsSize;
 vec4 diff=vec4(wsZ(st+dx),wsZ(st-dx),wsZ(st+dy),wsZ(st-dy))-z;
 float crease=max(diff.x+diff.y,diff.z+diff.w);
 float internal=smoothstep(.0018,.006,crease)*smoothstep(.07,.36,facing);
 float arc=1.-wsGate(.202,facing,.056);
 float overlapLine=wsStroke(st,z,one,1.72+.37*span);
 float blackPaper=1.-smoothstep(.185,.55,luma);
 float pencil=max(.83*overlapLine,max(internal*.71,arc*.70));
 float silk=1.-smoothstep(.22,.50,luma);
 float eraser=1.-smoothstep(.78,.92,luma);
 vec3 dark=mix(vec3(.232,.177,.314),vec3(.044,.032,.079),silk);
 float pressure=(.55+.22*blackPaper)*eraser*(1.-wsPolish);
 base=mix(base,min(dark,base*.72),pencil*pressure);
 outline=mix(outline,dark*.72,.69*eraser);
 line=max(line,overlapLine*.85*eraser);
}`;
const glint=`if(nxFitGlint){
 // Reuse the authored lock mask. Sweep within the lock, never across the parting.
 float keep=clamp(layer*.45+roll*.48+key*.23,.0,1.);
 float h=at.y-.003*x*x;
 vec2 dart=at+vec2(-2.45*viewDir.x,1.55*viewDir.y-1.1);
 dart.y*=1.14;
 float shape=texture2D(nxCelMask,dart/vec2(256.,128.)+.5,.42).r;
 float ribbon=smoothstep(.08,.83,shape)*visible*(1.-smoothstep(34.,78.,x));
 float peak=.5+.5*cos(3.14159265*clamp((h+.8)/10.,-1.,1.));
 float group=mix(.55,1.,smoothstep(.03,.55,keep))*(1.-.66*overlap);
 float violet=ribbon*(.68+.30*peak)*group;
 vec3 hi=mix(vec3(.354,.305,.439),vec3(.498,.438,.58),.63*peak+.32*key);
 float peakSide=smoothstep(.67,.96,key)*smoothstep(.50,.89,roll)*smoothstep(43.,83.,x);
 float ribbonSide=peakSide*(1.-smoothstep(.7,4.7,abs(at.y-10.+.17*(x-78.))))*front;
 tone=mix(mix(body,tip,blue),hi,clamp(violet+.26*ribbonSide,0.,.97));
}`;
const dye=`if(nxFitCloth){
 // Keep the drawn atlas and the white trim. Divide lighting on the cloth into three tones.
 float dark=1.-smoothstep(.225,.55,luma);
 float edgeD=dot(n,normalize(vec3(-.42,.36,.84)));
 float midtone=wsGate(.365,edgeD,.047);
 float light=wsGate(.853,edgeD,.038);
 float clothMask=(1.-wsPolish)*(1.-keep)*(1.-smoothstep(.76,.90,luma));
 float tone=.76+.238*midtone+.164*light;
 float occl=1.-.30*occlusion-.11*edge;
 vec3 shade=src*(tone+.24*rim)*occl;
 float neutral=dot(src,vec3(.23,.62,.15));
 vec3 baseHue=src/max(neutral,.04);
 // Compress the residual photographic gradients within each dark plane.
 float inkValue=.121+.018*wsGate(.14,neutral,.013)+.019*wsGate(.178,neutral,.012);
 vec3 cloth=baseHue*mix(neutral,inkValue,.44)*tone*occl;
 cloth+=vec3(.024,.021,.034)*light+vec3(.027,.026,.047)*rim;
 float mask=dark*smoothstep(.054,.115,luma);
 vec3 cel=mix(shade,cloth,mask);
 base=mix(base,cel,clothMask*mix(.39,.72,dark));
}`;
const jewels=`if(nxFitFinish){
 vec3 N=normalize(nonPerturbedNormal);
 vec3 reflected=reflect(-geometryViewDir,N);
 float lineLight=reflected.y+.36*reflected.x;
 float soft=clamp(.5*fwidth(lineLight),.024,.17);
 float panel=smoothstep(-.39-soft,-.39+soft,lineLight);
 float returnPanel=1.-smoothstep(-.72-soft,-.72+soft,lineLight);
 float flare=1.-smoothstep(.085-soft,.16+soft,abs(lineLight-.39));
 float edge=1.-smoothstep(.06,.32,abs(dot(N,geometryViewDir)));
 float glint=smoothstep(.36,.92,max(outgoingLight.g,outgoingLight.b));
 vec3 yellow=mix(vec3(.33,.115,.023),vec3(.92,.475,.10),panel);
 yellow=mix(yellow,vec3(1.,.68,.22),returnPanel*.95);
 yellow=mix(yellow,vec3(1.,.87,.55),max(flare,.47*edge));
 vec3 gold=mix(outgoingLight,yellow,.63);
 gold=mix(gold,vec3(1.,.94,.73),.62*glint);
 outgoingLight=mix(outgoingLight,gold,NPR_GOLD);
}`;
const polished=["ShoeGold41","HairMoon45","HairClip45","HairChain45","WaistChain45","WaistStud45","BackChain45","BackMoon45","GarterGold45"];
const leather=`if(nxFitFinish) {
 float l=dot(outgoingLight,vec3(.22,.65,.13));
 float w=clamp(.5*fwidth(l),.004,.085);
 float sheen=smoothstep(.034-w,.056+w,l);
 float glare=smoothstep(.46-w,.59+w,l);
 vec3 dark=vec3(.0042,.0039,.0068)+.78*min(outgoingLight,vec3(.018));
 vec3 clearCoat=mix(dark,vec3(.096,.092,.141),sheen);
 clearCoat=mix(clearCoat,vec3(.952,.93,.989),glare);
 outgoingLight=mix(outgoingLight,clearCoat,nxLeather*.61);
}`;
function gem(blue){
 return `if(nxFitFinish) {
 vec3 r=reflect(-geometryViewDir,normalize(normal));
 float up=clamp(.50-.55*r.y,0.,1.);
 float a=clamp(.46*fwidth(up),.012,.105);
 float light=smoothstep(.43-a,.43+a,up);
 float pool=smoothstep(.79-a,.79+a,up);
 vec3 palette=`+(blue?'mix(vec3(.002,.006,.065),vec3(.004,.039,.364),light)+vec3(.012,.129,.371)*pool':
 'mix(vec3(.242,.002,.023),vec3(.848,.018,.055),light)+vec3(.153,.098,.075)*pool')+`;
 float white=smoothstep(.14,.72,outgoingLight.g);
 float edge=smoothstep(.06,.49,abs(dot(normal,geometryViewDir)));
 vec3 color=mix(outgoingLight,palette,.38*edge*(1.-white));
 outgoingLight=mix(color,vec3(1.,.98,.961),white*.72);
}`;
}
// Lining (skirt) and Chiffon (sleeves) must use the stock Fit02 shaders.
// Their transparent surfaces do not write depth, so an opaque edge pass
// sees the background depth across the whole panel and darkens the veil.
const wardrobe=["Coat","Cuffs","ShortSkirt","WristReturn","Train","Details","Hosiery","Ruffles","Lace","Neckband41","Inner41","ElbowFacing","ElbowJoin"];
const additional=[...polished,'Coat','Details','Ears','Shoes','Tongue41','Ruby','Sapphire41','BackGem45','Hair','Bow41','BackFacing'];
function paints(name){
 if(polished.includes(name))return jewels.replace('NPR_GOLD','1.');
 if(['Details','Shoes','Coat'].includes(name))return jewels.replace('NPR_GOLD','nxPolish')+(name==='Shoes'?leather:'');
 if(name==='Tongue41')return leather;
 if(['Sapphire41','BackGem45','Ruby'].includes(name))return gem(name==='Sapphire41');
 if(['Bow41','BackFacing'].includes(name))return 'if(nxFitFinish)outgoingLight*=1.-.53*(1.-smoothstep(.035,.38,abs(dot(normal,geometryViewDir))));';
 return '';
}
function secondary(name){
 if(name==='Ears')return `
   float k=sign(position.x);
   float wiggle=k>0.?nxFitLag.z:nxFitLag.w;
   float lean=k*clamp(wiggle,-.105,.105)*smoothstep(1.571,1.64,position.y);
   vec2 base=vec2(k*.103,1.588);
   vec2 local=transformed.xy-base;
   transformed.xy=base+mat2(cos(lean),sin(lean),-sin(lean),cos(lean))*local;
 `;
 if(name==='HairChain45')return `
   float a=nxFitLag.y;
   vec2 pin=vec2(.093,1.538);
   transformed.xy=pin+mat2(cos(a),sin(a),-sin(a),cos(a))*(transformed.xy-pin);
 `;
 return '';
}
