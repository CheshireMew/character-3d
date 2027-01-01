import {Vector3,DataTexture,FloatType,RGBAFormat} from 'three';

// Fit02's sewn bell (closed 16 x 4) and train (open 13 x 8). On the
// layered cut, the loose lining has its own displacement and velocity.
// x is the offset from the posed, gravity-draped cloth, in world metres.
export class Skirt {
  constructor(cloth){
    this.cells=[];this.edges=[];
    this.layered=!!cloth.settings.layeredSkirt;
    this.lining=[];
    this.state=[];
    const cells=cloth.cells;
    for(const c of cells){
      const [,panel,row,col]=c.name.split('.');
      if(panel!=='Train'&&panel!=='Skirt')continue;
      const train=panel==='Train',u=+row/(train?7:3);
      const freedom=Math.pow(u,.82);
      c.drape={
        slot:(+col+16*(+row+(train?0:8)))*4,
        prev:new Vector3(),drive:new Vector3(),inv:freedom,
        // Pendulum restoring force and internal damping. The waist is pinned.
        omega:train?11.8-7*freedom:20-9*freedom,
        drag:train?2.35:2.9,
        inertia:c.gain*(train?1.64:1.53)
      };
      c.max=(train?.169:.039)*freedom;
      if(this.layered){
        // The bustle supports the back centre; the two free wings
        // bend more slowly. Avoid drag pulling the train into its stop
        // during steady travel. Air damping acts on oscillation instead.
        const d=c.drape,wing=Math.pow(Math.abs(+col-6)/6,1.5);
        d.inertia=c.gain*(train?(.76+.19*wing):.89);
        d.omega=train?12.6-(5.7+1.12*wing)*freedom:21.-8.4*freedom;
        d.drag=train?1.05+.29*wing:1.55;
        d.air=train?2.05-.5*wing:1.8;
        if(train){
          const gauze={cell:c,x:new Vector3(),v:new Vector3(),lag:new Vector3()};
          this.lining.push(gauze);
          this.state.push(gauze.x,gauze.v)
        }
      }
      this.cells.push(c)
    }
    for(const [i,j,w] of cloth.p.data.links){
      const a=cells[i],b=cells[j];
      if(!a.drape||!b.drape||!(a.drape.inv+b.drape.inv))continue;
      // Warp, weft and the more compliant bias / two-row bending links.
      this.edges.push({a,b,axis:new Vector3(),weight:w})
    }
  }
  reset(){for(const v of this.state)v.set(0,0,0)}
  step({h,steps},scale){
    const delta=new Vector3();
    for(const c of this.cells){
      const d=c.drape;
      // Spread the change of carrier velocity across the step. Drag is
      // relative to the air, so the tail also trails a steady walk.
      d.drive.multiplyScalar(1/steps);
      d.drive.addScaledVector(c.speed,-d.drag*d.inv*h);
      d.drive.y*=.58;
      d.damp=1/(1+h*(d.drag+(d.air??0)+(.48+.56*(1-d.inv))*d.omega))
    }
    for(const e of this.edges){
      e.rest=e.axis.subVectors(e.a.sum,e.b.sum).length();
      e.alpha=.000085/(e.weight*e.weight*h*h)
    }
    for(let k=0;k<steps;k++){
      for(const c of this.cells){
        const d=c.drape;
        d.prev.copy(c.x);
        let spring=d.omega*d.omega;
        if(this.layered&&d.inv){
          // The tension of the generous folds rises as they straighten.
          // Absorb a long stride progressively, before the safety stop.
          const strain=Math.max(0,c.x.length()/(c.max*scale)-.44);
          spring*=1+11*strain*strain;
        }
        c.v.add(d.drive).addScaledVector(c.x,-h*spring).multiplyScalar(d.damp);
        c.x.addScaledVector(c.v,h)
      }
      // Stretch resists extension more strongly than compression: gathered
      // fabric can buckle. Measure against this pose, not a rigid bind pose.
      for(const e of this.edges)e.lambda=0;
      for(let pass=0;pass<3;pass++)for(const e of this.edges){
        const {a,b,axis,rest}=e;
        delta.copy(axis).add(a.x).sub(b.x);
        const len=delta.length();
        if(len<1e-7)continue;
        const wa=a.drape.inv,wb=b.drape.inv,alpha=e.alpha*(len<rest?5:1);
        const impulse=(rest-len-alpha*e.lambda)/(wa+wb+alpha);
        e.lambda+=impulse;
        a.x.addScaledVector(delta,wa*impulse/len);
        b.x.addScaledVector(delta,-wb*impulse/len)
      }
      for(const c of this.cells){
        c.x.clampLength(0,c.max*scale);
        c.v.subVectors(c.x,c.drape.prev).multiplyScalar(1/h)
      }
      // A second, lighter sheet follows the same carrier. A damped
      // tether limits relative travel to the clearance of the lining.
      for(const g of this.lining){
        const c=g.cell,d=c.drape;
        if(!d.inv)continue;
        const w=d.omega*.82;
        g.lag.subVectors(c.x,g.x);
        g.v.addScaledVector(d.drive,1.19).addScaledVector(g.x,-h*w*w)
          .addScaledVector(g.lag,55*h).multiplyScalar(1/(1+h*(3.4+.64*w)));
        g.x.addScaledVector(g.v,h);
        g.lag.subVectors(g.x,c.x).clampLength(0,.046*d.inv*scale);
        g.x.addVectors(c.x,g.lag)
      }
    }
  }
  // Use a shared, continuous field across shell, lining, seam duplicates and
  // trim. Only the fitted renderer needs this: plain skinning uses the joints.
  surface(){
    const rows=this.layered?20:12;
    const data=new Float32Array(16*rows*4),map=new DataTexture(data,16,rows,RGBAFormat,FloatType);
    this.fitted=true;
    return {map,sync:()=>{
      for(const c of this.cells)c.x.toArray(data,c.drape.slot);
      for(const g of this.lining)g.lag.subVectors(g.x,g.cell.x).toArray(data,16*12*4+g.cell.drape.slot);
      map.needsUpdate=true
    },dispose:()=>{this.fitted=false;map.dispose()}}
  }
}

