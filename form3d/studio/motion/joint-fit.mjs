// Share one continuous bend across adjoining panels. The two rigid frames
// come from posed support vertices, so this also works without bone names.
import {Vector3,Quaternion} from 'three';

const clamp=x=>Math.max(0,Math.min(1,x));
const ramp=x=>{const t=clamp(x);return t*t*(3-2*t)};
const mm=x=>{
  if(!Number.isFinite(x)||x<=0)throw Error('关节贴合距离应为有限正数');
  return x/1000
};
function vector(v){
  if(!Array.isArray(v)||v.length!==3||!v.every(Number.isFinite))throw Error('关节坐标需要有限三维向量');
  return new Vector3(...v)
}

// Horn's absolute orientation from the principal eigenvector of a 4x4
// symmetric matrix. Orthogonal Jacobi rotations avoid reflection and scale.
function fit(src,pose,ids){
  let mx=0,my=0,mz=0,nx=0,ny=0,nz=0;
  for(const i of ids){
    mx+=src[i];my+=src[i+1];mz+=src[i+2];
    nx+=pose[i];ny+=pose[i+1];nz+=pose[i+2]
  }
  const count=ids.length;
  mx/=count;my/=count;mz/=count;nx/=count;ny/=count;nz/=count;
  let xx=0,xy=0,xz=0,yx=0,yy=0,yz=0,zx=0,zy=0,zz=0;
  for(const i of ids){
    const x=src[i]-mx,y=src[i+1]-my,z=src[i+2]-mz;
    const u=pose[i]-nx,v=pose[i+1]-ny,w=pose[i+2]-nz;
    xx+=x*u;xy+=x*v;xz+=x*w;
    yx+=y*u;yy+=y*v;yz+=y*w;
    zx+=z*u;zy+=z*v;zz+=z*w
  }
  const m=[
    xx+yy+zz,yz-zy,zx-xz,xy-yx,
    yz-zy,xx-yy-zz,xy+yx,xz+zx,
    zx-xz,xy+yx,yy-xx-zz,yz+zy,
    xy-yx,xz+zx,yz+zy,zz-xx-yy
  ];
  const v=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1];
  for(let sweep=0;sweep<8;sweep++)for(let i=0;i<4;i++)for(let j=i+1;j<4;j++){
    const p=m[i*4+j];
    if(Math.abs(p)<1e-15)continue;
    const a=.5*Math.atan2(2*p,m[i*5]-m[j*5]),c=Math.cos(a),s=Math.sin(a);
    // Rotate both columns and accumulate the eigenvectors in v.
    for(let k=0;k<4;k++){
      const r=k*4+i,h=k*4+j,x=m[r],y=m[h],u=v[r],w=v[h];
      m[r]=x*c+y*s;m[h]=-x*s+y*c;
      v[r]=u*c+w*s;v[h]=-u*s+w*c
    }
    for(let k=0;k<4;k++){
      const r=i*4+k,h=j*4+k,x=m[r],y=m[h];
      m[r]=x*c+y*s;m[h]=-x*s+y*c
    }
  }
  let k=0;
  for(let i=1;i<=3;i++)if(m[5*i]>m[5*k])k=i;
  const q=new Quaternion(v[k+4],v[k+8],v[k+12],v[k]);
  const b=new Vector3(mx,my,mz).applyQuaternion(q).negate().add(new Vector3(nx,ny,nz));
  return {q,b,at:x=>x.clone().applyQuaternion(q).add(b)}
}

