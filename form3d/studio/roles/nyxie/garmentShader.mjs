// Shared across the whole studio. Use the DQ palette after pose correction.
export function garmentShader(rig){
  const index=name=>rig[name].userData.nxIndex+'.0';
  return `
#if (NX_GROUP != 7 && NX_GROUP != 8 && NX_GROUP != 9) || defined(NX_SEWN_PUFF)

struct NxArm {
  mat4 motion;
  vec3 root,axis,shoulder,elbow,upper,fore,bend,lag;
  float angle;
};
uniform NxArm nxArms[2];
uniform vec2 nxCapeFit;

#endif
uniform vec4 nxReact;
uniform vec3 nxKnee,nxOther,nxPelvis,nxRetreat,nxElbow;
vec3 unitBone(float joint,vec3 p){return nxRotate(nxRead(joint,0),p);}
vec3 bonePoint(float joint,vec3 p){
  vec4 q=nxRead(joint,0),d=nxRead(joint,1);
  return nxRotate(q,p)+2.*(q.w*d.xyz-d.w*q.xyz+cross(q.xyz,d.xyz));
}
#ifdef NX_SEWN_PUFF
// The sewn mesh is much denser than the original cloth controls. Bend its
// cross sections continuously, blending back to the wrist weights at the seam.
vec3 sewnPuff(vec3 p,vec3 skinned,NxArm a){
  float side=sign(p.x);
  vec3 bindElbow=vec3(.179*side,1.126,.037);
  vec3 axis=normalize(vec3(.106*side,-.181,.014));
  float t=dot(p-bindElbow,axis);
  float fore=side>0.?${index('LowerArm_L')}:${index('LowerArm_R')};
  vec3 high=(a.motion*vec4(p,1.)).xyz;
  vec3 low=bonePoint(fore,p);
  float weight=smoothstep(-.080,.084,t);
  vec3 pos=mix(high,low,weight);
  vec3 tangent=normalize(mix(a.upper,a.fore,weight));
  vec3 diff=pos-a.elbow;
  vec3 radial=diff-dot(diff,tangent)*tangent;
  float r=max(.0001,length(radial));
  float width=length(p-bindElbow-axis*t);
  float blend=4.*weight*(1.-weight);
  pos+=radial*((width-r)/r)*.80*blend;
  pos+=a.lag*smoothstep(-.054,.052,t)*(1.-smoothstep(.088,.145,t))*.28;
  return mix(pos,skinned,smoothstep(.103,.155,t));
}
#endif
#if (NX_GROUP == 13 || NX_GROUP == 14) && !defined(NX_FREE_HEM)
attribute vec3 nxRest,nxStride,nxFold,nxPin;
#endif
#if NX_GROUP == 13 && !defined(NX_FREE_HEM)
attribute float nxShell;
#else
const float nxShell=0.;
#endif
vec3 toBasis(vec3 p,vec3 right,vec3 ahead){return vec3(dot(p,right),p.y,dot(p,ahead));}
vec3 fromBasis(vec3 p,vec3 right,vec3 ahead){return right*p.x+vec3(0.,p.y,0.)+ahead*p.z;}
float rise(float d){return .5*(d+sqrt(d*d+.000006));}
// Roll the inner lining up the biceps on the inside of a bent elbow.
// Keep the shoulder seam anchored and the outside of the sleeve long.
vec3 fitLining(int part,vec3 p,vec3 q,NxArm a){
  if(a.angle<73.)return q;
  float row=dot(p-a.root,a.axis);
  vec3 d=q-a.shoulder;
  vec3 radial=d-a.upper*dot(d,a.upper);
  float front=smoothstep(-.023,.013,dot(radial,a.bend));
  float roll=smoothstep(73.,132.,a.angle)*front*smoothstep(.049,.187,row);
  float radius=length(radial);
  q-=a.upper*(.072*roll);
  float lift=max(roll,front*smoothstep(.095,.148,row)*smoothstep(73.,87.,a.angle));
  q+=radial*(lift*rise(.036-radius)/max(.001,radius));
  return q;
}
// Keep the gathered cuff behind the palm. The skin keeps its authored
// rig and joint shapes. Fit only the clothes to the animated body.
vec3 fitCuff(int part,vec3 p,vec3 q,NxArm a){
  float side=p.x<0.?-1.:1.;
  vec3 palmBase=vec3(.285*side,.945,.051);
  vec3 palmAxis=normalize(vec3(.106*side,-.181,.014));
  float at=dot(p-palmBase,palmAxis);
  float spread=length(p-palmBase-palmAxis*at);
  vec3 local=q-a.elbow;
  float u=dot(local,a.fore);
  vec3 dir=local-u*a.fore;
  float r=length(dir);
  vec3 finger=unitBone(side>0.?${index('Hand_L')}:${index('Hand_R')},palmAxis);
  float flex=smoothstep(.12,.96,1.-dot(finger,a.fore));
  float shift=smoothstep(-.061,-.003,at)*(.007+.024*flex+.011*smoothstep(.01,.31,1.-dot(finger,a.fore)));
  q-=a.fore*shift;
  float gap=.027+.81*max(.0,spread-.021)+.017*flex*smoothstep(-.046,-.014,at);
  q+=dir*rise(gap-r)/max(.001,r);
  return q;
}
// Work in the pelvis heading so turns keep their original silhouette.
// The upper section follows the waist while the lower retains its swing.
vec3 dressSkirt(int part,vec3 p,vec3 q){
 vec3 right=unitBone(${index('Hips')},vec3(1.,0.,0.));right.y=0.;right=normalize(right);
 vec3 ahead=vec3(-right.z,0.,right.x);
 vec3 hips=nxPelvis;
 vec3 l=toBasis(nxKnee-hips,right,ahead),r=toBasis(nxOther-hips,right,ahead);
 vec3 foot=toBasis(nxRetreat-hips,right,ahead);
 vec3 leg=p.x<0.?r:l;
 #ifdef NX_STANDING
 const float lift=0.;
 #else
 float lift=smoothstep(-.266,-.036,max(l.y,r.y));
 #endif
 float spread=max(0.,l.x-.063)+max(0.,-r.x-.063);
 float free=1.-smoothstep(.84,1.108,p.y);
 float hem=1.-smoothstep(.07,.976,p.y);
 float side=p.x<0.?-1.:1.,x=abs(p.x);
 bool outer=part==13||part==14;
 float wing=smoothstep(.022,.166,x);
 float front=smoothstep(.002,.138,p.z);
 vec3 rad=normalize(vec3(p.x,0.,p.z-.075)+vec3(.00001,0.,.00001));
 float legFlow=clamp(leg.z-.011,0.,.131);
 float loosen=(.014+.138*spread)*smoothstep(.00,.186,1.037-p.y);
 float atHip=smoothstep(.68,.845,p.y);
 float extra=outer?.0041:0.;
 vec3 neutral=toBasis(q-hips,right,ahead);
 vec3 carry=toBasis(bonePoint(${index('Hips')},p)-hips,right,ahead);
 vec3 change=toBasis(bonePoint(${index('Spine')},p)-hips,right,ahead);
 float hold=smoothstep(.93,1.095,p.y);
 vec3 layer=mix(carry,change,hold);
 // Keep the panels together through a stride, with free motion at the hem.
 float arc=mix(smoothstep(.058,.168,abs(l.z-r.z)+abs(l.x+r.x)),.93,smoothstep(.265,.493,p.y));
 arc*=1.-smoothstep(-.08,.043,p.z)*smoothstep(.32,.60,p.y);
 float tie=outer?mix(.91*arc,.935,smoothstep(.65,.88,p.y)):.935;
 vec3 z=mix(neutral,layer,tie);
 if(outer){
   float swing=arc*(1.-smoothstep(.43,.872,p.y));
   z.x+=swing*(l.x+r.x)*.30;
   z.z-=swing*max(abs(l.z-r.z)-.036,.0)*.23;
 }
 z+=rad*(loosen+extra*smoothstep(.0,.053,1.12-p.y))*smoothstep(.54,.821,p.y);
 z.z-=front*(1.-smoothstep(.023,.081,x))*loosen;
 z.x-=wing*(1.-smoothstep(.0,.22,1.116-p.y))*.26*loosen*side;
 z.x+=p.x*free*(.16*legFlow+.26*spread)*atHip;
 z.z+=free*(front*.35*legFlow)*(.24+.76*wing);

 z.z-=front*smoothstep(.97,1.055,p.y)*smoothstep(.006,.032,1.119-p.y)*.003;
 z.z-=.016*smoothstep(.052,.134,x)*front*smoothstep(.90,.988,p.y)*(1.-smoothstep(1.,1.08,p.y));
 z.x-=side*.021*smoothstep(.102,.169,x)*smoothstep(.92,1.01,p.y)*(1.-smoothstep(1.04,1.093,p.y));
 if(outer){
    z.z-=smoothstep(.60,.8,p.y)*(1.-smoothstep(.826,.91,p.y))*(1.-smoothstep(.014,.11,p.z))*.017;
    z+=hem*vec3(nxReact.y,nxReact.w,0.)+hem*nxReact.z*rad;
 }

 #ifdef NX_FREE_HEM
   // This cut is already fitted over the petticoat in its rest mesh.
   // Only engage the extra fit around a lifted thigh.
   z=mix(neutral,z,lift);
 #endif
 // Gather the front above the supporting thigh and free the opposite knee.
 #ifndef NX_STANDING
 if(lift>.0){
   float high=smoothstep(-.262,.036,l.y);
   float rim=clamp((1.116-p.y)/.25,0.,1.);
   float left=smoothstep(-.021,.118,p.x);
   float fall=1.-smoothstep(.87,1.116,p.y);
   vec3 b=p-vec3(0.,.876,.069);
   vec3 waist=toBasis(bonePoint(${index('Spine')},p)-hips,right,ahead);
   b.x*=1.+fall*(.09+left*.17)*(1.-smoothstep(.18,.40,x)*.78);
   b.x+=rad.x*(extra*rim+.012*smoothstep(.0,.08,1.117-p.y));
   float above=smoothstep(.835,1.116,p.y);
   float pitch=unitBone(${index('Spine')},vec3(0.,1.,0.)).z;
   b.x=mix(b.x,waist.x,smoothstep(1.028,1.116,p.y));
   float sideUp=smoothstep(.002,.097,b.x-.72*(l.x-.15));
   float drop=1.-smoothstep(.954,1.116,p.y);
   float near=1.-smoothstep(.0,.145,1.116-p.y);
   b.z*=1.+rim*.11;
   b.z+=.023*front+.01*sideUp+rad.z*(extra+.020)*rim;
   b.z-=.030*smoothstep(.013,.084,-b.z)*rim;
   b.z+=.048*pitch*above;
   b.z-=.068*smoothstep(-.045,.043,-b.z)*above;
   b.y-=.075*pitch*above+.033*front;
   b=mix(b,waist,near);
   b+=rad*(outer?.007:0.)*smoothstep(.0,.047,1.116-p.y);
   b.z+=.047*sideUp*drop*front;
   b.z-=.022*smoothstep(-.038,.074,-b.z)*rim;
   b.x+=side*.014*wing*rim;
   float crest=sideUp*smoothstep(.098,.207,b.z);
   b.y=mix(b.y,.124+.51*max(.0,l.y)+.24*b.y,high*crest);
   float outSide=smoothstep(.018,.189,b.x-l.x);
   b.y-=outSide*(.116+.039*front);
   b.y-=.058*smoothstep(.00,.175,b.x-l.x)*rim;
   b.y-=.006*high*crest*(1.-smoothstep(.015,.087,b.z-l.z));
   b.y-=.010*high*smoothstep(.029,.097,b.x)*smoothstep(.119,.202,b.z);
   b.z+=.018*front*sideUp*drop;
   b.y+=.014*smoothstep(.162,.221,b.z)*smoothstep(.145,.22,b.x)*high;
   b.x+=extra*side*rim;
   b.z+=.018*high*sideUp*(1.-smoothstep(.086,.193,p.z))*smoothstep(.0,.15,1.11-p.y);
   float edge=smoothstep(.00,.043,1.114-p.y);
   b.y+=edge*(outer?.011:(part==12?-.008:.0))*front*.86;
   b.z+=edge*(outer?.006:(part==12?-.006:.0))*front*.67;
   b.x+=side*wing*.015*smoothstep(.0,.048,1.112-p.y);
   b.x+=(.017+.043*high)*smoothstep(.026,.10,p.x)*smoothstep(.0,.081,1.116-p.y)*(1.-smoothstep(.10,.167,p.z));
   b.y+=.034*high*crest*smoothstep(.18,.24,b.z);
   b.y-=.012*high*crest*smoothstep(.094,.188,b.z);
   b.z-=.03*smoothstep(-.034,.025,-b.z)*above;
   if(part==12)b.z+=.0016*front*drop*smoothstep(.04,.054,p.x)*(1.-smoothstep(.073,.095,p.x))*smoothstep(.948,1.008,p.y)*(1.-smoothstep(1.021,1.049,p.y));
   float other=smoothstep(-.24,-.098,r.y)*smoothstep(.17,.265,r.z);
   b.y+=other*smoothstep(.073,.21,b.z)*.155*(1.-sideUp)*rim;
   b=mix(b,waist,smoothstep(1.079,1.108,p.y));
   b+=rad*(outer?.003:0.)*smoothstep(.0,.026,1.116-p.y);
   b.y+=outer?.005*front*smoothstep(.93,1.003,p.y)*(1.-smoothstep(1.04,1.107,p.y)):.0;
   b.x+=.019*high*smoothstep(.04,.097,p.x)*smoothstep(.91,1.02,p.y)*(1.-smoothstep(1.054,1.105,p.y))*(1.-smoothstep(.092,.162,p.z));
   b.x+=.022*high*smoothstep(.05,.11,p.x)*smoothstep(.0,.047,1.119-p.y)*(1.-smoothstep(.101,.178,p.z));
   b.y+=.006*high*crest*smoothstep(.866,.92,p.y)*smoothstep(.1,.18,p.z);
   b.z+=.017*smoothstep(.136,.218,p.z)*smoothstep(-.181,-.082,r.y)*(1.-sideUp)*rim;
   b.y+=high*.012*smoothstep(.103,.121,p.z)*(1.-smoothstep(1.045,1.078,p.y))*smoothstep(.071,.119,b.x)*(1.-smoothstep(.18,.245,b.x))
                 *smoothstep(.045,.107,b.z)*(1.-smoothstep(.177,.231,b.z));
   z=mix(z,b,lift);
 }
 #endif
 if(outer){
   // Shared floor support avoids tearing the sewn train and lining apart.
   // Open a pocket around the retreating heel before laying out the train.
   float cloth=1.-smoothstep(.448,.594,p.y);
   z=mix(z,vec3(1.18*p.x,p.y-.876,(p.z-.069)*1.31),cloth*lift);
   z.x+=smoothstep(.09,.182,p.x)*smoothstep(-.063,.05,p.z)*.026*(1.-smoothstep(.59,.758,p.y));
   float hide=1.-smoothstep(-.052,.031,p.z);
   float rear=smoothstep(.068,.236,-foot.z);
   float tail=1.-smoothstep(.79,.965,p.y);
   float back=1.-smoothstep(.095,.263,abs(p.x+.073));
   #ifndef NX_DRAPE
     z.z-=rear*hide*back*tail*(.127+max(.0,-foot.z-.128));
   #endif
   // A turning toe can reach the inside face before the heel swings out.
   if(p.y<.32&&p.x>.034){
     vec3 toe=toBasis(bonePoint(${index('Foot_L')},vec3(.059,.064,.206))-hips,right,ahead);
     float contact=(1.-smoothstep(.065,.168,abs(z.x-toe.x)))*(1.-smoothstep(.049,.144,abs(z.y-toe.y)));
     z.z-=rise(z.z-toe.z+.062)*contact*(1.-smoothstep(.218,.32,p.y))*smoothstep(.034,.135,p.x);
   }
   float anchor=z.y+hips.y;

   float raw=p.y+hips.y-.876;
   anchor=mix(anchor,raw,(1.-smoothstep(.56,.812,p.y))*lift*max(1.-smoothstep(-.122,.065,p.z),.84));
   float fold=max(0.,.126-anchor);
   float gather=min(.47,.925*fold)*smoothstep(0.,.136,fold);
   z.x+=z.x*gather;
   z.z+=(z.z-.059)*gather*.66;
   float puddle=.005+.087*p.y;
   float delta=anchor-puddle;
   float floor=puddle+.5*(delta+sqrt(delta*delta+.00045));
   float ripples=sin(28.*z.x+13.*z.z)+.5*sin(45.*z.z-14.*z.x);
   z.y=floor-hips.y+.0012*cloth*ripples*smoothstep(.013,.14,fold);
   if(part==13){
     float backShell=1.-smoothstep(-.162,-.064,p.z);
     float ease=nxShell*backShell*smoothstep(.252,.473,p.y)*(1.-smoothstep(.67,.765,p.y));
     z.z-=ease*(.0025*arc+.013*lift);
   }
 }
 #if (NX_GROUP == 13 || NX_GROUP == 14) && !defined(NX_FREE_HEM)
   float stride=smoothstep(.033,.205,abs(l.z-r.z));
   z+=mix(mix(nxRest,nxStride,stride),nxFold,lift);
 #endif
 vec3 fitted=hips+fromBasis(z,right,ahead);
 #if (NX_GROUP == 13 || NX_GROUP == 14) && !defined(NX_FREE_HEM)
   fitted+=nxPin;
 #endif
 #if defined(NX_DRAPE) && !defined(NX_ABOVE_DRAPE)
   // The fit above solves leg clearance. Apply the cloth displacement
   // *after* the hip blend, once for both the shell and its return.
   vec3 slip=drapeAt(p,outer)*(1.-smoothstep(.90,1.015,p.y));
   slip*=1.-lift*smoothstep(.48,.84,p.y)*.80;
   slip.y=max(slip.y,min(.0,.006-fitted.y));
   vec3 local=toBasis(fitted-hips,right,ahead);
   vec3 q1=local+toBasis(slip,right,ahead);
   #ifdef NX_LAYERED
     if(!outer){
       // The hoop supports the lace on the way back in. Resist normal
       // compression around the pelvis without suppressing tangential sway.
       vec3 outward=normalize(vec3(p.x,0.,p.z-.069)+vec3(.00001,0.,0.));
       float rear=1.-smoothstep(-.005,.065,p.z);
       float supported=rear*smoothstep(.755,.87,p.y)*(1.-smoothstep(.93,1.,p.y));
       float inward=min(.0,dot(q1-local,outward));
       q1-=outward*inward*supported;
     }
   #endif
   if(p.y<.96){
     vec3 ankle=toBasis(bonePoint(${index('Foot_L')},vec3(.044,.127,.051))-hips,right,ahead);
     drapeLeg(q1,local,p,l,ankle,1.,outer);
     drapeLeg(q1,local,p,r,foot,-1.,outer);
   }
   fitted+=fromBasis(q1-local,right,ahead);
 #endif
 return fitted;
}
#if NX_GROUP == 6 || NX_GROUP == 15
attribute float nxTrim;
#endif
// Fit the boots, then gather the sleeves and collar.
vec3 suitClear(int part,vec3 p,vec3 q,NxArm a){
  float side=p.x<0.?-1.:1.;
  float height=smoothstep(-.249,-.046,nxKnee.y-nxPelvis.y);
  float along=dot(p-a.root,a.axis);
  float lean=1.-unitBone(${index('Spine')},vec3(0.,1.,0.)).y;
  if(part==6){
#if NX_GROUP == 6
    if(nxTrim==1.)return q;
#endif
    // Ease the front of the shorts at the hip crease. Keep the rear hem sewn.
    if(p.y>.77&&p.y<1.01){
      float leg=side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')};
      float crease=smoothstep(.076,.61,1.-unitBone(leg,vec3(0.,1.,0.)).y);
      float skirt=smoothstep(.845,.879,p.y)*(1.-smoothstep(.971,1.003,p.y));
      vec3 pelvis=bonePoint(${index('Hips')},vec3(.051*side,p.y,.07));
      q=mix(q,pelvis,skirt*crease*.78*smoothstep(.024,.086,p.z));
      float tie=smoothstep(.77,.815,p.y)*(1.-smoothstep(.838,.877,p.y));
      q=mix(q,bonePoint(leg,p),crease*.98*tie*smoothstep(.02,.084,p.z));
    }
    if(p.y>.36&&p.y<.48){
      float joint=side>0.?${index('LowerLeg_L')}:${index('LowerLeg_R')};
      float tuck=smoothstep(.36,.416,p.y)*(1.-smoothstep(.433,.48,p.y));
      q=mix(q,bonePoint(joint,vec3(.041*side,p.y,.068)),.15*tuck*height);
    }
    if(p.y<.204){
      float joint=side>0.?${index('Foot_L')}:${index('Foot_R')};
      vec3 shoe=bonePoint(joint,vec3(.043*side,p.y,.056));
      float lace=(1.-smoothstep(.119,.201,p.y))*smoothstep(.071,.123,p.y);
      q=mix(q,shoe,lace*.206);
    }
  }
  if(part==9){
    vec3 wrist=q-a.elbow;
    vec3 v=wrist-a.fore*dot(wrist,a.fore);
    float sleeve=smoothstep(.176,.241,along)*(1.-smoothstep(.318,.38,along));
    float r=length(v);
    float bend=smoothstep(83.,124.,a.angle);
    q+=v*rise(.035-r)/max(.001,r)*sleeve*bend;
    float inner=smoothstep(.07,.136,along)*(1.-smoothstep(.162,.202,along));
    float fold=smoothstep(114.,129.,a.angle)*smoothstep(.06,.149,nxElbow.y-nxPelvis.y)*smoothstep(.09,.218,nxKnee.z-nxPelvis.z);
    float front=smoothstep(-.01,.027,dot(q-a.shoulder,a.bend));
    q-=a.upper*(.022*fold*inner*front);
    q+=a.fore*.009*sleeve*fold;
    // A raised forearm sweeps over the gathered fabric in the elbow crease.
    // Slide the fold toward the shoulder and away from both halves of the arm.
    vec3 delta=q-a.elbow;
    float inside=dot(delta,a.bend);
    float reach=dot(delta,a.fore);
    float depth=dot(delta,cross(a.upper,a.bend));
    float turn=smoothstep(86.,122.,a.angle)*smoothstep(-.006,.017,inside)
              *smoothstep(.004,.035,reach)*(1.-smoothstep(.020,.045,abs(depth)));
    float c=dot(a.upper,a.fore),s=sqrt(max(.2,1.-c*c));
    turn*=smoothstep(-.003,.020,c*inside-s*dot(delta,a.upper));
    float clearance=.040-9.*depth*depth;
    float away=rise(clearance-inside);
    float back=rise(clearance-(c*(inside+away)-s*dot(delta,a.upper)))/s;
    q+=(a.bend*away-a.upper*back)*turn*(1.-smoothstep(.237,.274,along));
    // Keep the puff clear of the gathered inner sleeve at the armhole.
    vec3 lining=q-a.shoulder;
    lining-=a.upper*dot(lining,a.upper);
    float flare=smoothstep(72.,93.,a.angle)*(1.-smoothstep(.138,.187,along));
    q+=lining*(flare*rise(.043-length(lining))/max(.001,length(lining)));
  }
  if(part==7||part==8){
    float rising=smoothstep(.114,.26,nxKnee.z-nxPelvis.z)*height;
    float hem=smoothstep(.052,.115,p.x)*(1.-smoothstep(-.027,.037,p.z));
    hem*=smoothstep(.054,.129,along)*rising;
    q-=hem*(part==7?.067:.019)*a.upper;
    if(part==7){
      float gather=(1.-smoothstep(.095,.119,p.x))*smoothstep(.016,.092,p.x)*smoothstep(.083,.138,p.z)*(1.-smoothstep(1.168,1.241,p.y));
      float tilt=smoothstep(.0,.12,lean)*(1.-smoothstep(.39,.68,lean));
      q+=gather*height*tilt*vec3(.006,.046,-.007);
      float crest=smoothstep(.081,.119,p.x)*smoothstep(.122,.144,p.z)*(1.-smoothstep(1.179,1.226,p.y));
      q.y+=height*tilt*crest*.027;
      float backSleeve=smoothstep(.034,.071,abs(p.x))*(1.-smoothstep(.082,.117,abs(p.x)))*
        (1.-smoothstep(.00,.036,p.z))*smoothstep(1.23,1.30,p.y)*(1.-smoothstep(1.344,1.362,p.y));
      q-=unitBone(${index('Chest')},vec3(0.,0.,1.))*.021*backSleeve;
    }
  }
  #ifdef NX_CAPE
    // Leave space for the lining and puff where the front panel wraps
    // over the shoulder. Keep the collar, back and hanging hem free.
    float raised=smoothstep(62.,90.,a.angle);
    float panel=nxCapePanel*smoothstep(.045,.069,p.z)*smoothstep(.047,.095,abs(p.x));
    vec3 arm=q-a.shoulder;
    float t=dot(arm,a.upper);
    float depth=dot(arm,cross(a.upper,a.bend));
    float span=smoothstep(-.012,.026,t)*(1.-smoothstep(.082,.128,t));
    float wall=.052-8.*depth*depth;
    float front=smoothstep(-.018,.009,dot(arm,a.bend));
    q+=a.bend*rise(wall-dot(arm,a.bend))*raised*panel*span*front;
    vec3 radial=q-a.shoulder-t*a.upper;
    // The bodice shares this armhole with the cape. Its side seam must
    // clear the same puff when the upper arm comes in toward the chest.
    float seam=(1.-nxCapePanel)*smoothstep(.073,.090,abs(p.x))*smoothstep(.076,.099,p.z);
    float edge=smoothstep(.042,.080,t)*(1.-smoothstep(.118,.154,t));
    float r=length(radial);
    float extra=panel*rise(.048-r)+seam*max(0.,.047-r);
    q+=radial*(extra/max(.001,r))*raised*edge;
  #endif
  #ifdef NX_ATELIER_COLLAR
    // The binding follows Chest. Keep the collar cloth on that same joint,
    // tapering back to the animated shoulder outside the two points.
    float collarSeat=smoothstep(1.314,1.344,p.y)*smoothstep(.037,.061,p.z)
                    *(1.-smoothstep(.064,.100,abs(p.x)));
    q=mix(q,bonePoint(${index('Chest')},p),collarSeat);
  #endif
  if((part==7||part==15)&&p.y>1.34&&p.y<1.416){
    float fold=smoothstep(.016,.24,lean);
    float back=1.-smoothstep(.027,.060,p.z);
    float bind=fold*smoothstep(1.354,1.391,p.y)*(1.-smoothstep(.032,.081,abs(p.x)))*back;
    vec3 seat=bonePoint(${index('Neck')},p-vec3(0.,.008,.014));
    q=mix(q,seat,bind);
    vec3 chin=bonePoint(${index('Head')},vec3(0.,1.404,.038));
    vec3 neck=unitBone(${index('Head')},vec3(0.,1.,0.));
    float collar=smoothstep(1.34,1.394,p.y)*(1.-smoothstep(.052,.075,abs(p.x)));
    q-=neck*collar*rise(dot(q-chin,neck));
    // Move the back of the collar and its trim together on a forward lean.
    float rear=smoothstep(1.330,1.369,p.y)*(1.-smoothstep(.037,.085,p.z));
    q+=neck*(rear*fold*.021);
    float sideBand=smoothstep(.012,.032,abs(p.x))*(1.-smoothstep(.046,.077,abs(p.x)));
    sideBand*=smoothstep(1.346,1.372,p.y)*(1.-smoothstep(.036,.077,p.z));
    q+=unitBone(${index('Neck')},vec3(.003*side,0.,0.))*sideBand;
    float shoulder=smoothstep(.062,.088,abs(p.x))*(1.-smoothstep(.094,.123,abs(p.x)));
    shoulder*=smoothstep(1.34,1.354,p.y)*(1.-smoothstep(1.363,1.384,p.y));
    q+=unitBone(${index('Chest')},vec3(0.,.004,0.))*(shoulder*smoothstep(77.,110.,a.angle));
  }
  // The rear bow follows the train. The watch chain hangs over the front.
  if(part==15&&p.y<1.121){
    float w=smoothstep(.0,.039,1.122-p.y);
    if(p.z>.09)w=smoothstep(.0,.021,1.122-p.y);
    vec3 right=unitBone(${index('Hips')},vec3(1.,0.,0.));right.y=0.;right=normalize(right);
    vec3 ahead=vec3(-right.z,0.,right.x);
    #ifdef NX_FRONT_TRIM
      const float front=1.;
    #elif defined(NX_BACK_TRIM)
      const float front=0.;
    #else
      float front=smoothstep(.042,.118,p.z);
    #endif
    float motion=1.-height;
    #ifndef NX_FRONT_TRIM
      vec3 bow=dressSkirt(13,p,q)-ahead*(.007+.006*height);
    #endif
    #ifndef NX_BACK_TRIM
      vec3 tilt=unitBone(${index('Spine')},vec3(0.,0.,1.));
      vec3 chains=dressSkirt(11,p,q)+normalize(mix(ahead,tilt,.085*height)+vec3(0.,.46*height,0.))*(.012+.048*height);
    #endif
    #ifdef NX_FRONT_TRIM
      vec3 target=chains;
    #elif defined(NX_BACK_TRIM)
      vec3 target=bow;
    #else
      vec3 target=mix(bow,chains,front);
    #endif
    q=mix(q,target,w*(1.-.10*motion));
    q-=height*front*w*.012*right*smoothstep(.009,.041,p.x);
  }
  return q;
}
vec3 backBone(float joint,vec3 v){vec4 q=nxRead(joint,0);return nxRotate(vec4(-q.xyz,q.w),v);}
float liftTrim(float x){return .5*(x+sqrt(x*x+.000001));}
vec3 relAt(float id,vec3 point){return backBone(id,point-bonePoint(id,vec3(0.,0.,0.)));}
// Follow the oblique openings of the shorts as the skirt rises. Keep
// both leg openings outside the thigh, including the supporting leg.
vec3 fitShorts(vec3 p,vec3 q,float side){
  float lifted=max(nxKnee.y,nxOther.y)-nxPelvis.y;
  float bend=smoothstep(-.086,.098,lifted);
  float hem=.883-.037*smoothstep(0.,.128,abs(p.x));
  float row=p.y-hem;
  float weight=bend*(1.-smoothstep(.019,.043,row))*smoothstep(0.,.002,abs(p.x));
  if(weight>0.){
    float leg=side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')};
    vec3 up=vec3(0.,1.,0.);
    float flex=sqrt(max(0.,.5*(1.-dot(unitBone(leg,up),unitBone(${index('Hips')},up)))));
    vec2 radial=(vec2(abs(p.x),p.z)-vec2(.068)) / vec2(.065,.089);
    radial/=max(.001,length(radial));
    vec3 cuff=vec3(side*(.068+.067*radial.x),.814+2.66*row,.069+.095*radial.y-.004*flex);
    q=mix(q,bonePoint(leg,cuff),weight);
  }
  return q;
}
vec3 seatShorts(vec3 q,vec3 p,float leg,float side,float height){
  if(height<=-.055||p.y<=.883)return q;
  vec3 local=relAt(leg,q);
  float across=abs(local.x-side*.067);
  float waist=smoothstep(.883,.897,p.y)*(1.-smoothstep(.064,.099,across));
  // Keep the folded layers in order by retaining some thickness in the crease.
  float offset=.84*waist*smoothstep(-.055,.075,height)*max(.906-local.y,0.);
  return q+unitBone(leg,vec3(0.,offset,0.));
}
#if NX_GROUP == 9 || NX_GROUP == 10
attribute float nxWristHem;
#endif
vec3 finishTrim(int part,vec3 p,vec3 q,NxArm a,int tag){
  // The authored rig fits the collar, piping, clasp and bow to the chest.
  // Retain the posture correction in suitClear without clamping to the old bust.
  #ifdef NX_FITTED_COLLAR
    if((part==7||part==15)&&p.y>1.20)return q;
  #endif
  float side=p.x>0.?1.:-1.;
#if NX_GROUP == 9 || NX_GROUP == 10
  // Both bunched edges meet one plane normal to the bent forearm.
  {
    vec3 finger=unitBone(side>0.?${index('Hand_L')}:${index('Hand_R')},normalize(vec3(side*.106,-.181,.014)));
    float bend=smoothstep(.10,.94,1.-dot(finger,a.fore));
    float seat=.153-.013*bend;
    float d=dot(q-a.elbow,a.fore)-seat;
    if(part==9)q-=a.fore*(liftTrim(d+.0004));
    else q+=a.fore*(liftTrim(.0004-d));
    if(part==9&&p.x<0.){
      float crouch=1.-smoothstep(.44,.78,nxPelvis.y);
      float touch=1.-smoothstep(.021,.095,abs(q.z-nxPelvis.z-.205));
      float outside=1.-smoothstep(.161,.227,nxPelvis.x-q.x);
      vec3 push=vec3(-.025,0.,.024);
      q+=(push-a.fore*dot(a.fore,push))*(touch*outside*crouch*(1.-smoothstep(1.036,1.12,p.y)));
    }
    // Where the wrist clears the raised knee, keep the inside of the
    // puff outside the forearm even if the back panel has shifted.
    if(part==9){
      vec3 delta=q-a.elbow;
      float t=dot(delta,a.fore);
      vec3 radial=delta-t*a.fore;
      float guard=smoothstep(.016,.042,t)*(1.-smoothstep(.094,.132,t));
      q+=radial*(guard*rise(.034-length(radial))/max(.001,length(radial)));
    }
    if(nxWristHem>0.){
      vec3 radial=q-a.elbow;
      radial-=a.fore*dot(radial,a.fore);
      vec3 ring=a.elbow+a.fore*(seat+(part==9?-.00015:.00015));
      ring+=radial*(.041/max(.001,length(radial)));
      q=mix(q,ring,nxWristHem);
    }
  }
#endif
  // Seat the lower sock in the shoe frame; transfer motion to the shin above the rim.
  if(part==6){
    if(tag==1)return q;
    // Allow room for the skirt's side frill at the waistband.
    float seam=smoothstep(.906,.966,p.y)*smoothstep(.082,.116,abs(p.x))*smoothstep(.008,.066,p.z);
    q-=unitBone(${index('Hips')},vec3(.003*side,0.,0.))*seam;
    if(p.y>.837&&tag==0)q=fitShorts(p,q,side);
    q=seatShorts(q,p,${index('UpperLeg_L')},1.,nxKnee.y-nxPelvis.y);
    q=seatShorts(q,p,${index('UpperLeg_R')},-1.,nxOther.y-nxPelvis.y);
    // Keep the upper fastening tucked beneath the inner hem as the
    // thigh rolls forward. Only ease the small panel over each strap.
    if(p.y>.837&&p.y<.902&&p.z>.119){
      float leg=side>0.?${index('UpperLeg_L')}:${index('UpperLeg_R')};
      vec3 local=relAt(leg,q),up=vec3(0.,1.,0.);
      float bend=sqrt(max(0.,.5*(1.-dot(unitBone(leg,up),unitBone(${index('Hips')},up)))));
      float panel=(1.-smoothstep(.021,.052,abs(abs(p.x)-.069)))*smoothstep(.119,.150,p.z);
      panel*=(1.-smoothstep(.879,.902,p.y))*(1.-smoothstep(.866,.886,local.y));
      float front=max(0.,.1595-.004*bend-local.z);
      q+=unitBone(leg,vec3(0.,0.,front*panel));
    }
    if(p.y<.292){
      float foot=side>0.?${index('Foot_L')}:${index('Foot_R')};
#ifdef NX_FITTED_ANKLES
      // The fitted stocking already has its width and lateral position.
      // Only compress its depth inside the shoe, leaving the shin free.
      vec3 sock=p;
      sock.z+=(.273*(.051-p.z)+.0025)*(1.-smoothstep(.144,.196,p.y));
      float flex=smoothstep(.130,.182,p.y);
#else
      float flex=smoothstep(.153,.235,p.y);
      vec3 v=vec3(.042*side,p.y,.051);
      float pinch=1.-smoothstep(.167,.23,p.y);
      vec3 sock=mix(p,v,.273*pinch);sock.x-=.005*side*smoothstep(.141,.179,p.y)*(1.-smoothstep(.184,.226,p.y));
      sock.z+=.0025*pinch;
#endif
      q=mix(bonePoint(foot,sock),q,flex);
    }
  }
  if(part==7){
    if(tag==0){
      vec3 c=relAt(${index('Spine')},q);
      float behind=1.-smoothstep(-.008,.054,p.z);
      float w=(1.-smoothstep(1.179,1.268,p.y))*behind*(1.-smoothstep(.115,.15,abs(p.x)));
      c.y+=w*liftTrim(1.186-c.y);
      q=bonePoint(${index('Spine')},c);
    }
    #ifndef NX_FIT02_CAPE
      vec3 body=relAt(${index('Chest')},q);
      float y=smoothstep(1.188,1.244,body.y)*(1.-smoothstep(1.40,1.426,body.y));
      float x=(1.-smoothstep(.074,.108,abs(body.x)))*(1.-smoothstep(.137,.143,abs(p.x)));
      body.z-=liftTrim(body.z-(.142-.24*abs(body.x)-.56*(body.y-1.25)))*x*y;
      q=bonePoint(${index('Chest')},body);
    #endif
    if(tag==0){
      float torsoFold=smoothstep(.012,.115,1.-unitBone(${index('Chest')},vec3(0.,1.,0.)).y);
      q+=unitBone(${index('Chest')},vec3(0.,.006,0.))*smoothstep(.109,.146,p.z)*(1.-smoothstep(1.155,1.196,p.y))*torsoFold;
    }
    if(tag==1){
      vec3 belt=relAt(${index('Spine')},q);
      float w=smoothstep(.055,.083,abs(p.x))*(1.-smoothstep(1.179,1.224,p.y));
      belt.x-=side*.005*w;
      q=bonePoint(${index('Spine')},belt);
    }
    float pin=1.-smoothstep(1.117,1.151,p.y);
    q+=unitBone(${index('Spine')},vec3(0.,.008,0.))*pin;
  }
  // The high collar and neckline share a conical seat in neck space.
  if(part==7||part==15){
    if(p.y>1.13){
      vec3 local=relAt(${index('Neck')},q);
      vec3 axis=vec3(local.x,0.,local.z-.038);
      float r=length(axis);
      float bound=1.381-.40*(r-.036);
      if(part==7){
        float w=smoothstep(1.133,1.148,p.y)*(1.-smoothstep(.084,.118,r))*(1.-smoothstep(.137,.143,abs(p.x)));
        local.y-=liftTrim(local.y-bound+.0025)*w;
      }else if(tag==1){
        local.y+=liftTrim(bound-local.y+.002);
      }
      q=bonePoint(${index('Neck')},local);
    }
    if(part==15){
      if(tag==2){
        vec3 local=relAt(${index('Chest')},q);
        float z=.146-.24*abs(local.x)-.56*(local.y-1.25);
        local.z+=liftTrim(z-local.z);
        {float lean=smoothstep(.035,.245,1.-unitBone(${index('Chest')},vec3(0.,1.,0.)).y);local.x*=.92-.194*lean;local.y=mix(local.y,p.y,lean*.95);local.z+=lean*.003;local.z=max(local.z,.148-.24*abs(local.x)-.56*(local.y-1.25));}
        q=bonePoint(${index('Chest')},local);
      }
      if(tag!=2&&p.y>1.201&&p.y<1.37&&p.z>.094){
        vec3 seat=relAt(${index('Chest')},q);
        seat.z+=.006;
        q=bonePoint(${index('Chest')},seat);
      }
      if(p.y>1.105&&p.y<1.173&&p.z>.122&&abs(p.x)<.052&&tag!=3){
        q+=unitBone(${index('Spine')},vec3(0.,0.,.012))*smoothstep(1.122,1.147,p.y);
      }
      if(tag==3){
        vec3 local=relAt(${index('Spine')},q);
        vec3 rad=vec3(local.x,0.,local.z-.066);
        local+=normalize(rad)*(.012*smoothstep(1.125,1.161,p.y)*(1.-smoothstep(.077,.09,abs(p.x))*smoothstep(1.15,1.167,p.y)*.81));
        q=bonePoint(${index('Spine')},local);
      }
    }
  }
  return q;
}
`;
}
