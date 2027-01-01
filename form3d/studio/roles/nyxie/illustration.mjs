import {Quaternion,Vector4} from 'three';

// The spring input is the head's world rotation, never a motion of the viewer.
// Integrate once per pose, even when drawing two looks or a depth prepass.
export function lockMotion(head,bind,followTurn){
  const last=new Quaternion(),q=new Quaternion(),rotation=new Quaternion();
  const rest=bind.clone().invert(),value=new Vector4(),velocity=new Vector4();
  let previous;
  function step(time,cut){
    head.getWorldQuaternion(q).multiply(rest);
    const dt=time-previous;
    if(!Number.isFinite(dt)||dt<0||dt>.15||cut){
      value.set(0,0,0,0);velocity.set(0,0,0,0);
      followTurn?.(0,0);
    }else if(dt>0){
      rotation.copy(last).invert().multiply(q);
      const sign=rotation.w<0?-1:1;
      const dx=2*sign*rotation.y,dy=2*sign*rotation.x;
      followTurn?.(dt,dx);
      // Constant angular velocity over the interval. Closed-form damped
      // oscillator for each layer, so 30 and 60 Hz keep the same timing.
      function follow(axis,delta,w,k,limit){
        const rate=delta/dt,b=w*k,f=w*Math.sqrt(1-k*k),e=Math.exp(-b*dt);
        const c=Math.cos(f*dt),s=Math.sin(f*dt)/f;
        const x=value[axis],v=velocity[axis]-rate;
        value[axis]=Math.min(limit,Math.max(-limit,e*((c+b*s)*x+v*s)));
        velocity[axis]=rate+e*((c-b*s)*v-w*w*s*x);
      }
      follow('x',dx,17,.61,.26);
      follow('y',dx,12.5,.58,.34);
      follow('z',dy,14,.56,.25);
      follow('w',dx,9.8,.63,.36);
    }
    previous=time;last.copy(q);
  }
  return {step,value};
}

