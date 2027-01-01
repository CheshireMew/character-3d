import {CanvasTexture,NoColorSpace} from 'three';

// One reflection in bind space. Each section follows a lock, with the
// narrow breaks at partings. Keep the surrounding paint completely clear.
function crown(){
  const c=document.createElement('canvas');
  c.width=1536;c.height=768;
  const ctx=c.getContext('2d');
  ctx.fillStyle='#000';ctx.fillRect(0,0,c.width,c.height);
  ctx.translate(c.width/2,c.height/2);ctx.scale(6,-6);
  ctx.fillStyle='#fff';
  const locks=[
    'M-64 24 Q-60 16 -56 19 L-53 25 Q-54 18 -59 11 L-58 15Z',
    'M-49 25 C-50 11 -42 6 -35 15 L-39 7 Q-41 3 -39 0 Q-44 6 -48 3 L-47 9 L-51 7Z',
    'M-32 13 Q-32 1 -27 3 Q-24 4 -23 9 Q-25 2 -23 -7 Q-27 -1 -31 -3 Q-32 2 -35 -2Z',
    'M-21 9 Q-21 1 -18 2 L-18 -6 Q-22 -2 -21 9Z',
    'M-16 10 C-13 -2 -9 1 -7 1 Q-4 -4 2 0 C8 0 10 5 12 11 Q11 5 11 -7 C6 -5 4 -11 -2 -12 Q-6 -9 -11 -8 L-13 -11 Z',
    'M15 7 Q17 1 21 3 Q27 2 28 14 Q28 5 31 -2 Q25 2 21 -4 L20 -2 L16 -7Z',
    'M31 16 Q35 7 38 9 Q42 10 41 18 L47 4 Q40 8 36 0Z',
    'M49 24 Q54 13 56 18 Q59 15 59 25 L64 13 L61 16 Q61 12 56 10Z'
  ];
  for(const path of locks)ctx.fill(new Path2D(path));
  const mask=new CanvasTexture(c);
  mask.colorSpace=NoColorSpace;
  mask.name='Nyxie / cel glints';
  return mask;
}

// Both surfaces use the same display-space charcoal. Only the ear fur
// uses the original atlas strokes to decide where that colour is lighter.
const charcoal=`
  vec3 nxCharcoal(float light){
    return mix(vec3(.121,.113,.144),vec3(.207,.196,.241),light);
  }
`;

