import * as T from 'three';

// Fit02 take 19. Only the bangs and the upper curl use a vertex field.
// Free lengths follow the fitted skeleton, including collisions.
function spring(hz, damping) {
  let x, v=0, from;
  const w=2*Math.PI*hz;
  return (goal,dt)=>{
    if(!dt||from===undefined){v=0; return from=x=goal}
    const steps=Math.ceil(dt*240), h=dt/steps;
    for(let i=1;i<=steps;i++){
      const q=from+(goal-from)*i/steps;
      v+=h*(w*w*(q-x)-2*damping*w*v);
      x+=v*h;
    }
    from=goal;
    return x;
  };
}

const field=`
  if(nxFitFollow){
    vec3 a=position*1000.;
    float r=abs(a.x), sideSign=sign(a.x);
    float pin=smoothstep(33.,71.,length(a-vec3(92.,1554.,99.)));
    float bang=smoothstep(108.,142.,a.z)*(1.-smoothstep(43.,79.,r))
              *(1.-smoothstep(1491.,1577.,a.y));
    float frontSweep=smoothstep(38.,97.,a.z);
    float temple=frontSweep*smoothstep(23.,75.,r)*(1.-smoothstep(106.,143.,r));
    float outside=smoothstep(78.,164.,r)*(1.-.73*frontSweep);
    float xMove=pin*bang*nxLocks.x;
    float outward=max(0.,sideSign*xMove);
    float inward=max(0.,-sideSign*xMove);
    float up=nxLocks.y*.14*bang*pin;
    p.x+=xMove;
    p.y+=.0043*xMove*xMove+.29*outward*outside+up*(up>0.?1.:.64);
    p.z+=inward*(.82*temple+.29*bang)+.18*outward*outside;
    // Bend the characteristic curl around the stem; keep its silhouette.
    float high=smoothstep(1675.,1719.,a.y);
    vec2 stem=vec2(-30.,1675.);
    float angle=high*nxCrest.x;
    vec2 d=a.xy-stem;
    p.xy+=mat2(cos(angle),sin(angle),-sin(angle),cos(angle))*d-d;
    p.y+=high*nxCrest.y;
    p.z+=high*nxCrest.z;
  }
`;

export function installFringe(actor){
  const {rig,parts}=actor;
  const m=parts.Hair.material, prior=m.onBeforeCompile, key=m.customProgramCacheKey();
  const locks=new T.Vector2(),crest=new T.Vector3();
  m.customProgramCacheKey=()=>key+'-fit02-fringe';
  m.onBeforeCompile=function(shader,renderer){
    prior.call(this,shader,renderer);
    const hook='p.z+=max(0.,tuck-k*move*.62)*cheek+abs(sweep)*11.;';
    if(!shader.vertexShader.includes(hook)||!shader.uniforms.nxFitFollow)throw Error('Fit02 发束动态入口不匹配');
    Object.assign(shader.uniforms,{nxLocks:{value:locks},nxCrest:{value:crest}});
    shader.vertexShader='uniform vec2 nxLocks; uniform vec3 nxCrest;\n'+
      shader.vertexShader.replace(/nxPageLag\.([xy])/g,'(nxFitFollow?.31*nxPageLag.$1:nxPageLag.$1)')
        .replace('nxPageLag.w','(nxFitFollow?0.:nxPageLag.w)')
        .replace(hook,hook+field);
  };
  m.needsUpdate=true;
  const anchor=new T.Vector3(),origin=new T.Vector3();
  const limit=(n,r)=>r*Math.tanh(n/r);
  const bangs=spring(3.36,.53),gravity=spring(2.03,.46);
  const bounce=spring(2.21,.37);
  const tuft=spring(2.42,.29),tuftLift=spring(3.13,.32),tuftZ=spring(2.94,.36);
  return ({dt,yaw,pitch,roll})=>{
    const h=dt;
    rig.Head.getWorldPosition(anchor);
    if(!h)origin.copy(anchor);
    anchor.sub(origin).multiplyScalar(1000);
    const y=yaw*Math.PI/180,z=roll*Math.PI/180,x=pitch*Math.PI/180;
    const dx=anchor.x*Math.cos(y)-anchor.z*Math.sin(y),dy=anchor.y;
    const lean=gravity(z,h);
    const bang=.50*dx+85*y+39*z;
    const vertical=dy-49*x;
    const rise=limit(1.45*(bounce(vertical,h)-vertical),16);
    locks.set(limit(bangs(bang,h)-bang-32*lean,7.4),rise);
    const front=anchor.z-110*x;
    const spin=dx*.0046+.76*y-z;
    crest.set(limit(1.78*(spin-tuft(spin,h)),.43),
      limit(.55*(tuftLift(dy,h)-dy),7),limit(tuftZ(front,h)-front,14));
  };
}

