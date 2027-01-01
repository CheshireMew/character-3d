// Work on a pair of small incident fans. A trial is measured against
// both layers, including all copies of each vertex at material/UV seams.
struct Fan {
 I a,b,first,last;
 float radius;
 static constexpr I cap=256;
 I v[cap],count=0,tri[cap],size=0;
 V start[cap],sol[cap];
 Hit score;
 bool outer(I j){return j>=first&&j<last;}
 void add(I k){
  k=weld[k];
  if(area[k].active||count>=cap)return;
  area[k].active=1;v[count]=k;start[count]=p[k];count++;
 }
 void ring(I i){
  add(i);I link=area[weld[i]].parent;if(link)add(link-1);
 }
 void gather(){
  for(I i=0;i<count;i++)for(I k=offset[v[i]];k<offset[v[i]+1];k++){
   const I t=incident[k];
   if(!faceCost[t].current.count&&size<cap){
    tri[size++]=t;faceCost[t].current.count=1;
   }
  }
 }
 void clear(){
  for(I i=0;i<count;i++)area[v[i]].active=0;
  for(I i=0;i<size;i++)faceCost[tri[i]].current.count=0;
 }
 void put(I i,V q){
  const I root=v[i];I k=root;
  do{p[k]=q;k=copyNext[k];}while(k!=root);
 }
 void reset(){for(I j=0;j<count;j++)put(j,start[j]);}
 void query(I t,I branch,bool left){
  auto& node=tree[branch];
  if(!bounds[t].touches(node.box))return;
  if(node.left){query(t,node.left,left);query(t,node.right,left);}
  else for(I k=node.first;k<node.last;k++){
   const I f=idx[k];if(faceCost[f].current.count||!bounds[t].touches(bounds[f]))continue;
   if(left)triangle(t,f,0,0,false);else triangle(f,t,0,0,false);
  }
 }
 void evaluate(){
  *hit={};
  for(I j=0;j<size;j++)boundFace(tri[j]);
  for(I j=0;j<size;j++){
   const I t=tri[j];const bool left=outer(t);
   query(t,left?b:a,left);
   if(left)for(I k=0;k<size;k++){
    const I f=tri[k];if(!outer(f)&&bounds[t].touches(bounds[f]))triangle(t,f,0,0,false);
   }
  }
 }
 void commit(){
  for(I j=0;j<count;j++){
   put(j,sol[j]);
   I k=v[j];do{best[k]=p[k];k=copyNext[k];}while(k!=v[j]);
  }
  for(I j=0;j<size;j++){
   I t=tri[j];boundFace(t);
   for(I k=leaf[t];k&&!tree[k].active;k=parent[k])tree[k].active=1;
  }
  if(tree[a].active)refitNode(a,true);
  if(tree[b].active)refitNode(b,true);
 }
 float dist;I level;
 void attempt(){
  float d=0;
  for(I j=0;j<count;j++){
   if((p[v[j]]-orig[v[j]]).sq()>radius*radius)return;
   d+=(p[v[j]]-start[j]).sq();
  }
  if(!score.count&&d>=dist)return;
  // Preserve the ordinary shape guard on the first two passes. On
  // tangled, doubled-back seam triangles the incoming normal can itself
  // be reversed. Penalize rotation and area strain during untangling.
  for(I j=0;j<size;j++)if(risky(tri[j])){
    if(level<2)return;
    auto& t=faces[tri[j]].id;V x=orig[t[1]]-orig[t[0]],y=orig[t[2]]-orig[t[0]],X=p[t[1]]-p[t[0]],Y=p[t[2]]-p[t[0]];
    V n=x.cross(y),m=X.cross(Y);
    d+=min(.00001f,.25f*(m-n).sq()/max(1e-13f,x.sq()+y.sq()+(x-y).sq()));
    if(n.dot(m)<0)d+=.00000012f;
    if(level==2&&m.sq()>64*n.sq())return;
  }
  evaluate();
  if(hit->count>score.count)return;
  if(hit->count==score.count){
    if(!level||!score.count){if(d>=dist)return;}
    else if(hit->depth+.0000003f>=score.depth && !(dist&&hit->depth<=score.depth+.0000001f&&d<dist))return;
  }
  dist=d;score=*hit;
  for(I j=0;j<count;j++)sol[j]=p[v[j]];
 }
 bool solve(I t,I u,I pass){
  level=pass;
  auto& A=faces[t].id;auto& B=faces[u].id;
  for(I i:A)ring(i);
  for(I i:B)ring(i);
  // Try the six contact vertices first. If this catches a neighbouring
  // sliver, distribute the constraint to its immediate material rings.
  I core=count;
  if(pass==1||pass==3){
   I stop=count;
   for(I layer=0;layer<2;layer++){
    for(I j=0;j<stop;j++){
     I i=v[j];
     for(I k=offset[i];k<offset[i+1];k++)for(I h:faces[incident[k]].id)
      if((p[h]-p[i]).sq()<.004f*.004f)ring(h);
    }
    stop=count;
   }
  }
  gather();
  if(size==cap||count>=cap-1){clear();return false;}
  evaluate();score=*hit;dist=0;
  if(!score.count){clear();return false;}
  I x[3],y[3];
  for(int i=0;i<3;i++){x[i]=weld[A[i]];y[i]=weld[B[i]];}
  V o=p[x[0]],l[3],r[3];
  for(I i=0;i<3;i++){l[i]=p[x[(i+1)%3]]-p[x[i]];r[i]=p[y[(i+1)%3]]-p[y[i]];}
  const float gap=.000003f;
  // Candidate separating planes from the finite triangles' face
  // normals and edge pairs. At a sewn hinge the plane goes through the
  // shared vertex. Both UV charts follow the same material displacement.
  auto trial=[&](V n){
   float mag=n.sq();if(mag<1e-24f)return;n=n*(1/len(mag));
   for(I sign=0;sign<2;sign++){
    n=n*(-1);reset();
    float low=1,high=-1,anchor=0;bool shared=false;
    for(I i:x)low=min(low,(p[i]-o).dot(n));
    for(I i:y)high=max(high,(p[i]-o).dot(n));
    for(I i:x)for(I j:y)if(area[i].parent==j+1){anchor=(p[i]-o).dot(n);shared=true;}
    if(high-low>(pass?.003f:.00075f))continue;
    for(I mode=0;mode<(shared?1:pass>=2?7:3);mode++){
     reset();
     float cut=shared?anchor:mode==0?low-gap:mode==1?high+gap:(low+high)*.5f;
     for(I j=0;j<core;j++){
      I k=v[j],link=area[k].parent;
      bool inA=false,inB=false;
      for(I i:x)if(k==i||link==i+1)inA=true;
      for(I i:y)if(k==i||link==i+1)inB=true;
      if(inA==inB||!mobility[k])continue;
      const float h=cut-(start[j]-o).dot(n);
      float v=inA?max(0,h+gap):min(0,h-gap);
      if(mode>=3){
       const float m=(high-low+gap)*(mode>4?1.75f:1.05f);
       v=(mode&1)?(inA?m:0):(inB?-m:0);
      }
      if(v)put(j,start[j]+n*v);
     }
     if(count>core){
      const float spread=pass==1?.00125f:.003f;
      for(I j=core;j<count;j++){
       I k=v[j];
       if(!mobility[k])continue;
       float w=0,d=0;
       for(I m=offset[k];m<offset[k+1];m++)for(I h:faces[incident[m]].id){
         const I z=weld[h];
         if(!area[z].active)continue;
         const float d2=(best[z]-start[j]).sq();
         float q=1/(d2+1e-10f);
         float v=(p[z]-best[z]).dot(n);
         if(v){w+=q;d+=v*q*max(0,1-d2/(spread*spread));}
       }
       if(w>0){
        V pos=start[j]+n*(d/w);
        put(j,pos);
        if(area[k].parent)for(I l=core;l<count;l++)if(v[l]+1==area[k].parent)put(l,pos);
       }
      }
     }
     attempt();
    }
   }
  };
  trial(l[0].cross(l[1]));trial(r[0].cross(r[1]));
  for(V e:l)for(V h:r)trial(e.cross(h));
  reset();
  if(!dist&&pass>=4){
   for(I j=0;j<size&&!dist;j++){
    auto& E=faces[tri[j]].id;
    V t=best[E[1]]-best[E[0]],u=best[E[2]]-best[E[0]];
    trial(t.cross(u));
   }
   reset();
  }
  if(dist)commit();
  else for(I j=0;j<size;j++)boundFace(tri[j]);
  clear();return dist!=0;
 }
};
API(unfold) I unfold(I a,I b,Seam* links,I n,float limit,Hit* h,I rounds,bool reverse){
 if(!leaf)return 0;
 hit=h;mark=localized=false;
 const I first=tree[a].first,last=tree[a].last;
 for(I q=0;q<2;q++){
  I root=q?b:a;
  const auto& node=tree[root];
  for(I t=node.first;t<node.last;t++){
   faceCost[t].current.count=0;
   for(I i:faces[t].id){area[weld[i]]={};best[i]=p[i]=p[weld[i]];}
  }
 }
 for(I j=0;j<n;j++){
  const auto e=links[j];
  // Back-to-back single-face tabs have a sewn base but a loose tip.
  // Test the connectivity, not the deformed normals: on a second
  // pass the tab already has thickness and the two normals may differ.
  if(offset[e.a+1]-offset[e.a]==1&&offset[e.b+1]-offset[e.b]==1){
   auto& f=faces[incident[offset[e.a]]].id;
   V normal=unit((p[f[1]]-p[f[0]]).cross(p[f[2]]-p[f[0]]));
   best[e.b]=p[e.b]=p[e.a]-normal*.000003f;
   continue;
  }
  area[e.a].parent=e.b+1;area[e.b].parent=e.a+1;
  I k=e.b;do{best[k]=p[k]=p[e.a];k=copyNext[k];}while(k!=e.b);
 }
 refit(a,0,0);refit(b,0,0);
 I steps=0;
 for(I pass=0;;pass++){
  traceLimit=(last-first)/2;
  *hit={};visitPair(a,b,0,0,false);
  I num=hit->count<traceLimit?hit->count:traceLimit;
  traceLimit=0;
  if(pass>=rounds||!num)break;
  I changed=0;
  for(I slot=0;slot<num;slot++){
   const I j=reverse?num-1-slot:slot;
   const I t=touched[2*j],u=touched[2*j+1];
   *hit={};triangle(t,u,0,0,false);if(!hit->count)continue;
   Fan patch{a,b,first,last,limit};
   if(patch.solve(t,u,pass))changed++;
  }
  steps+=changed;if(!changed&&pass>=4)break;
 }
 return steps;
}
// Transport a previously clear piece of hem as one local material frame.
// Fit the axes to the animated (uncorrected) poses. Do not accumulate an
// offset by using last frame's corrected point as this frame's origin.
API(transportHem) bool transportHem(I a,I na,I b,I nb,I t,I u,float radius,float limit){
 I seed[6],axis=0,second=0;
 V prev={},now={};
 for(I j=0;j<6;j++){
  I i=seed[j]=faces[j<3?t:u].id[j%3];
  prev=prev+history[i].pose*(1.f/6);now=now+orig[i]*(1.f/6);
 }
 const I count=na+nb;
 auto index=[&](I j){return j<na?a+j:b+j-na;};
 float longest=0,widest=0;
 for(I j=0;j<count;j++){
  I i=index(j);if(weld[i]!=i)continue;
  V v=orig[i]-now;float s=v.sq();
  if(s>longest&&s<.015f*.015f){longest=s;axis=i;}
 }
 if(longest<1e-9f)return false;
 V x=unit(history[axis].pose-prev),X=unit(orig[axis]-now);
 for(I j=0;j<count;j++){
  I i=index(j);if(weld[i]!=i)continue;
  V v=orig[i]-now;if(v.sq()>.015f*.015f)continue;
  float s=min(v.cross(X).sq(),(history[i].pose-prev).cross(x).sq());
  if(s>widest){widest=s;second=i;}
 }
 if(widest<1e-10f)return false;
 V z=unit(x.cross(history[second].pose-prev)),Z=unit(X.cross(orig[second]-now));
 V y=z.cross(x),Y=Z.cross(X);
 for(I j=0;j<count;j++){
  I i=index(j);if(!mobility[i])continue;
  float s=1;
  for(I k:seed)s=min(s,(orig[i]-orig[k]).sq());
  if(s>=4*radius*radius)continue;
  float q=min(1,2-len(s)/radius),w=q*q*(3-2*q);
  V v=(history[i].pose-prev)+history[i].delta;
  V goal=now+X*x.dot(v)+Y*y.dot(v)+Z*z.dot(v);
  V d=goal-orig[i];
  if(d.sq()>limit*limit)goal=orig[i]+d*(limit/len(d.sq()));
  p[i]=p[i]+(goal-p[i])*w;
 }
 return true;
}
