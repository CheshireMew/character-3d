// Apply paint to B4's dyed strands, retaining the UV fibres, dark roots,
// warm fringe and translucent blue ends. The accents live in bind space.
export const drawingHair=`
  uniform bool nxDrawing;
  varying vec3 nxHairNormal;
  float brushStep(float x,float edge,float softness){
    float w=max(softness,.65*fwidth(x));
    return smoothstep(edge-w,edge+w,x);
  }
  vec3 nxBrush(vec3 ink,float glint,vec3 p){
    vec3 n=normalize(nxHairNormal);
    float tips=1.-smoothstep(-176.,-78.,p.z);
    float lit=dot(n,vec3(-.26,.94,.22));
    float plane=brushStep(lit,.125,.17);
    float crest=brushStep(lit,.58,.13);
    vec3 shade=mix(vec3(.75,.76,.86),vec3(1.08,1.055,1.09),plane);
    vec3 colour=ink*(shade+.12*crest);
    // A light brush on the outward sweep, fading away under the bob.
    float outer=smoothstep(115.,164.,length(p.xy-vec2(0.,10.)));
    float lock=outer*brushStep(lit+.18*abs(n.x),.42,.095)*(1.-smoothstep(70.,116.,p.z));
    colour+=mix(vec3(.014,.009,.023),vec3(.011,.021,.061),tips)*lock;
    // Keep a soft halo around the original broken ribbon. Two value
    // steps define its body and the small brightest flecks.
    float body=brushStep(glint,.163,.056);
    float fleck=brushStep(glint,.39,.049);
    return colour+vec3(.14,.102,.199)*(.32*glint+.22*body)+vec3(.040,.031,.052)*fleck;
  }
`;
