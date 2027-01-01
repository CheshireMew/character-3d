import * as T from 'three';
// Stable PBR parameters, shared by the interactive player and both export formats.
export function studioLook({actor,scene}){
  const parts=actor.parts;
  if(actor.data.blenderColor){
    // Restore the per-channel headroom that cannot be stored in COLOR_0.
    // The master already contains the palette, painted blush and HairFlow.
    for(const [key,rgb] of Object.entries(actor.data.colorScale??{}))
      parts[key].material.color.fromArray(rgb);
    const fit02=actor.sewnOutfit&&actor.data.atelier?.fit==='Fit02'&&actor.data.atelier.hair==='HairFlow41';
    const wire=fit02?'wire':'legacy';
    if(actor.sewnOutfit){
      if(fit02)seatHairUnderPin(parts.Hair);
      const fittings={
        HairMoon45:'crescent',HairClip45:'wire',HairChain45:'pendant',
        WaistStud45:'pendant',WaistChain45:'wire',BackMoon45:'crescent',
        BackChain45:'pendant',GarterGold45:'wire'
      };
      for(const [key,finish] of Object.entries(fittings)){
        const profile=fit02?finish:'legacy';
        style(parts[key].material,'ornament-'+profile,goldReflection(profile)+'\noutgoingLight=nxShoeMetal;');
      }
    }
    for(const key of ['Details','Shoes','Coat','ShoeGold41']){
      if(!parts[key])continue;
      if(key==='ShoeGold41'&&actor.data.atelier?.hair==='HairFlow41'){
        style(parts[key].material,'shoe-gold41-'+wire,goldReflection(wire)+'\noutgoingLight=nxShoeMetal;');
        continue
      }
      style(parts[key].material,'atelier-'+key,`
        float nxGold=smoothstep(.08,.32,diffuseColor.r-diffuseColor.b)*smoothstep(.08,.27,diffuseColor.g);
        ${polishedGold}`);
    }
    if(actor.data.atelier?.hair==='HairFlow41'&&parts.Shoes&&parts.Tongue41){
      patentLeather(parts.Shoes.material,false,wire);
      patentLeather(parts.Tongue41.material,true);
    }
    if(parts.Sapphire41&&actor.data.atelier?.hair==='HairFlow41')shoeSapphire(parts.Sapphire41.material);
    else if(parts.Sapphire41)style(parts.Sapphire41.material,'atelier-sapphire',`
      vec3 ref=reflect(-geometryViewDir,normal);
      float gleam=smoothstep(.872,.984,dot(ref,normalize(vec3(-.42,.57,.74))));
      float face=max(0.,dot(geometryViewDir,normal));
      outgoingLight=diffuseColor.rgb*(.14+.63*face)*(.82-.52*normal.y)
        +vec3(.78,.81,.98)*gleam+.28*totalSpecular;
    `);
    return {parts};
  }
  const adjust=(name,rgb,bounce,roughness)=>{
    const m=parts[name].material;
    const layer=actor.data.look?.fabric?.[name];
    m.color.setRGB(...rgb.map((v,i)=>v*(layer?.tint?.[i]??1)));
    m.emissive.copy(m.color).multiplyScalar(bounce);
    if(roughness!=null)m.roughness=Math.min(1,Math.max(0,roughness*(layer?.roughness??1)))
  };
  adjust('Face',[.935,.901,.881],.255,.96);
  adjust('Hands',[.957,.946,.939],.29,.83);
  adjust('Body',[.96,.909,.894],.25,.83);
  adjust('Eyes',[.775,.727,.746],.403,.89);
  adjust('Ears',[.89,.88,.96],.195,.84);
  adjust('Train',[.929,.926,.97],.132,.94);
  adjust('Lining',[.651,.632,.805],.133,.96);
  adjust('Chiffon',[.332,.211,.421],.09,.99);
  adjust('Ruffles',[.84,.781,.92],.105,.97);
  adjust('ShortSkirt',[.968,.95,.999],.135,.92);
  for(const name of ['Coat','Details','ShortSkirt','Chiffon','Train']){
    const mat=parts[name].material;
    if(mat.normalMap)mat.normalScale.multiplyScalar(.57);
  }
  finishMaterials(parts,actor.data.look?.goldFinish);
  if(actor.data.look?.body==='Body05')blendBodySkin(parts.Body.material,parts.Face.geometry.hasAttribute('_nxthroat'));
  return {parts}
}

