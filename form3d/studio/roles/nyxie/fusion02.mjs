import {ShapeTracks} from '../../motion/springs.mjs';
import * as T from 'three';
import {seatCapeFacing} from './fusion02-fit.mjs';
import {hairpin} from './hairpin.mjs';
import {portrait} from './portrait.mjs';
import {animePortrait} from './anime-portrait.mjs';
import {illustration,lockMotion} from './illustration.mjs';
import {outfitInk} from './outfit-ink.mjs';
import {celHair} from './cel-hair.mjs';
import {fit02Illustration} from './fit02-illustration.mjs';

const clamp=(v,a=0,b=1)=>Math.max(a,Math.min(v,b));
const ramp=(v,a,b)=>T.MathUtils.smoothstep(v,a,b);

// Retain the actor's dual-quaternion skinning and the wardrobe's existing shader patches.
export function augment(mesh,modify){
  const m=mesh.material,previous=m.onBeforeCompile,key=m.customProgramCacheKey();
  m.customProgramCacheKey=()=>key+'-nyxie-'+mesh.name;
  m.onBeforeCompile=(s,r)=>{previous.call(m,s,r);modify(s)};
  m.needsUpdate=true;
}

// B4's original two projection masks are packed in R and G, bottom row first.
// Coordinates in the artist's object space, in millimetres. Use bind-space for
// albedo transitions and let the highlights respond to the current look direction.
export function hairLight(mesh,texture,projection){
  texture.flipY=false;
  texture.colorSpace=T.NoColorSpace;
  texture.needsUpdate=true;
  augment(mesh,s=>{
    s.uniforms.nxGlint={value:texture};
    s.uniforms.nxEye=projection;
    s.vertexShader='varying vec3 nxHair;\n'+s.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>\nnxHair=vec3(position.x,.004-position.z,position.y-1.58)*1000.;');
    s.fragmentShader=`
    varying vec3 nxHair;
    uniform sampler2D nxGlint;
    uniform vec3 nxEye;
    float hR(float x,float a,float b){
      float k=clamp((x-a)/(b-a),0.,1.);
      return k*k*(3.-2.*k);
    }
    `+s.fragmentShader.replace('#include <opaque_fragment>',`
    {
      float x=nxHair.x,y=nxHair.y,z=nxHair.z,u=abs(x);
      float turn=abs(dot(normal,normalize(vViewPosition)));
      float back=hR(y,-11.,34.),fly=hR(z,114.,131.);
      float sides=hR(abs(y-14.),105.,58.)*hR(u+.77*z,104.,132.)*hR(z,-45.,1.)*hR(u,41.,60.);
      vec3 ink=diffuseColor.rgb;
      vec3 ink2=mix(ink*vec3(1.035,1.132,1.033),vec3(.031,.027,.047),.315);
      ink=mix(ink,ink2,hR(z,-147.,-54.)*(1.-sides));
      ink*=1.-.315*hR(z,-72.,-133.)*hR(z,-198.,-125.);
      ink=mix(ink,mix(ink*vec3(.785,.986,1.17),vec3(.038,.064,.236),.105),hR(z,-108.,-191.));
      ink*=1.-.42*hR(u,157.,30.)*hR(y,-9.,95.)*hR(z,-81.,-153.)*hR(z,-203.,-170.);
      ink+=vec3(.014,.012,.025)*hR(length(vec2(x,y-9.)),148.,202.)*hR(z,65.,-39.)*hR(z,-188.,-115.);
      ink+=vec3(.011,.019,.060)*hR(u,85.,157.)*hR(z,-73.,-139.)*hR(z,-189.,-167.);
      float warm=max(hR(y,-95.,-134.)*hR(z,-24.,-86.)*hR(u,86.,43.),
        .413*hR(y,-38.,-104.)*hR(z,-56.,-110.)*hR(z,-165.,-124.)*hR(u,121.,59.));
      ink+=vec3(.059,.036,.020)*warm*(.42+.58*hR(turn,.05,.7));
      vec2 sheenView=nxEye.xy;
      #ifdef NX_ANIME_HAIR
      // The drawing keeps the original front and back strokes attached to the hair.
      if(nxDrawing)sheenView=vec2(0.);
      #endif
      float shift=hR(abs(sheenView.x),.46,1.)*hR(z,114.,88.)*hR(y,25.,-27.)*hR(u,12.,30.);
      float xx=mix(mix(x,sign(x)*(.885*y+121.),shift),.565*x-12.5,fly);
      float zz=z+5.*sheenView.y;
      vec2 frontUV=vec2(2.485*xx+563.,533.-2.59*(zz-16.*shift)+4.5*fly)/1150.;
      vec2 backUV=vec2(576.-2.52*x,514.-2.58*zz)/1150.;
      float band=1.35*mix(texture2D(nxGlint,vec2(frontUV.x,1.-frontUV.y)).r,
        texture2D(nxGlint,vec2(backUV.x,1.-backUV.y)).g,back);
      float curl=hR(abs(zz-.335*x-176.9),18.5,3.4)*hR(x,-4.,-25.)*hR(x,-57.,-46.);
      float mask=hR(z,-14.,5.)*hR(u,104.,78.)*hR(abs(y-9.),4.,62.)*(1.-sides)*hR(z,118.,105.);
      mask*=1.-hR(y,-30.,-54.)*hR(z,96.,108.)*hR(abs(x+15.),34.,11.);
      mask=mix(mask,curl,fly);
      float glint=mix(.837+.173*hR(z,30.,79.),1.,fly)*mix(band,.761*band+.197,fly);
      glint+=.061*hR(abs(zz-(12.+.008*u*u+7.*back)),39.,1.)*hR(u,86.,33.);
      vec3 shine=vec3(.148,.104,.191)*glint*mask*(.17+.83*hR(turn,.08,.69));
      float keyLight=clamp(dot(normal,normalize(vec3(-.4,.7,.65))),0.,1.);
      outgoingLight=ink*(.84+.24*keyLight)+shine;
      #ifdef NX_ANIME_HAIR
      if(nxDrawing){
        outgoingLight=nxBrush(ink,glint*mask,nxHair);
      }else if(nxAnime){
        float gleam=glint*mask*(.17+.83*hR(turn,.08,.69));
        vec3 dye=mix(ink,diffuseColor.rgb,.38);
        dye*=mix(vec3(.43,.49,.66),vec3(1.15,1.13,1.26),nxCut(keyLight,.34));
        dye+=vec3(.106,.079,.162)*(.64*nxCut(gleam,.23)+.36*nxCut(gleam,.50));
        outgoingLight=dye*mix(.5,1.,nxCut(turn,.12));
      }
      #endif
    }
    #include <opaque_fragment>`);
  });
}

