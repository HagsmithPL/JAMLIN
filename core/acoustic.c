/* SPDX-License-Identifier: MIT
 * Original bounded string performance, oversampled amp and pedal resonances.
 * No models of particular branded equipment, sampled material or presets. */
#define STR_CAP 4096
typedef struct { float line[STR_CAP],last; unsigned w; double lag,target; float gain,pan,loss,soft,velocity; size_t off,slide,start; int active,np; Point3 *points; } AString;
typedef struct {size_t at,length,glide;int string,art;double pitch,decay,position,level,pan;int np;Point3 *points;} SEvent;
static float ring_read(AString*s,double d){double z=s->w-d;int k=(int)floor(z);float f=z-k;return s->line[(unsigned)k&(STR_CAP-1)]*(1-f)+s->line[(unsigned)(k+1)&(STR_CAP-1)]*f;}
static double delay_for(double p){return FS/(440.*exp2((p-69)/12.))-.5;}
static Audio string_render(const char*cfg,Audio excite){
 FILE*f=read_config(cfg);size_t len=scanint(f,1,MAX_FRAMES),n=scanint(f,1,30000);int ns=scanint(f,1,12);
 SEvent*ev=alloc(n,sizeof(*ev));AString*s=alloc(ns,sizeof(*s));Audio o=new_audio(len,2);
 for(size_t i=0;i<n;i++){SEvent*e=&ev[i];e->at=scanint(f,i?ev[i-1].at:0,len-1);e->length=scanint(f,1,len-e->at);e->string=scanint(f,0,ns-1);e->pitch=scandbl(f,24,100);e->art=scanint(f,0,5);e->decay=scandbl(f,.05,15);e->position=scandbl(f,.02,.98);e->level=scandbl(f,0,4);e->pan=scandbl(f,-1,1);e->glide=scanint(f,0,FS*2);e->np=scanint(f,1,4096);e->points=alloc(e->np,sizeof(Point3));for(int j=0;j<e->np;j++){Point3 *p=&e->points[j];p->frame=scanint(f,j?(long long)e->points[j-1].frame+1:0,j?(long long)e->length:0);p->x=scandbl(f,-12,12);p->y=scandbl(f,0,4);p->z=scandbl(f,-1,1);}}
 finish_config(f);size_t next=0;
 for(size_t i=0;i<len;i++){
  while(next<n&&ev[next].at==i){
   SEvent e=ev[next++];AString *v=&s[e.string];double d=delay_for(e.pitch+(e.art==5?12:0));int carry=(e.art==1||e.art==2||e.art==3)&&v->active;
   if(d<4||d>=STR_CAP-4)fail("string pitch outside delay");
   if(carry&&e.art!=3){
    /* Snapshot one travelling cycle and stretch to the new speaking length.
     * No independent attack, and other strings remain untouched. */
    float temp[STR_CAP];int count=(int)ceil(d)+2;double old=v->lag;
    for(int j=0;j<count;j++)temp[j]=ring_read(v,(j+1)*old/d);
    for(int j=0;j<count;j++)v->line[(v->w-1-j)&(STR_CAP-1)]=temp[j];
   }else if(!carry){
    int count=(int)ceil(d)+2;int notch=(int)fmax(1,d*e.position);
    float buf[STR_CAP];for(int j=0;j<count;j++)buf[j]=excite.v?interp(excite,(double)j*excite.n/(double)fmax(excite.n,count),0):noise();
    memset(v->line,0,sizeof v->line);for(int j=0;j<count;j++){float x=buf[j]-.72f*buf[(j+notch)%count];v->line[(v->w-1-j)&(STR_CAP-1)]=x*(e.art==5?.38f:.48f);}
    v->last=0;
   }
   v->target=d;v->slide=carry&&e.art==3?e.glide:0;if(!v->slide)v->lag=d;
   v->gain=(float)e.level;v->pan=e.pan;v->off=i+e.length;v->active=1;v->start=i;v->np=e.np;v->points=e.points;
   float dec=(float)(e.art==4?fmin(.19,e.decay):e.decay);
   v->loss=(float)exp(-6.907755*d/(dec*FS));v->soft=e.art==4?.51f:.11f;v->velocity=1;
  }
  float l=0,r=0;
  for(int k=0;k<ns;k++){AString*v=&s[k];if(!v->active)continue;
   if(v->slide){v->lag+=(v->target-v->lag)/v->slide;v->slide--;}
   if(i>=v->off)v->velocity*=.9993f;
   if(v->velocity<.00005f){v->active=0;continue;}
   Point3 pt=point3(v->points,v->np,i-v->start);double lag=lim((v->lag+.5)*exp2(-pt.x/12)-.5,4,STR_CAP-4);float x=ring_read(v,lag);float y=(1-v->soft)*x+v->soft*v->last;v->last=x;v->line[v->w++&(STR_CAP-1)]=y*v->loss;
   float amp=x*v->gain*v->velocity*pt.y;float a=(lim(v->pan+pt.z,-1,1)+1)*(float)TAU/8;l+=amp*cosf(a);r+=amp*sinf(a);
  }
  o.v[i*2]=l;o.v[i*2+1]=r;
 }for(size_t j=0;j<n;j++)free(ev[j].points);free(ev);free(s);free(excite.v);return o;
}
/* Bandlimited interpolation and decimation around a configurable nonlinear
 * chain. One set of FIR phases is precomputed; no upsampled whole-file buffer. */