// Body05 has a painted stocking shadow in both colour passes. Use a clean
// swatch of the same thigh atlas and fade back to the original under the skirt.
function blendBodySkin(m,hasThroat){
  if(m.map?.name!=='body-C'||m.emissiveMap?.name!=='body-C')return;
  const compile=m.onBeforeCompile,key=m.customProgramCacheKey();
  m.customProgramCacheKey=()=>key+'-body05-'+(hasThroat?'neck-thigh':'thigh');
  m.onBeforeCompile=(s,r)=>{
    compile.call(m,s,r);
    const varying='varying float nxBindHeight;\n';
    s.vertexShader=varying+s.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>\nnxBindHeight=position.y;');
    s.fragmentShader=varying+s.fragmentShader
      .replace('#include <map_fragment>',`#include <map_fragment>
        float legBlend=smoothstep(.67,.697,nxBindHeight)*(1.-smoothstep(.796,.902,nxBindHeight));
        vec3 legTone=texture2D(map,vec2(.858,.492)).rgb;
        diffuseColor.rgb=mix(diffuseColor.rgb,diffuse*legTone,legBlend);`)
      .replace('#include <emissivemap_fragment>',`#include <emissivemap_fragment>
        totalEmissiveRadiance=mix(totalEmissiveRadiance,emissive*legTone,legBlend);`);
    // The uncompressed neck overlaps the shaded throat of the head mesh.
    // Continue its colour gradient across the join without moving either rim.
    if(hasThroat)s.fragmentShader=s.fragmentShader.replace('#include <opaque_fragment>',`
      float neckMix=smoothstep(1.327,1.360,nxBindHeight);
      vec3 neckShade=mix(vec3(.929,.634,.643),vec3(.620,.402,.452),
                         smoothstep(1.360,1.381,nxBindHeight));
      outgoingLight=mix(outgoingLight,neckShade*(.93+.07*max(normal.y,0.)),neckMix);
      #include <opaque_fragment>`);
  };
  m.needsUpdate=true;
}

// At the pin seat the reversed inner skin of the lock crosses the front
// surface by a fraction of a millimetre. Keep two-sided tips everywhere
// else. Bind coordinates follow the lock in both depth and colour passes.
function seatHairUnderPin({material:mat,geometry}){
  // The edges of the old clasp indentation also carry its baked shading.
  // Resample only the seat from nearby, outward-facing hair. Never move
  // positions or change UVs, strand outlines or the animation tracks.
  const {position,normal,color}=geometry.attributes;
  const centre=new T.Vector3(.0955,1.561,.0905),axis=new T.Vector3(.643,0,.766);
  const radius=new T.Vector3(.018,.024,.018);
  const sample=[],seat=[],offset=new T.Vector3();
  for(let i=0;i<position.count;i++){
    offset.fromBufferAttribute(position,i).sub(centre);
    if(offset.lengthSq()>.03**2||Math.abs(offset.dot(axis))>.005)continue;
    const r=offset.divide(radius).length();
    if(r>1.2)continue;
    const p=new T.Vector3().fromBufferAttribute(position,i);
    const n=new T.Vector3().fromBufferAttribute(normal,i);
    const rgb=new T.Vector3().fromBufferAttribute(color,i);
    if(n.dot(axis)>.78)sample.push({p,n,rgb});
    if(r<1)seat.push({i,p,n,rgb,r})
  }
  const mean=new T.Vector3(),tone=new T.Vector3();
  for(const {i,p,n,rgb,r} of seat){
    mean.setScalar(0);tone.setScalar(0);
    let total=0;
    for(const s of sample){
      const k=1-s.p.distanceToSquared(p)/(.005**2);
      if(k<=0)continue;
      mean.addScaledVector(s.n,k*k);tone.addScaledVector(s.rgb,k*k);total+=k*k
    }
    if(!total)continue;
    const mix=1-T.MathUtils.smoothstep(r,.69,1);
    mean.normalize().lerp(n,1-mix).normalize();
    tone.multiplyScalar(1/total).lerp(rgb,1-mix);
    normal.setXYZ(i,mean.x,mean.y,mean.z);
    color.setXYZ(i,tone.x,tone.y,tone.z)
  }
  normal.needsUpdate=color.needsUpdate=true;
  const prior=mat.onBeforeCompile,key=mat.customProgramCacheKey();
  mat.customProgramCacheKey=()=>key+'-fit02-pin-seat';
  mat.onBeforeCompile=(s,r)=>{
    prior.call(mat,s,r);
    const decl='varying vec3 nxPinSeat;\n';
    s.vertexShader=decl+s.vertexShader.replace('#include <begin_vertex>',`
      #include <begin_vertex>
      nxPinSeat=(position-vec3(${centre.toArray()}))/vec3(${radius.toArray()});`);
    s.fragmentShader=decl+s.fragmentShader.replace('#include <clipping_planes_fragment>',`
      #include <clipping_planes_fragment>
      if(!gl_FrontFacing && dot(nxPinSeat,nxPinSeat)<1.)discard;`);
  };
  mat.needsUpdate=true
}