// Reproduce Face02/Brow01's orthographic skin contact in head space.
// The animated face and lid meshes share the same rigid head bone. Only
// depth changes, so blinking, brow shape, UVs and the original pose survive.
function faceContact({Face,Lids},solver){
  const skin=Face.geometry,lids=Lids.geometry;
  const pos=lids.attributes.position,margin=lids.attributes._nxmargin.array;
  const lidIds=[],patch=[],tri=skin.index.array,b=skin.attributes.position.array;
  const faceIds=new Set(),offsets=new Map();
  for(let i=0;i<margin.length;i++)if(margin[i]!==0)lidIds.push(i);
  for(let j=0;j<tri.length;j+=3){
    const a=tri[j],c=tri[j+1],d=tri[j+2];
    if(b[a*3+2]<.070||b[a*3+1]<1.46||b[a*3+1]>1.56)continue;
    for(const i of [a,c,d]){
      if(!faceIds.has(i)){offsets.set(i,3*faceIds.size);faceIds.add(i)}
      patch.push(offsets.get(i))
    }
  }
  const subset=(m,ids)=>{
    const indices=Uint32Array.from(ids),copy=buf=>{
      const out=new Float32Array(indices.length*3);
      for(let n=0;n<indices.length;n++){
        const j=3*indices[n];
        out[n*3]=buf[j];out[n*3+1]=buf[j+1];out[n*3+2]=buf[j+2]
      }
      return out
    };
    const base=copy(m.geometry.attributes.position.array),current=base.slice();
    // Eyelid and brow controls affect small regions. Keep contiguous runs
    // of populated blocks, preserving both the mix order and Float32 writes.
    const channels=[];
    m.geometry.morphAttributes.position.forEach((att,i)=>{
      const delta=copy(att.array),runs=[];
      for(let j=0;j<delta.length;j+=96){
        const end=Math.min(j+96,delta.length);
        let k=j;
        while(k<end&&delta[k]===0)k++;
        if(k===end)continue;
        if(runs.length&&runs[runs.length-1]===j)runs[runs.length-1]=end;
        else runs.push(j,end)
      }
      if(runs.length)channels.push({i,delta,runs})
    });
    return {base,current,update(){
      current.set(base);
      for(const {delta,i,runs} of channels){
        const weight=m.morphTargetInfluences[i];
        if(Math.abs(weight)>1e-7)for(let k=0;k<runs.length;k+=2){
          const end=runs[k+1];
          for(let j=runs[k];j<end;j++)current[j]+=weight*delta[j]
        }
      }
    }}
  };
  const face=subset(Face,faceIds),lines=subset(Lids,lidIds),F=face.current,L=lines.current;
  const links=new Int32Array(lidIds.length),heads=new Int32Array(100*50),contact=new Float32Array(links.length);
  const gridX=x=>Math.min(99,Math.max(0,Math.floor(50+x*500)));
  const gridY=y=>Math.min(49,Math.max(0,Math.floor((y-1.46)*500)));
  const indices=Uint32Array.from(patch);
  // Compiled projection uses the same mesh, search bins and barycentric
  // tolerances. Allocate once for this rig, including its split UV vertices.
  let project=null;
  if(solver){
    const {memory,heap,contact:run}=new WebAssembly.Instance(solver).exports;
    const start=heap(),f=start,l=f+F.byteLength,ix=l+L.byteLength;
    const next=ix+indices.byteLength,out=next+links.byteLength;
    const bytes=out+contact.byteLength-memory.buffer.byteLength;
    if(bytes>0)memory.grow(Math.ceil(bytes/65536));
    const faceView=new Float32Array(memory.buffer,f,F.length);
    const lidView=new Float32Array(memory.buffer,l,L.length);
    const depths=new Float32Array(memory.buffer,out,contact.length);
    new Uint32Array(memory.buffer,ix,indices.length).set(indices);
    project=()=>{
      faceView.set(F);lidView.set(L);
      run(f,l,ix,indices.length,next,out,contact.length);
      contact.set(depths)
    }
  }
  let last=null;
  return ()=>{
    const values=[...Face.morphTargetInfluences,...Lids.morphTargetInfluences];
    if(last&&values.every((x,i)=>x===last[i]))return;
    last=values;face.update();lines.update();
    if(project)project();
    else{
      heads.fill(-1);contact.fill(0);
      for(let n=0;n<lidIds.length;n++){
        const u=gridX(L[3*n])+100*gridY(L[3*n+1]);links[n]=heads[u];heads[u]=n
      }
      for(let i=0;i<indices.length;i+=3){
        const a=indices[i],b=indices[i+1],c=indices[i+2];
        const ax=F[a],ay=F[a+1],bx=F[b],by=F[b+1],cx=F[c],cy=F[c+1];
        const xl=gridX(Math.min(ax,bx,cx)),xr=gridX(Math.max(ax,bx,cx));
        const yl=gridY(Math.min(ay,by,cy)),yr=gridY(Math.max(ay,by,cy));
        const ux=bx-ax,uy=by-ay,vx=cx-ax,vy=cy-ay,det=ux*vy-uy*vx;
        if(Math.abs(det)<1e-13)continue;
        for(let row=yl;row<=yr;row++)for(let k=xl;k<=xr;k++){
          for(let n=heads[k+row*100];n>=0;n=links[n]){
            const dx=L[3*n]-ax,dy=L[3*n+1]-ay;
            const h=(dx*vy-vx*dy)/det,g=(ux*dy-dx*uy)/det;
            if(h>=-1e-5&&g>=-1e-5&&h+g<=1.00001)
              contact[n]=Math.max(contact[n],F[a+2]*(1-h-g)+F[b+2]*h+F[c+2]*g);
          }
        }
      }
    }
    for(let n=0;n<lidIds.length;n++){
      const j=lidIds[n];
      // A signed lash margin distinguishes the live upper lash from brow and fold.
      // The face driver stores Blink*(1-Joy) and Joy in separate channels.
      const slot=lines.base[3*n]<0?0:6;
      const blink=Face.morphTargetInfluences[slot]+Face.morphTargetInfluences[slot+2];
      const extra=margin[j]<0?.00048*clamp(3*blink):0;
      const raw=contact[n]+Math.abs(margin[j])+extra-L[n*3+2];
      const h=Math.max(0,.000115-Math.abs(raw));
      pos.array[3*j+2]=lines.base[3*n+2]+Math.max(0,raw)+h*h/(4*.000115)
    }
    pos.needsUpdate=true;
  }
}

