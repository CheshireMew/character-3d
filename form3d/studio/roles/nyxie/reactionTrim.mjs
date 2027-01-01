import * as T from 'three';
import {smooth} from './reactions14.mjs';
import { v, clamp } from './reactionMath.mjs';

// Fit the cuff in the bind pose before coverSkin hides the leg under the
// stocking. Sample the actual thigh on each mesh density. The cloth then
// uses the same blend of thigh and pelvis as the surface it sits on.
function bindGarters(parts,rig,bands){
  const skin=parts.Body.geometry,hip=rig.Hips.userData.nxIndex;
  const {position:p,skinIndex:index,skinWeight:weight}=skin.attributes;
  const pelvis=i=>{
    for(let k=0;k<4;k++)if(index.getComponent(i,k)===hip)return weight.getComponent(i,k);
    return 0
  };
  const rows=new Map(),row=y=>Math.floor(y*200);
  function register(table,A,B,C,weights){
    const lo=row(Math.min(A.y,B.y,C.y)),hi=row(Math.max(A.y,B.y,C.y));
    const face={A,B,C,weights};
    for(let r=lo;r<=hi;r++){
      if(!table.has(r))table.set(r,[]);
      table.get(r).push(face)
    }
  }
  const point=i=>v().fromBufferAttribute(p,i);
  for(let j=0;j<skin.index.count;j+=3){
    const a=skin.index.getX(j),b=skin.index.getX(j+1),c=skin.index.getX(j+2);
    const min=Math.min(p.getY(a),p.getY(b),p.getY(c)),max=Math.max(p.getY(a),p.getY(b),p.getY(c));
    if(min>.875||max<.686)continue;
    register(rows,point(a),point(b),point(c),v(pelvis(a),pelvis(b),pelvis(c)))
  }
  const ray=new T.Ray(),hit=v(),bary=v(),surface=v();
  function project(x,y,z,side,front=false,table=rows){
    ray.origin.set(front?x:.061*side,y,.074);
    if(front)ray.direction.set(0,0,1);
    else ray.direction.set(x-ray.origin.x,0,z-ray.origin.z).normalize();
    let nearest=Infinity,w=-1;
    for(const {A,B,C,weights} of table.get(row(y))??[]){
      if(A.x*side<=0||!ray.intersectTriangle(A,B,C,false,hit))continue;
      const d=hit.distanceToSquared(ray.origin);
      if(d>=nearest||!T.Triangle.getBarycoord(hit,A,B,C,bary))continue;
      nearest=d;surface.copy(hit);w=bary.dot(weights)
    }
    return w
  }
  // A long edge on a coarse cuff can cut across the curved thigh even
  // with both ends outside. Check each span against the inner layer at
  // fitting time, sharing corrections across duplicate UV vertices.
  const clothRows=new Map();
  function clearCuff(g,pos,weights,points,trim){
    const sample=v(),axis=v(),deltas=new Map();
    const vec=i=>v().fromBufferAttribute(pos,i);
    const test=(a,b,c=b)=>{
      const {x,y,z}=sample,side=x>0?1:-1;
      if(y<.727||y>.770)return;
      // A broad face can straddle the turn from the inner thigh to the
      // front. Keep the welt above the cloth through that bend.
      const inside=(1-fade(Math.abs(x),.026,.051))*fade(z,.090,.118);
      const clearance=trim ? .00027+.00044*inside : .00044+.00053*inside;
      if(project(x,y,z,side)<0)return;
      let amount=surface.sub(sample).dot(ray.direction)+clearance;
      if(trim){
        for(const {A,B,C} of clothRows.get(row(y))??[]){
          if(A.x*side>0&&ray.intersectTriangle(A,B,C,false,hit)){
            amount=Math.max(amount,hit.sub(sample).dot(ray.direction)+clearance);
            break
          }
        }
      }
      if(amount<=0)return;
      for(const id of [a,b,c])deltas.set(id,Math.max(deltas.get(id)||0,amount))
    };
    const faces=[];
    for(let i=0;i<g.index.count;i+=3){
      const a=g.index.getX(i),b=g.index.getX(i+1),c=g.index.getX(i+2);
      if(!points[a]||!points[b]||!points[c])continue;
      const A=vec(a),B=vec(b),C=vec(c);
      if(Math.max(A.y,B.y,C.y)<.727)continue;
      faces.push([a,b,c]);
      const check=(j,k,U,W)=>{
        sample.lerpVectors(U,W,.5);test(points[j],points[k]);
        if(Math.abs(sample.x)>.05||sample.z<.09||U.distanceToSquared(W)<.000036)return;
        for(const t of [.25,.75]){
          sample.lerpVectors(U,W,t);test(points[j],points[k])
        }
      };
      check(a,b,A,B);check(b,c,B,C);check(c,a,C,A);
      sample.copy(A).add(B).add(C).multiplyScalar(1/3);
      test(points[a],points[b],points[c])
    }
    for(let i=0;i<points.length;i++){
      const step=deltas.get(points[i]);if(!step)continue;
      sample.fromBufferAttribute(pos,i);
      axis.set(sample.x-Math.sign(sample.x)*.061,0,sample.z-.074).normalize();
      sample.addScaledVector(axis,step+.00004);
      pos.setXYZ(i,sample.x,sample.y,sample.z)
    }
    if(trim)return;
    for(const [a,b,c] of faces){
      register(clothRows,vec(a),vec(b),vec(c),v(weights.getY(a),weights.getY(b),weights.getY(c)))
    }
  }
  const fade=(x,a,b)=>smooth((x-a)/(b-a));
  const undo=[],n=v(),target=v(),original=v();
  const pivotY=.757456,pivotZ=.150795,tilt=.068,seat=-.0028;
  const sin=Math.sin(tilt),cos=Math.cos(tilt);
  // Tip the bottom of the hoop toward the fabric around the clip axis.
  function fasten(x,y,z,sinT=sin,cosT=cos){
    const h=y-pivotY,d=z-pivotZ;
    return target.set(x,pivotY+h*cosT-d*sinT,pivotZ+seat+h*sinT+d*cosT)
  }
  // Tilt each hoop as one piece. Rest its lower edge on the fitted
  // stocking and take the motion of the supporting triangle there.
  function ringSupport(position,side){
    let angle=Infinity,support=null;
    for(let i=0;i<position.count;i++){
      const x=position.getX(i),y=position.getY(i),z=position.getZ(i);
      if(x*side<=0||y<.72||y>.741)continue;
      fasten(x,y,z);
      const w=project(x,target.y,target.z,side,true,clothRows);
      if(w<0)continue;
      const limit=(target.z-surface.z-.00012)/(pivotY-target.y);
      if(limit>=angle)continue;
      angle=limit;
      const pitch=tilt+clamp(angle,-.03,.03);
      support={w,sin:Math.sin(pitch),cos:Math.cos(pitch)}
    }
    return support
  }
  for(const [mesh,trim] of [[parts.Hosiery,false],[parts.Shoes,true]]){
    const g=mesh.geometry,{position,skinIndex,skinWeight,normal}=g.attributes;
    const pos=position.clone(),ids=skinIndex.clone(),weights=skinWeight.clone();
    const points=[],hoops=trim&&[ringSupport(position,-1),ringSupport(position,1)];
    for(let i=0;i<position.count;i++){
      original.fromBufferAttribute(position,i);
      const {x,y,z}=original,side=x>0?1:-1,leg=side>0?rig.UpperLeg_L:rig.UpperLeg_R;
      const strap=!trim&&bands[i]===1;
      if(y<=.686||(!strap&&y>.77))continue;
      let w;
      if(strap){
        w=project(x,y,z,side,true);
        const blend=fade(y,.758,.767);
        const tipZ=.15108+.70*(z-.15195)+(side<0 ? .000278 : 0)+.00092*(1-fade(y,.7477,.750));
        fasten(x+side*.0007,.7548+.56*(y-.74764),tipZ);
        const slack=.00012-.034*clamp(y-.770,0,.084)-.0013*fade(y,.839,.870)-.00014*(1-fade(y,.800,.824));
        target.lerp(original,blend);target.z+=blend*slack;
        if(y<.768){
          w=project(target.x,target.y,target.z,side,true);
          target.z=Math.max(target.z,surface.z+.00048);
          w+=(project(side*.065,target.y,target.z,side,true)-w)*(1-fade(y,.758,.768));
        }
      }else if(trim&&(z>.150||skinIndex.getX(i)!==leg.userData.nxIndex)){
        // The clip shares the thigh joint with the welt. Only the hoop
        // has a separate joint in the original Shoes mesh.
        const hoop=skinIndex.getX(i)!==leg.userData.nxIndex&&hoops[side>0?1:0];
        if(hoop)fasten(x,y,z,hoop.sin,hoop.cos);
        else fasten(x,y,z);
        w=project(side*.065,target.y,target.z,side,true);
        if(hoop)w+=(hoop.w-w)*(1-fade(y,.734,.751))
      }else{
        // The strap lifts just the front of the elastic, including both welts.
        const lift=.00087*(1-fade(Math.abs(x-side*.065),.004,.026))*fade(z,.118,.140)*fade(y,.715,.750);
        w=project(x,y+lift,z,side);
        if(w<0)continue;
        points[i]=x+','+y+','+z;
        const mix=fade(y,.686,.723);
        const offset=trim ? .00189+.00048*n.fromBufferAttribute(normal,i).dot(ray.direction) : .00107;
        target.copy(surface).addScaledVector(ray.direction,offset).lerp(original,1-mix);
        w*=mix
      }
      if(w<0)continue;
      pos.setXYZ(i,target.x,target.y,target.z);
      ids.setXYZW(i,leg.userData.nxIndex,hip,0,0);
      weights.setXYZW(i,1-w,w,0,0)
    }
    clearCuff(g,pos,weights,points,trim);
    g.setAttribute('position',pos);g.setAttribute('skinIndex',ids);g.setAttribute('skinWeight',weights);
    undo.push(()=>{g.setAttribute('position',position);g.setAttribute('skinIndex',skinIndex);g.setAttribute('skinWeight',skinWeight)})
  }
  return ()=>{for(const restore of undo)restore()}
}
// Material islands on the Nyxie-06 atlas. Only the elastic bands, original
// neckline, jabot and three pieces of belt piping receive these adjustments.
// The index spans label UV islands; no faces are removed from the source GLB.
export function fitTrim(parts,legacy,rig,integratedFit){
  const details=parts.Details.geometry,stocking=parts.Hosiery.geometry;
  const tags=details.attributes._nxtrim,straps=stocking.attributes._nxtrim;
  const trims=new Uint8Array(details.attributes.position.count);
  const bands=new Uint8Array(stocking.attributes.position.count);
  if(tags&&straps){
    trims.set(tags.array);
    bands.set(straps.array)
  }else if(legacy&&trims.length===legacy.counts.Details&&bands.length===legacy.counts.Hosiery){
    for(const [name,mask] of [['Details',trims],['Hosiery',bands]]){
      for(const [slot,range] of Object.entries(legacy.trims[name]))mask.fill(+slot,...range)
    }
  }else throw Error('演播室缺少衣领、腰带或袜带的分区信息');
  details.setAttribute('nxTrim',new T.BufferAttribute(trims,1));
  stocking.setAttribute('nxTrim',new T.BufferAttribute(bands,1));
  // A fitted asset already carries the strap anchors and the cuff weights.
  const restoreGarters=integratedFit?.stockings?null:bindGarters(parts,rig,bands);
  // The vamp contains the toe and heel. End the sock inside the closed
  // leather panel, keeping the exposed ankle, the strap and the rim intact.
  const full=stocking.index,p=stocking.attributes.position,keep=[];
  for(let j=0;j<full.count;j+=3){
    const a=full.getX(j),b=full.getX(j+1),c=full.getX(j+2);
    if(Math.max(p.getY(a),p.getY(b),p.getY(c))>=.086)keep.push(a,b,c)
  }
  stocking.setIndex(keep);
  return ()=>{restoreGarters?.();stocking.setIndex(full)}
}

// Fully enclosed body faces have a reversible render index. The actor's
// complete skin, UVs, morphs and source GLB stay available for redressing.
export function coverSkin(skin,arms){
  const g=skin.geometry,p=g.attributes.position,full=g.index,exposed=[];
  const local=v();
  for(let j=0;j<full.count;j+=3){
    const i=full.getX(j),k=full.getX(j+1),m=full.getX(j+2);
    const y=(p.getY(i)+p.getY(k)+p.getY(m))/3;
    const x=(p.getX(i)+p.getX(k)+p.getX(m))/3;
    if(y<.736)continue;
    if(y>.839&&y<1.316&&Math.abs(x)<.143){
      // A torso-width cut also clips the inner arm. Keep the skin behind the
      // flounces up to the opaque upper sleeve, measured in arm bind space.
      if(!arms)continue;
      const {root,axis}=arms[x>0?1:0];
      local.set(x,y,(p.getZ(i)+p.getZ(k)+p.getZ(m))/3).sub(root);
      const along=local.dot(axis);
      if(along<.080||along>.220||local.addScaledVector(axis,-along).lengthSq()>.043*.043)continue;
    }
    exposed.push(i,k,m)
  }
  g.setIndex(exposed);
  return ()=>g.setIndex(full)
}
