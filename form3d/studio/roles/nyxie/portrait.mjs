// Nyxie's fitted head, millimetres in the GLB bind space. Only the lower
// face and mouth receive view-dependent shaping, after expression morphs.
// Eyes and lids keep their rigged positions at every viewing angle.
const shape=`
uniform bool nxKeepFeatures;
uniform bool nxSkipContour;
uniform vec3 nxShapeView;
vec3 nxPortrait(vec3 vertex) {
  if(nxKeepFeatures||nxSkipContour)return vertex;
  vec3 p=1000.*vertex;
  vec3 v=nxShapeView;
  float front=smoothstep(-.54,-.08,v.z);
  float yaw=front*smoothstep(.12,.76,abs(v.x));
  float pitch=smoothstep(.09,.46,v.z)*smoothstep(.04,.43,abs(v.y));
  float profile=front*smoothstep(.53,.995,abs(v.x));
  float skin=smoothstep(57.,91.,p.z);
  if (skin<=0. || yaw+pitch<=0.) return vertex;
  float x=abs(p.x);
  float side=sign(v.x);
  float turn=smoothstep(.12,.49,abs(v.x));
  vec3 right=vec3(v.z,0.,-v.x)/max(.001,length(v.xz));
  float threeQuarter=yaw*smoothstep(.39,.73,v.z);
  // Keep the original cheek silhouette. Taper the chin lift from the
  // centre and keep the lip offset off the jaw even when the mouth opens.
  float chin=(1.-smoothstep(0.,36.,x))*(1.-smoothstep(1406.,1432.,p.y));
  float mouth=(1.-smoothstep(15.,37.,x))*smoothstep(1410.,1432.,p.y)
             *(1.-smoothstep(1447.,1460.,p.y))*smoothstep(1.417,1.428,position.y);
  float tip=smoothstep(122.,142.,p.z)*(1.-smoothstep(3.,18.,abs(p.y-1465.)));
  float lipX=dot(right,p-vec3(0.,1439.,128.));
  float across=yaw*side*(1.15*tip+.85*chin);
  across+=mouth*(side*(3.2*threeQuarter+.75*profile)-.135*threeQuarter*lipX);
  across+=side*profile*(1.6*tip-3.3*chin);
  float up=min(1.,yaw+.76*pitch)*mix(1.65,3.95,turn)*chin;
  up+=yaw*(2.8*tip+.8*mouth);
  up+=pitch*sign(v.y)*.85*mouth;
  // The inverted contour shell on the bridge and upper lip can draw
  // a second silhouette over the far cheek. Thin just that strip while
  // the cheek is still behind it, restoring the outline at full profile.
  #ifdef NX_FACE_CONTOUR
  if (normal.z<0. && uv.x>.34 && uv.x<.43 && uv.y>.275 && uv.y<.366) {
    float nose=smoothstep(1452.,1462.,p.y);
    float crease=smoothstep(.31,.42,v.z-.14*nose)*smoothstep(.38,.69,abs(v.x));
    float strip=(1.-smoothstep(12.,24.,x))*smoothstep(108.,123.,p.z);
    vertex+=.00082*normal*crease*strip;
  }
  #endif
  // Move along the local screen horizontal, keeping the original depth.
  return vertex+.001*skin*(across*right+vec3(0.,up,0.));
}
`;

// Keep the artist's painted highlights. A restrained diffuse fill makes
// the eye whites, lash edges and lip interior less sensitive to the key light.
const colour={
  Eyes:`
    float paper=smoothstep(.18,.56,diffuseColor.g);
    vec3 paint=diffuseColor.rgb*vec3(1.42,1.39,1.44);
    paint=mix(paint,min(vec3(1.),paint*vec3(.89,.91,.91)),paper);
    outgoingLight=mix(outgoingLight,paint,.58-.13*paper);
    // Keep the iris readable when it gets narrow. Preserve its painted
    // catchlight and its original movement relative to the eyelid.
    float iris=smoothstep(.02,.22,diffuseColor.r-diffuseColor.g);
    float light=1.-smoothstep(1477.,1495.,nxPortraitPoint.y);
    float shade=smoothstep(1488.,1502.,nxPortraitPoint.y)*(1.-paper);
    vec3 tint=outgoingLight*mix(vec3(1.),vec3(.68,.69,.90),shade);
    tint+=light*iris*vec3(.10,.16,.071);
    outgoingLight=mix(outgoingLight,tint,sideView);
  `,
  Lids:`
    outgoingLight=mix(outgoingLight,diffuseColor.rgb*1.32,.78);
  `,
  Face:`
    vec3 p=nxPortraitPoint;
    vec2 cheek=(vec2(abs(p.x),p.y)-vec2(51.,1466.))/vec2(34.,22.);
    float blush=(1.-smoothstep(.1,1.,length(cheek)))*smoothstep(.4,.75,diffuseColor.r)
                *smoothstep(71.,95.,p.z);
    outgoingLight*=vec3(1.,1.-.078*sideView*blush,1.-.039*sideView*blush);
    float mouthArea=(1.-smoothstep(16.,24.,abs(p.x)))*
                    (1.-smoothstep(10.,17.,abs(p.y-1439.)))*smoothstep(88.,105.,p.z);
    float inside=mouthArea*(1.-smoothstep(.06,.37,diffuseColor.r));
    outgoingLight=mix(outgoingLight,outgoingLight*.76+vec3(.041,.003,.009),inside);
  `,
  Mouth:`
    vec3 paint=diffuseColor.rgb*vec3(1.3,1.25,1.22)+vec3(.037,.003,.008);
    outgoingLight=mix(outgoingLight,paint,.67);
  `
};

export function portrait({parts,data},inputs,augment,keepFeatures){
  for(const [part,paint] of Object.entries(colour)){
    augment(parts[part],shader=>{
      shader.uniforms.nxKeepFeatures=keepFeatures;
      shader.uniforms.nxSkipContour=inputs.skipFaceShape??{value:false};
      shader.uniforms.nxPortraitView=inputs['face-color'];
      shader.uniforms.nxShapeView=inputs['face-shape'];
      const contour=part==='Face'?'#define NX_FACE_CONTOUR\n':'';
      const reshape=part==='Face'||part==='Mouth';
      shader.vertexShader='varying vec3 nxPortraitPoint;\n'+(reshape?contour+shape:'')+
        shader.vertexShader.replace('#include <morphtarget_vertex>',
          '#include <morphtarget_vertex>\nnxPortraitPoint=1000.*transformed;\n'+
          (reshape?'transformed=nxPortrait(transformed);':''));
      shader.fragmentShader='uniform bool nxKeepFeatures;\nuniform vec3 nxPortraitView;\nvarying vec3 nxPortraitPoint;\n'+shader.fragmentShader.replace(
        '#include <opaque_fragment>',`{
          float sideView=smoothstep(.16,.70,abs(nxPortraitView.x))*smoothstep(-.35,.02,nxPortraitView.z);
          ${data?.blenderColor?'':part==='Eyes'?'if(!nxKeepFeatures){'+paint+'}':paint}
        }\n#include <opaque_fragment>`);
    })
  }
}
