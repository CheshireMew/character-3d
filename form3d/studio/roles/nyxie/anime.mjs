import * as T from 'three';
import {drawingHair} from './hand-drawn.mjs';

// Original and cel looks share the animated mesh, fitted panels and painted face.
// Attach these hooks only on first use. Subsequent switches just flip one uniform.
const skin=`
    float facing=abs(normal.z);
    float light=dot(normal,normalize(vec3(-.38,.70,.73)));
    float wrap=smoothstep(-.56,.78,light);
    vec3 tex=diffuseColor.rgb;
    vec3 paint=clamp(tex*vec3(1.14,1.21,1.16),0.,1.);
    vec3 skin=mix(vec3(1.,.834,.766),paint,.42);
    vec3 shade=mix(vec3(.926,.814,.813),vec3(1.01,1.,1.),wrap);
    float edge=1.-smoothstep(.02,.31,facing);
    outgoingLight=mix(skin*shade,vec3(.60,.266,.28),.23*edge);
`;
const special={
  Body:skin,Hands:skin,Wrists:skin,
  Nails:`
      vec3 nail=mix(vec3(1.,.726,.70),diffuseColor.rgb,.32);
      outgoingLight=nail*mix(.92,1.,smoothstep(-.6,.75,dot(normal,vec3(-.37,.56,.73))));
  `,
  // Bind-space height keeps the dye in the same folds when an arm lifts.
  Chiffon:`
      float light=dot(normal,normalize(vec3(-.42,.68,.75)));
      float yarn=dot(diffuseColor.rgb,vec3(.25,.62,.13));
      float fold=smoothstep(-.18,.72,light);
      float edge=1.-smoothstep(.0,.39,abs(normal.z));
      float puff=smoothstep(.974,1.049,sleeveHeight)*(1.-smoothstep(1.115,1.201,sleeveHeight));
      vec3 lightViolet=vec3(.654,.484,.887);
      vec3 shadowViolet=vec3(.259,.151,.438);
      vec3 dyed=mix(shadowViolet,lightViolet,.45*fold+.35*puff+.20*smoothstep(.043,.19,yarn));
      dyed*=mix(.69,1.04,smoothstep(.035,.17,yarn));
      dyed*=mix(.77,1.,smoothstep(.983,1.046,sleeveHeight));
      outgoingLight=mix(dyed,vec3(.219,.129,.381),edge*.46);
      float fabric=min(diffuseColor.a*1.01,.91)*.93;
      diffuseColor.a=clamp((.48+.33*fabric+.13*edge)*smoothstep(.0,.12,fabric),0.,.88);
  `,
  Lace:`
      float y=dot(diffuseColor.rgb,vec3(.25,.62,.13));
      float light=dot(normal,normalize(vec3(-.45,.78,.75)));
      float shade=.54*smoothstep(-.17,.66,light)+.46*smoothstep(.024,.51,y);
      outgoingLight=mix(vec3(.239,.164,.414),vec3(.902,.815,1.),shade);
      diffuseColor.a=min(1.,diffuseColor.a*1.06)*.95;
  `
};
const trim=`
        float gold=smoothstep(.07,.25,tex.r-tex.b)*smoothstep(.05,.22,tex.g);
        float glint=nxCut(dot(reflect(vec3(0.,0.,-1.),normal),normalize(vec3(-.48,.74,.42))),.67);
        vec3 jewelry=mix(tex*vec3(.84,.68,.58),tex*1.23+vec3(.045,.021,.008),lit);
        jewelry=mix(jewelry,vec3(1.13,.88,.47),glint);
        #ifdef NX_POLISHED_GOLD
          jewelry=mix(jewelry,outgoingLight,nxPolish);
        #endif
        base=mix(base,jewelry,gold);
`;
const cloth=`
        base+=vec3(.014,.012,.022)*nxCut(l,.80)*(1.-smoothstep(.08,.25,tex.r));
        base=mix(base,outgoingLight,.13);
`;
const panels={
  Details:`
      if(abs(fabricID-2.)<.25){
        float broad=nxCut(l,.31);
        float light=smoothstep(.66,.80,l);
        float lobe=dot(normal,normalize(vec3(-.14,.38,.96)));
        float spec=smoothstep(.943,.984,lobe);
        float rim=1.-nxCut(abs(normal.z),.36);
        float edge=1.-nxCut(abs(normal.z),.15);
        vec3 shade=vec3(.011,.011,.022);
        vec3 satin=mix(shade,vec3(.036,.037,.063),broad);
        satin+=light*vec3(.018,.019,.029);
        satin+=spec*vec3(.034,.037,.055);
        satin+=rim*vec3(.017,.017,.025);
        satin=mix(satin,vec3(.004,.004,.010),edge);
        outgoingLight=mix(satin,outgoingLight,.095);
      }
  `,
  Coat:`
      float darkPanel=(1.-smoothstep(.048,.13,max(tex.r,tex.b)))*step(.5,fabricID);
      float key=nxCut(l,.26);
      vec3 cape=mix(vec3(.009,.009,.017),vec3(.020,.020,.034),key);
      cape+=vec3(.008,.009,.012)*nxCut(l,.80);
      cape=mix(cape,vec3(.004,.004,.010),1.-nxCut(abs(normal.z),.12));
      outgoingLight=mix(outgoingLight,cape,.84*darkPanel);
  `,
  Cuffs:`
      float satin=dot(outgoingLight,vec3(.24,.64,.12));
      outgoingLight=mix(outgoingLight,vec3(.94,.94,1.1)*satin,.79);
      outgoingLight=mix(outgoingLight,tex*mix(.63,1.18,smoothstep(.08,.4,l)),.60);
  `
};
function paint(name){
  return special[name]??`
      float l=dot(normal,normalize(vec3(-.45,.78,.75)));
      float lit=nxCut(l,.32);
      vec3 tex=diffuseColor.rgb;
      vec3 base=tex*mix(vec3(.43,.49,.72),vec3(1.31,1.29,1.43),lit);
      ${['Details','Coat','Shoes','Cuffs'].includes(name)?trim:''}
      ${['Coat','ShortSkirt','Lining','Cuffs'].includes(name)?cloth:''}
      float line=1.-nxCut(abs(normal.z),.11);
      outgoingLight=mix(base,vec3(.011,.008,.024),line*.8);
      ${panels[name]??''}
  `
}

