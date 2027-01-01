import {Vector3} from 'three';

// The Gold02 portrait look works on the existing strands and expression meshes.
// Coordinates are millimetres in the head's bind space, after morphs, before skinning.
// The view axis comes from the same head transform as the native portrait and glints.
const prelude=`
  uniform bool nxInkEnabled;
  uniform bool nxInkKeepFeatures;
  uniform bool nxSkipInkFace,nxSkipInkHair;
  uniform vec3 nxInkShapeView;
  uniform vec3 nxInkColorView;
  uniform vec3 nxInkExpression;
  float nxInkZone(float x,float l,float a,float b,float r){
    return smoothstep(l,a,x)*(1.-smoothstep(b,r,x));
  }
`;

const locks=`
if(nxInkEnabled && !nxSkipInkHair) {
  vec3 p=transformed*1000.;
  float x=abs(p.x), s=sign(p.x);
  float side=smoothstep(.20,.91,s*nxInkShapeView.x);
  float lift=smoothstep(.14,.82,-nxInkShapeView.y);
  float nod=smoothstep(.14,.67,nxInkShapeView.y);
  float sideLock=nxInkZone(x,28.,46.,93.,131.)*nxInkZone(p.y,1394.,1416.,1498.,1546.)*smoothstep(45.,90.,p.z);
  float eyeHeight=nxInkZone(p.y,1434.,1460.,1498.,1530.);
  float tip=1.-smoothstep(1423.,1463.,p.y);
  float curve=(1.-smoothstep(46.,79.,x));
  float swoop=sin(3.14159265*smoothstep(43.,88.,x));

  float sweep=sideLock*(.84+.16*eyeHeight);
  // Comb the near temple backwards, keeping the roots still.
  p.x+=s*sweep*(8.3*side+lift*(9.2+5.*tip+3.5*eyeHeight)+3.4*nod);
  p.z-=sweep*(side*(5.8+10.5*eyeHeight)+lift*(3.+3.*tip+8.*swoop-3.5*curve));
  p.y+=sweep*(side*(2.*tip+.8)-lift*(5.8-5.*tip+3.*swoop));
  // Bend the small ends back into a curve. Narrow the fringe over the pupils.
  float point=(1.-smoothstep(44.,66.,x))*sideLock*min(1.,1.35*side+1.3*lift+.35*nod);
  p.y+=point*(2.4+.95*side+3.9*lift);
  p.x-=s*point*(3.+3.*side+1.65*lift);
  float fringe=nxInkZone(x,4.,19.,55.,87.)*nxInkZone(p.y,1476.,1493.,1512.,1554.)*smoothstep(106.,126.,p.z);
  p.y+=fringe*(side*5.25+nod*5.8+lift*4.3);
  p.x-=s*fringe*(2.4*side+1.9*nod);
  transformed=p*.001;
}
`;

export {prelude as strandPrelude, locks as strandLocks};

const pinBend=`
if(nxInkEnabled && position.y>1.425 && position.x>.065){
  // Carry the far-side pendant around the temple as its anchor turns from view.
  float a=.335*smoothstep(.34,.895,-nxInkShapeView.x)+.097*smoothstep(.37,.89,nxInkShapeView.x);
  vec2 d=transformed.xz-vec2(0.,.023);
  transformed.xz=vec2(d.x*cos(a)+d.y*sin(a),d.y*cos(a)-d.x*sin(a))+vec2(0.,.023);
}
`;

const eyeDeform=`
if(nxInkEnabled && !nxInkKeepFeatures && !nxSkipInkFace) {
  vec3 p=1000.*transformed;
  float x=abs(p.x),s=sign(p.x);
  float turn=smoothstep(.28,.90,abs(nxInkShapeView.x));
  float close=smoothstep(.25,.97,nxInkExpression.x);
  float bed=nxInkZone(x,3.,20.,67.,86.)*nxInkZone(p.y,1454.,1475.,1499.,1524.)*smoothstep(41.,70.,p.z);
  float lift=smoothstep(.22,.83,-nxInkShapeView.y);
  float high=smoothstep(.19,.61,nxInkShapeView.y);
  float far=1.-smoothstep(-.1,.32,s*nxInkShapeView.x);
  // The socket, eyeball, lids and lashes travel as a group.
  float raise=(p.y-1485.8)*(.111+.121*turn-.075*high-.084*lift)*(1.-close);
  float lower=-smoothstep(39.,74.,x)*(3.2+turn*1.1);
  p.y+=bed*(raise+lower+.65+lift*1.8);
  p.x-=bed*s*(.96*smoothstep(35.,71.,x)+.8*turn*(1.-far));
  transformed=.001*p;
}
`;

