// Nyxie. Contact projection for the Train and Lining only.
// Bind-space values and posed positions use the same axes as garmentShader.
// Build in the project work directory with clang++ --target=wasm32 -O3
// -ffast-math -fno-builtin -nostdlib -Wl,--no-entry -Wl,--export-memory -Wl,--strip-all.
// Only the sin intrinsic is imported. No file or browser access is required.
extern "C" __attribute__((import_module("env"),import_name("sin"))) float phase(float x);
float sin(float v){return phase(v);}
float sqrtf(float v){return __builtin_sqrtf(v);}
float sqrt(float v){return __builtin_sqrtf(v);}
float min(float x,float y){return x<y?x:y;}
float max(float x,float y){return x>y?x:y;}
float clamp(float x,float l,float h){return min(h,max(l,x));}
float abs(float x){return __builtin_fabsf(x);}

struct V{V()=default;V(float x,float y,float z):x(x),y(y),z(z){}
 float x,y,z;
 float operator[](int k)const{return (&x)[k];}
 V operator+(V b)const{return {x+b.x,y+b.y,z+b.z};}
 V operator-(V b)const{return {x-b.x,y-b.y,z-b.z};}
 V operator*(float s)const{return {x*s,y*s,z*s};}
 V cross(V b)const{return {y*b.z-z*b.y,z*b.x-x*b.z,x*b.y-y*b.x};}
 float dot(V b)const{return x*b.x+y*b.y+z*b.z;}
 float len()const{return sqrtf(dot(*this));}
};

struct Q {
 V xyz;float w;
 V rotate(V v)const{return v+xyz.cross(xyz.cross(v)+v*w)*2.f;}
 V back(V v)const{return v+xyz.cross(xyz.cross(v)-v*w)*2.f;}
 Q operator*(float s)const{return {xyz*s,w*s};}
 Q operator+(Q r)const{return {xyz+r.xyz,w+r.w};}
 float dot(Q b)const{return xyz.dot(b.xyz)+w*b.w;}
};
struct DQ{
 Q q,d;
 V mul(V p)const{return q.rotate(p)+(d.xyz*q.w-q.xyz*d.w+q.xyz.cross(d.xyz))*2.f;}
 V rot(V p)const{return q.rotate(p);}
 V back(V p)const{return q.back(p);}
};

using vec3=V;
V operator/(V x,float s){return x*(1.f/s);}
V operator*(float s,V x){return x*s;}
V& operator+=(V& a,V b){a=a+b;return a;}
V& operator-=(V& a,V b){a=a-b;return a;}
float dot(V a,V b){return a.dot(b);}
V cross(V a,V b){return a.cross(b);}
template<class T> float length(T x){return x.len();}
template<class T> T normalize(T x){return x*(1.f/max(.0000001f,x.len()));}
float inversesqrt(float x){return 1.f/sqrtf(x);}
float smoothstep(float a,float b,float x){float r=clamp((x-a)/(b-a),0.f,1.f);return r*r*(3.f-2.f*r);}
template<class T> T mix(T x,T y,float f){return x+(y-x)*f;}

struct Delta{
 V a,b,c;
 V offset(V w)const{return a*w.x+b*w.y+c*w.z;}
};
struct Bind{
 V p;
 float free;
 float bone[4],w[4];
 Delta fold;
 V skin(const DQ* b)const{
   DQ d=b[int(bone[0])];
   if(w[0]<.9999999f){
     Q first=d.q;
     d.q=d.q*w[0];d.d=d.d*w[0];
     for(int j=1;j<=3&&w[j];j++){
       DQ y=b[int(bone[j])];float u=first.dot(y.q)<0?-w[j]:w[j];
       d.q=d.q+y.q*u;d.d=d.d+y.d*u;
     }
     float inv=1.f/sqrtf(d.q.dot(d.q));d.q=d.q*inv;d.d=d.d*inv;
   }
   return d.mul(p);
 }
};
static_assert(sizeof(Bind)==21*4);