// Scale the Body05 finger offsets back as the authored hands close. External
// poses, fingertip targets and planted support hands keep their own alignment.
function relaxedHands(actor){
  const inv=actor.parts.Hands.skeleton.boneInverses;
  const quat=b=>new T.Quaternion().setFromRotationMatrix(new T.Matrix4().extractRotation(inv[b.userData.nxIndex])).invert();
  const digits=['Thumb','Index','Middle','Ring','Little'];
  const hands=Object.entries(actor.data.look.relax).map(([id,offset])=>{
    const bone=actor.rig[id],side=id.slice(-1),digit=digits.find(d=>id.startsWith('Auto.'+d));
    const rest=quat(bone.parent).invert().multiply(quat(bone));
    return {bone,side,digit,rest,offset:new T.Quaternion().fromArray(offset).normalize()}
  });
  const channels=actor.parts.Hands,add=new T.Quaternion();
  const previous=actor.poseLayer;
  actor.poseLayer=(p,dt)=>{
    const f=p.performanceFrame;
    if(f&&!p.pose){
      for(const h of hands){
        if(f.aim?.hand===h.side||['lowlook','spring','recover','retort','scanstep','recoil'].includes(f.code))continue;
        const idx=channels.morphTargetDictionary['Knuckle_·_'+h.digit+(h.side==='R'?'_other':'')];
        const grip=channels.morphTargetInfluences[idx]??0;
        const angle=h.bone.quaternion.angleTo(h.rest);
        const k=(1-ramp(grip,.08,.72))*(1-ramp(angle,.08,.61));
        if(k>.001){
          p.snapshot(h.bone);h.bone.quaternion.multiply(add.identity().slerp(h.offset,k))
        }
      }
    }
    previous?.(p,dt)
  };
  return ()=>{actor.poseLayer=previous}
}