export const skirtShader=`
uniform highp sampler2D nxDrape;
#if defined(NX_LAYERED) && NX_GROUP == 14
attribute float _nxflutter;
#endif
vec3 drapeGrid(vec2 uv,bool train,int row){
  ivec2 a=ivec2(floor(uv)),b=a+1;
  b.x=train?min(b.x,12):b.x%16;
  b.y=min(b.y,train?7:11);
  a.y+=row;b.y+=row;
  vec2 f=fract(uv);
  return mix(mix(texelFetch(nxDrape,a,0).xyz,texelFetch(nxDrape,ivec2(b.x,a.y),0).xyz,f.x),
             mix(texelFetch(nxDrape,ivec2(a.x,b.y),0).xyz,texelFetch(nxDrape,b,0).xyz,f.x),f.y);
}
// Bind-space coordinates avoid discontinuous four-bone weights at the
// lace and at the centre back. The train tapers towards its two tips.
vec3 drapeAt(vec3 p,bool train){
  float angle=atan(p.x,p.z-.069);
  vec2 ring=vec2(mod(angle*2.5464791+16.,16.),8.+clamp((1.-p.y)*12.3,.0,3.));
  vec3 bell=drapeGrid(ring,false,0);
  if(!train)return bell;
  float opening=1.18+.43*smoothstep(.03,.57,p.y)+.9*smoothstep(.59,1.,p.y);
  float u=clamp(6.+6.*atan(p.x,.069-p.z)/opening,0.,12.);
  float v=clamp((1.-p.y)*7.+(1.-smoothstep(.62,.95,p.y))*.83,0.,7.);
  vec3 tail=drapeGrid(vec2(u,v),true,0);
  #if defined(NX_LAYERED) && NX_GROUP == 14
    tail+=_nxflutter*drapeGrid(vec2(u,v),true,12);
  #endif
  return mix(tail,bell,smoothstep(.63,.88,p.y));
}
// Follow the rear contour of each leg, easing away above the knee. The
// waist must never be displaced by a retreating foot. At the front, keep
// the clearance of the fitted pose if the lace swings towards a thigh.
void drapeLeg(inout vec3 q,vec3 original,vec3 p,vec3 knee,vec3 foot,float side,bool train){
  vec3 hip=vec3(side*.065,0.,0.);
  float along=clamp(-q.y/max(.08,-knee.y),0.,1.);
  float lower=clamp((knee.y-q.y)/max(.10,knee.y-foot.y),0.,1.);
  vec3 centre=mix(mix(hip,knee,along),foot,lower);
  float radius=.084-.021*along+.044*smoothstep(.59,1.,lower);
  float dx=abs(q.x-centre.x);
  float span=1.-smoothstep(.38*radius,1.65*radius,dx);
  if(train){
    float back=(1.-smoothstep(-.04,.058,p.z))*(1.-smoothstep(.66,.86,p.y));
    float gap=q.z-centre.z+radius;
    float push=.5*(gap+sqrt(gap*gap+.0004));
    q.z-=span*back*push;
  }
  float front=smoothstep(.089,.16,p.z)*(1.-smoothstep(.85,.96,p.y));
  q.z+=span*front*max(0.,min(original.z,centre.z+radius)-q.z);
  #ifdef NX_LAYERED
    // Ease the stiff bell and its lace over the advancing thigh.
    // Keep the entire rest pose intact, including the waist.
    if(!train){
      float stride=smoothstep(.025,.165,knee.z);
      float cover=(1.-smoothstep(.80,.946,p.y))*smoothstep(.03,.145,p.z);
      float sideGap=max(0.,1.-dx*dx/.017);
      float clearance=centre.z+radius+.025;
      q.z+=stride*cover*sideGap*max(0.,clearance-q.z);
    }
  #endif
}
`;