const lipDeform=`
if(nxInkEnabled && !nxInkKeepFeatures && !nxSkipInkFace) {
  vec3 p=1000.*transformed;
  float x=abs(p.x);
  float reserve=1.-smoothstep(.12,.42,nxInkExpression.y);
  float closed=1.-smoothstep(.045,.22,nxInkExpression.z);
  float cool=smoothstep(.18,.47,nxInkShapeView.y)*reserve*closed;
  float up=smoothstep(.29,.77,-nxInkShapeView.y)*reserve*closed;
  float lips=nxInkZone(p.y,1416.,1427.,1441.,1453.)*(1.-smoothstep(14.,31.,x))*smoothstep(80.,106.,p.z);
  p.x*=1.-.49*lips*cool;
  p.y-=lips*(.62*cool+.71*up)*smoothstep(1.,14.,x);
  p.z-=lips*(.36*cool+.64*up)*smoothstep(4.,15.,x);
  transformed=.001*p;
}
`;

const dye=`
if(nxInkEnabled) {
  vec3 ink=outgoingLight;
  float end=1.-smoothstep(-156.,-62.,nxHair.z);
  float gleam=smoothstep(.045,.112,ink.r);
  vec3 night=ink*vec3(.87,.88,.98);
  night=mix(night,vec3(.063,.053,.100)+ink*.17,.18*gleam);
  night+=vec3(.009,.002,.013)*gleam;
  night*=mix(vec3(1.),vec3(.60,.65,.88),end);
  float border=1.-smoothstep(.03,.29,abs(dot(normal,normalize(vViewPosition))));
  night*=1.-.24*border;
  night+=vec3(.006,.011,.034)*end*smoothstep(.07,.24,ink.b);
  outgoingLight=night;
}
`;

const irises=`
if(nxInkEnabled && !nxInkKeepFeatures) {
  vec3 c=outgoingLight;
  float ruby=smoothstep(.019,.18,c.r-c.g)*smoothstep(.01,.14,c.r-c.b);
  float top=smoothstep(1479.,1496.,nxPortraitPoint.y);
  vec3 tint=c*vec3(1.11,.50,.68)+vec3(.031,.001,.026)*smoothstep(.02,.28,c.r);
  tint*=mix(vec3(1.,.97,1.),vec3(.36,.36,.66),top);
  float light=smoothstep(.27,.74,min(c.r,min(c.g,c.b)));
  vec3 whites=mix(c*vec3(.95,.93,1.),vec3(1.,.985,1.),.48*light);
  outgoingLight=mix(whites,tint,ruby);
}
`;