export class JointFit {
  constructor(solver,options,resolve){
    const {support,parts,chains,directions=[],radius_mm,half_mm,fade_mm,limit_mm,anchor_mm,arc_deg=30}=options;
    const body=resolve(support),panels=parts.map(resolve);
    if(!panels.length||new Set(panels).size!==panels.length||panels.includes(body)||
       panels.some(n=>!n.targets.length||n.options.rigid))throw Error('关节贴合需要可变形衣层和独立支撑面');
    this.limit=mm(limit_mm);
    if(!Number.isFinite(arc_deg)||arc_deg<0||arc_deg>=90)throw Error('弯曲保留角应在 0 到 90 度之间');
    this.arc=arc_deg*Math.PI/180;
    const radius=mm(radius_mm),half=mm(half_mm),fade=mm(fade_mm),band=mm(anchor_mm);
    this.band=band;
    const rest=this.rest=new Float32Array(solver.positions.length);
    for(const n of [body,...panels])for(const i of n.ids){
      const k=3*(n.at+i);
      rest[k]=n.attr.getX(i);rest[k+1]=n.attr.getY(i);rest[k+2]=n.attr.getZ(i)
    }
    const probe=(a,b,first,last)=>{
      const e=b.clone().sub(a),ids=[],d=new Vector3();
      for(const i of body.ids){
        const k=3*(body.at+i);
        d.fromArray(rest,k).sub(a);
        const t=d.dot(e)/e.lengthSq();
        if(t>=first&&t<=last&&d.addScaledVector(e,-t).length()<band)ids.push(k)
      }
      if(ids.length<3)throw Error('关节支撑点不足，请检查轴线和采样半径');
      return Uint32Array.from(ids)
    };
    if(!Array.isArray(chains)||!chains.length)throw Error('需要三点关节链');
    this.joints=chains.map(({points_mm,plane})=>{
      if(points_mm.length!==3)throw Error('关节需要起点、转轴点、终点');
      const [a,b,c]=points_mm.map(v=>vector(v).multiplyScalar(.001));
      const axis=c.clone().sub(a).normalize();
      if(!axis.lengthSq())throw Error('关节链起点与终点重合');
      const upper=probe(a,b,.2,.75),lower=probe(b,c,.3,.8);
      const normal=plane&&vector(plane.slice(0,3)).normalize();
      if(plane&&(!normal.lengthSq()||plane.length!==5||!Number.isFinite(plane[3])))throw Error('裁切面需要法向、偏移及过渡距离');
      const width=plane&&mm(plane[4]);
      const indices=[],weights=[],x=new Vector3();
      for(const n of panels){
        const pinned=new Set((n.options.pinned??[]).map(i=>n.groups[i]));
        for(const i of n.ids){
          if(pinned.has(n.groups[i]))continue;
          const k=3*(n.at+i);
          x.fromArray(rest,k);
          const mask=plane?ramp((x.dot(normal)-plane[3]/1000)/width):1;
          const t=x.sub(b).dot(axis),r=x.addScaledVector(axis,-t).length();
          const weight=mask*ramp((radius-r)/fade)*ramp((half-Math.abs(t))/fade);
          if(weight){indices.push(k);weights.push(weight)}
        }
      }
      if(!indices.length)throw Error('关节影响区没有衣层顶点');
      // The opening stays aligned to the distal link, independently of the
      // central bend. Share the taper across trim, lining and outer shell.
      const rim=[],pad=[],end=c.clone().sub(b),length=end.length();
      end.normalize();
      if(options.clearance_mm!==undefined){
        const gap=mm(options.clearance_mm);
        if(gap>this.limit)throw Error('端部余量超过关节贴合上限');
        for(const n of panels){
          const pinned=new Set((n.options.pinned??[]).map(i=>n.groups[i]));
          for(const id of n.ids){
            if(pinned.has(n.groups[id]))continue;
            const i=3*(n.at+id),p=x.fromArray(rest,i).sub(c),t=-p.dot(end);
            const r=p.addScaledVector(end,t).length();
            const w=ramp((band*1.3-r)/(.4*band))*ramp((.45*length-t)/fade)*ramp((t+.4*fade)/fade);
            if(w){rim.push(i);pad.push(w*gap)}
          }
        }
      }
      return {upper,lower,axis,b,c,end,rim,pad,ids:Uint32Array.from(indices),weights:Float32Array.from(weights)}
    });
    this.coverage=solver.pairs.filter(r=>panels.includes(r.item)||panels.includes(r.base));
    this.directions=directions.map(([part,against,side])=>{
      const item=resolve(part),base=resolve(against);
      const rule=solver.pairs.find(r=>r.item===item&&r.base===base);
      if(!rule||!panels.includes(item)||!panels.includes(base)||base.closed||rule.stitched||
         !['outside','inside','nearest'].includes(side))throw Error('请指定已登记的开放衣层对和方向 '+part+' / '+against);
      return {rule,side:side==='inside'?-1:side==='outside'?1:0}
    });
    for(const {rule,side} of this.directions)rule.side=side
  }
  apply(positions,twistGain=1,arcGain=1){
    const x=new Vector3(),y=new Vector3(),q=new Quaternion();
    let peak=0,clipped=0;
    for(const {upper,lower,axis,b,c:tip,end,rim,pad,ids,weights} of this.joints){
      const a=fit(this.rest,positions,upper),c=fit(this.rest,positions,lower);
      const twist=a.q.clone().invert().multiply(c.q);
      // At the middle of a twisted link, linear skinning contracts the
      // cross section by cos(theta/2). Recover that loss only inside the
      // support band, leaving the outer folds and the end fittings alone.
      const turn=(axis.x*twist.x+axis.y*twist.y+axis.z*twist.z)/Math.max(1e-6,Math.abs(twist.w));
      const radialScale=Math.sqrt(1+turn*turn)-1,band=this.band;
      // Twist about a link must not swing the crease plane across the elbow.
      const u=axis.clone().cross(axis.clone().applyQuaternion(twist)).normalize();
      const center=a.at(b).lerp(c.at(b),.5);
      const forward=axis.clone().addScaledVector(u,-axis.dot(u)).normalize();
      const inward=u.clone().cross(forward);
      // Redistribute angles around the hinge. An axial blend alone folds
      // the inside of the bend if a thick outer panel turns through 90°.
      const arc=Math.min(this.arc,(Math.PI-a.q.angleTo(c.q))*.42)*arcGain;
      for(let j=0;j<ids.length;j++){
        const i=ids[j];
        x.fromArray(this.rest,i).sub(b);
        const angle=Math.atan2(Math.abs(x.dot(inward)),x.dot(forward));
        const blend=1-clamp((angle-arc)/(Math.PI-2*arc));
        q.copy(a.q).slerp(c.q,blend);
        const t=x.dot(axis),radius=Math.sqrt(Math.max(0,x.lengthSq()-t*t));
        const lift=twistGain*Math.min(.2*band,radialScale*radius)*ramp(1.85-Math.abs(t)/band)*ramp(2.5-2*radius/band);
        if(lift>0)x.addScaledVector(y.copy(x).addScaledVector(axis,-t).normalize(),lift);
        x.applyQuaternion(q).add(center);
        y.fromArray(positions,i);
        const distance=x.distanceTo(y),shift=distance*weights[j];
        if(shift>this.limit)clipped++;
        peak=Math.max(peak,Math.min(this.limit,shift));
        y.lerp(x,shift>this.limit?this.limit/distance:weights[j]).toArray(positions,i)
      }
      if(rim.length){
        const origin=c.at(tip),d=end.clone().applyQuaternion(c.q);
        for(let j=0;j<rim.length;j++){
          const i=rim[j];
          x.fromArray(positions,i);
          y.copy(x).sub(origin);
          y.addScaledVector(d,-d.dot(y)).normalize();
          x.addScaledVector(y,pad[j]).toArray(positions,i)
        }
      }
    }
    return {peakMM:peak*1000,clipped}
  }
}