// Keep directional glints on all the fittings. The broad faces of the
// crescents need a wider warm bounce than the thin round wire of a chain.
function goldReflection(profile){
  const bounce=profile==='crescent'?`
      float panel=.5+.5*dot(R,normalize(vec3(-.69,.58,-.22)));
      fill=.211+.151*panel+.71*fill;
      shine+=.145*exp(-22.*pow(abs(h-.28),2.));
      float rear=dot(R,normalize(vec3(-.42,.88,.23)));
      float strip=1.-smoothstep(.013+aa,.215+aa,abs(rear+.32));
      float softbox=1.-smoothstep(.07,.57,abs(rear+.36));
      shine+=smoothstep(.32,.86,-R.z)*(.33*strip+.19*softbox);`
    :profile==='legacy'?'':`
      float ambient=${profile==='pendant'?'.155':'.099'}+.035*top;
      fill=sqrt(fill*fill+ambient*ambient);
      ${profile==='pendant'?`
        // Give the back-facing star facets a reflected card of their own.
        float panel=dot(R,normalize(vec3(.75,.62,.24)));
        shine+=smoothstep(.36,.88,-R.z)*(.07+.39*(1.-smoothstep(.04+aa,.36+aa,abs(panel+.18))));
      `:''}`;
  return `
    vec3 nxShoeMetal;
    {
      vec3 R=normalize((vec4(reflect(-geometryViewDir,normal),0.)*viewMatrix).xyz);
      float nv=saturate(dot(geometryViewDir,normal));
      float grazing=pow(1.-nv,5.);
      float footprint=length(fwidth(R));
      float aa=clamp(.29*footprint,.021,.295);
      float h=dot(R,normalize(vec3(-.21,.98,.14)));
      float top=smoothstep(.06-aa,.49+aa,h);
      float bounce=1.-smoothstep(-.85-aa,-.28+aa,h);
      float fill=(.034+.42*top+.19*bounce)*(.50+.50*smoothstep(-.82,.19,R.z));
      float flag=1.-smoothstep(.071-aa,.175+aa,abs(h+.08));
      fill*=1.-.86*flag;
      float window=dot(R,normalize(vec3(-.49,.80,.36)));
      float key=smoothstep(.79-aa,.943+aa,window);
      float card=1.-smoothstep(.026-aa,.114+aa,abs(dot(R,vec3(.78,.45,-.33))-.118));
      float low=1.-smoothstep(.027-aa,.134+aa,abs(h+.64));
      float bar=(1.-smoothstep(.04-aa,.126+aa,abs(R.z+.12-.41*R.y)))*smoothstep(.2,.72,R.x);
      float shine=key+.84*card*smoothstep(-.45,.45,R.z)+.57*low+.74*bar;
      ${bounce}
      vec3 alloy=mix(vec3(.72,.249,.046),vec3(1.,.534,.154),smoothstep(.012,.64,fill));
      vec3 reflected=alloy*fill+shine*vec3(.92,.54,.194)
        +vec3(.63,.59,.49)*(shine*shine+.112*grazing);
      // On the far edge a pixel spans most of the wire cross-section.
      // Blend unresolved glints towards the average of the lit metal.
      float unresolved=smoothstep(.72,2.28,footprint);
      reflected=mix(reflected,vec3(.425,.202,.057)*(.63+.58*top),unresolved*.91);
      nxShoeMetal=min(reflected,vec3(.71))+.32*(1.-exp(-3.125*max(vec3(0.),reflected-.71)));
    }`;
}