const faceInk=`
if(nxInkEnabled){
  vec3 p=nxPortraitPoint;
  float x=abs(p.x);
  float up=smoothstep(.13,.81,-nxInkColorView.y);
  float down=smoothstep(.11,.52,nxInkColorView.y);
  float front=1.-smoothstep(.16,.75,abs(nxInkColorView.x));
  float upper=smoothstep(1478.,1544.,p.y+.20*x);
  vec3 c=outgoingLight;
  float skin=smoothstep(.34,.82,c.r);
  float blush=1.-smoothstep(.03,1.,length((vec2(x,p.y)-vec2(53.,1463.))/vec2(35.,23.)));
  vec3 rose=vec3(.998,.841,.873)*(.30+.68*min(1.,c.r));
  vec3 paper=mix(c,rose,.54)*vec3(1.,1.-.129*blush,1.013-.058*blush);
  paper*=mix(vec3(1.),vec3(.876,.812,.88),upper);
  paper*=mix(vec3(1.),vec3(.78,.75,.838),.87*max(up,down));
  paper*=mix(vec3(1.),vec3(.84,.76,.82),down*smoothstep(1467.,1502.,p.y));
  c=mix(c,paper,skin);
  // A cheek-to-neck shadow on the model, following head coordinates, not the screen.
  float under=(1.-smoothstep(1416.,1448.,p.y))*smoothstep(1340.,1371.,p.y);
  float arc=p.z+.614*(sqrt(p.x*p.x+68.)-8.246)+.21*(p.y-1409.);
  float depth=1.-smoothstep(77.4,81.4,arc);
  float jawShadow=depth*under;
  vec3 inkShadow=vec3(.524,.291,.356)*mix(.86,1.,smoothstep(1365.,1419.,p.y));
  float chin=smoothstep(1350.,1388.,p.y)*(1.-smoothstep(1412.,1444.,p.y))*(1.-smoothstep(55.,78.,x));
  c=mix(c,vec3(.837,.693,.757),up*front*chin*.64);
  c=mix(c,inkShadow,jawShadow*(.50+.50*up)*front);
  // Let the bridge recede to a short tone in low-angle poses.
  float tip=(1.-smoothstep(15.,23.,x))*smoothstep(103.,116.,p.z)*nxInkZone(p.y,1443.,1450.,1475.,1485.);
  vec3 nose=mix(vec3(.982,.843,.868),vec3(.823,.684,.761),up);
  float mark=exp(-pow(x/.83,2.)-pow(abs(p.y-1459.)/2.3,2.));
  c=mix(c,nose*(1.-.28*mark),front*smoothstep(.22,.57,-nxInkColorView.y)*tip);
  float lip=(1.-smoothstep(12.,22.,x))*nxInkZone(p.y,1425.,1431.,1443.,1448.)*smoothstep(94.,111.,p.z);
  float line=max(1.-smoothstep(.40,.89,outgoingLight.r), smoothstep(.25,.59,outgoingLight.r-outgoingLight.g));
  c=mix(c,c*vec3(.41,.50,.65),lip*line*.74);
  float quiet=smoothstep(.21,.454,nxInkColorView.y)*front*(1.-smoothstep(.06,.25,nxInkExpression.y))*(1.-smoothstep(.05,.21,nxInkExpression.z));
  float soften=nxInkZone(p.y,1418.,1425.,1446.,1450.)*(1.-smoothstep(14.,22.,x))*smoothstep(71.,89.,p.z);
  vec3 quietTone=vec3(.868,.713,.780);
  vec3 lipUp=vec3(0.,1.,0.)-nxInkColorView.y*nxInkColorView;
  lipUp/=max(length(lipUp),.0001);
  float pen=dot(lipUp,p-vec3(0.,1437.85,120.45))+.09*cos(x*.63);
  float stroke=1.-smoothstep(.12,.79,abs(pen));
  stroke*=(1.-smoothstep(3.6,6.1,x))*smoothstep(115.,119.,p.z);
  c=mix(c,mix(quietTone,vec3(.125,.053,.121),stroke*.9),soften*quiet);

  outgoingLight=c;
}
`;

const lipInk=`
if(nxInkEnabled){
  float quiet=smoothstep(.21,.454,nxInkColorView.y)*(1.-smoothstep(.16,.75,abs(nxInkColorView.x)))*
     (1.-smoothstep(.06,.25,nxInkExpression.y))*(1.-smoothstep(.05,.21,nxInkExpression.z));
  outgoingLight=mix(outgoingLight*vec3(.82,.77,.90),vec3(.868,.713,.780),quiet);
}
`;
const parts={
  Hair:[locks,dye],
  Details:[pinBend,''],
  HairMoon45:[pinBend,''],
  HairClip45:[pinBend,''],
  HairChain45:[pinBend,''],
  Face:[eyeDeform+lipDeform,faceInk],
  Lids:[eyeDeform,'if(nxInkEnabled)outgoingLight*=vec3(.76,.62,.80);'],
  Eyes:[eyeDeform,irises],
  Mouth:[lipDeform,lipInk]
};

