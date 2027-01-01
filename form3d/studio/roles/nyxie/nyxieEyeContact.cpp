// Projection in object space. Keep the Float32 morph and depth buffers and
// double intermediate arithmetic of the presenter (no fast-math).
// clang++ --target=wasm32 -O3 -ffp-contract=off -fno-builtin -nostdlib
// -Wl,--no-entry -Wl,--export-memory -Wl,--strip-all
extern "C" unsigned char __heap_base;
// Four subdivisions per axis. Only touch occupied subcells, and retain
// the exact original bins at boundaries (including the clamped edge).
static unsigned occupied[50*100];
static int heads[50*100*16];
static const unsigned cols[]={0x1111,0x3333,0x7777,0xffff};
static const unsigned fromCol[]={0xffff,0xeeee,0xcccc,0x8888};
static const unsigned rows[]={0x000f,0x00ff,0x0fff,0xffff};
static inline int bin(double v,int size){return v<0?0:v>=size?size-1:int(v);}
static inline int col(double x){return bin(50+x*500,100);}
static inline int row(double y){return bin((y-1.46)*500,50);}
static inline double lo(double a,double b){return a<b?a:b;}
static inline double hi(double a,double b){return a>b?a:b;}
extern "C" {
__attribute__((export_name("heap"))) unsigned char* heap(){return &__heap_base;}
__attribute__((export_name("contact"))) void contact(
 const float *face,const float *lines,const unsigned *ix,int count,
 int *next,float *depth,int n){
 int x0=99,x1=0,y0=49,y1=0;
 for(int j=0;j<5000;j++)occupied[j]=0;
 for(int i=0;i<n;i++){
  const int u=bin(200+lines[3*i]*2000.,400),v=bin((lines[3*i+1]-1.46)*2000.,200);
  const int x=u>>2,y=v>>2,cell=y*100+x,bit=(v&3)*4+(u&3),slot=cell*16+bit;
  if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y;
  next[i]=occupied[cell]&(1u<<bit)?heads[slot]:-1;
  heads[slot]=i;occupied[cell]|=1u<<bit;depth[i]=0;
 }
 for(int i=0;i<count;i+=3){
  const float *a=face+ix[i],*b=face+ix[i+1],*c=face+ix[i+2];
  const double ay=a[1],by=b[1],cy=c[1];
  const double ymin=lo(ay,lo(by,cy)),ymax=hi(ay,hi(by,cy));
  int yl=row(ymin),yr=row(ymax);
  if(yl>y1||yr<y0)continue;
  const double ax=a[0],bx=b[0],cx=c[0];
  const double xmin=lo(ax,lo(bx,cx)),xmax=hi(ax,hi(bx,cx));
  int xl=col(xmin),xr=col(xmax);
  if(xl>x1||xr<x0)continue;
  const double ux=bx-ax,uy=by-ay,vx=cx-ax,vy=cy-ay,det=ux*vy-uy*vx;
  if(__builtin_fabs(det)<1e-13)continue;
  // The barycentric test admits two weights as low as -1e-5.
  // Pad more than that and retain all candidates for ill-conditioned faces.
  const double extent=hi(xmax-xmin,ymax-ymin);
  int left=4*xl,right=4*xr+3,bottom=4*yl,top=4*yr+3;
  if(__builtin_fabs(det)>extent*extent*1e-6){
   const double pad=extent*3e-5+1e-9;
   left=bin(200+(xmin-pad)*2000,400);right=bin(200+(xmax+pad)*2000,400);
   bottom=bin((ymin-pad-1.46)*2000,200);top=bin((ymax+pad-1.46)*2000,200);
  }
  for(int y=yl;y<=yr;y++)for(int x=xl;x<=xr;x++){
   int cell=y*100+x;
   unsigned mask=occupied[cell];if(!mask)continue;
   if(x==(left>>2))mask&=fromCol[left&3];
   if(x==(right>>2))mask&=cols[right&3];
   if(y==(bottom>>2))mask&=0xffffu<<((bottom&3)*4);
   if(y==(top>>2))mask&=rows[top&3];
   while(mask){
    const int slot=cell*16+__builtin_ctz(mask);
    mask&=mask-1;
    for(int j=heads[slot];j>=0;j=next[j]){
    const double dx=lines[j*3]-ax,dy=lines[j*3+1]-ay;
    const double h=(dx*vy-vx*dy)/det,g=(ux*dy-dx*uy)/det;
    if(h>=-1e-5&&g>=-1e-5&&h+g<=1.00001)
     depth[j]=float(hi(depth[j],a[2]*(1-h-g)+b[2]*h+c[2]*g));
    }
   }
  }
 }
}
}
