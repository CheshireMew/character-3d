// Different materials can share one sewn vertex. Couple the correction,
// not the rest coordinates: authored thickness and UV splits stay intact.
struct Seam{I a,b;};
static V shared(I i){return p[i]-orig[i];}
API(sew) float sew(Seam* links,I count,float limit,bool zero){
 float peak=0;
 for(I j=0;j<count;j++){
  auto t=links[j];V a=shared(t.a),b=shared(t.b);
  if((a-b).sq()<1e-14f&&!zero)continue;
  V d={};
  if(!zero&&mobility[t.a]&&mobility[t.b]){
   // Do not halve the movement of an isolated contact on the shell.
   d=a.sq()<1e-16f?b:b.sq()<1e-16f?a:(a+b)*.5f;
   if(d.sq()>limit*limit)d=d*(limit/len(d.sq()));
  }
  peak=max(peak,max((a-d).sq(),(b-d).sq()));
  p[t.a]=orig[t.a]+d;p[t.b]=orig[t.b]+d;
  // A last-resort locked hem must stay put during the following shape pass.
  if(!previewSet&&!zero){activate(weld[t.a]);activate(weld[t.b]);}
  else area[weld[t.a]].active=area[weld[t.b]].active=zero?4:1;
  if(previewSet){markPreview(weld[t.a]);markPreview(weld[t.b]);}
 }
 return len(peak);
}
API(mirror) void mirror(I a,I b){
 for(I i=a;i<b;i++)if(weld[i]!=~0u&&i!=weld[i])p[i]=orig[i]+shared(weld[i]);
}
API(clearForces) void clearForces(I a,I b){
 for(I i=a;i<b;i++){area[i].active=0;force[i]={};best[i]=p[i];}
}
API(joint) int joint(I a,I b,float gap,Hit* h){
 hit=h;*hit={};
 coupled=true;visitPair(a,b,0,gap,true);coupled=false;
 return hit->count;
}
API(keep) void keep(I a,I b){for(I i=a;i<b;i++)best[i]=p[i];}
// Grow the exact rejected region in edge rings. Roll back a local crease
// before considering any whole layer, and cross material seams atomically.
API(expand) void expand(I a,I b,I l,I h,I rings){
 for(I pass=0;pass<rings;pass++){
  for(I j=l;j<h;j++){
   auto& t=faces[j].id;
   if(area[weld[t[0]]].active==2||area[weld[t[1]]].active==2||area[weld[t[2]]].active==2)
    for(I k:t)if(area[weld[k]].active!=2)area[weld[k]].active=3;
  }
  for(I i=a;i<b;i++)if(area[i].active==3)area[i].active=2;
 }
}
API(across) void across(Seam* links,I count){
 for(I j=0;j<count;j++){
  const Seam s=links[j];
  if(area[s.a].active==2||area[s.b].active==2)area[s.a].active=area[s.b].active=2;
 }
}