struct Stitch{unsigned short u[6];};
static const int maxNodes=12000,maxPairs=200000;

// One kernel instance belongs to one pair of panels with immutable indices.
// Index the constraints incident on each vertex once, in the original order.
static int start[maxNodes+1],cursor[maxNodes],incident[6*maxPairs];
static unsigned masks[6*maxPairs],dirty[(maxPairs+31)/32];
static int boundCount=-1;
static void bindContacts(const Stitch* pairs,int count){
 for(int i=0;i<=maxNodes;i++)start[i]=0;
 for(int j=0;j<count;j++)for(auto k:pairs[j].u)start[k+1]++;
 for(int i=0;i<maxNodes;i++){start[i+1]+=start[i];cursor[i]=start[i];}
 for(int j=0;j<count;j++)for(auto k:pairs[j].u)incident[cursor[k]++]=j;
 // Coalesce notifications for contacts sharing a word.
 int out=0;
 for(int i=0;i<maxNodes;i++){
   const int begin=start[i],end=start[i+1];
   start[i]=out;
   for(int j=begin;j<end;){
     int block=incident[j]>>5;
     unsigned mask=0;
     do {mask|=1u<<(incident[j++]&31);}while(j<end&&(incident[j]>>5)==block);
     incident[out]=block;masks[out++]=mask;
   }
 }
 start[maxNodes]=out;
 boundCount=count;
}
inline void touch(int i){
 for(int j=start[i];j<start[i+1];j++){
   dirty[incident[j]]|=masks[j];
 }
}

// Work on the welded points. Test both triangle planes and the edge pairs.
// Push only the vertices inside the separating slab, preserving the shared edge.
static int separate(V* p,const Stitch* contacts,int count,int rounds=12){
 const float margin=.000004f;
 int total=0;
 if(boundCount!=count)bindContacts(contacts,count);
 const int words=(count+31)/32;
 for(int k=0;k<words;k++)dirty[k]=~0u;
 if(count&31)dirty[words-1]=(1u<<(count&31))-1;
 for(int sweep=0;sweep<rounds;sweep++){
  int n=0;
  // A separated pair stays separated until one of its vertices moves.
  // A later contact can wake it even during the same sweep. Keep the
  // original Gauss-Seidel order, stopping criterion and all 12 passes.
  for(int block=0;block<words;block++){
   unsigned pending=dirty[block];
   while(pending){
    const int bit=__builtin_ctz(pending),j=block*32+bit;
    dirty[block]&=~(1u<<bit);
    pending&=pending-1;
    const auto& u=contacts[j].u;
    V x[6];for(int i=0;i<6;i++)x[i]=p[u[i]];
    auto far=[&](int k){
      float a=x[0][k],b=x[1][k],c=x[2][k],d=x[3][k],e=x[4][k],f=x[5][k];
      return max(a,max(b,c))+margin<=min(d,min(e,f))||max(d,max(e,f))+margin<=min(a,min(b,c));
    };
    if(far(0)||far(1)||far(2))continue;
    V x0=x[0];for(auto& a:x)a-=x0;
    V e[]={x[1]-x[0],x[2]-x[1],x[0]-x[2]},h[]={x[4]-x[3],x[5]-x[4],x[3]-x[5]};
    V fac=e[0].cross(e[1]),fbc=h[0].cross(h[1]),direction={0,0,0};
    float maxsep=-1e6f;
    auto gap=[&](V axis){
      if(maxsep>=margin)return;
      float s=axis.dot(axis);if(s<1.e-25f)return;
      float a=x[1].dot(axis),b=x[2].dot(axis),c=x[3].dot(axis),d=x[4].dot(axis),e=x[5].dot(axis);
      float du=min(c,min(d,e))-max(0.f,max(a,b));
      float dv=min(0.f,min(a,b))-max(c,max(d,e));
      float q=max(du,dv)/sqrtf(s);
      if(q>maxsep){maxsep=q;direction=axis*((du>=dv?1.f:-1.f)/sqrtf(s));}
    };
    gap(fac);gap(fbc);
    for(auto a:e)for(auto b:h)gap(a.cross(b));
    if(maxsep>=margin)continue;
    for(auto a:e)gap(a.cross(fac));for(auto a:h)gap(a.cross(fbc));
    if(maxsep>=margin)continue;
    if(maxsep<.0000015f){n++;dirty[block]|=1u<<bit;}
    float aa[6]; for(int i=0;i<6;i++)aa[i]=direction.dot(x[i]);
    float lo=max(aa[0],max(aa[1],aa[2])),hi=min(aa[3],min(aa[4],aa[5]));
    float mid=(lo+hi)*.5f;
    float w=.85f;
    for(int i=0;i<6;i++){
       float d=i<3?min(.0f,mid-margin*.5f-aa[i]):max(.0f,mid+margin*.5f-aa[i]);
       if(d!=0){
         const V before=p[u[i]];
         p[u[i]]+=direction*clamp(w*d,-.0025f,.0025f);
         const V after=p[u[i]];
         if(before.x!=after.x||before.y!=after.y||before.z!=after.z)touch(u[i]);
       }
    }
    pending=dirty[block]&(~1u<<bit);
   }
  }
  total+=n;
  if(!n)break;
 }
 return total;
}

