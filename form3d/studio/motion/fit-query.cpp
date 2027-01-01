// clang++ --target=wasm32 -O3 -nostdlib -fno-builtin -ffp-contract=off
// -Wl,--no-entry -Wl,--export-memory -Wl,--export=__heap_base -Wl,--strip-all
// One instance per support. Bind once; no allocation on the frame path.
#define API(n) extern "C" __attribute__((export_name(#n)))
using I=unsigned;
using D=double;
static D lo(D a,D b){return a<b?a:b;}
static D hi(D a,D b){return a>b?a:b;}
struct V {
 D x,y,z;
 V operator+(V b)const{return {x+b.x,y+b.y,z+b.z};}
 V operator-(V b)const{return {x-b.x,y-b.y,z-b.z};}
 V operator*(D k)const{return {x*k,y*k,z*k};}
 D dot(V b)const{return x*b.x+y*b.y+z*b.z;}
 V cross(V b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 D sq()const{return dot(*this);}
};
struct Tri {I a,b,c;};
struct Projected {V a; D ux,uy,vx,vy,uz,vz;};
static_assert(sizeof(Projected)==72);
struct Cell {I first,count;};
struct Extent {I x0,x1,y0,y1;};
static V *points,*local;
static I *ids,*entries;
static Tri *faces;
static Projected *uv;
static Extent *spans;
static constexpr I side=120;
static Cell grid[side*side];
static D x0,y0,sx,sy;
static I row(D y){return (I)lo(side-1,hi(0,(y-y0)*sy));}
static I col(D x){return (I)lo(side-1,hi(0,(x-x0)*sx));}
API(project) int project(V* data,Tri* tri,I nf,I* indices,I np,V* basis,V* temp,
                         Projected* polys,Extent* rect,I* cells,I capacity,D cx,D cy,D radius){
 points=data;faces=tri;local=temp;ids=indices;entries=cells;uv=polys;spans=rect;
 D x1=-1e30,y1=-1e30;x0=y0=1e30;
 for(I i=0;i<np;i++){
   I j=ids[i];V q=points[j],v={q.dot(basis[0]),q.dot(basis[1]),q.dot(basis[2])};
   local[j]=v;x0=lo(x0,v.x);x1=hi(x1,v.x);y0=lo(y0,v.y);y1=hi(y1,v.y);
 }
 // A bend only casts rays inside its joint window. Clip by projected
 // triangle bounds, including triangles spanning the entire window.
 if(radius>0){x0=cx-2*radius;x1=cx+2*radius;y0=cy-2*radius;y1=cy+2*radius;}
 sx=side/hi(1e-8,x1-x0);sy=side/hi(1e-8,y1-y0);
 for(auto& bin:grid)bin.count=0;
 I used=0;
 for(I j=0;j<nf;j++){
   auto f=faces[j]; V a=local[f.a],b=local[f.b],c=local[f.c],u=b-a,v=c-a;
   if(radius>0&&(lo(a.x,lo(b.x,c.x))>cx+radius||hi(a.x,hi(b.x,c.x))<cx-radius||
      lo(a.y,lo(b.y,c.y))>cy+radius||hi(a.y,hi(b.y,c.y))<cy-radius)){spans[j]={1,0,1,0};continue;}
   D det=u.x*v.y-v.x*u.y;
   if(__builtin_fabs(det)<1e-18){spans[j]={1,0,1,0};continue;}
   uv[j]={a,v.y/det,-v.x/det,-u.y/det,u.x/det,u.z,v.z};
   Extent r={col(lo(a.x,lo(b.x,c.x))),col(hi(a.x,hi(b.x,c.x))),
             row(lo(a.y,lo(b.y,c.y))),row(hi(a.y,hi(b.y,c.y)))};
   spans[j]=r;
   used+=(r.x1-r.x0+1)*(r.y1-r.y0+1);
   if(used>capacity)return 0;
   for(I y=r.y0;y<=r.y1;y++)for(I x=r.x0;x<=r.x1;x++)grid[y*side+x].count++;
 }
 I offset=0;
 for(auto& bin:grid){bin.first=offset;offset+=bin.count;bin.count=0;}
 for(I j=0;j<nf;j++){
   auto r=spans[j];
   for(I y=r.y0;y<=r.y1;y++)for(I x=r.x0;x<=r.x1;x++){
     auto& bin=grid[y*side+x];entries[bin.first+bin.count++]=j;
   }
 }
 return 1;
}
static D ray(D x,D y,D z,D limit,D best){
 auto bin=grid[row(y)*side+col(x)];
 for(I n=bin.first;n<bin.first+bin.count;n++){
   auto& t=uv[entries[n]];
   D u=x-t.a.x,v=y-t.a.y,r=u*t.ux+v*t.uy;
   if(r< -1e-7)continue;
   D s=u*t.vx+v*t.vy;
   if(s< -1e-7||r+s>1.0000001)continue;
   D depth=t.a.z+r*t.uz+s*t.vz-z;
   if(depth>best&&__builtin_fabs(depth)<=limit)best=depth;
 }
 return best;
}
API(depth) D depth(D x,D y,D z,D reach,D radius){
 D v=ray(x,y,z,reach,-__builtin_inf());
 if(radius>0){
   v=ray(x-radius,y,z,reach,v);v=ray(x+radius,y,z,reach,v);
   v=ray(x,y-radius,z,reach,v);v=ray(x,y+radius,z,reach,v);
 }
 return v;
}

// Batch rays for a complete patch. The projected surface and basis are
// identical to depth(). Do not approximate a bent sleeve by its corners.
static D smooth(D x){return x<=0?0:x>=1?1:x*x*(3-2*x);}
struct Probe {
 V right,up,axis,origin;
 D reach,radius,gap,bend,length,rim;
 D peak,minimum,missed,excluded;
 D sample(V p,I& mask){
   D factor=1;
   V q=p-origin;
   if(bend>0){
     D x=q.dot(right),y=q.dot(axis),z=q.dot(up);
     mask=(x>radius?1:x< -radius?2:0)|(z>.78*radius?4:z< -.78*radius?8:0)|
          (y>length?16:y<.04*radius?32:0);
     if(mask)return -__builtin_inf();
     factor=smooth((radius-__builtin_fabs(x))/(.22*radius))*smooth((.78*radius-__builtin_fabs(z))/(.22*radius))*
            smooth((y-.04*radius)/(.38*radius))*smooth((length-y)/(.2*length))*bend;
     if(!factor)return -__builtin_inf();
   }
   D d=depth(p.dot(right),p.dot(up),p.dot(axis),reach,bend?0:radius);
   if(bend&&rim){
     D t=(origin-p).dot(right),step=(t>0?1:-1)*lo(rim,__builtin_fabs(t))*.5;
     if(step){
       V a=p+right*step,b=a+right*step;
       d=hi(d,depth(a.dot(right),a.dot(up),a.dot(axis),reach,0)-__builtin_fabs(step)*1.6);
       d=hi(d,depth(b.dot(right),b.dot(up),b.dot(axis),reach,0)-__builtin_fabs(step)*3.2);
     }
   }
   minimum=lo(minimum,-d);
   return (gap+d)*factor;
 }
};
API(probes) void probes(Probe* q,V* src,I* index,I count,D* out,I* masks,I* tri,I nf,I* edge,I ne){
 q->peak=0;q->minimum=__builtin_inf();q->missed=q->excluded=0;
 for(I i=0;i<count;i++){
   masks[i]=0;
   D v=q->sample(src[index[i]],masks[i]);
   if(masks[i])q->excluded++;
   else if(!__builtin_isfinite(v))q->missed++;
   q->peak=hi(q->peak,v);out[i]=v;
 }
 if(!q->bend)return;
 D minVertex=q->minimum;
 for(I step=3;step>=2;step--){
   I* data=step==3?tri:edge;
   for(I j=0;j<(step==3?nf:ne);j+=step){
     I a=data[j],b=data[j+1],c=step==3?data[j+2]:a;
     if(masks[a]&masks[b]&masks[c])continue;
     V v=src[index[a]]+src[index[b]];
     if(step==3)v=v+src[index[c]];
     I mask=0;
     D h=q->sample(v*(1./step),mask);
     if(h>0){out[a]=hi(out[a],h);out[b]=hi(out[b],h);out[c]=hi(out[c],h);}
   }
 }
 q->minimum=minVertex;
}

// The tree order never depends on the current pose. Boxes and the
// angle-independent area sums are refitted in reverse node order.
struct Box {
 V low,high;
 void add(V v){
   low={lo(low.x,v.x),lo(low.y,v.y),lo(low.z,v.z)};
   high={hi(high.x,v.x),hi(high.y,v.y),hi(high.z,v.z)};
 }
 D distance(V p)const{
   D x=hi(0,hi(low.x-p.x,p.x-high.x)),y=hi(0,hi(low.y-p.y,p.y-high.y)),z=hi(0,hi(low.z-p.z,p.z-high.z));
   return x*x+y*y+z*z;
 }
};
struct Node {I start,end,left,right;};
static Node *nodes;
static Box *boxes,*bounds;
static V *obj,*normals,*result;
static Tri *mesh;
static I *order;
static D best;
static I found;
API(refit) void refit(V* data,Tri* tri,I nf,I* indices,I np,Node* tree,I nt,
                       Box* box,Box* faceBox,V* sums,I* sorted,V* output){
 obj=data;mesh=tri;nodes=tree;boxes=box;bounds=faceBox;normals=sums;order=sorted;result=output;
 for(I j=0;j<np;j++)sums[indices[j]]={};
 for(I j=0;j<nf;j++){
   auto f=tri[j];V a=data[f.a],b=data[f.b],c=data[f.c];
   auto& region=bounds[j];region={a,a};region.add(b);region.add(c);
   V n=(b-a).cross(c-a);
   sums[f.a]=sums[f.a]+n;sums[f.b]=sums[f.b]+n;sums[f.c]=sums[f.c]+n;
 }
 for(I i=0;i<np;i++){
   V& n=sums[indices[i]];D sq=n.sq();
   if(sq>0)n=n*(1/__builtin_sqrt(sq));
 }
 for(I k=nt;k>0;k--){
   auto t=nodes[k-1];auto& b=boxes[k-1];
   if(t.left){b=boxes[t.left];b.add(boxes[t.right].low);b.add(boxes[t.right].high);}
   else{
     b=bounds[order[t.start]];
     for(I i=t.start+1;i<t.end;i++){auto& q=bounds[order[i]];b.add(q.low);b.add(q.high);}
   }
 }
}
static V nearest(V p,V a,V b,V c){
 V u=b-a,v=c-a,q=p-a;D a1=u.dot(q),a2=v.dot(q);
 if(a1<=0&&a2<=0)return a;
 V r=p-b;D b1=u.dot(r),b2=v.dot(r);
 if(b1>=0&&b2<=b1)return b;
 D ab=a1*b2-b1*a2;
 if(ab<=0&&a1>=0&&b1<=0)return a+u*(a1/(a1-b1));
 V s=p-c;D c1=u.dot(s),c2=v.dot(s);
 if(c2>=0&&c1<=c2)return c;
 D ac=c1*a2-a1*c2;
 if(ac<=0&&a2>=0&&c2<=0)return a+v*(a2/(a2-c2));
 D bc=b1*c2-c1*b2;
 if(bc<=0&&b2>=b1&&c1>=c2)return b+(c-b)*((b2-b1)/((b2-b1)+(c1-c2)));
 D inv=1/(ab+ac+bc);
 return a+u*(ac*inv)+v*(ab*inv);
}
static void visit(I i,V p){
 auto n=nodes[i];
 if(n.left){
   D a=boxes[n.left].distance(p),b=boxes[n.right].distance(p);
   if(lo(a,b)<=best)visit(a<b?n.left:n.right,p);
   if(hi(a,b)<=best)visit(a<b?n.right:n.left,p);
   return;
 }
 for(I k=n.start;k<n.end;k++){
   I j=order[k];if(bounds[j].distance(p)>best)continue;
   auto f=mesh[j];V a=obj[f.a],b=obj[f.b],c=obj[f.c],q=nearest(p,a,b,c);
   D d=(q-p).sq();
   if(d<=best){
     V n=(b-a).cross(c-a);if(n.sq()==0)continue;
     best=d;found=j;result[0]=q;result[1]=n*(1/__builtin_sqrt(n.sq()));
   }
 }
}
API(query) int query(D x,D y,D z,D reach,I hint){
 // Last frame's triangle is only an upper bound. Re-evaluate it with the
 // current skin, then visit the tree in its usual order (including ties).
 V p={x,y,z};
 const D limit=reach*reach;
 found=~0u;best=limit;
 if(hint&&hint<=nodes[0].end&&bounds[hint-1].distance(p)<best){
   Tri f=mesh[hint-1];V a=obj[f.a],b=obj[f.b],c=obj[f.c];
   if((b-a).cross(c-a).sq()>0){
     D d=(nearest(p,a,b,c)-p).sq();
     if(d<best)best=lo(limit,d*(1.+1e-10)+1e-16);
   }
 }
 visit(0,p);
 if(found==~0u&&best<limit){best=limit;visit(0,p);}
 if(found!=~0u){
   auto f=mesh[found];V a=obj[f.a],u=obj[f.b]-a,v=obj[f.c]-a,q=result[0]-a,n=u.cross(v);
   D inv=1/n.sq(),b=q.cross(v).dot(n)*inv,c=u.cross(q).dot(n)*inv;
   result[2]=normals[f.a]*(1-b-c)+normals[f.b]*b+normals[f.c]*c;
 }
 return (int)found;
}