// Read the matching Blender keyframes absolutely, also when the director
// scrubs backwards. Raw GLB clips remain playable outside the presenter.
function wardrobeMotion(actor){
  const data=actor.data.look.drape;
  if(!data)return ()=>{};
  const values=new Map();
  for(const [part,keys] of Object.entries(data.fields)){
    const mesh=actor.parts[part];
    const refs=keys.map((key,i)=>{
      if(!mesh.geometry.hasAttribute('_nxfit'+i))throw Error('缺少衣饰形变 '+part+' '+key);
      if(!values.has(key))values.set(key,{value:0});
      return values.get(key);
    });
    augment(mesh,s=>{
      const declarations=refs.map((v,i)=>{
        s.uniforms['nxFit'+i]=v;
        return 'attribute vec3 _nxfit'+i+'; uniform float nxFit'+i+';';
      }).join('\n');
      const deltas=refs.map((v,i)=>'transformed+=_nxfit'+i+'*nxFit'+i+';').join('\n');
      s.vertexShader=declarations+'\n'+s.vertexShader.replace('#include <morphtarget_vertex>',deltas+'\n#include <morphtarget_vertex>');
    });
  }
  const read=(pose,key)=>{
    const track=data.curves[pose.code]?.[key];
    if(!track)return 0;
    const x=clamp(pose.body??0,0,track.length-1);
    return T.MathUtils.lerp(track[Math.floor(x)],track[Math.ceil(x)],x%1);
  };
  return f=>{
    for(const [key,v] of values){
      const start=read(f.mix?.a??f,key);
      v.value=f.mix?.b?T.MathUtils.lerp(start,read(f.mix.b,key),f.mix.r??0):start;
    }
  };
}