// Use the two cabochons' common local cross-section for colour through
// the blue body. Only the reflected lights depend on the viewing angle.
function shoeSapphire(mat){
  const prior=mat.onBeforeCompile;
  mat.customProgramCacheKey=()=> 'nx09-shoe-sapphire41';
  mat.onBeforeCompile=(s,r)=>{
    prior.call(mat,s,r);
    const varying='varying vec2 nxJewel;\n';
    s.vertexShader=varying+s.vertexShader.replace('#include <begin_vertex>',`
      #include <begin_vertex>
      vec3 q=position-vec3(sign(position.x)*.045617,.125998,.143923);
      nxJewel=vec2((q.x-sign(position.x)*dot(q.yz,vec2(.01755,.02555)))/.01222,
                    dot(q.yz,vec2(.82428,-.56619))/.01461);`);
    s.fragmentShader=varying+s.fragmentShader.replace('#include <opaque_fragment>',`
    {
      vec3 R=normalize((vec4(reflect(-geometryViewDir,normal),0.)*viewMatrix).xyz);
      float aa=clamp(.35*length(fwidth(R)),.013,.165);
      float nv=saturate(dot(geometryViewDir,normal));
      float radius=length(nxJewel);
      float pool=1.-smoothstep(-.85,.64,nxJewel.y-.13*nxJewel.x+.19*radius);
      vec3 inside=mix(vec3(.0014,.0022,.025),vec3(.004,.040,.328),pool);
      float focus=length((nxJewel-vec2(.24,-.63))*vec2(1.27,2.54));
      inside+=vec3(.001,.103,.43)*exp(-2.18*focus*focus);
      inside*=1.-.88*smoothstep(.66,1.02,radius);
      float rim=1.-smoothstep(.013+aa*.26,.12+aa*.26,abs(radius-.865));
      inside+=vec3(.006,.078,.255)*rim*pool*smoothstep(.02,.59,-nxJewel.x+.16);
      vec2 t=R.xz-vec2(-.437,.185);
      vec2 a=vec2(.91*t.x+.414*t.y,.91*t.y-.414*t.x);
      float panel=pow(pow(abs(a.x/.132),4.)+pow(abs(a.y/.171),4.),.25);
      float box=(1.-smoothstep(.53-aa*6.,1.09+aa*6.,panel))*smoothstep(.32,.64,R.y);
      float spark=length(R-vec3(-.175,.982,.035));
      float dotLight=1.-smoothstep(.032-aa,.065+aa,spark);
      float edge=(1.-smoothstep(.025-aa,.112+aa,abs(R.x-.81+.065*R.z)))
        *smoothstep(.19,.51,R.y)*smoothstep(-.28,.15,R.z);
      float band=exp(-8.*pow(abs(R.x+.41),2.))*smoothstep(.64,.94,R.y);
      vec3 reflection=vec3(.91,.95,1.)*(.99*box+.66*dotLight)
        +vec3(.37,.56,1.)*(.31*edge+.093*band+.18*pow(1.-nv,4.));
      outgoingLight=inside+reflection;
    }
    #include <opaque_fragment>`);
  };
  mat.needsUpdate=true
}