struct Stage{
 DQ dq[1408];
 V nxKnee,nxOther,nxRetreat,nxPelvis;
 struct {float x,y,z,w;}nxReact;
 float hip,spine,footL;
  V unitBone(float i,V v){return dq[int(i)].rot(v);}
  V bonePoint(float i,V v){return dq[int(i)].mul(v);}
  V backBone(float i,V v){return dq[int(i)].back(v);}
  float nxShell=0;
vec3 toBasis(vec3 p,vec3 right,vec3 ahead){return V(dot(p,right),p.y,dot(p,ahead));}
vec3 fromBasis(vec3 p,vec3 right,vec3 ahead){return right*p.x+V(0.f,p.y,0.f)+ahead*p.z;}
float ramp(float x){return smoothstep(0.f,1.f,x);}
float rise(float d){return .5f*(d+sqrt(d*d+.000006f));}

vec3 dressSkirt(int part,vec3 p,vec3 q,const Bind& vertex){
 vec3 right=unitBone(hip,V(1.f,0.f,0.f));right.y=0.f;right=normalize(right);
 vec3 ahead=V(-right.z,0.f,right.x);
 vec3 hips=nxPelvis;
 vec3 l=toBasis(nxKnee-hips,right,ahead),r=toBasis(nxOther-hips,right,ahead);
 vec3 foot=toBasis(nxRetreat-hips,right,ahead);
 vec3 leg=p.x<0.f?r:l;
 float lift=smoothstep(-.266f,-.036f,max(l.y,r.y));
 float raised=lift*smoothstep(.058f,.153f,l.z);
 float kneel=smoothstep(.014f,.118f,l.y)*raised;
 float spread=max(0.f,l.x-.063f)+max(0.f,-r.x-.063f);
 float free=1.f-smoothstep(.84f,1.108f,p.y);
 float bell=1.f-smoothstep(.89f,1.099f,p.y);
 float hem=1.f-smoothstep(.07f,.976f,p.y);
 float side=p.x<0.f?-1.f:1.f,x=abs(p.x);
 bool outer=part==13||part==14;
 bool lining=part==14;
 float wing=smoothstep(.022f,.166f,x);
 float front=smoothstep(.002f,.138f,p.z);
 vec3 rad=normalize(V(p.x,0.f,p.z-.075f)+V(.00001f,0.f,.00001f));
 float legFlow=clamp(leg.z-.011f,0.f,.131f);
 float loosen=(.014f+.138f*spread)*smoothstep(.00f,.186f,1.037f-p.y);
 float atHip=smoothstep(.68f,.845f,p.y);
 float extra=outer?.0041f:0.f;
 vec3 neutral=toBasis(q-hips,right,ahead);
 vec3 carry=toBasis(bonePoint(hip,p)-hips,right,ahead);
 vec3 change=toBasis(bonePoint(spine,p)-hips,right,ahead);
 float hold=smoothstep(.93f,1.095f,p.y);
 vec3 layer=mix(carry,change,hold);
 float arc=mix(smoothstep(.058f,.168f,abs(l.z-r.z)+abs(l.x+r.x)),.93f,smoothstep(.265f,.493f,p.y));
 arc*=1.f-smoothstep(-.08f,.043f,p.z)*smoothstep(.32f,.60f,p.y);
 float tie=outer?mix(.91f*arc,.935f,smoothstep(.65f,.88f,p.y)):.935f;
 vec3 z=mix(neutral,layer,tie);
 if(outer){
   float swing=arc*(1.f-smoothstep(.43f,.872f,p.y));
   z.x+=swing*(l.x+r.x)*.30f;
   z.z-=swing*max(abs(l.z-r.z)-.036f,.0f)*.23f;
 }
 z+=rad*(loosen+extra*smoothstep(.0f,.053f,1.12f-p.y))*smoothstep(.54f,.821f,p.y);
 z.z-=front*(1.f-smoothstep(.023f,.081f,x))*loosen;
 z.x-=wing*(1.f-smoothstep(.0f,.22f,1.116f-p.y))*.26f*loosen*side;
 z.x+=p.x*free*(.16f*legFlow+.26f*spread)*atHip;
 z.z+=free*(front*.35f*legFlow)*(.24f+.76f*wing);
 
 z.z-=front*smoothstep(.97f,1.055f,p.y)*smoothstep(.006f,.032f,1.119f-p.y)*.003f;
 z.z-=.016f*smoothstep(.052f,.134f,x)*front*smoothstep(.90f,.988f,p.y)*(1.f-smoothstep(1.f,1.08f,p.y));
 z.x-=side*.021f*smoothstep(.102f,.169f,x)*smoothstep(.92f,1.01f,p.y)*(1.f-smoothstep(1.04f,1.093f,p.y));
 if(outer){
    z.z-=smoothstep(.60f,.8f,p.y)*(1.f-smoothstep(.826f,.91f,p.y))*(1.f-smoothstep(.014f,.11f,p.z))*.017f;
    z+=hem*V(nxReact.y,nxReact.w,0.f)+hem*nxReact.z*rad;
 }

  if(lift>.0f){
   float high=smoothstep(-.262f,.036f,l.y);
   float rim=clamp((1.116f-p.y)/.25f,0.f,1.f);
   float left=smoothstep(-.021f,.118f,p.x);
   float fall=1.f-smoothstep(.87f,1.116f,p.y);
   float low=1.f-smoothstep(.67f,.876f,p.y);
   vec3 b=p-V(0.f,.876f,.069f);
   vec3 waist=toBasis(bonePoint(spine,p)-hips,right,ahead);
   b.x*=1.f+fall*(.09f+left*.17f)*(1.f-smoothstep(.18f,.40f,x)*.78f);
   b.x+=rad.x*(extra*rim+.012f*smoothstep(.0f,.08f,1.117f-p.y));
   float above=smoothstep(.835f,1.116f,p.y);
   float stepUp=smoothstep(-.22f,.055f,l.y);
   float pitch=unitBone(spine,V(0.f,1.f,0.f)).z;
   b.x=mix(b.x,waist.x,smoothstep(1.028f,1.116f,p.y));
   float sideUp=smoothstep(.002f,.097f,b.x-.72f*(l.x-.15f));
   float drop=1.f-smoothstep(.954f,1.116f,p.y);
   float near=1.f-smoothstep(.0f,.145f,1.116f-p.y);
   b.z*=1.f+rim*.11f;
   b.z+=.023f*front+.01f*sideUp+rad.z*(extra+.020f)*rim;
   b.z-=.030f*smoothstep(.013f,.084f,-b.z)*rim;
   b.z+=.048f*pitch*above;
   b.z-=.068f*smoothstep(-.045f,.043f,-b.z)*above;
   b.y-=.075f*pitch*above+.033f*front;
   b=mix(b,waist,near);
   b+=rad*(outer?.007f:0.f)*smoothstep(.0f,.047f,1.116f-p.y);
   b.z+=.047f*sideUp*drop*front;
   b.z-=.022f*smoothstep(-.038f,.074f,-b.z)*rim;
   b.x+=side*.014f*wing*rim;
   float crest=sideUp*smoothstep(.098f,.207f,b.z);
   b.y=mix(b.y,.124f+.51f*max(.0f,l.y)+.24f*b.y,high*crest);
   float outSide=smoothstep(.018f,.189f,b.x-l.x);
   b.y-=outSide*(.116f+.039f*front);
   b.y-=.058f*smoothstep(.00f,.175f,b.x-l.x)*rim;
   b.y-=.006f*high*crest*(1.f-smoothstep(.015f,.087f,b.z-l.z));
   b.y-=.010f*high*smoothstep(.029f,.097f,b.x)*smoothstep(.119f,.202f,b.z);
   b.z+=.018f*front*sideUp*drop;
   b.y+=.014f*smoothstep(.162f,.221f,b.z)*smoothstep(.145f,.22f,b.x)*high;
   b.x+=extra*side*rim;
   b.z+=.018f*high*sideUp*(1.f-smoothstep(.086f,.193f,p.z))*smoothstep(.0f,.15f,1.11f-p.y);
   float edge=smoothstep(.00f,.043f,1.114f-p.y);
   b.y+=edge*(outer?.011f:(part==12?-.008f:.0f))*front*.86f;
   b.z+=edge*(outer?.006f:(part==12?-.006f:.0f))*front*.67f;
   b.x+=side*wing*.015f*smoothstep(.0f,.048f,1.112f-p.y);
   b.x+=(.017f+.043f*high)*smoothstep(.026f,.10f,p.x)*smoothstep(.0f,.081f,1.116f-p.y)*(1.f-smoothstep(.10f,.167f,p.z));
   b.y+=.034f*high*crest*smoothstep(.18f,.24f,b.z);
   b.y-=.012f*high*crest*smoothstep(.094f,.188f,b.z);
   b.z-=.03f*smoothstep(-.034f,.025f,-b.z)*above;
   if(part==12)b.z+=.0016f*front*drop*smoothstep(.04f,.054f,p.x)*(1.f-smoothstep(.073f,.095f,p.x))*smoothstep(.948f,1.008f,p.y)*(1.f-smoothstep(1.021f,1.049f,p.y));
   float other=smoothstep(-.24f,-.098f,r.y)*smoothstep(.17f,.265f,r.z);
   b.y+=other*smoothstep(.073f,.21f,b.z)*.155f*(1.f-sideUp)*rim;
   b=mix(b,waist,smoothstep(1.079f,1.108f,p.y));
   b+=rad*(outer?.003f:0.f)*smoothstep(.0f,.026f,1.116f-p.y);
   b.y+=outer?.005f*front*smoothstep(.93f,1.003f,p.y)*(1.f-smoothstep(1.04f,1.107f,p.y)):.0f;
   b.x+=.019f*high*smoothstep(.04f,.097f,p.x)*smoothstep(.91f,1.02f,p.y)*(1.f-smoothstep(1.054f,1.105f,p.y))*(1.f-smoothstep(.092f,.162f,p.z));
   b.x+=.022f*high*smoothstep(.05f,.11f,p.x)*smoothstep(.0f,.047f,1.119f-p.y)*(1.f-smoothstep(.101f,.178f,p.z));
   b.y+=.006f*high*crest*smoothstep(.866f,.92f,p.y)*smoothstep(.1f,.18f,p.z);
   b.z+=.017f*smoothstep(.136f,.218f,p.z)*smoothstep(-.181f,-.082f,r.y)*(1.f-sideUp)*rim;
   b.y+=high*.012f*smoothstep(.103f,.121f,p.z)*(1.f-smoothstep(1.045f,1.078f,p.y))*smoothstep(.071f,.119f,b.x)*(1.f-smoothstep(.18f,.245f,b.x))
                 *smoothstep(.045f,.107f,b.z)*(1.f-smoothstep(.177f,.231f,b.z));
   z=mix(z,b,lift);
 }
 if(outer){
   float cloth=1.f-smoothstep(.448f,.594f,p.y);
   z=mix(z,V(1.18f*p.x,p.y-.876f,(p.z-.069f)*1.31f),cloth*lift);
   z.x+=smoothstep(.09f,.182f,p.x)*smoothstep(-.063f,.05f,p.z)*.026f*(1.f-smoothstep(.59f,.758f,p.y));
   float hide=1.f-smoothstep(-.052f,.031f,p.z);
   float rear=smoothstep(.068f,.236f,-foot.z);
   float tail=1.f-smoothstep(.79f,.965f,p.y);
   float back=1.f-smoothstep(.095f,.263f,abs(p.x+.073f));
   z.z-=rear*hide*back*tail*(.127f+max(.0f,-foot.z-.128f));
   if(p.y<.32f&&p.x>.034f){
     vec3 toe=toBasis(bonePoint(footL,V(.059f,.064f,.206f))-hips,right,ahead);
     float contact=(1.f-smoothstep(.065f,.168f,abs(z.x-toe.x)))*(1.f-smoothstep(.049f,.144f,abs(z.y-toe.y)));
     z.z-=rise(z.z-toe.z+.062f)*contact*(1.f-smoothstep(.218f,.32f,p.y))*smoothstep(.034f,.135f,p.x);
   }
   float anchor=z.y+hips.y;
   
   float raw=p.y+hips.y-.876f;
   anchor=mix(anchor,raw,(1.f-smoothstep(.56f,.812f,p.y))*lift*max(1.f-smoothstep(-.122f,.065f,p.z),.84f));
   float fold=max(0.f,.126f-anchor);
   float gather=min(.47f,.925f*fold)*smoothstep(0.f,.136f,fold);
   z.x+=z.x*gather;
   z.z+=(z.z-.059f)*gather*.66f;
   float puddle=.005f+.087f*p.y;
   float delta=anchor-puddle;
   float floor=puddle+.5f*(delta+sqrt(delta*delta+.00045f));
   float ripples=sin(28.f*z.x+13.f*z.z)+.5f*sin(45.f*z.z-14.f*z.x);
   z.y=floor-hips.y+.0012f*cloth*ripples*smoothstep(.013f,.14f,fold);
   if(part==13){
     float backShell=1.f-smoothstep(-.162f,-.064f,p.z);
     float ease=nxShell*backShell*smoothstep(.252f,.473f,p.y)*(1.f-smoothstep(.67f,.765f,p.y));
     z.z-=ease*(.0025f*arc+.013f*lift);
   }
 }
 if(outer){float stride=smoothstep(.033f,.205f,abs(l.z-r.z));z+=vertex.fold.offset(V((1-lift)*(1-stride),stride*(1-lift),lift));}
 return hips+fromBasis(z,right,ahead);
}

};
static Stage stage;

static Bind inputs[maxNodes];
static V original[maxNodes],adjusted[maxNodes];
static Stitch links[maxPairs];
extern "C" {
__attribute__((export_name("channel"))) void* channel(int n){
 if(n==0)return &stage;
 if(n==1)return inputs;
 if(n==2)return links;
 return adjusted;
}
__attribute__((export_name("solve"))) int solve(int points,int pairs){
 if(points>maxNodes||pairs>maxPairs)return -1;
 for(int i=0;i<points;i++){
   const auto& v=inputs[i];stage.nxShell=v.free;
   original[i]=adjusted[i]=stage.dressSkirt(13,v.p,v.skin(stage.dq),v);
 }
 int hits=separate(adjusted,links,pairs);
 for(int i=0;i<points;i++)adjusted[i]-=original[i];
 return hits;
}
}

