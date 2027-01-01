// Per-vertex history lives in the same WASM arena as the BVH. Store the
// correction separately from the pose. No frame ever becomes the bind pose.
struct Memory {V pose,delta,transport; I face;};
static Memory* history;
API(temporal) void temporal(bool on){warm=on;}
// Adjacency is keyed by the welded vertex. UV copies can belong to
// different triangles, so every copy participates in each neighbourhood.
static I *copyNext,*affected;
API(historyBind) void historyBind(Memory* mem,I n,I triangles,I* rings){
 indexLeaves(triangles);
 offset=rings;incident=offset+n+1;copyNext=incident+triangles*3;affected=copyNext+n;liveSet=affected+n;
 for(I i=0;i<=n;i++)offset[i]=0;
 for(I i=0;i<n;i++)copyNext[i]=i;
 for(I i=0;i<n;i++)if(weld[i]!=~0u&&weld[i]!=i){
  copyNext[i]=copyNext[weld[i]];copyNext[weld[i]]=i;
 }
 for(I j=0;j<triangles;j++)for(I i:faces[j].id)offset[weld[i]]++;
 for(I i=1;i<=n;i++)offset[i]+=offset[i-1];
 for(I j=0;j<triangles;j++)for(I i:faces[j].id)incident[--offset[weld[i]]]=j;
 history=mem;
 for(I i=0;i<n;i++){history[i]={};force[i].weight=0;}
 // Use the largest incident triangle for a stable material frame at UV splits.
 for(I j=0;j<triangles;j++){
  auto& t=faces[j].id;
  float size=(p[t[1]]-p[t[0]]).cross(p[t[2]]-p[t[0]]).sq();
  for(I id:t){
   I k=weld[id];
   if(size>force[k].weight){force[k].weight=size;history[k].face=j+1;}
  }
 }
}
// Retain small immediate corrections. Limit only the abrupt component of
// relative motion. Contact validation still runs after this proposal.
API(damp) bool damp(I a,I b,float travel){
 bool moved=false;
 for(I i=a;i<b;i++)if(mobility[i]){
  const I k=weld[i];
  V d=p[i]-orig[i],prev=history[k].transport;
  V inc=d-prev;
  if(inc.sq()>travel*travel){
   d=prev+inc*(travel/len(inc.sq()));
   p[i]=orig[i]+d;
  }
  if(d.sq()>0)moved=true;
 }
 return moved;
}
static V unit(V v){return v*(1/len(max(1e-25f,v.sq())));}
static V transport(I i){
 auto& h=history[i];
 if(!h.face||h.delta.sq()<1e-13f)return {};
 auto& t=faces[h.face-1].id;
 V a=history[t[0]].pose,x=history[t[1]].pose-a,y=history[t[2]].pose-a;
 V X=orig[t[1]]-orig[t[0]],Y=orig[t[2]]-orig[t[0]];
 V z=x.cross(y),Z=X.cross(Y);
 if(min(z.sq(),Z.sq())<1e-21f||min(x.sq(),X.sq())<1e-16f)return {};
 z=unit(z);Z=unit(Z);x=unit(x);X=unit(X);
 return X*h.delta.dot(x)+Z.cross(X)*h.delta.dot(z.cross(x))+Z*h.delta.dot(z);
}
static bool risky(I j){
 const auto& t=faces[j].id;
 const I i=t[0],k=t[1],l=t[2];
 V x=orig[k]-orig[i],y=orig[l]-orig[i],n=x.cross(y);
 float s=n.sq();
 if(s<1e-21f)return false;
 V X=p[k]-p[i],Y=p[l]-p[i],N=X.cross(Y);
 return n.dot(N)<.085f*s||N.sq()>s*16||X.sq()>4*x.sq()||Y.sq()>4*y.sq()||(X-Y).sq()>4*(x-y).sq();
}
// During preview the exact solver's best-pose storage is idle. Use its
// first ceil(N / 32) words to track this frame's active representatives.
// liveSet, in contrast, also includes older corrections that are fading.
static I* previewSet;
static void markPreview(I i){previewSet[i>>5]|=1u<<(i&31);}