function install(name,m,enabled,drawing){
  const prev=m.onBeforeCompile,key=m.customProgramCacheKey();
  const field={Details:'nxTrim',Coat:'nxCapePanel',Chiffon:'position.y'}[name];
  const varying=name==='Chiffon'?'sleeveHeight':'fabricID';
  m.customProgramCacheKey=()=>key+'-anime-'+name;
  m.onBeforeCompile=(sh,r)=>{
    prev.call(m,sh,r);
    sh.uniforms.nxAnime=enabled;
    const header=`
      uniform bool nxAnime;
      float nxCut(float x,float edge){
        float aa=max(.006,.65*fwidth(x));
        return smoothstep(edge-aa,edge+aa,x);
      }
    `;
    sh.fragmentShader=header+sh.fragmentShader;
    if(name==='Hair'){
      sh.uniforms.nxDrawing=drawing;
      sh.vertexShader='varying vec3 nxHairNormal;\n'+sh.vertexShader.replace(
        '#include <begin_vertex>','#include <begin_vertex>\nnxHairNormal=normal;');
      sh.fragmentShader='#define NX_ANIME_HAIR\n'+drawingHair+sh.fragmentShader;
      return
    }
    if(field){
      const decl='varying float '+varying+';\n';
      sh.vertexShader=decl+sh.vertexShader.replace('#include <project_vertex>',
        varying+'='+field+';\n#include <project_vertex>');
      sh.fragmentShader=decl+sh.fragmentShader
    }
    sh.fragmentShader=sh.fragmentShader.replace('#include <opaque_fragment>',
      'if(nxAnime){'+paint(name)+'}\n#include <opaque_fragment>')
  };
  m.needsUpdate=true
}

// First find horizontal distance to the silhouette. The vertical pass
// combines squared distances to give round corners, including on fine hair.
const distancePass=`
  void main(){
    float dx=36.;
    for(int i=0;i<=limit;i++){
      vec2 off=vec2(float(i)*pixel.x,0.);
      float a=max(texture2D(art,tc+off).a,texture2D(art,tc-off).a);
      if(a>.14){dx=max(0.,float(i)-a);break;}
    }
    gl_FragColor=vec4(dx/36.,0.,0.,1.);
  }
`;
const finishPass=`
  uniform sampler2D zbuf,distances;
  uniform float scale;
  uniform bool white,drawing,borderOnly;
  void main(){
    vec4 c=texture2D(art,tc);
    if(!borderOnly && c.a>.5){
      float z=texture2D(zbuf,tc).r,edge=0.;
      for(int i=0;i<8;i++){
        float f=float(i)*.785398;
        float back=texture2D(zbuf,tc+pixel*vec2(cos(f),sin(f))*(drawing?1.12:1.24)*scale).r;
        edge=max(edge,drawing?smoothstep(.00026,.00068,back-z):smoothstep(.0007,.0014,back-z));
      }
      float dark=1.-smoothstep(.06,.28,dot(c.rgb,vec3(.23,.62,.15)));
      if(drawing){
        // Keep the warm skin and eyes on the original portrait pass.
        float cool=smoothstep(.001,.014,c.b-c.r);
        // Use a deeper shade of the dyed tips for overlapping wisps.
        float blue=smoothstep(.018,.085,c.b-1.65*c.r);
        vec3 line=mix(vec3(.005,.003,.014),c.rgb*vec3(.33,.37,.49),blue);
        c.rgb=mix(c.rgb,line,edge*dark*cool*.87);
      }else c.rgb=mix(c.rgb,c.rgb*.2,edge*dark);
    }
    if(c.a<.999){
      float best=1296.;
      for(int i=-limit;i<=limit;i++){
        float y=float(i);
        float x=36.*texture2D(distances,tc+vec2(0.,pixel.y*y)).r;
        best=min(best,x*x+y*y);
      }
      float d=sqrt(best)/scale;
      float aa=max(.4,.52/scale);
      float weight=drawing?.80:1.375;
      float ink=1.-smoothstep(weight-aa,weight+aa,d);
      float a=white?1.-smoothstep(11.05-aa,11.05+aa,d):ink;
      // Keep ink behind silhouette antialiasing, never under the sheer sleeves.
      if(c.a>.002){
        vec2 dx=vec2(pixel.x,0.),dy=vec2(0.,pixel.y);
        float inside=min(min(texture2D(art,tc+dx).a,texture2D(art,tc-dx).a),
                         min(texture2D(art,tc+dy).a,texture2D(art,tc-dy).a));
        a*=1.-smoothstep(.002,.14,inside);
      }
      vec3 line=vec3(.012,.009,.025);
      vec3 rgb=borderOnly?vec3(1.):(white?mix(vec3(1.),line,ink):line);
      c+=vec4(rgb,1.)*((1.-c.a)*a);
    }
    gl_FragColor=vec4(c.rgb/max(.001,c.a),c.a);
    #include <colorspace_fragment>
    gl_FragColor.rgb*=c.a;
  }
`;
function pass(uniforms,fragment,composite=false){
  return new T.ShaderMaterial({
    uniforms,depthTest:false,depthWrite:false,transparent:composite,premultipliedAlpha:composite,
    vertexShader:'varying vec2 tc; void main(){tc=uv;gl_Position=vec4(position.xy,0.,1.);}',
    fragmentShader:`
      varying vec2 tc;
      uniform sampler2D art;
      uniform vec2 pixel;
      uniform int limit;
      ${fragment}
    `
  })
}