// Every part of the eye socket, including the moving lines, uses the same
// continuous field. Coordinates are in the head's bind space in millimetres.
const faceShape=`
  vec3 v=nxPageShape;
  float front=smoothstep(.12,.67,v.z);
  float yaw=front*smoothstep(.04,.63,abs(v.x)),side=sign(v.x);
  float pitch=front*clamp(v.y*2.6,-1.,1.);
  vec3 across=normalize(vec3(max(.01,v.z),0.,-v.x));
  float visible=smoothstep(39.,74.,p.z);
  float eye=visible*smoothstep(1453.,1471.,p.y)*(1.-smoothstep(1526.,1547.,p.y))*smoothstep(2.,19.,x);
  float farEye=1.-smoothstep(-.12,.18,sign(p.x)*v.x);
  float ex=x-43.;
  float tilt=smoothstep(37.,73.,x);
  // Ease the outer corner and preserve the width of the distant iris.
  float sx=yaw*mix(-.9-.023*ex,-1.05+.085*ex,farEye);
  p+=across*(eye*sign(p.x)*sx);
  p.y+=eye*((.72-1.8*tilt)*yaw+pitch*(1.6-1.55*tilt)
          -(p.y-1485.)*(.043*front+.028*abs(pitch))*(1.-smoothstep(1498.,1517.,p.y)));
  float lip=(1.-smoothstep(15.,32.,x))*smoothstep(1406.,1426.,p.y)*(1.-smoothstep(1446.,1459.,p.y))*visible;
  float nose=(1.-smoothstep(3.,20.,x))*(1.-smoothstep(4.,20.,abs(p.y-1466.)))*smoothstep(109.,127.,p.z);
  float chin=(1.-smoothstep(1407.,1429.,p.y))*(1.-smoothstep(3.,45.,x))*visible;
  p+=across*(side*yaw*(nose*1.1+lip*1.75+chin*.9)-lip*p.x*(.11*front+.028*yaw));
  p.y+=lip*(.65*yaw+pitch*.92)+(chin*(2.3*yaw+.85*abs(pitch)))+nose*(.65*yaw+.6*pitch);
  #ifdef NX_FACE_CONTOUR
    // Suppress the second contour on the bridge while it is over the cheek.
    if (normal.z<0. && uv.x>.34 && uv.x<.43 && uv.y>.275 && uv.y<.366) {
      float strip=(1.-smoothstep(11.,22.,x))*smoothstep(108.,121.,p.z);
      p+=normal*(1.08*strip*front*smoothstep(.15,.45,abs(v.x)));
    }
  #endif
`;
const hairShape=`
  float front=smoothstep(-.2,.5,nxPageView.z);
  float fringe=smoothstep(99.,136.,p.z)*(1.-smoothstep(33.,79.,x))*(1.-smoothstep(1495.,1570.,p.y));
  float cheek=smoothstep(27.,48.,x)*(1.-smoothstep(92.,136.,x))*smoothstep(41.,87.,p.z)
            *(1.-smoothstep(1449.,1533.,p.y));
  float ends=(1.-smoothstep(1395.,1498.,p.y))*(1.-smoothstep(25.,86.,p.z));
  float fall=front*clamp(-nxPageView.y*2.9,-1.,1.);
  float sweep=nxPageLag.x*fringe, curl=nxPageLag.y*cheek;
  float k=sign(p.x);
  // Leave the roots fixed. Flutter across the face follows the curl; lift
  // the tips clear of the cheek as they swing inward.
  float tuck=cheek*(18.*max(0.,fall)+4.*min(0.,fall)+55.*nxPageLag.z);
  float move=85.*sweep+57.*curl+25.*ends*nxPageLag.w;
  p.x+=move-k*tuck;
  p.y+=fringe*(23.*nxPageLag.z-3.*fall)+cheek*(23.*nxPageLag.z+3.5*fall)+.16*abs(move);
  p.z+=max(0.,tuck-k*move*.62)*cheek+abs(sweep)*11.;
`;
const hairPaint=`
  vec3 src=diffuseColor.rgb;
  float rim=abs(dot(normal,geometryViewDir));
  float cap=smoothstep(1547.,1581.,p.y)*(1.-smoothstep(1652.,1686.,p.y));
  // Follow the baked HairFlow strokes. Suppress low contrast grain without
  // painting across partings, the blue ends, or white variants.
  float dark=1.-smoothstep(.21,.45,src.r);
  float endBlue=smoothstep(.022,.105,src.b-src.r)*(1.-smoothstep(1429.,1478.,p.y));
  float light=src.r;
  float base=0.006+0.005*smoothstep(.004,.011,light)+.006*smoothstep(.012,.024,light);
  vec3 inkTone=vec3(1.,.81,1.32)*base;
  inkTone=mix(inkTone,src,.28+.57*endBlue);
  float gleam=smoothstep(.035,.063,light);
  float line=smoothstep(.064,.099,light);
  float drift=p.y-1588.-.0038*x*x-12.*nxPageView.y-9.*nxPageView.x*clamp(p.x/40.,-1.,1.);
  float arc=1.-smoothstep(6.,16.,abs(drift));
  // The original Nyxie two-channel brush sheet is stored bottom up.
  // Only project the crown section, leaving the ear and face marks out.
  float back=1.-smoothstep(-27.,43.,p.z);
  float u=mix(563.+2.485*p.x,576.-2.52*p.x,back);
  float h=710.+2.59*(p.y-1595.-6.*nxPageView.y-3.5*nxPageView.x*clamp(p.x/45.,-1.,1.));
  vec2 brush=texture2D(nxPageBrush,vec2(u,nxPageFlip ? 1150.-h : h)/1150.).rg;
  float stroke=mix(brush.r,brush.g,back);
  float edge=max(.056,.56*fwidth(stroke));
  float highlight=.50*stroke+.32*smoothstep(.22-edge,.22+edge,stroke)+.18*smoothstep(.6-edge,.6+edge,stroke);
  float band=cap*(1.-smoothstep(64.,93.,x))*smoothstep(39.,97.,abs(p.z))*smoothstep(.1,.42,rim);
  float shine=cap*(.24+.76*arc)*(.048*gleam+.086*line);
  inkTone+=vec3(1.,.74,1.38)*mix(shine,.39*shine+.127*highlight,band);
  inkTone+=vec3(.033,.013,.011)*smoothstep(.03,.097,light)*(1.-cap)*smoothstep(72.,121.,p.z);
  inkTone+=vec3(.003,.0025,.006)*smoothstep(1452.,1518.,p.y)*smoothstep(68.,119.,p.z);
  float lock=smoothstep(64.,124.,x)*(1.-smoothstep(1523.,1592.,p.y))*smoothstep(1403.,1482.,p.y);
  inkTone+=vec3(.009,.008,.019)*lock*smoothstep(.009,.029,light);
  inkTone*=.68+.32*smoothstep(.045,.24,rim);
  outgoingLight=mix(outgoingLight,inkTone,dark);
`;
const facePaint=`
  float near=smoothstep(.16,.66,nxPageColor.z);
  float skin=smoothstep(.48,.82,diffuseColor.r)*smoothstep(.18,.43,diffuseColor.g);
  float mask=smoothstep(66.,108.,p.z)*near;
  float center=1.-smoothstep(8.,46.,x);
  float nose=center*(1.-smoothstep(4.,14.,abs(p.y-1464.)));
  float lip=(1.-smoothstep(11.,23.,x))*(1.-smoothstep(3.,11.,abs(p.y-1437.)));
  vec3 paper=vec3(1.,.853,.821);
  outgoingLight=mix(outgoingLight,paper,mask*skin*(.13+.36*nose+.30*lip));
  float cheek=smoothstep(23.,44.,x)*(1.-smoothstep(51.,76.,x))*(1.-smoothstep(4.,21.,abs(p.y-1462.)));
  outgoingLight*=1.-skin*cheek*near*vec3(0.,.045,.034);
  float edge=1.-smoothstep(.05,.27,abs(dot(normal,geometryViewDir)));
  outgoingLight*=1.-edge*skin*vec3(.012,.097,.099);
  outgoingLight*=1.-lip*mask*(1.-skin)*.13;
`;
const eyesPaint=`
  float iris=smoothstep(.016,.22,diffuseColor.r-diffuseColor.g);
  float lid=smoothstep(1481.,1497.,p.y);
  outgoingLight*=1.-vec3(.15,.19,.12)*lid*iris;
  outgoingLight+=vec3(.070,.019,.012)*iris*(1.-lid);
`;
const mouthPaint=`
  float enamel=smoothstep(.39,.75,diffuseColor.g);
  vec3 rose=vec3(.12,.012,.029)+vec3(.60,.18,.18)*smoothstep(.06,.71,diffuseColor.r);
  outgoingLight=mix(mix(outgoingLight,rose,.45),diffuseColor.rgb,enamel);
`;