export function installCurls(actor,state){
  const hair=actor.hairRig;
  if(!hair)throw Error('Fit02 spring skeleton missing');
  const groups=new Map();
  for(const {node} of hair.joints){
    const m=/^HairSpring_(Side|Back)_(\d+)_(\d+)$/.exec(node.name);
    if(!m)continue;
    const id=m[1]+m[2],back=m[1]==='Back';
    if(!groups.has(id))groups.set(id,{joints:[],back});
    groups.get(id).joints.push({node,index:Number(m[3]),
      filtered:new T.Quaternion(),result:new T.Quaternion()});
  }
  if(!groups.size)throw Error('No Fit02 side or rear joints');
  for(const {joints} of groups.values())joints.sort((a,b)=>a.index-b.index);
  const native=hair.step.bind(hair);
  const still=new T.Quaternion(),target=new T.Quaternion(),chain=new T.Quaternion();
  const rel=new T.Quaternion(),inv=new T.Quaternion(),head=actor.rig.Head;
  const bind=head.getWorldQuaternion(new T.Quaternion());
  const bindInv=bind.clone().invert(),now=new T.Quaternion(),carry=new T.Quaternion();
  const axes=new T.Euler(0,0,0,'YXZ'),offset=new T.Quaternion();
  const limit=(x,max)=>max*Math.tanh(x/max);
  let ready=false;
  hair.step=dt=>{
    native(dt);
    if(!state.follow){ready=false;return}
    dt=state.dt;
    head.getWorldQuaternion(now);
    if(!ready||!dt||dt>.1){
      for(const {joints} of groups.values()){
        chain.identity();
        for(const j of joints){
          chain.multiply(j.node.quaternion);
          j.filtered.copy(chain);j.result.copy(chain);
        }
      }
      carry.copy(now);ready=true;return;
    }
    // A short, non-oscillating lag expressed in head bind coordinates. It
    // acts at the hanging point so the curl travels with the lock.
    carry.slerp(now,-Math.expm1(-dt/.085));
    rel.copy(bind).multiply(inv.copy(now).invert()).multiply(carry).multiply(bindInv);
    axes.setFromQuaternion(rel,'YXZ');
    for(const {joints,back} of groups.values()){
      const lag=back?.054:.045;
      const lateral=limit(.29*axes.y+.43*axes.z,.035);
      offset.setFromEuler(axesFor(.31*axes.x,.19*axes.y,lateral));
      chain.identity();
      for(const j of joints){
        // Filter cumulative orientations to keep the last two segments of
        // each lock together. Large contact spikes roll off smoothly.
        chain.multiply(j.node.quaternion);
        const angle=still.angleTo(chain);
        const max=(back?.080:.070)+.012*Math.min(2,j.index);
        const scale=angle<1e-6?1:limit(angle,max)/angle;
        target.identity().slerp(chain,scale).premultiply(offset);
        j.filtered.slerp(target,-Math.expm1(-dt/(lag+.007*j.index)));
        j.result.slerp(j.filtered,-Math.expm1(-dt/.032));
      }
      let parent=null;
      for(const j of joints){
        if(parent)j.node.quaternion.copy(parent).invert().multiply(j.result).normalize();
        else j.node.quaternion.copy(j.result);
        parent=j.result;
      }
      joints[0].node.updateMatrixWorld(true);
    }
  };
  const eu=new T.Euler(0,0,0,'YXZ');
  function axesFor(x,y,z){return eu.set(limit(x,.027),limit(y,.026),z,'YXZ')}
}