const shading=fit=>`
  ${charcoal}
  varying vec3 nxHairPlane;
  uniform sampler2D nxCelMask;
  uniform bool nxCel;
  // Look for a step behind the visible lock. Opposite taps cancel the
  // slope of a continuous curved surface, so broad planes stay unlined.
  float nxLockEdge(vec2 uv,float z,vec2 d){
    vec2 h=vec2(d.x,0.),v=vec2(0.,d.y);
    float ax=wsZ(uv+h)+wsZ(uv-h)-2.*z;
    float ay=wsZ(uv+v)+wsZ(uv-v)-2.*z;
    return smoothstep(.00135,.0055,max(ax,ay));
  }
  vec3 nxLockColour(vec3 p,vec3 raw,vec3 original,float facing,float z,vec3 viewDir){
    float x=abs(p.x);
    float front=smoothstep(66.,112.,p.z);
    float fringe=front*(1.-smoothstep(52.,87.,x))*(1.-smoothstep(1510.,1552.,p.y));
    // The painted blue pigment follows the actual locks. Bring the gradient
    // up further on those strands, keeping the short face-framing wisps dark.
    float pigment=max(0.,raw.b-raw.r);
    float lockBlue=smoothstep(.004,.028,pigment);
    float ends=smoothstep(.006,.167,pigment);
    float blue=(1.-smoothstep(1404.+27.*lockBlue,1461.+35.*lockBlue,p.y))
      *(1.-.83*fringe);
    vec3 tip=mix(vec3(.146,.176,.310),vec3(.351,.419,.667),sqrt(ends));
    tip+=vec3(.043,.055,.076)*lockBlue;
    tip=mix(tip,wsSRGB(original),.24);

    float arch=smoothstep(1540.,1614.,p.y)*(1.-smoothstep(1618.,1655.,p.y));
    float light=smoothstep(.004,.021,raw.r);
    float turning=smoothstep(.06,.86,facing);
    vec3 body=nxCharcoal(light);
    float crown=smoothstep(1575.,1620.,p.y);
    float crest=smoothstep(1616.,1641.,p.y)*(1.-smoothstep(1642.,1660.,p.y));
    float side=smoothstep(58.,120.,x)*(1.-smoothstep(1500.,1570.,p.y));
    // Shape broad turning planes and the root shadow without baking in
    // the little reflected marks of the underlying realistic material.
    body+=.034*turning-.017+.019*arch-.016*crest-.012*side;
    body+=.012*smoothstep(.021,.041,raw.r)*(1.-crown)*(1.-arch);
    body+=vec3(.081,.036,.032)*fringe*smoothstep(.006,.034,raw.r);
    // The fringe projects beyond the side locks. Measure how far each
    // surface sits above its neighbours, relative to the head in bind space.
    vec3 radial=vec3(1.045*p.x,1.025*max(0.,p.y-1535.),p.z);
    float forelock=front*(1.-smoothstep(11.,71.,x));
    float relief=length(radial)-mix(136.,148.,forelock);
    float layer=smoothstep(-6.,13.,relief);
    vec3 plane=normalize(nxHairPlane);
    float wrap=dot(plane,normalize(radial));
    float roll=smoothstep(.12,.88,wrap);
    float key=smoothstep(.15,.82,dot(plane,normalize(vec3(-.46,.64,.63))));
    float weight=(1.-smoothstep(1651.,1682.,p.y))*(1.-.65*fringe);
    // Cooler darks behind the locks, warm charcoal across the exposed planes.
    vec3 tint=mix(vec3(-.066,-.060,-.039),vec3(.046,.045,.052),layer);
    tint+=vec3(.063,.059,.057)*(roll-.55)+vec3(.047,.037,.029)*(key-.34);
    float cap=smoothstep(1550.,1600.,p.y);
    // Brighten the individual exposed planes, leaving the roots and the
    // occluded layer deep enough to keep a parting at full-figure scale.
    body+=(tint*.91-.010-cap*.012)*weight;
    body+=vec3(.019,.020,.023)*layer*(.22+.78*roll)*weight*(1.-.72*cap);
    // Broaden the contact shade on the lower lock. Sample only occluders
    // in front of it; the steep turn of the head alone should not cast a stripe.
    vec2 uv=gl_FragCoord.xy/wsSize;
    vec2 mm=wsSc/(wsRange.z>.5?1.:z);
    vec2 ray=mm*vec2(-.58,.82);
    float overlap=.40*smoothstep(.0028,.011,z-wsZ(uv+ray*2.4))
                 +.30*smoothstep(.0045,.014,z-wsZ(uv+ray*4.3))
                 +.18*smoothstep(.006,.017,z-wsZ(uv+ray*6.1))
                 +.12*smoothstep(.005,.015,z-wsZ(uv+mm*vec2(.8,3.8)));
    body*=1.-vec3(.31,.30,.245)*overlap;
    tip*=.84+.22*roll-.18*overlap+.035*layer;
    vec3 tone=mix(body,tip,blue);
    vec3 ink=mix(vec3(.065,.058,.084),vec3(.054,.072,.150)+vec3(.058,.078,.153)*ends,blue);
    // Only one soft-edged cel accent. No second reflection or scattered pin lights.
    vec2 at=vec2(p.x,p.y-1593.);
    at.y-=4.5*viewDir.y+2.4*viewDir.x*clamp(p.x/48.,-1.,1.);
    float visible=smoothstep(61.,102.,abs(p.z))*smoothstep(.10,.57,facing);
    ${fit?fit.glint+' else':''}{
      vec2 maskUV=at/vec2(256.,128.)+.5;
      float paint=texture2D(nxCelMask,maskUV,1.65).r;
      float falloff=1.-.72*smoothstep(24.,73.,x);
      float sweep=exp(-pow(abs(at.y-.004*x*x)/15.,2.));
      float band=paint*visible*falloff*(.68+.32*sweep);
      tone=mix(tone,vec3(.382,.350,.451),band);
    }
    float px=mm.y*wsSize.y;
    float width=clamp(px*.52,.78,3.4);
    float mainEdge=nxLockEdge(uv,z,max(vec2(1.),vec2(width*.66))/wsSize);
    float feather=nxLockEdge(uv,z,vec2(width*1.26)/wsSize);
    float line=.67*mainEdge+.33*feather;
    vec2 shadeStep=vec2(1.,2.)*clamp(px*.57,.65,2.8)/wsSize;
    float underlap=smoothstep(.003,.017,z-wsZ(uv+shadeStep));
    tone*=1.-mix(.13,.24,blue)*underlap;
    float taper=1.-smoothstep(.04,.205,facing);
    float strength=mix(.61,.97,smoothstep(.47,1.8,px));
    strength*=1.-.24*smoothstep(75.,138.,x);
    return wsLinear(mix(tone,ink,clamp(line+.41*taper,0.,1.)*strength));
  }
`;

export function celHair(hair,ears,depth,augment,fit){
  const enabled={value:false};
  const mask=crown();
  augment(hair,s=>{
    Object.assign(s.uniforms,depth.uniforms,{nxCel:enabled,nxCelMask:{value:mask}});
    // Keep the colour attached to each lock through the motion of the head.
    const bind='#include <beginnormal_vertex>';
    s.vertexShader='varying vec3 nxHairPlane;\n'+s.vertexShader.replace(bind,bind+'\nnxHairPlane=normal;');
    const output='#include <opaque_fragment>';
    s.fragmentShader=depth.glsl+shading(fit)+s.fragmentShader.replace(output,`
      if(nxCel && wsEnable){
        float faceOn=abs(dot(normal,geometryViewDir));
        vec3 cel=nxLockColour(nxPagePoint,diffuseColor.rgb,outgoingLight,faceOn,vViewPosition.z,nxPageView);
        outgoingLight=mix(cel,outgoingLight,smoothstep(.21,.45,diffuseColor.r));
      }
      ${output}
    `);
  });
  augment(ears,s=>{
    s.uniforms.nxCel=enabled;
    const output='#include <opaque_fragment>';
    s.fragmentShader=charcoal+'uniform bool nxCel;\n'+s.fragmentShader.replace(output,`
      if(nxCel && wsEnable){
        // Classify the pigment before shadows, so folded ears keep their pink
        // interior and white tufts. The shaded value still carries the outline.
        vec3 pigment=wsSRGB(diffuseColor.rgb);
        vec3 weight=vec3(.23,.63,.14);
        float outer=(1.-smoothstep(.31,.45,dot(pigment,weight)))
                   *(1.-smoothstep(.043,.085,pigment.r-pigment.g));
        float value=dot(wsSRGB(outgoingLight),weight);
        vec3 fur=nxCharcoal(smoothstep(.033,.139,value));
        fur+=vec3(.075,.067,.084)*smoothstep(.068,.258,value);
        fur=mix(vec3(.075,.069,.094),fur,smoothstep(.023,.087,value));
        outgoingLight=mix(outgoingLight,wsLinear(fur),outer);
      }
      ${output}
    `);
  });
  return {enabled,dispose(){mask.dispose()}};
}