// Fusion10's long rear locks and layered waist need extra room only in
// the two folded poses. Drive clearance from the live rig, including blends.
function foldedPose(actor){
  if(!actor.data.look?.hairControls?.length)return ()=>{};
  const {Hair,Train,Lining,ShortSkirt,Ruffles}=actor.parts;
  const neck={value:0},skirt={value:0};
  const attach=(mesh,at,uniform,offset)=>augment(mesh,s=>{
    s.uniforms.nxClearance=uniform;
    const tag='#include <'+at+'>';
    if(!s.vertexShader.includes(tag))throw Error('Missing clearance hook: '+mesh.name);
    s.vertexShader='uniform float nxClearance;\n'+s.vertexShader.replace(tag,
      at==='project_vertex'?offset+'\n'+tag:tag+'\n'+offset);
  });
  attach(Hair,'morphtarget_vertex',neck,`
    transformed.y+=nxClearance*(1.-smoothstep(1.377,1.585,position.y))
     *(1.-smoothstep(-.035,.080,position.z))*(1.-.62*smoothstep(.096,.181,abs(position.x)));`);
  for(const layer of [Train,Lining,ShortSkirt,Ruffles]){
    attach(layer,'project_vertex',skirt,`
      transformed.y+=nxClearance*smoothstep(-.055,.070,position.z)*smoothstep(.650,.994,position.y);`);
  }
  const {Head,Chest,Hips,LowerLeg_L,LowerLeg_R}=actor.rig;
  const m=new T.Matrix4(),up=new T.Vector3(),chest=new T.Vector3();
  const direction=(bone,out)=>out.set(0,1,0).transformDirection(
    m.multiplyMatrices(bone.matrixWorld,Hair.skeleton.boneInverses[bone.userData.nxIndex]));
  const height=b=>b.matrixWorld.elements[13];
  const active=pose=>Number(pose.code==='lowlook'||pose.code==='spring');
  return f=>{
    const blend=f.mix?.b?T.MathUtils.lerp(active(f.mix.a??f),active(f.mix.b),f.mix.r??0):active(f);
    if(!blend){neck.value=skirt.value=0;return}
    const pitch=direction(Head,up).dot(direction(Chest,chest));
    const rise=(Math.max(height(LowerLeg_L),height(LowerLeg_R))-height(Hips))/actor.scale;
    neck.value=blend*(.048*(1-ramp(pitch,.44,.995))+.015*(1-ramp(chest.y,.74,.999))+.008*ramp(rise,-.285,-.169));
    skirt.value=.030*blend*ramp(rise,-.061,.102);
  }
}

// Shared by the presenter and the no-display geometry inspection path.
export function hairMotion(actor){
  const {Ears,Hair}=actor.parts,rig=actor.rig;
  const rates=new Map(actor.catalog.map(m=>[m.code,m.fps]));
  const rate=code=>rates.get(code);
  const earTrack=new ShapeTracks(Ears,actor.clips,rate);
  const hairTrack=Hair.morphTargetInfluences?.length?new ShapeTracks(Hair,actor.clips,rate):null;
  const morph=(m,n,x)=>{
    const slot=m.morphTargetDictionary?.[n];
    if(slot!==undefined)m.morphTargetInfluences[slot]=x
  };
  return {
    matching:hairTrack?.tracks.size??0,
    frame(f){
      const face=f.face??{},time=f.seconds;
      const ears=earTrack.sample(f),hair=hairTrack?.sample(f);
      const valueOf=key=>hair?.[Hair.morphTargetDictionary[key]]??0;
      let load=0;
      for(const sign of ['L','R']){
        const i=sign==='L'?0:1,base=ears[3*i]-.7*ears[3*i+1];
        const joy=face['Joy_'+sign]??0,wide=face['Wide_'+sign]??0,brow=face['Brow_'+sign]??0;
        const live=.50*joy-.46*wide-.32*brow+.68*(face.Pout??0);
        const value=clamp(base+live*(1-Math.abs(base))+.036*Math.sin(time*2.7+i*1.1),-.7,1);
        const down=Math.max(0,value);
        morph(Ears,'down'+sign,down);morph(Ears,'up'+sign,Math.max(-value/.7,0));
        morph(Ears,'half'+sign,4*down*(1-down));
        morph(Hair,'pull'+sign,valueOf('pull'+sign)+(value>0?value:.56*value)-(base>0?base:.56*base));
        load+=down*.5;
      }
      const tilt=rig.Head.quaternion,side=clamp(tilt.y*2.8,-.85,.85);
      // Retain authored contact fixes. The fitted chains replace procedural idle sway.
      const idle=actor.hairRig?0:1;
      morph(Hair,'fringe',clamp(valueOf('fringe')+idle*(.23*side+.032*Math.sin(time*2.6)),-1,1));
      morph(Hair,'sway',clamp(valueOf('sway')+idle*(.36*side+.055*Math.sin(time*2.6-.43)),-1,1));
      morph(Hair,'bounce',clamp(valueOf('bounce')+idle*.05*Math.sin(time*3.6)+load*.23,-1,1));
      morph(Hair,'tuft',clamp(valueOf('tuft')+idle*(.43*side+.067*Math.sin(time*3.05)),-1,1));
      morph(Hair,'curve',clamp(valueOf('curve')+load*.45+idle*.1*Math.sin(time*3.05-.78),-1,1));
      for(const key of actor.data.look.hairControls??[])morph(Hair,key,valueOf(key));
    }
  }
}