// During interpolation 'best' is scratch. Keep a dense rank table for
// the GPU and an integer readback packet there, beyond previewSet.
static unsigned short* ranks;
static I requested;
static bool compact,missed,freshPlan;
static I* packet;
API(planBegin) unsigned short* planBegin(I n){
 ranks=reinterpret_cast<unsigned short*>(reinterpret_cast<I*>(best)+n);
 __builtin_memset(ranks,0,n*sizeof(*ranks));
 requested=0;compact=missed=false;
 return ranks;
}
static void request(I i){
 if(!ranks[i]&&requested<65535)ranks[i]=++requested;
}
static void ring(I i){
 I k=i;
 do{request(k);k=copyNext[k];}while(k!=i);
 for(I j=offset[i];j<offset[i+1];j++)for(I v:faces[incident[j]].id)request(v);
}
API(planSeams) void planSeams(I* links,I count){
 for(I i=0;i<count;i++)ring(weld[links[i]]);
}
API(planSize) I planSize(I a,I n){
 // Include a second ring at the current moving contacts so a triangle
 // repair can spread to its immediate neighbours without another read.
 auto* near=reinterpret_cast<I*>(best);
 __builtin_memcpy(near,liveSet,((n+31)>>5)*sizeof(I));
 eachBit(liveSet,a,n,[&](I i){
  for(I j=offset[i];j<offset[i+1];j++)for(I v:faces[incident[j]].id){
   const I k=weld[v];near[k>>5]|=1u<<(k&31);
  }
 });
 eachBit(near,a,n,[](I i){ring(i);});
 packet=reinterpret_cast<I*>(best)+2*n;
 freshPlan=true;
 return requested;
}
API(unpackPose) bool unpackPose(I a,I n){
 if(packet[3])return false;
 if(freshPlan){
  __builtin_memset(p+a,0,(n-a)*sizeof(V));
  __builtin_memset(orig+a,0,(n-a)*sizeof(V));
  freshPlan=false;
 }
 for(I j=1;j<=requested;j++){
  I i=packet[j*4+3]-1;
  if(i<a||i>=n||ranks[i]!=j)return false;
  __builtin_memcpy(p+i,packet+4*j,sizeof(V));orig[i]=p[i];
 }
 compact=true;
 return true;
}
// A new repair can propagate beyond the gathered neighbourhood. Retry using
// the same feedback buffer before committing history, never a later pose.
static void checkRing(I i){
 if(!compact||missed)return;
 I k=i;
 do{
  if(!ranks[k]){missed=true;return;}
  k=copyNext[k];
 }while(k!=i);
 for(I j=offset[i];j<offset[i+1];j++)for(I v:faces[incident[j]].id)
  if(!ranks[v]){missed=true;return;}
}
API(retryPose) bool retryPose(I a,I n){
 if(!compact||!missed)return false;
 eachBit(previewSet,a,n,[](I i){area[i].active=0;});
 compact=missed=false;
 return true;
}
// Build in welded-vertex order, then consume in the original face order.
static void activeFaces(I a,I b,I l,I h,bool final=false){
 __builtin_memset(touched,0,((h-l+31)/32)*sizeof(I));
 auto include=[&](I i){
  const I k=weld[i];if(k==~0u)return;
  for(I j=offset[k];j<offset[k+1];j++){
   const I f=incident[j]-l;
   touched[f>>5]|=1u<<(f&31);
  }
 };
 if(final){for(I i=a;i<b;i++)if((p[i]-orig[i]).sq()!=0)include(i);}
 else eachBit(liveSet,a,b,[&](I i){if(area[i].active)include(i);});
}
// Prevent a fine triangle from turning inside out at an abrupt change in
// displacement. Smooth the offset only, never the authored vertex positions.
static bool regularize(I a,I b,I l,I h,bool final,bool sparse=false){
 const I words=(h-l+31)/32;
 if(!sparse)activeFaces(a,b,l,h,final);
 else for(I q=0;q<words;q++)touched[q]=0;
 if(sparse)eachBit(previewSet,a,b,[&](I i){
  for(I j=offset[i];j<offset[i+1];j++){
   const I f=incident[j]-l;
   touched[f>>5]|=1u<<(f&31);
  }
 });
 bool changed=false;
 for(I pass=0;pass<(final?40u:2u);pass++){
  I count=0;
  bool found=false;
  auto check=[&](I j){
   if((!final||sparse)&&!active(j))return;
   auto& t=faces[j].id;
   if(final&&!sparse&&(p[t[0]]-orig[t[0]]).sq()==0&&(p[t[1]]-orig[t[1]]).sq()==0&&(p[t[2]]-orig[t[2]]).sq()==0)return;
   if(!risky(j))return;
   found=true;
   touched[(j-l)>>5]|=1u<<((j-l)&31);
   V mean={};
   if(!final||pass<24){
    for(I i:t)mean=mean+(p[i]-orig[i])*(1.f/3.f);
    if(final&&pass>4)mean=mean*.86f;
   }
   for(I i:t){
    I w=weld[i];if(!mobility[w]||area[w].active==4)continue;
    if(!force[w].weight)affected[count++]=w;
    force[w].v=force[w].v+mean;force[w].weight+=1;
   }
  };
  // Only a changed vertex can make a previously valid triangle fail.
  // Enumerate the dirty bits in face order to preserve float accumulation.
  for(I q=0;q<words;q++){
   I bits=touched[q];touched[q]=0;
   for(;bits;bits&=bits-1)check(l+q*32+__builtin_ctz(bits));
  }
  if(!found)return changed;
  changed=true;
  for(I j=0;j<count;j++){
   const I k=affected[j];auto& s=force[k];
   V d=s.v*(1/s.weight);s={};
   I i=k;
   do{p[i]=orig[i]+d;i=copyNext[i];}while(i!=k);
   if(sparse)area[k].active=1;else activate(k);
   if(sparse){markPreview(k);checkRing(k);}
   for(I z=offset[k];z<offset[k+1];z++){
    const I f=incident[z]-l;
    touched[f>>5]|=1u<<(f&31);
   }
  }
 }
 if(sparse&&compact)missed=true;
 if(final)for(I j=l;j<h;j++)if(risky(j)){
  for(I i=a;i<b;i++)p[i]=orig[i];
  break;
 }
 return changed;
}
API(guard) bool guard(I a,I b,I l,I h){
 __builtin_memset(force+a,0,(b-a)*sizeof(Sum));
 return regularize(a,b,l,h,true);
}
API(remember) float remember(I n,bool compare){
 float peak=0;
 for(I i=0;i<n;i++){
  auto& h=history[i];
  const V d=p[i]-orig[i];
  if(compare&&weld[i]==i)peak=max(peak,(d-h.transport).sq());
  h.pose=orig[i];h.delta=d;
 }
 return len(peak);
}
API(predict) bool predict(I a,I b,float keep){
 bool active=false;
 for(I i=a;i<b;i++)if(weld[i]==i){
  V d=history[i].transport=transport(i);
  if(d.sq()>1e-12f)active=true;
 }
 if(!active)return false;
 for(I i=a;i<b;i++){
  force[i]={};if(!mobility[i])continue;
  const I k=weld[i];V d=history[k].transport;
  if(d.sq()>1e-12f){
   activate(k);
   p[i]=orig[i]+d*keep;
  }
 }
 return true;
}