export class AnimeLook{
  constructor({renderer}){
    this.enabled={value:false};
    const drawing={value:false};
    const hdr=renderer.extensions.has('EXT_color_buffer_float');
    this.art=new T.WebGLRenderTarget(1,1,{
      type:hdr?T.HalfFloatType:T.UnsignedByteType,depthTexture:new T.DepthTexture(1,1)
    });
    this.rows=new T.WebGLRenderTarget(1,1,{
      type:hdr?T.HalfFloatType:T.UnsignedByteType,format:T.RedFormat,
      depthBuffer:false,minFilter:T.NearestFilter,magFilter:T.NearestFilter
    });
    const u=this.uniforms={art:{value:this.art.texture},zbuf:{value:this.art.depthTexture},
      distances:{value:this.rows.texture},pixel:{value:new T.Vector2()},
      limit:{value:0},scale:{value:1},white:{value:false},borderOnly:{value:false},drawing};
    this.horizontal=pass(u,distancePass);
    this.composite=pass(u,finishPass,true);
    this.plane=new T.Mesh(new T.PlaneGeometry(2,2),this.horizontal);
    this.plane.frustumCulled=false;
    this.scene=new T.Scene();
    this.scene.add(this.plane);
    this.camera=new T.Camera()
  }
  disable(){
    this.enabled.value=false;
    this.uniforms.drawing.value=false
  }
  render({actor,renderer:r,scene,camera,width:w,height:h},style,whiteBorder=false,paint=null){
    // A white silhouette around an existing portrait must never install
    // the Anime Style lighting, face or depth strokes on that portrait.
    if(!paint&&!this.installed){
      const parts={...actor.parts,Wrists:actor.scene.getObjectByName('NX_Wrists')};
      for(const [name,part] of Object.entries(parts)){
        if(!part||['Face','Lids','Mouth','Eyes','Ruby','Slit'].includes(name))continue;
        install(name,part.material,this.enabled,this.uniforms.drawing)
      }
      this.installed=true;
    }
    this.enabled.value=!paint;
    const u=this.uniforms,scale=T.MathUtils.clamp(Math.min(w,h)/966,.6,2.35);
    const white=whiteBorder||style==='anime-white';
    u.borderOnly.value=!!paint;
    u.drawing.value=style==='hand-drawn';
    u.white.value=white;u.pixel.value.set(1/w,1/h);u.scale.value=scale;
    u.limit.value=Math.ceil((white?11.5:1.85)*scale+1);
    const samples=w*h>2800000?2:4;
    if(this.art.samples!==samples){this.art.dispose();this.art.samples=samples}
    this.art.setSize(w,h);
    this.rows.setSize(w,h);
    const previous=r.getRenderTarget(),clear=r.autoClear;
    try{
      r.autoClear=true;
      r.setRenderTarget(this.art);
      if(paint)paint();else r.render(scene,camera);
      this.plane.material=this.horizontal;
      r.setRenderTarget(this.rows);
      r.render(this.scene,this.camera)
    }finally{
      r.setRenderTarget(previous);
      r.autoClear=clear;
      this.enabled.value=false;
    }
    this.plane.material=this.composite;
    try{r.render(this.scene,this.camera)}
    finally{this.disable()}
  }
  dispose(){
    this.art.dispose();this.rows.dispose();this.horizontal.dispose();
    this.composite.dispose();this.plane.geometry.dispose()
  }
}