export function appearance(actor,sheen){
  if(!actor.data.look?.relax||!actor.parts.Hair||!actor.parts.Ears)throw Error('缺少夜希表演绑定或头部部件');
  if(!seatCapeFacing(actor.parts,actor.data.wardrobe?.facing??actor.legacyPanels?.facing))throw Error('缺少披肩内衬的绑定，请重新导出');
  const {Hair,Ears}=actor.parts;
  const rig=actor.rig,view=new T.Vector3(),q=new T.Quaternion(),eye=new T.Vector3();
  const left=new T.Vector3(),right=new T.Vector3(),forward=new T.Vector3(),stride={value:0};
  const contact=faceContact(actor.parts,actor.eyeSolver),reset=relaxedHands(actor);
  const pin=hairpin(actor);
  const secondary=hairMotion(actor);
  const headBind=new T.Quaternion().setFromRotationMatrix(new T.Matrix4().extractRotation(Hair.skeleton.boneInverses[rig.Head.userData.nxIndex])).invert();
  // Older heads also use the anime colour pass, even without a throat attribute.
  const viewInputs={'hair-glint':{value:eye},'face-color':{value:eye},
    skipFaceShape:{value:false},skipHairShape:{value:false}};
  const keepFeatures={value:false};
  if(!actor.data.blenderColor)hairLight(Hair,sheen,viewInputs['hair-glint']);
  const fittedNeck=actor.parts.Face.geometry.hasAttribute('_nxthroat');
  if(fittedNeck){
    viewInputs['face-shape']={value:eye};
    portrait(actor,viewInputs,augment,keepFeatures);
  }
  // Use the exported skin UVs directly. Only older GLBs need the projection.
  if(fittedNeck&&!actor.data.look.neckUV){
    augment(actor.parts.Face,s=>{
      // The neck patch has its own UV islands, outside the painted jaw.
      // Continue the jaw's planar mapping in bind space, undoing the head fit.
      const throat='varying vec4 nxThroat; varying vec3 nxJaw;\n';
      s.uniforms.nxJawScale={value:1/(actor.data.look.frontFit?.scaleDepth??1)};
      s.vertexShader=throat+'attribute vec4 _nxthroat; uniform float nxJawScale;\n'+s.vertexShader
        .replace('#include <begin_vertex>',`#include <begin_vertex>
        float neckVertex=any(greaterThan(_nxthroat.rgb,vec3(0.)))?1.:0.;
        vec2 jaw=vec2(.6875,.311)+vec2(-1.70,1.81)*(position.xz-vec2(0.,.037))*nxJawScale;
        // Keep the ear-side vertices inside the skin island, including
        // the margin needed for texture filtering at smaller shot sizes.
        nxJaw=vec3(clamp(jaw,vec2(.616,.228),vec2(.759,.408)),neckVertex);
        // Premultiply before interpolation. The welded edge carries a dark
        // tint with zero F08.Transition and must contribute no neck colour.
        nxThroat=vec4(_nxthroat.rgb*_nxthroat.a,_nxthroat.a);`);
      s.fragmentShader=throat+s.fragmentShader
        .replace('#include <map_fragment>',`#include <map_fragment>
        #ifdef USE_MAP
          float jawCoverage=smoothstep(.0,1.,nxJaw.z);
          vec3 jawTone=texture2D(map,nxJaw.xy).rgb;
          diffuseColor.rgb=mix(diffuseColor.rgb,diffuse*jawTone,jawCoverage);
        #endif`)
        .replace('#include <emissivemap_fragment>',`#include <emissivemap_fragment>
        #if defined(USE_MAP) && defined(USE_EMISSIVEMAP)
          totalEmissiveRadiance=mix(totalEmissiveRadiance,emissive*jawTone,jawCoverage);
        #endif`)
        .replace('#include <opaque_fragment>',`
        outgoingLight=outgoingLight*(1.-nxThroat.a)+nxThroat.rgb*(.93+.07*max(normal.y,0.));
        #include <opaque_fragment>`);
    });
  }
  augment(Ears,s=>{
    s.fragmentShader=s.fragmentShader.replace('#include <opaque_fragment>',
      'outgoingLight=mix(outgoingLight,diffuseColor.rgb*1.18,.74*smoothstep(.33,.71,diffuseColor.r));\n#include <opaque_fragment>');
  });
  for(const m of actor.meshes)if(m.geometry.hasAttribute('_nxstep'))augment(m,s=>{
    s.uniforms.nxStride=stride;
    s.vertexShader='attribute vec3 _nxstep; uniform float nxStride;\n'+s.vertexShader.replace('#include <morphtarget_vertex>',
      '#include <morphtarget_vertex>\ntransformed+=_nxstep*nxStride;');
  });
  const drape=wardrobeMotion(actor),clearance=foldedPose(actor);
  const fit=fit02Illustration(actor);
  const locks=lockMotion(rig.Head,headBind,fit?.step);
  let illustrated,outfit,ink,lines;
  function preparePortrait({partial,dynamic,cel,refined}){
    if(refined&&!fit)throw Error('发束线稿精修需要夜希 Fit02 或 Fit03，并关闭高清微距材质');
    illustrated??=animePortrait(actor,eye,viewInputs,augment,keepFeatures);
    if(partial)outfit??=outfitInk(actor,augment,fit);
    if(dynamic)ink??=illustration(actor,viewInputs,eye,locks,sheen,augment);
    if(cel)lines??=celHair(Hair,Ears,outfit.depth,augment,fit);
    if(refined)fit.install(augment);
  }
  function updateView(camera){
    camera.getWorldDirection(view).negate();rig.Head.getWorldQuaternion(q);
    eye.copy(view).applyQuaternion(q.invert()).applyQuaternion(headBind);
  }
  return {
    pin,matching:secondary.matching,viewInputs,updateView,preparePortrait,canRefine:!!fit,
    // Reuse the same hooks across switches and restore the original draw state.
    drawPortrait(stage,options){
      preparePortrait(options);
      const {partial,dynamic,cel}=options;
      if(!partial)return illustrated(stage);
      keepFeatures.value=true;
      try{
        if(dynamic)ink.value=true;
        if(cel)lines.enabled.value=true;
        fit?.enable(!!options.refined,options.withoutFit);
        return outfit.draw(stage,illustrated)
      }finally{
        fit?.enable(false);
        if(lines)lines.enabled.value=false;
        if(ink)ink.value=false;
        keepFeatures.value=false
      }
    },
    frame(f,camera,cut=false){
      contact();
      drape(f);clearance(f);
      const time=f.seconds;
      updateView(camera);
      locks.step(time,cut);
      forward.set(0,0,1).applyQuaternion(rig.Hips.getWorldQuaternion(q));
      const separation=(a,b)=>Math.abs(a.getWorldPosition(left).sub(b.getWorldPosition(right)).dot(forward));
      stride.value=ramp(Math.max(separation(rig.LowerLeg_L,rig.LowerLeg_R),.66*separation(rig.Foot_L,rig.Foot_R))/actor.scale,.026,.085);
      secondary.frame(f);
      pin?.frame(time);
    },
    dispose(){lines?.dispose();outfit?.dispose();reset();sheen.dispose()}
  };
}

