import * as T from 'three';

// Neutral black wardrobe, with a depth pass for seams and cast shadows.
// Keep the existing skinning, face, hair, metal highlights and alpha masks.
export function outfitInk(actor,augment,fit){
  const size=new T.Vector2();
  const surface=new T.WebGLRenderTarget(1,1,{depthBuffer:true});
  surface.depthTexture=new T.DepthTexture(1,1,T.UnsignedIntType);
  const U={wsEnable:{value:false},wsTex:{value:null},wsSize:{value:size},
    wsSc:{value:new T.Vector2()},wsRange:{value:new T.Vector3()}};
  const vary='varying vec3 wsBind; varying float wsTag;\n';
  if(fit)Object.assign(U,{nxFitInk:fit.layers.seams,nxFitGlint:fit.layers.glint,nxFitCloth:fit.layers.cloth});
  const depthGLSL=`
    ${fit?'uniform bool nxFitInk,nxFitGlint,nxFitCloth;':''}
    uniform bool wsEnable;
    uniform vec3 wsRange;
    uniform vec2 wsSize,wsSc;
    uniform sampler2D wsTex;
    float wsGate(float cutoff,float v,float fade){
       float aa=max(fade,.84*fwidth(v));
       return smoothstep(cutoff-aa,cutoff+aa,v);
    }
    float wsBand(float a,float b,float softness,float v){
      return wsGate(a,v,softness)*(1.-wsGate(b,v,softness));
    }
    float wsBell(float x){return exp(-x*x);}
    vec3 wsSRGB(vec3 c){
      c=max(c,vec3(0.));return mix(c*12.92,1.055*pow(c,vec3(1./2.4))-.055,step(.0031308,c));
    }
    vec3 wsLinear(vec3 c){
      c=clamp(c,vec3(0.),vec3(1.));return mix(c/12.92,pow((c+.055)/1.055,vec3(2.4)),step(.04045,c));
    }
    float wsZ(vec2 st){
      float v=texture2D(wsTex,st).x;
      if(wsRange.z>.5)return mix(wsRange.x,wsRange.y,v);
      return wsRange.x*wsRange.y/(wsRange.y-v*(wsRange.y-wsRange.x));
    }
  `;
  const common=vary+depthGLSL+`
    // Narrow inside line at an overlap or a silhouette. Do not dilate the hair.
    float wsStroke(vec2 st,float z,vec2 stepMm,float radius){
       vec2 e=stepMm*radius, r=vec2(e.x,0.),t=vec2(0.,e.y);
       vec4 delta=vec4(wsZ(st+r),wsZ(st-r),wsZ(st+t),wsZ(st-t))-z;
       vec4 hits=smoothstep(vec4(.0053),vec4(.0175),delta);
       vec2 a=.707*(r+t),b=.707*(r-t);
       vec4 crossZ=vec4(wsZ(st+a),wsZ(st-a),wsZ(st+b),wsZ(st-b))-z;
       vec4 rest=smoothstep(vec4(.0053),vec4(.0175),crossZ);
       return smoothstep(.04,.39,dot(hits+rest,vec4(.125)));
    }
    // Short down-right shadow directly below a collar, a cuff, the skirt hem, etc.
    float wsOcclusion(vec2 st,float z,vec2 stepMm,float spread){
       vec2 d=stepMm*spread;
       vec2 s=st+vec2(-.36,.91)*d;
       vec4 edge=z-vec4(wsZ(s),wsZ(s+vec2(.24*d.x,0.)),wsZ(s-vec2(0.,.34*d.y)),wsZ(s-vec2(.24*d.x,0.)));
       return dot(vec4(.25),smoothstep(vec4(.004+.00063*spread),vec4(.011+.00106*spread),edge));
    }
  `;
  const lighting=`
    if(wsEnable){
      vec3 p=wsBind;
      float x=abs(p.x),y=p.y;
      vec3 n=normalize(nonPerturbedNormal);
      vec3 dirV=normalize(vViewPosition);
      vec3 key=normalize(vec3(-.52,.715,.578));
      float dotL=dot(n,key),facing=abs(dot(n,dirV));
      float broad=wsGate(.225,dotL,.063);
      float lit=wsGate(.733,dotL,.070);
      float leftRim=wsGate(.58,dot(n,normalize(vec3(-.93,.36,-.14))),.07);
      float rightRim=wsGate(.72,dot(n,normalize(vec3(.93,.30,.09))),.055);
      float rim=(1.-wsGate(.40,facing,.045))*(.16+.67*leftRim+.49*rightRim);
      float edge=1.-wsGate(.157,facing,.053);
      float front=wsGate(.35,facing,.05);
      vec3 src=wsSRGB(diffuseColor.rgb);
      vec3 result=wsSRGB(outgoingLight);
      vec3 base=result;
      float luma=dot(src,vec3(.23,.63,.14));
      float white=smoothstep(.18,.90,luma);
      vec2 st=gl_FragCoord.xy/wsSize;
      float z=vViewPosition.z;
      vec2 one=wsSc/(wsRange.z>.5?1.:z);
      float span=(1./wsSize.y)/one.y;
      float line=wsStroke(st,z,one,1.34+.12*span);
      float shadow=wsOcclusion(st,z,one,8.6);
      float contact=wsOcclusion(st,z,one,3.9);
      float occlusion=max(shadow*.77,contact);

      float density=.94;
      vec3 outline=vec3(.050,.038,.092);
      float keep=0.;
      #ifdef NX_POLISHED_GOLD
        float wsPolish=nxPolish;
      #else
        float wsPolish=0.;
      #endif
  `;
  const finish=`
      base=mix(base,outline,clamp(line*density,0.,1.));
      outgoingLight=mix(wsLinear(base),outgoingLight,keep);
    }
  `;
  const darkFabric=`
       vec3 fabric=mix(vec3(.071,.060,.115),vec3(.141,.126,.195),broad);
       fabric+=lit*vec3(.021,.022,.037);
       float hump=dot(n,normalize(vec3(-.33,.328,.892)));
       float wash=wsGate(.882,hump,.045);
       fabric+=wash*vec3(.021,.021,.031);
       vec3 silver=mix(vec3(.685,.627,.815),vec3(.988,.954,1.),.46+.54*broad);
       silver*=1.-.12*occlusion;
  `;
  const C={};
  C.Coat=darkFabric+`
       float cape=smoothstep(.33,.68,wsTag);
       float shoulder=smoothstep(1.208,1.392,y);
       float roll=wsBand(1.178,1.358,.008,y+.21*(x-.111)+.073*p.z);
       float panel=wsGate(.75,dot(n,normalize(vec3(-.43,.31,.90))),.077);
       float belt=1.-smoothstep(1.136,1.172,y);
       fabric+=vec3(.019,.024,.041)*panel*shoulder;
       fabric+=vec3(.051,.044,.072)*leftRim*roll*(.42+.58*shoulder);
       fabric+=rim*vec3(.175,.153,.251);
       fabric*=1.-.38*occlusion-.24*edge;
       vec3 dress=mix(vec3(.054,.045,.102),vec3(.116,.099,.154),.74*broad+.26*wash);
       dress+=vec3(.057,.049,.077)*lit;
       dress*=1.-.32*occlusion;
       dress=mix(dress,mix(vec3(.077,.064,.113),vec3(.146,.121,.165),panel),belt*.71);
       base=mix(dress,fabric,cape);
       base+=vec3(.048,.044,.081)*rim;
       base=mix(base,silver,white);
       density=.93-.54*white;
  `;
  C.ShortSkirt=darkFabric+`
       // Let large pleats group into two planes and a narrow strip of light.
       float radial=atan(p.x,p.z-.072);
       float hem=1.-smoothstep(.858,1.061,y);
       float tuck=wsGate(.165,dotL+.074*sin(7.*radial),.054);
       float sheen=wsGate(.94,dot(n,normalize(vec3(-.355,.248,.92))),.028);
       float flash=wsBand(.913,.951,.006,y+.016*cos(8.*radial)+.11*p.x);
       vec3 night=mix(vec3(.073,.059,.115),vec3(.149,.134,.205),tuck);
       night+=lit*vec3(.014,.017,.036);
       night+=vec3(.038,.036,.062)*hem+vec3(.031,.034,.058)*sheen;
       night+=vec3(.092,.073,.122)*flash*sheen;
       night+=vec3(.056,.046,.098)*rim;
       night*=1.-.385*occlusion-.17*edge;
       base=mix(night,silver,white);
       density=.93-.56*white;
  `;
  C.Train=darkFabric+`
       float paint=wsGate(.24,luma,.029)*smoothstep(.046,.123,src.b-src.r);
       float foot=1.-smoothstep(.159,.91,y);
       float moon=wsGate(.73,dot(n,normalize(vec3(-.16,.66,.72))),.068);
       vec3 velvet=fabric-vec3(.011,.008,.003)+vec3(.025,.023,.065)*foot;
       velvet+=vec3(.022,.022,.039)*moon+vec3(.136,.139,.208)*rim;
       velvet*=1.-.30*occlusion-.18*edge;
       vec3 satin=mix(vec3(.253,.211,.405),vec3(.388,.352,.601),.80*broad+.20*moon);
       satin+=vec3(.141,.134,.176)*foot+vec3(.095,.087,.115)*rim;
       satin*=1.-.21*occlusion;
       float trim=smoothstep(.518,.90,luma);
       base=mix(mix(velvet,satin,paint),silver,trim);
       density=.93-.51*trim;
  `;
  C.Details=darkFabric+`
       // Preserve the model's metal, enamel, hair ornament and stone materials.
       float bow=wsBand(1.5,2.5,.12,wsTag);
       float belt=wsBand(2.5,3.5,.12,wsTag);
       vec3 satin=mix(vec3(.092,.06,.126),vec3(.194,.142,.232),broad);
       float bowFlash=wsGate(.917,dot(n,normalize(vec3(-.12,.37,.934))),.035);
       satin+=vec3(.108,.084,.112)*bowFlash+vec3(.088,.053,.095)*rim;
       satin*=1.-.37*occlusion-.22*edge;
       vec3 leather=mix(vec3(.080,.069,.116),vec3(.164,.122,.19),.6*broad+.4*wash);
       leather+=rim*vec3(.062,.043,.096);
       base=mix(fabric*.87,satin,bow);
       base=mix(base,leather,belt);
       base=mix(base,silver,white);
       keep=max(1.-step(.5,wsTag),max(wsPolish,smoothstep(.04,.174,src.r-src.b)));
       density=.88;
  `;
  C.Cuffs=darkFabric+`
       float frill=wsGate(.462,dotL,.104);
       vec3 satin=mix(vec3(.076,.061,.114),vec3(.170,.145,.218),frill);
       satin+=vec3(.060,.057,.083)*lit;
       satin+=vec3(.064,.055,.101)*rim;
       satin*=1.-.264*occlusion-.2*edge;
       base=mix(satin,silver,white);
       density=.78;
  `;
  C.WristReturn=C.Cuffs;
  C.Hosiery=`
       float stripe=smoothstep(.23,.81,luma);
       float strap=step(.5,wsTag);
       float dark=wsGate(.15,dot(n,normalize(vec3(-.68,.335,.61))),.052);
       float knee=wsBell((y-.552)/.057);
       float gloss=wsGate(.943,dot(n,normalize(vec3(-.525,.06,.87))),.023);
       float shine=gloss*(.22+.51*knee+.24*wsBell((y-.32)/.097));
       vec3 sock=mix(vec3(.072,.056,.103),vec3(.127,.113,.17),dark);
       sock+=vec3(.044,.034,.051)*knee*front;
       sock+=vec3(.127,.102,.168)*shine;
       sock+=vec3(.072,.068,.141)*rim;
       sock*=1.-.34*strap;
       vec3 band=mix(vec3(.746,.683,.831),vec3(.923,.875,.946),dark);
       band+=vec3(.038,.035,.057)*shine;
       base=mix(sock,band,stripe);
       base*=1.-vec3(.23,.294,.216)*occlusion-.125*edge;
       density=.93;
  `;
  C.Shoes=`
       // Rounded leather cap and heel are matte, with a cut highlight. Keep the fine chains and blue stones.
       float sole=1.-smoothstep(.038,.052,y);
       float gem=step(.122,src.b-src.r)*smoothstep(.165,.334,src.b);
       float gilded=max(wsPolish,smoothstep(.083,.27,src.r-src.b));
       float cap=wsGate(.22,dot(n,normalize(vec3(-.47,.561,.72))),.072);
       float point=dot(n,normalize(vec3(-.352,.625,.72)));
       float spot=wsGate(.961,point,.011);
       float strip=wsBand(.724,.810,.017,dot(n,normalize(vec3(.41,.84,.36))));
       vec3 leather=mix(vec3(.043,.036,.067),vec3(.115,.102,.162),cap);
       leather+=vec3(.098,.094,.169)*rim+vec3(.056,.038,.081)*lit;
       leather+=vec3(.288,.243,.333)*spot+vec3(.092,.088,.132)*strip*cap;
       leather=mix(leather,vec3(.077,.067,.098)+vec3(.031,.028,.055)*cap+rim*.037,sole);
       leather+=vec3(.102,.092,.153)*wsBand(.035,.039,.0018,y)*sole*front;
       leather*=1.-.306*occlusion-.14*edge;
       base=leather;
       keep=max(gilded,gem);
       density=.94;
  `;
  C.Chiffon=`
       // Keep the arm visible but break the cylindrical gradient into drawn folds.
       float textile=dot(src,vec3(.26,.50,.24));
       float puff=wsBand(.984,1.156,.037,y);
       float fold=wsGate(.373,dotL,.194);
       float sideLight=wsGate(.885,dot(n,normalize(vec3(-.44,.48,.786))),.066);
       float satin=wsGate(.28,textile,.065);
       vec3 silk=mix(vec3(.306,.233,.517),vec3(.551,.468,.761),fold*.50+satin*.40+.10*smoothstep(.05,.53,textile));
       silk+=vec3(.125,.103,.134)*sideLight+.066*puff;
       silk+=vec3(.142,.141,.15)*rim;
       silk*=1.-.203*(1.-puff)-.18*edge;
       base=silk;
       float coverage=diffuseColor.a;
       diffuseColor.a=clamp(.327+.241*coverage+.175*edge+.084*(1.-puff),.34,.79)*smoothstep(0.,.10,coverage);
       density=0.;
  `;
  C.Lace=`
       float pigment=wsGate(.658,luma,.059);
       vec3 frill=mix(vec3(.506,.447,.676),vec3(.918,.836,.982),.42*broad+.58*pigment);
       base=frill+vec3(.056,.052,.066)*lit;
       base*=1.-.19*edge-.15*occlusion;
       diffuseColor.a*=.955;
       density=0.;
  `;
  C.Ruffles=`
       float clothLight=wsGate(.624,luma,.047);
       float tone=.57*clothLight+.34*broad+.09*lit;
       vec3 frill=mix(vec3(.498,.416,.664),vec3(.946,.856,.978),tone);
       frill*=1.-.186*occlusion-.092*edge;
       base=frill;
       diffuseColor.a=min(1.,diffuseColor.a*1.05);
       density=0.;
  `;
  C.Lining=`
       // Cool shadow on the inside and a lavender, translucent hem.
       float low=1.-smoothstep(.135,.796,y);
       float point=wsGate(.13,dotL,.205);
       float gleam=wsGate(.8,dot(n,normalize(vec3(-.51,.29,.79))),.10);
       float tail=smoothstep(.065,.362,x);
       float fold=smoothstep(.34,.75,luma);
       vec3 silk=mix(vec3(.326,.282,.56),vec3(.685,.600,.889),.215*point+.39*low+.216*fold+.135*tail);
       silk+=vec3(.108,.099,.143)*low;
       silk+=vec3(.038,.033,.059)*gleam+vec3(.078,.075,.105)*rim;
       silk*=1.-.154*occlusion;
       base=silk;
       float a=diffuseColor.a;
       diffuseColor.a=clamp(.466+.329*a-.154*low+.059*edge,.33,.96)*smoothstep(0.,.16,a);
       density=0.;
  `;
  C.Body=`
       float knee=1.-smoothstep(.83,.97,y);
       float sleeve=wsGate(.155,x,.027)*smoothstep(.928,1.006,y);
       float cut=wsGate(-.02,dotL,.098);
       vec3 skin=mix(vec3(.877,.664,.712),vec3(1.,.873,.876),cut);
       skin+=vec3(.008,.012,.016)*lit;

       float hem=wsGate(.792,y-.09*(x-.064),.006)*knee;
       skin-=vec3(.074,.14,.112)*max(hem,.81*occlusion);
       skin=mix(skin,vec3(.915,.756,.859),sleeve*.69);
       skin*=1.-.079*edge;
       skin+=vec3(.012,.021,.026)*front*(1.-hem);
       base=skin;
       outline=vec3(.405,.168,.264);
       density=.75;
       keep=smoothstep(1.299,1.355,y);
  `;
  C.Hands=`
       float litSkin=wsGate(-.055,dotL,.135);
       float pink=1.-smoothstep(.669,.854,src.g);
       vec3 hand=mix(vec3(.943,.753,.781),vec3(1.,.917,.905),litSkin);
       hand-=vec3(.004,.054,.038)*pink;
       hand+=vec3(.006,.018,.025)*lit;
       hand-=vec3(.045,.102,.072)*occlusion;
       base=mix(hand,vec3(.843,.520,.584),edge*.38);
       outline=vec3(.528,.236,.321);
       density=.742;
  `;
  C.Nails=`
       base=mix(vec3(.837,.407,.534),vec3(1.,.757,.783),broad);
       base+=vec3(.098,.147,.156)*lit;
       outline=vec3(.55,.216,.313);
       density=.46;
  `;
  C.Ears=`
       float fluff=smoothstep(.43,.70,luma);
       float red=smoothstep(.026,.146,src.r-src.g);
       vec3 violet=mix(vec3(.094,.062,.152),vec3(.155,.119,.211),broad);
       violet=mix(violet,mix(vec3(.351,.188,.321),vec3(.646,.374,.525),broad),red);
       vec3 whiteFur=mix(vec3(.690,.596,.803),vec3(.912,.863,.987),broad);
       base=mix(violet,whiteFur,fluff);
       base=mix(base,result,.44);
       base*=1.-.18*occlusion;
       density=.57;
  `;
  // Work in display space to control value separately from the pigment sampled from the atlas.
  const neutralFabric=`
      vec3 wt=vec3(.23,.63,.14);
      float value=dot(base,wt);
      float silverBits=smoothstep(.44,.86,luma);
      vec3 chroma=(src-vec3(luma));
      float factor=.76;
      // A dark cloth reflects the light, but it should not become a new colour.
      vec3 hint=clamp(chroma,vec3(-.055),vec3(.071));
      vec3 neutral=vec3(value)+factor*hint+.052*(base-vec3(value));
      neutral+=vec3(.006,.004,.002)*lit+vec3(.012,.012,.024)*rim;
      neutral=mix(neutral,vec3(value)+.75*chroma,silverBits);
      base=neutral;
      outline=vec3(.042,.033,.070);
  `;
  const pigments={};
  for(const m of ['Coat','Cuffs','ShortSkirt','WristReturn','Details','Shoes','Hosiery','Train'])pigments[m]=neutralFabric;
  pigments.Train+=`
     float lilac=smoothstep(.221,.349,luma)*(1.-smoothstep(.485,.749,luma));
     base=mix(base,vec3(value)+.786*chroma,lilac);
  `;
  pigments.Shoes+=`
     base+=vec3(.123,.12,.108)*spot*(1.-sole)+vec3(.025,.029,.041)*cap*(1.-sole);
  `;
  pigments.Chiffon=`
     vec3 wt=vec3(.23,.63,.14);
     float val=dot(base,wt);
     vec3 colorBias=mix(vec3(-.016,-.037,.067),vec3(-.004,-.048,.088),puff);
     base=vec3(val)+.585*(base-vec3(val))+.426*colorBias;
     diffuseColor.a*=.952;
  `;
  pigments.Lining=`
     vec3 wt=vec3(.23,.63,.14);
     float v=dot(base,wt);
     vec3 inkBias=vec3(-.009,-.038,.181);
     base=vec3(v+.016)+.68*inkBias+.24*(base-vec3(v));
  `;
  pigments.Lace=pigments.Ruffles=`
     vec3 wt=vec3(.23,.63,.14);
     float val=dot(base,wt);
     base=vec3(val)+.76*(base-vec3(val));
  `;
  pigments.Body=`
     base+=sleeve*vec3(.012,-.009,-.059);
  `;
  // For an authored base map only vary its value. Keep the depth test,
  // tapered outlines, light bands, rim light and translucent coverage.
  const valuePass={
    Coat:`
      float panel=wsGate(.75,dot(n,normalize(vec3(-.43,.31,.90))),.077);
      float roll=wsBand(1.178,1.358,.008,y+.21*(x-.111)+.073*p.z);
      exposure=.765+.152*broad+.083*panel+.069*lit+.076*wash;
      exposure+=.15*leftRim*roll+.53*rim;
      density=.93-.54*white;`,
    ShortSkirt:`
      float tuck=wsGate(.165,dotL+.074*sin(7.*atan(p.x,p.z-.072)),.054);
      float sheen=wsGate(.94,dot(n,normalize(vec3(-.355,.248,.92))),.028);
      float flash=wsBand(.913,.951,.006,y+.016*cos(8.*atan(p.x,p.z-.072))+.11*p.x);
      exposure=.74+.21*tuck+.09*lit+.16*sheen+.24*flash*sheen+.36*rim;
      density=.93-.56*white;`,
    Train:`
      float moon=wsGate(.73,dot(n,normalize(vec3(-.16,.66,.72))),.068);
      exposure=.766+.175*broad+.109*moon+.185*(1.-smoothstep(.159,.91,y))+.44*rim;
      density=.93-.51*white;`,
    Details:`
      float bow=wsBand(1.5,2.5,.12,wsTag);
      float flash=wsGate(.917,dot(n,normalize(vec3(-.12,.37,.934))),.035);
      exposure=.80+.18*broad+.24*flash*bow+.21*rim;
      keep=1.-step(.5,wsTag);
      density=.88;`,
    Cuffs:'exposure=.74+.24*wsGate(.462,dotL,.104)+.13*lit+.40*rim;density=.78;',
    Hosiery:`
      float knee=wsBell((y-.552)/.057);
      float shine=wsGate(.943,dot(n,normalize(vec3(-.525,.06,.87))),.023);
      exposure=.81+.16*wsGate(.15,dotL,.052)+.09*knee+.19*shine+.24*rim;
      exposure*=1.-.22*step(.5,wsTag);`,
    Shoes:`
      float sole=1.-smoothstep(.038,.052,y);
      float spot=wsGate(.961,dot(n,normalize(vec3(-.352,.625,.72))),.011);
      float strip=wsBand(.724,.810,.017,dot(n,normalize(vec3(.41,.84,.36))));
      exposure=.81+.16*broad+.21*lit+.54*rim;
      specular=(.32*spot+.082*strip)*(1.-sole)+.073*wsBand(.035,.039,.0018,y)*sole*front;
      keep=max(step(.122,src.b-src.r),smoothstep(.083,.27,src.r-src.b));`,
    Chiffon:`
      float puff=wsBand(.984,1.156,.037,y);
      float sideLight=wsGate(.885,dot(n,normalize(vec3(-.44,.48,.786))),.066);
      exposure=.802+.107*wsGate(.373,dotL,.194)+.09*puff+.089*sideLight+.108*rim;
      float coverage=diffuseColor.a;
      diffuseColor.a=.952*clamp(.327+.241*min(1.,1.38*coverage)+.175*edge+.084*(1.-puff),.34,.79)*smoothstep(0.,.10,coverage);
      density=0.;`,
    Lace:'exposure=.755+.199*broad+.09*lit; diffuseColor.a*=.955;density=0.;',
    Ruffles:'exposure=.784+.189*broad+.087*lit; diffuseColor.a=min(1.,diffuseColor.a*1.05);density=0.;',
    Lining:`
      float low=1.-smoothstep(.135,.796,y);
      float point=wsGate(.13,dotL,.205);
      exposure=.773+.157*point+.087*low+.079*rim;
      float a=diffuseColor.a;
      diffuseColor.a=clamp(.466+.329*a-.154*low+.059*edge,.33,.96)*smoothstep(0.,.16,a);
      density=0.;`,
    Body:`
      float hem=wsGate(.792,y-.09*(x-.064),.006)*(1.-smoothstep(.83,.97,y));
      exposure=(.90+.10*wsGate(-.02,dotL,.098))*(1.-.109*hem);
      density=.75;`,
    Hands:'exposure=.90+.1*wsGate(-.055,dotL,.135);density=.74;',
    Nails:'exposure=.88+.12*broad; density=.46;',
    Ears:'exposure=.91+.09*broad+.025*lit;density=.57;'
  };
  valuePass.WristReturn=valuePass.Cuffs;
  if(actor.sewnOutfit){
    for(const name of ['Inner41','Neckband41','ElbowJoin','ElbowFacing']){
      C[name]=C.Coat;
      valuePass[name]=name==='ElbowFacing'?valuePass.Lace:
        'exposure=.80+.16*broad+.09*lit+.18*rim;density=.72;';
    }
    // Keep the lavender dye on the gathered folds without making the wrist opaque.
    valuePass.Chiffon+=`
      float ridge=wsGate(.67,facing,.13);
      exposure+=.053*ridge-.090*(1.-ridge);
      diffuseColor.a=min(.77,diffuseColor.a*(1.08+.09*(1.-ridge)));`;
    valuePass.Lace+='diffuseColor.a=1.;';
    valuePass.Ruffles+='diffuseColor.a=1.;';
  }
  function fromMaterial(name){
    if(!valuePass[name])throw Error('缺少材质明暗分层 '+name);
    const skin=['Hands','Body','Nails'].includes(name);
    const cloth=['Coat','Details','Cuffs','ShortSkirt','Train','WristReturn','Hosiery','Shoes'].includes(name);
    return `
      float exposure=1.,specular=0.;
      float wash=wsGate(.882,dot(n,normalize(vec3(-.33,.328,.892))),.045);
      ${valuePass[name]}
      float shade=mix(exposure,1.,${cloth?'white*.72':'0.'});
      shade*=1.-${cloth?'.31':'.15'}*occlusion-${cloth?'.16':'.07'}*edge;
      base=src*shade+specular;
      #ifdef NX_SHOE_FINISH
        base=mix(base,result*(1.-.24*occlusion),nxLeather);
        // At grazing angles the instep recedes by centimetres in a few
        // pixels. Keep the real welt and strap contours on either side.
        float vamp=smoothstep(.155,.163,p.z)*(1.-smoothstep(.197,.203,p.z));
        line*=1.-nxLeather*vamp*smoothstep(.88,.97,n.y);
      #endif
      outline=src*${skin?'.55':'.23'};
    `;
  }
  for(const [name,program] of Object.entries(C)){
    const mesh=actor.parts[name];
    if(!mesh)continue;
    const tag=name==='Coat'?'nxCapePanel':name==='Details'||name==='Hosiery'?'nxTrim':'0.';
    augment(mesh,sh=>{
      Object.assign(sh.uniforms,U);
      const anchor='#include <begin_vertex>',end='#include <opaque_fragment>';
      if(!sh.vertexShader.includes(anchor)||!sh.fragmentShader.includes(end))
        throw Error('服饰缺少着色入口 '+name);
      sh.vertexShader=vary+sh.vertexShader.replace(anchor,anchor+'\nwsBind=position;wsTag='+tag+';\n');
      const tones=actor.data?.blenderColor?fromMaterial(name)
        :program+(pigments[name]?'\n{\n'+pigments[name]+'\n}\n':'');
      const fold=fit?.cloth(name)??'';
      sh.fragmentShader=common+sh.fragmentShader.replace(end,lighting+tones+fold+finish+end);
    });
  }
  return {
    depth:{uniforms:U,glsl:depthGLSL},
    draw(stage,paint){
      const {renderer,camera}=stage;
      const old=renderer.getRenderTarget(),clear=renderer.autoClear;
      if(old)size.set(old.width,old.height);
      else renderer.getDrawingBufferSize(size);
      surface.setSize(size.x,size.y);
      // Projection scales convert a millimetre in view space to a UV offset.
      const e=camera.projectionMatrix.elements;
      U.wsSc.value.set(.0005*e[0],.0005*e[5]);
      U.wsRange.value.set(camera.near,camera.far,camera.isOrthographicCamera?1:0);
      try{
        renderer.setRenderTarget(surface);
        renderer.autoClear=true;
        paint(stage);
        renderer.setRenderTarget(old);
        renderer.autoClear=clear;
        U.wsTex.value=surface.depthTexture;
        U.wsEnable.value=true;
        return paint(stage);
      }finally{
        U.wsTex.value=null;
        U.wsEnable.value=false;
        renderer.autoClear=clear;
        renderer.setRenderTarget(old);
      }
    },
    dispose(){surface.dispose()}
  }
}
