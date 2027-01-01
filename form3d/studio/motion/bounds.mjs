// Ordered bounding volume hierarchy. Input order matters for contacts: changing
// tie-breaking or the order of corrections can change the pose. Keep adjacent
// colliders together; rebuild only the boxes when their bones move.
const group=8;
export class SphereBounds{
  constructor(count){
    this.count=count;
    this.xyz=new Float64Array(count*3);
    this.leaves=new Float64Array(6*Math.ceil(count/group));
    this.parents=new Float64Array(6*Math.ceil(count/(group*group)))
  }
  refit(balls,pad=0,scale=1,withRadius=true){
    if(balls.length!==this.count)throw Error('Collider topology changed');
    const xyz=this.xyz,leaf=this.leaves,top=this.parents;
    for(let i=0,k=0;i<balls.length;i+=group,k+=6){
      let x0=Infinity,y0=Infinity,z0=Infinity,x1=-Infinity,y1=-Infinity,z1=-Infinity;
      const end=Math.min(i+group,balls.length);
      for(let j=i;j<end;j++){
        const b=balls[j],{x,y,z}=b.p,r=withRadius?(b.r+pad)*scale:0;
        xyz[j*3]=x;xyz[j*3+1]=y;xyz[j*3+2]=z;
        x0=Math.min(x0,x-r);y0=Math.min(y0,y-r);z0=Math.min(z0,z-r);
        x1=Math.max(x1,x+r);y1=Math.max(y1,y+r);z1=Math.max(z1,z+r)
      }
      leaf[k]=x0;leaf[k+1]=y0;leaf[k+2]=z0;
      leaf[k+3]=x1;leaf[k+4]=y1;leaf[k+5]=z1;
      const p=Math.floor(i/(group*group))*6;
      if(i%(group*group)===0){for(let j=0;j<6;j++)top[p+j]=leaf[k+j]}
      else for(let j=0;j<3;j++){
        top[p+j]=Math.min(top[p+j],leaf[k+j]);
        top[p+3+j]=Math.max(top[p+3+j],leaf[k+3+j])
      }
    }
    return this
  }
  // Return the first index after a disjoint subtree. Requery at each leaf
  // boundary so a previous contact may push a particle into a new leaf.
  skip(i,x,y,z,r=0){
    if(i%group)return i;
    if(i%64===0&&outside(this.parents,(i>>6)*6,x,y,z,r))return i+64;
    return outside(this.leaves,(i>>3)*6,x,y,z,r)?i+group:i
  }
}
function outside(b,k,x,y,z,r){
  return x<b[k]-r||x>b[k+3]+r||y<b[k+1]-r||y>b[k+4]+r||z<b[k+2]-r||z>b[k+5]+r
}

// Compile immutable pair indices and upper bounds on their distances. Each
// runtime entry can still animate its clearance from zero to the bound.
export class PairQueries {
  constructor(count,pairs,unit=1,limits=pairs){
    this.tree=new SphereBounds(count);
    this.unit=unit;
    const chunks=[];
    for(let i=0;i<pairs.length;){
      const a=pairs[i],b=pairs[i+1]>>3,first=i;
      let reach=0;
      do{
        reach=Math.max(reach,limits[i+2]);
        i+=3
      }while(i<pairs.length&&pairs[i]===a&&(pairs[i+1]>>3)===b);
      chunks.push(a*3,b*6,first,i,reach*unit)
    }
    this.ranges=new Float64Array(chunks);
    this.skipped=0;this.total=0
  }
  deepest(balls,pairs,scale=1){
    const {xyz,leaves}=this.tree.refit(balls,0,scale,false),r=this.ranges;
    let peak=0,index=-1,skip=0;
    for(let i=0;i<r.length;i+=5){
      const a=r[i]|0,l=r[i+1]|0,first=r[i+2]|0,end=r[i+3]|0;
      const ax=xyz[a],ay=xyz[a+1],az=xyz[a+2];
      if(outside(leaves,l,ax,ay,az,r[i+4]*scale+1e-12)){skip+=end-first;continue}
      for(let k=first;k<end;k+=3){
        const b=pairs[k+1]*3,d=pairs[k+2]*this.unit*scale;
        const x=ax-xyz[b];
        if(Math.abs(x)>=d-peak)continue;
        const y=ay-xyz[b+1],z=az-xyz[b+2],len=x*x+y*y+z*z;
        if(len>=(d-peak)**2)continue;
        peak=d-Math.sqrt(len);index=k
      }
    }
    this.skipped+=skip/3;this.total+=pairs.length/3;
    return {depth:peak,index}
  }
}