// Reuse the rigged brow, advancing just its inner strokes along the view
// ray. The rest of the lash shell and the face still depth-test normally.
const browShape=`
  float brow=smoothstep(1510.,1517.,position.y*1000.)*(1.-smoothstep(45.,64.,x));
  p+=v*(brow*59.*smoothstep(.68,.94,v.z));
`;
const browPaint=`
  float brow=smoothstep(1510.,1517.,p.y)*(1.-smoothstep(45.,64.,x));
  outgoingLight=mix(outgoingLight,vec3(.092,.055,.087),brow*.62);
`;
export function illustration(actor,inputs,eye,locks,sheen,augment){
  const enabled={value:false},view={value:eye};
  const uniforms={nxPage:enabled,nxPageView:view,nxPageShape:inputs['face-shape']??view,
    nxPageColor:inputs['face-color']??view,nxPageLag:locks};
  const shared=`
    uniform bool nxPage;
    uniform bool nxSkipPageShape;
    uniform vec3 nxPageView,nxPageShape,nxPageColor;
    uniform vec4 nxPageLag;
    varying vec3 nxPagePoint;
  `;
  for(const [name,paint] of Object.entries({Face:facePaint,Lids:browPaint,Eyes:eyesPaint,Mouth:mouthPaint,Hair:hairPaint})){
    const mesh=actor.parts[name];
    if(!mesh)continue;
    const field=name==='Hair'?hairShape:faceShape+(name==='Lids'?browShape:'');
    augment(mesh,s=>{
      Object.assign(s.uniforms,uniforms);
      s.uniforms.nxSkipPageShape=(name==='Hair'?inputs.skipHairShape:inputs.skipFaceShape)??{value:false};
      const vertex='// nxInkAfterLocks',frag='#include <opaque_fragment>';
      if(!s.vertexShader.includes(vertex)||!s.fragmentShader.includes(frag))throw Error('缺少插画动态着色入口 '+name);
      s.vertexShader=shared+s.vertexShader.replace(vertex,`
        nxPagePoint=position*1000.;
        if(nxPage && !nxSkipPageShape){
          vec3 p=transformed*1000.;
          float x=abs(p.x);
          ${field}
          transformed=p*.001;
        }
      `);
      if(name==='Hair'){
        s.uniforms.nxPageBrush={value:sheen};
        s.uniforms.nxPageFlip={value:sheen.flipY};
        s.fragmentShader='uniform sampler2D nxPageBrush;\nuniform bool nxPageFlip;\n'+s.fragmentShader;
      }
      s.fragmentShader=shared+s.fragmentShader.replace(frag,`
        if(nxPage){
          vec3 p=nxPagePoint;
          float x=abs(p.x);
          ${paint}
        }
        ${frag}
      `);
    });
  }
  return enabled;
}