// One reflected studio for both pieces of black patent leather. Evaluate
// broad panels in world space so the glints travel with the foot's pitch.
function patentLeather(mat,tongue,profile='legacy'){
  const prior=mat.onBeforeCompile,key=mat.customProgramCacheKey();
  mat.customProgramCacheKey=()=>key+'-patent41-'+(tongue?'tongue':'upper-'+profile);
  mat.onBeforeCompile=(s,r)=>{
    prior.call(mat,s,r);
    s.vertexShader='varying float nxLeatherY;\n'+s.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\nnxLeatherY=position.y;');
    s.fragmentShader='varying float nxLeatherY;\n'+s.fragmentShader.replace('#include <opaque_fragment>',`
      #define NX_SHOE_FINISH
      // Both buckle frames and pins live in the shoe atlas. This mesh
      // also contains the garter hardware, which keeps its own finish.
      ${tongue?'':goldReflection(profile)+'\noutgoingLight=mix(outgoingLight,nxShoeMetal,nxPolish*(1.-step(.17,nxLeatherY)));'}
      float nxLeather=${tongue?'1.':`smoothstep(.043,.054,nxLeatherY)*(1.-smoothstep(.166,.2,nxLeatherY))
        *(1.-smoothstep(.4,.8,metalnessFactor))`};
      {
      // Reflected studio cards over a dark pigmented leather base. The clear
      // coat is smoother than the underlying grain, with a tight specular core.
      vec3 nxLN=normalize(mix(nonPerturbedNormal,normal,.065));
      vec3 R=normalize((vec4(reflect(-geometryViewDir,nxLN),0.)*viewMatrix).xyz);
      float nv=clamp(dot(nxLN,geometryViewDir),0.,1.);
      float fresnel=pow(1.-nv,5.);
      float blur=clamp(.47*length(fwidth(R)),.009,.25);
      float instep=smoothstep(.090,.118,nxLeatherY);
      float dye=dot(diffuseColor.rgb,vec3(.23,.63,.14));
      vec3 leather=vec3(.0032,.00265,.0046)*(.43+.31*smoothstep(.001,.013,dye));
      leather*=.58+.39*max(0.,nxLN.y)+.23*max(0.,nxLN.z);
      // A broad centred ceiling panel follows the toe box. A tall narrower
      // return in the same bank is visible in the more upright tongue.
      float u=R.x;
      float v=R.z-.548+.235*R.x*R.x;
      float panel=length(vec2(u/.589,v/.136));
      float tall=abs(R.x+.411-.126*R.y+.119*R.z);
      float vertical=pow(pow(tall/.061,4.)+pow(abs((R.z-.04)/.55),4.),.25);
      float box=mix(panel,vertical,instep);
      float aa=blur/mix(.136,.061,instep);
      float sky=smoothstep(.26,.63,R.y);
      float core=(1.-smoothstep(.60-aa,1.03+aa,box))*sky;
      float soft=exp(-.48*box*box)*sky;
      float wrap=exp(-5.8*pow(abs(R.z-.38+.40*R.x*R.x),2.))*smoothstep(-.3,.76,R.y);
      float bounce=exp(-135.*pow(abs(R.x-.428+.19*R.z),2.))*smoothstep(.71,.94,R.y);
      float horizon=smoothstep(-.40,.23,R.z)*smoothstep(.035,.45,R.y-.12*R.x);
      float top=exp(-14.*tall*tall)*sky;
      // Grey cards beside the lens and black flags below the horizon.
      float side=R.z+.354-.31*R.y;
      float edgeLight=exp(-41.*side*side)*smoothstep(.53,.85,abs(R.x))
        *smoothstep(-.32,.55,R.y);
      float ceiling=1.-smoothstep(.016-blur,.078+blur,abs(R.y-.785+.11*R.x));
      float back=ceiling*smoothstep(.40,.76,-R.z);
      float floorLight=(1.-smoothstep(-.5,-.03,R.y))*.015;
      float rimLight=.008+.079*smoothstep(-.5,.84,R.y)*smoothstep(.20,.74,abs(R.x));
      vec3 reflection=vec3(.76,.81,1.)*(.106*edgeLight+.020*back+.006*horizon+
        mix(.013*wrap,.026*top+.061*bounce,instep)+
        floorLight+fresnel*rimLight);
      reflection+=vec3(.98,.97,1.)*(.14*soft+.98*core)/(1.+1.4*blur);
      outgoingLight=mix(outgoingLight,leather+reflection,nxLeather);
      }
      #include <opaque_fragment>`);
  };
  mat.needsUpdate=true
}

function style(mat,name,code){
  const skin=mat.onBeforeCompile;
  mat.onBeforeCompile=(shader,renderer)=>{
    skin.call(mat,shader,renderer);
    shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',code+'\n#include <opaque_fragment>')
  };
  mat.customProgramCacheKey=()=>('nx09-'+name);
  mat.needsUpdate=true;
}