// Remap the latest solved displacement to the current triangle frame.
// A patch that moved far relative to the actor loses its influence. Root
// travel itself is subtracted, so walking does not release the collar.
// Preview has no need for intermediate per-face scores or a second copy
// of the time history. Only validate the incident triangles of active points.
API(previewGuard) void previewGuard(I a,I b,I l,I h){
 // The accumulator is cleared at preview entry. regularize drains all
 // affected sums on every pass, including when a seam requests another pass.
 regularize(a,b,l,h,true,true);
}
// Refresh the candidate set when a new worker result arrives. Keep
// previous displacements as well until they have faded all the way out.
API(previewBegin) void previewBegin(I a,I n,V* target,bool refresh,bool saved){
 localized=mark=false;
 previewSet=reinterpret_cast<I*>(best);
 __builtin_memset(previewSet,0,((n+31)>>5)*sizeof(I));
 if(refresh){
  __builtin_memset(force+a,0,(n-a)*sizeof(Sum));
  for(I i=a;i<n;i++)area[i].active=0;
  for(I w=a>>5;w<(n+31)/32;w++)liveSet[w]=0;
  for(I i=a;i<n;i++)if(weld[i]==i&&(target[i].sq()>=1e-13f||history[i].delta.sq()>=1e-13f))
   liveSet[i>>5]|=1u<<(i&31);
 }
 if(!saved)__builtin_memcpy(orig+a,p+a,(n-a)*sizeof(V));
}
// After draining previewSet, reuse its scratch for one byte per 512
// vertices. These flags describe actual offsets, including seam repairs.
API(previewBlocks) unsigned char* previewBlocks(){return reinterpret_cast<unsigned char*>(best);}
API(previewCommit) float previewCommit(I a,I n){
 // Transport only reads the material frame of a displaced representative.
 // Capture its three input positions before reusing orig as output.
 eachBit(previewSet,a,n,[](I i){
  area[i].active=0;
  if(!history[i].face)return;
  for(I k:faces[history[i].face-1].id)history[k].pose=orig[k];
  liveSet[i>>5]|=1u<<(i&31);
 });
 previewSet=nullptr;
 eachBit(liveSet,a,n,[](I i){history[i].delta=p[i]-orig[i];});
 float peak=0;
 auto blocks=previewBlocks();
 __builtin_memset(blocks,0,(n+511)/512);
 // Between changes of plan all omitted points keep zero displacement.
 if(compact){
  compact=false;
  for(I j=1;j<=requested;j++){
   I k=packet[4*j+3]-1;
   V d=p[k]-orig[k];orig[k]=d;
   if(d.x||d.y||d.z){blocks[k>>9]=1;peak=max(peak,d.sq());}
  }
  return len(peak);
 }
 I i=a;
 // Four packed xyz vectors occupy three SIMD words. Store the exact
 // differences, computing lengths only in blocks with nonzero offsets.
 for(;i+4<=n;i+=4){
  auto in=reinterpret_cast<const float*>(p+i);
  auto out=reinterpret_cast<float*>(orig+i);
  const auto x=wasm_f32x4_sub(wasm_v128_load(in),wasm_v128_load(out));
  const auto y=wasm_f32x4_sub(wasm_v128_load(in+4),wasm_v128_load(out+4));
  const auto z=wasm_f32x4_sub(wasm_v128_load(in+8),wasm_v128_load(out+8));
  wasm_v128_store(out,x);wasm_v128_store(out+4,y);wasm_v128_store(out+8,z);
  if(wasm_v128_any_true(wasm_v128_or(x,wasm_v128_or(y,z)))){
   blocks[i>>9]=blocks[(i+3)>>9]=1;
   for(I k=i;k<i+4;k++)peak=max(peak,orig[k].sq());
  }
 }
 for(;i<n;i++){
  V d=p[i]-orig[i];orig[i]=d;peak=max(peak,d.sq());
  blocks[i>>9]=1;
 }
 return len(peak);
}
API(preview) bool preview(I a,I b,V* src,V* delta,float dx,float dy,float dz,float seconds,float limit){
 bool moved=false;
 for(I w=a>>5;w<(b+31)/32;w++)for(I bits=liveSet[w];bits;bits&=bits-1){
  I i=w*32+__builtin_ctz(bits);if(i<a||i>=b)continue;
  auto& s=history[i];
  if(s.delta.sq()<1e-13f&&delta[i].sq()<1e-13f){s.transport={};continue;}
  const V from=transport(i);
  V goal={};
  if(s.face&&delta[i].sq()>1e-13f){
   const auto& t=faces[s.face-1].id;
   V x=src[t[1]]-src[t[0]],y=src[t[2]]-src[t[0]];
   V X=orig[t[1]]-orig[t[0]],Y=orig[t[2]]-orig[t[0]];
   V z=x.cross(y),Z=X.cross(Y);
   if(min(z.sq(),Z.sq())>1e-21f&&min(x.sq(),X.sq())>1e-16f){
    z=unit(z);Z=unit(Z);x=unit(x);X=unit(X);
    V d=delta[i];
    float distance=len((orig[i]-src[i]-V{dx,dy,dz}).sq());
    float fade=max(0,min(1,(.075f-distance)/.05f));
    goal=(X*d.dot(x)+Z.cross(X)*d.dot(z.cross(x))+Z*d.dot(z))*fade;
   }
  }
  V change=goal-from;
  const float step=.026f*seconds;
  if(change.sq()>step*step)change=change*(step/len(change.sq()));
  V d=from+change;
  if(d.sq()>limit*limit)d=d*(limit/len(d.sq()));
  s.transport=d.sq()<1e-13f?V{}:d;
  if(s.transport.sq()>0){
   area[i].active=1;markPreview(i);moved=true;
   if(mobility[i]){
    I k=i;
    do{p[k]=orig[k]+s.transport;k=copyNext[k];}while(k!=i);
   }
  }
 }
 return moved;
}