#define AMPF 16
#define AMPD 64
static float sinc_kernel(double x,double fc,double radius){if(fabs(x)>=radius)return 0;double w=.5+.5*cos(TAU*x/(2*radius));return (float)((fabs(x)<1e-9?2*fc:sin(TAU*fc*x)/(TAU*.5*x))*w);}
static Audio amp_model(Audio a,const char*cfg){
 FILE*f=read_config(cfg);int os=scanint(f,1,4),stages=scanint(f,1,4);if(os!=1&&os!=2&&os!=4)fail("oversampling must be 1,2,4");
 float drive=scandbl(f,1,40),bias=scandbl(f,-.8,.8),sag=scandbl(f,0,1),clean=scandbl(f,0,1),hp=scandbl(f,10,1500),lp=scandbl(f,500,18000),tone=scandbl(f,-1,1),gain=scandbl(f,0,4),mix=scandbl(f,0,1);finish_config(f);
 float up[4][2*AMPF]={{0}},down[2*AMPD+1]={0};int radius=AMPD;
 for(int p=0;p<os;p++){double sum=0;for(int j=-AMPF+1;j<=AMPF;j++){float k=sinc_kernel((double)p/os-j,.46,AMPF);up[p][j+AMPF-1]=k;sum+=k;}for(int j=0;j<2*AMPF;j++)up[p][j]/=sum;}
 double ds=0;for(int j=-radius;j<=radius;j++){down[j+radius]=sinc_kernel(j,.45/os,radius+1);ds+=down[j+radius];}for(int j=0;j<=2*radius;j++)down[j]/=ds;
 Audio o=new_audio(a.n,a.ch);float rate=FS*os,kh=1-expf(-TAU*hp/rate),kl=1-expf(-TAU*lp/rate),kc=1-expf(-TAU*150/rate),kt=1-expf(-TAU*1200/rate),ks=1-expf(-1/(.04f*rate));
 for(int c=0;c<a.ch;c++){float zhp=0,zlp=0,zclean=0,ztone=0,env=0,dc=0,stage[4]={0},hist[2*AMPD+1]={0};size_t w=0;long long total=(long long)a.n*os;
  for(long long t=0;t<total+(os>1?radius:0);t++){
   long long at=t/os;int ph=t%os;float x=0;if(os==1)x=sample(a,at,c);else for(int j=-AMPF+1;j<=AMPF;j++)x+=up[ph][j+AMPF-1]*sample(a,at+j,c);
   zclean+=kc*(x-zclean);zhp+=kh*(x-zhp);float y=x-zhp-clean*zclean*.6f;
   env+=ks*(fabsf(y)-env);float d=drive/(1+4*sag*env);
   y=tanhf(y*d+bias)-tanhf(bias);
   for(int j=1;j<stages;j++){stage[j]+=kt*(y-stage[j]);float u=y-.30f*stage[j];y=tanhf(u*(1+.25f*d)+.5f*bias)-tanhf(.5f*bias);}
   dc+=.0004f/os*(y-dc);y-=dc;ztone+=kt*(y-ztone);y+=tone*(y-ztone)*.75f;zlp+=kl*(y-zlp);y=zlp+clean*zclean;
   if(os==1){o.v[at*a.ch+c]=(1-mix)*sample(a,at,c)+mix*y*gain;continue;}
   hist[w]=y;w=(w+1)%(2*radius+1);
   long long out=t-radius;if(out>=0&&out%os==0&&out/os<(long long)a.n){float sum=0;for(int j=0;j<=2*radius;j++)sum+=hist[(w+j)%(2*radius+1)]*down[j];o.v[(out/os)*a.ch+c]=(1-mix)*sample(a,out/os,c)+mix*gain*sum;}
  }
 }free(a.v);return o;
}
/* Tuned damped string-body modes excited by an input bus. Pedal curve changes
 * decay smoothly, per-key state remains separate. Not a complete piano. */
static Audio sympathetic(Audio a,const char*cfg){
 FILE*f=read_config(cfg);int n=scanint(f,1,88),np=scanint(f,1,4096);float wet=scandbl(f,0,1),closed=scandbl(f,.03,2),opened=scandbl(f,.05,15);
 float co[88],si[88],x[88][2]={{0}},y[88][2]={{0}};Point3*p=alloc(np,sizeof(*p));for(int j=0;j<n;j++){double pitch=scandbl(f,24,108);double w=TAU*440*exp2((pitch-69)/12)/FS;co[j]=cos(w);si[j]=sin(w);}
 for(int j=0;j<np;j++){p[j].frame=scanint(f,j?(long long)p[j-1].frame+1:0,j?(long long)a.n-1:0);p[j].x=scandbl(f,0,1);}
 finish_config(f);Audio o=new_audio(a.n,a.ch);float damp=0;
 for(size_t i=0;i<a.n;i++){float target=point3(p,np,i).x;damp+=.002f*(target-damp);float decay=closed+(opened-closed)*damp,r=expf(-6.907755f/(FS*decay));for(int c=0;c<a.ch;c++){float v=sample(a,i,c),sum=0;for(int j=0;j<n;j++){float re=r*(co[j]*x[j][c]-si[j]*y[j][c])+v*(1-r);float im=r*(si[j]*x[j][c]+co[j]*y[j][c]);x[j][c]=re;y[j][c]=im;sum+=re;}o.v[i*a.ch+c]=v+wet*sum/sqrtf(n);}}
 free(p);free(a.v);return o;
}