// Retain the same head-space shadow and pose response, without assigning
// a second complexion, blush, hair dye or eye tint to an authored material.
const baseInk={
  Face:`if(nxInkEnabled){
    vec3 p=nxPortraitPoint;
    float upper=smoothstep(1478.,1544.,p.y+.20*abs(p.x));
    float under=(1.-smoothstep(1416.,1448.,p.y))*smoothstep(1340.,1371.,p.y);
    float arc=p.z+.614*(sqrt(p.x*p.x+68.)-8.246)+.21*(p.y-1409.);
    float jaw=(1.-smoothstep(77.4,81.4,arc))*under;
    float angle=smoothstep(.13,.81,-nxInkColorView.y)+smoothstep(.11,.52,nxInkColorView.y);
    outgoingLight=diffuseColor.rgb*(1.-.14*upper)*(1.-.16*jaw)*(1.-.14*angle);
  }`,
  Eyes:'outgoingLight=diffuseColor.rgb;',
  Lids:'outgoingLight=diffuseColor.rgb;',
  Mouth:'outgoingLight=diffuseColor.rgb;',
  Hair:'outgoingLight=diffuseColor.rgb;'
};

export function animePortrait(actor,eye,inputs,augment,keepFeatures){
  const enabled={value:false},expression={value:new Vector3()},headView={value:eye};
  const shape=inputs['face-shape'],color=inputs['face-color'];
  for(const [name,[vertex,fragment]] of Object.entries(parts)){
    const mesh=actor.parts[name];
    if(!mesh)continue;
    // A face diagnostic can hold its own input without freezing the hair or pendant.
    const hair=name==='Hair'||vertex===pinBend;
    augment(mesh,shader=>{
      Object.assign(shader.uniforms,{
        nxInkEnabled:enabled,nxInkKeepFeatures:keepFeatures,nxInkExpression:expression,
        nxSkipInkFace:inputs.skipFaceShape??{value:false},nxSkipInkHair:inputs.skipHairShape??{value:false},
        nxInkShapeView:hair?headView:(shape??headView),nxInkColorView:color??headView
      });
      const morph='#include <morphtarget_vertex>',output='#include <opaque_fragment>';
      if(!shader.vertexShader.includes(morph)||!shader.fragmentShader.includes(output))
        throw Error('二次元风格缺少材质着色入口 '+name);
      // Older heads do not install portrait.mjs. Use the same post-morph point there.
      const ownPoint=!shape&&(name==='Face'||name==='Eyes');
      const declarations=prelude+(ownPoint?'varying vec3 nxPortraitPoint;\n':'');
      const point=ownPoint?'nxPortraitPoint=1000.*transformed;\n':'';
      shader.vertexShader=declarations+shader.vertexShader.replace(morph,morph+'\n'+vertex+point+'\n// nxInkAfterLocks\n');
      const baked=actor.data?.atelier?.hair && name==='Hair';
      const pigment=baked?`
        float nxContour=1.-smoothstep(.02,.30,abs(dot(normal,geometryViewDir)));
        outgoingLight=diffuseColor.rgb*(1.-.16*nxContour);
      `:actor.data?.blenderColor?(baseInk[name]??''):fragment;
      // Activating another column must not leave the baked diffuse override on standard.
      const paint=(baked||actor.data?.blenderColor)?'if(nxInkEnabled){\n'+pigment+'\n}':pigment;
      shader.fragmentShader=declarations+shader.fragmentShader.replace(output,paint+'\n'+output);
    });
  }
  // Style is per draw. Keep collision feedback, simulation-only frames and the
  // other column of a comparison on the unmodified vertex path.
  return ({renderer,scene,camera})=>{
    const face=actor.face;
    expression.value.set(((face?.Blink_L??0)+(face?.Blink_R??0))*.5,face?.Smile??0,face?.Jaw_Open??0);
    enabled.value=true;
    try{return renderer.render(scene,camera)}
    finally{enabled.value=false}
  }
}
