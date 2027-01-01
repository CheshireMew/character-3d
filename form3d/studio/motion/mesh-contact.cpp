// clang++ --target=wasm32 -O3 -msimd128 -mbulk-memory -nostdlib -fno-builtin -ffp-contract=off
// -Wl,--no-entry -Wl,--export-memory -Wl,--export=__heap_base -Wl,--strip-all
// Topology and the BVH allocation survive between frames. Positions are metres.
#include <wasm_simd128.h>
using I=unsigned;
static float min(float x,float y){return x<y?x:y;}
static float max(float x,float y){return x>y?x:y;}
static float abs(float v){return __builtin_fabsf(v);}
static float len(float v){return __builtin_sqrtf(v);}
struct V {
 float x,y,z;
 float at(int k)const{return k==0?x:k==1?y:z;}
 V operator+(V b)const{return {x+b.x,y+b.y,z+b.z};}
 V operator-(V b)const{return {x-b.x,y-b.y,z-b.z};}
 V operator*(float k)const{return {x*k,y*k,z*k};}
 float dot(V b)const{return x*b.x+y*b.y+z*b.z;}
 float sq()const{return dot(*this);}
 V cross(V b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
};
struct Box {
 V l,h;
 void point(V q){
  l={min(l.x,q.x),min(l.y,q.y),min(l.z,q.z)};
  h={max(h.x,q.x),max(h.y,q.y),max(h.z,q.z)};
 }
 bool touches(const Box& b)const{
  // Compare xyz in parallel. Storage for both trees and face boxes has
  // a trailing word; the fourth lane never participates in the result.
  v128_t a=wasm_f32x4_gt(wasm_v128_load(&l),wasm_v128_load(&b.h));
  v128_t c=wasm_f32x4_gt(wasm_v128_load(&b.l),wasm_v128_load(&h));
  return !(wasm_i32x4_bitmask(wasm_v128_or(a,c))&7);
 }
 float distance(V p)const{
  float x=max(0,max(l.x-p.x,p.x-h.x)),y=max(0,max(l.y-p.y,p.y-h.y)),z=max(0,max(l.z-p.z,p.z-h.z));
  return x*x+y*y+z*z;
 }
};
struct Face{I id[3];};
struct Node{Box box;I first,last,left,right,active,coverage;};
struct Hit{I count,inside,cloth,base;float depth;};
struct Sum{V v;float weight;};
static V *p,*orig,*best;
static I *idx,*weld,nextNode;
static Face* faces;
static Node* tree;
static Box* bounds;
static Sum* force;
static float* mobility;
static Hit* hit;
static I traceLimit;

// Test both separating planes in four lanes before the scalar edge
// tests. The subtractions and products follow the scalar expression.
using L=float __attribute__((vector_size(16)));
struct Wide {
 L x,y,z;
 static Wide splat(V v){return {L{}+v.x,L{}+v.y,L{}+v.z};}
 Wide operator-(Wide b)const{return {x-b.x,y-b.y,z-b.z};}
 Wide cross(Wide b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 L dot(Wide b)const{return x*b.x+y*b.y+z*b.z;}
};
struct Batch {
 Wide v[3];
 void set(I i,I last){
  for(I j=0;j<3;j++){
   V a=p[faces[idx[i]].id[j]],b=p[faces[idx[i+1]].id[j]],c=p[faces[idx[i+2]].id[j]];
   V d=i+3<last?p[faces[idx[i+3]].id[j]]:a;
   v[j]={{a.x,b.x,c.x,d.x},{a.y,b.y,c.y,d.y},{a.z,b.z,c.z,d.z}};
  }
 }
 I candidates(I i)const{
  const auto& t=faces[i].id;
  V o=p[t[0]];Wide a=Wide::splat(o),u=Wide::splat(p[t[1]]-o),w=Wide::splat(p[t[2]]-o);
  Wide x=v[0]-a,y=v[1]-a,z=v[2]-a;
  Wide n=(y-x).cross(z-x);
  L nn=n.dot(n),eps=(L)wasm_f32x4_sqrt(nn)*1.e-8f;
  L da=-n.dot(x),db=n.dot(u-x),dc=n.dot(w-x);
  auto pos=(da>eps)|(db>eps)|(dc>eps),neg=(da<-eps)|(db<-eps)|(dc<-eps);
  auto valid=nn>=1.e-26f;
  auto coplanar=~(pos|neg);
  if(!wasm_v128_any_true((coplanar|(pos&neg))&valid))return 0;
  Wide m=u.cross(w);L mm=m.dot(m),e=(L)wasm_f32x4_sqrt(mm)*1.e-8f;
  L a1=m.dot(x),b1=m.dot(y),c1=m.dot(z);
  auto straddle=((a1>e)|(b1>e)|(c1>e))&((a1<-e)|(b1<-e)|(c1<-e));
  return wasm_i32x4_bitmask((coplanar|(pos&neg&straddle))&valid&(mm>=1.e-26f));
 }
};
static Batch* packs;
static I *owner,packCount;
static_assert(sizeof(Batch)==144 && sizeof(Node)==48,"Update mesh-kernel arena strides");
static I slot(I first){return (first/3)%packCount;}

struct Score{int count;float depth;};
struct Trial{Score current,saved;};
struct Region{I parent,active;Score delta;};
static Region* area;
static Trial *faceCost,*vertexCost;
// Per-instance scratch, in original face order, shared by successive layers.
static I *touched;
static bool localized,mark,warm,coupled;
// Only reuse negatives within the current input pose. High bit = any
// edited vertex below a node. Other bits conservatively record which
// opposing surface crossed that subtree during the original scan.
// A mask collision can only make us visit more nodes.
constexpr I dirty=1u<<31;
static bool recording,recorded,reversePass;
static I maskA,maskB;
static I* candidates;
static I token(I node){return 1u<<(node%31);}
static bool moved(I i){
 auto& t=faces[i].id;
 for(I id:t)if(p[id].x!=orig[id].x||p[id].y!=orig[id].y||p[id].z!=orig[id].z)return true;
 return false;
}
static I find(I a){
 while(area[a].parent!=a){area[a].parent=area[area[a].parent].parent;a=area[a].parent;}
 return a;
}
static void score(Trial& t,float depth){t.current.count++;t.current.depth+=depth;}
static bool accept(I i){
 Score s=area[find(i)].delta;
 return s.count<0||(s.count==0&&(s.depth<0||(warm&&s.depth==0)));
}
static void add(I v,Trial& t){
 auto& s=area[find(v)].delta;
 s.count+=t.current.count-t.saved.count;s.depth+=t.current.depth-t.saved.depth;
}
static bool active(I i){
 auto& a=faces[i].id;
 return area[weld[a[0]]].active||area[weld[a[1]]].active||area[weld[a[2]]].active;
}

extern "C" {
#define API(n) __attribute__((export_name(#n)))
API(bind) void bind(V* pos,V* saved,V* candidate,Face* f,I* order,I* groups,Node* nodes,Box* boxes,Sum* sums,float* movable,Region* regions,Trial* fc,Trial* vc,I* scratch,Batch* batches,I* tags,I capacity){
 packs=batches;owner=tags;packCount=capacity;
 touched=scratch;
 area=regions;faceCost=fc;vertexCost=vc;
 p=pos;orig=saved;best=candidate;faces=f;idx=order;weld=groups;tree=nodes;bounds=boxes;force=sums;mobility=movable;nextNode=1;
}
// All three coordinates use identical min/max operations. Never store
// the fourth scratch lane into the next box or a traversal index.
static inline void xyz(V& v,v128_t t){
 wasm_v128_store64_lane(&v,t,0);
 wasm_v128_store32_lane(&v.z,t,2);
}
static inline void setBounds(Box& b,v128_t lo,v128_t hi){
 xyz(b.l,lo);xyz(b.h,hi);
}
static inline void boundFace(I i){
 const auto& t=faces[i].id;
 auto a=wasm_v128_load(p+t[0]),b=wasm_v128_load(p+t[1]),c=wasm_v128_load(p+t[2]);
 setBounds(bounds[i],wasm_f32x4_pmin(wasm_f32x4_pmin(a,b),c),wasm_f32x4_pmax(wasm_f32x4_pmax(a,b),c));
}
static float center(I j,int k){
 auto& f=faces[j].id;
 return p[f[0]].at(k)+p[f[1]].at(k)+p[f[2]].at(k);
}
static I build(I a,I b,int depth){
 I i=nextNode++;auto& n=tree[i];
 n.first=a;n.last=b;n.left=n.right=0;
 if(b-a<=5)return i; // One SIMD batch and at most one scalar tail.
 V lo=p[faces[idx[a]].id[0]];Box box={lo,lo};
 for(I j=a;j<b;j++)for(I k:faces[idx[j]].id)box.point(p[k]);
 V s=box.h-box.l;
 int axis=s.x>s.y?(s.x>s.z?0:2):(s.y>s.z?1:2);
 float mid=(box.l.at(axis)+box.h.at(axis))*1.5f;
 I cut=a;
 for(I j=a;j<b;j++)if(center(idx[j],axis)<mid){
  I t=idx[j];idx[j]=idx[cut];idx[cut++]=t;
 }
 if(cut<=a+(b-a)/10||cut>=b-(b-a)/10||depth>32)cut=(a+b)/2;
 n.left=build(a,cut,depth+1);n.right=build(cut,b,depth+1);return i;
}
API(make) I make(I start,I count){
 for(I j=start;j<start+count;j++)idx[j]=j;
 return build(start,start+count,0);
}
API(treeSize) I treeSize(){return nextNode;}
static I *parent;
API(useMask) void useMask(I* m){
 candidates=m;
 // WebGPU writes leaves only. Fold nonempty masks in reverse preorder
 // without loading every node's box and children into the CPU cache.
 if(m&&parent){
  for(I i=nextNode-1;i>0;i--)if(m[i]&&parent[i])m[parent[i]]|=m[i];
  return;
 }
 if(m)for(I i=nextNode-1;i>0;i--){
  auto& n=tree[i];if(n.left)m[i]=m[n.left]|m[n.right];
 }
}
API(local) void local(bool enabled){localized=enabled;}
static I *offset,*incident,*leaf,*liveSet;
// Exact passes use the preview bitset as a conservative list of touched
// representatives. Re-scans can clear active without losing any new hits.
static inline void activate(I i){
 area[i].active=1;liveSet[i>>5]|=1u<<(i&31);
}
// Use only the unused tail of the node arena. Extremely unbalanced trees
// can always take the original bottom-up path without extra storage.
static void indexLeaves(I triangles){
 leaf=parent=nullptr;
 if((2*triangles+2-nextNode)*sizeof(Node)<(triangles+nextNode)*sizeof(I))return;
 leaf=reinterpret_cast<I*>(tree+nextNode);parent=leaf+triangles;
 __builtin_memset(parent,0,nextNode*sizeof(I));
 for(I i=1;i<nextNode;i++){
  const auto& n=tree[i];
  if(n.left)parent[n.left]=parent[n.right]=i;
  else for(I j=n.first;j<n.last;j++)leaf[idx[j]]=i;
 }
}
static void refitNode(I i,bool sparse){
 Node& n=tree[i];
 if(!recorded)n.coverage=0;
 if(n.left){
  if(!sparse||tree[n.left].active)refitNode(n.left,sparse);
  if(!sparse||tree[n.right].active)refitNode(n.right,sparse);
  n.active=tree[n.left].active|tree[n.right].active;
  if(localized&&!n.active)return;
  n.coverage=(n.coverage&~dirty)|((tree[n.left].coverage|tree[n.right].coverage)&dirty);
  const Box& l=tree[n.left].box;const Box& r=tree[n.right].box;
  setBounds(n.box,wasm_f32x4_pmin(wasm_v128_load(&l.l),wasm_v128_load(&r.l)),
                  wasm_f32x4_pmax(wasm_v128_load(&l.h),wasm_v128_load(&r.h)));
 }else{
  // A point can only be moved by a preceding contact, which marks its
  // welded id. Keep the last exact box of every untouched triangle.
  n.active=0;
  if(n.first==n.last)return;
  bool edits=false;
  for(I j=n.first;j<n.last;j++){
   I id=idx[j];
   if(localized&&!active(id))continue;
   n.active=1;
   if(recorded||localized)boundFace(id);
   if(recorded&&!edits)edits=moved(id);
  }
  if(!n.active)return;
  if(n.last-n.first>=3)owner[slot(n.first)]=0;
  if(edits)n.coverage|=dirty;
  else if(!localized)n.coverage&=~dirty;
  const Box& first=bounds[idx[n.first]];
  auto lo=wasm_v128_load(&first.l),hi=wasm_v128_load(&first.h);
  for(I j=n.first+1;j<n.last;j++){
   const Box& b=bounds[idx[j]];
   lo=wasm_f32x4_pmin(lo,wasm_v128_load(&b.l));hi=wasm_f32x4_pmax(hi,wasm_v128_load(&b.h));
  }
  setBounds(n.box,lo,hi);
 }
 // Active flags are consulted only after a localized refit. Leave full
 // refits unmarked, so a later sparse pass can clear just its last paths.
 if(!localized)n.active=0;
}
extern "C++" {
template<class Fn> static void eachBit(const I* set,I a,I b,Fn fn){
 for(I w=a>>5;w<(b+31)/32;w++)for(I bits=set[w];bits;bits&=bits-1){
  const I i=w*32+__builtin_ctz(bits);
  if(i>=a&&i<b)fn(i);
 }
}
}
static void clearPaths(I i){
 auto& node=tree[i];
 if(!node.active)return;
 node.active=0;
 if(node.left){clearPaths(node.left);clearPaths(node.right);}
}
API(refit) void refit(I root,I a,I b){
 // Before the initial scan, visit triangles in mesh order for coherent
 // position reads. Each leaf still folds its bounds in the original BVH order.
 if(!recorded&&!localized)
  for(I j=tree[root].first;j<tree[root].last;j++)boundFace(j);
 if(!recorded||!leaf||a>=b){refitNode(root,false);return;}
 // Preorder puts each subtree in a contiguous interval. Rebuild exactly
 // the paths above active faces, including all welded copies at UV splits.
 auto path=[&](I k){
  if(k==~0u)return;
  for(I j=offset[k];j<offset[k+1];j++)
   for(I i=leaf[incident[j]];!tree[i].active;i=parent[i]){
    tree[i].active=1;
    if(i==root)break;
   }
 };
 if(localized){
  clearPaths(root);
  eachBit(liveSet,a,b,[&](I v){if(area[v].active)path(v);});
 }else{
  // Also restore boxes that have been rolled back since their last edit.
  I last=root;
  while(tree[last].right)last=tree[last].right;
  for(I i=root;i<=last;i++)tree[i].active=!!(tree[i].coverage&dirty);
  for(I v=a;v<b;v++)if(p[v].x!=orig[v].x||p[v].y!=orig[v].y||p[v].z!=orig[v].z)path(weld[v]);
 }
 if(tree[root].active)refitNode(root,true);
}
static void push(I i,V d){
 auto& s=force[weld[i]];
 // Average neighbouring constraints. Keep UV duplicates on the same seam.
 s.v=s.v+d;s.weight+=1;
}
static bool separate(V u,V v,V x,V y,V z,V n){
 float q=n.sq();if(q<1e-30f)return false;
 float a=u.dot(n),b=v.dot(n),c=x.dot(n),d=y.dot(n),e=z.dot(n);
 float left=min(c,min(d,e))-max(0,max(a,b)),right=min(0,min(a,b))-max(c,max(d,e));
 return max(left,right)>=-1e-8f*len(q);
}
// Non-coplanar proper crossings need plane straddling and the nine edge
// axes. Coplanar area overlap needs the in-plane edge normals instead.
// Edge-only contact, including a sewn hem, is not a penetration.
static __attribute__((noinline)) void triangle(I i,I j,int side,float gap,bool move,bool self=false){
 auto& A=faces[i].id;auto& B=faces[j].id;
 if(self)for(I a:A)for(I b:B)if(weld[a]==weld[b])return;
 V o=p[A[0]],u=p[A[1]]-o,v=p[A[2]]-o,x=p[B[0]]-o,y=p[B[1]]-o,z=p[B[2]]-o;
 V n=(y-x).cross(z-x);float nn=n.sq();
 if(nn<1e-26f)return;
 float da=-n.dot(x),db=n.dot(u-x),dc=n.dot(v-x);
 float lo=min(da,min(db,dc)),hi=max(da,max(db,dc));
 if(lo>0.00000001f*len(nn)||hi<-.00000001f*len(nn))return;
 V m=u.cross(v);float mm=m.sq();if(mm<1e-26f)return;
 V l[]={u,v-u,v*(-1)},r[]={y-x,z-y,x-z};
 if(max(abs(lo),abs(hi))<=1e-8f*len(nn)){
  for(V e:l)if(separate(u,v,x,y,z,e.cross(m)))return;
  for(V e:r)if(separate(u,v,x,y,z,e.cross(n)))return;
 }else{
  if(lo>=-1e-8f*len(nn)||hi<=1e-8f*len(nn))return;
  float a=m.dot(x),b=m.dot(y),c=m.dot(z);
  if(min(a,min(b,c))>=-1e-8f*len(mm)||max(a,max(b,c))<=1e-8f*len(mm))return;
  for(V e:l)for(V h:r)if(separate(u,v,x,y,z,e.cross(h)))return;
 }
 n=n*((side?side:(hi+lo<0?-1:1))/len(nn));
 float along=max(x.dot(n),max(y.dot(n),z.dot(n)));
 if(!side){
  // Thin shells can cross nearly at right angles. Projecting only on a
  // face normal would rip an entire long edge. Prefer the shortest of
  // the separating translations for the two finite triangles.
  float distance=along-min(0,min(u.dot(n),v.dot(n)));
  auto candidate=[&](V axis){
   float squared=axis.sq();if(squared<1e-24f)return;
   float a=u.dot(axis),b=v.dot(axis),c=x.dot(axis),d=y.dot(axis),e=z.dot(axis);
   float low=min(c,min(d,e)),high=max(c,max(d,e));
   float pos=high-min(0,min(a,b)),neg=max(0,max(a,b))-low;
   float s=min(pos,neg);
   if(s*s>=distance*distance*squared)return;
   float inv=1/len(squared);
   distance=s*inv;n=axis*(pos<=neg?inv:-inv);along=(pos<=neg?high:-low)*inv;
  };
  candidate(m);
  for(V e:l)for(V h:r)candidate(e.cross(h));
 }
 float depth=0;
 float split=1;
 if(self||coupled){
  bool freeA=false,freeB=false;
  for(I id:A)if(mobility[weld[id]])freeA=true;
  for(I id:B)if(mobility[weld[id]])freeB=true;
  split=freeB?(freeA?.5f:0):1;
 }
 float anchor=0;I sharedPoint=~0u;
 if(coupled)for(I a:A)for(I b:B)if((p[a]-p[b]).sq()<1.e-14f){
  sharedPoint=a;anchor=n.dot(p[a]-o);
 }
 // When two faces touch at a sewn tip, separate around that tip. Moving
 // the tip itself cannot change the angle of the two incident panels.
 if(sharedPoint!=~0u){
  auto hinge=[&](I id,float sign){
   if((p[id]-p[sharedPoint]).sq()<1e-14f)return;
   float amount=gap+sign*(anchor-n.dot(p[id]-o));
   if(amount>0)push(id,n*(sign*amount));
  };
  for(I id:A)hinge(id,1);
  for(I id:B)hinge(id,-1);
 }else{
  for(I id:A){
   float amount=gap+along-n.dot(p[id]-o);
   if(amount>0){depth=max(depth,amount);if(move&&split>0)push(id,n*(amount*split));}
  }
  if((self||coupled)&&move&&split<1){
   float low=min(0,min(u.dot(n),v.dot(n)));
   for(I id:B){
    float amount=gap+n.dot(p[id]-o)-low;
    if(amount>0)push(id,n*(-amount*(1-split)));
   }
  }
 }
 if(!hit->count||depth>hit->depth){hit->cloth=i;hit->base=j;hit->depth=depth;}
 if(hit->count<traceLimit){touched[2*hit->count]=i;touched[2*hit->count+1]=j;}
 hit->count++;
 if(mark){
  for(I k:A)area[weld[k]].active=2;
  for(I k:B)area[weld[k]].active=2;
 }
 if(move||localized){
  score(faceCost[i],depth);
  for(I k:A)activate(weld[k]);
  if(self||coupled){
   score(faceCost[j],depth);
   for(I k:B)activate(weld[k]);
  }
 }
}
// The two halves of a folded panel may both move. Visit unordered pairs
// once and preserve branches where either half has changed.
static void same(I a,I b,float gap,bool move){
 const auto& A=tree[a];const auto& B=tree[b];
 if(localized&&!A.active&&!B.active)return;
 if(a!=b&&!A.box.touches(B.box))return;
 if(a==b&&A.left){
  same(A.left,A.left,gap,move);same(A.left,A.right,gap,move);
  same(A.right,A.right,gap,move);return;
 }
 if(A.left&&(!B.left||A.last-A.first>B.last-B.first)){
  same(A.left,b,gap,move);same(A.right,b,gap,move);return;
 }
 if(B.left){same(a,B.left,gap,move);same(a,B.right,gap,move);return;}
 for(I l=A.first;l<A.last;l++){
  I i=idx[l];if(!bounds[i].touches(B.box))continue;
  for(I k=a==b?l+1:B.first;k<B.last;k++){
   I j=idx[k];if(!bounds[i].touches(bounds[j]))continue;
   if(localized&&!active(i)&&!active(j))continue;
   triangle(i,j,0,gap,move,true);
  }
 }
}
}
template<bool seed> static void visit(I a,I b,int side,float gap,bool move){
 Node& A=tree[a];Node& B=tree[b];
 if(localized&&!A.active&&(!coupled||!B.active))return;
 if(seed&&candidates&&(!(candidates[a]&maskB)||!(candidates[b]&maskA)))return;
 if(!seed&&recorded&&!reversePass&&!((A.coverage|B.coverage)&dirty)&&
    (!(A.coverage&maskB)||!(B.coverage&maskA)))return;
 if(!A.box.touches(B.box))return;
 const I before=hit->count;
 if(!seed&&localized&&!coupled&&A.left&&(!tree[A.left].active||!tree[A.right].active)){
  visit<seed>(tree[A.left].active?A.left:A.right,b,side,gap,move);return;
 }
 if(A.left&&(!B.left||A.last-A.first>B.last-B.first)){
  visit<seed>(A.left,b,side,gap,move);visit<seed>(A.right,b,side,gap,move);
 }else if(B.left){
  visit<seed>(a,B.left,side,gap,move);visit<seed>(a,B.right,side,gap,move);
 }else{
  const I count=B.last-B.first,all=(1u<<count)-1;
  Batch* pack=nullptr;
  for(I l=A.first;l<A.last;l++){
   I i=idx[l];
   if(localized&&!coupled&&!active(i))continue;
   if(!bounds[i].touches(B.box))continue;
   I mask=all;
   if(count>=3){
    if(!pack){
     // The cache is direct mapped. A refit invalidates its own slot,
     // and an eviction can only force a repack of the current positions.
     I k=slot(B.first);pack=&packs[k];
     if(owner[k]!=b){pack->set(B.first,B.last);owner[k]=b;}
    }
    mask&=pack->candidates(i)|16u;
   }
   // Preserve traversal and impulse accumulation order. The fifth face
   // and all surviving lanes still go through the scalar intersection.
   while(mask){
    I j=idx[B.first+__builtin_ctz(mask)];mask&=mask-1;
    if(localized&&coupled&&!active(i)&&!active(j))continue;
    if(bounds[i].touches(bounds[j]))triangle(i,j,side,gap,move);
   }
  }
 }
 if(seed&&hit->count!=before){A.coverage|=maskB;B.coverage|=maskA;}
}
extern "C" {
API(scan) void scan(bool initial){recording=initial;recorded=!initial;}
static void visitPair(I a,I b,int side,float gap,bool move,bool reverse=false){
 maskA=token(a);maskB=token(b);
 reversePass=reverse;
 if(recording)visit<true>(a,b,side,gap,move);
 else visit<false>(a,b,side,gap,move);
}
// Parity in the YZ projection. Half-open edges avoid counting a shared
// diagonal twice. Only request this test for watertight supports.
static I ray(I i,V q){
 const Node& t=tree[i];const Box& b=t.box;
 if(b.h.x<=q.x||b.l.z>q.z||b.h.z<=q.z||b.l.y>q.y||b.h.y<=q.y)return 0;
 if(t.left)return ray(t.left,q)+ray(t.right,q);
 I hits=0;
 for(I j=t.first;j<t.last;j++){
  const auto& ids=faces[idx[j]].id;
  V v[]={p[ids[0]]-q,p[ids[1]]-q,p[ids[2]]-q};
  int k=0;
  for(int l=0;l<3;l++){
   V a=v[l],b=v[(l+1)%3];
   if((a.z>0)!=(b.z>0)&&a.y+(b.y-a.y)*a.z/(a.z-b.z)>0)k++;
  }
  if(k==1){
   V n=(v[1]-v[0]).cross(v[2]-v[0]);
   if(n.dot(v[0])*n.x>0)hits++;
  }
 }
 return hits;
}
static V closest(V q,V a,V b,V c){
 V ab=b-a,ac=c-a,n=ab.cross(ac),d=q-a;
 if(n.sq()>1e-25f){
  float x=d.cross(ac).dot(n),y=ab.cross(d).dot(n);
  if(x>=0&&y>=0&&x+y<=n.sq())return q-n*(n.dot(d)/n.sq());
 }
 V v[]={a,b,c},out=a;
 for(int i=0;i<3;i++){
  V start=v[i],e=v[(i+1)%3]-start;
  V w=start+e*max(0,min(1,(q-start).dot(e)/max(e.sq(),1e-24f)));
  if((q-w).sq()<(q-out).sq())out=w;
 }
 return out;
}
static void nearest(I i,V q,float& d,V& dest){
 const auto& t=tree[i];
 if(t.box.distance(q)>=d)return;
 if(t.left){
  bool a=tree[t.left].box.distance(q)<tree[t.right].box.distance(q);
  nearest(a?t.left:t.right,q,d,dest);nearest(a?t.right:t.left,q,d,dest);
 }else for(I j=t.first;j<t.last;j++){
  const auto& ids=faces[idx[j]].id;
  V target=closest(q,p[ids[0]],p[ids[1]],p[ids[2]]);
  float dd=(target-q).sq();
  if(dd<d){d=dd;dest=target;}
 }
}
API(pair) void pair(I a,I b,int side,float gap,I start,I end,bool move,Hit* h,bool reverse){
 hit=h;*hit={0,0,0,0,0};
 if(a==b){same(a,b,gap,move);return;}
 if(!tree[a].box.touches(tree[b].box))return;
 visitPair(a,b,side,gap,move,reverse);
 for(I i=start;i<end;i++){
  if(weld[i]!=i||(localized&&!area[i].active)||tree[b].box.distance(p[i])>0||!(ray(b,p[i])&1))continue;
  V dest={};float d=1e20f;nearest(b,p[i],d,dest);
  if(d<1e-14f)continue;
  hit->inside++;hit->depth=max(hit->depth,len(d)+gap);
  if(mark)area[i].active=2;
  if(move||localized){score(vertexCost[i],len(d)+gap);activate(i);}
  if(move)push(i,(dest-p[i])*(1+gap/len(d)));
 }
}
#include "mesh-history.h"
API(replay) void replay(I count){
 for(I i=0;i<count;i++){
  history[i].pose=p[i];history[i].delta=orig[i];p[i]=p[i]+orig[i];
 }
}
// Preview needs an untouched copy of this same pose. Validate the data as
// it is copied so the next pass need not read the entire input a second time.
API(finitePositions) bool finitePositions(I a,I b,bool save){
 float* dest=reinterpret_cast<float*>(orig);
 const float* v=reinterpret_cast<const float*>(p);
 const v128_t exponent=wasm_i32x4_splat(0x7f800000);
 v128_t invalid=wasm_i32x4_splat(0);
 I i=a*3,end=b*3;
 for(;i+4<=end;i+=4){
  const auto xyz=wasm_v128_load(v+i);
  if(save)wasm_v128_store(dest+i,xyz);
  auto e=wasm_v128_and(xyz,exponent);
  invalid=wasm_v128_or(invalid,wasm_i32x4_eq(e,exponent));
 }
 if(wasm_v128_any_true(invalid))return false;
 for(;i<end;i++){
  if(!__builtin_isfinite(v[i]))return false;
  if(save)dest[i]=v[i];
 }
 return true;
}
API(beginFrame) void beginFrame(I n){
 previewSet=nullptr;compact=false;
 __builtin_memset(liveSet,0,((n+31)>>5)*sizeof(I));
 candidates=nullptr;recording=recorded=false;
 localized=mark=false;
 __builtin_memcpy(orig,p,n*sizeof(V));
 for(I i=0;i<n;i++)area[i].active=0;
}
// Changed vertices sharing a cloth face are one decision. Compare whole
// connected patches, so a bad proposal at a belt cannot undo a good cuff.
// Rejected patches stay in the trial buffer for the next relaxation step.
API(start) void start(I a,I b,I l,I h){
 localized=false;
 __builtin_memset(area+a,0,(b-a)*sizeof(Region));
 __builtin_memset(force+a,0,(b-a)*sizeof(Sum));
 __builtin_memset(vertexCost+a,0,(b-a)*sizeof(Trial));
 __builtin_memcpy(best+a,p+a,(b-a)*sizeof(V));
 __builtin_memset(faceCost+l,0,(h-l)*sizeof(Trial));
}
static I changed(I j){
 for(I k:faces[j].id)if((p[k]-best[k]).sq()>0)return weld[k];
 return ~0u;
}
API(select) void select(I a,I b,I l,I h,bool initial){
 // Only scored or displaced welded vertices and their incident faces
 // participate. Gather in index order so patch scores round identically.
 I count=0;
 eachBit(liveSet,a,b,[&](I i){
  if(area[i].active){affected[count++]=i;area[i].parent=i;area[i].delta={};}
 });
 activeFaces(a,b,l,h);
 if(initial){
  eachBit(touched,0,h-l,[&](I index){
   auto& t=faceCost[l+index];t.saved=t.current;t.current={};
  });
  for(I j=0;j<count;j++){
   auto& t=vertexCost[affected[j]];t.saved=t.current;t.current={};
  }
  localized=true;return;
 }
 eachBit(touched,0,h-l,[&](I index){
  const I j=l+index;
  I head=~0u;
  for(I k:faces[j].id)if((p[k]-best[k]).sq()>0){
   const I r=find(weld[k]);
   if(head==~0u)head=r;else area[r].parent=find(head);
  }
 });
 eachBit(touched,0,h-l,[&](I index){
  const I j=l+index;
  I k=changed(j);if(k!=~0u)add(k,faceCost[j]);
 });
 for(I j=0;j<count;j++){I i=affected[j];add(i,vertexCost[i]);}
 eachBit(touched,0,h-l,[&](I index){
  const I j=l+index;
  I k=changed(j);
  if(k!=~0u&&accept(k))faceCost[j].saved=faceCost[j].current;
  faceCost[j].current={};
 });
 for(I j=0;j<count;j++){
  const I i=affected[j];
  if(accept(i)){
   I k=i;
   do{best[k]=p[k];k=copyNext[k];}while(k!=i);
   vertexCost[i].saved=vertexCost[i].current;
  }
  vertexCost[i].current={};
 }
}
API(restore) bool restore(I a,I b){
 localized=false;
 bool edited=false;
 for(I i=a;i<b;i++){
  p[i]=best[i];
  if((p[i]-orig[i]).sq()>0)edited=true;
 }
 return edited;
}
// Never exchange a fix on one garment for new penetrations in another.
// First roll back only the involved seam/face, including UV duplicates.
API(marking) void marking(bool on){mark=on;}
API(revert) bool revert(I a,I b,bool all){
 bool changed=false;
 for(I i=a;i<b;i++)if(weld[i]!=~0u&&(all||area[weld[i]].active==2)){
  if((p[i]-orig[i]).sq()>0)changed=true;
  p[i]=orig[i];
 }
 for(I i=a;i<b;i++)area[i].active=0;
 return changed;
}
API(move) float move(I a,I b,float limit,I l,I h){
 float peak=0;
 eachBit(liveSet,a,b,[&](I k){
  Sum& s=force[k];if(!s.weight)return;
  I i=k;
  do{
   if(mobility[i]){
    V shift=p[i]-orig[i]+s.v*(mobility[i]/s.weight);
    float r=shift.sq();
    if(r>limit*limit)shift=shift*(limit/len(r));
    V q=orig[i]+shift;
    peak=max(peak,(q-p[i]).sq());p[i]=q;
   }
   i=copyNext[i];
  }while(i!=k);
  s={};
 });
 if(peak>0)regularize(a,b,l,h,false);
 return len(peak);
}
#include "mesh-seam.h"
#include "sew-patch.h"
API(finish) float finish(I n){
 float peak=0;
 for(I i=0;i<n;i++){V d=p[i]-orig[i];peak=max(peak,d.sq());orig[i]=d;}
 return len(peak);
}

// Persistent particle patches. A grid cell is twice the search radius so
// only eight cells can intersect a query. Verify the cell after hashing.
struct Patch{
 V rest,now,previous,offset,last;
 I part,next;
 int x,y,z;
 float limit;
};
struct Summary{I inter,self; float depth,peak,step,reversal;};
static I key(int x,int y,int z,I mask){
 return ((I)x*73856093u^(I)y*19349663u^(I)z*83492791u)&mask;
}
static int cell(float x){return (int)__builtin_floorf(x);}
static V clampV(V v,float limit){
 float r=v.sq();return r>limit*limit?v*(limit/len(r)):v;
}
API(patchStep) I patchStep(Patch* a,I n,I* grid,I mask,I* pairs,I width,
 float radius,float dt,float tau,float speed,Summary* result,bool correct){
 for(I k=0;k<=mask;k++)grid[k]=~0u;
 float scale=.5f/radius;
 bool continuous=dt>0&&dt<=.125f;
 // Use the previous solved side on a fast approach. Across a seek the
 // fitted mesh alone is authoritative, so never carry the previous impulse.
 for(I i=0;i<n;i++){
  Patch& v=a[i];
  v.x=cell(v.now.x*scale);v.y=cell(v.now.y*scale);v.z=cell(v.now.z*scale);
  I h=key(v.x,v.y,v.z,mask);v.next=grid[h];grid[h]=i;
 }
 Summary s={};
 for(I i=0;i<n;i++){
  Patch& v=a[i];V u=v.now*scale;
  int X=cell(u.x-.5f),Y=cell(u.y-.5f),Z=cell(u.z-.5f);
  V sum={};float total=0;
  for(int x=X;x<=X+1;x++)for(int y=Y;y<=Y+1;y++)for(int z=Z;z<=Z+1;z++){
   for(I j=grid[key(x,y,z,mask)];j!=~0u;j=a[j].next){
    Patch& w=a[j];
    if(i==j||w.x!=x||w.y!=y||w.z!=z||!pairs[v.part*width+w.part])continue;
    V d=v.now-w.now;
    if(d.sq()>=radius*radius)continue;
    bool self=v.part==w.part;
    V rest=v.rest-w.rest;
    // Do not inflate a seam, or repel neighbours on the same panel.
    if(self&&rest.sq()<radius*radius*2.56f)continue;
    float reach=min(radius,len(rest.sq())*.87f);
    float dist=len(d.sq());
    if(dist>=reach||reach<.00005f)continue;
    V prev=continuous?v.previous-w.previous:d;
    bool crossed=continuous&&prev.sq()>1e-10f&&prev.dot(d)<0;
    V dir=crossed?prev:dist>1e-7f?d:rest;
    dir=dir*(1/len(dir.sq()));
    float penetration=reach-dir.dot(d);
    if(!self||i<j){if(self)s.self++;else s.inter++;s.depth=max(s.depth,penetration);}
    float weight=penetration;
    sum=sum+dir*(penetration*weight*(self&&w.limit>0?.5f:1.f));
    total+=weight;
   }
  }
  V target=correct&&total>0?clampV(sum*(1/total),v.limit):V{};
  V change=target-v.offset;
  if(continuous&&correct){
   float decay=target.sq()<v.offset.sq()?tau:tau*.24f;
   // Dampen impulses when the closest neighbour changes on consecutive
   // frames. Store velocity so the filter is independent of frame rate.
   V desired=clampV(change*(1/(dt+decay)),speed);
   float k=dt/(dt+tau*.32f);
   change=(v.last*(1-k)+desired*k)*dt;
   target=clampV(v.offset+change,v.limit);
   if(target.sq()<1e-11f)target={};
   change=target-v.offset;
   s.step=max(s.step,change.sq());
   if(change.dot(v.last)<0)s.reversal=max(s.reversal,min(change.sq(),v.last.sq()*dt*dt));
  }
  v.last=continuous?change*(1/dt):V{};
  v.offset=target;s.peak=max(s.peak,target.sq());
 }
 // Neighbour queries are finished. Reuse grid memory as the compact list
 // of active patches, including offsets still easing back to rest.
 I active=0;
 for(I i=0;i<n;i++){
  a[i].previous=a[i].now+a[i].offset;
  if(a[i].offset.sq()>0)grid[active++]=i;
 }
 s.peak=len(s.peak);s.step=len(s.step);s.reversal=len(s.reversal);
 *result=s;
 return active;
}
// Each output vertex uses the nearest patches on its own connected panel.
// Return a sparse list so inverse skinning only runs for moving vertices.
struct Blend{I id[3];float w[3];};
struct Skin{I id[4]; float w[4];};
struct Linear{V a,b,c;};
static float smooth(float x){x=min(1,max(x,0));return x*x*(3-2*x);}
// Two-leg, linear-skin path. Evaluate the moving hem directly from the
// uploaded palette. Positions are read anew on every frame, including any
// earlier fitting pass. No cached pose or animation-specific table.
struct HemPoint { V rest; float left,right; };
struct Pivot {float angle,y,z;};
API(hemLift) float hemLift(I count,HemPoint* props,V* source,Skin* skin,Linear* bones,V* translation,
                           V* lift,Pivot* leg,V* basis,float* trig,float taper,I* ids){
 float peak=0;
 for(I j=0;j<count;j++){
  I i=ids[j];
  const auto& r=props[i];
  float a=leg[0].angle*r.left,b=leg[1].angle*r.right;
  float angle=max(a,b);
  if(!angle){lift[i]={};continue;}
  const auto& pivot=leg[b>a];
  V p=r.rest;
  float w=smooth(angle/.55f)*smooth((pivot.y+taper-p.y)/.09f);
  // Linear interpolation at 1/512 radian intervals gives less than
  // half a micrometre of arc error for a one metre radius.
  float pos=angle*512;I k=(I)pos;float h=pos-k;
  float co=trig[k*2]*(1-h)+trig[k*2+2]*h,si=trig[k*2+1]*(1-h)+trig[k*2+3]*h;
  float y=pivot.y+(p.y-pivot.y)*co+(p.z-pivot.z)*si;
  float z=pivot.z+(p.z-pivot.z)*co-(p.y-pivot.y)*si;
  V target=basis[0]*p.x+basis[1]*y+basis[2]*z+basis[3],current={},q=source[i];
  const Skin& s=skin[i];
  for(I t=0;t<4;t++)if(s.w[t]){
   I j=s.id[t];const auto& m=bones[j];
   current=current+(m.a*q.x+m.b*q.y+m.c*q.z+translation[j])*s.w[t];
  }
  V delta=(target-current)*w;
  lift[i]=delta;peak=max(peak,delta.sq());
 }
 return len(peak);
}
static V inverseSkin(V d,const Skin& s,Linear* palette){
 V a={},b={},c={};
 for(I k=0;k<4;k++)if(s.w[k]){
  const Linear& m=palette[s.id[k]];
  a=a+m.a*s.w[k];b=b+m.b*s.w[k];c=c+m.c*s.w[k];
 }
 V bc=b.cross(c);float det=bc.dot(a);
 if(abs(det)<1e-12f)__builtin_trap();
 return V{bc.dot(d),c.cross(a).dot(d),a.cross(b).dot(d)}*(1/det);
}
// Reverse the three weights once at bind time. A shared field can refer
// to patches of another part, so use global indices here.
API(dependents) void dependents(Blend* links,I n,I* offsets,I total){
 I* ids=offsets+total+1;
 for(I i=0;i<=total;i++)offsets[i]=0;
 for(I i=0;i<n;i++)for(I k=0;k<3;k++)if(links[i].w[k])offsets[links[i].id[k]]++;
 for(I i=1;i<=total;i++)offsets[i]+=offsets[i-1];
 for(I i=0;i<n;i++)for(I k=0;k<3;k++)if(links[i].w[k])ids[--offsets[links[i].id[k]]]=i;
}
API(scatter) I scatter(Patch* patches,Blend* links,I n,V* shifts,I* active,Skin* skin,Linear* palette,V* lift,
                       I* offsets,I total,I* bits,I* hem,I nh,I* moving,I np){
 I* ids=offsets+total+1;
 const I words=(n+31)/32;
 for(I k=0;k<words;k++)bits[k]=0;
 for(I t=0;t<np;t++){
  I j=moving[t];
  for(I k=offsets[j];k<offsets[j+1];k++){
   I i=ids[k];bits[i>>5]|=1u<<(i&31);
  }
 }
 if(lift)for(I k=0;k<nh;k++){
  I i=hem[k];bits[i>>5]|=1u<<(i&31);
 }
 I count=0;
 for(I word=0;word<words;word++)for(I live=bits[word];live;live&=live-1){
  I i=word*32+__builtin_ctz(live);
  const Blend& b=links[i];if(!b.w[0])continue;
  V d=lift?lift[i]:V{};
  for(I k=0;k<3;k++)if(b.w[k])d=d+patches[b.id[k]].offset*b.w[k];
  if(d.sq()>1e-11f){shifts[i]=skin?inverseSkin(d,skin[i],palette):d;active[count++]=i;}
 }
 return count;
}
}