// Reflect a fixed studio in the moving gold. The ribbon below the softbox
// is a dark flag; the highlights stay in world space as the camera orbits.
// Reduce fine contrasts for subpixel chain links and grazing views.
const polishedGold=`
      #define NX_POLISHED_GOLD
      float nxPolish=nxGold*smoothstep(.46,.88,metalnessFactor);
      vec3 nxR=normalize((vec4(reflect(-geometryViewDir,normal),0.)*viewMatrix).xyz);
      float nxBlur=clamp(.65*roughnessFactor*roughnessFactor+.50*length(fwidth(nxR)),.012,.23);
      // Sky, reflected floor and a narrow dark region between them.
      float nxH=dot(nxR,normalize(vec3(-.29,.94,.12)));
      float nxSky=smoothstep(.015-nxBlur,.13+nxBlur,nxH);
      float nxTable=1.-smoothstep(-.55-nxBlur,-.11+nxBlur,nxH);
      float nxFill=.112+.56*nxSky+.46*nxTable+.19*max(nxR.z,0.);
      float nxFlag=1.-smoothstep(.008,.124+nxBlur,abs(nxH+.022));
      nxFill*=1.-.7*nxFlag;
      // Softboxes and strip lights use the same world axes at every camera angle.
      float nxTop=dot(nxR,normalize(vec3(-.54,.74,.39)));
      float nxKey=smoothstep(.76-nxBlur,.97+nxBlur,nxTop);
      float nxSide=dot(nxR,normalize(vec3(.80,-.51,.31)));
      float nxEdge=smoothstep(.854-nxBlur,.973+nxBlur,nxSide);
      float nxStrip=abs(dot(nxR,normalize(vec3(.78,.36,-.51)))+.20);
      float nxCard=(1.-smoothstep(.032-nxBlur,.105+nxBlur,nxStrip))*smoothstep(.10,.73,nxR.z);
      float nxRibbon=(1.-smoothstep(.017-nxBlur,.063+nxBlur,abs(nxH-.198)))*smoothstep(-.64,.25,nxR.z);
      float nxKicker=abs(dot(nxR,normalize(vec3(.39,.91,-.15)))-.145);
      float nxWhite=(1.-smoothstep(.011-nxBlur,.065+nxBlur,nxKicker))*smoothstep(.35,.84,nxR.x);
      float nxBack=abs(dot(nxR,normalize(vec3(.68,.72,-.04)))+.042);
      float nxRearCard=(1.-smoothstep(.024-nxBlur,.107+nxBlur,nxBack))*smoothstep(.48,.87,-nxR.z);
      float nxBright=nxKey+.82*nxEdge+.88*nxCard+.61*nxRibbon+.84*nxWhite+.78*nxRearCard;
      float nxRim=pow(1.-saturate(dot(normal,geometryViewDir)),4.);
      vec3 nxAlloy=mix(diffuseColor.rgb,vec3(.98,.54,.097),.36);
      vec3 nxMirror=nxAlloy*mix(vec3(1.,.70,.51),vec3(1.),smoothstep(.11,.71,nxFill))*nxFill+nxAlloy*(1.44*nxBright);
      nxMirror+=vec3(.62,.56,.44)*(nxBright*nxBright+.46*nxRim);
      nxMirror+=1.19*totalSpecular/(1.+totalSpecular)+totalEmissiveRadiance;
      outgoingLight=mix(outgoingLight,nxMirror,nxPolish);`;

function finishMaterials(parts,goldFinish){
  for(const item of ['Face','Hands','Body','Nails']){
    const isFace=item==='Face';
    const m=parts[item].material;
    style(m,item,`
      float nxSkin=smoothstep(0.1,0.43,diffuseColor.r);
      vec3 nxBase=diffuseColor.rgb*${isFace?'vec3(1.24,1.17,1.105)':'vec3(1.21,1.24,1.20)'};
      outgoingLight=mix(outgoingLight,nxBase,${isFace?'.91':'.36'}*nxSkin);
      outgoingLight+=nxSkin*vec3(.028,.012,.009);
    `);
  }
  for(const item of ['Coat','Train','ShortSkirt','Chiffon','Details','Lids','Shoes','Cuffs']){
    const m=parts[item].material;
    const metal=['Details','Lids','Shoes','Coat'].includes(item);
    const fabric=['Coat','Train','ShortSkirt','Cuffs'].includes(item);
    let code='';
    if(fabric)code+=`
      float nxFabric=(1.0-metalnessFactor)*smoothstep(.28,.6,roughnessFactor);
      vec3 nxMatte=diffuseColor.rgb*(1.00+.36*max(dot(normal,normalize(vec3(-.5,.7,.62))),0.0));
      outgoingLight=mix(outgoingLight,nxMatte+min(totalSpecular,vec3(.002)),.59*nxFabric);`;
    if(metal)code+=`
      float nxGold=smoothstep(.08,.32,diffuseColor.r-diffuseColor.b)*smoothstep(.08,.27,diffuseColor.g);
      vec3 refl=reflect(vec3(0.,0.,-1.),normal);
      float band=pow(max(dot(refl,normalize(vec3(-.48,.74,.42))),0.),5.)+.56*pow(max(dot(refl,normalize(vec3(.74,-.37,.18))),0.),10.);
      vec3 nxMetal=diffuseColor.rgb*(.56+band*1.86)+band*vec3(.46,.27,.14);
      outgoingLight=mix(outgoingLight,nxMetal+.18*totalSpecular,nxGold*.82);`;
    if(item==='Chiffon')code+=`
      diffuseColor.a=min(1.,diffuseColor.a*1.38);
      outgoingLight*=vec3(.94,.95,.99);`;
    const polish=goldFinish==='polished'&&(item==='Details'||item==='Shoes');
    if(polish)code+=polishedGold;
    if(code)style(m,polish?item+'-polished':item,code)
  }
}

