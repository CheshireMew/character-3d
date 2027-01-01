// Bounded stretch projection on the fully posed input. Use the first pose
// of a continuous take, including any upstream fit and model-space scaling.
// Welded vertices and sewn pairs share a displacement, never a position.
export class StretchGuard {
  constructor(solver){
    const {positions,nodes,N,stitches}=solver;
    const group=this.group=new Uint32Array(N),locked=this.locked=new Uint8Array(N);
    for(const n of nodes){
      for(const i of n.ids)group[n.at+i]=n.at+n.groups[i];
      for(const i of n.options.pinned??[])locked[group[n.at+i]]=1;
      if(!n.targets.length||n.options.rigid)locked.fill(1,n.at,n.at+n.count)
    }
    for(const {a,b,links} of stitches)for(let k=0;k<links.length;k+=2){
      const i=group[a.at+links[k]],j=group[b.at+links[k+1]];
      locked[j]|=locked[i];group[i]=j
    }
    for(const n of nodes)for(const i of n.ids)group[n.at+i]=group[group[n.at+i]];
    const edges=new Float64Array(nodes.reduce((sum,n)=>sum+(n.targets.length&&!n.options.rigid?n.f.length*5:0),0));
    let used=0;
    for(const n of nodes){
      if(!n.targets.length||n.options.rigid)continue;
      const seen=new Set();
      for(let k=0;k<n.f.length;k++){
        const i=n.at+n.f[k],j=n.at+n.f[k%3===2?k-2:k+1];
        const a=group[i],b=group[j];
        if(a===b||(locked[a]&&locked[b]))continue;
        const key=Math.min(a,b)*N+Math.max(a,b);
        if(seen.has(key))continue;
        seen.add(key);
        const x=i*3,y=j*3;
        const d=Math.hypot(positions[x]-positions[y],positions[x+1]-positions[y+1],positions[x+2]-positions[y+2]);
        if(d<1e-7)continue;
        edges[used++]=x;edges[used++]=y;edges[used++]=3*a;edges[used++]=3*b;
        edges[used++]=Math.max(d*1.45,d+.0015)
      }
    }
    this.edges=edges.subarray(0,used);
    this.offset=new Float32Array(positions.length)
  }
  protectContacts(solver,original,locked=this.locked.slice()){
    // Mark the exact offending triangles after a rejected trial. Region.active
    // is the second 32-bit field of the kernel's four-word Region record.
    const {f,pairs,nodes,regions}=solver;
    f.marking(true);
    try{
      for(const [i,r] of pairs.entries()){
        if(r.after.crossings>original[i].crossings||r.after.inside>original[i].inside)solver.measure(r)
      }
    }finally{f.marking(false)}
    for(const n of nodes)for(const i of n.ids){
      const id=n.at+i;
      if(regions[id*4+1]===2)locked[this.group[id]]=1
    }
    return locked
  }
  project(solver,limit,locked=this.locked){
    const {positions:v,nodes}=solver;
    const {offset:u,edges:e,group}=this;
    u.fill(0);
    let worst=0,affected=0;
    // Iterate the local neighbourhood of violated edges after a full pass.
    // A final full pass picks up any constraints activated by propagation.
    const active=[];
    for(let pass=0;pass<(solver.bend||solver.drape?72:24);pass++){
      const full=pass%4===0;
      if(full)active.length=0;
      let peak=0;
      for(let t=0;t<(full?e.length:active.length);t+=full?5:1){
        const k=full?t:active[t],x=e[k],y=e[k+1],i=e[k+2],j=e[k+3],max=e[k+4];
        const dx=v[x]-v[y]+u[i]-u[j],dy=v[x+1]-v[y+1]+u[i+1]-u[j+1],dz=v[x+2]-v[y+2]+u[i+2]-u[j+2];
        const d2=dx*dx+dy*dy+dz*dz;
        if(d2<=max*max)continue;
        if(locked[i/3]&&locked[j/3])continue;
        if(full)active.push(k);
        const d=Math.sqrt(d2);
        if(!pass){worst=Math.max(worst,d-max);affected++}
        peak=Math.max(peak,d-max);
        const scale=(1-max/d)/(2-locked[i/3]-locked[j/3]);
        for(let side=0;side<2;side++){
          const a=side?j:i;
          if(locked[a/3])continue;
          const s=side?scale:-scale;
          const X=u[a]+dx*s,Y=u[a+1]+dy*s,Z=u[a+2]+dz*s;
          const r=X*X+Y*Y+Z*Z,m=r>limit*limit?limit/Math.sqrt(r):1;
          u[a]=X*m;u[a+1]=Y*m;u[a+2]=Z*m
        }
      }
      if(full&&peak<.00001)break
    }
    let max2=0;
    if(affected)for(const n of nodes)for(const id of n.ids){
      const i=3*(n.at+id),j=3*group[n.at+id];
      v[i]+=u[j];v[i+1]+=u[j+1];v[i+2]+=u[j+2];
      max2=Math.max(max2,u[j]**2+u[j+1]**2+u[j+2]**2)
    }
    return {affected,excessMM:worst*1000,offsetMM:Math.sqrt(max2)*1000}
  }
}
